# lean-tactic-sft

Teach a small model to propose the next Lean 4 tactic, then use it to search for proofs.

In Lean, a proof is a series of steps. Each step starts from a *state* (the hypotheses and the goal left to prove) and applies a *tactic* (`simp`, `ring`, `induction n`...). This repo fine-tunes a language model on (state → tactic) pairs and measures it in two ways.

## Pipeline

1. **Data**: LeanDojo Benchmark 4, random split, as published in `cat-searcher/leandojo-benchmark-4-random-sft` on Hugging Face. Streamed, so only the first N examples are downloaded. Prompt format: `[GOAL]\n<state>\n[PROOFSTEP]\n`. Long states (dozens of instance hypotheses) are cut from the top so the goal is always kept.
2. **Fine-tuning**: LoRA (rank 16, all attention and MLP projections) on `Qwen/Qwen2.5-0.5B` with PEFT. The loss covers the tactic tokens only, not the prompt. The loop is plain PyTorch: fp16 autocast, `GradScaler`, gradient accumulation, linear decay (`tacticsft/train.py`).
3. **Tactic accuracy** (`tacticsft.eval_tactic`): greedy tactic on held-out test states, compared with the human tactic. Reported as exact match and as "same tactic name" (`rw [foo]` vs `rw [bar]`). Base model against base + adapter.
4. **miniF2F solved** (`tacticsft.prove`): best-first proof search against a real Lean REPL. The model samples 8 tactics for the open goal, the REPL runs them, and the search keeps expanding the state with the best cumulative log-probability. A problem counts as solved when the REPL reports no goals left. `sorry` and `admit` are refused. 40 problems, the same subset as [lean-proof-repair-agent](https://github.com/MousJB/lean-proof-repair-agent) (statements from the Lean 4 port in DeepSeek-Prover-V1.5).

Everything above runs on a free Colab GPU: see `notebooks/colab.ipynb`.

## What is tested

`pytest` runs without a GPU or Lean: prompt cutting, that the loss mask covers only the tactic, padding, the metrics, the search (best-first order, repeated goals are skipped, budget and depth limits) against a fake REPL, and a LoRA training loop on a tiny random Qwen2 (the loss goes down).

The CI also builds the real Lean REPL on the pinned Lean version and runs the client and the search against it with Mathlib (`tests/test_repl_integration.py`): one-step proofs, a two-goal proof, rejection of bad tactics and of `sorry`, and a statement that does not elaborate.

## Results

**Not run yet.** The fine-tuning and the miniF2F search need a GPU session, and no numbers are made up here. `results/tactic_accuracy.json` and `results/minif2f.json` are written by the two evaluation scripts.

Expect low numbers on miniF2F. A 0.5B model with a short search budget will solve the easiest problems only, and with 40 problems a gap of a few problems between base and fine-tuned is within noise.
