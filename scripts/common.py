#!/usr/bin/env python3
"""Shared helpers for proactive-loop-plugin Antigravity lifecycle hooks."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_PROFILE: dict[str, Any] = {
    "enabled": True,
    "profile": "default",
    "maxStopRetries": 2,
    "verifyTimeoutSec": 20,
    "enableSyntaxChecks": True,
    "enableServerGuards": False,
}


def load_profile() -> dict[str, Any]:
    profile = dict(DEFAULT_PROFILE)
    profile_path = PLUGIN_ROOT / "profile.local.json"
    if profile_path.is_file():
        try:
            loaded = json.loads(profile_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                profile.update(loaded)
        except Exception:
            pass
    return profile


def server_guards_enabled(profile: dict[str, Any]) -> bool:
    return bool(profile.get("enableServerGuards") or profile.get("enableValhallaGuards"))


def is_disabled(profile: dict[str, Any] | None = None) -> bool:
    env_flag = os.environ.get("PROACTIVE_LOOP_DISABLED", "").strip().lower()
    if env_flag in {"1", "true", "yes", "on"}:
        return True
    if profile is None:
        profile = load_profile()
    return profile.get("enabled") is False


def read_stdin_json() -> dict[str, Any]:
    try:
        raw = sys.stdin.read().strip()
        if not raw:
            return {}
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def emit_json(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def _safe_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned or "default"


def scratch_dir(payload: dict[str, Any]) -> Path:
    art_dir = str(payload.get("artifactDirectoryPath") or "").strip()
    if art_dir:
        d = Path(art_dir) / "scratch"
    else:
        conv_id = _safe_id(str(payload.get("conversationId") or "default"))
        d = PLUGIN_ROOT / ".state" / conv_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def turn_state_path(payload: dict[str, Any]) -> Path:
    return scratch_dir(payload) / ".proactive_turn_state.json"


def diagnostics_path(payload: dict[str, Any]) -> Path:
    return scratch_dir(payload) / ".proactive_diagnostics.json"


def read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def default_turn_state() -> dict[str, Any]:
    return {
        "editedFiles": [],
        "lastEditTs": 0.0,
        "lastVerifyTs": 0.0,
        "lastVerifyCmd": "",
        "stopRetryCount": 0,
    }


def workspace_roots(payload: dict[str, Any]) -> list[Path]:
    roots: list[Path] = []
    seen: set[str] = set()
    candidates: list[str] = []
    cwd = str(payload.get("cwd") or "").strip()
    if cwd:
        candidates.append(cwd)
    wp = payload.get("workspacePaths")
    if isinstance(wp, list):
        for p in wp:
            if isinstance(p, str) and p.strip():
                candidates.append(p.strip())
    for c in candidates:
        try:
            resolved = str(Path(c).expanduser().resolve())
        except Exception:
            resolved = c
        if resolved not in seen and Path(resolved).is_dir():
            seen.add(resolved)
            roots.append(Path(resolved))
    return roots


def find_verify_manifest(payload: dict[str, Any]) -> tuple[Path | None, dict[str, Any] | None]:
    for root in workspace_roots(payload):
        verify_json = root / ".agents" / "verify.json"
        if verify_json.is_file():
            try:
                data = json.loads(verify_json.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return root, data
            except Exception:
                return root, {"_error": f"Invalid JSON in {verify_json}"}
        verify_sh = root / ".agents" / "verify.sh"
        if verify_sh.is_file():
            return root, {
                "commands": [f"bash {verify_sh}"],
                "timeoutSec": 20,
                "alwaysRun": False,
            }
    return None, None
