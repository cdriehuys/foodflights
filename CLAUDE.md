# Rules for Claude

## Documentation

- Reference docs (README, CLAUDE.md, docs under `experiments/` etc.) describe the project as it is now: "The project uses Django", not "Switched to Django from FastAPI on 2026-12-14".
- When something changes, rewrite the affected text to state the current situation. Don't add changelog-style notes, dates of changes, or "previously…" remarks. Git history keeps the past.

## Git

- Never create commits, amend, rebase, reset, merge, tag, push, stash, or otherwise change git history or refs. The user does all of that.
- Allowed: read-only commands (`git status`, `git diff`, `git log`, `git show`, `git blame`, etc.) and `git rm` on files that are already tracked.
