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

**Current recommendation.** Keep the lineup network as the price-free baseline. On the 163 DEV games with completed and scored scouting reports, the three-scout adjustment scores 0.17265 against 0.17442 for lineups and 0.17475 for the market. On the 68 games added after the original 95, it scores 0.17225 against 0.16747 and 0.17808. The simultaneous 95% date interval for the change against the market is -0.01660, +0.01239, and against lineups it is -0.01021, +0.00666. Both intervals include zero. This comparison uses the three Claude reports directly. The Qwen writer is evaluated separately.

**What changed with the next reports.** On the 23 DEV games added after we froze the numerical control, the original scout adjustment scored 0.17705 and the numerical control scored 0.16724. On the 68 games after the first 95, removing any one team leaves the change against lineups between +0.00229 and +0.00767. Treat these checks as exploratory. The delivery groups share historical seasons.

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
| Fixed blend of text and lineups | 0.21740 | 0.21897 | 0.20495 | 0.19164 |
| Learn trust from both probabilities | 0.21753 | 0.21894 | 0.20501 | 0.19161 |
| Add source and text features to that network | 0.21906 | 0.21912 | 0.20721 | 0.19332 |

The paired columns here mean eligible inputs, regardless of whether Claude has finished. Omit the market when a group lacks prices. On all 1,789 quoted DEV games, lineups score 0.20422, the fixed blend 0.20503, the richer network 0.20729 and the cutoff price 0.20142. The change versus the fixed blend was +0.00226 (simultaneous 95% date interval +0.00041, +0.00411). Its average text weight was 27.2% versus 13.3% in the fixed blend.

**What the words help predict.** In 12,207 named DEV player-games with complete participation data, adding phrases to history reduces appearance Brier from 0.04199 to 0.03996. The change mostly comes from 1,592 cases where the pregame status could not be matched (0.09864 to 0.08396). In 10,615 matched cases it moves from 0.03349 to 0.03336. Across named players mean absolute minutes error rises from 4.85 to 4.91. The appearance adjustment changes game Brier by -0.00001 on quoted DEV (simultaneous interval -0.00007, +0.00005).

**Deciding when to use participation news.** Fit the weight on earlier player-level forecasts. Across the 12,207 named DEV player-games a fixed weight scored 0.03984, a small network scored 0.03951 and separate weights by status coverage scored 0.03945. On the 1,789 quoted games the network moved win Brier by −0.00001 versus lineups. Restricting the adjustment to missing statuses moved it by −0.00006 (simultaneous date interval −0.00024 to +0.00011). This is evidence for predicting availability. An improvement in game forecasts remains uncertain.

### Scouting reports added directly to lineups

Here the paired columns require completed reports. At this checkpoint 431 TRAIN and 163 DEV games had three scored reports each. Use a separate text classifier to read four possible advantages per scout, covering shooting, turnovers, rebounding and fouls. Repeat the fixed fitting procedure on the same first 253 TRAIN triples with corrected lineups. The alternative direct reader uses the first 314 TRAIN triples. The original predictions for both methods reproduced on all 118 previously scored DEV games before the correction. After the correction the direct reader moved from 0.17369 to 0.17355 on those games. The earlier check fits only on seasons preceding 2022–23. For unavailable reports, keep lineups unchanged. The ablations remove one agent before fitting. A separate control predicts all twelve readings from lineup strength without reading a new report. Its difference from the actual reports is uncertain (simultaneous 95% date interval -0.00778, +0.01034).

| Forecast | TRAIN out of fold (1,230) | TRAIN with reports (143) | DEV (1,794) | DEV with reports (163) |
| --- | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | — | — | 0.17475 |
| Lineup network | 0.22104 | 0.22677 | 0.20413 | 0.17442 |
| All three scouts · fixed at 253 TRAIN | 0.22070 | 0.22386 | 0.20397 | 0.17265 |
| Direct side reading · fixed at 314 TRAIN | 0.22208 | 0.23568 | 0.20405 | 0.17347 |
| Direct side reading · refit on delivered TRAIN | 0.22238 | 0.23826 | 0.20396 | 0.17245 |
| Omit Home | 0.22064 | 0.22330 | 0.20386 | 0.17138 |
| Omit Away | 0.22089 | 0.22551 | 0.20409 | 0.17398 |
| Omit Matchup | 0.22093 | 0.22579 | 0.20412 | 0.17427 |
| Allow only positive weights | 0.22079 | 0.22460 | 0.20392 | 0.17206 |
| Imitate the readings from lineup strength | 0.22099 | 0.22635 | 0.20409 | 0.17393 |
| Subtract the imitated readings | 0.22069 | 0.22373 | 0.20397 | 0.17263 |

**Next deliveries.** We chose a second method after examining the first 118 DEV games. It reads which side the scout favors for shooting, turnovers, rebounding and fouls, without a separately trained text classifier. The reader and the 314 TRAIN games for its fit were fixed before the next deliveries. We refit the coefficients on this same sample after correcting the injury clock. On the next 45 DEV games it scored 0.17325, compared with 0.17006 for the original adjustment, 0.16796 for lineups and 0.17952 for the market. The simultaneous 95% date interval for its change versus lineups was -0.00901, +0.01960. The delivery order is independent of the results but spans the same historical seasons. It cannot substitute for a future holdout.

Omitting each of the 29 represented teams in turn gives a change from -0.00335 to +0.00048 relative to lineups. Exchange the adjustments among games in the same season with similar lineup probabilities and the same number of PDFs actually supplied. Of 20,000 assignments, 240 match or beat the observed score, and 9,256 do so on the later deliveries alone. This is a diagnostic after many exploratory choices. Report count and opponent mix differ by tier, so compare **within** rows.

| Team PDFs actually read | DEV games | Lineups | Three scouts | Cutoff moneyline |
| --- | ---: | ---: | ---: | ---: |
| 0 | 52 | 0.18851 | 0.19362 | 0.19197 |
| 1 | 82 | 0.18438 | 0.17756 | 0.18152 |
| 2 | 29 | 0.12100 | 0.12114 | 0.12475 |

**Can the preview substitute for three reports?** Use the 431 TRAIN triples to teach a regression the twelve scout readings. Predict each training game with its season excluded. Fit the final adjustment on all 13,208 TRAIN games. Evaluate imitation itself on the 163 completed DEV games. Relative to the average TRAIN judgments, standardized squared error changes by +3.0% for preview and numbers together, +3.4% for 17 pregame numbers and +1.2% for team-specific phrases alone. Lower is better.

On the 1,626 quoted DEV games without completed triples, the joint estimate scores 0.20736 against 0.20725 using only numbers, 0.20746 using only phrases, 0.20816 after reassigning teachers within TRAIN seasons and strength bands, 0.20721 for lineups and 0.20409 for the market. On all 1,789 quoted games the joint estimate scores 0.20416 (simultaneous date interval for change versus lineups -0.00111, +0.00100).

On the same 163 DEV games used for the scout comparison, imitating the readings from pregame numbers alone scores 0.17113. Training with reassigned readings scores 0.17237. Small gains on this subset may come from the game mix or numerical features. Check whether a model can reconstruct the actual readings before treating these gains as evidence for the text.

**What the agents could read.** Each DEV packet had a matchup preview. Of the 646 TRAIN packets, 456 contained a separate matchup preview. A later sweep supplied standalone articles for 57 more games. The other 133 have team material. The article model can use the later finds. The original Claude cohort keeps its original packets. Counts of PDFs refer to screened prose from team PDFs, with schedules, score tables and unsafe lines excluded. A PDF can contribute very little readable prose. When a draft fails the market or result screen, ask for a fresh preview without forwarding the rejected text. If the second draft triggers only the words “postgame” or “recap”, allow one final independent read focused on possessions. Every accepted draft must pass the same screen.

**Frozen controls after game 140.** Before comparing new reports, save two forecasts built with the first 370 TRAIN triples. One imitates the scouts from 17 pregame measurements. The other reads measurements and text but reassigns the judgments among comparable TRAIN games. Keep their forecasts fixed. Compare the original adjustment fitted on 253 triples with the direct reader fitted on 314 and 370 triples. These are delivery groups drawn from the same seasons.

| Delivery | DEV games | Lineups | Original 253 | Direct 314 | Direct 370 | Numbers | Reassigned | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First 140 | 140 | 0.17531 | 0.17192 | 0.17300 | 0.17194 | 0.17172 | 0.17191 | 0.17323 |
| Next 23 | 23 | 0.16899 | 0.17705 | 0.17630 | 0.17621 | 0.16724 | 0.16943 | 0.18402 |
| All | 163 | 0.17442 | 0.17265 | 0.17347 | 0.17254 | 0.17109 | 0.17156 | 0.17475 |

Across the 23 games added after the first 140, the original adjustment changed Brier by +0.00981 against the numerical control (simultaneous 95% date interval -0.00758, +0.02720). Against the reassigned judgments the change was +0.00763 (-0.00905, +0.02430).

**One team PDF.** We selected this rule after the first 163 DEV games. On the remaining 83 games, apply the original 253-example adjustment only when exactly one team PDF supplied prose. Otherwise keep the lineup forecast. The primary comparison is the paired Brier change versus lineups on all 83. Compare against the market and applying the same adjustment everywhere, and show the games with one PDF separately. As a secondary check, use the first 431 TRAIN triples to fit separate weights for the scout with the PDF, the other scout and the matchup scout. Compare with ignoring which scout had the PDF and with exchanging the two scouts at evaluation. Keep all choices fixed across later deliveries.

**Separating the document from the scout.** Of the 431 TRAIN games available at the decision, 240 had one team PDF. Fit on just those for the secondary comparison. Matchup stays in the same slot. All signals are oriented toward Home even when the Away scout comes first. The primary column, **Rule**, uses the original fixed 253-game model. The three ordering checks have separate weights fitted on the 240 games. All four methods keep the lineup forecast outside the one-PDF group.

| DEV group | Games | Lineups | All reports | Rule | PDF scout first | Home first | Exchange scouts | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Initial 163 | 163 | 0.17442 | 0.17265 | 0.17099 | 0.17028 | 0.17169 | 0.17430 | 0.17475 |
| Exactly one PDF | 82 | 0.18438 | 0.17756 | 0.17756 | 0.17614 | 0.17896 | 0.18414 | 0.18152 |

The primary rule moved Brier by -0.00343 on the initial 163 DEV games (95% date interval -0.00733 to +0.00047). This is the group that suggested the rule. The next 83 have 35 one-PDF games, 18 supplied by Home and 17 by Away. The intervals resample game dates. They do not adjust for searching across earlier experiments.

### How much of a team PDF helps?

Replay the screened inputs for 525 TRAIN and 195 DEV PDFs, keeping the original documents and their availability times. Widen the reading from 3,697,091 words of prose by 2,020,268 additional screened words. A focused variant adds just 399 lines about availability and tactics. Keep the same team-specific phrase reader trained on all prior seasons. Each score includes the price-free lineup forecast as the starting point. The comparison is within each row. Two-PDF games were easier for the market too.

| PDFs read | DEV games | Lineups | Original packet | Wider reading | Focused addition | Cutoff moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| None | 90 | 0.19963 | 0.19948 | 0.19948 | 0.19948 | 0.20059 |
| One | 117 | 0.19698 | 0.19659 | 0.19637 | 0.19661 | 0.19611 |
| Both | 39 | 0.15042 | 0.15085 | 0.15079 | 0.15084 | 0.15546 |
| All | 246 | 0.19057 | 0.19040 | 0.19028 | 0.19040 | 0.19131 |

On the 156 games with at least one PDF, wider reading changed Brier by -0.00018 against the original packet (simultaneous 95% date interval -0.00060, +0.00023). On all 246 eligible games it scored 0.19028. The interval versus the market was -0.01269, +0.01064. The same phrase reader applied to three Claude reports on 163 DEV games scored 0.17418 versus 0.17454 when reading their original materials. These scores test the input to a fixed reader, separate from the directional reading and Qwen experiments.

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

**Recalibration.** Compare unchanged probabilities with logistic, [beta](https://proceedings.mlr.press/v54/kull17a.html), isotonic and coverage-specific calibration on earlier TRAIN predictions. TRAIN favored logistic calibration for lineups. On 1,789 priced DEV games, applying it moved Brier from 0.20422 to 0.20487. Allowing another slope and intercept on games with three reports gave 0.20505. On the 163 common report games the corresponding scores were 0.17442, 0.17739 and 0.17977. On all priced games market probabilities separated home wins from losses slightly better (AUC 0.750, compared with 0.742). A monotone logistic transformation preserves the ranking.

### Earlier archive and baseline results

Render the [aggregate results](../results/local_forecasting.json) without loading private evidence or model weights.

```sh
.venv/bin/python scripts/experiment_dashboard.py --study results/local_forecasting.json runs/experiments/local_forecasting/full-study/scorecard.html
```

All final base fits use the 13,208 paper TRAIN games. DEV has 1,794 games through January 15, 2025. Five lack a cutoff moneyline. The table compares lower-is-better Brier scores on identical games. The two source subsets overlap. A team source can be shorter than a full PDF.

| Forecast | Quoted DEV (1,789) | Sources for both teams (374) | Two full PDFs (87) |
| --- | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.19915 | 0.18034 |
| Lineup network without price labels | 0.20419 | 0.20237 | 0.18234 |
| Same network with a TF-IDF correction when a PDF is present | 0.20415 | 0.20201 | 0.18120 |
| Separate network combining the lineup forecast with Qwen4 and MiniLM | 0.20427 | 0.20198 | 0.18183 |

**Statistics.** Start with the price-free lineup network. It reduced quoted DEV Brier by 0.00623 relative to the earlier improved model (paired 95% interval −0.00962 to −0.00286). Update opponent-adjusted strength using completed earlier game days. Forecast minutes from past rotations and pregame availability, then weight each player's prior production by expected minutes. The neural ensemble learns corrections to these ratings and roster forecasts. Select five settings on earlier-season TRAIN predictions. The minutes and rating features use earlier games and pregame availability. Replacing DEV labels left the checked fits unchanged.

**Language models.** The full-split runs compare Qwen2.5-0.5B-Instruct and 3-bit Qwen4-35B-A3B. Reuse frozen computations, tune low-rank adapters in the final attention layer and train probability heads. The [BAM study](https://arxiv.org/pdf/2607.09921#page=7) motivates postmortem supervision and soft targets. The [multitask distillation work](https://aclanthology.org/2023.findings-acl.507.pdf#page=4) motivates separate prediction and explanation losses. Here the intermediate targets are shooting efficiency, ball security, offensive rebounding, free throws and which of these pregame contrasts proved important. Only TRAIN targets use realized box scores. Mask missing boxes. The stricter model must forecast the winner through the four predicted factors. Other versions can predict the winner directly. Price smoothing uses only TRAIN quotes at cutoff. The separate [Claude specialist pilot](writer.md#three-specialists-and-a-train-only-teacher) tests long-form writing.

**Intermediate targets.** On the same game summary with 30% label smoothing, the auxiliary loss reduced Brier for seed 230. Averaging probabilities over five paired seeds reversed the ranking. The win-only ensemble scored 0.21586 and the multitask ensemble scored 0.21694. In a separate outcome-only run, adding projected rotation features to the four-factor Qwen4 model reduced Brier from 0.21819 to 0.21324. The small Qwen model reached 0.21221 with a projected rotation summary and smoothed win labels. These inputs and objectives differ, so the scores do not identify a model-size effect.

**Combination.** Fit the second network on 9,519 paired out-of-fold forecasts. Each base model trains on earlier seasons before predicting 2015–17, 2018–20 or 2021–22. A matched statistics-only recalibration tests the contribution of Qwen. Use the scorecard to switch the comparison between the price-free lineup network and the moneyline.

**Source tiers.** The December 22 snapshot yielded usable pregame prose on 12,865 TRAIN games and every DEV game. Keep all games by using a pregame statistical summary where prose is missing. Among 87 DEV games with two complete PDFs, both yielded selected prose on 63. Cleveland appears in 24 of 87 and Detroit in 21. The shared-preview correction scored 0.17101 on the 87 after searching DEV, yet scored 0.20675 overall. In a matched MiniLM check, adding the two team passages to the shared preview raised loss by 0.00557 on the 87. File availability reflects selection of games. Treat these comparisons as exploratory. Intervals resample dates 10,000 times and omit uncertainty from searching many settings. Publisher timestamps, screening and masking cannot rule out retrospective revisions or recall. Confirm any report advantage on future games.

### Shared preview replication

The MiniLM clipping comparison uses a later snapshot of independent and league matchup previews. Keep the earlier tables fixed for comparison. The working index added 208 training games. A separate local supplement contributed 18 more training articles and 12 development articles with publication and revision evidence by cutoff. It includes some short injury previews. Shared coverage reached 10,371 of 13,208 TRAIN games and 1,793 of 1,794 DEV games. Portland at Brooklyn on January 7, 2024 has team notes only. The broad fallback uses team previews, other team passages or injury text, leaving 237 TRAIN games and zero DEV games with statistics alone. Preserve these distinctions when the collector advances.

The original MiniLM budget of 192 includes two special tokens. Ranking up to 24 sentences and reading only 190 text tokens clipped 1,791 of the 1,793 updated DEV selections. In the full reading, tokenize all screened, masked article prose in its original order and verify that the joined windows reproduce the entire token sequence. Pool normalized window embeddings by token count. A separate check overlaps adjacent windows by 48 tokens and divides each duplicated token's weight between windows. Screening removes price and result language. Extracted articles and available excerpts can still be incomplete.

Fit ridge regression without an intercept to home-win outcomes minus earlier-season lineup predictions. Use 0.55 as a fixed starting probability for the first TRAIN season. Center article embeddings on available training articles, normalize them and give missing previews zero adjustment. Refit using only prior seasons for each evaluation season from 2015–16 to 2022–23. The 9,519 predictions form a historical check, with no new holdout. Fit on all 13,208 TRAIN games for DEV. Use no price labels in these models.

| Model | Earlier games (9,519) | Earlier with both PDFs and preview (144) | All DEV (1,794) | DEV with both PDFs (87) |
| --- | ---: | ---: | ---: | ---: |
| Lineup network | 0.21497 | 0.20517 | 0.20411 | 0.18234 |
| Ranked sentences, short reading | 0.21873 | 0.20676 | 0.20667 | 0.17158 |
| Full screened article | 0.21831 | 0.20732 | 0.20624 | 0.17562 |
| Full article with ridge penalty 128 | 0.21510 | 0.20427 | 0.20398 | 0.17950 |

At the original penalty of 4, reading the entire article changed DEV Brier by −0.00043 versus the updated short reading (95% date interval −0.00372 to +0.00278). The strongest DEV setting after the sweep changed loss by −0.00013 versus statistics (−0.00092 to +0.00067). A weight estimated from earlier-season predictions retained only 4.9% of the full article correction. The 87-game result did not repeat on 144 comparable earlier games. Neither comparison establishes a benefit from PDF content, since the models use the preview alone. Keep the price-free lineup network as the benchmark.

An additional 866 TRAIN readings replace 788 earlier texts and fill 78 gaps. Hold all 1,794 DEV inputs fixed. With pregame measurements the compact Qwen score changes from 0.20980 to 0.20975. Across four recipes the largest drop is 0.00049 with four-factor supervision (simultaneous 95% date interval for the change −0.00105 to +0.00007). All four fits use every TRAIN outcome.

Two additional deliveries filled 63 of the remaining 159 gaps and replaced 315 earlier readings. Of these 378 updates, 336 were archived articles hosted by ESPN. Replay the timestamped receipts and compare hashes of the independently extracted pregame text. Only screened article prose enters the model. That snapshot supplied text for 13,112 TRAIN games and every DEV game. With all 1,794 DEV readings fixed, the pooled MPNet adjustment scored 0.20409 before the updates, 0.20417 after the first 238 and 0.20415 after the other 140 (last change −0.00002, paired date interval −0.00010 to +0.00006).

The next delivery supplies 35 new matchup previews. Two fill gaps and 33 replace team-only readings. Independently replay the article extraction on all 32 ESPN-hosted captures, matching the page digest, game, text hash, title, byline, URL and timestamps. The other three previews have pregame publisher records. An additional team source had no usable text after screening. Keep these additions separate from the earlier fits. The new reading set covers **13,114 of 13,208 TRAIN games and all 1,794 DEV games**. The 94 remaining TRAIN games retain their outcomes and numerical inputs.

### Which team benefits?

Freeze the expanded preview snapshot above. Read all 9,425,944 screened tokens in the 14,765 games with text using [MPNet](https://huggingface.co/sentence-transformers/all-mpnet-base-v2). Verify that the windows reconstruct the entire token sequence. Encode a second copy exchanging the masked Home and Away labels. Track the change in the document vector and the difference between the two teams' contextual token vectors, averaging across both presentations. A separate control counts phrases near team mentions and subtracts Away counts from Home counts after TF-IDF weighting. A missing standalone text score falls back to the earlier home-win rate.

For each text representation, choose the ridge penalty on earlier-season predictions. Combine the four independent readings with logistic regression to forecast directly or with ridge regression to predict lineup errors. Fit both combinations on 9,519 earlier-season predictions for DEV. For a historical comparison, begin scoring in 2018–19 after allowing three seasons to fit the second stage. All final base fits use 13,208 TRAIN games. The scout columns use the eligibility list fixed before Claude generation. These comparisons use the source text alone.

| Model | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Lineup network | 0.21809 | 0.21973 | 0.20411 | 0.19074 |
| Pooled MPNet | 0.24622 | 0.24515 | 0.24950 | 0.24999 |
| Combined text readings | 0.24152 | 0.24096 | 0.23970 | 0.23638 |
| Lineups with text adjustment | 0.21819 | 0.21976 | 0.20395 | 0.19066 |

Swapping the teams in the phrase control raised DEV loss from 0.24263 to 0.28133. The combined text readings improved on pooled MPNet by 0.00980 (95% date interval 0.00652 to 0.01313). The text adjustment changed lineup loss by −0.00016 (−0.00036 to +0.00003) on DEV and +0.00011 on earlier seasons. On 1,789 quoted DEV games it scored 0.20403 against 0.20142 for the moneyline. The 246-game subset is easier for the lineup network. It already scores 0.19074 against 0.19131 for the moneyline, a difference of −0.00057 (−0.00814 to +0.00683).

The [gate](../scripts/train_report_conditioned_network.py) adapts an [input-dependent mixture of experts](https://www.cs.toronto.edu/~hinton/absps/jjnh91.pdf). It learns a text weight between zero and one from both forecasts' confidence, their disagreement and optional pregame source information. Missing text leaves the lineup forecast unchanged. A fixed-weight control minimizes Brier on the same earlier-season forecasts. With the existing Qwen4 rotation and MiniLM model, the fixed blend used 19.8% Qwen and scored 0.20494 on DEV. The source-aware gate averaged 20.2% and scored 0.20510. Neither displaced the lineup network.

The separate [natural language inference](https://aclanthology.org/D19-1404/) reader compares opposing statements that one team has the advantage. Across 14,765 games it reads 9,583,385 tokens in 79,010 passages. Switching the two teams’ claims raises DEV Brier from 0.24606 to 0.25504 with the penalty held fixed. The same test on earlier games favors the correct direction by 0.00534. Using these signals to adjust lineups gives 0.20414 versus 0.20411 for lineups. Adding them to the existing directional text model changes its lineup adjustment by less than 0.00001. Recognizing the intended side and improving the win forecast are separate tasks.

### Reading the preview before the scouts

Fit a rank-eight adapter to the final attention output projection of Qwen2.5-0.5B-Instruct. Cache the frozen states at three positions in a causal pass through each pregame packet, after the complete screened reading, after the rotation card and before the first word of the answer. The first position cannot see the later measurements. The run kept 13,478,634 tokens, including instructions. Home-win labels come only from TRAIN. Each DEV base model uses 13,208 games. The lineup network and Qwen forecast independently.

| Model | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Fourteen pregame measurements, logistic regression | 0.21690 | 0.21734 | 0.20812 | 0.19811 |
| Qwen reading the article | 0.24862 | 0.24782 | 0.24599 | 0.24409 |
| Add the written rotations | 0.22645 | 0.22700 | 0.21854 | 0.21284 |
| Also give the head the measurements | 0.22211 | 0.22373 | 0.20980 | 0.19975 |
| Also train on the four factors | 0.22180 | 0.22404 | 0.21002 | 0.19942 |

The largest gain came from the pregame measurements. The adapter with measurements trailed logistic regression by 0.00167 (95% date interval −0.00105 to +0.00447). Switching the loss to Brier gave 0.20987. One separate TRAIN-target control mixed in 30% market probability where a quote existed and scored 0.20972. All model inputs exclude quotes.

Count how often each listed player appeared by name outside injury lists over the previous 25 team games. Require strictly earlier game dates, require the current injury report by the cutoff, and give the fit only anonymous differences. Weighting absences by earlier mentions changed lineup Brier by −0.00002 (−0.00010 to +0.00006) on DEV and +0.00340 on the preceding 2,460 games.

**Scaling up the reader.** Use [3-bit Qwen4-35B-A3B](https://huggingface.co/mlx-community/Qwen4-35B-A3B-3bit-text) with the same inputs and last-layer adaptation. All 15,002 TRAIN and DEV games have a prompt in this initial snapshot. Of these, 14,765 have screened prose. The remainder use the empty-article indicator and available measurements. The 14,119,226 tokens include instructions. Check that all three states are present for every game and that the last state is at the actual end of each unpadded input.

| Qwen4 and reference models | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Read the article | 0.24743 | 0.24828 | 0.24976 | 0.24926 |
| Add the written rotations | 0.22690 | 0.22829 | 0.22133 | 0.21051 |
| Also give the head the measurements | 0.22366 | 0.22772 | 0.21522 | 0.20039 |
| Also train on the four factors | 0.22294 | 0.22556 | 0.22020 | 0.20577 |
| Start with logistic regression and downweight the reader | 0.21717 | 0.21661 | 0.20941 | 0.19814 |
| Fixed blend of Qwen4 with measurements and lineups | 0.21785 | 0.21935 | 0.20466 | 0.19112 |
| Learn the blend per game | 0.21770 | 0.21859 | 0.20476 | 0.19200 |

With measurements, Qwen4 trailed compact Qwen by 0.00543 on DEV (paired date interval +0.00253 to +0.00836). The largest improvement came from starting at the logistic model fitted within each training window and multiplying the contribution of the language states to the log odds by 0.12. That version still trailed the logistic model alone. On the 1,789 quoted DEV games, the network blending the original Qwen4 reader with lineups gave 0.20485, lineups alone 0.20419 and the market 0.20142. This comparison precedes Claude’s reports.

### Can the article predict what matters?

Hold all 1,794 DEV readings fixed while expanding TRAIN. The first 345 extra shared previews replace 303 readings and fill 42 gaps. They move the directional article score from 0.24210 to 0.24202. Keep that 13,013-reading TRAIN snapshot fixed for the four-factor and player studies below.

Across the later deliveries, the expansion reaches 855 shared previews and 11 team readings. Of the 866 additions, 788 replace prior team material and 78 fill gaps. This gives 13,049 TRAIN games with text. The remaining 159 still contribute outcomes. All 1,794 DEV readings stay fixed. The expansion moves directional MPNet from 0.24210 to 0.24222. Its pooled article correction to lineups moves from 0.20416 to 0.20409 (paired date interval for the change −0.00025 to +0.00011).

Use the same directional MPNet inputs to predict a win directly or to predict shooting efficiency, turnovers, offensive rebounding and free throw rate. For the latter, 13,197 TRAIN boxes supply four signed gaps. Assign neutral factor targets where a box is incomplete. Normalize against errors from earlier seasons. Give each game the same total weight across factors. One version emphasizes large realized gaps. Another emphasizes a gap when a pregame estimate, fitted on previous seasons, pointed the same way. These are training targets. Evaluation sees only pregame text. Use 9,519 earlier-season predictions to fit the conversion to a win probability or an adjustment to the lineup forecast.

| Model | TRAIN out of fold (5,829) | TRAIN scout inputs (646) | DEV (1,794) | DEV scout inputs (246) |
| --- | ---: | ---: | ---: | ---: |
| Text predicts winner | 0.24348 | 0.24173 | 0.24164 | 0.23978 |
| Text predicts factors with pregame support | 0.24352 | 0.24230 | 0.23953 | 0.23615 |
| Lineups with realized-gap training | 0.21820 | 0.21978 | 0.20391 | 0.19058 |
| Gate mixing independent forecasts | 0.21942 | 0.21872 | 0.20649 | 0.19307 |

Resample dates together across 44 comparisons in this factor study and use the 95th percentile of the largest standardized absolute deviation. For the text reading, the DEV difference from predicting wins directly is −0.00211 (simultaneous interval −0.00391 to −0.00031). It changes to +0.00004 on earlier seasons. Field Level Media supplies 1,760 DEV previews but only 1,130 in TRAIN, including 1,020 from 2022–23. A [publisher-specific feature expansion](https://aclanthology.org/P07-1033/) at calibration raised the DEV score to 0.24094. Removing each team in turn left the DEV improvement between 0.00176 and 0.00248. Season and publisher effects are difficult to separate.

Against lineups alone, the small adjustment changes DEV Brier by −0.00020 (simultaneous interval −0.00041 to +0.00002) and earlier loss by +0.00012. On the 1,789 quoted DEV games, it scores 0.20399 against 0.20142. On the 246 eligible games it leads the market by 0.00073, with a paired interval spanning zero. The gate learns on 5,829 earlier forecasts and gives the standalone reading 24.8% mean weight. It loses to the constant blend on DEV. These tests use the previews before any Claude reports. The simultaneous intervals only cover this comparison family. DEV remains exploratory.

### Which pregame facts survive the reading?

**A text-only improvement.** Fit a [three-word convolution](https://aclanthology.org/C14-1220/) using distances to the nearest reference to each team. Use 13,049 TRAIN readings and all 13,208 TRAIN outcomes. Repeat with three seeds and average forecasts before calibration. The same reader gets one of four extra tasks or the win target alone. All pass counts and calibration settings for a season come from earlier seasons.

| Extra task | Earlier 5,829 | All 1,794 DEV | DEV with 246 scout inputs |
| --- | ---: | ---: | ---: |
| None | 0.24504 | 0.24520 | 0.24328 |
| Recover 17 pregame facts | 0.24351 | **0.23914** | 0.23411 |
| Recover the facts after shuffling labels within season | 0.24511 | 0.24577 | 0.24374 |
| Recover facts and four realized box-score gaps | 0.24357 | 0.23955 | 0.23344 |

The change from adding the 17 facts is −0.00606 on DEV (simultaneous 95% date interval −0.00859 to −0.00353 across 19 comparisons). On earlier seasons the change is −0.00153 (−0.00314 to +0.00008). The improvement was larger on DEV. Letting a network choose how much to blend the text ensemble with lineups gives 0.20499 versus 0.20477 with a constant fraction and 0.20411 for lineups alone.

**How much is already in the numbers?** Fit a ridge regression on earlier predictions to imitate the reader using the actual facts, the 252 statistical features and the lineup forecast. This diagnostic uses one training pass at every date. On DEV the regression explains 28.0% of the variation in the text-only forecast and 97.4% in the compact Qwen forecast that receives rotation measurements. The remaining text-only variation is sizable, averaging 5.85 percentage points in absolute value. Its correlation with the lineup forecast error is 0.0006. Adding a correction learned from that remainder changes DEV Brier by +0.00002 (simultaneous interval −0.00019 to +0.00023). This test concerns information recoverable with a linear model.

Adapt the [concept bottleneck](https://proceedings.mlr.press/v119/koh20a.html) approach to teach the text encoder to recover 17 pregame measurements. Give the win model either the inferred measurements or a separate numeric control using the real ones. The text-only forecast reads the material before the numerical card. Use earlier-season predictions to test an adjustment to the lineup model. Count a side as correct only when the measurement has a nonzero gap. Average the two sides equally.

| On all DEV games with a measurable gap | Season record | Last five wins | Rest | Injury list |
| --- | ---: | ---: | ---: | ---: |
| Compact Qwen | 63.4% | 63.9% | 50.1% | 51.3% |
| MPNet with both team assignments | 69.3% | 74.6% | 55.8% | 57.1% |
| Phrases near each team name | 71.0% | 76.2% | 56.1% | 55.6% |
| Phrases with quantity ranges | 71.0% | 75.8% | 56.3% | 55.4% |

Rest measures the difference in back-to-back status. The injury measure gives more weight to players listed as out. MPNet moves from 0.24170 when trained on wins to 0.23975 when predicting through these measurements. Its correction to lineups scores 0.20404 on the 1,789 quoted DEV games versus 0.20419 for lineups and 0.20142 for the market. On the 246 games eligible for scouts the scores are 0.19024, 0.19074 and 0.19131. The difference from the market there is −0.00107 (simultaneous date interval −0.00949 to +0.00735 over six comparisons).

When compact Qwen learns the signs of the 17 measurements alongside the win target, it gets 63.5% of season records and 50.2% of injury gaps right. The win head also sees a numeric summary. DEV Brier is 0.21031 versus 0.20985 with the extra labels shuffled within season and 0.20980 with win supervision alone. Letting the combination network check the reader’s estimates against known pregame measurements moves its Brier from 0.20498 to 0.20514 (difference +0.00016, simultaneous interval −0.00023 to +0.00055 over 17 comparisons).

Using the complete article representations from Qwen4 to reconstruct 17 pregame measurements gave 61.4% balanced accuracy for which team was stronger, 56.6% for shooting, 49.7% for turnovers, 50.8% for rebounding and 52.0% for getting to the line. The lineup forecast updated with these estimated measurements scored 0.20401 on DEV. The change from lineups is −0.00010 (simultaneous interval −0.00048 to +0.00028 over six comparisons). Reassigning the training measurements gave 0.20404. On 1,789 games with prices the update scored 0.20409 versus 0.20142 for the moneyline.

Training the Qwen4 adapter to predict these measurements alongside the final outcome scored 0.21481 versus 0.21522 with the outcome alone and 0.21504 with shuffled targets. The difference from outcome-only was −0.00042 (simultaneous interval −0.00158 to +0.00074). When a separate classifier had to forecast using only the 17 estimates, the true targets beat shuffled ones by 0.00420 (−0.00736 to −0.00103). This gave 0.24583 Brier. The gate using the estimates scored 0.20560 versus 0.20475 for its fixed-weight control.

**Can the reader anticipate the course of the game?** [FIELD](https://arxiv.org/pdf/2612.23783) studies the relationship between forecasts of intermediate scores and final outcomes. For this experiment, verify quarter scores against both published team totals in 13,197 TRAIN games, including 767 that reached overtime. Keep the 11 other games on the win target. Give each final result 70% of the target and use 30% for the mean of the leads after each regulation quarter, mapped to probabilities with a sigmoid. Divide the point gap by four times the square root of the quarter number first.

On compact Qwen, this moves DEV Brier from 0.20980 to 0.20954. Reassigning the first three leads within TRAIN season, winner and margin range gives 0.20938. Using just the final margin for smoothing gives 0.20926 (change from the original −0.00053, simultaneous date interval −0.00154 to +0.00047 over 32 contrasts). Keeping the win target and adding four separate lead predictions gives 0.21041. None establishes a benefit from the sequence of leads.

**Where to read the forecast.** Following [Sarfati et al.](https://arxiv.org/abs/2607.08046), test whether several hidden states together carry more information than the last one. For compact Qwen, collect one state after the preview, another after the rotation card and a third after the forecast instruction. Average three seeds. The first position alone scored 0.24657 on DEV and the last 0.22071. Averaging the three states gave 0.21884. Learning how to weight them gave 0.21770. The change from the average was −0.00163 on earlier forecasts (simultaneous interval −0.00287 to −0.00039) and −0.00114 on DEV (−0.00319 to +0.00092).

Adding products of two learned projections to the average gave 0.21736. Using that forecast to adjust lineups gave 0.20406 versus 0.20411 for lineups alone. Substituting the three scouts’ reports wherever they were available gave 0.18006 on the 95 completed DEV games versus 0.17957 for lineups. Pooling helps this reader recover what is in the rotation card. Its value beyond the numbers remains uncertain.

### What does the reader add to the numbers?

Keep the compact Qwen input and the 13,208 outcomes fixed. Test additional MLP adapters, margin prediction, different ways to weight the four factors and a small correction to the numeric forecast. The latter with pregame-supported targets gave the lowest DEV score of these variants, 0.20886. The same 14 measurements alone scored 0.20812. Their difference was +0.00074 (simultaneous date interval −0.00021 to +0.00169 across 27 comparisons). Keep the numeric control in every reading comparison.

Give the combination network the disagreement across 18 lineup settings, four compact Qwen forecasts and four article forecasts. Fit on predictions made using strictly earlier seasons. On DEV it assigned Qwen 38.8% on average, versus 25.8% in the fixed blend. Its Brier was 0.20583, worse than the fixed blend by 0.00109 (paired date interval +0.00038 to +0.00181). Lineups alone scored 0.20411.

On the same 646 TRAIN and 246 DEV games, apply a fixed directional phrase reader to different material. The usual reading scored 0.24004 on DEV, the team notes alone 0.25907 and the full screened packet 0.24824. The packet change was +0.00821 (−0.00260 to +0.01881). This measures the source change before any generated reports.

For 3,200 TRAIN and 1,486 DEV games, compare absences on both teams to their previous rotations. Use only status reports available by the cutoff. Adding a severity-weighted count changed the numeric control by −0.00070 on all DEV (−0.00172 to +0.00028). Also including prior workload changed the lineup model by +0.00003 (−0.00005 to +0.00012). The evidence for an improvement from either change is weak.

### Do explicit team labels help?

Replacing names with a common placeholder can leave the reader unable to connect an absence to a team. In a separate experiment, match recurring names to teams in the previous 35 days of pregame previews from the same season. Use up to eight earlier mentions, require at least two different opponents, exclude the current day, and give each matched person a letter local to the game. Use the usual masked text when the source hash has changed or attribution fails. All three versions use the same screen and 13,208 TRAIN outcomes.

This linked 10,202 TRAIN and 1,725 DEV games. The side agreed with same-day official injury reports for 6,858 of 6,860 matched TRAIN names and 3,567 of 3,567 on DEV. These counts cover repeated person-game observations on the injury lists. They do not validate every other mention, surname or change of team. Some of the people described may be coaches.

The directional phrase reader scored 0.24265 on DEV with the original masking, 0.24153 with distinct letters and 0.24301 with both letters and sides. Exchanging only the inferred sides at prediction time raised the last score to 0.25310. Across nine comparisons the simultaneous interval for the linked model minus exchanged was −0.01863 to −0.00156. Against the original masking it was −0.00421 to +0.00494. The reader responds to the associations, but the estimate of the benefit of adding them remains imprecise.

Inspired by [group robustness](https://arxiv.org/abs/1911.08731), train a separate five-unit network to penalize seasons where blending the compact model made the lineup prediction worse. Use 9,519 rolling TRAIN forecasts and average five seeds. On DEV, the mean text weight fell from 28.1% under equal game weighting to 20.2% under the seasonal penalty. The scores were 0.20492 and 0.20477. Using 30% market smoothing on the gate’s TRAIN labels gave 0.20468. Using just the Qwen change from the numeric control gave 0.20437. Keep the lineup benchmark at 0.20411.

### Do the reports help predict who plays?

Use only players known from earlier team appearances. Link full names in the screened previews to that projected roster and mask names before reading the nearby words. Of 12,229 available previews, 12,186 have at least one match. That yields 82,111 player-game records. An individual mentioned several times counts once per game. A completed box score can supply a label after the game. It never decides whether a game receives a forecast.

The intermediate tasks are predicting whether someone plays and their regulation-equivalent minutes. The comparison below uses the 12,207 matched players in 1,697 DEV games with complete boxes. The role network already knows someone was mentioned, their usual workload, their status where available and recent changes in minutes. DeBERTa compares the text against two claims about playing and sitting out.

| Player estimate | Play Brier | Minutes MAE |
| --- | ---: | ---: |
| Original projection | 0.04204 | 4.85 |
| Role network | 0.03902 | 4.64 |
| Role network with availability cues and claims | 0.03794 | 4.60 |
| Five estimates with shared weights | 0.03725 | 4.70 |
| Separate weights by official report coverage | 0.03678 | 4.65 |

Fit the weights on 49,082 earlier player forecasts for DEV. With no usable status match, the last model improves participation Brier over the role network from 0.09809 to 0.08260 across 1,592 references. With a status match it moves from 0.03016 to 0.02991 across 10,615. The overall improvement of 0.00223 has a simultaneous 95% date interval of 0.00023 to 0.00423. The earlier-season comparison on 32,518 player forecasts also favors the blend, 0.06452 versus 0.06932. The gain specifically from using separate weights over shared weights is less certain on DEV, with a change of −0.00047 and interval −0.00095 to +0.00002.

**Effect on the game.** Refit the five lineup networks previously selected on earlier seasons. Change projected minutes and team profiles while preserving the identities of the anonymous roster slots. Adjusting play probabilities with phrases and status-conditioned claims moves DEV Brier from 0.20411 to 0.20394. Reassigning the updates to teammates gives 0.20410 and exchanging them with opponents of similar workload gives 0.20413. Withholding all updates at inference gives 0.20401. The intervals for all three comparisons include zero. On the same 1,789 quoted games, the updated model scores 0.20403 and the cutoff moneyline scores 0.20142.

The best participation recipe gives 0.20398 for game winners after refitting the lineup networks. On quoted DEV games it scores 0.20406 against 0.20142. The estimated effect of conditioning the blend on status coverage instead of using one set of weights is −0.00006 with a simultaneous 95% date interval of −0.00023 to +0.00010 across 39 comparisons. Improving the intermediate task has yet to establish a gain on the final task.

### Can the reader tell which team gains?

Encode the words around all 261,928 references to either team with MPNet. In 14,543 games there are references to both sides. Fit a separate network on earlier seasons to weight each reference. Include every game in the comparison. The learned weights score 0.23954 on DEV versus 0.24043 for equal weights. The difference is −0.00089 with a simultaneous 95% date interval of −0.00181 to +0.00004 over 40 comparisons. On earlier seasons the difference goes the other way at +0.00009. Removing the observation with the greatest weight gives no clear evidence that the model has identified the decisive detail.

Small adjustments for mention context give 0.20385 on DEV with lineups and 0.20371 with the lineup model that uses player news. Reversing the latter adjustment gives 0.20448. Compared with lineups alone, the news and context model improves by 0.00024 to 0.00049 when dropping one team at a time, but it loses in two of five earlier seasons. Its difference from lineups is −0.00039 (−0.00117 to +0.00038). Separately fitting adjustments for player phrases and mention context, then adding both, yields 0.20376 on quoted DEV games versus 0.20142 for the cutoff moneyline.

**Whose minutes change?** Adapt the [regularized player rating idea](https://assets-global.website-files.com/5f1af76ed86d6771ad48324b/65569855ac58151a326abbcd_SSAC10%20-%20Basketball_Sill.pdf) to whole games. Fit scoring margins on fractions of a game played by each player, or on their projected fractions, with a recency weight of 0.66 per season. The final ratings use 12,667 TRAIN games with the required data. Keep them fixed through DEV. Whole games cannot isolate which ten people shared the floor, and lopsided scores can affect playing time.

Adjusting the lineup forecast using the rating levels and rotation changes helps on earlier seasons (0.21663 versus 0.21809) and hurts on DEV (0.20558 versus 0.20411). Restricting the adjustment to the change in projected minutes from player phrases and availability claims gives 0.20401. Reassigning the news to teammates gives 0.20410. The difference of −0.00009 has a simultaneous interval of −0.00036 to +0.00018 over 32 comparisons.

### What does the writing teach Qwen?

**What reaches the scouts.** The 892 packets contain 702 shared articles, 1,017 team documents and prose from 720 team PDFs. All 2,676 planned prompts include their assigned screened material to the end. Each team agent gets the shared article and its own side's notes. The matchup agent gets all three. The original manifest accounts for 98 team texts whose current extraction or source differs. Keep the original packets fixed. Among the 246 DEV packets, 156 actually contain PDF prose and 39 have prose from both PDFs. The older source-tier breakdown counted files available before filtering.

Check the shorter and tabular passages the prose filter omits. Of 393 distinct DEV lines within documents matching a tactical phrase, 109 were excluded. The filter kept all 43 lines matching the narrower current-status expression. These are candidate lines, including boilerplate. Restoring the rest of the screened narrative to the frozen phrase reader changed lineup-adjusted Brier by −0.00009 on those 156 games (paired date interval −0.00040 to +0.00021). This measures the phrase reader alone.

All 892 eligible games have pregame input packets. The compact reader processed 8,552,097 tokens across them, including instructions. On the 246 eligible DEV games it scored 0.20049 with those packets versus 0.19975 with the usual reading. Matching official injury status to anonymous rotation slots added information in 534 TRAIN and 171 DEV games. Reassigning those slots within each team changed estimated lost playing time by at least ten minutes in 46 DEV games. The model moved toward the less affected team in 23. Adding a directional training loss on 165 TRAIN cases raised this to 26, with a change in forecast Brier below 0.0001. This checks a modeling assumption about prior minutes.

At the first matched checkpoint, Claude Sonnet 4.6 supplied three independent pregame reports for 162 TRAIN and 60 DEV games. Only TRAIN got a postmortem. It picked passages, then a fresh writer received those pregame passages highlighted in their original reports. A blind writer received the same reports without highlights. The final forecast fits use all 13,208 TRAIN outcomes, including games without generated writing. The probability head reads unmarked pregame material before writing. Use the same 60 games to compare the models. They span 50 dates and 25 teams.

| Compact Qwen experiment | All DEV | DEV with three scouts |
| --- | ---: | ---: |
| Moneyline | — | 0.18204 |
| Lineups | 0.20411 | 0.19279 |
| Attention and MLP adapters reading matched raw material | 0.20999 | 0.19808 |
| Read the three scouts | 0.21003 | 0.19738 |
| Also learn to write the blind column | 0.21007 | 0.20520 |
| Also learn to write the guided column | 0.21001 | 0.20549 |
| Guided with capped and projected writing gradients | 0.21021 | 0.19944 |
| Learn how much to blend guided Qwen with lineups | 0.20500 | 0.19412 |
| Allow that weight to vary by source and context | 0.20504 | 0.19187 |

The combiner gave guided Qwen 26.5% average weight on these 60 games. It beat the fixed blend by 0.00120 on the subset and lost to lineups by 0.00133 (simultaneous interval −0.00525 to +0.00791 across 22 contrasts). Five DEV games lack a moneyline.

The second combiner borrows the idea of [partially pooling weights](https://arxiv.org/abs/2101.08954). A five-unit network uses disagreement, lineup spread, article evidence and source type. It learns from 9,519 earlier-season forecasts with a penalty on deviations from one global blend. On the 60 games, guided Qwen got 16.4% average weight. The change versus lineups was −0.00092 (simultaneous date interval −0.00465 to +0.00282 over 17 comparisons). With the same combiner, the blind writer scored 0.19200 and the forecast-only adapter scored 0.19155. Across all DEV games, blending guided Qwen lost to lineups by 0.00093. Keep separate controls for the value of writing and the value of combining.

**Training labels.** [Jajal et al.](https://arxiv.org/pdf/2607.09921#page=7) use a forward price and decrease the market weight as a deal nears resolution. Our NBA adaptation uses a single prediction cutoff. Two TRAIN-only comparisons blend the cutoff moneyline into the label, either with more weight on close pregame projections or at the same average weight for every quoted game. With the compact article reader these scored 0.20955 and 0.20958 on DEV. With no market supervision, the original outcome target scored 0.20980. Softening one-possession finishes scored 0.20994 versus 0.20978 for equally many random games. Adding four margin thresholds scored 0.21101. Giving each class equal weight improved class-balanced Brier but worsened ordinary Brier to 0.21225. None of these differences from the primary target cleared the simultaneous date intervals across 21 comparisons. No market price enters the prompts or model features.

For Qwen4 the original outcome target scored 0.21522. Softening one-possession finishes toward the pregame form estimate scored 0.21456 versus 0.22014 after randomly placing the same weights. The difference from random placement is −0.00558 (simultaneous interval −0.01003 to −0.00112), while the difference from the original is −0.00066 (−0.00183 to +0.00051). Putting more market weight on games with uncertain pregame projections scored 0.22667, worse by 0.01144 (+0.00478 to +0.01810). With calibration learned from earlier forecasts, margin thresholds scored 0.21218 and the original scored 0.21282. These are exploratory comparisons on the same 1,794 games.

On 108 later TRAIN games with forecasts from earlier seasons, the teacher had marked 42.6% of Qwen’s top three passages per game, versus 21.3% with shuffled supervision. Position alone gave 47.5%. Combining MPNet, position and language features gave 48.5%. The teacher tended to mark factors that surprised a pregame estimator. Predicting selections is a separate objective from improving a forecast.

In a capped training run, the median ratio of writing to forecast gradient norms on the shared matrices was 59.7 over 110 updates with both labels. The gradients opposed each other 40% of the time. Following [gradient surgery](https://papers.neurips.cc/paper_files/paper/2020/file/3fe78a8acf5fda99de95303940a2420c-Paper.pdf), cap the writing update at the forecast norm and remove the opposing component from the writing update only. The matched DEV difference versus ordinary joint training was −0.00605 (simultaneous interval −0.01328 to +0.00119 over 12 comparisons). The same change increased held-out guided writing loss by 0.0373 nats per token. The evidence favors keeping a separate forecast-only control.

**Adding a player-news channel.** Compare a learned gate with a fixed blend and a [local pooling](https://onlinelibrary.wiley.com/doi/full/10.1002/for.3030) variant. Use the lineup forecast, the lineup refit with player news and the compact Qwen forecast trained to write the guided column. The gate sees only pregame features, including report coverage and the size of the change to the rotation. Learn weights on 9,519 earlier forecasts. The local version combines the error covariance of the 512 closest earlier games with the full TRAIN estimate. At the first three-scout checkpoint, the network scores 0.20529 on DEV versus 0.20471 with fixed weights and 0.20394 without Qwen. Its mean Qwen weight is 39.2% on DEV and 13.8% where three scouts reported. Keep the stronger lineup benchmark.

**Preserving calibration in the combination.** At the same checkpoint a separate network combines the original lineup model, a second lineup model with player news, the guided compact Qwen and a phrase model. The inputs include disagreement, source types and the size of player updates. Train five seeds on 9,519 earlier forecasts. Removing the mean and linear trend in the network’s change to the lineup forecast on TRAIN improves DEV Brier from 0.21029 to 0.20712. The same constraints with fixed weights give 0.20462. The constrained network gives Qwen a mean weight of 33.1% before that final adjustment, ranging from 0.9% at the tenth percentile to 80.2% at the ninetieth.

Use the 5,829 held-out forecasts from 2018–22 to estimate how much of the network’s change from the player-news model to keep. The estimate is 42.5%. This gives 0.20456 on DEV versus 0.20398 for the player-news model alone (difference +0.00058, simultaneous interval −0.00087 to +0.00203 over 46 comparisons). On the 60 games with three reports, it gives 0.19134 versus 0.19279 for the original lineups. The subset does not establish a general improvement.

**How much is calibration worth?** Following [Jajal et al.](https://arxiv.org/pdf/2607.09921#page=5), separate calibration from ranking. Compare the original forecast, logistic recalibration, [monotone beta calibration](https://proceedings.mlr.press/v54/kull17a) and isotonic regression. Choose using 4,599 earlier TRAIN predictions from 2019–22. Each candidate uses only preceding seasons. Refit the mapping on 9,519 earlier predictions for each base model and 5,829 for the combination. Use the moneyline only for evaluation. Keep the [within-bin component](https://empslocal.ex.ac.uk/people/staff/dbs202/publications/2008/stephenson-brier.pdf) when verifying the ten-bin Brier decomposition.

Across 1,789 quoted DEV games, the selected beta mapping moves the article Qwen4 score from 0.21530 to 0.21294. The difference of −0.00236 has a simultaneous date interval of −0.00567 to +0.00095 across 35 comparisons. The ten-bin calibration term drops from 0.00393 to 0.00094. AUC stays at 0.7152, versus 0.7420 for player news and 0.7501 for the moneyline. Changing the probability scale cannot repair this ranking gap. On the first 95 DEV games with reports, the selected logistic mapping moves guided compact Qwen from 0.18943 to 0.18937. The combination keeps its original probabilities at 0.17920.

**Does the wording of the question matter?** Before fitting any adapters, reversing the order of the letters H and A changes the compact model’s preferred team on 87% of the 162 TRAIN games. Averaging the two orders picks Home in every game. Spelling out the teams reduces the changes to 0.6% but still picks Home every time. Ask with letters, whole words, the digits 1 and 2, and yes or no. Exchange both the order of the choices and the meaning of each digit. This follows work on [option order sensitivity](https://arxiv.org/abs/2309.03882).

On the first 60 DEV games with all reports, the guided writer changes its pick 80% of the time across letter orders. Practicing the answer after the teacher column during training drives this to zero, yet the paired decision still always favors Home. For this adapter, asking the letter question directly gives 0.29280 versus 0.20140 for the independent probability head. These are answers before the model drafts its own column. A stable answer can be consistently biased.

Practicing all 12 question wordings after the guided column reduces the fraction of games favoring Home with whole-word answers to 60%. The letter answers still pick Home every time. Averaging the four question types gives 0.22075 versus 0.20534 for that adapter’s forecast head.

Ask for a probability beginning with `0.` and use the predicted distribution over tenths digits with each decile represented by its midpoint. Compare the answer for Home with one minus the answer for Away. Practicing after the guided column reduces the mean gap from 19.2 percentage points to 3.0. Every paired mean then falls between 45% and 55%. Its standard deviation is 1.2 percentage points versus 21.2 for the forecast head. Brier worsens to 0.24277 versus 0.20505 for that head.

**Writing practice.** Freeze the compact joint adapter and probability head. Add rank-eight adapters in the preceding four blocks. One additional pass on every earlier guided column reduces next-token loss from 2.383 to 2.360 nats on 108 held-out TRAIN games (change −0.0229, simultaneous 95% date interval −0.0324 to −0.0134 over 30 contrasts). The corresponding change in forecast Brier on 60 DEV games is −0.00056 (−0.00112 to +0.00001 over three contrasts). The forecast is made before drafting. The writing loss samples 128 evenly spaced positions per column given the true preceding words. Neither metric establishes the quality of a freely generated report.

Two passes with a fourfold learning rate give 0.20887 on the same 60 games. An additional penalty for copying reduces the probability assigned to a source continuation where the teacher diverges from 20.5% to 19.0%. It gives 0.20941. Improving a writing metric alone is insufficient reason to change the forecaster.

**Repeating three observations.** Test [sensitivity to position in long contexts](https://aclanthology.org/2024.tacl-1.9/) by repeating one paragraph from each of the three reports before asking for a prediction. The original input stays complete. On 108 unseen TRAIN games, a classifier trained on past teacher selections picks a marked passage 47.5% of the time, compared with 46.0% from paragraph position and 17.9% at random. Actual selections stay out of every evaluation prompt.

Use the same two answer orders for letters and whole words. Fit a correction to the forecast head from older answers. On the same 60 DEV games, the guided adapter gives 0.21113 with no excerpts, 0.21323 with the predicted highlights, 0.20880 with position alone and 0.21033 with random excerpts. The difference between repeating the predicted highlights and asking directly is +0.00209 (simultaneous interval +0.00014 to +0.00405 over 39 comparisons). The highlights and position controls use a median of 462 and 481 tokens respectively. The random control uses 364. A longer prompt alone cannot explain which observation matters.

**What each scout says about the two teams.** Use [natural language inference](https://aclanthology.org/D19-1404/) to test paired claims about shooting, ball security, offensive rebounds, free throws, health and overall advantage. Switch the team labels and require the inferred advantage to reverse. A local DeBERTa reader got the direction right on 22 of 24 invented basketball examples for the specific claim. This is a wiring check. On 3,894 real paragraphs, the result also depends on which scout wrote each one.

On the first 60 DEV games, adding the six directional signals to lineups gives 0.19221. Keeping all three scouts separate gives 0.18892. Applied to a lineup model with player news, it gives 0.18809 versus 0.19206 for player news alone (simultaneous interval for the change −0.01775 to +0.00980 across 34 comparisons). The same adjustment lost 0.00443 on 54 earlier TRAIN games. On the 162 teacher pairs, differences in how the guided and blind columns aligned with actual box-score factors also spanned zero.

Dropping the home, away or matchup scout one at a time yields 0.18634, 0.19383 and 0.18823 respectively. Randomly assigning the three roles within each game gives 0.19080. None of the differences from using all three roles separately clears the interval adjusted over 15 comparisons. The original 162 TRAIN games define a fixed correction for checking later reports.

**Removing the selected passages.** Adapt the [ERASER evidence tests](https://aclanthology.org/2020.acl-main.408/) to Brier loss. Hold the claim reader and the correction above fixed. On those 60 games the predicted selections contain 21% of the tokens. Keeping only the three selections gives 0.19569 and removing them gives 0.18590. Removing a different passage of the nearest length from each scout gives 0.19044. The latter two changes differ by −0.00454 (simultaneous interval −0.01787 to +0.00879 across 31 contrasts). The ranker can anticipate some teacher choices. It has yet to identify indispensable evidence.

**PDF availability.** In the 246 eligible DEV packets, the moneyline scores 0.18595 on 156 games with screened team PDF prose versus 0.20059 on 90 without. Lineups also score better on the first subset, 0.18547 versus 0.19986. The 156 include 35 Cleveland games. Recomputing the MPNet adjustment’s difference from the moneyline after excluding each team in turn gives a range of −0.00420 to +0.00179.

On the first 60 games with completed scouts, the context gate’s change from lineups was −0.00012 with PDF prose and −0.00293 without. The difference between those changes was +0.00281 (simultaneous date interval −0.00662 to +0.01225 over 35 comparisons).

On all 156 DEV games with PDF prose, compact Qwen reading full inputs scores 0.19429. Deleting only the PDF passages at inference gives 0.19339 and changes the favorite once. The full reading minus deletion is +0.00090 (simultaneous interval −0.00066 to +0.00246 over ten contrasts). Also removing the PDF passages from the 437 affected training inputs and fitting again gives 0.19330. This tests the direct reader. The scouts' use of PDF prose is a different question.

**Holding the writer fixed.** Swap only what the fitted writer reads, using each input’s own prompt. On the first 60 DEV games, guided compact Qwen scores 0.20549 with Claude’s three reports, 0.20176 with all screened sources and 0.19946 with the usual article input. Replacing the full sources with the reports changes probabilities by 1.64 percentage points on average in absolute value and switches the favorite twice. The Brier difference is +0.00373 (simultaneous date interval −0.00278 to +0.01024 over 15 comparisons). The blind writer shows a similar difference of +0.00397. With only 108 earlier forecasts of report games, neither teacher has a clear advantage.

**Can a network recognize a useful rewrite?** Fit a separate four-unit network to decide what fraction of the same writer’s change to add to the lineup forecast. Give it only pregame cues, including the amount of disagreement, the source types and how often numbers appear in a report without appearing in that agent’s prompt. This follows the question of [when to defer to an expert](https://proceedings.mlr.press/v206/verma23a.html). Here the loss is ordinary Brier and the weight is continuous.

Across five seeds, this gate kept a mean 41.8% of the change on the first 60 DEV games. It moved the lineup forecast by 0.69 percentage points on average. Brier rose from 0.19279 to 0.19559 (difference +0.00280, simultaneous interval −0.00068 to +0.00627 over 44 comparisons). The constant fraction learned on the 108 earlier games was zero. The fitted gate also lost to the unadjusted lineup in a check using 54 older report games to predict the next 54.

**Locked replication.** Keep the first 162 training pairs, two compact adapters, normalizations and five networks fixed in the private archive (`frozen-editor.npz`, SHA-256 `70ef5e4e16faf42a07f53f1651aba92cb977fb3b4ea3294ef77387a28e51921d`). Report additional DEV games separately from the first 60. Compare the positive adjustment and its sign reversal against both lineups and moneylines, and the guided writer reading three reports against its own source reading and the blind writer. Use simultaneous intervals for these six contrasts. These are new reports for historical DEV games already scored elsewhere. The separate growing-cohort experiment refits using all available TRAIN writing.

**Does the gate assign weight to the right games?** Keep the forecast pair fixed and exchange the learned weights among games in the same season, report group and lineup probability band. Use five bands of width 0.20. Compute expected squared loss exactly from each group’s first two weight moments. This diagnostic preserves the amount and variation of trust. It changes which forecast gets it.

On the initial 60 report games the gate gives 0.19187 versus 0.19390 under reassignment. Only 52 of 20,000 random reassignments match or improve on the original. This is exploratory. The same advantage is absent across 1,794 DEV games (0.20504 versus 0.20502). Even on those 60 games, the change versus a fixed weight fitted on earlier forecasts is uncertain (−0.00345 with simultaneous interval −0.00820 to +0.00130 over 14 contrasts).

Before scoring any later reports, save the original five fitted networks, input scaling and base predictions (`frozen-trust.npz`, SHA-256 `7cf97a10412bd3b7c4c67dabb7ce3fcf6e6dbba0da5b096864a02a68f0abd51d`). Replay all 1,794 original weights and predictions. In the new group, keep the writer and gate fixed and apply the same reassignment rule within that group. Report Brier against lineups, the market, the raw writer, the fixed TRAIN weight and the original 60-game mean weight. Treat this as a replication within historical DEV.

### Checking what the scouts contribute

The next checkpoint covers 253 TRAIN games and 95 DEV games, with three completed Claude reports per game. Only TRAIN supplies the 253 pairs of guided and blind columns. Replaying the requests confirmed that the original prompts and results matched. The 95 DEV games span 75 dates and 28 teams. On the added 35 games, the lineup model scores 0.15691 and the market 0.15581. Both are substantially lower than on the first 60. Compare methods on the same games before interpreting a change across checkpoints.

**The original combination advantage did not repeat.** Keep the 162 original teacher pairs and the two networks fixed. On the 35 additional games the network that blends the two forecasts gave Qwen 24.7% weight on average. The network that applies only the change from rewriting the packet gave that change 37.3% weight. The first table compares these two choices before any refit.

| Frozen forecast or benchmark | Original 60 | Additional 35 | All 95 |
| --- | ---: | ---: | ---: |
| Moneyline | 0.18204 | 0.15581 | 0.17237 |
| Lineup model | 0.19279 | 0.15691 | 0.17957 |
| Compact Qwen with blind writing | 0.20520 | 0.16175 | 0.18919 |
| Compact Qwen with guided writing | 0.20549 | 0.16112 | 0.18914 |
| Apply the change from rewriting | 0.19559 | 0.15682 | 0.18131 |
| Fixed blend fitted on earlier games | 0.19532 | 0.15717 | 0.18126 |
| Blend using game context | 0.19187 | 0.15818 | 0.17946 |

Among the additional games, 19,170 of 20,000 within-group reassignments matched or improved the context network’s score. Its difference from lineups was +0.00128 (simultaneous interval −0.00251 to +0.00507 across five comparisons). Among all 95 games the difference was −0.00011 (−0.00259 to +0.00237). For the guided writer versus the blind writer the difference was −0.00005 (−0.00053 to +0.00043 across six comparisons). Keep the original models fixed as more reports arrive.

With the same phrase reader and lineup model, using Claude’s three reports instead of the supplied source packet changes Brier from 0.18030 to 0.17939 on the 95 games. The preview alone gives 0.17893, lineups 0.17957 and the moneyline 0.17237. The reports’ difference from the raw packet is −0.00091 (simultaneous 95% date interval −0.00250 to +0.00068 across nine comparisons). On the 253 earlier games it is +0.00018. Of these 95 DEV games, 65 have screened PDF prose. The lineup forecast already scores 0.16644 there versus 0.20801 for the remaining 30.

**Does a highlight identify the right side?** Following the distinction between [matching an explanation and improving the prediction](https://aclanthology.org/2022.findings-acl.86/), measure those tasks separately. On 168 TRAIN games held out by season, the three picks from a model using scout role, position and length matched the teacher 49.6% of the time. Adding words and embeddings gave 49.0%. Random selection would give 20.6%.

**Check the teacher using the blinded judgments.** In 216 TRAIN paragraphs from separate games, the postmortem highlighted 48. Codex judged 30 of these and 95 of the remaining 168 to favor a particular side on the requested skill. Among those clear readings the named side led the corresponding box statistic in 14 of 30 highlighted cases and 47 of 95 others. It exceeded the earlier-season estimate of the relative skill in 13 of 30 versus 43 of 95. The teacher chose whole paragraphs. It could have highlighted a passage for a different observation than the one sampled here.

For a separate check, Codex read 72 TRAIN paragraphs without the postmortem marks or the game results. Draw six per scout per topic, each from a different game. Use the same topic expressions as the claim reader. The questions concern shot efficiency, ball security, offensive rebounds and drawing free throws. Codex identified an advantage for one side in 43, mixed evidence in three and no clear claim in 26. Treat this as a single model’s interpretation of the prose. The private sample page lets the reader judge each passage before revealing the comparison.

DeBERTa agreed with the reference side in 31 of the 43 clear cases (15 of 21 home, 16 of 22 away). Untuned Qwen2.5-0.5B agreed in 17 and Qwen4 in 15, using single-letter answers. Each reader saw the paragraph again with Home and Away exchanged. This measures agreement with one reader, independent of who won.

**Changing the answer format.** Ask Qwen4 for a letter, a word or a digit. Reverse the meaning of the digits for a control and try five invented examples before the word question. Include the possibility of bold formatting. On the 144 original and reversed passes through the 72 examples, Qwen4 preferred Away 118 times with letters and Home 109 times with words. Word answers got all 16 simple controls right but agreed with the reference on just 13 of the 43 clear scout passages. The highest agreement among 15 combinations was 23 of 43. This is a prompt diagnostic on the same passages. The original runs read each question individually and the format study grouped them in batches. With three-bit weights, even the letter count changed from 15 to 16.

**Checking the Qwen4 cache.** Batching short continuations can change which attention and projection routines MLX uses. In the writing study, keep the same sparse attention calculation for each continuation and pad the two small recurrent projections independently. For shorter branches, pad after the last answer or replicate a row temporarily. Before training, compare intermediate states with separate full readings on three TRAIN examples. Check both target columns and the unmarked pregame input. The maximum observed relative error for the checked states was zero. In a separate five-draw replay, the largest difference in the Home versus Away logit gap was 0.00035. Neither check verifies every input length.

On the 253 TRAIN games, compare marked and unmarked passages from the same scout discussing the same factor in the same game. There were 967 such comparisons in 252 games. Giving each game equal weight, DeBERTa's inferred side matched the realized factor 52.3% of the time for marked passages versus 50.2% for unmarked ones (difference +2.1 percentage points, simultaneous interval −2.6 to +6.9). On the 95 DEV games, a forecast correction using predicted teacher marks scores 0.17770 versus 0.17773 using position and length, 0.17892 using all claims separately by role, and 0.17237 for the market. The change compared with the position model is −0.00003 (−0.00098 to +0.00092 across 22 comparisons).

**Refit on all 253 teacher pairs.** Keep the 95 DEV games fixed. With the same final-block architecture, compact Qwen scores 0.18577 on the full source packets, 0.18538 on the scout reports, 0.19092 when also learning the blind column and 0.18943 with postmortem guidance. The guided forecast differs from blind by −0.00149 (paired date interval −0.00298 to +0.00016) and from the forecast-only model by +0.00405 (−0.00218 to +0.00981). This is distinct from replaying the original weights on the same games.

**Keep the fitted writer fixed and change what it reads.** The compact guided writer scored 0.18943 on the three reports, 0.18742 with all source material and 0.18513 on the usual preview together with the game measurements. The change from the preview to the reports was +0.00430 (simultaneous date interval −0.00150 to +0.01010 across 15 comparisons). On the 168 TRAIN games with earlier adapters the corresponding change was +0.00030 (−0.00283 to +0.00343). This holds the weights constant, while the input format varies by source.

Give six times the usual weight to tokens in the target column found only in the teacher’s selected passages among that game’s three reports. Compare a random permutation of these token weights within each column. The emphasis improved word prediction slightly. On 95 DEV games it gave 0.19043 versus 0.19018 under permutation. The difference was +0.00026 (simultaneous interval −0.00086 to +0.00137 over 22 comparisons).

**A separate network that chooses how much to trust the text.** Adapt [learning to defer](https://proceedings.mlr.press/v235/mao24d.html) to six choices of text weight from zero to one. Train on the Brier gains of these choices on 9,519 out-of-season TRAIN predictions. Average the decisions of five networks. They have access to the forecasts, their disagreement, source coverage, player news and agreement among the scouts, with no market prices.

On the 95 DEV games with reports, the network gives the guided model 49.9% weight on average. It gives it no weight on eight games and more than half the weight on 31. Its score of 0.17992 compares with 0.18137 for a constant weight learned on earlier forecasts, 0.17957 for lineups and 0.17237 for the market. The differences from the fixed blend and lineups are −0.00144 (simultaneous interval −0.00630 to +0.00341 across 21 comparisons) and +0.00035 (−0.00747 to +0.00818). The score across all 1,794 DEV games was 0.20531 versus 0.20411 for lineups.

**Starting the writer closer to the numerical prior.** Fit a logistic forecast to the 14 pregame measurements on each training split and scale the Qwen contribution by 0.12. On 95 DEV games the learned switch between lineups and that guided writer scores 0.17904. Shuffling its evidence within each season and report group scores 0.17831. Across all 1,794 DEV games it scores 0.20643 versus 0.20411 for lineups. The simpler combination selected on earlier seasons scores 0.20571 (difference from lineups +0.00160, simultaneous interval +0.00030 to +0.00290 across 16 comparisons).

**How much does the set of games matter?** In the 95 DEV games the 28 represented teams each appeared at most 15 times. Blend compact Qwen with lineups using the original continuous network after refitting on the 253 TRAIN pairs. It scores 0.17920 versus 0.17957 for lineups, 0.18137 with a fixed mixture and 0.17237 for the market. The difference from lineups is −0.00037 (simultaneous date interval −0.00397 to +0.00322 over 15 comparisons). Giving each team equal weight yields −0.00039. Omitting each team’s games in turn, without refitting, gives differences ranging from −0.00078 to +0.00047.

When neither team has PDF prose in the packet, the difference from lineups is −0.00232 over 30 games. With one PDF it is +0.00094 over 48 games and with both it is −0.00065 over 17. In those 17 games even the market score is unusually low (0.07894). Compare methods on identical games within tiers. The absolute scores across tiers conflate the usefulness of the material with how predictable the games were. The guided column beats blind writing by 0.00238 on the 65 games with PDF prose from at least one team, with a simultaneous difference interval of −0.00496 to +0.00020.

**Ask which team benefits before adding the numerical card.** Ask separately about shooting, ball security, offensive rebounding, free throws, availability and the winner. For every topic compare the yes and no logits when asking first about Home, then about Away. The compact guided model gave the same most likely answer in both directions 95.4% of the time. Its five paired estimates matched the direction of their pregame numerical proxies 50.4% of the time, averaging both sides equally. Updating lineups with the five answers gives 0.17973 versus 0.17966 with the winner question alone. Letting a network use disagreement across the answers when blending forecasts gives 0.18379. The same network with only forecast confidence and disagreement gives 0.18268.

**Can we teach Qwen to take a side?** Adapt [consistency training for comparison questions](https://aclanthology.org/2020.acl-main.499/). Start with the rank-eight writing adapter trained on every TRAIN game and 253 guided columns. Tune the same last block for two more passes on the games with three scouts. Each pair asks the same question from the two teams’ perspectives before the numerical card. Fit a signed Yes/No logit difference to the winner and to each of the four realized factor directions. Penalize the average of opposite logits. Use 5% and 95% targets, with ties at 50%. A second version upweights topics that the postmortem highlighted. A control moves those weights to other questions in the same game.

On 168 TRAIN games scored with earlier fits, compact Qwen's average balanced accuracy over the four factors rose from 52.5% to 53.5%. Factor Brier moved from 0.24891 to 0.24896. Weighting teacher topics scored 0.24886 versus 0.24898 with reassigned weights (difference −0.00012, simultaneous interval −0.00064 to +0.00039). On 95 DEV games the proportion of identical answers to opposite questions fell from 94.7% to 80.0%. Updating lineups with the four answers gave 0.17973 versus 0.17976 with the original answers and 0.17932 after shuffling the labels. A gate that also sees consistency scored 0.18656 versus 0.18171 with forecast confidence and disagreement alone.

**Can the hidden states tell us more?** Following work on [paired prompts](https://arxiv.org/abs/2212.03827) and [linear probes](https://arxiv.org/abs/2310.06824), compare the difference and the mean of the two question states before the last block. Fit a linear model of what the four skills should look like on every earlier TRAIN game with a complete box score (13,197 for the final fit). On games with scouts, learn to predict departures from those expectations. Check the calculation against direct ridge regression on TRAIN.

For compact Qwen, four-factor Brier across 168 earlier games was 0.23373 from statistics, 0.23970 adding the opposing question differences and 0.24490 adding their means. On 95 DEV games, the difference vectors recovered 52.5% of pregame skill directions (balanced), versus 54.0% using the means. Updating player news with the differences gave 0.18030, using their means gave 0.17787 and rotating the questions within games gave 0.17862. No DEV box scores enter this comparison.

With the full paragraph in a single window, the [larger DeBERTa reader](https://huggingface.co/MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli) agreed in 33 of 43. Compared with the original short-window reader, it gained seven and lost five (two-sided matched test p = 0.77). Giving the smaller DeBERTa the entire paragraph in one window gave 28 of 43. All 16 simple controls had the expected sign for the large reader.

**Repeat the reading check.** Draw another 144 TRAIN paragraphs from 144 different games, 12 for each combination of scout and topic. Hide the source role, outcomes, highlights and model answers. Use the original rubric and keep those decisions fixed. This time 32 paragraphs lacked either team label, compared with zero in the original sample. Of 82 clear readings, the small DeBERTa agreed on 52 (63%, exact binomial interval 52% to 74%), including 16 of 19 for rebounds and 12 of 24 for shooting. Compact Qwen agreed in 37. Each tied on three. This checks the interpretation of the claim. It does not check the factual accuracy of the report.

**How well does the larger reader transfer?** On those same 82 clear passages, the larger DeBERTa reader using complete paragraphs agreed on 65 (79%, exact interval 69% to 87%). It gained 19 and lost six against the small short-window reader (two-sided paired test p = 0.015 before correction for comparisons). It agreed on 19 of 24 shooting passages, 10 of 16 on ball security, 18 of 19 on offensive rebounds and 18 of 23 on free throws. These are judgments of the prose. The outcome forecasts require a separate check.

**Repeat the same comparison at a different reading length.** DeBERTa small with one window per paragraph agreed with Codex on 49 of 82 clear cases in the second audit, gaining three and losing six relative to the shorter windows (paired test p = 0.51). The direct forecast using all four skills scored 0.17668 on the 95 DEV games versus 0.17770 for the short windows. The change is −0.00102 (simultaneous interval −0.00955 to +0.00751 over 17 comparisons). On the 84 comparable earlier TRAIN games the respective scores were 0.24305 and 0.24624, both above 0.24232 for player news alone.

**Can we retain just the relevant sentences?** Adapt work on [omitted and conflicting evidence](https://aclanthology.org/2020.findings-emnlp.149/) and [sentence relevance](https://aclanthology.org/2026.lrec-1.638/) to team scouting. Keep the sentences that mention the skill, carrying forward the nearest preceding team reference if necessary. In 9,329 of 9,837 paragraph and topic pairs, this left material to remove. For the remaining 508 use the complete paragraph in both conditions.

On the second audit the shorter extract identified the side in 45 of 82 clear cases, leaving 13 ties. Reading the remaining sentences instead gave 27 of 82 with 33 ties. Short windows over the original text gave 52 of 82 with three ties. Across the 95 DEV games Brier was 0.18240 for the extracts, 0.18513 for the remaining sentences and 0.17770 for the original windows. For the extracts versus the original windows the difference was +0.00470 (simultaneous date interval −0.00515 to +0.01455). The extracts lost information about the side, and there is no clear gain in forecasting.

**Can the reader recognize a reliable observation?** Test [selective prediction](https://aclanthology.org/2020.acl-main.503/). Set the threshold at the median strength of a reading in the two earliest TRAIN seasons with reports. On the 144-paragraph audit, 56 of the 71 stronger readings had a clear side, compared with 26 of the 73 weaker readings. Among those clear cases the reader identified the correct side in 36 of 56 versus 16 of 26. The score’s ability to separate clear from unclear cases was much stronger than its ability to separate correct from incorrect team assignments (AUC 0.804 versus 0.569). These are comparisons against one blinded reader.

Set the weaker readings to zero and refit on earlier games. On 95 DEV games Brier moves from 0.17770 to 0.17773. Requiring agreement under both team namings and with a second reading of the whole paragraph retains 1,496 of 2,695 topic readings and gives 0.17855. Random retention gives 0.17872. The difference from random is −0.00017 (simultaneous date interval −0.00484 to +0.00450 over 18 comparisons).

**Can a few examples teach the reader which team benefits?** Treat a paragraph’s judged direction as +1 for Home, −1 for Away and zero for mixed or unresolved. Fit a ridge regression on the difference between the two team readings of MPNet and on DeBERTa’s support for each side. Average the two similarity scores. Half the weight is shared across skills and half is specific to the skill. The direction reverses if the team labels switch. No game outcomes enter this part of training.

Trained on the first 72 judgments, the combined reader agreed with Codex on 48 of the 82 clear cases in the second audit, compared with 52 for DeBERTa alone. That is four gains and eight losses, with paired p = 0.39. For forecasting, use all 216 TRAIN judgments, excluding each training game’s entire season when reading its reports. Learn an adjustment to player news from the resulting readings. The 84 earlier games used 140 annotations and 169 games with scouts. DEV used 216 annotations and 253 games with scouts.

The combined reader scored 0.24037 on the 84 earlier games versus 0.24232 for player news. On the first 95 DEV games it scored **0.17313**, compared with 0.17944 for player news and 0.17237 for the market. The differences were −0.00631 and +0.00076. Simultaneous date intervals over 14 comparisons were −0.01616 to +0.00355 and −0.01742 to +0.01893.

The first shuffled control scored 0.16965. Repeat 1,000 times with judgments reassigned within topic and another 1,000 keeping the season and scout fixed as well. Each trial still has the real reports and a second model fitted on actual wins. In the first set, 49 trials matched or beat 0.17313 and 32 matched or beat the market. In the second, the counts were 79 and 49. These frequencies describe two controls for one experiment. They do not account for selecting this reader after many DEV comparisons. Freeze its 216 annotations, 253 training games and fitted adjustment for the next report deliveries.

**Does the report belong to this matchup?** Hold the readers and the player forecast fixed. Reassign each text adjustment on the log-odds scale. Group games by season and by whether the prompts contained prose from zero, one or two team PDFs. Sort each group by its player forecast and divide it into blocks of four to seven games where possible. The assignments use only pregame variables. Compute the exact mean loss over permutations within each block, including assignments that leave a game unchanged. Also draw 20,000 permutations for a rank comparison.

Across the first 95 DEV games the combined reader scored 0.17313 with the original reports and 0.17852 on average after reassignment. Of the random assignments, 702 matched or beat the original. On the 84 out-of-season TRAIN games the scores were 0.24037 and 0.24152, and 7,457 assignments matched or beat the original. On DEV the difference of −0.00539 has a simultaneous 95% date interval of −0.01250 to +0.00172 across six contrasts, conditional on those blocks. Reassignment and date resampling answer different questions. These are exploratory comparisons because this reader was selected after inspecting the initial games.

| Teams with PDF prose in the prompt | First DEV games | Player news | Combined reader | Moneyline |
| --- | ---: | ---: | ---: | ---: |
| Neither | 30 | 0.20837 | 0.20621 | 0.19855 |
| One | 48 | 0.19113 | 0.18183 | 0.18910 |
| Both | 17 | 0.09537 | 0.09019 | 0.07894 |

The lowest score relative to the market comes from the one-PDF group. Every interval for the change from player news includes zero. Across the 28 leave-one-team-out rescoring checks on these 95 games, the difference from player news ranges from −0.00954 to −0.00264. The prompts contained material from both PDFs in 17 games. Metadata listed two available PDFs for 23 games. Use the material the scouts actually received for this analysis.

**When a paragraph doesn’t name the team.** Of the 9,837 topic readings, 1,935 lacked a team label, so exchanging Home and Away produced identical inputs. In 1,901 cases a team scout supplied the paragraph. Adding a heading naming that team led the small DeBERTa to favor it 1,706 times. Asking whether the named team is good or bad at the skill reduced the count to 1,257. Subtract the average difference for four [content-free prompts](https://proceedings.mlr.press/v139/zhao21c.html) and it falls to 1,141.

The second reading contains 32 such paragraphs. Revealing the scout’s assignment gave Codex a clear interpretation for 24. The heading alone agreed on 13, the opposing questions agreed on 17 and subtracting the offset gave 16. With each forecast adjustment retrained on earlier games, DEV Brier was 0.17770 using the four original topics, 0.17961 with headings, 0.18138 with opposing questions and 0.18119 after offset removal. Shuffling the adjusted values within scout role, topic and season and averaging 12 predictions gave 0.17798. The change from the original to the adjusted reader was +0.00349 (simultaneous interval −0.00548 to +0.01246 over 22 comparisons).

**Freeze the four-topic reader.** On the first 95 DEV games, the four-topic adjustment moved the player-news forecast from 0.17944 to 0.17770. Replacing shooting readings by their earlier TRAIN means yielded 0.17520. That omission was identified after seeing DEV and its difference from the full reader spans zero. Keep the 253 TRAIN games, their original reports and the adjustment fixed before generating more reports. On the next deliveries compare the frozen four-topic adjustment with the player-news forecast and the moneyline. Track all four topic omissions as exploratory controls. The games were already part of DEV for other models.

**How much can a single paragraph matter?** Hold the four-topic adjustment fixed. Remove each of the 1,674 paragraphs from the first 95 DEV games separately, updating only the affected scout’s readings. In 41 games at least one omission changed which team the text adjustment favored. The median largest change per game was 2.22 percentage points and the maximum was 8.61. Six games had a change of at least five points. The private audit shows the original reports, changes with each paragraph removed and the forecast before reading the scouts. No DEV outcomes appear there.

Averaging all single removals scored 0.17785 versus 0.17770 for the full reports. Removing the most influential paragraph scored 0.17940. Keeping only the change common to all removals scored 0.18004. An ensemble of five small networks learned how much of the adjustment to retain using 168 earlier forecasts, disagreement and sensitivity to removing paragraphs. It kept 52.3% on average and scored 0.18140 versus 0.18075 without the sensitivity indicators. Shuffling those indicators within TRAIN seasons scored 0.17759.

**When the forecast moves against a claim.** Eight of the 12 coefficients on scout and topic combinations were negative. For example, a paragraph favoring the road team on offensive rebounds could raise the home forecast. With 253 TRAIN games over 198 dates, the weight on the away scout’s rebounding favorability was negative in 941 of 1,000 date resamples. These coefficients describe adjustments to a preexisting forecast. They cannot tell us whether a basketball skill itself is harmful.

Require a stronger reading for Home to have a nonnegative effect on the forecast, holding the other readings fixed. This reverses the direction of the overall adjustment in 26 of the first 95 games. The score was 0.17893 versus 0.17770 without the restriction (difference +0.00123, simultaneous interval −0.00715 to +0.00961 across 15 comparisons). Requiring the opposite sign gave 0.17849. Removing the component predictable from statistics and the starting forecast gave 0.17701 before enforcing positive weights, 0.17886 afterwards. The small differences give little support for interpreting model accuracy as evidence of correct basketball reasoning.

**From a basketball observation to a game forecast.** Across the 348 games, the same 5,352 paragraphs triggered 9,837 shooting, turnover, rebounding and foul questions. Estimate the four team differences from pregame statistics, then ask whether the scouts can anticipate departures from that baseline. Fit one nonnegative coefficient per scout and reader on earlier seasons. Convert those predicted differences into adjustments to the lineup forecast with player news using all earlier games with out-of-season forecasts and complete box scores.

On 84 earlier TRAIN games, combining the small DeBERTa and compact Qwen reduces mean squared error for standardized factor surprises from 0.81325 to 0.81287 (change −0.00038, simultaneous 95% date interval −0.00940 to +0.00864). On the 95 DEV games the updated win forecast scores 0.18442, compared with 0.17944 for player news alone. Reversing the update gives 0.17533. The difference between the original and reversed updates is +0.00909 (−0.00105 to +0.01922 across 17 comparisons). Correcting the win forecast directly with the small DeBERTa gives 0.17770, behind the moneyline at 0.17237.

**Training the combination network on margins.** Adapt [ensemble model output statistics](https://sites.stat.washington.edu/raftery/Research/PDF/gneiting2005.pdf). Map both forecasts onto a normal scale. Learn a mixture, a calibration adjustment and an estimate of uncertainty. Fit the continuous ranked probability score on 9,510 TRAIN margins standardized to 48 minutes. For nine additional games with missing margins, train on the winner. Compare fitting the entire network on winners alone.

The five-network average with guided compact Qwen scores 0.21705 on 5,829 earlier games versus 0.21809 for lineups. On DEV it scores 0.20527 versus 0.20411 for lineups. On the 95 games with scouts, it scores 0.18413. Keep its calibration and replace each network’s game-specific weight with its TRAIN mean to get 0.18344 (difference +0.00069, simultaneous interval −0.00203 to +0.00341 over 13 comparisons). The same comparison on all DEV games with the Qwen4 preview model gives 0.20530 versus 0.20511.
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
