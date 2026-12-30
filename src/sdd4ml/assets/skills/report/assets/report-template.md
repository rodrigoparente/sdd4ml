# <NN-name>

Spec: specs/<NN-name>.md · Code: notebooks/py/<NN-name>.py (or src/) · Date: YYYY-MM-DD
<!-- Scannable decision-first memo (~1–2 pages; adapt or omit sections to fit the initiative).
Technical mode uses the headings below directly. Stakeholder mode swaps headings to plain
language (Context & Why Now -> Key Findings & Business Impact -> Risks, Limitations & Trade-offs
-> Next Steps & Open Decisions) and tucks Setup / Quarantine / Reproduce into a short Appendix. -->

## TL;DR
<!-- Decision verdict: Deploy | Shadow / Parallel | Iterate | Do Not Deploy | Shipped -->
- **Decision:** ...
- **Status quo / Counterfactual:** ... (what happens if we do nothing or keep the current baseline)
- **Headline result:** ... (raw counts, exact denominator, and paired uncertainty)
- **Main caveat:** ...
- **Decision needed / Next step:** ... (who signs off on what)

## Setup, Quarantine & Evaluation Ruler
<!-- Compact summary of data grain, actionable scope, discovery/val/holdout hygiene (flag if holdout is retrospective), comparator ladder, primary metric + exact denominator, and decision/tie-break rule (where applicable). -->

## Results & Decomposition
<!-- Open with a 1–2 sentence takeaway comparing outcomes directly against the spec's Hypotheses, Evaluation Ruler, and Checks. -->

| Comparator | Primary metric (raw / denom) | Uncertainty / CI | Secondary / Guardrail | Notes |
|---|---|---|---|---|
| ... | ... | ... | ... | ... |

<!-- Embed only inspected figures that pass the "So what?" gate: ![Caption](../figures/<NN-name>_<what>.png) -->
<!-- Follow tables/figures with 1–3 short sentences on error/slice decomposition (paired flips when comparing policies, outlier concentration, and reproducible non-cherry-picked examples—never narrate every row). -->

## Behavioral Checks, Caveats & Epistemic Limits
<!-- Equal weight to failures/limits as to wins: directional/invariance, calibration, lag/cold-start robustness, exposure/selection bias, causal limits on SHAP/ablations, and retrospective holdout caveats. -->
- **...:** ...

## Open Validations & Next Steps
<!-- Adapt owner buckets to the project (e.g., Stakeholders / Product, Data / Engineering, DS / Online validation). -->
1. **Stakeholders / Product:** ...
2. **Data / Engineering:** ...
3. **DS / Online Validation:** ...

## Reproduce
Exact command(s) to reproduce the observed run (e.g., notebook or entrypoint command).
