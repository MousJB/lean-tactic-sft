"""State -> tactic data in the LeanDojo Benchmark 4 format."""
from __future__ import annotations

MAX_STATE_CHARS = 1800
PROMPT = "[GOAL]\n{state}\n[PROOFSTEP]\n"


def truncate_state(state: str, max_chars: int = MAX_STATE_CHARS) -> str:
    """Long states start with dozens of instance hypotheses and end with the goal. Keep the end."""
    if len(state) <= max_chars:
        return state
    cut = state[-max_chars:]
    nl = cut.find("\n")  # start on a line boundary
    return "...\n" + (cut[nl + 1 :] if 0 <= nl < 200 else cut)


def make_prompt(state: str) -> str:
    return PROMPT.format(state=truncate_state(state.strip()))


def encode_example(tokenizer, state: str, tactic: str, max_len: int = 768) -> dict | None:
    """Tokenise prompt + tactic. Loss is computed on the tactic and the end token only."""
    prompt_ids = tokenizer(make_prompt(state), add_special_tokens=False)["input_ids"]
    tactic_ids = tokenizer(tactic.strip(), add_special_tokens=False)["input_ids"] + [tokenizer.eos_token_id]
    if len(prompt_ids) + len(tactic_ids) > max_len:
        return None
    return {
        "input_ids": prompt_ids + tactic_ids,
        "labels": [-100] * len(prompt_ids) + tactic_ids,
    }


def collate(batch: list[dict], pad_id: int) -> dict:
    import torch

    n = max(len(b["input_ids"]) for b in batch)
    ids = torch.full((len(batch), n), pad_id, dtype=torch.long)
    labels = torch.full((len(batch), n), -100, dtype=torch.long)
    mask = torch.zeros((len(batch), n), dtype=torch.long)
    for i, b in enumerate(batch):
        k = len(b["input_ids"])
        ids[i, :k] = torch.tensor(b["input_ids"])
        labels[i, :k] = torch.tensor(b["labels"])
        mask[i, :k] = 1
    return {"input_ids": ids, "labels": labels, "attention_mask": mask}


def load_split(split: str, limit: int, dataset: str = "cat-searcher/leandojo-benchmark-4-random-sft") -> list[dict]:
    """First `limit` (state, tactic) pairs of a split, streamed so nothing big is downloaded."""
    from datasets import load_dataset

    ds = load_dataset(dataset, split=split, streaming=True)
    out = []
    for row in ds:
        if row["state"] and row["tactic"]:
            out.append({"state": row["state"], "tactic": row["tactic"]})
        if len(out) >= limit:
            break
    return out
