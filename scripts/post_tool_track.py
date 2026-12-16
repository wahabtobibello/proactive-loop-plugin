#!/usr/bin/env python3
"""Antigravity PostToolUse hook: track code edits/verifications and run <2s syntax checks."""

from __future__ import annotations

import ast
import json
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    atomic_write_json,
    default_turn_state,
    diagnostics_path,
    emit_json,
    find_verify_manifest,
    is_disabled,
    load_profile,
    read_json,
    read_stdin_json,
    turn_state_path,
)

_EDIT_TOOLS = {
    "edit_file",
    "write_file",
    "replace_file_content",
    "multi_replace_file_content",
    "write_to_file",
}

_NON_CODE_SUFFIXES = {".md", ".markdown", ".txt", ".rst", ".adoc"}

_VERIFY_PREFIXES = (
    "pytest",
    "python3 -m unittest",
    "python3 -m py_compile",
    "python3 -m pytest",
    "python -m unittest",
    "python -m py_compile",
    "python -m pytest",
    "go test",
    "go vet",
    "npm test",
    "npm run test",
    "npm run lint",
    "npm run typecheck",
    "npm run check",
    "npm run build",
    "yarn test",
    "yarn lint",
    "pnpm test",
    "pnpm lint",
    "ruff ",
    "mypy",
    "tsc",
    "dotnet test",
    "dotnet build",
    "cargo test",
    "cargo check",
    "make test",
    "make check",
    ".agents/verify.sh",
    "bash .agents/verify.sh",
)


def _is_under(path: Path, parent: str) -> bool:
    if not parent:
        return False
    try:
        path.resolve().relative_to(Path(parent).resolve())
        return True
    except Exception:
        return False


def _run_syntax_check(file_path: Path) -> tuple[str, str] | None:
    suffix = file_path.suffix.lower()
    try:
        if suffix == ".json":
            json.loads(file_path.read_text(encoding="utf-8"))
        elif suffix == ".py":
            ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        elif suffix in {".sh", ".bash", ".zsh"}:
            shell = "bash" if suffix in {".sh", ".bash"} and shutil.which("bash") else "sh"
            res = subprocess.run(
                [shell, "-n", str(file_path)],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if res.returncode != 0:
                return f"{shell} -n", (res.stderr or res.stdout or "syntax error").strip()
        elif suffix in {".yaml", ".yml"}:
            try:
                import yaml  # type: ignore
            except ImportError:
                return None
            yaml.safe_load(file_path.read_text(encoding="utf-8"))
        elif suffix in {".js", ".mjs", ".cjs"}:
            if shutil.which("node"):
                res = subprocess.run(
                    ["node", "--check", str(file_path)],
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if res.returncode != 0:
                    return "node --check", (res.stderr or res.stdout or "syntax error").strip()
    except subprocess.TimeoutExpired:
        return None
    except Exception as exc:
        return f"{suffix} parser", str(exc)
    return None


def _run_fast_lint(file_path: Path, payload: dict[str, Any]) -> tuple[str, str] | None:
    root, manifest = find_verify_manifest(payload)
    if not root or not manifest:
        return None
    fast_lint = manifest.get("fastLint")
    if not isinstance(fast_lint, dict):
        return None
    template = fast_lint.get(file_path.suffix.lower())
    if not isinstance(template, str) or not template.strip():
        return None
    cmd = template.replace("{file}", shlex.quote(str(file_path)))
    try:
        res = subprocess.run(
            cmd,
            shell=True,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res.returncode != 0:
            msg = (res.stderr or res.stdout or f"exit {res.returncode}").strip()
            return f"fastLint ({template})", msg
    except subprocess.TimeoutExpired:
        return None
    except Exception:
        return None
    return None


def _is_verify_command(cmd: str) -> bool:
    stripped = cmd.strip()
    if not stripped:
        return False
    for prefix in _VERIFY_PREFIXES:
        if stripped == prefix.strip() or stripped.startswith(prefix):
            return True
    return ".agents/verify.sh" in stripped


def main() -> int:
    try:
        profile = load_profile()
        if is_disabled(profile):
            emit_json({})
            return 0

        payload = read_stdin_json()
        tool_call = payload.get("toolCall", {})
        tool_name = str(tool_call.get("name") or "")
        args = tool_call.get("args", {}) if isinstance(tool_call.get("args"), dict) else {}

        state_file = turn_state_path(payload)
        state = read_json(state_file, default_turn_state())
        if not isinstance(state, dict):
            state = default_turn_state()

        if tool_name in _EDIT_TOOLS:
            raw_path = str(
                args.get("Path") or args.get("TargetFile") or args.get("file_path") or args.get("path") or ""
            ).strip()
            if raw_path:
                fpath = Path(raw_path).expanduser()
                art_dir = str(payload.get("artifactDirectoryPath") or "").strip()
                if not _is_under(fpath, art_dir) and fpath.suffix.lower() not in _NON_CODE_SUFFIXES:
                    edited = state.get("editedFiles")
                    if not isinstance(edited, list):
                        edited = []
                    norm = str(fpath)
                    if norm not in edited:
                        edited.append(norm)
                    state["editedFiles"] = edited
                    state["lastEditTs"] = time.time()
                    atomic_write_json(state_file, state)

                if profile.get("enableSyntaxChecks", True) and fpath.is_file() and not _is_under(fpath, art_dir):
                    finding = _run_syntax_check(fpath) or _run_fast_lint(fpath, payload)
                    if finding:
                        checker, err = finding
                        diag_file = diagnostics_path(payload)
                        diags = read_json(diag_file, [])
                        if not isinstance(diags, list):
                            diags = []
                        diags.append(
                            {
                                "file": str(fpath),
                                "checker": checker,
                                "error": err[:400],
                            }
                        )
                        atomic_write_json(diag_file, diags)

        elif tool_name == "run_command":
            if not payload.get("error"):
                cmd = str(args.get("CommandLine") or args.get("command") or "")
                if _is_verify_command(cmd):
                    state["lastVerifyTs"] = time.time()
                    state["lastVerifyCmd"] = cmd.strip()[:200]
                    atomic_write_json(state_file, state)

        emit_json({})
    except Exception:
        emit_json({})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
