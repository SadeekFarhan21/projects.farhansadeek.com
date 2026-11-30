"""Step 4: Measure localization offline, with no model and no GPU.

Run with:  uv run modal run step4_localization_bench.py

A small model's most expensive failure is editing the wrong file. Every dev task ships its gold
patch, so "which files does the fix touch" is known, and a localizer can be scored directly:
for each task, rank the repository's files against the problem statement and record where the
gold files land. The localizer is skills/localize/scripts/localize.py, the same script the agent
would run inside its container.
"""

import json
import re
from pathlib import Path

import modal

app = modal.App("gemma4-dev-agent-localize")
data_vol = modal.Volume.from_name("gemma4-dev-agent-data")
image = (
    modal.Image.debian_slim(python_version="3.13")  # the task containers run 3.13
    .apt_install("pigz")
    .add_local_file("skills/localize/scripts/localize.py", "/root/localize.py")
)


def gold_files(patch: str) -> list[str]:
    """Non-test files the gold patch edits or creates."""
    from localize import is_test_path

    files = set()
    for m in re.finditer(r"^\+\+\+ b/(\S+)", patch, re.M):
        if not is_test_path(m.group(1)):
            files.add(m.group(1))
    return sorted(files)


@app.function(image=image, volumes={"/data": data_vol}, timeout=60 * 15, max_containers=32)
def localize_task(task: dict) -> dict:
    import subprocess
    import sys
    import tempfile

    sys.path.insert(0, "/root")
    from localize import rank_files

    ws = Path(tempfile.mkdtemp())  # containers are reused across tasks
    subprocess.run(["tar", "-I", "pigz", "-xf", f"/data/snapshots/{task['instance_id']}.tgz", "-C", str(ws)],
                   check=True)
    ranking = [rel for rel, _ in rank_files(task["problem_statement"], ws)]
    gold = gold_files(task["patch"])
    pos = {rel: i + 1 for i, rel in enumerate(ranking)}
    subprocess.run(["rm", "-rf", str(ws)], check=False)
    return {
        "instance_id": task["instance_id"],
        "repo": task["repo"],
        "gold": gold,
        # Rank of each gold file (None: new file, or not a .py file the localizer indexes).
        "gold_ranks": {g: pos.get(g) for g in gold},
        "n_files": len(ranking),
        "top5": ranking[:5],
    }


@app.local_entrypoint()
def main():
    tasks = [json.loads(line) for line in b"".join(data_vol.read_file("/tasks.jsonl")).decode().splitlines()]
    rows = [r for r in localize_task.map(tasks, return_exceptions=True) if not isinstance(r, Exception)]
    Path("runs").mkdir(exist_ok=True)
    Path("runs/localize.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def best(r):
        ranks = [x for x in r["gold_ranks"].values() if x]
        return min(ranks) if ranks else None

    rankable = [r for r in rows if best(r) is not None]
    print(f"{len(rows)} tasks; {len(rows) - len(rankable)} have no existing .py gold file "
          f"(the fix only creates files or edits non-Python files)")
    for k in (1, 3, 5, 10, 20):
        hit = sum(best(r) <= k for r in rankable)
        print(f"  a gold file in the top {k:>2}: {hit}/{len(rankable)} ({hit / len(rankable):.0%})")
    by_repo = {}
    for r in rankable:
        by_repo.setdefault(r["repo"], []).append(best(r) <= 5)
    for repo, hits in sorted(by_repo.items()):
        print(f"  {repo:<20} top-5 {sum(hits)}/{len(hits)}")
