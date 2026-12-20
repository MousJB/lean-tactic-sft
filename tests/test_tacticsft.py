import pytest
import torch

from tacticsft.data import collate, encode_example, make_prompt, truncate_state
from tacticsft.metrics import exact_match, head, head_match
from tacticsft.repl import step
from tacticsft.search import best_first


class CharTok:
    eos_token_id = 1
    pad_token_id = 0

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": [ord(c) % 200 + 2 for c in text]}


def test_truncate_keeps_goal():
    state = "\n".join(f"inst{i} : Foo" for i in range(500)) + "\n⊢ a = b"
    out = truncate_state(state, 300)
    assert out.startswith("...\n") and out.endswith("⊢ a = b") and len(out) < 330
    assert truncate_state("⊢ a = b", 300) == "⊢ a = b"


def test_prompt_format():
    assert make_prompt("⊢ True") == "[GOAL]\n⊢ True\n[PROOFSTEP]\n"


def test_labels_cover_only_tactic():
    tok = CharTok()
    ex = encode_example(tok, "⊢ True", "trivial")
    n_prompt = len(tok(make_prompt("⊢ True"))["input_ids"])
    assert ex["labels"][:n_prompt] == [-100] * n_prompt
    assert ex["labels"][n_prompt:] == ex["input_ids"][n_prompt:]
    assert ex["input_ids"][-1] == tok.eos_token_id
    assert len(ex["labels"][n_prompt:]) == len("trivial") + 1


def test_too_long_example_is_dropped():
    assert encode_example(CharTok(), "x" * 100, "y" * 100, max_len=50) is None


def test_collate_pads_and_masks():
    b = collate([{"input_ids": [5, 6, 7], "labels": [-100, 6, 7]}, {"input_ids": [5], "labels": [-100]}], pad_id=0)
    assert b["input_ids"].shape == (2, 3)
    assert b["attention_mask"].tolist() == [[1, 1, 1], [1, 0, 0]]
    assert b["labels"][1].tolist() == [-100, -100, -100]


def test_metrics():
    assert exact_match("  simp  [foo]", "simp [foo]")
    assert not exact_match("simp", "simp [foo]")
    assert head("rw [foo] at h") == "rw" and head("nlinarith [sq_nonneg x]") == "nlinarith"
    assert head_match("simp only [a]", "simp")


class FakeREPL:
    """A tiny proof system. State = number of steps still needed; 'good' reduces it, others fail."""

    def __init__(self):
        self.calls = []

    def tactic(self, sid, tactic):
        self.calls.append((sid, tactic))
        if tactic == "good":
            if sid == 1:
                return {"proofState": 99, "goals": []}
            return {"proofState": sid - 1, "goals": [f"goal {sid - 1}"]}
        if tactic == "loop":
            return {"proofState": 50, "goals": [f"goal {sid}"]}  # same goal again
        if tactic == "sorry":
            raise AssertionError("sorry must never reach the REPL")
        return {"messages": [{"severity": "error", "data": "failed"}]}


def test_step_kinds():
    r = FakeREPL()
    assert step(r, 2, "bad") == ("error", None, None)
    assert step(r, 2, "good") == ("ok", 1, "goal 1")
    assert step(r, 1, "good") == ("done", None, None)
    assert step(r, 1, "sorry") == ("error", None, None)
    assert step(r, 1, "exact?") == ("error", None, None)


def test_search_finds_proof_using_scores():
    r = FakeREPL()
    proposals = lambda goal: [("bad", -0.1), ("loop", -0.2), ("good", -0.5)]
    res = best_first(r, 3, "goal 3", proposals, max_expansions=10)
    assert res.solved and res.proof == ["good", "good", "good"]
    # 'loop' leads back to a goal that was already seen, so it is not expanded again
    assert sum(1 for _, t in r.calls if t == "loop") == len(r.calls) // 3


def test_search_respects_budget_and_depth():
    r = FakeREPL()
    res = best_first(r, 100, "goal 100", lambda g: [("good", -0.1)], max_expansions=5)
    assert not res.solved and res.expansions == 5
    res = best_first(FakeREPL(), 10, "goal 10", lambda g: [("good", -0.1)], max_expansions=50, max_depth=3)
    assert not res.solved


def test_train_loop_learns_on_tiny_model():
    pytest.importorskip("transformers")
    pytest.importorskip("peft")
    from transformers import Qwen2Config, Qwen2ForCausalLM

    from tacticsft.train import add_lora, train_loop

    torch.manual_seed(0)
    cfg = Qwen2Config(vocab_size=210, hidden_size=32, intermediate_size=64, num_hidden_layers=2, num_attention_heads=2, num_key_value_heads=2, max_position_embeddings=256)
    model = add_lora(Qwen2ForCausalLM(cfg), 8, 16, 0.0, ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    tok = CharTok()
    pairs = [("⊢ a = a", "rfl"), ("⊢ 1 + 1 = 2", "norm_num"), ("⊢ True", "trivial"), ("h : p\n⊢ p", "exact h")]
    examples = [encode_example(tok, s, t) for s, t in pairs] * 4
    hist = train_loop(model, examples, 0, "cpu", epochs=40, batch_size=4, grad_accum=1, lr=1e-2)
    assert hist[-1] < hist[0] * 0.9
