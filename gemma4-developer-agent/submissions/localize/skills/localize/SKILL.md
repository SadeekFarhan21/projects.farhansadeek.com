---
name: localize
description: Ranks the repository's source files by how well they match the issue. Run it first, before reading any file, to find where the fix belongs.
---

# Localize the fix

Run the script with the issue text, or its key parts (class and function names, error
messages, file names, short quoted phrases), as one string:

```
run_skill_script(skill_name="localize", file_path="scripts/localize.py",
                 args=["<issue text or key phrases>", "--top", "10"])
```

It prints the 10 best-matching non-test source files under /workspace, best first, with a score.
Read the top files with `read_file` before searching anywhere else. Fixes almost always live in
the library package (for example `fastapi/`, `rich/`, `src/httpx/`, `src/requests/`), and for
FastAPI documentation tasks in `docs_src/`. Treat files under `scripts/`, `benchmarks/` and
`examples/` as unlikely.
