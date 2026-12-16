---
name: loop-setup
description: Configure deterministic verification oracles (.agents/verify.json), externalized /goal progress ledgers (PROGRESS.md), and proactive-loop-plugin host profiles (workstation vs linux-server).
---

# Loop Setup Guide

Use this skill when bootstrapping deterministic verification loops in a repository or managing `proactive-loop-plugin` on this machine.

## 1. Repository Verification Oracle (`.agents/verify.json`)

Create `.agents/verify.json` at the workspace root so the `Stop` and `PostToolUse` hooks run deterministic checks instead of generic reminders:

```json
{
  "commands": [
    "pytest -q"
  ],
  "fastLint": {
    ".py": "ruff check {file}",
    ".ts": "npx tsc --noEmit"
  },
  "timeoutSec": 20,
  "alwaysRun": false
}
```

- **`commands`** (`string[]`): Commands executed sequentially by `stop_verify.py` when code files were edited in the turn (or unconditionally when `alwaysRun` is `true`). Keep total runtime under 20s (`timeoutSec` is capped at 25s).
- **`fastLint`** (`object`, optional): Extension-keyed `<3s` lint command run by `post_tool_track.py` right after edits. `{file}` is replaced with the quoted edited path.
- **`alwaysRun`** (`bool`, optional): Defaults to `false` (runs only when code was edited in the current turn).
- Alternatively, place an executable `.agents/verify.sh` script in the repo root.

## 2. Externalized State for `/goal` & Fresh-Context Loops (`PROGRESS.md`)

For multi-iteration tasks, maintain a concise `PROGRESS.md` at the repo root:
- **Goal & Exit Criteria:** Concrete measurable checks (command + expected output).
- **Completed:** Checked items with verified test/command evidence.
- **Next Action:** Single next concrete step so a fresh turn or `/goal` audit resumes immediately without re-reading the whole repo.

## 3. Host Profiles, Updates & Emergency Disable

Host behavior is controlled by an untracked `profile.local.json` inside `<configDir>/plugins/proactive-loop-plugin/` (copied from `profiles/workstation.example.json` or `profiles/linux-server.example.json`):
- **Workstation (`workstation`):** `enableServerGuards: false`
- **Linux server (`linux-server`):** `enableServerGuards: true` (hard-denies `ufw disable|reset`, `iptables -F`, `systemctl stop/disable/mask` on `sshd|ssh|tailscaled|caddy|antigravity-cli-daemon`, and destructive writes to `/etc/ssh/sshd_config*`).

To update from GitHub without touching local host profiles:
```bash
git -C ~/.gemini/config/plugins/proactive-loop-plugin pull --ff-only
```

To bypass hooks for a single command or disable the plugin globally:
- Env var bypass: `PROACTIVE_LOOP_DISABLED=1`
- Toggle off in `profile.local.json`: `"enabled": false`
- Disable plugin completely: `agy plugin disable proactive-loop-plugin`
