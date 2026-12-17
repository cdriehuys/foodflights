# Rules for Claude

## Documentation

- Reference docs (README, CLAUDE.md, docs under `experiments/` etc.) describe the project as it is now: "The project uses Django", not "Switched to Django from FastAPI on 2026-12-14".
- When something changes, rewrite the affected text to state the current situation. Don't add changelog-style notes, dates of changes, or "previously…" remarks. Git history keeps the past.
- Exception: decision records in `docs/decisions/` are point-in-time records. Don't rewrite an accepted ADR's body; supersede it with a new one (see `docs/decisions/README.md`).
- When a long-term decision is made whose reasoning wouldn't be clear from the code or git history, propose writing an ADR for it.

## Issues

- Work is tracked in GitHub issues; use the `gh` CLI.
- Issue types: **Task** for a piece of work, **Bug** for a defect, **Feature** for an epic.
- An epic groups related issues as native sub-issues. Epics are optional: a standalone issue is fine.
- Record ordering with native issue dependencies ("blocked by"), not by writing dependencies in the issue body.
- `gh issue create` can't set the issue type, sub-issues or dependencies; use the REST API through `gh api` (`issues` with a `type` field, `issues/{n}/sub_issues`, `issues/{n}/dependencies/blocked_by`). Those endpoints take the issue's database `id`, not its number.

## Git

- Never create commits, amend, rebase, reset, merge, tag, push, stash, or otherwise change git history or refs. The user does all of that.
- Allowed: read-only commands (`git status`, `git diff`, `git log`, `git show`, `git blame`, etc.) and `git rm` on files that are already tracked.
