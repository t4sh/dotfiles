# Generated report locations

Load when generating temporary review reports or screenshots indexes.

For Codex-generated reports, audits, screenshots indexes, HTML summaries, and similar temporary review artifacts:

- Prefer `/private/tmp/<app>-reports/` as the default output directory, where `<app>` is the repo, product, or task slug such as `neo`, `lab-sites`, or `dotfiles`.
- Keep generated reports outside the source repo unless the user explicitly asks to commit or preserve the artifact with the project.
- Use a skill-specified, project-specified, or user-specified path when one is given, but favor the stable app report directory when instructions only say "temp" or leave the location open.
- Include the final absolute path in the handoff so the report can be reopened without searching through per-session macOS temp folders.
