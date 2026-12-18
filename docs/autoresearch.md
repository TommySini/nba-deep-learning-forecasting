# Autoresearch loop

An agent runs forecasting experiments continuously; the maintainers set direction, review the dashboard each morning and approve paid work. The design follows Karpathy's autoresearch: a fixed evaluation harness, one editable model surface, a ledger of every run and a human-written program (this file).

## Roles

- **Maintainers** edit this file (goals, rules, queue), comment on the dashboard and approve every GPU or API job.
- **Agent** picks the next queued idea, implements it as one commit on an `autoresearch/<date>` branch, runs the harness, keeps or reverts the commit, and refreshes the dashboard. It never stops to ask during CPU work; it stops at the paid-work gate.

## Fixed harness

`scripts/run_experiment.py` builds the partition, fits `fit_forecasts` from `scripts/train_report_conditioned_network.py`, scores it and appends one row to `results/experiments.jsonl` with the commit, the description and the scores. Changing the harness or its partitions needs maintainer approval because it changes what the numbers mean.

```sh
.venv/bin/python scripts/run_experiment.py "what changed and why"                      # published split
.venv/bin/python scripts/run_experiment.py "..." --season-folds 6 --seed 230             # season-shuffled CV
.venv/bin/python scripts/run_experiment.py "..." --dev-seasons 2022 2023                 # chronological, same size
```

Scores cover TRAIN, TRAIN with reports, DEV and DEV with reports, for the statistics network (`off`), the report-conditioned network (`on`), gradient boosting (`gb`) and the cutoff moneyline on its quoted games. DEV with reports counts only games the writer never trained on; the harness hides reports for the others. The harness never fits on or scores the frozen TEST period (after January 15, 2025). TEST is scored once, by the maintainers, for a frozen final model.

## Keep rule

An experiment is kept when it lowers the DEV Brier of the arm it targets by at least 0.0005 on the published split **and** does not raise the pooled season-shuffled CV Brier (seed 230). Report-arm changes are judged on DEV with reports and must not worsen DEV. Ties keep the simpler code. A discarded commit is reverted; its ledger row stays. A commit still on the branch is a kept experiment.

## Rules the agent must not break

- Pregame inputs only: every source at or before tipoff minus 60 minutes. Never feed raw ESPN responses, recaps or results to a model.
- **Language-model knowledge cutoff.** A base model trained on text after a game has seen its result. Qwen2.5 (September 2024) is clean only for later games. Qwen4 (December 4, 2026) has seen every historical season, so its text-arm scores are valid only for games after its release, which means the 2026–27 season scored prospectively. Report every text-arm result with the base model and the evaluated dates.
- Writer leakage: a game the writer trained on (its teacher saw the postmortem) cannot count as an evaluated game with reports.
- Keep frozen datasets frozen. The published paper results are reproducible from commit `5cb0122` (main after PR #15); later model edits do not need to preserve them.
- Rewrite, don't accumulate: experiments edit the implementing file; no `_v2` copies.

## CPU inner loop (free, runs any time)

Each run takes about one minute on a laptop, so a night holds about 200 runs. The game arrays are cached in `runs/experiments/` by the hashes of their inputs. Ideas that need no new text go here: architecture, regularization, ensembling, target smoothing, calibration, market features and how the report vector enters.

## GPU outer loop (paid, one job per night at most)

GPU work generates new text or new adapters. Before each launch the agent writes a launch plan, checks the cost ledger (`config/writer_budget.json`; about $102 of the $200 cap remained on December 3, 2026) and waits for maintainer approval. The `cs230` AWS sign-in is bound to Codex only, so Codex or a maintainer launches the job with the scoped worker roles in `infra/aws/`. Validate a small TRAIN-only fixture before any full run.

Make each GPU hour count:

1. **Cache by content hash.** Adapters, reports and vectors are keyed by base model, revision, corpus hash and recipe. Never regenerate what exists.
2. **One fit, several heads.** Train the writer sections and the forecast head in one multi-task LoRA run per base model.
3. **Cross-fit once.** Train one adapter per season fold and generate every game's report with the adapter that never saw it. Any later season-shuffled split then reuses those reports with no new GPU work.
4. **Serve adapters together.** vLLM loads the base model once and serves all fold or role adapters as LoRA modules.
5. **Score prospectively.** New 2026–27 games arrive daily and need inference only, never retraining.

## Queue

Status: `next`, `queued`, `needs-approval`, `running`, `done`, `dropped`. The agent works top to bottom within its lane and records results in the ledger, not here.

| Status | Lane | Idea |
| --- | --- | --- |
| done | CPU | Season-shuffled CV for the statistics arms versus the chronological split |
| next | CPU | Cutoff moneyline as an input feature (forecaster learns a market adjustment) |
| queued | CPU | Market smoothing weight sweep (0, 0.15, 0.3, 0.5) on season-shuffled CV |
| queued | CPU | Wider ensembles and seed bagging for the statistics network |
| queued | CPU | Post-hoc calibration (Platt, isotonic) fitted on TRAIN out-of-fold forecasts |
| needs-approval | GPU | Qwen4-35B-A3B writer: TRAIN-only fixture (transformers, PEFT and bitsandbytes support for its MoE and Gated DeltaNet layers) |
| needs-approval | GPU | Fine-tuned forecaster baseline (Jajal et al.): the writer's matchup target ends with a home-win probability, 0.7 × outcome + 0.3 × cutoff moneyline (`scouting.py forecast-examples --out <run>` builds the corpus); at inference sample the matchup section five times at temperature 0.2, parse the probability and take the median |
| needs-approval | GPU | Season-fold cross-fitted writer adapters so the text arm can be scored on shuffled seasons |
| queued | GPU | Research agents: one per team versus one per evidence type (injuries, form, matchup), feeding one fine-tuned forecaster |
| queued | Data | Prospective 2026–27 evaluation against Polymarket, scored as games finish |

## Morning review

The [dashboard](https://app.paradev.com/page/nba-forecasting-autoresearch-22besz) shows the latest runs, the best kept result per arm, season-level DEV scores, budget use and this queue. Maintainers leave comments on it; the agent reads them at the start of each session and turns them into queue edits. Refresh it with:

```sh
.venv/bin/python scripts/experiment_dashboard.py runs/experiments/dashboard.html
paradev pages publish runs/experiments/dashboard.html --page af5ea7c7-2ed7-4463-a129-854b26386ae3 --label "<what changed>"
```
