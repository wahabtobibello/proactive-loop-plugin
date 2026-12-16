# proactive-loop-plugin

A native [Google Antigravity](https://antigravity.google/) plugin implementing deterministic **loop engineering** — verification gates, fast syntax feedback, three-tier command guardrails, and concise behavioral initiative rules.

## Architecture

| Component | File | Behavior |
| :--- | :--- | :--- |
| **`PreToolUse`** | `scripts/pre_tool_guard.py` | Three-tier `run_command` policy: hard `deny` catastrophic/lockout ops, `force_ask` high-blast-radius mutations, strictly tokenized `allow` for read-only & local test commands, `{}` passthrough otherwise. |
| **`PostToolUse`** | `scripts/post_tool_track.py` | Tracks edited code files and passing verification commands per turn; runs `<2s` syntax checks (`.json`, `.py`, `.sh`, `.yaml`, `.js` + optional `.agents/verify.json` `fastLint`). Always emits `{}`. |
| **`PreInvocation`** | `scripts/pre_invocation_inject.py` | Resets per-turn state at `invocationNum == 0` and injects queued syntax/lint errors once via `injectSteps`. |
| **`Stop`** | `scripts/stop_verify.py` | Hybrid verification gate: executes `.agents/verify.json` / `.agents/verify.sh` if present, or forces at most 1 continuation when code was edited without post-edit verification (`maxStopRetries: 2`). |
| **Rules** | `rules/AGENTS.md` | Always-on *fix-in-scope, flag-adjacent* initiative rules. |
| **Skill** | `skills/loop-setup/SKILL.md` | On-demand guide for `.agents/verify.json`, `PROGRESS.md`, and host profiles. |

## Installation

1. Clone directly into your Antigravity plugins directory:
   ```bash
   git clone https://github.com/wahabtobibello/proactive-loop-plugin.git \
     ~/.gemini/config/plugins/proactive-loop-plugin
   ```
2. Copy a host profile template (kept untracked via `.gitignore`):
   ```bash
   # macOS / workstation:
   cp ~/.gemini/config/plugins/proactive-loop-plugin/profiles/workstation.example.json \
      ~/.gemini/config/plugins/proactive-loop-plugin/profile.local.json

   # Linux server / VPS (enables firewall/SSH/daemon lockout denies):
   cp ~/.gemini/config/plugins/proactive-loop-plugin/profiles/linux-server.example.json \
      ~/.gemini/config/plugins/proactive-loop-plugin/profile.local.json
   ```
3. Verify discovery:
   ```bash
   agy plugin validate ~/.gemini/config/plugins/proactive-loop-plugin --strict
   agy plugin list
   ```

## Updating

Because `profile.local.json` is `.gitignore`d, any machine updates cleanly without conflicts:

```bash
git -C ~/.gemini/config/plugins/proactive-loop-plugin pull --ff-only
```

## Per-Repo `.agents/verify.json`

Add `.agents/verify.json` to any repository for deterministic `Stop` verification:

```json
{
  "commands": ["pytest -q"],
  "fastLint": {
    ".py": "ruff check {file}"
  },
  "timeoutSec": 20,
  "alwaysRun": false
}
```

## Testing

```bash
python3 -m unittest discover -s ~/.gemini/config/plugins/proactive-loop-plugin/tests -v
```

## Disable / Bypass

- Per command: `PROACTIVE_LOOP_DISABLED=1`
- Host profile: set `"enabled": false` in `profile.local.json`
- Plugin toggle: `agy plugin disable proactive-loop-plugin`
