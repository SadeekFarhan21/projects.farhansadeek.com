"""Rank the repository's source files and symbols against an issue description.

Usage (inside the task container):
    python3 localize.py "<issue text>" [--root /workspace] [--top 10]

Standard library only: the sandbox is offline and has no extra packages. The ranking is BM25
over identifier tokens, with each file scored on its path, its symbol names and its body, so a
class or function named in the issue pulls its file to the top even when the body is long.
"""

from __future__ import annotations

import argparse
import ast
import math
import re
from collections import Counter
from pathlib import Path

# Top-level folders that hold tooling or demos rather than library code. Fixes almost never land
# there, but their files are long and keyword-rich, so they get a fixed down-weight.
AUX_DIRS = {"scripts", "benchmarks", "examples", "docs", "tools"}
AUX_WEIGHT = 0.3
SKIP_DIRS = {".git", "__pycache__", "build", "dist", ".tox", ".venv", "venv", "node_modules"}
STOPWORDS = set("""
a an and are as at be but by can do does for from has have if in into is it its may not of on or
should so than that the their then there these this to was we were when where which while will
with would you your i im ive dont doesnt cant get got use used using also just like one would
""".split())


def tokenize(text: str) -> list[str]:
    """Split on non-alphanumerics, then camelCase and snake_case, lowercased."""
    out = []
    for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text):
        parts = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", word)
        for p in [word.lower(), *(x.lower() for x in parts)]:
            if len(p) > 1 and p not in STOPWORDS:
                out.append(p)
    return out


def is_test_path(rel: str) -> bool:
    parts = rel.split("/")
    name = parts[-1]
    return (name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
            or any(p in ("tests", "test", "testing") for p in parts[:-1]))


def collect(root: Path) -> list[tuple[str, str, list[str]]]:
    """(relative path, source, symbol names) for every non-test .py file."""
    files = []
    for path in root.rglob("*.py"):
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts) or is_test_path(rel):
            continue
        try:
            src = path.read_text(errors="ignore")
        except OSError:
            continue
        symbols = []
        try:
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    symbols.append(node.name)
        except (SyntaxError, ValueError):
            pass
        files.append((rel, src, symbols))
    return files


def bm25(query: list[str], docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> list[float]:
    n = len(docs)
    avg = sum(len(d) for d in docs) / max(n, 1)
    df = Counter(t for d in docs for t in set(d))
    q = Counter(query)
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for term, qtf in q.items():
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            s += qtf * idf * tf[term] * (k1 + 1) / (tf[term] + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores


def rank_files(issue: str, root: Path) -> list[tuple[str, float]]:
    files = collect(root)
    query = tokenize(issue)
    # Path and symbol tokens are repeated so they outweigh incidental mentions in long bodies.
    path_sym = [tokenize(rel) * 3 + tokenize(" ".join(syms)) * 2 for rel, _, syms in files]
    body = [tokenize(src) for _, src, _ in files]
    s_meta, s_body = bm25(query, path_sym), bm25(query, body)
    combined = []
    for i, (rel, _, _) in enumerate(files):
        weight = AUX_WEIGHT if rel.split("/")[0] in AUX_DIRS else 1.0
        combined.append((rel, weight * (s_meta[i] + s_body[i])))
    return sorted(combined, key=lambda x: -x[1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("issue")
    ap.add_argument("--root", default="/workspace")
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args()
    for rel, score in rank_files(args.issue, Path(args.root))[: args.top]:
        print(f"{score:7.2f}  {rel}")


if __name__ == "__main__":
    main()
