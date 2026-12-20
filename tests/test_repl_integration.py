"""Talks to a real Lean REPL. Skipped unless REPL_EXE and LEAN_PROJECT are set (the CI sets them)."""
import os

import pytest

from tacticsft.repl import LeanREPL, open_theorem, step
from tacticsft.search import best_first

pytestmark = pytest.mark.skipif(
    not (os.environ.get("REPL_EXE") and os.environ.get("LEAN_PROJECT")), reason="needs a built Lean REPL and a Mathlib project"
)

HEADER = "import Mathlib\nopen Nat Real\n"


@pytest.fixture(scope="module")
def repl():
    r = LeanREPL(os.environ["REPL_EXE"], os.environ["LEAN_PROJECT"], timeout=600)
    yield r
    r.close()


def test_one_step_proof(repl):
    sid, goal = open_theorem(repl, HEADER, "theorem t1 : (2 : ℕ) + 2 = 4")
    assert "⊢" in goal
    assert step(repl, sid, "norm_num")[0] == "done"
    assert step(repl, sid, "exact rfl")[0] == "done"
    assert step(repl, sid, "simp_all_nonsense")[0] == "error"
    assert step(repl, sid, "sorry")[0] == "error"


def test_two_goals(repl):
    sid, _ = open_theorem(repl, HEADER, "theorem t2 (p q : Prop) (hp : p) (hq : q) : p ∧ q")
    kind, sid2, goal = step(repl, sid, "constructor")
    assert kind == "ok" and goal.count("⊢") == 2
    kind, sid3, goal = step(repl, sid2, "exact hp")
    assert kind == "ok" and goal.count("⊢") == 1
    assert step(repl, sid3, "exact hq")[0] == "done"


def test_search_with_scripted_proposals(repl):
    sid, goal = open_theorem(repl, HEADER, "theorem t3 (p q : Prop) (hp : p) (hq : q) : p ∧ q")
    proposals = lambda g: [("simp", -0.1), ("exact hq", -0.2), ("constructor", -0.3), ("exact hp", -0.4)]
    res = best_first(repl, sid, goal, proposals, max_expansions=20)
    assert res.solved and res.proof[0] in ("simp", "constructor")


def test_statement_that_does_not_elaborate(repl):
    assert open_theorem(repl, HEADER, "theorem t4 : Nat.no_such_function 3 = 3") is None
