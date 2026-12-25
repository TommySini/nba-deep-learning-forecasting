# Autoresearch loop

Run experiments on demand. Nightly scheduling remains off. Keep a fixed evaluation harness, one editable model, a ledger of runs and a human-written program (this file).

## Roles

- **Maintainers** edit this file (goals, rules, queue), comment on the dashboard and approve paid jobs.
- **Agent** tests a queued idea on a feature branch, runs the harness and records the result. Require explicit approval before starting paid work.

## Fixed harness

`scripts/run_experiment.py` builds the partition, fits `fit_forecasts` from `scripts/train_report_conditioned_network.py`, scores it and appends one row to `results/experiments.jsonl` with the commit, the description and the scores. Changing the harness or its partitions needs maintainer approval because it changes what the numbers mean.

```sh
.venv/bin/python scripts/run_experiment.py "what changed and why"                      # published split
.venv/bin/python scripts/run_experiment.py "..." --season-folds 6 --seed 230             # season-shuffled CV
.venv/bin/python scripts/run_experiment.py "..." --dev-seasons 2022 2023                 # chronological, same size
.venv/bin/python scripts/run_experiment.py "Injury counts" --injuries
.venv/bin/python scripts/run_experiment.py "Injury counts, shuffled" --injuries --season-folds 6 --seed 230
.venv/bin/python scripts/run_experiment.py "Net rating, rest and injuries" --net-rating --injuries
.venv/bin/python scripts/run_experiment.py "Start with the previous season's rating" --previous-season --injuries
```

Scores cover TRAIN, TRAIN with reports, DEV and DEV with reports, for the statistics network (`off`), the report-conditioned network (`on`), gradient boosting (`gb`) and the cutoff moneyline on its quoted games. DEV with reports counts only games the writer never trained on; the harness hides reports for the others. The harness never fits on or scores the frozen TEST period (after January 15, 2025). TEST is scored once, by the maintainers, for a frozen final model.

The optional `--injuries` experiment needs the pregame supplement `data/supplements/injury_reports.parquet` from [PR #17](https://github.com/TommySini/nba-deep-learning-forecasting/pull/17). The ledger records its SHA-256. The default replay has no dependency on it. Use the single-status layout from 2020–21 onward, verify each report against its fixture, cutoff, edition time and text hash, and count home minus away players listed out, doubtful and questionable. Exclude G League and two-way assignments. Within each outer fit, train a ridge correction on statistics residuals from inner held-out seasons. Add it to both neural predictions. Missing usable reports and tied counts give zero adjustment. Compare each neural model against the market on the same quoted games (`off_market_games` and `on_market_games`).

Use `--net-rating` for the statistics baseline that gives the network and a simple margin model equal weight. For each team, multiply its season net rating by previous games divided by (previous games + 10). Start missing values at zero. Subtract away strength from home strength, add 2.3 points at home and subtract 1.6 points per extra back-to-back for the home side. Use a normal margin with a fixed 13.5-point standard deviation. These are heuristic constants. When both options are enabled, estimate the injury adjustment on the blended forecasts inside TRAIN. Evaluate both arms on identical games and check report subsets separately before adopting the blend for text models.

Use `--previous-season` to replace the ten league-average games in that prior with ten games at the franchise's previous rating. This option enables `--net-rating`. Read the latest **pregame** rating from the preceding season, so its last game is absent from that rating. Start at zero in 2012–13. Franchise codes link the two observations and never enter a fitted model. Apply half the difference in prior probabilities to both neural predictions after fitting, clipping to [0, 1]. This keeps the injury coefficients fixed even when a later training season follows an evaluation season in a shuffled split. The ledger records the schedule hash.

## Keep rule

An experiment is kept when it lowers the DEV Brier of the arm it targets by at least 0.0005 on the published split **and** does not raise the pooled season-shuffled CV Brier (seed 230). Report-arm changes are judged on DEV with reports and must not worsen DEV. Ties keep the simpler code. A discarded commit is reverted; its ledger row stays. A commit still on the branch is a kept experiment.

## Full training split on the Mac

**Current recommendation.** Keep the lineup network as the price-free baseline. On all 1,789 priced DEV games, lineups scored 0.20422 and the moneyline scored 0.20142. Compare models on the same games. All results below are exploratory. TEST remains closed.

**Three scouts on every eligible DEV game.** The original 246 games and 129 additional games cover all 375 games with both teams’ documents in this snapshot. Keep one game without a price for the lineup comparison. The reader scores which team has the edge in shooting, ball security, offensive rebounding and foul pressure. Freeze its twelve coefficients from 646 TRAIN games before collecting the additional reports.

| DEV group | Games | Lineups | Lineups with scouts | Moneyline |
| --- | ---: | ---: | ---: | ---: |
| Original | 246 | 0.19057 | 0.18780 | 0.19131 |
| Additional | 129 | 0.22416 | 0.22873 | — |
| Additional priced | 128 | 0.22482 | 0.22891 | 0.21422 |
| All priced with reports | 374 | 0.20229 | 0.20187 | 0.19915 |

Adding scouts on the 129 games changed Brier by +0.00458 relative to lineups (simultaneous 95% interval -0.00534 to +0.01449). The difference against the moneyline on the 128 eligible games was +0.01469 (+0.00062 to +0.02877). With nonnegative weights the combined score is 0.20130 on the 374 priced games. Neither version beat the market on this expanded sample. The unconstrained procedure had lost to lineups on the 247 earlier 2022–23 TRAIN games (0.22217 versus 0.21405). The text was new. The game outcomes had already appeared in aggregate DEV comparisons.

**Independent forecasts.** Train the statistical network and each writer separately. Train the combination on predictions made out of season. The twelve-coefficient reading above is a direct correction to lineups, separate from both Qwen and the learned combination. Use the corresponding comparisons below to evaluate those models.

### When should the model read team notes? 646 TRAIN triples

Keep all 13,208 training outcomes. Learn to estimate the scouts’ four team advantages and the teacher’s revision using the article embedding and 17 measurements. The second reader gives part of the article weight to signed MiniLM team document embeddings. Both adjust the lineup probability. A network chooses the share of the second reader from document length, note count and PDF count. It trains on 1,230 out-of-season predictions for 2022–23. For TRAIN scores, predict each month from earlier months, starting at an even split. The final column before lineups adds independent compact Qwen to lineups and the learned mix, with separately learned weights. Prices are used for evaluation.

Evaluate on priced games. The wider team index has 375 priced DEV games with both sides usable. Five lie outside the scout list and four of the 374 priced scout games lack both usable notes in this index. Compare sources on their 370 shared games. Here PDF count refers to the wider index, including OCR, and can differ from the original packets.

| Group | Games | Article | Add notes | Mean share | Learned | Resampled | With writer | Lineups | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22169 | 0.22241 | 32.9% | 0.22190 | 0.22183 | 0.22271 | 0.22120 | 0.21737 |
| All DEV | 1,789 | 0.20323 | 0.20373 | 5.6% | 0.20313 | 0.20316 | 0.20540 | 0.20422 | 0.20142 |
| With scouts | 374 | 0.20052 | 0.20060 | 23.7% | 0.20003 | 0.20006 | 0.20260 | 0.20229 | 0.19915 |
| Matched | 370 | 0.20143 | 0.20149 | 24.0% | 0.20094 | 0.20097 | 0.20335 | 0.20326 | 0.19963 |
| Matched, no PDF | 121 | 0.21127 | 0.21257 | 0.6% | 0.21127 | 0.21136 | 0.21365 | 0.21392 | 0.21177 |
| Matched, one PDF | 159 | 0.20374 | 0.20408 | 0.5% | 0.20374 | 0.20374 | 0.20647 | 0.20611 | 0.20097 |
| Matched, two PDFs | 90 | 0.18415 | 0.18204 | 96.9% | 0.18210 | 0.18212 | 0.18398 | 0.18389 | 0.18093 |

- On the matched games the learned mix changed Brier by -0.00050 versus the article reader (simultaneous 95% date interval -0.00119 to +0.00019). On two PDFs, source layout alone scored 0.18231. Keeping weights fixed and hiding the team evidence gave 0.18263. Reversing it gave 0.18335.
- Only 70 games with two PDFs trained the gate. The 90 DEV games include 28 clubs across 71 dates. Exclude one club from gate fitting and scoring, holding earlier readers fixed. The change versus the article on the remaining two-PDF games ranges from -0.00239 to -0.00107. Excluding Cleveland leaves 63 games and a change of -0.00239. Removing one DEV week at a time gives -0.00250 to -0.00161.
- The most influential training month was 2022-12. Without it the mean two-PDF weight falls from 96.9% to 0.9%. [Bootstrap averaging](https://stat-www.berkeley.edu/~breiman/bagging.pdf) estimates a separate bounded weight per PDF count, resampling whole TRAIN dates 2,000 times. Its weight changes from 95.8% to 61.4%. Both the two-PDF-only rule and the conservative variants followed a look at DEV. They remain exploratory.


### How much survives the model search?

Compare the 903 distinct forecasts from 1141 non-reference rows of the current scorecard, including weak controls. The first selection uses the lowest Brier from 2022–23 out-of-fold TRAIN forecasts in each group. The other selection deliberately picks the best score **after** inspecting that DEV group. These choices can identify different models. Use the DEV minimum to describe the search, never as the expected gain. All 375 DEV games with two team records in the original snapshot have reports and 374 have a pregame price. For the 128 additional priced games use the same 2022–23 selection as for the original 246. Group PDFs by the material supplied to the scouts on first reading. Models trained on earlier deliveries retain their original fallback outside their recorded coverage.

| DEV group | Games | TRAIN pick on DEV | Lowest on DEV | Lineups | Market | Below market before adjustment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Quoted | 1,789 | 0.20647 | 0.20312 | 0.20422 | 0.20142 | 0 |
| All priced with reports | 374 | 0.20309 | 0.19934 | 0.20229 | 0.19915 | 0 |
| Original reports | 246 | 0.19178 | 0.18671 | 0.19057 | 0.19131 | 351 |
| Additional priced reports | 128 | 0.22482 | 0.21557 | 0.22482 | 0.21422 | 0 |
| No team PDF | 124 | 0.25533 | 0.20702 | 0.21105 | 0.21037 | 109 |
| One team PDF | 178 | 0.20260 | 0.19704 | 0.20220 | 0.19590 | 0 |
| Two team PDFs | 72 | 0.18845 | 0.17954 | 0.18743 | 0.18785 | 512 |

For each of 10,000 resamples, draw all 237 game dates with replacement once. Use the same draw across forecasts, both references and the seven overlapping groups. Subtract losses before aggregating by date. A probability changed by at most four units of double-precision machine epsilon counts as identical. This removes two spurious weekly differences from converting the lineup probability to log odds and back. Take the 95th percentile of the largest absolute centered change divided by its bootstrap standard deviation. This single simultaneous cutoff (4.46) follows the multiple-comparison principle in [Romano and Wolf](https://www.ssc.wisc.edu/~bhansen/718/RomanoWolf2005.pdf). Repeat over 38 calendar weeks as a sensitivity check.

None of the 903 forecasts had a simultaneous interval entirely below zero against either reference in any group. Monday-based weeks yielded 1 such difference. The lowest score on priced games with reports changes Brier by +0.00019 versus the price (simultaneous 95% interval -0.01557, +0.01595). With two team PDFs the market already scores 0.18785. Lower absolute scores there can reflect easier games. The comparison covers the displayed forecasts conditional on their fits. Earlier development choices, hidden checks and future distribution shifts still require an independent evaluation.

**Is the two-PDF result stable?** A weekly comparison highlighted one model in the first 903-forecast screen. It uses frozen Qwen4 article features and 17 pregame measurements to predict how the TRAIN teacher would describe four basketball advantages. A separate model corrects the lineup forecast. PDF availability defines the subset only. This model does not read the PDFs. Keep that setup and change the teaching target to the column with no postmortem, the three scouts, or the game outcome. The additional 18 games in the wider PDF index are part of DEV. They are a coverage check, not an independent test.

| Group | Games | Guided | Pregame | Scouts only | Outcome only | Lineups | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN · both PDFs | 44 | 0.15735 | 0.16155 | 0.15679 | 0.15879 | 0.16082 | 0.16787 |
| Original DEV · both PDFs | 39 | 0.14799 | 0.15049 | 0.14777 | 0.15033 | 0.15042 | 0.15546 |
| Additional DEV · both PDFs | 33 | 0.22685 | 0.22880 | 0.22706 | 0.23240 | 0.23117 | 0.22612 |
| All DEV · both PDFs | 72 | 0.18414 | 0.18638 | 0.18411 | 0.18795 | 0.18743 | 0.18785 |
| Other games with PDFs in wider index | 18 | 0.16890 | 0.17025 | 0.16469 | 0.17025 | 0.16973 | 0.15326 |
| All with both PDFs in wider index | 90 | 0.18109 | 0.18316 | 0.18023 | 0.18441 | 0.18389 | 0.18093 |
| All priced with scouts | 374 | 0.20166 | 0.20230 | 0.20186 | 0.20270 | 0.20229 | 0.19915 |
| All priced DEV | 1,789 | 0.20473 | 0.20409 | 0.20436 | 0.20425 | 0.20422 | 0.20142 |

On the 72 games with both PDFs supplied, the guided forecast changed Brier by -0.00329 against lineups (simultaneous 95% interval -0.00698 to +0.00039) and -0.00371 against the market (-0.03176 to +0.02434). Excluding one of 28 clubs at a time from scoring leaves changes against lineups from -0.00395 to -0.00266.

The guided forecast reduced total error against lineups in 20 of 24 Monday-based weeks. Moving the week boundary through all seven weekdays gives a simultaneous interval entirely below zero in 2 of seven cases. The date analysis remains primary. The scouts-only target scores 0.18411 versus 0.18414 for the guided target on those 72 games. This comparison cannot attribute the improvement to the postmortem.

### Does seeing the same teams again explain the gain?

Hold the lineup model fixed. Refit just the adjustment from the three scouts, excluding all earlier training triples involving either team in each matchup. On DEV this leaves 481 to 640 training games instead of 646. As a control, draw the same number of training games from each season and PDF group without excluding specific teams. Average the losses of 12 such fits.

| Season | Games | Lineups | All earlier triples | Remove both teams | Size control | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–22 | 212 | 0.23377 | 0.23123 | 0.23094 | 0.23141 | — |
| 2022–23 | 247 | 0.21405 | 0.22217 | 0.22167 | 0.22102 | — |
| Both TRAIN seasons | 459 | 0.22315 | 0.22636 | 0.22595 | 0.22582 | — |
| 2023–24 | 166 | 0.20334 | 0.19927 | 0.19935 | 0.19963 | 0.20158 |
| 2024–25 through Jan 15 | 80 | 0.16407 | 0.16399 | 0.16376 | 0.16380 | 0.16998 |
| Both DEV seasons | 246 | 0.19057 | 0.18780 | 0.18777 | 0.18797 | 0.19131 |

Separately, leaving one team out of scoring at a time yields changes against lineups from -0.00381 to -0.00102. Giving each of the 29 teams equal weight yields -0.00183. Repeated teams in the report fit explain little of the aggregate change. Most improvement comes from the 2023–24 season.

**Is each adjustment tied to its matchup?** Shuffle the log-odds changes among similar lineup forecasts in the same season and PDF tier. Average DEV Brier under reassignment is 0.19255. Of 20,000 shuffles, 177 match or beat the true pairing. On the final 128 reports the count is 5,081. On the 459 earlier-season TRAIN forecasts it is 12,669. This check is exploratory because we looked closely at this reader after its DEV results. A gain against scrambled reports does not establish a gain against the market.

**How concentrated are the additional data?** The 374 priced games with reports include all 30 clubs. Cleveland appears 54 times, New Orleans 53, Denver 52 and New York 1. There are 9 clubs with three appearances or fewer. Weighting each club equally gives the original fit 0.17746, lineups 0.17837 and the market 0.17493. This estimate gives a few games a great deal of weight. Removing teams from training only changes the scout correction, leaving the underlying statistical model fixed.

**Fixed 646-game fit.** When neither team contributes to the scout adjustment, 481 to 640 of 646 TRAIN triples remain. Draw the same number from each earlier season and PDF tier for the size comparison. The last two columns average each team’s score with equal weight. Other reports are the additional DEV games outside the initial 246.

| DEV | Games | Lineups | Direct | Remove both | Size control | Price | Equal teams direct | Equal teams lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Other reports | 129 | 0.22416 | 0.22873 | 0.22865 | 0.22839 | — | 0.19416 | 0.19222 |
| Other with prices | 128 | 0.22482 | 0.22891 | 0.22886 | 0.22861 | 0.21422 | 0.19436 | 0.19276 |
| All reports | 375 | 0.20212 | 0.20188 | 0.20184 | 0.20222 | — | 0.17739 | 0.17817 |
| All with prices | 374 | 0.20229 | 0.20187 | 0.20184 | 0.20222 | 0.19915 | 0.17746 | 0.17837 |

On the other 129 games, leaving out one club at a time changes the direct comparison with lineups to between +0.00132 and +0.00633. Reassigning the changes in similar games matched or exceeded the actual pairing 17,913 times out of 20,000.

### Follow-up on the other 129 two-team DEV games

Freeze three corrections before requesting any of the new reports. Start with the direct twelve weights learned on all 646 TRAIN triples. Compare against lineups on all 129 games and the pregame price on the 128 with quotes. Secondary fits constrain the weights to be nonnegative or use the 456 TRAIN games with a matchup preview. Keep the lineup forecast if any report is missing. Keep all 25 games where either team had played fewer than five times. The original 246 and this group exhaust the 375 DEV games with both team records in this snapshot. The 129 were already included in aggregate statistical evaluations. This checks generalization to new text within DEV. TEST stays closed.

Each packet contains a screened article and notes from both sides. Of the 129 games, 34 have no team PDF, 62 have one and 33 have two. Recover 12 otherwise unreadable documents with local optical character recognition over 370 pages. Their 37,185 additional words can contain transcription errors. The 387 screened texts are distinct from one another and from the original packets. Where available, only an earlier five-game rotation is shown.

The SHA-256 digest of the frozen policy is `08883cfdce6a591fa5598b635c567d91a832370073e2fa9260cbf733370d8d43`. The policy includes the game membership digest, lineup probabilities digest and all three sets of coefficients. Its inputs are private.

**Results under the frozen rule.** Claude produced 129 complete triples for the 129 additional games. The primary forecast changed Brier by +0.00458 against lineups (simultaneous 95% interval -0.00534 to +0.01449) and +0.01469 against price on the 128 matched games (+0.00062 to +0.02877). Resample all 95 game dates jointly 10,000 times. Keep the separate denominator for each comparison.

| DEV group | Games | Lineups | Primary | Positive | Preview fit | Priced | Primary on priced | Price |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All new | 129 | 0.22416 | 0.22873 | 0.22408 | 0.22927 | 128 | 0.22891 | 0.21422 |
| Either team in its first five | 25 | 0.18584 | 0.19343 | 0.18521 | 0.18974 | 25 | 0.19343 | 0.17885 |
| After the first five | 104 | 0.23337 | 0.23722 | 0.23342 | 0.23878 | 103 | 0.23753 | 0.22281 |
| Two team PDFs | 33 | 0.23117 | 0.24630 | 0.23297 | 0.24535 | 33 | 0.24630 | 0.22612 |
| Original and new | 375 | 0.20212 | 0.20188 | 0.20115 | 0.20156 | 374 | 0.20187 | 0.19915 |

Only the first row and two primary contrasts were fixed for the replication. The other groups overlap. Different baseline scores reflect the games in each group.

### Does replacing an article with three scouts help Compact Qwen?

Change the text for the 129 additional games only, keeping the model and pregame card fixed. Each fit used 13,208 earlier outcomes and 646 sets of reports. Verify all 246 previous DEV report predictions before adding new ones. Count a game in the opening group when either team had played fewer than five games. The PDF groups refer to the material supplied to the scouts. The primary column below compares the postmortem-trained writer’s forecast head with itself.

| Group | Games | Original input | With reports | Lineups | Price | Change and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Additional games | 129 | 0.21912 | 0.22145 | 0.22416 | — | +0.00233 (-0.00328, +0.00794) |
| Additional priced | 128 | 0.21945 | 0.22159 | 0.22482 | 0.21422 | +0.00214 (-0.00368, +0.00796) |
| First five games | 25 | 0.20133 | 0.20379 | 0.18584 | 0.17885 | +0.00245 (-0.01287, +0.01777) |
| After that | 104 | 0.22339 | 0.22570 | 0.23337 | — | +0.00230 (-0.00343, +0.00803) |
| No team PDF | 34 | 0.22911 | 0.22813 | 0.24128 | 0.23626 | -0.00098 (-0.01172, +0.00977) |
| One team PDF | 62 | 0.20972 | 0.21410 | 0.21103 | — | +0.00437 (-0.00403, +0.01277) |
| Two team PDFs | 33 | 0.22648 | 0.22838 | 0.23117 | 0.22612 | +0.00190 (-0.00854, +0.01235) |
| All priced with reports | 374 | 0.20785 | 0.20859 | 0.20229 | 0.19915 | +0.00073 (-0.00131, +0.00278) |
| All priced DEV | 1,789 | 0.20992 | 0.21008 | 0.20422 | 0.20142 | +0.00015 (-0.00027, +0.00057) |

For the original 246 games both columns still use the original reports. On the 129 additional games, the writer with the pregame teacher moved from 0.21933 to 0.22122. Using forecast loss alone moved from 0.21955 to 0.21952. The date bootstrap covers the five comparisons within each group jointly, plus a market comparison on groups with complete prices. It does not adjust for searching across groups.


### Does Claude add information beyond the documents and measurements?

Use the same four questions, one set of weights for each of three roles, and the same 646 TRAIN games. Read the source documents in separate slots or regroup the text the way Claude saw it. Home and Away each get their own team material and the shared preview when available. Matchup gets both sides. Add the pregame cards to reproduce each assignment. Every comparison reuses the same lineup forecast. Only the last column uses Claude’s writing.

| Group | Games | Lineups | Separate documents | Assigned prose | Cards only | Full inputs | Reports |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 247 | 0.21405 | 0.21904 | 0.21519 | 0.21674 | 0.21501 | 0.22217 |
| All original DEV | 246 | 0.19057 | 0.19130 | 0.18894 | 0.19158 | 0.18915 | 0.18780 |
| 2023–24 | 166 | 0.20334 | 0.20460 | 0.20173 | 0.20403 | 0.20172 | 0.19927 |
| 2024–25 through Jan 15 | 80 | 0.16407 | 0.16369 | 0.16238 | 0.16574 | 0.16306 | 0.16399 |

On DEV, reports changed Brier by -0.00135 versus the same complete inputs (simultaneous date interval -0.00858 to +0.00587). With availability and overall advantage added, the scores were 0.18939 for reports and 0.18976 for inputs. This tests the usefulness of the summaries to one reader. It cannot tell us whether every reported detail is true.

### Can the teacher rank evidence beyond paragraph position?

On all 646 TRAIN games, repeat the postmortem with the same words and box score. Rotate paragraphs within one or two of the three reports. Of the 1,198 marked paragraphs in rearranged reports, Claude marked the same passage again 56.2% of the time. It marked the passage now occupying the original position 19.8% of the time. The difference was 36.4 percentage points (95% date interval 32.9 to 39.9). The 1,156 highlights in unchanged reports repeated 79.0% of the time. Both content and order affect the teacher.

Measure whether a learner trained on earlier seasons can recover Claude’s repeated selection within the same moved report. Use only pregame words, MPNet embeddings and the absolute strength of directional evidence. Give every informative report equal weight. For the adjusted approach include the displayed position in both readings during fitting, then remove that contribution when scoring new prose.

On 436 later TRAIN games, ranking by earlier repeat picks gave 77.3% pairwise accuracy. Assigning those labels to the occupied slots instead gave 39.1% (difference +38.3%, simultaneous date interval +33.1% to +43.4%). Learning both readings jointly gave 77.8%.

Use that ranking to reweight paragraphs for the same four-topic correction. Brier moved from 0.22217 to 0.22437 on 247 earlier TRAIN games and from 0.18780 to 0.18771 on 246 original DEV games (-0.00009, simultaneous interval -0.00331 to +0.00313). On the other 129 DEV games it scored 0.22975 against 0.22873 without weighting.

### Should a reader emphasize repeated observations?

Borrow the distinction between relevance and redundancy from [Goldstein and Carbonell](https://aclanthology.org/X98-1025/). Compare a paragraph with the closest passage in a different scout’s report using MPNet embeddings averaged across two team namings. Rank similarities within each report, then favor either repeated observations or distinct ones. For the side comparison, find the closest relevant passage on each topic and give it positive weight when both readings favor the same team and a penalty when they disagree. Shuffle those weights within each report and topic for a control.

| Group | Games | Usual | Repeated | Distinct | Same side | Shuffle | Teacher | Teacher + distinct | Teacher + side |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 247 | 0.22217 | 0.22196 | 0.22076 | 0.21903 | 0.22100 | 0.22437 | 0.22339 | 0.22191 |
| Original DEV | 246 | 0.18780 | 0.18671 | 0.18945 | 0.18780 | 0.18801 | 0.18771 | 0.18837 | 0.18787 |
| Additional DEV | 129 | 0.22873 | 0.22761 | 0.22898 | 0.22775 | 0.22971 | 0.22975 | 0.22868 | 0.22853 |
| All covered DEV with prices | 374 | 0.20187 | 0.20076 | 0.20316 | 0.20160 | 0.20233 | 0.20213 | 0.20226 | 0.20190 |

On the 246 original DEV games, the side comparison changed Brier by -0.00022 against its shuffle (-0.00460 to +0.00417). Emphasizing distinct details changed Brier by +0.00067 against teacher weights alone (-0.00123 to +0.00256). Both are simultaneous 95% date intervals for this family. Scouts can repeat the same preview. Agreement cannot establish independent confirmation.
### Does the correct scout supervision matter?

Predict twelve team advantages from each preview and 17 pregame measurements. The twelve targets come from the three reports. Cross-fit the reader by whole TRAIN seasons for games with teacher reports. Refit the correction to lineups using every earlier outcome. Reassign whole triples within each TRAIN season and 20-point lineup probability band. Refit both stages for each of 199 assignments, with the same assignments for both encoders.

| Encoder | TRAIN triples | DEV judgment R² | Earlier priced TRAIN | Priced DEV | Mean shuffled Brier | Brier of mean forecast | Shuffles as good / 199 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BGE | 646 | -3.4% | 0.22170 | 0.20343 | 0.20441 | 0.20414 | 1 |
| MPNet | 646 | -2.8% | 0.22181 | 0.20438 | 0.20460 | 0.20436 | 56 |

The 1,789 priced DEV games give 0.20422 for lineups and 0.20142 for the moneyline. Negative R² means a constant TRAIN average was more accurate on the standardized judgment targets. The last column counts individual shuffles with a Brier score at least as good as the matched assignment. It is a diagnostic following model exploration.

BGE on 646 triples changed Brier by -0.00098 against the mean of the individual losses (-0.00170 to -0.00027). MPNet on 646 triples changed Brier by -0.00021 against the mean of the individual losses (-0.00080 to +0.00037). These 95% intervals resample game dates for a fixed set of models. They exclude uncertainty from choosing the encoder, estimating the weights or drawing another set of permutations.

### Is the BGE reader relying on team familiarity? (646 training triples)

For each of 435 matchups, refit the preview reader without any scout reports involving either team. The remaining 477 to 643 triples still teach the reader about basketball. All 13,208 outcomes are available for the final correction, and the underlying lineup network is unchanged. This checks dependence on team overlap in the teacher examples. It does not hide historical team performance from the statistical models.

| Group | Games | Lineups | All triples | Neither team | Older triples | Mean of subsets | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1228 | 0.22120 | 0.22170 | 0.22179 | 0.22170 | 0.22170 | 0.21737 |
| Priced DEV | 1789 | 0.20422 | 0.20343 | 0.20369 | 0.20418 | 0.20385 | 0.20142 |
| DEV with the three reports | 246 | 0.19057 | 0.19071 | 0.18965 | 0.19051 | 0.19044 | 0.19131 |
| Priced DEV without them | 1543 | 0.20639 | 0.20546 | 0.20592 | 0.20636 | 0.20598 | 0.20303 |
| 2023–24 with prices | 1194 | 0.20247 | 0.20176 | 0.20193 | 0.20264 | 0.20213 | 0.19887 |
| 2024–25 with prices | 595 | 0.20773 | 0.20679 | 0.20721 | 0.20727 | 0.20728 | 0.20652 |

On priced DEV, omitting both teams changes Brier by +0.00025 versus keeping them (simultaneous 95% date interval -0.00025 to +0.00076). To separate training size from period, retain the 399 triples from the two earliest teacher seasons. Refit on 99 random subsets of that size. Of those, 1 tie or beat the full model. Their middle 95% of individual scores range from 0.20356 to 0.20449. The table shows the score of the averaged forecasts. The earlier TRAIN evaluation has just two eligible teacher seasons, so both size controls keep all available reports.

### Can the model anticipate the postmortem? Qwen4, 646 TRAIN teachers

This experiment uses Qwen4 as a frozen article encoder. The independent writer has a separate fit. Compare what each of the two Claude columns emphasized about shooting, turnovers, offensive rebounds and foul pressure. The second writer sees highlights chosen by the TRAIN postmortem, the first sees the same paragraphs without marks. Predict the difference in the four directional readings from pregame information. A game never receives a reconstruction from teachers in its own season. Fit a correction to the lineup forecast using all 13,208 TRAIN outcomes, including games without teachers. No teacher column is supplied at prediction time.

The second column measures recovery of the actual change on 247 games from 2022–23. Negative values mean that using the earlier mean would give a lower squared error. The other columns show Brier on all 1,789 priced DEV games. Reassign differences within comparable TRAIN games or add a prediction of the binary result instead as controls.

| Pregame reader | Change R² on TRAIN | Imitate scouts | Add predicted change | Add reassigned change | Add predicted winner |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen4 | -8.8% | 0.20424 | 0.20398 | 0.20460 | 0.20428 |
| 17 measurements | -2.9% | 0.20406 | 0.20438 | 0.20429 | 0.20409 |
| BGE + measurements | -4.5% | 0.20352 | 0.20323 | 0.20410 | 0.20364 |
| Qwen4 + measurements | -7.7% | 0.20436 | 0.20443 | 0.20461 | 0.20436 |
| Both + measurements | -5.8% | 0.20396 | 0.20401 | 0.20406 | 0.20403 |

The 2022–23 selection was Qwen4 article features with the predicted change (0.20398 on priced DEV). With the frozen Qwen4 encoder, adding the predicted change moved Brier by -0.00026 (-0.00099 to +0.00047). With BGE and measurements, adding the predicted change moved Brier by -0.00029 (simultaneous 95% interval -0.00116 to +0.00057). Lineups scored 0.20422 and the moneyline scored 0.20142. These comparisons concern the teacher’s emphasis. They do not establish that the selected arguments caused a win.

### Can the model anticipate the postmortem? Compact Qwen, 646 TRAIN teachers

This experiment uses Compact Qwen as a frozen article encoder. The independent writer has a separate fit. Compare what each of the two Claude columns emphasized about shooting, turnovers, offensive rebounds and foul pressure. The second writer sees highlights chosen by the TRAIN postmortem, the first sees the same paragraphs without marks. Predict the difference in the four directional readings from pregame information. A game never receives a reconstruction from teachers in its own season. Fit a correction to the lineup forecast using all 13,208 TRAIN outcomes, including games without teachers. No teacher column is supplied at prediction time.

The second column measures recovery of the actual change on 247 games from 2022–23. Negative values mean that using the earlier mean would give a lower squared error. The other columns show Brier on all 1,789 priced DEV games. Reassign differences within comparable TRAIN games or add a prediction of the binary result instead as controls.

| Pregame reader | Change R² on TRAIN | Imitate scouts | Add predicted change | Add reassigned change | Add predicted winner |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen | -8.2% | 0.20438 | 0.20459 | 0.20440 | 0.20439 |
| 17 measurements | -2.9% | 0.20406 | 0.20438 | 0.20429 | 0.20409 |
| BGE + measurements | -4.5% | 0.20352 | 0.20323 | 0.20410 | 0.20364 |
| Compact Qwen + measurements | -7.6% | 0.20443 | 0.20483 | 0.20468 | 0.20447 |
| Both + measurements | -6.1% | 0.20382 | 0.20379 | 0.20397 | 0.20398 |

The 2022–23 selection was the unchanged lineup forecast (0.20422 on priced DEV). With the frozen Compact Qwen encoder, adding the predicted change moved Brier by +0.00021 (-0.00027 to +0.00069). With BGE and measurements, adding the predicted change moved Brier by -0.00029 (simultaneous 95% interval -0.00119 to +0.00060). Lineups scored 0.20422 and the moneyline scored 0.20142. These comparisons concern the teacher’s emphasis. They do not establish that the selected arguments caused a win.

### Does the preview add information beyond the numerical card?

For each encoder, estimate the typical directional article representation given 17 pregame measurements by a linear fit on TRAIN. Hold the lineup forecast, measurements, scout reader and forecast adjustment fixed. At evaluation time substitute this estimate for the real text, erase the text component, or negate both vectors that encode the difference between Home and Away. The report groups describe coverage. The forecast reads the original preview and learns from earlier Claude judgments.

| Encoder · TRAIN teachers | Group | Games | Actual text | Expected text | No text | Reversed | Actual minus expected and 95% interval |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BGE · 399 | Earlier TRAIN | 1,228 | 0.22170 | 0.22134 | 0.22131 | 0.22115 | +0.00036 (-0.00046, +0.00117) |
| MPNet · 399 | Earlier TRAIN | 1,228 | 0.22181 | 0.22119 | 0.22118 | 0.22071 | +0.00062 (-0.00013, +0.00138) |
| BGE · 646 | All priced DEV | 1,789 | 0.20343 | 0.20398 | 0.20397 | 0.20489 | -0.00055 (-0.00141, +0.00031) |
| MPNet · 646 | All priced DEV | 1,789 | 0.20438 | 0.20403 | 0.20406 | 0.20398 | +0.00035 (-0.00036, +0.00106) |
| BGE · 646 | Original reports | 246 | 0.19071 | 0.18956 | 0.18956 | 0.18879 | +0.00115 (-0.00117, +0.00346) |
| BGE · 646 | Additional reports | 128 | 0.22315 | 0.22541 | 0.22532 | 0.22782 | -0.00225 (-0.00568, +0.00117) |
| BGE · 646 | Other priced DEV | 1,415 | 0.20386 | 0.20455 | 0.20455 | 0.20561 | -0.00069 (-0.00166, +0.00027) |

With 646 TRAIN teachers, the actual BGE article signal changed the median DEV probability by 0.83 percentage points relative to the expected one. An independent refit with only the numerical card scored 0.20410 on priced DEV. Refitting the scout reader with text alone gave 0.20354. Both corrections still start from lineups.

The intervals cover the comparisons within each group. A forecast using the expected signal answers a narrower question than retraining a model without text.

### A stronger statistics model before adding a writer

Combine six price-free predictions from the lineup network, two models of the point margin, a network predicting wins and four basketball skills, and two models of player value. Fit each model on all earlier seasons. Estimate the mixture for DEV from 9,519 forecasts made on later TRAIN seasons than the component fits. Require nonnegative weights summing to one. Compare plain Brier minimization with a penalty for unequal weights, motivated by [Diebold and Shin](https://www.nber.org/papers/w24967). The recalibration uses a [beta-transformed linear pool](https://academic.oup.com/jrsssb/article/72/1/71/7076442). The separate network sees confidence, disagreement and games played before tipoff.

| Statistics | TRAIN 5,829 | TRAIN with reports 646 | DEV 1,794 | With reports 374 | Priced 1,789 | Additional priced 128 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lineups | 0.21808 | 0.21971 | 0.20413 | 0.20229 | 0.20422 | 0.22482 |
| Equal weights | 0.21664 | 0.21886 | 0.20466 | 0.20231 | 0.20468 | 0.21997 |
| Learn one set of weights | 0.21695 | 0.21869 | 0.20452 | 0.20217 | 0.20455 | 0.21943 |
| Shrink towards equal | 0.21693 | 0.21871 | 0.20451 | 0.20217 | 0.20454 | 0.21946 |
| Also recalibrate | 0.21707 | 0.21875 | 0.20453 | 0.20216 | 0.20456 | 0.21917 |
| Learn weights per game | 0.21719 | 0.21969 | 0.20458 | 0.20221 | 0.20463 | 0.21890 |
| Shuffle reliability features | 0.21718 | 0.22070 | 0.20431 | 0.20272 | 0.20434 | 0.22049 |

The last three columns use only games with prices. On the 1,789 games the regularized combination changed Brier by +0.00032 versus lineups (simultaneous 95% date interval -0.00128 to +0.00192). The lowest TRAIN score came from equal weights. A gain on the additional report cohort does not establish improvement across the league.

Keep the regularized statistical predictions fixed. Learn how much to trust a postmortem-trained writer from 5,829 earlier predictions. The reliability model also sees statistical disagreement, report availability and how much the writer’s training objectives change its forecast. The final network penalizes losses in its weakest season.

| Writer | Priced games | Statistics | Fixed blend | Confidence | Reliability | Weak-season penalty | Moneyline |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen | All priced | 0.20454 | 0.20501 | 0.20502 | 0.20489 | 0.20485 | 0.20142 |
| Compact Qwen | With reports | 0.20217 | 0.20269 | 0.20251 | 0.20197 | 0.20251 | 0.19915 |
| Compact Qwen | Additional reports | 0.21946 | 0.21929 | 0.21895 | 0.21869 | 0.21932 | 0.21422 |

### Does the writer correct lineup errors?

Use [Tiwari et al.](https://arxiv.org/abs/2609.12101) to separate standalone accuracy from the value of a correction. Define the change as the writer’s probability minus the lineup forecast. **Gain** averages twice the change times the lineup error (outcome minus forecast). **Cost** averages the squared change. Gain minus cost is the Brier improvement from switching entirely to the writer. The same decomposition applies to adjusting lineups with scout judgments. A negative gain argues against moving even a small fixed fraction toward that model on the observed games.

For the **Blend** column, estimate signed weights summing to one on earlier out-of-season probabilities. Refit by season, freeze for DEV and shrink each source group toward the overall coefficients with 50 games of prior weight. Use one group without scouts and three groups with scouts based on how many full team PDFs supplied text. The count refers to the material supplied, independently of other sources collected afterward. Score only games with a pregame price.

| Writer and TRAIN triples | Group | Games | Writer gain | Cost | Scout gain | Cost | Blend | Lineups | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | Additional DEV | 128 | +0.00834 | 0.00512 | -0.00196 | 0.00214 | 0.22172 | 0.22482 | 0.21422 |
| Compact Qwen · 646 | All DEV reports | 374 | -0.00118 | 0.00512 | +0.00210 | 0.00168 | 0.20332 | 0.20229 | 0.19915 |
| Compact Qwen · 646 | All priced DEV | 1,789 | -0.00134 | 0.00452 | +0.00044 | 0.00035 | 0.20513 | 0.20422 | 0.20142 |
| Compact Qwen · 646 | Earlier TRAIN | 5,811 | +0.00570 | 0.00916 | -0.00006 | 0.00020 | 0.21722 | 0.21799 | 0.21092 |
| Compact Qwen · 646 | TRAIN with reports | 455 | +0.00655 | 0.00784 | -0.00075 | 0.00261 | 0.22239 | 0.22318 | 0.21952 |
| Compact Qwen · 646 | All priced DEV | 1,789 | -0.00123 | 0.00448 | +0.00058 | 0.00020 | 0.20516 | 0.20422 | 0.20142 |
| Compact Qwen · 646 | Reports | 246 | -0.00613 | 0.00512 | +0.00422 | 0.00144 | 0.19375 | 0.19057 | 0.19131 |
| Compact Qwen · 646 | Zero PDFs | 90 | -0.00641 | 0.00561 | +0.00108 | 0.00115 | 0.20507 | 0.19963 | 0.20059 |
| Compact Qwen · 646 | One PDF | 117 | -0.00606 | 0.00523 | +0.00691 | 0.00173 | 0.19863 | 0.19698 | 0.19611 |
| Compact Qwen · 646 | Two PDFs | 39 | -0.00569 | 0.00367 | +0.00337 | 0.00126 | 0.15296 | 0.15042 | 0.15546 |

Compact Qwen · 646 TRAIN triples. The PDF-specific blend changed Brier by +0.00094 against lineups (-0.00049 to +0.00237). Recalibration gave 0.20589. Using one set of weights gave 0.20508. Adding the direct scout adjustment gave 0.20522. Intervals use a simultaneous 95% date bootstrap for the 30 contrasts in each comparison. Recalibration fits an isotonic curve to earlier out-of-season predictions. The direct adjustment equals lineups until a prior season of reports is available.

### Compact Qwen learning which team a fact describes

Contrast each Home or Away token in a teacher report with the opposite choice. On top of that, discourage copying a source phrase where the teacher continued it differently, leaving the true token untouched. These tests adapt ideas from [contrastive summarization](https://aclanthology.org/2021.emnlp-main.532/) and [unlikelihood training](https://arxiv.org/abs/1908.04319). Both experiments use every token in all 646 target columns. Evaluate team choices and probability assigned to copying on the same two held-back TRAIN reference texts per game. These are teacher-forced scores. They do not establish factual accuracy in a generated report.

| Model | Team accuracy | Copy mass | Earlier head | DEV head | DEV gate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original, pregame | 63.5% | 21.3% | 0.22142 | 0.20179 | 0.19411 |
| Original, postmortem | 62.2% | 21.2% | 0.22161 | 0.20159 | 0.19436 |
| Team choice, pregame | 63.6% | 21.3% | 0.22220 | 0.20163 | 0.19411 |
| Team choice, postmortem | 60.7% | 21.1% | 0.22183 | 0.20119 | 0.19407 |
| And source divergence, pregame | 64.3% | 19.3% | 0.22182 | 0.20172 | 0.19407 |
| And source divergence, postmortem | 61.0% | 19.2% | 0.22152 | 0.20109 | 0.19257 |

Against the original guided blend, the final guided blend changed Brier by -0.00180 (simultaneous date interval -0.00346 to -0.00014) on 246 DEV games.
### Is there enough information for three scouts?

The enlarged packet list covers 1,072 TRAIN games and 375 DEV games. These are input counts. Keep three changes separate.

- Give the existing reader the other 129 DEV reports without changing its weights.
- Restore missing team text for 21 of the original TRAIN games and 22 original DEV games. Replay the unchanged scout by request hash. Recompute the other two scouts and, on TRAIN, both teachers. This comparison holds the number of games fixed.
- Add 426 TRAIN games. Of these, 302 have a shared article and both teams’ notes, while 124 have both teams’ notes. Use all 375 original and follow-up DEV games to check the effect of more training. A supplemental comparison combines both interventions.

Across all packets, OCR recovered 49 team sheets covering 1,502 pages. Verify the source hash, page count, transcription program and pregame timestamp. Four other documents failed the pregame screen and remain excluded. All 30 teams appear in each split. Cleveland appears 54 times on DEV and New York appears once, so league coverage still varies by team.

**Compact Qwen with a separate combination network.** For the original fit, insert only the new DEV inputs. Verify that all earlier forecasts are unchanged. The writer learns from postmortem-guided columns. The two-way network combines its probabilities with lineups. The three-way networks also see lineups corrected by the four basketball topics. They compare writers trained on pregame versus guided columns. Train the global network on every earlier forecast and the others on earlier games with scouting reports.

| Training | Priced cases | Games | Writer | Two-way | Three-way pregame | Three-way guided | Guided global | Four topics | Lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original fit | Additional DEV | 128 | 0.22159 | 0.22189 | 0.22211 | 0.22227 | 0.22059 | 0.22891 | 0.22482 | 0.21422 |
| Original fit | Full paired DEV | 374 | 0.20859 | 0.20227 | 0.20464 | 0.20440 | 0.20390 | 0.20187 | 0.20229 | 0.19915 |
| Original fit | All priced DEV | 1,789 | 0.21008 | 0.20421 | 0.20471 | 0.20466 | 0.20523 | 0.20413 | 0.20422 | 0.20142 |

With the original fit, the two-way model changed Brier against lineups by -0.00003 (simultaneous 95% date interval -0.00475 to +0.00470). The guided three-way model changed Brier against prices by +0.00526 over 374 paired games (simultaneous 95% date interval -0.00522 to +0.01573).

### Read each team’s own publication

Use the full team index pinned to the corrected article release. The three-scout study keeps its original assignments, so this index can test independent notes on a broader set. Count a game twice in the document total if both teams published something. The cutoff is an hour before scheduled tipoff.

| Split | Both before screening | One before | Both usable | One usable | Two usable PDFs |
| --- | ---: | ---: | ---: | ---: | ---: |
| TRAIN | 3,002 | 6,234 | 2,977 | 6,219 | 202 |
| DEV | 379 | 918 | 376 | 921 | 90 |

Of 13,914 candidate documents, 13,846 yield 19,468,903 words of screened prose. Keep 49 local OCR recoveries with matching source and extraction hashes. Exclude 4 failed screens, 31 empty readings and 33 documents with duplicated text. The broader index uses the same source with a different extraction on 126 of the team documents in the expanded scout packets. It replaces 7 sources and omits 1. Leave these comparisons distinct.

Encode each publication once with its original labels and once with them exchanged. Compare the team that supplied it, the side named in each passage and changes under the label exchange. Estimate win probabilities and four skill differences from earlier seasons. The two-model gate sees the lineup forecast and compact Qwen reading the common preview or its fallback. The three-model gate can also use the team reader. Without a usable publication, the team reader falls back to lineups.

| Encoder | Priced DEV | Games | Team reader | Lineups | Two-model gate | Three-model gate | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MiniLM | Priced DEV | 1,789 | 0.23889 | 0.20422 | 0.20481 | 0.20527 | 0.20142 |
| MiniLM | One note | 920 | 0.24905 | 0.19971 | 0.20070 | 0.20146 | 0.19580 |
| MiniLM | Both teams | 375 | 0.24627 | 0.20191 | 0.20123 | 0.20163 | 0.19880 |
| MiniLM | Two PDFs | 90 | 0.23114 | 0.18389 | 0.18289 | 0.18451 | 0.18093 |

With MiniLM, adding the team reader changes Brier by +0.00040 on priced games with both notes (simultaneous date interval -0.00311 to +0.00391). Keeping the gate fixed and replacing the notes forecast with lineups gives a contrast of -0.00051 in favor of the original when negative (-0.00434 to +0.00332).

### Compact Qwen with text as its only direct input

Use the state before the card. Removing the later card states and perturbing the separate numerical input must leave the probability unchanged. The prose can contain numbers. Train on 13,208 games and use the three reports in place of the preview on 646 of them. The first two language models only predict probabilities. The next two also learn to write from pregame or postmortem-guided teachers. Learn both blends from earlier-season forecasts of the last writer and the lineup network. For an empty prompt the blend defers to lineups.

| Group | Games | Preview | Three scouts | Pregame teacher | Guided teacher | Fixed blend | Learned blend | Lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 5,829 | 0.24576 | 0.24618 | 0.24547 | 0.24550 | 0.21737 | 0.21772 | 0.21808 |
| 2022–23 with scouts | 247 | 0.24415 | 0.24541 | 0.24841 | 0.24746 | 0.21386 | 0.21418 | 0.21405 |
| Priced DEV | 1,789 | 0.24840 | 0.25193 | 0.24700 | 0.24668 | 0.20496 | 0.20527 | 0.20422 |
| DEV with scouts | 246 | 0.24802 | 0.25204 | 0.25003 | 0.25001 | 0.19207 | 0.19215 | 0.19057 |

On DEV with scouts the trained combination network gives Qwen a mean weight of 15.5%. The guided blend changes Brier by -0.00003 against the pregame teacher (-0.00017 to +0.00012) and by +0.00158 against lineups (-0.00306 to +0.00622). Both use simultaneous 95% intervals resampling dates.

### Which way do the reports move the forecast?

Fit the direct adjustment on all 646 TRAIN triples. **10 of its 12 coefficients are negative.** For these, holding the other readings and lineups fixed, stronger support for Home reduces its forecast. Check the sign separately from predictive accuracy. On unambiguous passages in the first blind reading check the classifier agreed with 31 of 43 judgments. Misread passages, correlation among scouts and strength already reflected in lineups can all complicate interpretation.

Requiring nonnegative weights changes Brier from 0.22217 to 0.21353 on 247 held-out TRAIN games and from 0.18780 to 0.18913 on 246 DEV games. The constrained model’s change from lineups on DEV is -0.00144 (simultaneous 95% date interval -0.00399, +0.00110). The direct and constrained versions adjust in opposite directions for 94 games.

The separate fits for 2020–21 through 2022–23 have 11, 10 and 5 negative weights. Only 4 of 12 keep the same sign in all three seasons and the pooled fit. Keeping only these scores 0.18979 on DEV. Requiring all fits to move the forecast in the same direction adjusts 41 games and scores 0.18862. As a check, simulate 10,000 sets of independent TRAIN outcomes at the fixed lineup probabilities, retaining the observed correlations between reports. 3.6% of fits have at least ten weights of either sign. This idealization assumes the lineup probabilities are exactly correct and ignores the model search.

**Does the source change the adjustment?** Claude saw a wire preview for 99 of the first 399 TRAIN games, 215 of the next 247 and 242 of 246 DEV games. Fit separate adjustments on all 646 TRAIN triples by wire status, availability of any matchup preview or number of team PDFs. Then randomly reassign the TRAIN categories within season 1,000 times, leaving the evaluated games alone. The last column counts individual randomized fits scoring at least as well on DEV.

| How the correction is fitted | Earlier TRAIN (247) | DEV (246) | Random refits as good |
| --- | ---: | ---: | ---: |
| Lineups alone | 0.21405 | 0.19057 | — |
| All packets together | 0.22217 | 0.18780 | — |
| Wire or other | 0.21658 | 0.18883 | 37.7% |
| With or without a preview | 0.21883 | 0.18702 | 3.1% |
| By team PDF count | 0.21847 | 0.18916 | 47.6% |

All 246 DEV packets have a preview. For that split the correction therefore comes from 456 TRAIN triples. It changes Brier by -0.00091 versus the average forecast from the reassigned fits (simultaneous 95% date interval -0.00296, +0.00113). None of the source rules beat lineups in the earlier TRAIN season. Treat the apparent DEV improvement as exploratory.

Remove one paragraph at a time without refitting. On the 375 DEV games with reports, across 6,567 paragraphs the median largest change per game is 2.60 percentage points. On 44 games a paragraph moves Home at least five points. In 171 games at least one removal cancels or reverses the adjustment. Keeping lineups unchanged on these games scores 0.20209. A gate trained on sensitivity to deletions scores 0.20150. These are exploratory checks on the same reports.

### Corrected source archive

**Use this section for decisions.** The updated collector found modification times after the pregame deadline for 614 FOX editions in the earlier TRAIN archive. Their text may have changed. All were outside the scout packets. Remove the editions, keep every outcome, and accept only sources available by the cutoff. Of the 614 games, 365 have another preview, 196 have team material and 53 revert to numerical inputs. Exclude commercial excerpts. Validate the 696 archived ESPN extracts against their receipts and expose only the pregame passages to models. The corrected snapshot contains text for 13,019 of 13,208 TRAIN games and all 1,794 DEV games.

Article-based experiments below the corrected analysis, including player-news baselines, format comparisons and Qwen fits with the prior archive, are historical until rerun. The Claude packets and numerical network used none of the 614 editions.

**Injury timing.** Apply the earlier of the released game deadline and the injury feed deadline. Two status profiles changed. One pending TRAIN packet used an edition five seconds after the earlier deadline. Replace it before generation and check all 892 packets. Refit all 18 price-free lineup variants where the corrected counts could affect predictions. An unaffected season reproduced exactly and the same five models formed the ensemble. On 1,789 quoted DEV games, lineup Brier moved from 0.20419 to 0.20422. On all 246 report-eligible DEV games, lineups already score 0.19057 against the market’s 0.19131. The date interval for the gap spans zero (−0.00938 to +0.00790). Compare report gains on the same games against **both** benchmarks.

| Forecast | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | — | — | 0.19131 |
| Lineup network | 0.21808 | 0.21971 | 0.20413 | 0.19057 |
| Adjust with words near each team | 0.21805 | 0.21933 | 0.20431 | 0.19009 |
| Project appearances from player mentions | 0.21815 | 0.21988 | 0.20413 | 0.19051 |
| Restrict to health language | 0.21807 | 0.21967 | 0.20402 | 0.19043 |
| Shuffle status cues during training | 0.21804 | 0.21965 | 0.20404 | 0.19042 |
| Fixed blend of text and lineups | 0.21735 | 0.21898 | 0.20505 | 0.19210 |
| Learn trust from both probabilities | 0.21747 | 0.21885 | 0.20505 | 0.19209 |
| Add source and text features to that network | 0.21889 | 0.21938 | 0.20778 | 0.19639 |

The paired columns here mean eligible inputs, regardless of whether Claude has finished. Omit the market when a group lacks prices. On all 1,789 quoted DEV games, lineups score 0.20422, the fixed blend 0.20513, the richer network 0.20787 and the cutoff price 0.20142. The change versus the fixed blend was +0.00274 (simultaneous 95% date interval +0.00046, +0.00502). Its average text weight was 29.6% versus 13.8% in the fixed blend.

**What the words help predict.** In 12,207 named DEV player-games with complete participation data, adding phrases to history reduces appearance Brier from 0.04199 to 0.03996. The change mostly comes from 1,592 cases where the pregame status could not be matched (0.09864 to 0.08396). In 10,615 matched cases it moves from 0.03349 to 0.03336. Across named players mean absolute minutes error rises from 4.85 to 4.91. The appearance adjustment changes game Brier by -0.00001 on quoted DEV (simultaneous interval -0.00007, +0.00005).

**Deciding when to use participation news.** Fit the weight on earlier player-level forecasts. Across the 12,207 named DEV player-games a fixed weight scored 0.03984, a small network scored 0.03951 and separate weights by status coverage scored 0.03945. On the 1,789 quoted games the network moved win Brier by −0.00001 versus lineups. Restricting the adjustment to missing statuses moved it by −0.00006 (simultaneous date interval −0.00024 to +0.00011). This is evidence for predicting availability. An improvement in game forecasts remains uncertain.

### Is calibration the main obstacle?

On the 1,789 quoted DEV games, the lineup network has lower ten-bin calibration error (0.00076) than the moneyline (0.00140). The market ranks outcomes better (AUC 0.7501 versus 0.7417). A strictly increasing rescaling preserves those rankings.

This table uses all 374 quoted DEV games with three scouts. Each training count refers to sets of reports. The outcome loss uses all 13,208 TRAIN games. Compare the pregame teacher with the same teacher after feedback from TRAIN outcomes. Lower calibration error and higher AUC are better. Correlation with the market is descriptive. Only the balanced Brier column gives home wins and losses equal total weight.

| Model and number of TRAIN triples | Brier | Balanced | Calibration, 5 bins | 10 bins | 20 bins | AUC | Market correlation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Lineups | 0.20229 | 0.20538 | 0.00187 | 0.00508 | 0.01111 | 0.7451 | 0.962 |
| Moneyline | 0.19915 | 0.20232 | 0.00300 | 0.00638 | 0.00822 | 0.7553 | 1.000 |
| Compact Qwen / 646 / forecast only | 0.20710 | 0.21060 | 0.00784 | 0.01134 | 0.01447 | 0.7347 | 0.933 |
| Compact Qwen / 646 / pregame | 0.20846 | 0.20989 | 0.00544 | 0.00931 | 0.01383 | 0.7331 | 0.933 |
| Compact Qwen / 646 / postmortem | 0.20859 | 0.20972 | 0.00496 | 0.00854 | 0.01189 | 0.7330 | 0.933 |
| Compact Qwen / 646 / postmortem with lineups | 0.20227 | 0.20455 | 0.00351 | 0.00879 | 0.01216 | 0.7442 | 0.956 |

**Compact Qwen · 646.** Changing only the teacher changed Brier by +0.00013 (-0.00045 to +0.00070), ten-bin calibration error by -0.00077 (-0.00539 to +0.00385) and AUC by -0.00014 (-0.00143 to +0.00115).

Use [Jajal et al.](https://arxiv.org/pdf/2607.09921) as a guide to ten-bin diagnostics. We choose equal-width bins. For continuous forecasts, Brier equals base uncertainty plus calibration error minus resolution plus [the within-bin correction](https://empslocal.ex.ac.uk/people/staff/dbs202/publications/2008/stephenson-brier.pdf). The scorecard recomputes all four terms with both sets of weights. Resample entire dates in the paired group 10,000 times and recompute all three differences. The approximate 95% intervals cover 18 simultaneous comparisons in this diagnostic, conditional on the fitted forecasts. Sparse bins can inflate both calibration error and resolution. No probabilities were fitted to DEV.

### Compact Qwen training choices

Adapt three elements from [Jajal et al.](https://arxiv.org/pdf/2607.09921) to NBA wins. Compare pregame and postmortem teachers, class balancing and soft labels in the same joint writing and forecasting objective. The smoothed TRAIN label uses 70% of the observed outcome and 30% of the pregame price where available. Neither prices nor postmortem labels appear in prediction inputs. Weighted training balances the two outcomes and reweights columns in each batch.

| Teacher and recipe | DEV · 1,789 priced | DEV · 374 with reports | Equal class weight on those 374 | AUC on those 374 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.19915 | 0.20232 | 0.7553 |
| Lineups | 0.20422 | 0.20229 | 0.20538 | 0.7451 |
| Forecast only | 0.20990 | 0.20710 | 0.21060 | 0.7347 |
| Pregame · outcome | 0.21011 | 0.20846 | 0.20989 | 0.7331 |
| Pregame · smooth | 0.21061 | 0.20775 | 0.21152 | 0.7346 |
| Pregame · weighted | 0.21258 | 0.21415 | 0.21063 | 0.7332 |
| Pregame · weighted and smooth | 0.20974 | 0.20940 | 0.20944 | 0.7342 |
| Postmortem · outcome | 0.21008 | 0.20859 | 0.20972 | 0.7330 |
| Postmortem · smooth | 0.21085 | 0.20761 | 0.21139 | 0.7345 |
| Postmortem · weighted | 0.21256 | 0.21459 | 0.21081 | 0.7331 |
| Postmortem · weighted and smooth | 0.20970 | 0.20938 | 0.20923 | 0.7343 |
| Selected model plus lineups | 0.20523 | 0.20273 | 0.20600 | 0.7438 |

Ordinary Brier is the primary metric. The class-balanced column gives home wins and away wins equal weight for comparison with the paper. With the ordinary outcome loss, the postmortem teacher changes Brier by +0.00013 versus the pregame teacher (simultaneous date interval -0.00041, +0.00066). For the postmortem writer, smoothing and weighting together change Brier by +0.00080 (-0.00143, +0.00303). Selection on 459 held-out TRAIN triples chose postmortem · smooth. The gate learned from earlier-season forecasts and put 28.2% on the chosen reader on average across DEV.

Use all 375 DEV report triples, including one without a price. For the postmortem teacher, compare the outcome target with the combined changes on the original sample (246 games, 0.20182 to 0.20212), the other priced games (128 games, 0.22159 to 0.22335) and every game with reports (375 games, 0.20857 to 0.20940). The table keeps the price comparison on matched games. For the other 1,419 DEV games the reader uses pregame inputs without the three reports.

**Can a second reading teach Qwen to pick better evidence?** Move the paragraphs in one or two of the three reports. Claude reread every TRAIN triple. It retained 56.2% of the marked content that moved and selected 19.8% of the old slots. Train Qwen to anticipate the marks while keeping the target column and win label fixed. Compare the first reading, both readings matched by content and both matched by position. The last comparison deliberately assigns the second reading to the wrong text. No game receives marks at inference.

| Postmortem supervision | No selector | First pass | Two passes | Same slots | Two passes minus slots, simultaneous 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN · 247 | 0.22071 | 0.22051 | 0.22077 | 0.22072 | +0.00005 (-0.00044, +0.00053) |
| Original DEV · 246 | 0.20182 | 0.20250 | 0.20259 | 0.20219 | +0.00040 (-0.00028, +0.00108) |
| Additional priced DEV · 128 | 0.22159 | 0.22251 | 0.22263 | 0.22196 | +0.00067 (-0.00044, +0.00177) |
| All priced with reports · 374 | 0.20859 | 0.20935 | 0.20945 | 0.20896 | +0.00049 (-0.00008, +0.00106) |
| All priced DEV · 1,789 | 0.21008 | 0.21037 | 0.21036 | 0.21024 | +0.00012 (-0.00001, +0.00024) |

The two readings changed Brier by +0.00087 (-0.00080, +0.00253) versus no selector on the 374 priced games with reports. Choosing among the nine forecasts on 459 earlier TRAIN triples selected forecasting alone. Its Brier on those 374 DEV games was 0.20710 alone and 0.20249 in the learned blend with lineups.

### What do the three reports add to fixed numbers?

Fit the same price-free numerical forecast on all 13,208 TRAIN games. Freeze it. On the 646 games with three scouts, teach Qwen to adjust its log odds using the hidden state after the last report and before the numerical card. Compare direct supervision with two different teachers for the writing task. The scouts can discuss numbers. Only the later numerical card is hidden from the correction.

Add just that change in log odds to the separate lineup network. Compare the full change with a constant weight and a network that learns from the two forecasts and their disagreement. Train both weights on the 459 games where a model had earlier seasons of scout reports to learn from. No text adjustment applies without the reports. Unpaired articles stay out of this comparison.

**Compact Qwen** on 246 DEV games with all three reports. The frozen numerical forecast scores 0.19820, lineups 0.19057 and the market 0.19131.

| Training | With numbers | Applied to lineups | Fixed blend | Learned blend | Mean learned weight |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forecast loss alone | 0.20422 | 0.19607 | 0.19057 | 0.19055 | 3.6% |
| Pregame teacher | 0.20598 | 0.19788 | 0.19057 | 0.19056 | 3.3% |
| Postmortem teacher | 0.20565 | 0.19758 | 0.19057 | 0.19055 | 3.2% |

The change from a pregame teacher to a postmortem teacher in the learned blend is -0.00001 (simultaneous 95% interval over 151 dates -0.00004 to +0.00002).

### Do the selected facts survive the rewrite?

Within each scout, compare a passage the postmortem teacher marked with a passage it skipped. Count how often the final column is more similar to the marked passage, giving ties half credit. Average first within a scout and then within a game. Use TF–IDF word pairs and single words with a vocabulary from 187 earlier TRAIN games. For the semantic check use MPNet on both assignments of the team labels. Each row uses matching columns with and without highlights on TRAIN games from 2021–22 and 2022–23. A score of 50% is chance.

| Writer | Games | Words · pregame | Words · guided | MPNet · pregame | MPNet · guided | Longer passage | Earlier passage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude final report | 459 | 68.0% | 74.5% | 65.2% | 67.4% | 68.8% | 60.5% |
| Compact Qwen first draft | 459 | 59.9% | 61.5% | 60.4% | 62.1% | 68.8% | 60.5% |

Claude final report on 459 pairs changed word alignment by +6.51 percentage points (+3.96 to +9.05) and MPNet alignment by +2.27 points (+0.56 to +3.97). Compact Qwen first draft on 459 pairs changed word alignment by +1.52 percentage points (-1.24 to +4.29) and MPNet alignment by +1.66 points (-1.19 to +4.52). Intervals jointly cover eight within-row comparisons using 10,000 date resamples. The length and position columns give the result of simply choosing the longer or earlier paragraph. Similarity measures what survived compression. It does not establish forecast value.

To discount the natural appeal of a passage, subtract its similarity to the pregame column from its similarity to the guided one before ranking the pair. Claude final report favored the marked passage on 57.7% of comparisons by word overlap and 54.3% by MPNet (51.9% to 56.7%). On the 196 games with opposite choices after moving the same paragraphs, the MPNet rate for the original choice was 59.4%. Compact Qwen first draft favored the marked passage on 51.6% of comparisons by word overlap and 53.3% by MPNet (50.6% to 56.0%). On the 196 games with opposite choices after moving the same paragraphs, the MPNet rate for the original choice was 45.8%.

A second teacher sees the same text in a rotated order. Compare the original guided summary with the newly selected content and with the paragraphs that originally occupied those slots. Claude final report on 436 games had a difference of +15.74 percentage points for the newly marked content minus the original passages in the same positions (paired interval +11.86 to +19.58). Compact Qwen first draft on 436 games had a difference of +12.03 percentage points for the newly marked content minus the original passages in the same positions (paired interval +8.07 to +15.87).

### Does writing before answering help?

For each adapter, write five columns on each of 459 earlier TRAIN games and all 246 paired DEV games. The model for each TRAIN game predates its season. Generate from unmarked scout reports. The training teachers differ in who selects the important passages. The postmortem teacher can use TRAIN outcomes. Both final writers see only pregame information. Replayed 1,410 pregame forecasts. 1 required another pass at training precision after the faster decoder differed by at least 0.4 percentage points. The largest initial gap was 0.410 points and the largest verified gap was 0.398. The forecast used for scoring stays fixed.

**Writing quality.** Stop at 520 tokens. Count finished attempts out of 1,230. Count games with at least one finished and screened column out of 246. For screened text, measure the share of eight-word sequences from the source, the fraction of repeated four-word sequences, whether both sides are named and the mean count of distinct numbers absent from the scouts. A new number warrants checking and need not be wrong.

| Training and sampling | Finished | Usable games | Copied | Repeated | Both sides | New numbers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 32.8% | 180 | 61.1% | 18.7% | 55.3% | 0.2 |
| Compact Qwen · 0.2 · pregame | 53.3% | 221 | 55.2% | 17.9% | 50.2% | 0.2 |

**Brier after writing.** Ask which side wins in both label orders before and after writing. Compare recalibrating the answer alone with adding it to the independent forecast head. Fit both readouts on earlier TRAIN forecasts. The median uses all five attempts, including capped text. A failed screen falls back to the direct answer. The finished-only check uses the direct answer when none finish. The last column combines the adjusted forecast with lineups using agreement and draft quality. On the same games lineups score 0.19057 and the moneyline scores 0.19131.

| Model | Forecast head | Ask now | After five | Finished only | Adjust now | Adjust after five | Learned blend |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 0.20159 | 0.25050 | 0.25078 | 0.25003 | 0.20203 | 0.20186 | 0.19116 |
| Compact Qwen · 0.2 · pregame | 0.20179 | 0.25758 | 0.25632 | 0.26294 | 0.20443 | 0.20408 | 0.19326 |

**Does choosing one draft work better?** Give priority to finished, screened drafts. When none finish, consider all screened drafts. Choose one without seeing its forecast. The agreement rule takes the draft with the highest mean word similarity to the others, inspired by [minimum Bayes risk decoding](https://arxiv.org/abs/2111.09388). The editor uses the predicted probability of a teacher highlight to weight paragraph similarities above each scout’s average. Contrast with a position and length model, the opposite choice and minimizing copying and repetition. All six adjust the head from the same letter and decimal questions. The rightmost column measures how much closer the editor gets to teacher picks than the first usable draft does, on earlier TRAIN games. It is a difference in cosine similarity gaps between chosen and skipped paragraphs. Positive favors the editor.

| Model | First usable | Agreement | Editor | Format | Opposite | Original wording | TRAIN alignment change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 0.20180 | 0.20153 | 0.20149 | 0.20110 | 0.20124 | 0.20136 | +0.0115 |
| Compact Qwen · 0.2 · pregame | 0.20856 | 0.20920 | 0.20752 | 0.20613 | 0.20673 | 0.20763 | +0.0206 |

**What survives the rewrite?** A second reader compares both team assignments to extract the same four basketball advantages from Qwen’s columns as from the scouts. Adjust lineups from 459 earlier out-of-season games when comparing averaged readings. Also fit on all 646 sets of scouts or postmortem teacher columns before applying the same adjustment to student writing. This checks for a [difference between training and generated text](https://arxiv.org/abs/2306.13649). The last column tests an additional adjustment on top of all 12 direct scout signals.

| Model | Scout mean | Draft mean | First usable | Editor | Fit on scouts | Fit on teacher | Add to direct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 0.19031 | 0.19203 | 0.19043 | 0.19059 | 0.19280 | 0.19127 | 0.18887 |

### Can the writer learn which draft to submit?

Adapt the [generate and rank approach](https://arxiv.org/abs/2110.14168). For every pair of drafts of a TRAIN game, model the difference in how closely they match Claude’s final column or the passages selected in the postmortem. Use a ridge regression with equal total weight per game. Inputs cover repetition, copying, length, coverage of the two sides and similarity to each scout and to the other drafts. The selector sees no answers, prices or outcomes.

Fit on 212 earlier games to evaluate alignment on 247 TRAIN games. Use all 459 earlier games to select on DEV. The next two columns after the selection rule measure changes from the first usable draft in similarity to the postmortem column and in the similarity gap between chosen and skipped passages. Both are cosine measures, not factual accuracy. DEV counts refer to switches from the first usable draft. **Copied** measures eight-word overlap. The final two columns use earlier letter and decimal answers to adjust Qwen or lineups on 246 DEV games.

| Model | Writing teacher | Selection rule | Column Δ | Highlights Δ | Switched | Copied | Qwen | Lineups |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · temperature 0.2 | Postmortem | First usable | +0.0000 | +0.0000 | 0 | 56.6% | 0.20180 | 0.19068 |
| Compact Qwen · temperature 0.2 | Postmortem | Postmortem column | +0.0226 | -0.0034 | 123 | 68.7% | 0.20156 | 0.19047 |
| Compact Qwen · temperature 0.2 | Postmortem | Highlights | +0.0115 | +0.0126 | 125 | 61.0% | 0.20133 | 0.19044 |
| Compact Qwen · temperature 0.2 | Postmortem | Pregame column | +0.0229 | -0.0039 | 116 | 68.7% | 0.20154 | 0.19042 |
| Compact Qwen · temperature 0.2 | Postmortem | Difference | +0.0097 | +0.0043 | 129 | 57.1% | 0.20161 | 0.19058 |
| Compact Qwen · temperature 0.2 | Postmortem | Writing features | +0.0225 | -0.0031 | 118 | 69.8% | 0.20152 | 0.19040 |
| Compact Qwen · temperature 0.2 | Postmortem | Shuffled rewards | +0.0015 | +0.0028 | 134 | 56.9% | 0.20134 | 0.19028 |
| Compact Qwen · temperature 0.2 | Postmortem | Consider capped text | +0.0434 | +0.0138 | 213 | 83.9% | 0.20161 | 0.19070 |
| Compact Qwen · temperature 0.2 | Pregame | First usable | +0.0000 | +0.0000 | 0 | 52.7% | 0.20856 | 0.19441 |
| Compact Qwen · temperature 0.2 | Pregame | Postmortem column | +0.0295 | +0.0122 | 128 | 67.3% | 0.20686 | 0.19309 |
| Compact Qwen · temperature 0.2 | Pregame | Highlights | +0.0227 | +0.0196 | 139 | 61.7% | 0.20741 | 0.19344 |
| Compact Qwen · temperature 0.2 | Pregame | Pregame column | +0.0293 | +0.0113 | 123 | 67.8% | 0.20685 | 0.19306 |
| Compact Qwen · temperature 0.2 | Pregame | Difference | +0.0234 | +0.0115 | 139 | 51.5% | 0.20825 | 0.19396 |
| Compact Qwen · temperature 0.2 | Pregame | Writing features | +0.0291 | +0.0088 | 124 | 69.1% | 0.20627 | 0.19259 |
| Compact Qwen · temperature 0.2 | Pregame | Shuffled rewards | +0.0159 | -0.0037 | 153 | 52.2% | 0.20647 | 0.19251 |
| Compact Qwen · temperature 0.2 | Pregame | Consider capped text | +0.0577 | +0.0287 | 214 | 81.1% | 0.20623 | 0.19239 |

Compact Qwen · temperature 0.2. Selecting for teacher wording changed Brier by -0.00025 (-0.00105 to +0.00055) against taking the first usable postmortem-trained draft. Intervals jointly cover the selection variants and both writers for each sampling scheme, with game dates resampled. Here the difference rule favors similarity to the postmortem column over similarity to the pregame one. Shuffling reassigns rewards within each game.



### Earlier archive and baseline results

The [first 646-teacher study](https://github.com/TommySini/nba-deep-learning-forecasting/blob/c3cf99c242c79b40da9bc0f827b580c813a50d05/docs/autoresearch.md#full-training-split-on-the-mac) preserves the original 246-game report analysis, source and team controls, Brier decomposition, margin and participation experiments, writing objectives and 63-game follow-up. The scorecard retains the paired comparisons. The new summary focuses on the larger sample and experiments that changed.

Render the [aggregate results](../results/local_forecasting.json) without loading private evidence or model weights.

```sh
.venv/bin/python scripts/experiment_dashboard.py --study results/local_forecasting.json runs/experiments/local_forecasting/full-study/scorecard.html
```

The scorecard opens on corrected results. The [prior experiment log](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0860869df957aecd1591f7f4a1491f6adb8797e2/docs/autoresearch.md#earlier-archive-and-baseline-results) preserves the full sequence of ablations, references and the superseded article comparisons. Use the updated numbers above when deciding what to try next.

**What changed in the statistics model.** The earlier network used team rolling statistics. The lineup ensemble updates opponent-adjusted team strength from completed game days, estimates playing time from recent rotations and pregame availability, and weights earlier player production by those projected minutes. Five models selected on rolling TRAIN forecasts learn corrections to that estimate. The text forecast is trained independently. The separate combination network learns from predictions on games neither base fit trained on. It never receives a market price.

**Lessons from the pilots**

- [Style and mechanism](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0860869df957aecd1591f7f4a1491f6adb8797e2/docs/autoresearch.md#what-does-the-writing-teach-qwen) need separate checks. Extra training on columns improved next-token prediction on held-back TRAIN games. An early combination gain on 60 DEV games disappeared on the next 35. Keep the blind column, forecast-only and reassignment controls.
- In the [second blinded reading check](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0860869df957aecd1591f7f4a1491f6adb8797e2/docs/autoresearch.md#checking-what-the-scouts-contribute), 82 of 144 TRAIN paragraphs clearly favored one side on the named skill. The larger DeBERTa reader agreed on 65. Whether the side then gained that advantage in the game is a different question. In the combined checks, the side favored by a highlighted passage led the corresponding statistic in 14 of 30 clear cases. For other passages it was 47 of 95.
- The [full-article comparison](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0860869df957aecd1591f7f4a1491f6adb8797e2/docs/autoresearch.md#shared-preview-replication) tested assigning the same preview to the matchup as a whole, separating mentions by team, and exchanging Home and Away. Compare these on the same games, with identical numeric information. The underlying team notes remain a selected corpus.

## Reading the local pilot

Render the [aggregate results](../results/local_forecasting.json) alongside the ledger with the command below. Within each panel, choose the statistics model, either blend with counts or the cutoff moneyline as the reference. Negative differences favor the challenger. The intervals resample dates 10,000 times. They omit uncertainty from repeated model selection. Some groups overlap. TRAIN describes the fits.

```sh
.venv/bin/python scripts/experiment_dashboard.py --pilot results/local_forecasting.json runs/experiments/dashboard.html
```

**Which split to trust.** Keep the chronological comparison. As a check, train on earlier seasons and score one season at a time from 2018–19 through 2023–24. Use whole-season shuffles to check sensitivity to training membership. Refit every learned stage, including the writer, before interpreting shuffled report scores. For a new model, freeze the recipe and timestamp forecasts for future games. The published holdout stays separate.

**Earlier baseline.** Use the previous season's rating, updated with current net rating, rest and pregame injury counts. The table reports game-weighted Brier on three overlapping groups. Each shuffle uses six folds and covers the same 14,404 games.

| Model | DEV, 1,794 games | Rolling, 7,025 games | Shuffles, seeds 230, 231, 232 |
| --- | ---: | ---: | --- |
| Published statistics network | 0.21636 | 0.22235 | 0.21654, 0.21652, 0.21699 |
| Net rating blend + counts | 0.21212 | 0.21960 | 0.21485, 0.21485, 0.21510 |
| Blend + prior season | 0.21032 | 0.21816 | 0.21314, 0.21314, 0.21337 |

Starting the prior at half the previous rating improved DEV by 0.00121. Using the full previous rating on the margin half of the blend improved it by 0.00180 (95% interval 0.00024 to 0.00336). That choice also minimized rolling TRAIN Brier among fractions 0, 0.25, 0.5, 0.75 and 1. All variants were explored on DEV. In 865 rolling games where both teams had played fewer than ten times, the improvement was 0.00567. The 2020–21 season went the other way. The benefit on DEV survived excluding each team in turn.

On 1,789 quoted DEV games the prior-season blend scores 0.21042 versus 0.20142 for the moneyline. Removing market smoothing from the training targets gives 0.21052. Weighting absences by prior player impact brings the smoothed model to 0.20969, with an uncertain advantage over counts alone. Keep that variant as a challenger until name links to earlier box scores are validated.

Before adding last season's rating, including reasons for absences and probable and available status counts improved chronological DEV by 0.00065, but missed the shuffle criterion. Adding full-name mentions in previews failed to improve the player-impact model. Keep the three status counts.

**How the team mix changes the answer.** Cleveland appears in 22 of the original 68 DEV report games. A correction using only home and away identities on top of stats scores 0.1537 there, versus 0.1572 with reports and 0.1628 for stats. On the other 1,726 games the identity correction makes stats worse (0.2213 versus 0.2185). The report change on 68 games is −0.00567 with a 95% interval of −0.01177 to +0.00139. This selected sample cannot support a league-wide claim.

As a sensitivity check, draw 100 sets of 270 games from 890 eligible DEV games without paired articles. Give each team nine home and nine road appearances. The blend with counts beats published stats in all 100 sets. Weighting absences by prior player impact improves the blend in 51. The sets overlap and measure how much the choice of games matters.

**A broader source for the next report experiment.** The editorial matchup previews in [PR #17](https://github.com/TommySini/nba-deep-learning-forecasting/pull/17) provide one article per game. The screened snapshot covers 6,924 TRAIN and 1,677 DEV games. All 30 teams appear 99 to 118 times in DEV, including Cleveland 103 and New York 114. The scorecard compares 1,673 quoted games. These are different from the original paired team notes.

Keep only editorial sources available by the cutoff. Reject price and result flags, DEV games the original writer saw and articles lacking text attributable to both sides. Counting basketball words in sentences mentioning one team at a time hurts the blend. Raising the ridge penalty from 10 to 100 based on rolling TRAIN results narrows the difference to +0.00013 on 1,677 DEV games (95% interval −0.00092 to +0.00116). A team mention does not always identify the subject. Test specific claims against the source before scaling prose generation.

**What the reports contain.** Claude Sonnet 4.6 wrote home, away and matchup sections from one anonymous pregame card per prompt. It saw rounded statistics, availability and counts of surname matches in screened team notes. This is a small test of synthesis, with neither independent research agents nor full articles. Discard all outputs and adapters from the earlier batched attempt. In 66 of its 89 DEV games a writing prompt included pregame facts for a later game.

The replacement sample has 45 TRAIN games and 48 DEV games after three TRAIN prompt checks. Before fitting, check the sections against their cards and the summary targets against their sections. The review changed at least one input section for 44 games and 54 summary targets or references. Corrections include removing unsupported winning streaks, fixing reversed shooting comparisons and removing injury claims that only appeared on the card. Editorial review is a separate intervention. Keep the unedited controls distinct.

**How to read the language-model comparison.** Neither base model has a demonstrated clean cutoff for all the seasons used here. In a separate closed-book check on 60 TRAIN games, Claude supplied five exact scores from dates and team names alone. The two Qwen models supplied none. The 48 anonymous DEV games include 29 clubs, at most five appearances per club and no Knicks games. Every forecast reads only the home, away and matchup sections. There is no independent Claude forecaster in the clean comparison.

The local adapters use different memory budgets. Qwen4-35B-A3B at three bits updates 172,032 parameters in its last full-attention layer. Qwen2.5-14B at four bits updates 2,097,152 parameters across eight layers. These trials compare two feasible recipes on one Mac. They cannot isolate the effect of model generation, size or quantization.

- **Decimal targets.** Train the adapter to write one sentence followed by the target rounded to two decimal places. Sample five times at temperature 0.2. Use the median of at least three valid forecasts, otherwise 0.50. The target formula gives no examples inside (0.30, 0.70). Both fine-tunes put all 48 medians at 0.20 or lower or 0.80 or higher. Qwen2.5 picked Home in 44 games and Qwen4 in 28. Home won 24.
- **Separate probability loss.** Alternate summary generation and binary cross-entropy on the relative probabilities of the Home and Away tokens. Fit a calibrator using predictions on each of the three TRAIN seasons from adapters fitted to the other two seasons. Qwen4 scores 0.24746 and Qwen2.5 scores 0.24830. Neither beats published stats at 0.22424 or the moneyline at 0.21935.
- **Factual support.** One assistant reviewed the summary nearest each median against the three inputs, without the outcomes or final probability field. The reviewer knew the model. Flags count contradictions and unsupported details such as calling an absent player a starter. Both fine-tunes passed the format and phrase screen 41 times. Among those passes the reviewer still flagged 11 Qwen2.5 and 23 Qwen4 summaries. Three untuned Qwen4 cases had no valid median. On the 45 comparable cases, fine-tuning reduced Qwen4 flags from 35 to 25.

| Decimal forecaster | DEV Brier on 48 | Change from base (95% interval) | Valid draws | Flagged summaries |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5 base | 0.24020 | | 240/240 | 13/48 |
| Qwen2.5 fine-tuned | 0.38074 | +0.14054 (+0.03295 to +0.25678) | 240/240 | 13/48 |
| Qwen4 base | 0.25865 | | 216/240 | 35/45 |
| Qwen4 fine-tuned | 0.28717 | +0.02852 (−0.04646 to +0.10151) | 239/240 | 26/48 |

**How to measure the value of text.** A second experiment supplies three summaries of statistics and availability, one game per context. It uses 646 TRAIN games and 246 DEV games with notes for both sides, including the 48 above. The same models also face a disjoint team-balanced group of 270 DEV games. No article text enters this experiment. Compare with the exact same numbers in a simple logistic model, and ask whether adding Qwen vectors improves a model that already has the numbers.

On these 516 games, a logistic model with the same numeric features averages 0.23061 across 100 training samples of 45 games, 0.21124 with 180 and 0.20399 with 540. The single fit on all 646 scores 0.20306. The moneyline scores 0.19344. These comparisons measure sensitivity to training size on fixed DEV games. They do not predict what a larger language-model fit would achieve.

### Independent forecasts and a learned combination

Keep the statistical model and the report forecaster independent. Select each recipe on TRAIN before fitting the combination. In the structured pilot, Qwen4 saw 646 distinct forecasting targets and 45 auxiliary summaries. Its three inputs described the same statistics and availability fields in a fixed format. Some of that information overlaps with the statistics model. Neither model receives the other's forecast.

For every TRAIN game used by the combiner, fit Qwen on the other two seasons and statistics on earlier seasons. The statistics model also holds out seasons internally when learning the injury correction. Freeze both forecasts. In `combine_forecasts`, standardize the two log odds using TRAIN only. A four-unit tanh network learns a correction to the statistical log odds by minimizing Brier. Average five seeds. Repeat with just the statistical forecast to measure the benefit of recalibration. Score DEV with both underlying models refitted on their full TRAIN sets.

| Forecast on the same 516 DEV games | Brier |
| --- | ---: |
| Cutoff moneyline | 0.19344 |
| Statistics with prior season and injuries | 0.20083 |
| Qwen4, untuned with TRAIN calibration | 0.22158 |
| Qwen4, trained on probabilities and summaries | 0.22930 |
| Same trained Qwen4 with TRAIN calibration | 0.23183 |
| Average of statistics and calibrated trained Qwen4 | 0.20917 |
| Two-input logistic regression | 0.20236 |
| Statistics recalibration network | 0.20126 |
| Statistics and trained Qwen4, separate network | 0.20154 |

The network changed Brier by +0.00071 relative to statistics alone (paired 95% interval −0.00015 to +0.00156). Using a forecast learned from frozen Qwen4 hidden states yielded 0.20122 (change +0.00039, interval −0.00019 to +0.00098). Each of three nested TRAIN checks selected mean pooling, ridge penalty 5 and 30% target smoothing. Both intervals include zero. Keep the statistical forecast as the benchmark. The [specialist experiment](writer.md#three-specialists-and-a-train-only-teacher) measures whether additional evidence changes this comparison.

## Rules the agent must not break

- Pregame inputs only: every source at or before tipoff minus 60 minutes. Never feed raw ESPN responses, recaps or results to a model.
- **Market prices are the benchmark, never a model input** (maintainer decision, December 17, 2026). Training targets may still blend in the cutoff moneyline at 0.3 weight. Include an outcome-only comparison.
- **Language-model knowledge cutoff.** A model trained on later text may recall game outcomes. For historical results, record the model, evaluation dates and evidence about its cutoff. A later model or a model with observed recall can support only exploratory, anonymized diagnostics. Never treat zero exact matches as proof that a model has no memory. Confirm report claims prospectively on games played after model release, with prompts, model revisions and forecasts recorded before each game cutoff.
- Writer leakage: a game the writer trained on (its teacher saw the postmortem) cannot count as an evaluated game with reports.
- Keep frozen datasets frozen. The published paper results are reproducible from commit `5cb0122` (main after PR #15); later model edits do not need to preserve them.
- Rewrite, don't accumulate: experiments edit the implementing file; no `_v2` copies.

## CPU inner loop (free, runs any time)

The game arrays are cached in `runs/experiments/` by the hashes of their inputs. Use the CPU for architecture, regularization, availability, ensembling, target smoothing, calibration and report-vector tests. Record wall time for each run. Nested season checks take multiple fits.

## Language-model work

Use the M5 Pro with MLX (48 GB unified memory) or the authorized Claude subscription for pilots. The local Qwen4 pilot used a temporary build of [MLX LM PR 2140](https://github.com/ml-explore/mlx-lm/pull/2140) with frozen embedding rows loaded on demand. The standard environment still uses its original packages. Start each recipe with a small TRAIN fixture. Check memory pressure and charging before scaling.

Paid GPU work generates new text or new adapters. Before each launch the agent writes a launch plan, checks the cost ledger (`config/writer_budget.json`; $84.29 available on December 17, 2026, with $17.25 still reserved for the unreconciled `cs230-season-notes-59` job) and waits for maintainer approval. The `cs230` AWS sign-in is bound to Codex only, so Codex or a maintainer launches the job with the scoped worker roles in `infra/aws/`. Validate a small TRAIN-only fixture before any full run.

Make each GPU hour count:

1. **Cache by content hash.** Adapters, reports and vectors are keyed by base model, revision, corpus hash and recipe. Never regenerate what exists.
2. **One adapter for two tasks.** Fit the final report and the probability on the same three pregame reports. Freeze the two independent forecasters before fitting the combination.
3. **Cross-fit once.** Train one adapter per season fold and generate every game's report with the adapter that never saw it. Any later season-shuffled split then reuses those reports with no new GPU work.
4. **Serve adapters together.** vLLM loads the base model once and serves all fold or role adapters as LoRA modules.
5. **Score prospectively.** New 2026–27 games arrive daily and need inference only, never retraining.

## Queue

Status: `next`, `queued`, `needs-decision`, `needs-approval`, `running`, `done`, `dropped`. Lanes: CPU (harness runs), Local (MLX or the Stanford seat, $0), GPU (AWS, paid), Data. The agent works top to bottom within its lane and records results in the ledger, not here.

| Status | Lane | Idea |
| --- | --- | --- |
| done | CPU | Season-shuffled CV for the statistics arms versus the chronological split |
| done | CPU | Pregame injury counts as an optional correction for both neural models |
| done | CPU | Blend the statistics network with season net rating and rest. Compare with and without the injury correction |
| done | CPU | Use the previous season's last pregame rating as the starting strength, checking early and late games separately |
| done | CPU | Test the original report vectors against team identities, earlier unrelated reports and a refit excluding each matchup's two teams |
| dropped | CPU | Cutoff moneyline as an input feature: the market is the benchmark, never an input |
| needs-decision | CPU | All-season nested shuffle: draw TRAIN, DEV and TEST seasons from the fourteen complete seasons 2012–13 to 2025–26 so every season is tested once; this consumes the published TEST period |
| done | Local | Closed-book game recall on 60 TRAIN games using dates and teams only. Claude matched five exact scores. Both Qwen models matched none |
| queued | Local | Screen generated prose for outcome leakage, including final records, playoff results, awards and later trades |
| queued | Data | Extend the pilot's price-language and postgame checks to full source packets before unrestricted text generation |
| done | Local | Measure Qwen2.5-14B and Qwen4-35B-A3B LoRA training and inference on the M5 Pro |
| queued | Local | Season-fold cross-fitted writer adapters, required before any report-arm claim on shuffled seasons |
| done | Local | Cross-fit the 646-game structured Qwen4 pilot and train a separate network to combine its predictions with statistics |
| done | Local | Fit full-split lineup networks and Qwen adapters, compare intermediate targets and text encoders, and learn combinations on earlier-season forecasts |
| running | Local | Give the home, away and matchup scouts room for long-form tactical analysis. Compare a TRAIN column guided by postmortem paragraph selection, random pregame paragraphs and forecast-only training |
| queued | Local | Compare a frontier forecaster on the same isolated sections with calibration fitted on TRAIN. Discard the earlier batched forecasts |
| done | Local | Train a Qwen adapter to condense three reviewed Claude sections and forecast a probability. Compare five-sample medians with a separate binary loss |
| queued | Local | Compare the separate 277 matchup forecast targets built by `scouting.py forecast-examples` only after the small experiments identify a viable probability objective |
| needs-approval | GPU | Qwen4-35B-A3B: TRAIN-only fixture (transformers 5.26 or later, PEFT and bitsandbytes support for its mixture-of-experts and Gated DeltaNet layers) |
| done | CPU | Sweep training-target smoothing weights 0, 0.15, 0.3 and 0.5 in season-shuffled CV |
| done | CPU | Compare five and twenty seeds for the statistics network |
| done | CPU | Fit Platt and isotonic calibration on out-of-season TRAIN forecasts |
| queued | Data | Prospective 2026–27 evaluation against Polymarket and the moneyline, scored as games finish |

## Morning review

The [dashboard](https://app.paradev.com/page/nba-forecasting-autoresearch-22besz) shows the latest runs, the best kept result per arm, season-level DEV scores, budget use and this queue. Maintainers leave comments on it; the agent reads them at the start of each session and turns them into queue edits. Refresh it with:

```sh
.venv/bin/python scripts/experiment_dashboard.py runs/experiments/dashboard.html
paradev pages publish runs/experiments/dashboard.html --page af5ea7c7-2ed7-4463-a129-854b26386ae3 --label "<what changed>"
```
