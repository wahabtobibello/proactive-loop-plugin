#!/usr/bin/env python3
"""Antigravity Stop hook: hybrid .agents/verify.json oracle + unverified-edit gate."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    atomic_write_json,
    default_turn_state,
    emit_json,
    find_verify_manifest,
    is_disabled,
    load_profile,
    read_json,
    read_stdin_json,
    turn_state_path,
)


def _tail(text: str, max_chars: int = 800) -> str:
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return "...\n" + cleaned[-max_chars:]


def main() -> int:
    try:
        profile = load_profile()
        if is_disabled(profile):
            emit_json({})
            return 0

        payload = read_stdin_json()
        if payload.get("terminationReason") != "NO_TOOL_CALL":
            emit_json({})
            return 0
        if payload.get("fullyIdle") is False:
            emit_json({})
            return 0

        state_file = turn_state_path(payload)
        state = read_json(state_file, default_turn_state())
        if not isinstance(state, dict):
            state = default_turn_state()

        max_retries = int(profile.get("maxStopRetries", 2))
        retry_count = int(state.get("stopRetryCount", 0))
        if retry_count >= max_retries:
            emit_json({})
            return 0

        edited_files = state.get("editedFiles") or []
        has_edits = isinstance(edited_files, list) and len(edited_files) > 0

        root, manifest = find_verify_manifest(payload)
        always_run = bool(manifest.get("alwaysRun", False)) if isinstance(manifest, dict) else False

        if not has_edits and not always_run:
            emit_json({})
            return 0

        if root and isinstance(manifest, dict):
            if "_error" in manifest:
                state["stopRetryCount"] = retry_count + 1
                atomic_write_json(state_file, state)
                emit_json(
                    {
                        "decision": "continue",
                        "reason": f"Verification manifest error: {manifest['_error']}. Fix it before finishing.",
                    }
                )
                return 0

            commands = manifest.get("commands") or []
            if isinstance(commands, list) and commands:
                timeout_sec = min(int(manifest.get("timeoutSec", profile.get("verifyTimeoutSec", 20))), 25)
                for cmd in commands:
                    if not isinstance(cmd, str) or not cmd.strip():
                        continue
                    try:
                        res = subprocess.run(
                            cmd,
                            shell=True,
                            cwd=str(root),
                            capture_output=True,
                            text=True,
                            timeout=timeout_sec,
                        )
                    except subprocess.TimeoutExpired:
                        state["stopRetryCount"] = retry_count + 1
                        atomic_write_json(state_file, state)
                        emit_json(
                            {
                                "decision": "continue",
                                "reason": f"Verification oracle timed out after {timeout_sec}s ({cmd}). Fix or optimize and re-verify before finishing.",
                            }
                        )
                        return 0
                    if res.returncode != 0:
                        output = _tail((res.stderr or "") + "\n" + (res.stdout or ""))
                        state["stopRetryCount"] = retry_count + 1
                        atomic_write_json(state_file, state)
                        emit_json(
                            {
                                "decision": "continue",
                                "reason": f"Verification oracle failed ({cmd}, exit {res.returncode}):\n{output}\nFix the failure and re-verify before finishing.",
                            }
                        )
                        return 0

                emit_json({})
                return 0

        # Branch B: no verify manifest — force at most 1 continuation if code was edited without post-edit verify
        last_edit = float(state.get("lastEditTs", 0.0) or 0.0)
        last_verify = float(state.get("lastVerifyTs", 0.0) or 0.0)
        if has_edits and last_edit > last_verify and retry_count == 0:
            state["stopRetryCount"] = retry_count + 1
            atomic_write_json(state_file, state)
            sample = ", ".join(Path(p).name for p in edited_files[:5])
            if len(edited_files) > 5:
                sample += f" (+{len(edited_files) - 5} more)"
            emit_json(
                {
                    "decision": "continue",
                    "reason": (
                        f"Code files were modified ({sample}) without a subsequent passing verification run in this turn. "
                        "Run the narrowest relevant test, lint, typecheck, or syntax check (or state explicitly what could not be verified and why) before concluding."
                    ),
                }
            )
            return 0

        emit_json({})
    except Exception:
        emit_json({})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
