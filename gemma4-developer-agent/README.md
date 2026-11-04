# Gemma 4 Developer Agent

Entry for Kaggle's [Gemma 4 Developer Agent competition](https://www.kaggle.com/competitions/gemma-4-developer-agent):
post-train Gemma 4 into an offline agent that fixes hidden Python bugs. A task passes only if its
validation tests pass after the agent's patch (SWE-bench style).

## The constraints that shape everything

| | |
|---|---|
| Models | one of `gemma-4-{31b,12b,e4b,e2b}-it-qat-w4a16-ct`, the same base for every agent and sub-agent |
| What we ship | `submission.zip` (at most 3 GiB) holding `agent.yaml`, prompts, skills, sub-agents and PEFT LoRA adapters |
| Eval box | 4x L4 (96 GB), vLLM, 32k context, no internet, 12 hours for about 120 tasks |
| Dev data | 129 public tasks from fastapi, rich, requests and httpx, plus code graphs and embeddings |
| Harness tools | `read_file`, `edit_file`, `write_file`, `run_command`, `submit_patch`, code-graph search |
| Deadlines | accept rules by **25 Nov**, final submission **2 Dec 2026** (UTC); 1 submission per day |
| Bonus | $10k for the best E2B/E4B entry |

With one leaderboard submission a day, the leaderboard can't be the dev loop. The core
infrastructure is a **local replica of the eval on Modal `L4:4`**: same GPUs, same vLLM, same 32k
context, so a dev run's pass rate *and its minutes per task* predict the real one.

## Plan

1. **Data.** Pull the 22 GB dataset into a Modal volume (`step1_download_data.py`). Read the starter
   kit's `agent.yaml` and the sandbox spec before building anything.
2. **Baseline.** Run the starter agent on Modal `L4:4` against a fixed 30-task dev slice with 12B. Record
   pass rate and minutes per task. 12 hours over 120 tasks is 6 minutes per task, total.
3. **Harness before weights.** Prompt and tool work is cheap and lands the same day: a localize ->
   reproduce -> patch -> run tests -> repair loop, using the code-graph tools for localization.
4. **Self-generated trajectories.** Sample k runs per dev task from the base model on Modal and keep
   only the ones whose patch passes the tests (rejection sampling). These come from Gemma itself, so
   they sidestep the open question about training on Claude or GPT trajectories.
5. **More tasks than 129.** Make extra bugs in the same four repos SWE-smith style: mutate a function,
   keep the mutations that break existing tests, and use the test failure as the issue. Hold out
   the original dev tasks for evaluation.
6. **LoRA SFT** on the passing trajectories, trained on the unquantized Gemma 4 weights on an H100,
   then evaluated on the quantized model on `L4:4`. That gap (train bf16, serve w4a16) gets measured,
   not assumed.
7. **Optional RL.** With tests as the reward, GRPO over whole trajectories (the same idea as
   `math-rlvr`, multi-turn). Only if SFT is working by the last week.
8. **Two finals:** the best 12B or 31B agent, and an E4B agent for the small-model bonus.

## What the data and harness look like

- `tasks.jsonl`: 129 tasks (fastapi 67, rich 48, requests 13, httpx 1). Each has the gold `patch`,
  the `test_patch` used for grading, and a problem statement (median 418 characters, no hints).
- The harness (`swegemma` 0.2.11, `adk-submission` 0.2.13, `adk-eval-core`, vLLM 0.19.1, google-adk
  1.36.1) ships as the `metric/gemma-4-developer-agent-wheelhouse` dataset, not with the competition data.
- Each task runs in two containers: A for the agent, B for grading (fresh snapshot, agent patch,
  test files reset, `test_patch`, pytest). Both are 2 vCPU, 4 GiB, no network.
- The harness's `subprocess` sandbox skips installing test dependencies
  (`install_test_dependencies` returns early), so it cannot grade honestly. A faithful copy of the
  scoring run needs real containers.
- The sample submission's adapters are placeholders (rank 4, one layer, `q_proj`/`o_proj`).

## What the gold patches showed

Running every task's gold patch through the harness's own grader (`step2_gold_check.py`) resolves
**52 of 128**: rich 39/48, fastapi 10/66, requests 3/13, httpx 0/1. None of the failures come from
the Modal backend (every exit code is a real pytest result). They come from the public wheel set:

- the harness unpacks the newest version of every small wheel, so fastapi's older commits get
  starlette 1.6, which dropped `on_startup` (27 tasks);
- `inline_snapshot` and `dirty_equals` are not in the wheel set at all (26 tasks);
- the harness skips `pytest_httpbin`, so requests tests that use the `httpbin` fixture error (8);
- bundled `httpx` and `requests` wheels shadow the repo's own package, and pygments/attrs
  differences break rich's rendering tests.

Other competitors report the same failures. Whether Kaggle's scorer shares them is not settled
(it may grade inside the Kaggle notebook image instead). Either way, only the 52 tasks the gold
patch resolves can separate a better agent from a worse one, so they are the dev set
(`dev_split.json`, repos interleaved). The dev set is 75% rich, while the public tasks are half
fastapi.

## Localization, measured without a model

`skills/localize/scripts/localize.py` ranks a repo's non-test files against the issue with BM25
over path, symbol and body tokens. Scored against the files each gold patch edits
(`step4_localization_bench.py`, 128 tasks):

| | rank 1 | top 3 | top 5 | top 10 | top 20 |
|---|---|---|---|---|---|
| BM25 | 37% | 62% | 70% | 80% | 91% |
| + down-weight `scripts/`, `benchmarks/`, `examples/`, `docs/` | 45% | 70% | 77% | 84% | 93% |

Fixes land in the library package or fastapi's `docs_src/` almost every time, yet the tooling
folders took 31 of 129 rank-1 picks before the down-weight.

## Steps

| File | What it does | Hardware |
|---|---|---|
| `step1_download_data.py` | Competition data and harness wheelhouse -> Modal volume | CPU |
| `modal_sandbox.py` | swegemma sandbox backend on Modal Sandboxes (2 vCPU, 4 GiB, no network) | CPU |
| `step2_gold_check.py` | Gold patches through the real grader; writes `dev_split.json` | CPU |
| `step3_run_agent.py` | A submission through the full pipeline: vLLM + Evaluator + sandboxes | 4x L4 |
| `step4_localization_bench.py` | Localizer accuracy against gold-patch files | CPU |
| `validate_submission.py` | adk-submission validation and compile, as the scorer does it | CPU |

Submissions live in `submissions/`: `baseline` (the sample agent on 12B, no adapters, 10 minutes
and 60 tool calls per task) and `localize` (baseline plus the localize skill as its first step).
