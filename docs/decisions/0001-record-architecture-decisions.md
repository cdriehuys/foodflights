# 0001. Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

FoodFlights is a long-lived personal project worked on in bursts. Some decisions rest on reasoning that the code and git history won't explain later: licence limits on data sources, findings from the data-quality experiment, constraints of the home cluster. The README lists current decisions, but as a summary of the present state it drops the alternatives and the reasons.

## Decision

We will keep architecture decision records in `docs/decisions/`, one Markdown file per decision, following the process in [README.md](README.md). The project README keeps its summary of current decisions and links to ADRs for the reasoning.

## Alternatives considered

- **README only:** stays short and current, but loses the why and the options turned down.
- **Commit messages and PR descriptions:** hard to find later, and scattered across many commits for a single decision.

## Consequences

- The reasoning behind long-term decisions survives and can be found in one place.
- Writing an ADR is a small extra step for significant decisions; small ones still go only in commit messages.
- ADRs are point-in-time records, so they're an exception to the rule that docs describe only the current state. Changes are made by superseding, not editing.
