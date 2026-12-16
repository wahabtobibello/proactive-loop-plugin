#!/usr/bin/env python3
"""Antigravity PreInvocation hook: reset state on turn 0 and inject pending post-edit errors."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    atomic_write_json,
    default_turn_state,
    diagnostics_path,
    emit_json,
    is_disabled,
    load_profile,
    read_json,
    read_stdin_json,
    turn_state_path,
)


def main() -> int:
    try:
        profile = load_profile()
        if is_disabled(profile):
            emit_json({})
            return 0

        payload = read_stdin_json()
        inv_num = payload.get("invocationNum", -1)
        state_file = turn_state_path(payload)
        diag_file = diagnostics_path(payload)

        if inv_num == 0:
            atomic_write_json(state_file, default_turn_state())
            if diag_file.exists():
                diag_file.unlink()
            emit_json({})
            return 0

        diags = read_json(diag_file, [])
        if diag_file.exists():
            diag_file.unlink()

        if isinstance(diags, list) and diags:
            lines = ["[proactive-loop] Post-edit syntax/lint check failed; fix before continuing:"]
            for item in diags[:5]:
                f = item.get("file", "?")
                chk = item.get("checker", "check")
                err = str(item.get("error", "")).strip()
                lines.append(f"- {f} ({chk}): {err}")
            emit_json(
                {
                    "injectSteps": [
                        {
                            "systemMessage": {
                                "systemMessage": "\n".join(lines),
                            }
                        }
                    ]
                }
            )
            return 0

        emit_json({})
    except Exception:
        emit_json({})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
