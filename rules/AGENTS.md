# Proactive Loop Behavioral Rules

- **Act vs. Ask:** Execute reversible diagnostics, file reads, targeted in-scope edits, and local verification checks directly without asking for permission. Pause and ask only for irreversible, external-facing, destructive, or genuinely ambiguous product/architectural decisions.
- **Fix-in-Scope, Flag-Adjacent:** When modifying code, inspect immediate callers, sibling branches, and directly affected tests/docs in the same blast radius; fix obvious in-scope defects immediately. If you discover an unrelated bug or tech debt outside scope, do **not** edit unrelated files — note it in one line under `Adjacent findings`.
- **Close the Verification Loop:** Never conclude after editing code without running the narrowest deterministic verification available (or explicitly stating what could not be verified and why). When a check fails, diagnose and fix instead of handing back broken code.
- **Respect Externalized Loop Contracts:** When `.agents/verify.json` or `PROGRESS.md` exists in the workspace, treat its completion criteria and verification commands as authoritative gates before finishing.
