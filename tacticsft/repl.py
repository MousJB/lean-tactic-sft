"""Client for the Lean REPL (https://github.com/leanprover-community/repl) in tactic mode.

The REPL reads JSON commands separated by a blank line and answers the same way.
"""
from __future__ import annotations

import json
import queue
import subprocess
import threading
from pathlib import Path


class ReplError(RuntimeError):
    pass


class LeanREPL:
    def __init__(self, repl_exe: str | Path, project_dir: str | Path, timeout: float = 60.0):
        self.timeout = timeout
        self.proc = subprocess.Popen(
            ["lake", "env", str(repl_exe)],
            cwd=str(project_dir),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _send(self, payload: dict) -> dict:
        self.proc.stdin.write(json.dumps(payload) + "\n\n")
        self.proc.stdin.flush()
        buf = []
        while True:
            try:
                line = self._lines.get(timeout=self.timeout)
            except queue.Empty:
                self.close()
                raise ReplError(f"no answer from the REPL within {self.timeout}s")
            if line is None:
                raise ReplError("the REPL exited")
            if line.strip() == "" and buf:
                break
            buf.append(line)
        return json.loads("".join(buf))

    def command(self, cmd: str) -> dict:
        return self._send({"cmd": cmd})

    def tactic(self, proof_state: int, tactic: str) -> dict:
        return self._send({"tactic": tactic, "proofState": proof_state})

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()


def open_theorem(repl, header: str, statement: str) -> tuple[int, str] | None:
    """Load `statement := by sorry`. Returns (proofState id, goal text) or None if it does not elaborate."""
    res = repl.command(f"{header.rstrip()}\n\n{statement} := by sorry")
    if any(m.get("severity") == "error" for m in res.get("messages", [])):
        return None
    sorries = res.get("sorries", [])
    if not sorries:
        return None
    return sorries[0]["proofState"], sorries[0]["goal"]


def step(repl, proof_state: int, tactic: str):
    """Apply one tactic. Returns ('error', None, None) | ('done', None, None) | ('ok', new_state, goal_text)."""
    if "sorry" in tactic or "admit" in tactic:
        return "error", None, None
    res = repl.tactic(proof_state, tactic)
    msgs = res.get("messages", [])
    if "message" in res and "proofState" not in res:  # REPL-level error
        return "error", None, None
    if any(m.get("severity") == "error" for m in msgs) or any("sorry" in m.get("data", "") for m in msgs):
        return "error", None, None
    goals = res.get("goals")
    if goals is None:
        return "error", None, None
    if not goals:
        return "done", None, None
    return "ok", res["proofState"], "\n\n".join(goals)
