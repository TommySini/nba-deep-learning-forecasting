# Reproducing the scouting reports

The forecasting comparison uses cached Qwen report vectors. The optional GPU stages below rebuild the writer and reports when an experiment needs new text. The maintainer’s frozen writer inputs and outputs live under `runs/writer`. The public dataset release covers earlier source data. Reproducing the published writer requires the project’s saved cohort, opponent supplement and teacher targets. [Forecast reproduction](reproduction.md)

## Pregame evidence and teacher targets

The writer cohort contains 396 games with a packet from each team. The published split has 277 writer TRAIN games. Each contributes one home, one away and one matchup target. The teacher saw a TRAIN-only postmortem and used it to choose which pregame evidence to emphasize. The student prompt contains only the pregame evidence. The forecasting experiment defines its own chronological partitions. [Methods and results](../reports/text_experiments.md)

Run these commands from the repository root. The first checks the published game assignments and team source identities. The second reconstructs the inference request from the source snapshot, the opponent supplement, the frozen OCR pages and the stored pregame boosting priors. The original 225 PDF packets retained their line endings and original extraction quality. The remaining packets used the later extractor with whitespace cleanup and targeted OCR. Across all 396 games, the reconstructed request matched the archived request field for field. For ordinary replay, the exact assembled request already exists at `runs/writer/reports/request.json`.

```sh
.venv/bin/python scripts/scouting.py report-cohort
.venv/bin/python scripts/scouting.py prepare-reports --round runs/replay/reports
```

The published corpus in `runs/writer/research_examples.jsonl` preserves the 507 targets reused from the first 169 training games and 324 targets for the 108 additional games. Those targets reproduce the writer’s training data exactly. To generate fresh targets for all 277 games, the commands below prepare TRAIN evidence in a new directory and invoke Sonnet. The postgame preparation requires the project’s original raw sports data. This path uses the later direct-teacher prompt throughout and restores the OCR used for teacher evidence. It reproduces the pregame training prompt for 783 of the 831 published targets. The first 16 games contributed 48 targets from the earlier writer-draft workflow. Use the saved corpus to retain their original prompts and targets. Fresh generation incurs usage on the selected teacher account and can produce different prose. Omit `--stanford` to use the configured Bedrock teacher in an authorized environment.

```sh
.venv/bin/python scripts/scouting.py prepare-teacher --run runs/replay/teacher
.venv/bin/python scripts/scouting.py direct-teacher --run runs/replay/teacher --stanford
```

## Three specialists and a TRAIN-only teacher

The local experiment adapts [Jajal et al., sections 4.1–4.2 and appendix A](https://arxiv.org/pdf/2607.09921). Three isolated Claude Sonnet 4.6 requests cover home, away and matchup. Every sentence must cite a visible evidence row. A separate reviewer can delete unsupported statements without seeing any outcome. If a role loses its evidence, retry once using only measurements and pregame availability. Record retries and exclude failures. A valid citation alone cannot establish factual support.

For TRAIN only, a teacher sees the remaining sentences and the processed team box scores. It selects an observation and a counterweight from different scouts. Code copies those sentences verbatim into the final report target. No postgame prose enters the student input. The research prompts and review process change while Claude's weights stay fixed. At prediction time Qwen reads all three reports, with no access to the teacher, target or betting prices.

The private run directory holds two input maps keyed by game ID. `pregame.json` contains the paper split, Eastern game date, tipoff, cutoff, source hashes and availability timestamps, and labelled evidence. H1–H3 and A1–A3 describe rounded measurements and injury lists. H4–H8 and A4–A8 are optional masked excerpts from screened team notes. The initial 646 TRAIN candidates include 364 games with excerpts on both sides, 251 on one and 31 on neither. Reject changed or late documents, market language and results before assembling the packet. The separate `postgame.json` contains processed box scores for precisely the TRAIN keys.

Use the authenticated Stanford subscription with the prepared private directory. Start with a TRAIN fixture in a fresh run. Later commands reuse matching responses. The DEV stage never calls a postmortem teacher for a DEV game.

```sh
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN" --limit 3
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN"
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN" --include-dev
```

`responses.jsonl` checkpoints each model request. `reports.json` stores the pregame claims, `targets.json` the TRAIN summaries and `screen.json` the retry and rejection reasons. Creating an empty `pause` file in the run directory stops generation before another request. Remove it to resume with the same command.

The local Qwen4 recipe uses one pass and a rank-eight adapter on the last full-attention layer. Average two gradients per game, one for report token prediction and one for binary cross-entropy on the Home and Away logit difference. Compare against forecast-only training and random pairs of reviewed sentences. The [BAM study](https://proceedings.mlr.press/v306/jajal26a.html) forecasts deals over multiple horizons and oversamples rare terminations. NBA games have one cutoff and a much smaller class imbalance. Use ordinary game weights. Compare outcomes alone with 70% outcome and 30% cutoff market probability where available, keeping prices out of all prompts. Use season-held-out TRAIN predictions for calibration and the [separate combination network](autoresearch.md#independent-forecasts-and-a-learned-combination).

## Fit, generate and encode

The frozen recipe uses Qwen2.5-14B-Instruct at revision `cf98f3b3bbb457ad9e2bb7baf9a0125b6b88caa8`, LoRA rank 8, alpha 16, dropout 0.05 and one epoch. The archived fit completed 416 optimizer steps on 831 examples. The student optimizes cross-entropy on the teacher’s prose. The base Qwen checkpoint stays fixed.

On a CUDA worker, install the `training` dependencies for fitting and encoding and the `research` dependencies in a separate environment for vLLM inference. In the commands below, `FIT_PYTHON` and `INFERENCE_PYTHON` name those interpreters and `QWEN_SNAPSHOT` names the local directory containing the pinned base checkpoint.

```sh
mkdir -p runs/replay/fit
cp runs/writer/research_examples.jsonl runs/replay/fit/
"$FIT_PYTHON" scripts/train_writer.py --run-dir runs/replay/fit --config runs/writer/reports/config.json
"$INFERENCE_PYTHON" scripts/scouting.py infer --round runs/replay/reports \
  --snapshot-path "$QWEN_SNAPSHOT" --adapted-only --writer-adapter runs/replay/fit/research/final/adapter
"$FIT_PYTHON" scripts/train_writer.py --run-dir runs/replay/reports \
  --config runs/writer/reports/config.json --encode-with-adapter runs/replay/fit/research/final/adapter
```

Each GPU inference game writes `output/<game>/research-report.md` and its prompt and completion trace. Encoding takes the frozen base model’s final hidden state at the last report token and normalizes it to unit length. The output archive contains one 5,120-component vector per game keyed by game ID. The saved writer adapter at `runs/writer/fit/adapter` can be used directly in both inference and encoding. [Forecast input reconstruction](reproduction.md)
