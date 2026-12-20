"""Best-first proof search: the model proposes tactics, the REPL says which ones work."""
from __future__ import annotations

import heapq
import itertools
import time
from dataclasses import dataclass, field
from typing import Callable

from .repl import step


@dataclass
class SearchResult:
    solved: bool
    proof: list[str] = field(default_factory=list)
    expansions: int = 0
    seconds: float = 0.0


def best_first(
    repl,
    state_id: int,
    goal: str,
    propose: Callable[[str], list[tuple[str, float]]],
    max_expansions: int = 32,
    max_depth: int = 12,
    time_limit: float = 300.0,
) -> SearchResult:
    """Expand the open goal with the best cumulative log-probability first.

    `propose(goal_text)` returns [(tactic, mean log-prob)]. Goals already seen are skipped.
    """
    t0 = time.time()
    tie = itertools.count()
    heap = [(0.0, next(tie), state_id, goal, [])]
    seen = {goal}
    expansions = 0
    while heap and expansions < max_expansions and time.time() - t0 < time_limit:
        neg, _, sid, g, path = heapq.heappop(heap)
        if len(path) >= max_depth:
            continue
        expansions += 1
        tried = set()
        for tactic, lp in propose(g):
            if not tactic or tactic in tried:
                continue
            tried.add(tactic)
            kind, new_id, new_goal = step(repl, sid, tactic)
            if kind == "done":
                return SearchResult(True, path + [tactic], expansions, time.time() - t0)
            if kind == "ok" and new_goal not in seen:
                seen.add(new_goal)
                heapq.heappush(heap, (neg - lp, next(tie), new_id, new_goal, path + [tactic]))
    return SearchResult(False, [], expansions, time.time() - t0)
