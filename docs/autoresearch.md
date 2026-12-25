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

**Current recommendation.** Keep the lineup network as the price-free baseline. Across 1,789 quoted DEV games the market scores 0.20142, lineups 0.20422 and the frozen compact blend 0.20507. On the next 63 DEV report sets the frozen compact writer and lineup blend scored 0.23587 against 0.22489 for lineups. The change was +0.01098 (95% date interval +0.00415, +0.01781).

**Most promising use of the reports.** Across 246 DEV games with all three reports, a reader that estimates which team has the edge in shooting, ball security, rebounding and fouls scored 0.18780 after fitting the adjustment on all 646 TRAIN triples. Compare 0.19057 for lineups and 0.19131 for the market. The simultaneous 95% date interval for the change against lineups is -0.00893, +0.00339. On the 247 held-out TRAIN games in 2022–23, this approach lost to lineups (0.22217 against 0.21405). This is a candidate for a future check.

**Original scout adjustment.** On the 246 DEV games with completed and scored scouting reports, the three-scout adjustment scores 0.19089 against 0.19057 for lineups and 0.19131 for the market. On the 151 games added after the original 95, it scores 0.20219 against 0.19760 and 0.20322. The simultaneous 95% date interval for the change against the market is -0.01355, +0.01272, and against lineups it is -0.00711, +0.00775. Both intervals include zero. This comparison uses the three Claude reports directly. The Qwen writer is evaluated separately.

**What changed with the next reports.** On the 106 DEV games added after we froze the numerical control, the original scout adjustment scored 0.21594 and the numerical control scored 0.21092. On the 151 games after the first 95, removing any one team leaves the change against lineups between +0.00248 and +0.00654. Treat these checks as exploratory. The delivery groups share historical seasons.

### How much survives the model search?

Compare the 659 distinct forecasts from 835 non-reference rows of the current scorecard, including weak controls. The first selection uses the lowest Brier from 2022–23 out-of-fold TRAIN forecasts in each group. The other selection deliberately picks the best score **after** inspecting that DEV group. These choices can identify different models. Use the DEV minimum to describe the search, never as the expected gain. All 246 eligible DEV games now have reports. Models trained on earlier deliveries retain their original fallback outside their recorded coverage.

| DEV group | Games | TRAIN pick on DEV | Lowest on DEV | Lineups | Market | Below market before adjustment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Quoted | 1,789 | 0.20647 | 0.20343 | 0.20422 | 0.20142 | 0 |
| All scout inputs | 246 | 0.19178 | 0.18671 | 0.19057 | 0.19131 | 229 |
| No team PDF | 90 | 0.26444 | 0.19441 | 0.19963 | 0.20059 | 231 |
| One team PDF | 117 | 0.19759 | 0.18914 | 0.19698 | 0.19611 | 96 |
| Two team PDFs | 39 | 0.15204 | 0.14269 | 0.15042 | 0.15546 | 445 |

For each of 10,000 resamples, draw all 237 game dates with replacement once. Use the same draw across forecasts, both references and the five overlapping groups. Take the 95th percentile of the largest absolute centered change divided by its bootstrap standard deviation. This single simultaneous cutoff (4.34) follows the multiple-comparison principle in [Romano and Wolf](https://www.ssc.wisc.edu/~bhansen/718/RomanoWolf2005.pdf). Repeat over 38 calendar weeks as a sensitivity check.

None of the 659 forecasts had a simultaneous interval entirely below zero against either reference in any group. Week grouping found 1 such differences. The lowest score on scout inputs changes Brier by -0.00460 versus the price (simultaneous 95% interval -0.02380, +0.01461). With two team PDFs the market already scores 0.15546. Lower absolute scores there can reflect easier games. The comparison covers the displayed forecasts conditional on their fits. Earlier development choices, hidden checks and future distribution shifts still require an independent evaluation.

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

### Follow-up on the other 129 two-team DEV games

Freeze three corrections before requesting any of the new reports. Start with the direct twelve weights learned on all 646 TRAIN triples. Compare against lineups on all 129 games and the pregame price on the 128 with quotes. Secondary fits constrain the weights to be nonnegative or use the 456 TRAIN games with a matchup preview. Keep the lineup forecast if any report is missing. Keep all 25 games where either team had played fewer than five times. The original 246 and this group exhaust the 375 DEV games with both team records in this snapshot. The 129 were already included in aggregate statistical evaluations. This checks generalization to new text within DEV. TEST stays closed.

Each packet contains a screened article and notes from both sides. Of the 129 games, 34 have no team PDF, 62 have one and 33 have two. Recover 12 otherwise unreadable documents with local optical character recognition over 370 pages. Their 37,185 additional words can contain transcription errors. The 387 screened texts are distinct from one another and from the original packets. Where available, only an earlier five-game rotation is shown.

The SHA-256 digest of the frozen policy is `08883cfdce6a591fa5598b635c567d91a832370073e2fa9260cbf733370d8d43`. The policy includes the game membership digest, lineup probabilities digest and all three sets of coefficients. Its inputs are private.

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

Use that ranking to reweight paragraphs for the same four-topic correction. Brier moved from 0.22217 to 0.22437 on 247 earlier TRAIN games and from 0.18780 to 0.18771 on 246 original DEV games (-0.00009, simultaneous interval -0.00331 to +0.00313).

### Should a reader emphasize repeated observations?

Borrow the distinction between relevance and redundancy from [Goldstein and Carbonell](https://aclanthology.org/X98-1025/). Compare a paragraph with the closest passage in a different scout’s report using MPNet embeddings averaged across two team namings. Rank similarities within each report, then favor either repeated observations or distinct ones. For the side comparison, find the closest relevant passage on each topic and give it positive weight when both readings favor the same team and a penalty when they disagree. Shuffle those weights within each report and topic for a control.

| Group | Games | Usual | Repeated | Distinct | Same side | Shuffle | Teacher | Teacher + distinct | Teacher + side |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 247 | 0.22217 | 0.22196 | 0.22076 | 0.21903 | 0.22100 | 0.22437 | 0.22339 | 0.22191 |
| Original DEV | 246 | 0.18780 | 0.18671 | 0.18945 | 0.18780 | 0.18801 | 0.18771 | 0.18837 | 0.18787 |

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

### Can a separate network combine three independent forecasts? Compact Qwen with 646 TRAIN triples

The three models train separately but use overlapping information. Lineups use player and team statistics. BGE estimates the three scouts’ judgments on four basketball topics. A logistic regression combines those estimates with 17 pregame measurements. Compact Qwen uses pregame scouting reports when available and a preview otherwise. Fit the forecasts to all 13,208 TRAIN outcomes. The postmortems supervise writing on TRAIN only.

Train a combination network using the 1,230 predictions for 2022–23 made by earlier fits. Its inputs describe the predictions, how much they disagree, variation in estimated judgments, report availability and article length. Average five starts. On DEV it assigned 41.6% to lineups, 58.0% to the BGE forecast and 0.3% to Qwen. In the earlier check only, learn the weights through December 2022 and score the quoted games from January through April 2023.

| Model | Later TRAIN · 682 | Priced DEV · 1,789 | Reports · 246 | Other · 1,543 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.21001 | 0.20142 | 0.19131 | 0.20303 |
| Lineups | 0.21427 | 0.20422 | 0.19057 | 0.20639 |
| Imitate scouts from text alone | 0.24630 | 0.24725 | 0.25084 | 0.24668 |
| 17 measurements alone | 0.21350 | 0.20724 | 0.19724 | 0.20884 |
| Measurements and imitated judgments | 0.21366 | 0.20650 | 0.19799 | 0.20786 |
| Measurements and reassigned judgments | 0.21367 | 0.20732 | 0.19680 | 0.20900 |
| Compact Qwen · postmortem teacher | 0.22113 | 0.20992 | 0.20182 | 0.21122 |
| Lineups and Qwen only | 0.21795 | 0.20632 | 0.19278 | 0.20848 |
| Fixed weights on three experts | 0.21415 | 0.20539 | 0.19539 | 0.20698 |
| Learned weights | 0.21648 | 0.20496 | 0.19416 | 0.20669 |
| Confidence and disagreement only | 0.21520 | 0.20561 | 0.19581 | 0.20717 |
| Shuffle quality information | 0.21696 | 0.20565 | 0.19570 | 0.20724 |
| Start with equal weights | 0.21641 | 0.20517 | 0.19367 | 0.20701 |
| Use pregame teacher | 0.21632 | 0.20499 | 0.19443 | 0.20667 |
| Forecast without writing | 0.21282 | 0.20492 | 0.19442 | 0.20659 |
| Adjust lineups using estimated judgments | 0.21507 | 0.20343 | 0.19071 | 0.20546 |
| Blend with adjusted lineup reader | 0.21818 | 0.20630 | 0.19272 | 0.20846 |

On matched DEV games the learned blend changed Brier by -0.00042 (-0.00144 to +0.00060) versus fixed weights, +0.00075 (-0.00133 to +0.00282) versus lineups and +0.00355 (-0.00044 to +0.00754) versus the market. Adding BGE estimates to the 17 measurements changed Brier by -0.00074 (-0.00181 to +0.00033). Intervals cover 27 comparisons jointly using resampled game dates. The last two rows reuse lineups inside the reader.

### Does the writer correct lineup errors?

Use [Tiwari et al.](https://arxiv.org/abs/2609.12101) to separate standalone accuracy from the value of a correction. Define the change as the writer’s probability minus the lineup forecast. **Gain** averages twice the change times the lineup error (outcome minus forecast). **Cost** averages the squared change. Gain minus cost is the Brier improvement from switching entirely to the writer. The same decomposition applies to adjusting lineups with scout judgments. A negative gain argues against moving even a small fixed fraction toward that model on the observed games.

For the **Blend** column, estimate signed weights summing to one on earlier out-of-season probabilities. Refit by season, freeze for DEV and shrink each source group toward the overall coefficients with 50 games of prior weight. Use one group without scouts and three groups with scouts based on how many full team PDFs supplied text. The count refers to the material supplied, independently of other sources collected afterward. Score only games with a pregame price.

| Writer and TRAIN triples | Group | Games | Writer gain | Cost | Scout gain | Cost | Blend | Lineups | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | Earlier TRAIN | 5,811 | +0.00570 | 0.00916 | -0.00006 | 0.00020 | 0.21722 | 0.21799 | 0.21092 |
| Compact Qwen · 646 | TRAIN with reports | 455 | +0.00655 | 0.00784 | -0.00075 | 0.00261 | 0.22239 | 0.22318 | 0.21952 |
| Compact Qwen · 646 | All priced DEV | 1,789 | -0.00123 | 0.00448 | +0.00058 | 0.00020 | 0.20516 | 0.20422 | 0.20142 |
| Compact Qwen · 646 | Reports | 246 | -0.00613 | 0.00512 | +0.00422 | 0.00144 | 0.19375 | 0.19057 | 0.19131 |
| Compact Qwen · 646 | Zero PDFs | 90 | -0.00641 | 0.00561 | +0.00108 | 0.00115 | 0.20507 | 0.19963 | 0.20059 |
| Compact Qwen · 646 | One PDF | 117 | -0.00606 | 0.00523 | +0.00691 | 0.00173 | 0.19863 | 0.19698 | 0.19611 |
| Compact Qwen · 646 | Two PDFs | 39 | -0.00569 | 0.00367 | +0.00337 | 0.00126 | 0.15296 | 0.15042 | 0.15546 |

Compact Qwen · 646 TRAIN triples. The PDF-specific blend changed Brier by +0.00094 against lineups (-0.00049 to +0.00237). Recalibration gave 0.20589. Using one set of weights gave 0.20508. Adding the direct scout adjustment gave 0.20522. Intervals use a simultaneous 95% date bootstrap for the 30 contrasts in each comparison. Recalibration fits an isotonic curve to earlier out-of-season predictions. The direct adjustment equals lineups until a prior season of reports is available.

### Compact Qwen and answer bias

For each fit, ask the letter question on its own earlier TRAIN reports. The guided adapter’s average log odds for Home were -0.48, +0.45 and +1.47 for the fits with 187, 399 and 646 triples. For comparison, Home actually won 134 of the 246 DEV games. Every row below asks before the model writes. The row labels describe training.

| Training | Home picks | Raw | Recenter | Calibrate | Standardize first | Four formats | Adjust head | Adjust lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 246 | 0.26952 | 0.24485 | 0.24681 | 0.24563 | 0.24782 | 0.20146 | 0.19040 |
| Guided | 246 | 0.31499 | 0.24387 | 0.25059 | 0.24549 | 0.24593 | 0.20078 | 0.19024 |
| Blind | 246 | 0.34526 | 0.24960 | 0.25745 | 0.24787 | 0.24730 | 0.20151 | 0.19028 |
| Guided · answer first | 246 | 0.26692 | 0.24274 | 0.25325 | 0.23550 | 0.23586 | 0.20087 | 0.19052 |

Adapt [contextual calibration](https://proceedings.mlr.press/v139/zhao21c.html) and [batch calibration](https://arxiv.org/abs/2309.17249) to a chronological forecast. Estimate a prompt’s center and scale exclusively from previous games using that fit. Recenter letter log odds around the home rate from all earlier TRAIN games. For the next two columns calibrate on 459 past forecasts with or without standardization. The last three columns learn from letters, team names, digits and yes/no questions. The guided correction changes lineup Brier by -0.00033 (simultaneous date interval -0.00253 to +0.00187).
### Is there enough information for three scouts?

The enlarged packet list covers 1,072 TRAIN games and 375 DEV games. These are input counts. Keep three changes separate.

- Give the existing reader the other 129 DEV reports without changing its weights.
- Restore missing team text for 21 of the original TRAIN games and 22 original DEV games. Replay the unchanged scout by request hash. Recompute the other two scouts and, on TRAIN, both teachers. This comparison holds the number of games fixed.
- Add 426 TRAIN games. Of these, 302 have a shared article and both teams’ notes, while 124 have both teams’ notes. Use all 375 original and follow-up DEV games to check the effect of more training. A supplemental comparison combines both interventions.

Across all packets, OCR recovered 49 team sheets covering 1,502 pages. Verify the source hash, page count, transcription program and pregame timestamp. Four other documents failed the pregame screen and remain excluded. All 30 teams appear in each split. Cleveland appears 54 times on DEV and New York appears once, so league coverage still varies by team.

### Read each team’s own publication

Use the full team index pinned to the corrected article release. The three-scout study keeps its original assignments, so this index can test independent notes on a broader set. Count a game twice in the document total if both teams published something. The cutoff is an hour before scheduled tipoff.

| Split | Both before screening | One before | Both usable | One usable | Two usable PDFs |
| --- | ---: | ---: | ---: | ---: | ---: |
| TRAIN | 3,002 | 6,234 | 2,977 | 6,219 | 202 |
| DEV | 379 | 918 | 376 | 921 | 90 |

Of 13,914 candidate documents, 13,846 yield 19,468,903 words of screened prose. Keep 49 local OCR recoveries with matching source and extraction hashes. Exclude 4 failed screens, 31 empty readings and 33 documents with duplicated text. The broader index uses the same source with a different extraction on 126 of the team documents in the expanded scout packets. It replaces 7 sources and omits 1. Leave these comparisons distinct.

### Compact Qwen and the nearly constant probability

On 246 DEV games with reports, the pure language model picked Home 246 times. Its forecasts had a standard deviation of 0.36 percentage points. Replaying the last layer shows that after tuning, the average TRAIN state moved 23.7 times the typical distance between a game and that average. Normalizing relative to the original center shrinks the variation among games.

Swapping in the final TRAIN center at inference alone changes Brier from 0.25204 to 0.25447. To check whether the states contain a ranking, fit the same ridge regression on the frozen and the adapted vectors. DEV AUC is 0.566 before adaptation and 0.482 after it. AUC measures how often a home win gets a higher forecast than a home loss. This is a diagnostic on the original split. Neither DEV forecasts nor labels set the centers.

Try two training changes. Adapt [Kumar et al.’s two-stage approach](https://arxiv.org/abs/2202.10054) by initializing the probability head with a regularized linear fit before adapter training. Separately, subtract batch means during training and recompute the final center on all earlier TRAIN games. At inference every prediction is independent of its batch companions. Fit a new combination network for every candidate using only forecasts made on earlier seasons.

| Fit | TRAIN triples | Home picks / 246 | DEV AUC | DEV triples | Blended triples | Blended priced DEV |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 0.24642 | 246 | 0.478 | 0.25204 | 0.19186 | 0.20501 |
| Initialize from a linear fit | 0.24842 | 246 | 0.487 | 0.25324 | 0.19210 | 0.20510 |
| Recenter during training | 0.24936 | 246 | 0.470 | 0.24924 | 0.19214 | 0.20499 |
| Do both | 0.24690 | 246 | 0.512 | 0.24899 | 0.19195 | 0.20512 |
| With statistics card | 0.22271 | 149 | 0.751 | 0.20047 | 0.19227 | 0.20493 |
| Card plus recentering | 0.22285 | 126 | 0.752 | 0.20246 | 0.19167 | 0.20491 |

On the 246 triples, applying both changes to the forecast-only model changes direct Brier by -0.00306 against its original version (-0.00988 to +0.00377). Its learned blend changes Brier by +0.00138 against lineups (-0.00254 to +0.00529). These simultaneous intervals cover the contrasts within this experiment. This follow-up was motivated by the original DEV results.

### Can Compact Qwen read team strength from the scouts?

Use [distillation with training-only information](https://arxiv.org/abs/1511.03643) to separate two questions. Can a language representation recover a measured difference in team strength? Can that improve a win forecast? Give the report reader a continuous TRAIN target computed from opponent-adjusted form and rest. The target uses no price and no lineup network forecast. At inference, read the text before the numerical card. The prompt-end control includes the card. Compare earlier-season fits on 247 TRAIN triples and the fit on all 646 TRAIN triples on the original 246 DEV games.

| Reader | Earlier TRAIN | DEV | DEV AUC | Home picks / 246 |
| --- | ---: | ---: | ---: | ---: |
| End of reports | 0.24116 | 0.25168 | 0.485 | 230 |
| End of prompt with numerical card | 0.23560 | 0.23870 | 0.612 | 202 |
| Teach strength at end of reports | 0.24570 | 0.24558 | 0.600 | 245 |
| Pool unmarked paragraphs | 0.24719 | 0.24757 | 0.541 | 197 |
| Teach strength from paragraphs | 0.24442 | 0.24576 | 0.559 | 235 |
| Reassign strength by season | 0.24483 | 0.24922 | 0.469 | 246 |
| Learn teacher emphasis as well | 0.24463 | 0.24566 | 0.570 | 245 |
| Fixed blend with lineups | 0.21530 | 0.19239 | 0.777 | 143 |
| Separate combination network | 0.22251 | 0.20020 | 0.751 | 147 |
| Combine after learning emphasis | 0.22459 | 0.19501 | 0.762 | 148 |

On DEV, predicting strength from the paragraphs changed mean squared error by -0.00269 against the training mean (-0.00463 to -0.00074). Switching from binary to continuous targets changed win Brier by -0.00182 using the same paragraphs (-0.01250 to +0.00886). These are separate simultaneous 95% date intervals for the two questions.

### What information does fine-tuning add to Compact Qwen’s answer?

Adapt the idea of comparing model logits from [Liu et al.](https://arxiv.org/abs/2401.08565) to the two possible answers. Hold the reports, pregame numerical card and twelve question variants fixed. Average the log odds within each of four formats before averaging formats. Take differences across checkpoints. Each row either forecasts alone after logistic calibration or shifts the lineup forecast by one fitted coefficient. The shuffle reassigns that signal within each earlier season during fitting. For the centered comparison, subtract each checkpoint’s average response on earlier TRAIN prompts before differencing.

| Answer signal | Earlier TRAIN blend | DEV AUC | DEV calibrated | DEV blend | Shuffled fit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen model | 0.21480 | 0.540 | 0.24704 | 0.19052 | 0.19052 |
| Tuned to answer | 0.21406 | 0.550 | 0.25352 | 0.19103 | 0.19099 |
| Total training change | 0.22231 | 0.489 | 0.24850 | 0.19067 | 0.19066 |
| Joint writing and forecast head | 0.22020 | 0.512 | 0.24979 | 0.19086 | 0.19059 |
| Added probability loss | 0.21663 | 0.478 | 0.25188 | 0.19121 | 0.19083 |
| Added loss after a draft | 0.21569 | 0.494 | 0.24975 | 0.19102 | 0.19100 |
| Change with pregame teacher | 0.21873 | 0.482 | 0.24876 | 0.19066 | 0.19062 |
| Difference between the two teachers | 0.21558 | 0.553 | 0.25604 | 0.19157 | 0.19053 |
| Centered change | 0.21538 | 0.489 | 0.24795 | 0.19034 | 0.19033 |

Fit on 212 earlier forecasts to evaluate 247 TRAIN games in 2022–23. Fit on all 459 earlier forecasts to evaluate the 246 original DEV report games. The change in Brier from adding the postmortem training difference to lineups was +0.00010 (simultaneous 95% date interval -0.00086 to +0.00105). AUC refers to the raw signal before calibration. The difference between teachers can include sampling variability in the training columns.

### Can Compact Qwen transfer between the two writing styles?

A journalist’s preview and a three-scout packet have different structures. Following [Daumé’s feature augmentation](https://aclanthology.org/P07-1033/), compare one set of weights with a common reader and an adjustment per source. Fit to 13,208 TRAIN games with 646 sets of three reports, using the last text position before the numerical card. Rescale each source using earlier games. Test a win label and a smooth, price-free training target derived from pregame form and rest. Preserve season and source when permuting the target. Train the calibration and blending layers on earlier out-of-season predictions.

| Brier | TRAIN OOF | With reports | DEV | With reports | Priced DEV |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pooled outcome | 0.24594 | 0.24513 | 0.24706 | 0.24882 | 0.24720 |
| Separate outcome | 0.24599 | 0.24533 | 0.24697 | 0.24805 | 0.24711 |
| Pooled strength | 0.24448 | 0.24469 | 0.24567 | 0.24958 | 0.24577 |
| Separate strength | 0.24452 | 0.24499 | 0.24529 | 0.24677 | 0.24540 |
| Separate shuffled strength | 0.24647 | 0.24611 | 0.24861 | 0.24678 | 0.24867 |
| Average both targets | 0.24486 | 0.24468 | 0.24577 | 0.24668 | 0.24590 |
| Calibrate strength | 0.24512 | 0.25139 | 0.24585 | 0.24674 | 0.24598 |
| Fixed blend | 0.21736 | 0.21888 | 0.20488 | 0.19179 | 0.20496 |
| Learned blend | 0.21746 | 0.21865 | 0.20494 | 0.19186 | 0.20502 |
| Blend after shuffling | 0.21751 | 0.21882 | 0.20478 | 0.19163 | 0.20486 |
| Lineup network | 0.21808 | 0.21971 | 0.20413 | 0.19057 | 0.20422 |
| Moneyline | — | — | — | 0.19131 | 0.20142 |

The 246 original scout games give a change of -0.00001 against shuffled strength (-0.00447 to +0.00445). Blending the strength reader changes Brier by +0.00129 against lineups (-0.00238 to +0.00495). Intervals cover the 13 comparisons jointly by game date within this experiment. A small advantage over the pooled fit needs to survive both controls.

### Can a reader tell which side benefits from the articles?

Read 99,381 passages covering 12,247,657 tokens from all 13,019 available TRAIN articles and 1,794 DEV texts. Exchange Home and Away in every passage. Ask which team has the edge in four basketball skills, availability and the game overall. Weight the two readings by the number of relevant tokens. The other 189 TRAIN games stay in the fit with no article signal. Team material supplies a fallback where there is no standalone preview.

| Forecast | Earlier TRAIN (5,829) | Quoted DEV (1,789) | Original DEV triples (246) |
| --- | ---: | ---: | ---: |
| Lineups | 0.21808 | 0.20422 | 0.19057 |
| Include participation news | 0.21815 | 0.20421 | 0.19051 |
| Article alone, six questions | 0.24543 | 0.24718 | 0.24693 |
| News and four basketball topics | 0.21836 | 0.20417 | 0.18997 |
| News and six questions | 0.21835 | 0.20424 | 0.19002 |
| News and predicted changes in four skills | 0.21829 | 0.20418 | 0.19074 |
| Compact Qwen blend from the two probabilities | 0.21749 | 0.20485 | 0.19202 |
| Compact Qwen blend with article evidence | 0.21804 | 0.20529 | 0.19301 |
| Cutoff moneyline | — | 0.20142 | 0.19131 |

Relative to the forecast with participation news, four topics changed Brier on priced games by -0.00004 (simultaneous 95% date interval -0.00053, +0.00045). The blend learns the text weight on earlier forecasts. Giving it the reader's opinions and the extent of disagreement between passages did not improve Compact Qwen's blend.

**Hold the fitted article reader fixed and change only its input.** Average the three Claude readings before applying the article coefficients. Brier changed from 0.18997 to 0.19083 on 246 DEV games (+0.00086, simultaneous 95% interval -0.00100, +0.00273). The change was -0.00070 on the first 95 and +0.00185 on the next 151. The separate twelve-weight correction keeps the scouts' roles distinct and starts at the lineup forecast, so it changes more than just the source.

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

Remove one paragraph at a time without refitting. Across 4,278 paragraphs the median largest change per game is 2.47 percentage points. On 31 games a paragraph moves Home at least five points. In 117 games at least one removal cancels or reverses the adjustment. Keeping lineups unchanged on these games scores 0.18772. A gate trained on sensitivity to deletions scores 0.18929. These are exploratory checks on the same reports.

### What happens when the forecast has to go through basketball skills?

Following the [concept bottleneck approach](https://proceedings.mlr.press/v119/koh20a.html), constrain a numerical network to predict four [basketball factors](https://arxiv.org/abs/2305.13032) first. Estimate differences in effective shooting, ball security, offensive rebounding and free throw attempts per field goal attempt. Fit positive weights to convert these differences into points. Use a normal distribution with a fixed 13.5-point scale for the margin. All five networks see the same 17 pregame inputs and projected player profiles. They start at the same strength-and-rest forecast. Train each for five passes and average three seeds.

Fit on all 13,208 TRAIN games with the binary outcome alone on the 11 missing box scores. As a control, reassign the four labels among games in the same season with the same winning side. Over 5,828 earlier strictly held-out TRAIN games with a box score the joint model’s mean squared error on standardized gaps was 0.8722 versus 0.9227 with reassignment.

| Forecast | Earlier TRAIN (5,829) | Paired DEV (246) | Quoted DEV (1,789) |
| --- | ---: | ---: | ---: |
| Lineups | 0.21808 | 0.19057 | 0.20422 |
| Predict win | 0.22078 | 0.19574 | 0.20496 |
| Predict margin | 0.21890 | 0.19566 | 0.20487 |
| Four skills | 0.21827 | 0.19799 | 0.20601 |
| Four skills and wins | 0.21855 | 0.19625 | 0.20511 |
| Reassign skill labels | 0.22002 | 0.19624 | 0.20527 |
| Fixed blend with lineups | 0.21723 | 0.19258 | 0.20413 |
| Learned blend with lineups | 0.21723 | 0.19236 | 0.20401 |
| Cutoff moneyline | — | 0.19131 | 0.20142 |

The two blends combine lineups with the model trained on both skills and wins. The learned blend changes Brier from lineups by -0.00021 on priced DEV (simultaneous 95% date interval -0.00296, +0.00113). Choosing the best single network on 9,519 earlier forecasts picks lineups.

A stricter test of the scouts asks whether they predict surprises in these skills. Give each scout one nonnegative coefficient shared across the four topics. Fit to out-of-season errors from the numerical model. The 459 earlier TRAIN games produce zero weights in the ordinary fit. Applying the weights refitted on 646 TRAIN games to lineups gives 0.19083 on paired DEV. Prioritizing predicted teacher choices gives 0.19096, versus 0.19089 using paragraph format alone. The lower score of 0.18780 from the direct reader does not establish that it identified the right basketball mechanism.

### Does Qwen add information after reading the scouts directly?

Combine three opinions. Use the lineup model, its adjustment for shooting, turnovers, rebounding and fouls from each scout, and the independently trained Qwen forecast. The first two share a baseline. The third has its own pregame measurements. Fit the same twelve-signal adjustment to Qwen as a separate check. All Qwen rows use a postmortem teacher unless marked otherwise.

Fit the combination network on predictions made for games in later seasons than each model’s training data. Start with 212 such games and evaluate on 247 in TRAIN. Use all 459 to forecast the 246 paired DEV games (166 and 80 by season). Give the network pregame confidence, forecast differences, document coverage, length and agreement among the scouts. Where reports are missing the paired blends keep lineups. Longer history means 9,519 earlier predictions and includes Qwen’s ordinary forecast on games without the three reports. There are 1,789 quoted DEV games. The TRAIN price column is blank where coverage is incomplete.

**Compact Qwen.** On games with reports the gate assigns average weights of 38.2% to lineups, 0.3% to adjusted lineups and 61.5% to Qwen. Its Brier change against adjusted lineups is +0.00731 (simultaneous 95% date interval -0.00269, +0.01731). Fitting with the longer history gives Qwen 59.0% on these games.

| Forecast | Paired TRAIN 2022–23 | Paired DEV | Paired 2023–24 | Paired 2024–25 through Jan 15 | All quoted DEV |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | 0.19131 | 0.20158 | 0.16998 | 0.20142 |
| Lineups | 0.21405 | 0.19057 | 0.20334 | 0.16407 | 0.20422 |
| Lineups with scout adjustment | 0.22217 | 0.18780 | 0.19927 | 0.16399 | 0.20384 |
| Independent Qwen | 0.22071 | 0.20182 | 0.21121 | 0.18233 | 0.20992 |
| Qwen with scout adjustment | 0.22893 | 0.19818 | 0.20604 | 0.18186 | 0.20942 |
| Learned blend of lineups and Qwen | 0.21969 | 0.19205 | 0.20291 | 0.16952 | 0.20442 |
| Three forecasts with fixed weights | 0.21879 | 0.19413 | 0.20546 | 0.17064 | 0.20471 |
| Three forecasts with learned weights | 0.22091 | 0.19511 | 0.20651 | 0.17146 | 0.20484 |
| Learned weights with pregame teacher | 0.22239 | 0.19555 | 0.20713 | 0.17153 | 0.20490 |
| Learned weights without writing loss | 0.22096 | 0.19499 | 0.20674 | 0.17058 | 0.20483 |
| Learned weights with longer history | 0.22173 | 0.19522 | 0.20674 | 0.17131 | 0.20524 |
| Longer history, protect weak seasons with two forecasts | 0.21405 | 0.19168 | 0.20386 | 0.16640 | 0.20454 |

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

### Scouting reports added directly to lineups

Here the paired columns require completed reports. At this checkpoint 646 TRAIN and 246 DEV games had three scored reports each. Use a separate text classifier to read four possible advantages per scout, covering shooting, turnovers, rebounding and fouls. Repeat the fixed fitting procedure on the same first 253 TRAIN triples with corrected lineups. The alternative direct reader uses the first 314 TRAIN triples. The original predictions for both methods reproduced on all 118 previously scored DEV games before the correction. After the correction the direct reader moved from 0.17369 to 0.17355 on those games. The earlier check fits only on seasons preceding 2022–23. For unavailable reports, keep lineups unchanged. The ablations remove one agent before fitting. A separate control predicts all twelve readings from lineup strength without reading a new report. Its difference from the actual reports is uncertain (simultaneous 95% date interval -0.00884, +0.00771).

| Forecast | TRAIN out of fold (1,230) | TRAIN with reports (247) | DEV (1,794) | DEV with reports (246) |
| --- | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | — | — | 0.19131 |
| Lineup network | 0.22104 | 0.21405 | 0.20413 | 0.19057 |
| All three scouts · fixed at 253 TRAIN | 0.22072 | 0.21247 | 0.20418 | 0.19089 |
| Direct side reading · fixed at 314 TRAIN | 0.22228 | 0.22024 | 0.20368 | 0.18727 |
| Direct side reading · refit on delivered TRAIN | 0.22267 | 0.22217 | 0.20375 | 0.18780 |
| Omit Home | 0.22057 | 0.21168 | 0.20399 | 0.18953 |
| Omit Away | 0.22105 | 0.21408 | 0.20413 | 0.19051 |
| Omit Matchup | 0.22087 | 0.21318 | 0.20431 | 0.19185 |
| Allow only positive weights | 0.22083 | 0.21300 | 0.20382 | 0.18829 |
| Imitate the readings from lineup strength | 0.22092 | 0.21345 | 0.20410 | 0.19033 |
| Subtract the imitated readings | 0.22074 | 0.21254 | 0.20416 | 0.19075 |

**Next deliveries.** We chose a second method after examining the first 118 DEV games. It reads which side the scout favors for shooting, turnovers, rebounding and fouls, without a separately trained text classifier. The reader and the 314 TRAIN games for its fit were fixed before the next deliveries. We refit the coefficients on this same sample after correcting the injury clock. On the next 128 DEV games it scored 0.19992, compared with 0.20680 for the original adjustment, 0.20319 for lineups and 0.20824 for the market. The simultaneous 95% date interval for its change versus lineups was -0.01197, +0.00545. The delivery order is independent of the results but spans the same historical seasons. It cannot substitute for a future holdout.

Omitting each of the 29 represented teams in turn gives a change from -0.00058 to +0.00238 relative to lineups. Exchange the adjustments among games in the same season with similar lineup probabilities and the same number of PDFs actually supplied. Of 20,000 assignments, 1,684 match or beat the observed score, and 12,691 do so on the later deliveries alone. This is a diagnostic after many exploratory choices. Report count and opponent mix differ by tier, so compare **within** rows.

| Team PDFs actually read | DEV games | Lineups | Three scouts | Cutoff moneyline |
| --- | ---: | ---: | ---: | ---: |
| 0 | 90 | 0.19963 | 0.20382 | 0.20059 |
| 1 | 117 | 0.19698 | 0.19475 | 0.19611 |
| 2 | 39 | 0.15042 | 0.14947 | 0.15546 |

**Can the preview substitute for three reports?** Use the 646 TRAIN triples to teach a regression the twelve scout readings. Predict each training game with its season excluded. Fit the final adjustment on all 13,208 TRAIN games. Evaluate imitation itself on the 246 completed DEV games. Relative to the average TRAIN judgments, standardized squared error changes by +1.6% for preview and numbers together, +1.5% for 17 pregame numbers and +1.2% for team-specific phrases alone. Lower is better.

On the 1,543 quoted DEV games without completed triples, the joint estimate scores 0.20636 against 0.20649 using only numbers, 0.20639 using only phrases, 0.20663 after reassigning teachers within TRAIN seasons and strength bands, 0.20639 for lineups and 0.20303 for the market. On all 1,789 quoted games the joint estimate scores 0.20403 (simultaneous date interval for change versus lineups -0.00112, +0.00075).

On the same 246 DEV games used for the scout comparison, imitating the readings from pregame numbers alone scores 0.18906. Training with reassigned readings scores 0.19018. Small gains on this subset may come from the game mix or numerical features. Check whether a model can reconstruct the actual readings before treating these gains as evidence for the text.

**What the agents could read.** Each DEV packet had a matchup preview. Of the 646 TRAIN packets, 456 contained a separate matchup preview. A later sweep supplied standalone articles for 57 more games. The other 133 have team material. The article model can use the later finds. The original Claude cohort keeps its original packets. Counts of PDFs refer to screened prose from team PDFs, with schedules, score tables and unsafe lines excluded. A PDF can contribute very little readable prose. When a draft fails the market or result screen, ask for a fresh preview without forwarding the rejected text. If the second draft triggers only the words “postgame” or “recap”, allow one final independent read focused on possessions. Every accepted draft must pass the same screen.

**Frozen controls after game 140.** Before comparing new reports, save two forecasts built with the first 370 TRAIN triples. One imitates the scouts from 17 pregame measurements. The other reads measurements and text but reassigns the judgments among comparable TRAIN games. Keep their forecasts fixed. Compare the original adjustment fitted on 253 triples with the direct reader fitted on 314 and 370 triples. These are delivery groups drawn from the same seasons.

| Delivery | DEV games | Lineups | Original 253 | Direct 314 | Direct 370 | Numbers | Reassigned | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First 140 | 140 | 0.17531 | 0.17192 | 0.17300 | 0.17194 | 0.17172 | 0.17191 | 0.17323 |
| Next 23 | 23 | 0.16899 | 0.17705 | 0.17630 | 0.17621 | 0.16724 | 0.16943 | 0.18402 |
| Subsequent | 83 | 0.22229 | 0.22672 | 0.21439 | 0.21495 | 0.22302 | 0.22508 | 0.22382 |
| All after 140 | 106 | 0.21072 | 0.21594 | 0.20612 | 0.20654 | 0.21092 | 0.21301 | 0.21518 |
| All | 246 | 0.19057 | 0.19089 | 0.18727 | 0.18685 | 0.18861 | 0.18962 | 0.19131 |

Across the 106 games added after the first 140, the original adjustment changed Brier by +0.00502 against the numerical control (simultaneous 95% date interval -0.00604, +0.01608). Against the reassigned judgments the change was +0.00294 (-0.00784, +0.01371).

**One team PDF.** We selected this rule after the first 163 DEV games. On the remaining 83 games, apply the original 253-example adjustment only when exactly one team PDF supplied prose. Otherwise keep the lineup forecast. The primary comparison is the paired Brier change versus lineups on all 83. Compare against the market and applying the same adjustment everywhere, and show the games with one PDF separately. As a secondary check, use the first 431 TRAIN triples to fit separate weights for the scout with the PDF, the other scout and the matchup scout. Compare with ignoring which scout had the PDF and with exchanging the two scouts at evaluation. Keep all choices fixed across later deliveries.

**Separating the document from the scout.** Of the 431 TRAIN games available at the decision, 240 had one team PDF. Fit on just those for the secondary comparison. Matchup stays in the same slot. All signals are oriented toward Home even when the Away scout comes first. The primary column, **Rule**, uses the original fixed 253-game model. The three ordering checks have separate weights fitted on the 240 games. All four methods keep the lineup forecast outside the one-PDF group.

| DEV group | Games | Lineups | All reports | Rule | PDF scout first | Home first | Exchange scouts | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial 163 | 163 | 0.17442 | 0.17265 | 0.17099 | 0.17028 | 0.17169 | 0.17430 | 0.17475 |
| Exactly one PDF | 82 | 0.18438 | 0.17756 | 0.17756 | 0.17614 | 0.17896 | 0.18414 | 0.18152 |
| Later deliveries | 83 | 0.22229 | 0.22672 | 0.22587 | 0.22893 | 0.22850 | 0.22754 | 0.22382 |
| Exactly one PDF among later deliveries | 35 | 0.22652 | 0.23503 | 0.23503 | 0.24229 | 0.24125 | 0.23898 | 0.23030 |
| Home had the PDF, later deliveries | 18 | 0.12094 | 0.12756 | 0.12756 | 0.12478 | 0.12627 | 0.13167 | 0.13044 |
| Away had the PDF, later deliveries | 17 | 0.33832 | 0.34881 | 0.34881 | 0.36670 | 0.36300 | 0.35260 | 0.33604 |

The primary rule moved Brier by -0.00343 on the initial 163 DEV games (95% date interval -0.00733 to +0.00047). This is the group that suggested the rule. On 83 of the 83 later games, 35 met the rule. The paired change from lineups was +0.00359 (95% date interval -0.00225 to +0.00942). The intervals resample game dates. They do not adjust for searching across earlier experiments.

### How much of a team PDF helps?

Replay the screened inputs for 525 TRAIN and 195 DEV PDFs, keeping the original documents and their availability times. Widen the reading from 3,697,091 words of prose by 2,020,268 additional screened words. A focused variant adds just 399 lines about availability and tactics. Keep the same team-specific phrase reader trained on all prior seasons. Each score includes the price-free lineup forecast as the starting point. The comparison is within each row. Two-PDF games were easier for the market too.

| PDFs read | DEV games | Lineups | Original packet | Wider reading | Focused addition | Cutoff moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| None | 90 | 0.19963 | 0.19948 | 0.19948 | 0.19948 | 0.20059 |
| One | 117 | 0.19698 | 0.19659 | 0.19637 | 0.19661 | 0.19611 |
| Both | 39 | 0.15042 | 0.15085 | 0.15079 | 0.15084 | 0.15546 |
| All | 246 | 0.19057 | 0.19040 | 0.19028 | 0.19040 | 0.19131 |

On the 156 games with at least one PDF, wider reading changed Brier by -0.00018 against the original packet (simultaneous 95% date interval -0.00060, +0.00023). On all 246 eligible games it scored 0.19028. The interval versus the market was -0.01269, +0.01064. The same phrase reader applied to three Claude reports on 246 DEV games scored 0.19040 versus 0.19040 when reading their original materials. These scores test the input to a fixed reader, separate from the directional reading and Qwen experiments.

**Learning to combine forecasts.** Use a network to choose weights for lineups, an independent forecast from the original packet, and one from the wider text. Its inputs describe disagreement, source type and length. On the 246 DEV games a fixed blend scored 0.19164 and the network 0.19720. To check sensitivity to [uncertain combination weights](https://wrap.warwick.ac.uk/id/eprint/28157/), estimate how much of the network’s adjustment to keep on 459 earlier held-out TRAIN games. Subtract one date-based standard error and clip to the unit interval. This kept 5.1% and scored 0.19069. A second network chooses between lineups and two small phrase-based corrections. It scored 0.19035. We designed the conservative control after seeing the initial DEV result. None of these variants establishes a market edge.

### Forecasting the point margin

Use the 13,208 final-score pairs in the TRAIN label table, including 11 games missing full box scores. No score is an input. Fit the expected home point margin and estimate how uncertain that forecast is. Integrate the predicted distribution above zero to get the home-win probability. Adapt the [continuous ranked probability score](https://arxiv.org/abs/1805.09091) as a training loss and compare with likelihood, a joint loss and a win-only control. Test the same four lineup feature sets at two training durations and average three seeds. Select the three configurations per loss with the lowest Brier on strictly earlier seasons. The separate margin ensemble selects five configurations across loss functions.

| Forecast | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | — | — | 0.19131 |
| Lineup network | 0.21808 | 0.21971 | 0.20413 | 0.19057 |
| Win-only control | 0.22021 | 0.22481 | 0.20488 | 0.18962 |
| Fixed uncertainty | 0.21908 | 0.22328 | 0.20458 | 0.19060 |
| Normal margin, learned uncertainty | 0.21915 | 0.22337 | 0.20405 | 0.19005 |
| Logistic margin, learned uncertainty | 0.21929 | 0.22383 | 0.20382 | 0.18958 |
| Normal margin, likelihood | 0.21911 | 0.22325 | 0.20464 | 0.19064 |
| Normal margin plus win loss | 0.21915 | 0.22321 | 0.20413 | 0.18980 |
| Five margin models selected on TRAIN | 0.22023 | 0.22514 | 0.20505 | 0.18901 |
| Half margin ensemble and half lineups | 0.21869 | 0.22177 | 0.20402 | 0.18917 |

The five choices for DEV were all two-epoch fits with the full feature set. On the 1,789 games with prices this ensemble scored 0.20513. The logistic margin averaged 0.20389, compared with 0.20422 for lineups and 0.20142 for the market. Its change against lineups was -0.00033 (simultaneous date interval -0.00204, +0.00138). With all inputs and training durations equally weighted, allowing the normal margin’s uncertainty to vary changed Brier by -0.00060 (-0.00129, +0.00010). Keep the original lineup baseline. The smaller report-eligible group again gives a more favorable result than the full price comparison.

### How much does it matter who misses the minutes?

Combine [time-weighted player ratings](https://www.microsoft.com/en-us/research/wp-content/uploads/2018/03/trueskill2.pdf) with [a prior based on box scores](https://dunksandthrees.com/about/epm). Predict contributions from earlier career statistics and projected minutes. Track the team and each player over time, updating their ratings after all forecasts for the day. We only have whole-game totals, so this model cannot separate teammates by their minutes together. The version without individual effects reproduces the original team ratings and uncertainty on every game.

| Forecast | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | — | — | 0.19131 |
| Lineup network | 0.21808 | 0.21971 | 0.20413 | 0.19057 |
| Team ratings | 0.22081 | 0.22434 | 0.21180 | 0.20254 |
| Team ratings and career statistics | 0.21782 | 0.22025 | 0.20776 | 0.19832 |
| Use recent minutes in place of projections | 0.22005 | 0.22619 | 0.21078 | 0.19887 |
| Add individual ratings | 0.22061 | 0.22367 | 0.21074 | 0.20342 |
| Also update minutes from articles | 0.22058 | 0.22364 | 0.21066 | 0.20348 |
| Blend with lineups at a fixed weight | 0.21692 | 0.21843 | 0.20494 | 0.19324 |
| Learn the blend from earlier forecasts | 0.21693 | 0.21770 | 0.20519 | 0.19438 |
| Adjust lineups from today’s player news | 0.21801 | 0.21971 | 0.20410 | 0.19068 |
| Move the change to a teammate | 0.21809 | 0.21971 | 0.20426 | 0.19069 |

The fixed blend improved over lineups on out-of-fold TRAIN (0.21692 versus 0.21808). On 1,789 quoted DEV games it scored 0.20497 versus 0.20422 for lineups, 0.20520 for a learned blend and 0.20142 for the market. Adding career statistics to the daily team ratings helped more with projected minutes (0.20771) than with recent minutes (0.21073). The simultaneous 95% date interval for this comparison was -0.00695, +0.00092.

**Changing one forecast at a time.** Hold yesterday’s ratings fixed. If a player’s official status is missing, use pregame articles to adjust expected minutes. Translate the estimated point change into a shift of the lineup forecast. Across the quoted games the change in Brier was -0.00003 (-0.00022, +0.00015). Reassigning the changes to teammates gave 0.20434 compared with 0.20418 for the intended players. The point shift from career statistics alone exceeded 0.05 in 187 games. On those games lineups scored 0.20080 and the adjusted forecast 0.20044.

**Recalibration.** Compare unchanged probabilities with logistic, [beta](https://proceedings.mlr.press/v54/kull17a.html), isotonic and coverage-specific calibration on earlier TRAIN predictions. TRAIN favored logistic calibration for lineups. On 1,789 priced DEV games, applying it moved Brier from 0.20422 to 0.20487. Allowing another slope and intercept on games with three reports gave 0.20490. On the 246 common report games the corresponding scores were 0.19057, 0.19176 and 0.19203. On all priced games market probabilities separated home wins from losses slightly better (AUC 0.750, compared with 0.742). A monotone logistic transformation preserves the ranking.

### Does the postmortem teacher pick useful evidence?

Train a word-level convolutional network on the earlier pregame articles, game outcomes and 17 measurements available before tipoff. Apply the learned word filters to Claude’s paragraphs. A second network assigns weights within each scout. Compare ordinary outcome training, learning which paragraphs the TRAIN teacher selected and learning from the same number of randomly reassigned highlights. In the format control, only scout role, position and length can influence the weight. The forecast still reads all paragraph text.

On later TRAIN games, the teacher-supervised selector ranked a chosen paragraph above an unchosen one from the same scout 77.4% of the time. The format control scored 77.7%, outcome training 48.1% and reassigned labels 49.5%. Average comparisons within each report, then over reports and three seeds. The format result raises a [position bias](https://aclanthology.org/D19-1620/) concern. The [TRAIN order audit](writer.md#three-specialists-and-a-train-only-teacher) moves paragraphs within one or two scouts and leaves the others in place.

On the 246 DEV games with reports the teacher-supervised reader alone scores 0.24923 versus 0.24912 for the format control. Combining it with lineups gives 0.19347 with one weight and 0.19350 with a separate network. Lineups alone score 0.19057. These numbers describe a convolutional reader. The Qwen writing task uses separate adapters.

### Does learning team-specific facts help?

Fit a convolutional reader on all 13,208 TRAIN games. Each three-word window has a distance to the Home and Away mentions. Reversing team assignments preserves the rest of the article. The inputs include 13,019 verified articles or team sources. Uncovered games receive the training prior. Use three random seeds, then choose one, three or five passes using earlier seasons and recalibrate on earlier predictions. Every objective preferred one pass.

| Forecast | Priced DEV | DEV with scout inputs |
| --- | ---: | ---: |
| Cutoff price | 0.20142 | 0.19131 |
| Lineups | 0.20422 | 0.19057 |
| Text and winner labels | 0.24468 | 0.24238 |
| Also learn four realized box margins | 0.24535 | 0.24275 |
| Also learn 17 pregame measurements | 0.23758 | 0.23070 |
| Learn the 17 measurements reassigned within TRAIN seasons | 0.24540 | 0.24327 |
| Learn both sets of measurements | 0.23789 | 0.23194 |
| Fixed blend with lineups | 0.20488 | 0.19156 |
| Learn the text weight per game | 0.20740 | 0.19442 |
| Use text to adjust the lineup probability | 0.20421 | 0.19061 |

On 1,789 priced DEV games, pregame supervision changed standalone Brier by -0.00710 (-0.00982 to -0.00438) and the learned blend changed Brier by +0.00252 relative to the fixed blend (+0.00029 to +0.00475). The date intervals cover 23 comparisons in this experiment. Earlier-season predictions alone determine the calibration and blend. The 246 DEV games with inputs use the same models and include every game in the report queue.

### Can the combination network limit losses in difficult seasons?

Adapt [group-robust training](https://arxiv.org/abs/1911.08731) to the difference in Brier score against lineups. A difficult season can be hard for both models. Penalize the harm from adding text within each season. The objective gives 25% weight to average excess loss and 75% to a smooth maximum of seasonal excess losses (temperature 0.0005). Fit the same four-unit network across five seeds, using 9,519 earlier forecasts. Year affects only the training loss. The control randomly reassigns TRAIN season labels while preserving group sizes.

On 1,789 DEV games with a pregame moneyline, lineups score 0.20422 and the market scores 0.20142. The confidence columns see both forecasts’ certainty and disagreement. The source columns also see the pregame source types, document length and rotation context. The last column uses these same features with the reassigned years.

| Text model | Fixed weight | Confidence | Confidence with seasonal loss | Source details | Sources with seasonal loss | Reassigned years |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Phrases near teams | 0.20504 | 0.20510 | 0.20457 | 0.20658 | 0.20546 | 0.20653 |
| Compact Qwen | 0.20500 | 0.20494 | 0.20454 | 0.20523 | 0.20485 | 0.20502 |

For phrases, the seasonal loss reduced average text weight from 22.5% to 17.3% when source details were available. The paired change was -0.00112 (simultaneous 95% date interval -0.00217, -0.00007). The resulting forecast still trailed lineups. This interval covers comparisons in this model family only.

### Did the compact writer’s improvement repeat?

The first 183 DEV report sets favored a compact writer trained on pregame columns. We [froze the recipe](https://github.com/TommySini/nba-deep-learning-forecasting/commit/664c8e32050a159becb01a3ced468fcaf1d0e154) before collecting the rest. The Qwen2.5-0.5B adapters and probability heads had used all 13,208 TRAIN games including 482 triples. The combination learned on 9,519 earlier-season forecasts. The SHA-256 of the saved fit is `02414947c73fe94601d707589e0623cbb35fbd3c5212761eb29ba1fe1d08d8ec`. Replaying it reproduced all 183 original predictions. Only the other 63 reports were new. The games already appeared in DEV comparisons.

| Brier score | First 183 | Next 63 | All 246 |
| --- | ---: | ---: | ---: |
| Cutoff moneyline | 0.17979 | 0.22477 | 0.19131 |
| Lineups | 0.17875 | 0.22489 | 0.19057 |
| Numbers at the writer’s weight | 0.17906 | 0.23296 | 0.19287 |
| Article at the writer’s weight | 0.17785 | 0.23365 | 0.19214 |
| Pregame writer with lineups | 0.17703 | 0.23587 | 0.19210 |
| Postmortem writer with lineups | 0.17722 | 0.23513 | 0.19205 |
| Pregame writer with a constant weight | 0.17939 | 0.23180 | 0.19281 |
| Pregame blend without document ages | 0.17761 | 0.23295 | 0.19178 |
| Pregame writer alone | 0.18424 | 0.25222 | 0.20165 |
| Postmortem writer alone | 0.18403 | 0.25283 | 0.20165 |

On the next 63 DEV report sets the frozen compact writer and lineup blend scored 0.23587 against 0.22489 for lineups. The change was +0.01098 (95% date interval +0.00415, +0.01781). The difference stayed between +0.00642 and +0.01379 when leaving out one of the 21 teams at a time. Across all 246 report games, the change was +0.00153 (-0.00169 to +0.00475).

**What changed at fixed weights?** Keep each game’s learned weight, then substitute the numerical forecast or feed the original article to the same writer. On the next 63, substituting numbers still leaves +0.00807 of the gap against lineups. Replacing the article with three scouts changes Brier by +0.00222 (-0.00116 to +0.00560) on those 63 and -0.00004 (-0.00166 to +0.00159) over all 246. These are simultaneous 95% date intervals over the three substitutions within each group. The weights still reflect the original forecasts.

| Delivery | Team PDFs read | Games | Mean weight on Qwen | Blend minus lineups |
| --- | ---: | ---: | ---: | ---: |
| First 183 | 0 | 57 | 67.4% | -0.00545 |
| First 183 | 1 | 95 | 28.2% | +0.00004 |
| First 183 | 2 | 31 | 34.5% | -0.00027 |
| Next 63 | 0 | 33 | 61.2% | +0.01877 |
| Next 63 | 1 | 22 | 34.5% | +0.00495 |
| Next 63 | 2 | 8 | 34.1% | -0.00454 |
| All 246 | 0 | 90 | 65.1% | +0.00343 |
| All 246 | 1 | 117 | 29.3% | +0.00096 |
| All 246 | 2 | 39 | 34.4% | -0.00115 |

**Why did the network trust the writer more?** The share of games with no team PDF rose from 31% to 52%. They account for 90% of the excess loss on the next 63. Their initial improvement did not repeat.

The mean weight rose from 41.4% to 48.4%. Decompose that change using [Shapley values](https://arxiv.org/abs/1705.07874). For each of the 183 × 63 pairs, replace eight groups of inputs in every possible order and average their contributions. Team document counts and the source category together account for +7.99 percentage points (+6.30 to +9.28 when leaving out each team). Length contributes +0.86 points and ages -0.55. This describes the network’s response to changes in its inputs. It cannot establish a causal effect of adding a PDF.

### Should more team documents earn more weight?

The no-PDF result above motivated this exploratory DEV check. For each reader, use all 646 TRAIN triples in the final fit. Learn the combination from earlier out-of-fold forecasts. Compare confidence alone with an added offset for each count of team PDFs. After each update [project the offsets](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.isotonic_regression.html) to favor more PDFs, favor fewer PDFs or leave them unconstrained. This compares weights at fixed forecast probabilities. A separate rule reverts to lineups on scout packets without a PDF.

Bold marks the lowest Brier on the combined 459 earlier-season TRAIN triples for each writer. The two TRAIN seasons contain 212 and 247 triples. The DEV references on the same 246 games are 0.19057 for lineups and 0.19131 for the moneyline.

| Writer | Rule | TRAIN 2021–22 | TRAIN 2022–23 | DEV triples | DEV quoted |
| --- | --- | ---: | ---: | ---: | ---: |
| Compact Qwen · pregame | Confidence only | 0.23082 | 0.21508 | 0.19248 | 0.20484 |
| Compact Qwen · pregame | No constraint | 0.23074 | 0.21532 | 0.19270 | 0.20488 |
| Compact Qwen · pregame | Prefer more PDFs | 0.23083 | 0.21541 | 0.19249 | 0.20485 |
| Compact Qwen · pregame | **Prefer fewer PDFs** | 0.23074 | 0.21511 | 0.19272 | 0.20488 |
| Compact Qwen · pregame | Skip zero PDFs | 0.23179 | 0.21576 | 0.19142 | 0.20470 |
| Compact Qwen · postmortem | Confidence only | 0.23067 | 0.21488 | 0.19241 | 0.20484 |
| Compact Qwen · postmortem | No constraint | 0.23059 | 0.21510 | 0.19266 | 0.20489 |
| Compact Qwen · postmortem | Prefer more PDFs | 0.23068 | 0.21524 | 0.19241 | 0.20486 |
| Compact Qwen · postmortem | **Prefer fewer PDFs** | 0.23059 | 0.21487 | 0.19270 | 0.20490 |
| Compact Qwen · postmortem | Skip zero PDFs | 0.23157 | 0.21573 | 0.19128 | 0.20470 |

Compact Qwen with the pregame teacher changed Brier by -0.00022 (-0.00083 to +0.00040) on 246 DEV triples when requiring the weight to stay flat or rise with PDF count. Compact Qwen with the postmortem teacher changed Brier by -0.00026 (-0.00091 to +0.00040) on 246 DEV triples when requiring the weight to stay flat or rise with PDF count. Intervals cover the ten comparisons within each writer simultaneously by date.

### What do Qwen’s passage rankings learn?

**Qwen2.5-0.5B.** On 459 earlier-season TRAIN games over 242 dates, rank a teacher highlight above an unselected passage from the same scout. Give each game equal weight. Hidden states succeed 74.2% of the time and position plus length succeeds 76.0% of the time. After removing a linear prediction of the hidden states from layout, the rate is 62.7%, compared with 55.9% with reassigned marks. The simultaneous interval for the difference is +0.04529, +0.09086. For forecasting on 246 DEV triples, adjusting lineups with teacher-weighted paragraphs scores 0.19170, averaging paragraphs scores 0.19348 and keeping lineups scores 0.19057.

### Where does the market have an advantage?

Divide each squared error into the contributions from decisions at five probability ranges. Use the [Murphy diagram](https://arxiv.org/abs/2301.10803) identity. At threshold t, a false home call costs 2t and a missed home win costs 2(1−t). Integrating from zero to one gives Brier exactly. Each threshold uses the same 1,789 priced DEV games. The scorecard lets you compare each pair of models on these decisions.

| Home-win threshold | 0–20% | 20–40% | 40–60% | 60–80% | 80–100% | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lineups minus market | -0.00003 | +0.00050 | +0.00162 | +0.00074 | -0.00004 | +0.00280 |

Decisions between 40% and 60% account for 58% of the gap. The market also ranks home wins above losses more often (AUC 0.7501 versus 0.7417). A monotone adjustment can improve the probability scale while leaving this ranking unchanged.

Freeze each forecast and fit the same combination network to earlier held-out predictions. Weight thresholds inside 40–60% four times as heavily, or do the reverse. Another loss adds comparisons between one home win and one home loss in the same season. Nearby comparisons also require the lineup forecasts to fall in the same probability tenth. These experiments were motivated by DEV and remain exploratory.

| Model and group | Brier loss | Middle emphasized | Outer emphasized | Ranking | Nearby ranking | Selected on TRAIN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · pregame · 1,789 priced games | 0.20505 | 0.20516 | 0.20501 | 0.20509 | 0.20506 | 0.20500 |
| Compact Qwen · postmortem · 1,789 priced games | 0.20511 | 0.20531 | 0.20506 | 0.20510 | 0.20504 | 0.20500 |
| Compact Qwen · pregame · 246 with three scouts | 0.19209 | 0.19243 | 0.19240 | 0.19235 | 0.19228 | 0.19285 |
| Compact Qwen · postmortem · 246 with three scouts | 0.19248 | 0.19352 | 0.19213 | 0.19255 | 0.19216 | 0.19291 |

For Compact Qwen with a postmortem teacher, adding the nearby ranking loss on 246 DEV triples changes Brier by -0.00032 (simultaneous 95% date interval -0.00175, +0.00112).

### Compact Qwen training choices

Adapt three elements from [Jajal et al.](https://arxiv.org/pdf/2607.09921) to NBA wins. Compare pregame and postmortem teachers, class balancing and soft labels in the same joint writing and forecasting objective. The smoothed TRAIN label uses 70% of the observed outcome and 30% of the pregame price where available. Neither prices nor postmortem labels appear in prediction inputs. Weighted training balances the two outcomes and reweights columns in each batch.

| Teacher and recipe | DEV · 1,789 priced | DEV · 183 with reports | Equal class weight on those 183 | AUC on those 183 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.17979 | 0.18091 | 0.8087 |
| Lineups | 0.20422 | 0.17875 | 0.17975 | 0.8099 |
| Forecast only | 0.20995 | 0.18414 | 0.18535 | 0.7967 |
| Pregame · outcome | 0.20982 | 0.18424 | 0.18464 | 0.7938 |
| Pregame · smooth | 0.21034 | 0.18444 | 0.18554 | 0.7949 |
| Pregame · weighted | 0.21204 | 0.18749 | 0.18615 | 0.7941 |
| Pregame · weighted and smooth | 0.20958 | 0.18443 | 0.18423 | 0.7946 |
| Postmortem · outcome | 0.20970 | 0.18403 | 0.18425 | 0.7946 |
| Postmortem · smooth | 0.21060 | 0.18432 | 0.18558 | 0.7961 |
| Postmortem · weighted | 0.21255 | 0.18767 | 0.18620 | 0.7957 |
| Postmortem · weighted and smooth | 0.20943 | 0.18403 | 0.18388 | 0.7962 |
| Selected model plus lineups | 0.20515 | 0.17950 | 0.18057 | 0.8083 |

Ordinary Brier is the primary metric. The class-balanced column gives home wins and away wins equal weight for comparison with the paper. With the ordinary outcome loss, the postmortem teacher changes Brier by -0.00021 versus the pregame teacher (simultaneous date interval -0.00144, +0.00101). For the postmortem writer, smoothing and weighting together change Brier by +0.00000 (-0.00261, +0.00261). Selection on 321 held-out TRAIN triples chose postmortem · smooth. The gate learned from earlier-season forecasts and put 27.9% on the chosen reader on average across DEV.

### Do the selected facts survive the rewrite?

Within each scout, compare a passage the postmortem teacher marked with a passage it skipped. Count how often the final column is more similar to the marked passage, giving ties half credit. Average first within a scout and then within a game. Use TF–IDF word pairs and single words with a vocabulary from 187 earlier TRAIN games. For the semantic check use MPNet on both assignments of the team labels. Each row uses matching columns with and without highlights on TRAIN games from 2021–22 and 2022–23. A score of 50% is chance.

| Writer | Games | Words · pregame | Words · guided | MPNet · pregame | MPNet · guided | Longer passage | Earlier passage |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude final report | 459 | 68.0% | 74.5% | 65.2% | 67.4% | 68.8% | 60.5% |

Claude final report on 459 pairs changed word alignment by +6.51 percentage points (+3.96 to +9.05) and MPNet alignment by +2.27 points (+0.56 to +3.97). Intervals jointly cover eight within-row comparisons using 10,000 date resamples. The length and position columns give the result of simply choosing the longer or earlier paragraph. Similarity measures what survived compression. It does not establish forecast value.

To discount the natural appeal of a passage, subtract its similarity to the pregame column from its similarity to the guided one before ranking the pair. Claude final report favored the marked passage on 57.7% of comparisons by word overlap and 54.3% by MPNet (51.9% to 56.7%).

### Can Compact Qwen answer before writing?

Give the model exactly the same unmarked home, away and matchup reports. Ask who will win before drafting the column. Average the log odds across four ways to ask using letters, words, digits and yes or no. Reverse both the option order and, where applicable, which answer denotes Home. Fit a new slope and intercept on 459 earlier-season TRAIN forecasts per row. The recalibrated answers only use the model’s own responses on the 246 matched DEV games.

| Training | Forecast head | Letters | All formats | Recalibrated formats | Letter order changes pick | Letters favor Home |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original weights | — | 0.26952 | 0.25494 | 0.24767 | 91.5% | 100.0% |
| Guided writer | 0.20182 | 0.33296 | 0.27725 | 0.24789 | 11.0% | 100.0% |
| Practice the answer first | 0.20167 | 0.26692 | 0.25331 | 0.24874 | 0.0% | 100.0% |
| Practice after the guided column | 0.20159 | 0.31499 | 0.27218 | 0.24893 | 0.0% | 100.0% |
| Practice after the pregame column | 0.20179 | 0.34526 | 0.26475 | 0.24869 | 0.0% | 100.0% |

On 246 DEV games, Compact Qwen with guided writing and answer practice changed recalibrated multi-format Brier by +0.00126 against the unadapted model (simultaneous 95% date interval -0.00396, +0.00647). It favored Home on every game after averaging both letter orders. A stable pick can still be uninformative. The separate forecast head can read numerical context. Its performance answers a different question.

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

### Earlier archive and baseline results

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
