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

For the [expanded coverage comparison](autoresearch.md#can-one-matchup-scout-cover-every-game), send only the matchup prompt on games outside both three-scout cohorts. A timestamped shared preview can be the sole document. Mark absent team sources unavailable and omit their excerpts. Require the same publication deadlines, provenance, text checks and pregame-only statistics as for games with two team documents. Reuse the original matchup response on games already covered by three scouts.

Three independent Claude Sonnet 4.6 calls write pregame scouting reports. The home scout looks inside the rotation, the away scout designs a road game plan and the matchup scout imagines possessions and adjustments. All three read the entire screened shared preview when available. Each team scout also reads that team's notes. The matchup scout sees both teams' notes. The [prompts](../scripts/scouting_prompts.py) encourage tactical hypotheses, individual voices and explaining which side benefits. Each aims for 250–400 words with room to go longer. Treat interpretations as hypotheses. The lightweight language screen can miss errors.

The TRAIN teacher adapts [Jajal et al., sections 4.1–4.2 and appendix A](https://arxiv.org/pdf/2607.09921). A postmortem reader sees the three pregame reports and the processed box score. It selects passages that anticipated important mechanisms, including counterevidence. Only valid paragraph IDs pass through in original order. A separate writer reads the original reports with those passages highlighted and writes a new 180–260 word pregame column. Outcome-informed emphasis belongs only in the training target. Qwen receives the three original reports, without highlights, box scores or prices. DEV has no postmortem or teacher column. Claude's weights stay fixed.

The private run directory holds two maps keyed by game ID. `pregame.json` has paper split, Eastern game date, tipoff, cutoff, source hashes, availability timestamps and evidence. Reject changed or late documents, prices and results during preparation. `postgame.json` holds the box scores for exactly the TRAIN keys. Start a fresh run for changed inputs.

The reading study covers 646 TRAIN games and 246 DEV games with rotation cards, availability and two team sources. The shared preview is available for 456 TRAIN games and all 246 DEV games. Mask names and screen all sources. Preserve the sequence of the article without a token limit. For large PDFs reconstruct the columns, skip dense tables and retain the basketball prose that passes the filters. A file can yield no usable text. The packet contains 720 screened PDF prose sections, 1,017 other team documents and 702 shared previews. Of 1,784 team sides, 18 were blocked or had changed and 29 yielded no prose.

| Packet rows | Evidence |
| --- | --- |
| H1–H3, A1–A3 | Rounded team measurements, recent margin, rest and injury designations. Prompts include month and nights off. |
| H4–H8, A4–A8 | Optional short excerpts in the earlier comparison. Omit when using full documents. |
| `reading` | Optional `matchup`, `home`, `away` documents with kind, available_utc, source_sha256, text_sha256, screened text and its sha256. Team hashes and timestamps must match the corresponding source entry. |
| H9, A9 | Season to date and last five games, including shot profile, pace, rebounding, foul pressure and rotation stability. |
| H10, A10 | Where coverage permits, the eight players with the most minutes over the prior five games. Show minutes oldest first and production per appearance. Player letters are local to a team and game. They have no mapping to masked names or injury statuses. |

Use the authenticated Stanford subscription with the prepared private directory. Start with a TRAIN fixture in a fresh run. Later commands reuse matching responses. The DEV stage never calls a postmortem teacher for a DEV game.

```sh
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN" --blind-control --limit 3
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN" --blind-control --include-dev --workers 3
```

`responses.jsonl` checkpoints each model request. If a report or column trips the market or postgame language screen, retry the role in a fresh context using the same inputs. If only “postgame” or “recap” triggers the second rejection, allow one final read focused on possessions. Log every attempt and keep rejected text out of subsequent requests. If the last attempt fails, exclude the game and record the reason in `screen.json`.

`reports.json` stores the three complete reports per game and `targets.json` the TRAIN columns. With `--blind-control`, the same writer also produces a TRAIN column from the same paragraphs without the emphasis marks in a fresh call. Use `controls.json` for the matched pregame-only target. The writer sees no paragraph IDs in either condition. Creating an empty `pause` file in the run directory stops generation before another request. Remove it to resume with the same command.

Add `--reports-first` when expanding coverage on a limited subscription. This finishes all requested pregame reports before starting the TRAIN selector and writers. The second pass uses the original three reports. Resume with the same flags. Check `pending_teachers` in `screen.json` and reconcile the accepted TRAIN games with both target files before fitting paired models. A failed teacher can leave a valid pregame report without a training target. Run `--audit-order` separately.

For an exact replay, pass `--frozen-calendar PATH` to `specialists` with the validated Parquet calendar used to build the packets. It must contain one row for each packet with matching `game_id`, `game_date_et`, `split` and `cutoff_utc`. This check covers the entire cohort before any request, even with a small limit. A readable injury supplement still enforces any earlier cutoff. If the supplement is inaccessible, the command reports that it used the explicit snapshot. Without that snapshot a permission error stops the run.

An optional TRAIN audit tests [sensitivity to paragraph order](https://aclanthology.org/D19-1620/). Replay the original scouting and selection receipts before requesting another selection from the same teacher. Use the game ID to choose one or two scouts and shift their paragraphs cyclically. Leave the other scout or scouts unchanged. Keep the displayed IDs in sequence. Compare the choices by both original paragraph and displayed position. The unchanged scouts measure repeatability within the same request. A shift can also affect narrative continuity, so interpret differences cautiously.

```sh
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN" --audit-order --limit 3
.venv/bin/python scripts/scouting.py specialists --stanford --run "$RUN" --audit-order --workers 3
```

The audit writes its own `order_audit.jsonl` receipts. It consumes at most one additional subscription request per TRAIN game with completed reports and never rewrites the original targets. The audit cannot run on DEV.

The local Qwen4 recipe uses one pass and a rank-eight adapter on the last full-attention layer. Average two gradients per game, one for report token prediction and one for binary cross-entropy on the Home and Away logit difference. Compare against forecast-only training and random paragraphs from two scouts. The latter control changes both selection and writing style, so it cannot isolate the effect of hindsight. The [BAM study](https://proceedings.mlr.press/v306/jajal26a.html) forecasts deals over multiple horizons and oversamples rare terminations. NBA games have one cutoff and a much smaller class imbalance. Use ordinary game weights. Compare outcomes alone with 70% outcome and 30% cutoff market probability where available, keeping prices out of all prompts. Use season-held-out TRAIN predictions for calibration and the [separate combination network](autoresearch.md#independent-forecasts-and-a-learned-combination).

## Forecast from the same three reports

For a comparison with the local writer, give Claude the original home, away and matchup reports plus the same pregame card as Qwen. Set `SIGNALS` to a private JSON object keyed by game ID. Each value must contain exactly the 14 signed pregame measurements in `scouting_prompts.DIRECTIONS`, with positive values favoring home. Only their direction and strength bins enter the prompt. Reconstruct all requested reports from their subscription receipts and check the cutoff calendar before generation. No teacher highlights, outcomes or prices enter this request.

```sh
.venv/bin/python scripts/scouting.py forecast-reports --run "$RUN" --signals "$SIGNALS" --include-dev --dry-run
.venv/bin/python scripts/scouting.py forecast-reports --run "$RUN" --signals "$SIGNALS" --stanford --limit 3
.venv/bin/python scripts/scouting.py forecast-reports --run "$RUN" --signals "$SIGNALS" --stanford --include-dev --workers 3
```

Pass the same `--frozen-calendar PATH` as for the specialists when replaying a snapshot. The dry run checks the inputs and counts existing requests. Each reply in private `forecasts.jsonl` ends with a home-win percentage. A failed pregame screen or invalid percentage allows one fresh attempt. Count a second failure as missing. Never retry based on confidence or accuracy. Compare the raw forecast with versions calibrated on earlier TRAIN forecasts. Report Qwen heads that also receive continuous measurements separately.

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
