import re


def normalize(tactic: str) -> str:
    return re.sub(r"\s+", " ", tactic.strip())


def exact_match(pred: str, gold: str) -> bool:
    return normalize(pred) == normalize(gold)


def head(tactic: str) -> str:
    """The tactic name: 'rw [foo] at h' -> 'rw'."""
    m = re.match(r"[^\s\[\(\{]+", normalize(tactic))
    return m.group(0) if m else ""


def head_match(pred: str, gold: str) -> bool:
    return head(pred) == head(gold)
