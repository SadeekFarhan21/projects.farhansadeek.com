# Instruction-tuning GPT-2

How good can GPT-2 get with instruction tuning, and can a small model make up for its size by
thinking out loud? This project asks both questions with GPT-2 (124M and 355M) and compares it
against Gemma 3 270M, a similar-sized model trained on far more data.

There are two tracks.

**Chat track (notebooks 01–04).** Turn GPT-2 medium into a chat model with supervised fine-tuning
on smol-smoltalk, then score it on IFEval next to Gemma 3 270M base and Gemma 3 270M-it. The aim
is to separate what tuning fixes (following instructions, stopping when done) from what it can't
fix (what the model knows).

**Reasoning track (notebooks 05–07).** Teach GPT-2 small multi-digit addition two ways, as a bare
answer and as a column-by-column trace, from pretrained weights and from random weights. Then
apply GRPO with an exact-match reward. Training covers sums up to 8 digits and the test goes to 12,
so the results also show whether the model learned the procedure or memorized sizes.

## Notebooks

| Notebook | What it does | Where it runs |
|---|---|---|
| `01_load_gpt2` | Loads GPT-2 medium, counts its parameters, shows how it handles questions before any tuning | Mac or Colab |
| `02_chat_template` | Gemma-it on the same prompts, the smol-smoltalk data, chat tokens and template for GPT-2, the loss-masking rule | Mac or Colab |
| `03_sft` | Supervised fine-tuning of GPT-2 medium on 20k conversations | Colab GPU |
| `04_evaluate` | IFEval on all four models, with 24 instruction checkers written out in the notebook | Colab GPU |
| `05_arithmetic_traces` | Problem generator, answer-only and step-by-step formats, the checker, train and test splits | Mac or Colab |
| `06_arithmetic_sft` | Four SFT runs (two formats × pretrained or random weights), accuracy by number of digits | Colab GPU |
| `07_arithmetic_grpo` | GRPO on the step-by-step model, with problem sizes chosen where answers disagree | Colab GPU |

## Running

Run them in order. On Colab, pick a GPU runtime, and add a Hugging Face token under Secrets as
`HF_TOKEN` for the notebooks that load Gemma (02 and 04). Notebooks 03, 06 and 07 save models;
mount Google Drive and point their save folder there, or Colab deletes them when the session ends.

Notebooks 02, 03 and 06 share one open exercise: the masking rule inside `tokenize_conversation`,
which decides which tokens the model is trained to predict.
