"""Tactic generation shared by the evaluation and the proof search."""
from __future__ import annotations

import torch

from .data import make_prompt


def load(base: str, adapter: str | None, device: str):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(adapter or base)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(base, torch_dtype=torch.float16 if device.startswith("cuda") else torch.float32)
    if adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter)
    return tok, model.to(device).eval()


def clean(text: str) -> str:
    """Keep the first line of the continuation: one tactic."""
    return text.strip().split("\n")[0].strip()


@torch.no_grad()
def propose(tok, model, state: str, n: int = 1, temperature: float = 0.0, max_new: int = 64, device: str = "cpu"):
    """Returns a list of (tactic, mean log-prob). Greedy when temperature is 0, otherwise n samples."""
    ids = tok(make_prompt(state), return_tensors="pt", add_special_tokens=False).to(device)
    kw = dict(max_new_tokens=max_new, pad_token_id=tok.pad_token_id, return_dict_in_generate=True, output_scores=True)
    if temperature > 0:
        kw.update(do_sample=True, temperature=temperature, num_return_sequences=n, top_p=0.95)
    else:
        kw.update(do_sample=False)
    out = model.generate(**ids, **kw)
    scores = model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)
    plen = ids["input_ids"].shape[1]
    results = []
    for seq, sc in zip(out.sequences, scores):
        gen = seq[plen:]
        keep = gen != tok.pad_token_id
        keep[-1] = keep[-1] | (gen[-1] == tok.eos_token_id)
        text = clean(tok.decode(gen[keep], skip_special_tokens=True))
        lp = sc[: int(keep.sum())].float().mean().item() if keep.any() else float("-inf")
        results.append((text, lp))
    return results
