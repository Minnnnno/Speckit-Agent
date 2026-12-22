"""Runs one turn of Claude Code without a terminal. Every agent in the app goes through here."""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable

MODEL = os.environ.get("INTAKE_MODEL")  # optional, e.g. claude-sonnet-5-5
# Several people can use the app at once. Extra runs wait for a free place, so the computer is not overloaded.
MAX_RUNS = max(1, int(os.environ.get("INTAKE_MAX_RUNS", "3")))
_places = threading.BoundedSemaphore(MAX_RUNS)


def find_claude() -> str:
    env = os.environ.get("CLAUDE_BIN")
    if env and Path(env).exists():
        return env
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    home = Path.home()
    pats = [
        str(home / ".vscode" / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / "claude.exe"),
        str(home / ".vscode" / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / "claude"),
        str(home / ".local" / "bin" / "claude"),
    ]
    found = [p for pat in pats for p in glob.glob(pat)]
    if not found:
        raise RuntimeError("Claude Code was not found. Set CLAUDE_BIN to the claude executable.")

    def ver(p: str):
        m = re.search(r"claude-code-(\d+)\.(\d+)\.(\d+)", p)
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)

    return sorted(found, key=ver)[-1]


def describe_tool(name: str, args: dict) -> str:
    p = args.get("file_path") or args.get("path") or args.get("pattern") or ""
    p = str(p).replace("\\", "/")
    p = p.split("/workspace/")[-1] if "/workspace/" in p else p
    if name == "Read":
        return f"Reading {p}"
    if name == "Write":
        return f"Writing {p}"
    if name == "Edit":
        return f"Updating {p}"
    if name in ("Glob", "Grep"):
        return f"Searching for {p}"
    if name in ("PowerShell", "Bash"):
        m = re.search(r"([\w-]+\.ps1)", str(args.get("command", "")))
        return f"Running {m.group(1)}" if m else "Running a command"
    if name == "Skill":
        return f"Using skill {args.get('skill', '')}"
    return f"Using {name}"


def kill_tree(proc: subprocess.Popen):
    """Stop Claude Code and whatever it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, stdin=subprocess.DEVNULL)
    else:
        proc.kill()


def run(prompt: str, cwd: Path, log_file: Path, system: str, tools: str, timeout: int, log: Callable[[str], None],
        resume: str | None = None, env: dict | None = None, mcp: Path | None = None,
        on_start: Callable[[subprocess.Popen], None] = lambda p: None,
        on_session: Callable[[str], None] = lambda s: None) -> dict:
    """Returns {"text", "session", "cost"}. Raises RuntimeError with a message for the person."""
    as_argument = prompt.startswith("/")  # slash commands. Other prompts go through stdin, which has no length limit.
    cmd = [find_claude(), "-p", *([prompt] if as_argument else []), "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--strict-mcp-config",
           "--allowedTools", tools, "--disallowedTools", "WebFetch,WebSearch", "--append-system-prompt", system]
    if MODEL:
        cmd += ["--model", MODEL]
    if mcp:  # with --strict-mcp-config, only the servers in this file
        cmd += ["--mcp-config", str(mcp)]
    if resume:
        cmd += ["--resume", resume]
    full_env = {**os.environ, **(env or {})}
    full_env.pop("CLAUDECODE", None)

    if not _places.acquire(blocking=False):
        log("Waiting for a free place: other agents are running")
        _places.acquire()
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL if as_argument else subprocess.PIPE, env=full_env,
                                text=True, encoding="utf-8", errors="replace")
        on_start(proc)
        timed_out = threading.Event()

        def expire():
            timed_out.set()
            kill_tree(proc)

        timer = threading.Timer(timeout, expire)
        timer.daemon = True
        timer.start()
        stderr: list[str] = []
        threading.Thread(target=lambda: stderr.extend(proc.stderr), daemon=True).start()
        out, ok = {"text": "", "session": resume, "cost": 0.0}, False
        try:
            if not as_argument:
                try:
                    proc.stdin.write(prompt)
                    proc.stdin.close()
                except OSError:
                    pass  # it stopped early: the reason is in stderr
            with log_file.open("a", encoding="utf-8") as raw:
                for line in proc.stdout:
                    raw.write(line)
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    kind = ev.get("type")
                    if kind == "system" and ev.get("session_id"):
                        out["session"] = ev["session_id"]
                        on_session(ev["session_id"])
                    elif kind == "assistant":
                        for c in ev.get("message", {}).get("content", []):
                            if c.get("type") == "tool_use":
                                log(describe_tool(c.get("name", ""), c.get("input") or {}))
                    elif kind == "result":
                        out["text"] = ev.get("result") or ""
                        out["session"] = ev.get("session_id") or out["session"]
                        # A running total for the whole conversation, not the cost of this turn.
                        out["cost"] = round(float(ev.get("total_cost_usd") or 0), 4)
                        ok = not ev.get("is_error")
                        if ev.get("permission_denials"):
                            log(f"{len(ev['permission_denials'])} tool request(s) were refused by the safety settings")
            proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                kill_tree(proc)
        if timed_out.is_set():
            raise RuntimeError(f"This step took longer than {timeout // 60} minutes and was stopped.")
        if not ok:
            raise RuntimeError(out["text"] or "".join(stderr)[-600:] or f"Claude Code stopped with exit code {proc.returncode}.")
        return out
    finally:
        _places.release()
