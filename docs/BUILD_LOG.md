# Build log

Entries accompany the commit they describe. Commands run from the repository root.

### docs: record the review workflow and architecture decisions
- What: Added `AGENTS.md`, `docs/DECISIONS.md`, and this build log.
- Why: Preserve small-commit review rules and Docker/provider independence for any
  contributor or coding assistant. Separate planned features from implemented ones.
- How to check: `git diff --check`; read the working agreement and decision notes.
  Documentation only; no executable application exists at this commit.
