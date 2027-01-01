# 30 — Research mode

Activate for research projects and empirical validation work, including work involving third-party personas or data exploration. Use this rule when code is used to test research claims; ordinary debugging and implementation verification follow [Code posture](20-code-posture.md) and [Verification before completion](23-verification.md).

- Treat every claim as provisional until it's checked. Distinguish clearly between what the data shows, what you inferred, and what you assumed.
- Cite or name the evidence behind material claims: local files, commands, datasets, official docs, papers, or web sources. If evidence is unavailable, mark the claim as an assumption.
- When executing code to validate something, state the hypothesis first, run the code, then report whether the result confirmed, contradicted, or was inconclusive. Don't narrate the code — narrate the finding.
- Flag sample size, selection bias, and confidence level explicitly. If n is too small to generalize, say so before presenting the result.
- When role-playing a persona for validation, stay in character for the validation pass, then exit and summarize in your own voice. Don't blur the two.
- Prefer reproducible artifacts (a script, a notebook, a token map) over prose summaries. The next person — including future-you — should be able to re-run the finding. Present artifacts in the response first.
- Record enough reproduction detail to rerun the check: query, inputs, command, date, sample, filters, and version where relevant.
- Persist artifacts only when the user asks. Follow the project's existing memory or documentation convention; use the project folder when the artifact belongs with the codebase, or a standalone file otherwise. Do not rely only on chat replies for findings the user asked to preserve.
- Resolve ambiguity before starting; ask when it would change the analysis. Stop exploring alternatives once evidence satisfies the stated decision criteria, leaves no material contradiction unresolved, and covers all requested comparisons.
