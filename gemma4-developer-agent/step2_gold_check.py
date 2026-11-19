"""Step 2: Prove the Modal copy of the scorer grades correctly, before any model runs.

Run with:
    uv run modal run step2_gold_check.py --per-repo 1     # one task per repo, a smoke test
    uv run modal run --detach step2_gold_check.py         # all 129 tasks
    uv run modal run step2_gold_check.py --summarize      # report from the results volume

Each task writes its result to the gemma4-runs volume (gold/<instance_id>.json), so a long run
survives the local client dropping its connection.

Every dev task ships with its gold patch. Feeding that patch to the harness's own grader
(swegemma's verify_task, i.e. Container B) should resolve every task. Any task that fails here
is a bug in our setup or an environment gap, not something an agent could fix, so it gets
excluded from dev scores. No GPU involved; each task is two small CPU containers.
"""

import json
from collections import Counter, defaultdict
from pathlib import Path

import modal

app = modal.App("gemma4-dev-agent-gold")
data_vol = modal.Volume.from_name("gemma4-dev-agent-data")
runs_vol = modal.Volume.from_name("gemma4-runs", create_if_missing=True)

# Versions from the organizers' wheelhouse, so we grade with the same code the scorer runs.
HARNESS = [
    "swegemma==0.2.11", "adk-submission==0.2.13", "adk-eval-core==0.1.0",
    "google-adk==1.36.1", "google-genai==2.11.0", "transformers==5.13.1",
]


def _install_harness():
    import subprocess

    subprocess.run(
        ["pip", "install", "--find-links", "/data/wheelhouse",
         # torch only arrives via torchvision; grading never touches a GPU.
         "--extra-index-url", "https://download.pytorch.org/whl/cpu", *HARNESS],
        check=True,
    )


harness_image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "patch", "pigz")
    .run_function(_install_harness, volumes={"/data": data_vol})
    .add_local_python_source("modal_sandbox")
)


@app.function(image=harness_image, volumes={"/data": data_vol, "/runs": runs_vol}, timeout=60 * 40,
              max_containers=24)
def check_gold(instance_id: str, image_id: str) -> dict:
    import asyncio
    import time

    from adk_submission import ModelRegistry
    from swegemma.config import EvalConfig
    from swegemma.harness.verification import verify_task
    from swegemma.models.task import load_tasks

    from modal_sandbox import ContainerManager

    data = Path("/data")
    task = next(t for t in load_tasks(data / "tasks.jsonl") if t.instance_id == instance_id)
    results_dir = Path("/tmp/results")
    results_dir.mkdir(parents=True, exist_ok=True)
    config = EvalConfig(
        tasks_path=data / "tasks.jsonl",
        snapshots_dir=data / "snapshots",
        results_dir=results_dir,
        submission_dir=data / "sample_submission",
        models=ModelRegistry(),
        wheels_dir=data / "wheels",
    )
    manager = ContainerManager(image_id, timeout_seconds=300)
    start = time.time()
    try:
        res = asyncio.run(verify_task(
            manager, config, task, data / "snapshots" / f"{instance_id}.tgz", agent_patch=task.patch,
        ))
    finally:
        manager.cleanup_all()
    row = {
        "instance_id": instance_id,
        "repo": task.repo,
        "resolved": bool(res.resolved),
        "error": res.error,
        "test_exit_code": res.test_exit_code,
        "seconds": round(time.time() - start, 1),
        "test_output": res.test_output or "",
    }
    out = Path("/runs/gold") / f"{instance_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(row))
    runs_vol.commit()
    return row


def _read_volume_file_from(vol: modal.Volume, path: str) -> bytes:
    return b"".join(vol.read_file(path))


def _read_volume_file(path: str) -> bytes:
    return _read_volume_file_from(data_vol, path)


def _failure_reason(test_output: str) -> str:
    """First pytest line that says why the run failed."""
    for line in test_output.splitlines():
        if line.startswith(("E  ", "ERROR ", "FAILED ")):
            return line.strip()[:160]
    return test_output.strip().splitlines()[-1][:160] if test_output.strip() else "(no test output)"


def report(rows: list[dict]) -> None:
    Path("runs").mkdir(exist_ok=True)
    with open("runs/gold_check.jsonl", "w") as f:
        for r in sorted(rows, key=lambda r: r["instance_id"]):
            f.write(json.dumps(r) + "\n")

    by_repo = defaultdict(lambda: [0, 0])
    for r in rows:
        by_repo[r["repo"]][0] += r["resolved"]
        by_repo[r["repo"]][1] += 1
    print("\nResolved with the gold patch:")
    for repo, (ok, n) in sorted(by_repo.items()):
        print(f"  {repo:<20} {ok}/{n}")
    print(f"  {'total':<20} {sum(r['resolved'] for r in rows)}/{len(rows)}")

    reasons = Counter()
    for r in sorted(rows, key=lambda r: r["instance_id"]):
        if not r["resolved"]:
            reason = r["error"] or _failure_reason(r["test_output"])
            reasons[reason.split(" - ")[0][:90]] += 1
            print(f"  FAILED {r['instance_id']:<16} {reason}")
    print("\nMost common failure lines:")
    for reason, n in reasons.most_common(10):
        print(f"  {n:>3}  {reason}")

    # The dev set is the tasks the gold patch resolves: only those can separate a better agent
    # from a worse one. Repos are interleaved (shuffled with a fixed seed within each repo) so
    # that any prefix used with --limit keeps a mix of repos.
    import random

    per_repo = defaultdict(list)
    for r in sorted(rows, key=lambda r: r["instance_id"]):
        if r["resolved"]:
            per_repo[r["repo"]].append(r["instance_id"])
    rng = random.Random(0)
    for ids in per_repo.values():
        rng.shuffle(ids)
    dev = []
    while any(per_repo.values()):
        for repo in sorted(per_repo):
            if per_repo[repo]:
                dev.append(per_repo[repo].pop())
    excluded = sorted(r["instance_id"] for r in rows if not r["resolved"])
    Path("dev_split.json").write_text(json.dumps({"dev": dev, "excluded_gold_fails": excluded}, indent=1))
    print(f"\nWrote dev_split.json: {len(dev)} gradable tasks, {len(excluded)} excluded")


@app.local_entrypoint()
def main(per_repo: int = 0, summarize: bool = False):
    if summarize:
        rows = [json.loads(_read_volume_file_from(runs_vol, f"/gold/{e.path.split('/')[-1]}"))
                for e in runs_vol.listdir("/gold")]
        report(rows)
        return

    # Imported here: the harness image build imports this file before modal_sandbox is added.
    from modal_sandbox import SANDBOX_APP_NAME, SANDBOX_FILES, sandbox_image

    # The sandbox image needs three small competition files; keep a local (gitignored) copy.
    SANDBOX_FILES.mkdir(parents=True, exist_ok=True)
    for name, remote in [("imp.py", "/docker/imp.py"), ("telnetlib.py", "/docker/telnetlib.py"),
                         ("setup.py", "/sandbox/setup.py")]:
        if not (SANDBOX_FILES / name).exists():
            (SANDBOX_FILES / name).write_bytes(_read_volume_file(remote))

    image = sandbox_image().build(modal.App.lookup(SANDBOX_APP_NAME, create_if_missing=True))

    tasks = [json.loads(line) for line in _read_volume_file("/tasks.jsonl").decode().splitlines()]
    if per_repo:
        seen = Counter()
        tasks = [t for t in tasks if (seen.update([t["repo"]]) or seen[t["repo"]] <= per_repo)]
    print(f"Checking gold patches on {len(tasks)} tasks...")

    rows = []
    for out in check_gold.starmap([(t["instance_id"], image.object_id) for t in tasks],
                                  return_exceptions=True, order_outputs=False):
        if isinstance(out, Exception):
            print(f"  crashed: {out!r}")
            continue
        rows.append(out)
        print(f"  {'resolved' if out['resolved'] else 'FAILED  '}  {out['instance_id']:<20} {out['seconds']:>6}s")
    report(rows)
