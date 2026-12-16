#!/usr/bin/env python3
"""Antigravity PreToolUse hook for run_command: three-tier allow / force_ask / deny guard."""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    emit_json,
    is_disabled,
    load_profile,
    read_stdin_json,
    server_guards_enabled,
)

_DANGEROUS_SHELL_RE = re.compile(r"(`|\$\(|>\(|<\(|>>|>|\r|\n)")

_UNIVERSAL_DENY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?rm\b[^;&|\n]*--no-preserve-root\b"),
        "Blocked destructive rm --no-preserve-root.",
    ),
    (
        re.compile(
            r"(?:^|[;&|]\s*)(?:sudo\s+)?rm\b(?:(?:\s+-[A-Za-z]+)*)\s+(?:/\*(?:\s|$)|/(?:\s|$)|~(?:/\*|\s|$)|\$HOME(?:/\*|\s|$)|\$\{HOME\}(?:/\*|\s|$))"
        ),
        "Blocked catastrophic rm targeting root or home directory.",
    ),
    (
        re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?mkfs(?:\.[A-Za-z0-9_+-]+)?\b"),
        "Blocked filesystem format command (mkfs).",
    ),
    (
        re.compile(r"(?:^|[;&|]\s*)(?:sudo\s+)?dd\b[^;&|\n]*\bof=/dev/(?!null\b)\S+"),
        "Blocked raw device write via dd.",
    ),
    (
        re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"),
        "Blocked fork bomb pattern.",
    ),
    (
        re.compile(
            r"\b(?:curl|wget)\b[^|;\n]*\|\s*(?:sudo\s+)?(?:(?:ba|z|da)?sh|python[0-9.]*)\b"
        ),
        "Blocked remote script pipe-to-shell execution.",
    ),
]

_SERVER_DENY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\bufw\s+(?:disable|reset)\b"),
        "Blocked server firewall disable/reset.",
    ),
    (
        re.compile(r"\bip6?tables\b[^;&|\n]*(?:\s-F\b|\s--flush\b)"),
        "Blocked server iptables flush.",
    ),
    (
        re.compile(
            r"\bsystemctl\b[^;&|\n]*\b(?:stop|disable|mask)\b[^;&|\n]*\b(?:sshd|ssh|tailscaled|caddy|antigravity-cli-daemon)(?:\.service)?\b"
        ),
        "Blocked stopping/disabling critical server daemon.",
    ),
    (
        re.compile(
            r"(?:\b(?:rm|mv|truncate|dd)\b[^;&|\n]*|(?:>|>>|\btee\b)\s*)/etc/ssh/sshd_config"
        ),
        "Blocked destructive modification of /etc/ssh/sshd_config.",
    ),
]

_FORCE_ASK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\bgit\s+push\b[^;&|\n]*(?:\s--force-with-lease\b|\s--force\b|\s-f\b)"),
        "Force-push alters remote git history.",
    ),
    (
        re.compile(r"\bgit\s+reset\b[^;&|\n]*\s--hard\b"),
        "git reset --hard discards uncommitted changes.",
    ),
    (
        re.compile(r"\bgit\s+clean\b[^;&|\n]*\s-[A-Za-z]*f[A-Za-z]*(?:d|x)"),
        "git clean -fd/-fx permanently deletes untracked files.",
    ),
    (
        re.compile(r"\bdocker\s+(?:system\s+prune|volume\s+rm)\b"),
        "Docker prune/volume removal has destructive blast radius.",
    ),
    (
        re.compile(r"\bkubectl\s+(?:delete|apply)\b"),
        "Cluster mutation requires explicit approval.",
    ),
    (
        re.compile(r"\bterraform\s+(?:apply|destroy)\b"),
        "Infrastructure apply/destroy requires explicit approval.",
    ),
    (
        re.compile(r"\bnpm\s+publish\b"),
        "Package publish is irreversible.",
    ),
    (
        re.compile(r"\bsystemctl\b[^;&|\n]*\b(?:restart|stop|reload|disable)\b"),
        "Service lifecycle mutation requires explicit approval.",
    ),
    (
        re.compile(r"(?i)\b(?:drop\s+database|dropDatabase|flushall)\b"),
        "Destructive database operation requires explicit approval.",
    ),
]

_SIMPLE_READ_CMDS = {
    "ls",
    "pwd",
    "which",
    "cat",
    "head",
    "tail",
    "wc",
    "sort",
    "uniq",
    "cut",
    "tr",
    "rg",
    "grep",
    "stat",
    "file",
    "df",
    "du",
    "free",
    "uptime",
    "uname",
    "date",
}

_GIT_READ_SUBCMDS = {"status", "diff", "log", "branch", "show", "rev-parse", "ls-files"}
_GIT_BRANCH_MUTATE_FLAGS = {"-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy"}
_FIND_FORBIDDEN_FLAGS = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"}
_SYSTEMCTL_READ_SUBCMDS = {"status", "is-active", "list-units", "list-timers"}
_JOURNALCTL_MUTATE_FLAGS = {
    "--flush",
    "--rotate",
    "--vacuum-time",
    "--vacuum-size",
    "--vacuum-files",
    "--relinquish-var",
    "--sync",
    "--setup-keys",
    "--update-catalog",
}
_DOCKER_READ_SUBCMDS = {"ps", "logs", "inspect", "images"}
_NPM_SAFE_SCRIPTS = {"lint", "typecheck", "check", "test", "build"}


def _split_shell_segments(cmd: str) -> list[str] | None:
    """Split a command on &&, ||, ;, | outside quotes. Returns None on unsafe syntax."""
    segments: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(cmd)

    while i < n:
        ch = cmd[i]
        if ch == "\\" and not in_single:
            if i + 1 < n:
                buf.append(ch)
                buf.append(cmd[i + 1])
                i += 2
                continue
            return None
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue
        if not in_single and not in_double:
            if ch in {"(", ")"}:
                return None
            if ch == "&":
                if i + 1 < n and cmd[i + 1] == "&":
                    seg = "".join(buf).strip()
                    if not seg:
                        return None
                    segments.append(seg)
                    buf = []
                    i += 2
                    continue
                return None
            if ch == "|":
                seg = "".join(buf).strip()
                if not seg:
                    return None
                segments.append(seg)
                buf = []
                i += 2 if (i + 1 < n and cmd[i + 1] == "|") else 1
                continue
            if ch == ";":
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                i += 1
                continue
        buf.append(ch)
        i += 1

    if in_single or in_double:
        return None
    tail = "".join(buf).strip()
    if tail:
        segments.append(tail)
    return segments if segments else None


def _is_segment_allowed(tokens: list[str]) -> bool:
    if not tokens:
        return False
    exe = Path(tokens[0]).name
    args = tokens[1:]

    if exe in {"env", "printenv"}:
        return False
    if exe in _SIMPLE_READ_CMDS:
        return True
    if exe == "find":
        return not any(tok in _FIND_FORBIDDEN_FLAGS for tok in args)
    if exe == "git":
        if not args:
            return False
        sub = args[0]
        if sub not in _GIT_READ_SUBCMDS:
            return False
        if sub == "branch" and any(tok in _GIT_BRANCH_MUTATE_FLAGS for tok in args[1:]):
            return False
        return True
    if exe == "systemctl":
        non_flags = [a for a in args if not a.startswith("-")]
        return bool(non_flags) and non_flags[0] in _SYSTEMCTL_READ_SUBCMDS
    if exe == "journalctl":
        return not any(tok.split("=", 1)[0] in _JOURNALCTL_MUTATE_FLAGS for tok in args)
    if exe == "docker":
        return bool(args) and args[0] in _DOCKER_READ_SUBCMDS
    if exe == "pytest":
        return True
    if exe in {"python3", "python"}:
        return len(args) >= 2 and args[0] == "-m" and args[1] in {"unittest", "py_compile", "pytest"}
    if exe == "go":
        return bool(args) and args[0] in {"test", "vet"}
    if exe == "npm":
        if args == ["test"] or (args and args[0] == "test"):
            return True
        return len(args) >= 2 and args[0] == "run" and args[1] in _NPM_SAFE_SCRIPTS
    if exe in {"yarn", "pnpm"}:
        return bool(args) and args[0] in {"test", "lint"}
    if exe == "ruff":
        return bool(args) and args[0] == "check"
    if exe == "mypy":
        return True
    if exe == "tsc":
        return "--noEmit" in args
    if exe == "dotnet":
        return bool(args) and args[0] in {"test", "build"}
    if exe == "cargo":
        return bool(args) and args[0] in {"test", "check"}
    if exe in {"bash", "sh"}:
        return len(args) >= 2 and args[0] == "-n"
    if exe == "node":
        return len(args) >= 2 and args[0] == "--check"
    return False


def evaluate_command(cmd: str, enable_server_guards: bool) -> dict[str, str]:
    if not cmd or not cmd.strip():
        return {}

    for pattern, reason in _UNIVERSAL_DENY_PATTERNS:
        if pattern.search(cmd):
            return {"decision": "deny", "reason": reason}

    if enable_server_guards:
        for pattern, reason in _SERVER_DENY_PATTERNS:
            if pattern.search(cmd):
                return {"decision": "deny", "reason": reason}

    for pattern, reason in _FORCE_ASK_PATTERNS:
        if pattern.search(cmd):
            return {"decision": "force_ask", "reason": reason}

    if _DANGEROUS_SHELL_RE.search(cmd):
        return {}

    segments = _split_shell_segments(cmd)
    if not segments:
        return {}

    for seg in segments:
        try:
            tokens = shlex.split(seg)
        except ValueError:
            return {}
        if not _is_segment_allowed(tokens):
            return {}

    return {"decision": "allow"}


def main() -> int:
    try:
        profile = load_profile()
        if is_disabled(profile):
            emit_json({})
            return 0
        payload = read_stdin_json()
        args = payload.get("toolCall", {}).get("args", {})
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        result = evaluate_command(cmd, server_guards_enabled(profile))
        emit_json(result)
    except Exception:
        emit_json({})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
