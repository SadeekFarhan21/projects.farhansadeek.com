"""Step 3: Run a submission through the copy of the scorer, on the scorer's GPUs (4x L4).

Run with:
    uv run modal run step3_run_agent.py --submission baseline --limit 30
    uv run modal run step3_run_agent.py --submission baseline --task-ids fastapi_15661,rich_4070

This mirrors the scoring pipeline: vLLM started by the organizers' own VllmServer with the
scorer's flags (tensor parallel 4, 32k context, gemma4 tool and reasoning parsers, LoRA adapters
discovered from the submission), the submission compiled by adk-submission, and swegemma's
Evaluator driving Container A (agent) and Container B (grading) as Modal Sandboxes.

Results land in the gemma4-runs volume under <submission>/<run name>/ in the harness's own
layout: summary.json, task_results.jsonl, patches/, traces/, logs/.
"""

import json
from pathlib import Path

import modal

app = modal.App("gemma4-dev-agent-run")
data_vol = modal.Volume.from_name("gemma4-dev-agent-data")
models_vol = modal.Volume.from_name("gemma4-models", create_if_missing=True)
runs_vol = modal.Volume.from_name("gemma4-runs", create_if_missing=True)

HF_REPOS = {
    "gemma-4-31b-it-qat-w4a16-ct": "google/gemma-4-31B-it-qat-w4a16-ct",
    "gemma-4-12b-it-qat-w4a16-ct": "google/gemma-4-12B-it-qat-w4a16-ct",
    "gemma-4-e4b-it-qat-w4a16-ct": "google/gemma-4-E4B-it-qat-w4a16-ct",
    "gemma-4-e2b-it-qat-w4a16-ct": "google/gemma-4-E2B-it-qat-w4a16-ct",
}
# MODEL_VLLM_EXTRA_ARGS in the scorer (HARNESS_README section 3.1).
EXTRA_VLLM_ARGS = {
    "gemma-4-12b-it-qat-w4a16-ct": [
        "--hf-overrides", '{"architectures": ["Gemma4ForCausalLM"], "model_type": "gemma4"}',
    ],
}
PACKAGES = [
    "vllm==0.19.1", "swegemma==0.2.11", "adk-submission==0.2.13", "adk-eval-core==0.1.0",
    "google-adk==1.36.1", "google-genai==2.11.0", "transformers==5.13.1", "huggingface-hub",
]


def _install():
    import subprocess

    subprocess.run(["pip", "install", "--find-links", "/data/wheelhouse", *PACKAGES], check=True)


gpu_image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "patch", "pigz")
    .run_function(_install, volumes={"/data": data_vol})
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "0"})
    .add_local_python_source("modal_sandbox")
)


def _ensure_weights(alias: str) -> Path:
    from huggingface_hub import snapshot_download

    target = Path("/models") / alias
    if not (target / "config.json").exists():
        snapshot_download(HF_REPOS[alias], local_dir=target)
        models_vol.commit()
    return target


@app.function(
    image=gpu_image,
    gpu="L4:4",
    volumes={"/data": data_vol, "/models": models_vol, "/runs": runs_vol},
    timeout=60 * 60 * 8,
)
def run_agent(submission_files: dict[str, bytes], submission: str, run_name: str,
              task_ids: list[str], concurrency: int, image_id: str) -> dict:
    import asyncio

    import yaml
    from adk_submission.discovery import discover_adapters, discover_declared_models
    from adk_submission.resolvers.generation import install_litellm_reasoning_patch
    from adk_submission.server import VllmConfig, VllmServer
    from swegemma.config import EvalConfig
    from swegemma.evaluate import Evaluator

    from modal_sandbox import ContainerManager

    sub_dir = Path("/tmp/submission")
    for rel, blob in submission_files.items():
        (sub_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (sub_dir / rel).write_bytes(blob)

    # Single-model rule, as validate_single_declared_model enforces it.
    declared = {m.split("/")[-1] for m in discover_declared_models(sub_dir)}
    assert len(declared) == 1 and next(iter(declared)) in HF_REPOS, f"bad model declaration: {declared}"
    alias = next(iter(declared))

    server = VllmServer(
        VllmConfig(
            model=str(_ensure_weights(alias)),
            tool_call_parser="gemma4",
            reasoning_parser="gemma4",
            tensor_parallel_size=4,
            gpu_memory_utilization=0.90,
            max_model_len=32768,
            extra_args=EXTRA_VLLM_ARGS.get(alias, []),
            startup_timeout=1800,
        ),
        adapter_manifest=discover_adapters(sub_dir),
    ).start()
    install_litellm_reasoning_patch()

    # The submission's eval_config.yaml sets per-task budgets, as in the scorer.
    budgets = {}
    if (sub_dir / "eval_config.yaml").exists():
        budgets = (yaml.safe_load((sub_dir / "eval_config.yaml").read_text()) or {}).get("evaluation", {})

    # Context management the scorer configures (HARNESS_README section 7.2).
    extra = {}
    try:
        from google.adk.agents.context_cache_config import ContextCacheConfig
        from google.adk.apps.app import EventsCompactionConfig

        extra["events_compaction_config"] = EventsCompactionConfig(
            compaction_interval=15, overlap_size=2, token_threshold=14336, event_retention_size=5)
        extra["context_cache_config"] = ContextCacheConfig(min_tokens=2048, ttl_seconds=1800, cache_intervals=10)
    except Exception as e:
        print(f"WARNING: running without the scorer's context compaction config: {e!r}")

    results_dir = Path("/runs") / submission / run_name
    config = EvalConfig(
        tasks_path=Path("/data/tasks.jsonl"),
        snapshots_dir=Path("/data/snapshots"),
        results_dir=results_dir,
        submission_dir=sub_dir,
        models=server.create_model_registry(aliases=[alias]),
        wheels_dir=Path("/data/wheels"),
        graph_dir="/data/graphs",
        embeddings_dir="/data/embeddings",
        timeout_seconds=budgets.get("timeout_seconds"),
        max_tool_calls=budgets.get("max_tool_calls"),
        max_time_minutes=budgets.get("max_time_minutes"),
        max_turns=budgets.get("max_turns"),
        task_ids=task_ids or None,
        concurrency=concurrency,
        display_mode="quiet",
        **extra,
    )
    evaluator = Evaluator(config)
    evaluator.sandbox = evaluator.docker = ContainerManager(image_id, timeout_seconds=budgets.get("timeout_seconds", 300))
    try:
        result = asyncio.run(evaluator.run())
    finally:
        server.stop()
        runs_vol.commit()
    return {"resolved": result.resolved, "total": result.total, "resolution_rate": result.resolution_rate,
            "results_dir": str(results_dir)}


@app.local_entrypoint()
def main(submission: str = "baseline", limit: int = 0, task_ids: str = "", concurrency: int = 4,
         run_name: str = ""):
    import time

    from modal_sandbox import SANDBOX_APP_NAME, sandbox_image

    sub_dir = Path("submissions") / submission
    files = {str(p.relative_to(sub_dir)): p.read_bytes() for p in sub_dir.rglob("*") if p.is_file()}

    ids = [t for t in task_ids.split(",") if t]
    if not ids and limit:
        ids = json.loads(Path("dev_split.json").read_text())["dev"][:limit]

    image = sandbox_image().build(modal.App.lookup(SANDBOX_APP_NAME, create_if_missing=True))
    run_name = run_name or time.strftime("%Y%m%d-%H%M%S")
    print(f"Running {submission} on {len(ids) or 'all'} tasks, concurrency {concurrency}, run {run_name}")
    out = run_agent.remote(files, submission, run_name, ids, concurrency, image.object_id)
    print(f"\nResolved {out['resolved']}/{out['total']} ({out['resolution_rate']:.1%})")
    print(f"Fetch details with: uv run modal volume get gemma4-runs {submission}/{run_name} runs/")
