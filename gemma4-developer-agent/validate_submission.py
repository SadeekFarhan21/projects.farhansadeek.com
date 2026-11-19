"""Check a submission the way the scorer will, on CPU, before spending a GPU run or a daily slot.

Run with:  uv run modal run validate_submission.py --submission localize

Runs adk-submission's validate_directory (size, file types, symlinks, root config) with the
competition limits, the single-model rule, and compile_submission, which resolves every tool,
skill, sub-agent and !include. Tools are stand-ins and the model is never called, so this proves
the submission compiles, not that it works.
"""

from pathlib import Path

import modal

from step2_gold_check import data_vol, harness_image

app = modal.App("gemma4-dev-agent-validate")

TOOL_NAMES = ["run_command", "read_file", "edit_file", "write_file", "get_status", "submit_patch",
              "get_code_neighbors", "search_similar_code", "get_code_subgraph"]


@app.function(image=harness_image, volumes={"/data": data_vol}, timeout=600)
def validate(files: dict[str, bytes]) -> str:
    from adk_submission import ModelRegistry, compile_submission, validate_directory
    from adk_submission.discovery import discover_adapters, discover_declared_models
    from google.adk.models.lite_llm import LiteLlm
    from swegemma.config import build_submission_limits

    sub = Path("/tmp/submission")
    for rel, blob in files.items():
        (sub / rel).parent.mkdir(parents=True, exist_ok=True)
        (sub / rel).write_bytes(blob)

    limits, generation_constraints = build_submission_limits()
    report = []
    directory = validate_directory(sub, limits=limits)
    report.append(f"directory ok: {type(directory).__name__}")
    models = {m.split("/")[-1] for m in discover_declared_models(sub)}
    report.append(f"declared models: {sorted(models)}")
    if len(models) != 1:
        raise ValueError("submission must declare exactly one base model")
    manifest = discover_adapters(sub)
    report.append(f"adapters: {sorted(getattr(manifest, 'adapters', {}) or {})}")

    def stand_in(name):
        def tool(**kwargs) -> str:
            return "{}"
        tool.__name__ = name
        return tool

    registry = ModelRegistry()
    alias = next(iter(models))
    registry.register(alias, LiteLlm(model=f"openai/{alias}", api_base="http://127.0.0.1:9/v1"))
    agent = compile_submission(
        submission_dir=sub,
        tool_registry={n: stand_in(n) for n in TOOL_NAMES},
        model_registry=registry,
        limits=limits,
        generation_constraints=generation_constraints,
        adapter_manifest=manifest,
    )

    def walk(a, depth=0):
        tools = [getattr(t, "name", type(t).__name__) for t in getattr(a, "tools", [])]
        report.append(f"{'  ' * depth}{a.name} ({type(a).__name__}) tools={tools}")
        for child in getattr(a, "sub_agents", []):
            walk(child, depth + 1)

    walk(agent)
    return "\n".join(report)


@app.local_entrypoint()
def main(submission: str = "baseline"):
    sub_dir = Path("submissions") / submission
    files = {str(p.relative_to(sub_dir)): p.read_bytes() for p in sub_dir.rglob("*") if p.is_file()}
    print(validate.remote(files))
