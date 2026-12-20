"""How many miniF2F problems does the model solve? Run it for the base model and the adapter.

    python -m tacticsft.prove --adapter runs/qwen05/adapter --repl ../repl/.lake/build/bin/repl --project ../mathlib-project
"""
from __future__ import annotations

import argparse
import json
from functools import partial
from pathlib import Path

import torch

from .generate import load, propose
from .repl import LeanREPL, open_theorem
from .search import best_first

ROOT = Path(__file__).resolve().parent.parent


def prove_all(problems, header, repl, propose_fn, **search_kw) -> list[dict]:
    rows = []
    for p in problems:
        opened = open_theorem(repl, header, p["statement"])
        if opened is None:
            rows.append({"name": p["name"], "solved": False, "error": "statement did not load"})
            continue
        sid, goal = opened
        res = best_first(repl, sid, goal, propose_fn, **search_kw)
        rows.append({"name": p["name"], "solved": res.solved, "proof": res.proof, "expansions": res.expansions, "seconds": round(res.seconds, 1)})
        print(p["name"], "solved" if res.solved else "failed", res.proof, flush=True)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="Qwen/Qwen2.5-0.5B")
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--repl", required=True, help="path to the built repl executable")
    ap.add_argument("--project", required=True, help="Lean project with Mathlib built")
    ap.add_argument("--samples", type=int, default=8)
    ap.add_argument("--temperature", type=float, default=0.8)
    ap.add_argument("--max-expansions", type=int, default=32)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = ap.parse_args()

    problems = json.loads((ROOT / "data" / "minif2f_subset.json").read_text(encoding="utf-8"))[: args.limit]
    header = (ROOT / "data" / "HEADER.lean").read_text(encoding="utf-8")
    results = {}
    for name, adapter in (("base", None), ("finetuned", args.adapter)):
        tok, model = load(args.base, adapter, args.device)
        fn = partial(propose, tok, model, n=args.samples, temperature=args.temperature, device=args.device)
        repl = LeanREPL(args.repl, args.project)
        try:
            rows = prove_all(problems, header, repl, fn, max_expansions=args.max_expansions)
        finally:
            repl.close()
        results[name] = {"solved": sum(r["solved"] for r in rows), "total": len(rows), "rows": rows}
        print(name, results[name]["solved"], "/", results[name]["total"], flush=True)
        del model
    out = ROOT / "results" / "minif2f.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
