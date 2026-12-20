"""Tactic accuracy on held-out LeanDojo pairs, for the base model and for base + adapter.

    python -m tacticsft.eval_tactic --adapter runs/qwen05/adapter --examples 300
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from .data import load_split
from .generate import load, propose
from .metrics import exact_match, head_match


def evaluate(tok, model, examples, device) -> dict:
    em = hm = 0
    for ex in examples:
        pred = propose(tok, model, ex["state"], device=device)[0][0]
        em += exact_match(pred, ex["tactic"])
        hm += head_match(pred, ex["tactic"])
    n = len(examples)
    return {"n": n, "exact_match": em / n, "tactic_name_match": hm / n}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-0.5B")
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--examples", type=int, default=300)
    ap.add_argument("--out", default="results/tactic_accuracy.json")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()
    examples = load_split("test", args.examples)
    result = {}
    for name, adapter in (("base", None), ("finetuned", args.adapter)):
        tok, model = load(args.base, adapter, args.device)
        result[name] = evaluate(tok, model, examples, args.device)
        print(name, result[name], flush=True)
        del model
    Path(args.out).parent.mkdir(exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
