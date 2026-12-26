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

**After inspecting DEV.** Discounting shooting variation in earlier games and fitting nonnegative scout weights on 646 TRAIN triples gave 0.19852 against the market’s 0.19915 on 374 games with reports. On the 128 additional priced games, the corresponding scores were 0.22277 and 0.21422. In 88 of 1,000 matched shuffles the reassigned reports did at least as well. This comparison needs independent validation.

**Three scouts on every eligible DEV game.** The original 246 games and 129 additional games cover all 375 games with both teams’ documents in this snapshot. Keep one game without a price for the lineup comparison. The reader scores which team has the edge in shooting, ball security, offensive rebounding and foul pressure. Freeze its twelve coefficients from 646 TRAIN games before collecting the additional reports.

| DEV group | Games | Lineups | Lineups with scouts | Moneyline |
| --- | ---: | ---: | ---: | ---: |
| Original | 246 | 0.19057 | 0.18780 | 0.19131 |
| Additional | 129 | 0.22416 | 0.22873 | — |
| Additional priced | 128 | 0.22482 | 0.22891 | 0.21422 |
| All priced with reports | 374 | 0.20229 | 0.20187 | 0.19915 |

Adding scouts on the 129 games changed Brier by +0.00458 relative to lineups (simultaneous 95% interval -0.00534 to +0.01449). The difference against the moneyline on the 128 eligible games was +0.01469 (+0.00062 to +0.02877). With nonnegative weights the combined score is 0.20130 on the 374 priced games. Neither version beat the market on this expanded sample. The unconstrained procedure had lost to lineups on the 247 earlier 2022–23 TRAIN games (0.22217 versus 0.21405). The text was new. The game outcomes had already appeared in aggregate DEV comparisons.

**Independent forecasts.** Train the statistical network and each writer separately. Train the combination on predictions made out of season. The twelve-coefficient reading above is a direct correction to lineups, separate from both Qwen and the learned combination. Use the corresponding comparisons below to evaluate those models.

**Postmortem training.** In 459 earlier TRAIN games, highlighting paragraphs increased Claude’s similarity to those passages. Where the two teachers favored opposite teams on a skill, postmortem training changed compact Qwen’s agreement with the guided teacher by -0.01 percentage points (-8.20 to +8.17 at medium temperature). With 646 training triples, balancing the two outcomes moved postmortem Qwen4 from 0.21161 to 0.20810. Selecting the training recipe on earlier games and learning a blend with lineups gave 0.20208 on 374 priced DEV games.

**Five drafts per game.** With 646 TRAIN triples, reading Qwen4’s drafts for the four basketball advantages and averaging the resulting lineup adjustments gave 0.19853 on 374 priced games (gap to the market -0.00062, simultaneous 95% interval -0.01221 to +0.01096). It scored 0.22276 against 0.21422 on the 128 additional games and 0.20608 against 0.20142 on the full priced slate with a statistical fallback. Using a constant blend for each refit beat changing the weights by draft agreement for 6 of 6 writers. Each comparison averaged 64 refits on resampled TRAIN dates. Separately, choosing a writing method by Brier on 247 earlier games gave 0.21242 against 0.19915 for the moneyline on 374 common DEV games (difference +0.01327, simultaneous 95% interval -0.00611 to +0.03264).

**Exploratory text comparison.** Using 646 TRAIN triples, adding both text corrections to the shooting-adjusted lineup forecast scored 0.19712 on 374 priced DEV games versus 0.19915 for the moneyline. The separate network scored 0.19993. On the additional 128, the additive forecast scored 0.22058 against 0.21422. We chose this combination after inspecting DEV.

**Team and player ratings.** With 646 TRAIN triples, adding both text adjustments to the player blend gave 0.19684 vs 0.19915 on 374 priced cases (-0.01690 to +0.01228 for the gap). On 128 additional games it scored 0.21350 vs 0.21422. The five-way network scored 0.20210 on 374. The earlier TRAIN slice went from 0.21596 to 0.22534 with text. This comparison followed inspection of DEV. [See the matched comparisons](#does-the-same-report-help-a-different-statistical-model).

**What to run next.** Evaluate the lineup model, the article and notes correction and each independent writer on the same pregame information. Report the league-wide result even when the source-rich subset looks promising. Keep the probability head separate from the generated number.

Brier on priced games, lower is better. Counts are 1,228, 245, 1,789, 374 and 90 respectively. TRAIN here uses a common out-of-season window in 2022–23, with the original 245 priced report games in the second column for every comparison. The final models use all 13,208 training outcomes. Counts beside model names are the numbers of training games with three scouts. The last column requires both PDFs in the wider index.

| Method | Earlier TRAIN | TRAIN reports | DEV | DEV reports | Two PDFs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pregame moneyline | 0.21737 | 0.21454 | 0.20142 | 0.19915 | 0.18093 |
| Lineup network | 0.22120 | 0.21477 | 0.20422 | 0.20229 | 0.18389 |
| Article and team notes · 646 | 0.22190 | 0.21639 | 0.20313 | 0.20003 | 0.18210 |
| Compact Qwen forecast only · 646 | 0.22526 | 0.22128 | 0.20990 | 0.20710 | 0.18908 |
| Compact Qwen guided writer · 646 | 0.22511 | 0.22115 | 0.21008 | 0.20859 | 0.19273 |
| Lineups + Compact Qwen writer · 646 | 0.22227 | 0.22014 | 0.20421 | 0.20227 | 0.18481 |
| Adjusted Compact Qwen + scouts + lineups · 646 | 0.22265 | 0.22206 | 0.20496 | 0.20586 | 0.18672 |
| Compact Qwen draft average · 646 | 0.22173 | 0.21486 | 0.20627 | 0.19943 | 0.17902 |
| Compact Qwen with fixed weights · 646 | 0.22228 | 0.21763 | 0.20632 | 0.19968 | 0.18183 |
| Compact Qwen with agreement · 646 | 0.22259 | 0.21918 | 0.20657 | 0.20089 | 0.18404 |
| Qwen4 forecast only · 646 | 0.22469 | 0.22060 | 0.23841 | 0.22660 | 0.19241 |
| Qwen4 guided writer · 646 | 0.22684 | 0.22229 | 0.21734 | 0.21161 | 0.18551 |
| Lineups + Qwen4 writer · 646 | 0.22108 | 0.21421 | 0.20467 | 0.20444 | 0.18582 |
| Adjusted Qwen4 + scouts + lineups · 646 | 0.22270 | 0.22232 | 0.20498 | 0.20593 | 0.18668 |
| Qwen4 draft average · 646 | 0.22185 | 0.21546 | 0.20608 | 0.19853 | 0.17750 |
| Qwen4 with fixed weights · 646 | 0.22172 | 0.21481 | 0.20662 | 0.20111 | 0.17641 |
| Qwen4 with agreement · 646 | 0.22083 | 0.21036 | 0.20956 | 0.21518 | 0.18290 |
| Two readings with document fallback · 646 | 0.22375 | 0.22565 | 0.20246 | 0.19684 | 0.17764 |
| Four-way source network · 646 | 0.22181 | 0.21591 | 0.20354 | 0.20197 | 0.18658 |
| Lineups + projected skills and text · 646 | 0.22120 | 0.21449 | 0.20438 | 0.20112 | 0.17970 |

The writer rows use Qwen’s own probability head. The two-way combinations learn how much to trust that forecast relative to lineups. The draft comparisons use the postmortem writers, medium sampling for compact Qwen and the original temperature for Qwen4. They average forecasts from each usable draft or combine the two independent heads and two text corrections across 64 refits. With no draft, they fall back to shooting-adjusted lineups. The projected skills model uses frozen Qwen4 article features to predict basketball skills and what the teachers would say. That model is a correction to lineups, distinct from the fine-tuned writer.

### Does training on more reports help on unchanged games?

Fix the comparison before fitting on all 1,072 TRAIN triples. Subtract each 646-game model’s Brier from its expanded fit on exactly the same 374 priced DEV games. The primary comparison uses the 352 games whose scout reports stay identical. The remaining 22 got new inputs at evaluation, so we show their changes separately. Training also restores one missing source on 21 original games. These fits share 13,208 TRAIN outcomes. The number of training games with three scouts changes by 426.

For each model size, also measure the postmortem teacher’s advantage over the pregame teacher in each fit. A negative change means that postmortem guidance became more helpful. Use the original forecast heads and the guided writer in both networks. Resample game dates 10,000 times for a joint interval over all 14 comparisons on 352 games. The full comparison and the 22 restored cases are descriptive.

### Do the two readings help on the same game?

Both readings start from the same three pregame reports. The first uses which side Claude favors on four basketball skills. The second estimates which paragraphs a postmortem teacher would highlight, then adjusts the forecast using the contents of those paragraphs. Only TRAIN supplies highlights. Qwen4 provides the frozen paragraph representations. In a separate fit, the fine-tuned writer predicts a probability while learning to write the final column.

Start with the 70% shooting adjustment wherever we have all three reports. Add either text correction or both, counting the statistics forecast once. The fixed blend and the separate neural network weight the two adjusted forecasts and the independent writer’s probability. The additive correction uses only the two readings. Use the original lineup forecast elsewhere. The TRAIN row includes every report game from that season. The DEV rows require a price.

| TRAIN triples | Group | N | Lineups | Scouts | Paragraphs | Add both | Fixed blend | Network | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 646 | 2022–23 TRAIN | 247 | 0.21405 | 0.21381 | 0.22372 | 0.22318 | 0.21627 | 0.21506 | — |
| 646 | Original DEV | 246 | 0.19057 | 0.18589 | 0.18605 | 0.18491 | 0.19197 | 0.19203 | 0.19131 |
| 646 | Additional DEV | 128 | 0.22482 | 0.22277 | 0.22075 | 0.22058 | 0.21939 | 0.21513 | 0.21422 |
| 646 | All priced reports | 374 | 0.20229 | 0.19852 | 0.19792 | 0.19712 | 0.20135 | 0.19993 | 0.19915 |
| 646 | Two PDFs read | 72 | 0.18743 | 0.18008 | 0.17672 | 0.17625 | 0.18317 | 0.17979 | 0.18785 |
| 646 | Full DEV | 1,789 | 0.20422 | 0.20343 | 0.20331 | 0.20314 | 0.20402 | 0.20373 | 0.20142 |

**646 TRAIN triples.** On 374 games, adding both corrections changed Brier by -0.00140 (-0.00796 to +0.00517) against the scouts alone and -0.00203 (-0.01657 to +0.01251) against the market. The 95% intervals resample game dates and cover the contrasts within the cohort. The separate network trained on 459 earlier forecasts. It put 57.0% on the scout adjustment, 0.2% on the paragraph adjustment and 42.8% on the writer on average.

**Hold the fitted coefficients fixed.** Decompose the paragraph correction into the pooled representation and the deviation from equal paragraph weights learned from teacher highlights. Keep the same scout forecast. Turn the deviation off, apply it or reverse it. This differs from fitting a new model using ordinary pooling. The last column compares emphasis with switching that term off, using simultaneous 95% date intervals within each group.

| TRAIN triples | Group | N | Scouts | Off | On | Reversed | On minus off |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 646 | Earlier TRAIN | 247 | 0.21381 | 0.21480 | 0.22318 | 0.21280 | +0.00838 (+0.00121 to +0.01555) |
| 646 | Priced DEV | 374 | 0.19852 | 0.19818 | 0.19712 | 0.20265 | -0.00106 (-0.00514 to +0.00301) |
| 646 | Additional DEV | 128 | 0.22277 | 0.22176 | 0.22058 | 0.22628 | -0.00118 (-0.00934 to +0.00698) |
| 646 | Two PDFs read | 72 | 0.18008 | 0.17793 | 0.17625 | 0.18270 | -0.00167 (-0.01097 to +0.00762) |

**Does the result depend on a few teams or better documents?**

**646 TRAIN triples.** Cleveland accounts for 54 of the 374 games. Without those games, the additive forecast scored 0.19994 against 0.20362 for the moneyline. Giving each team equal weight, the Brier difference was -0.00551. The additive forecast beat the price in 28 of 30 single-team exclusions. The exceptions were MEM, MIL. We held the trained models fixed. The difference across all 374 games was -0.00203 (-0.01494 to +0.01089) when resampling 38 weeks. On 269 games in 2023–24 it scored 0.20351 against 0.20294. The later 105 gave 0.18074 against 0.18943.

Compare the text correction with the same shooting-adjusted forecast on both sides of each match. Within the same season, pair games without replacement if a team appears in the same home or away role, dates are at most 60 days apart and the two pregame lineup estimates after the shooting adjustment are within ten percentage points. Match on these facts before reading outcomes or prices. Controls lack the condition in column two. A negative difference in changes favors the group in that column. The last column uses the market as the reference for both groups.

| TRAIN triples | Group | Pairs | Change in group | Change in controls | Difference in changes | Same contrast vs price |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 646 | Two PDFs read | 63 of 72 | -0.00656 | -0.01095 | +0.00438 (-0.01768 to +0.02645) | -0.01000 (-0.05846 to +0.03845) |
| 646 | Both sides 250+ words | 115 of 143 | -0.00732 | -0.00456 | -0.00276 (-0.02366 to +0.01814) | -0.01562 (-0.05017 to +0.01892) |
| 646 | Additional reports | 117 of 128 | -0.00397 | -0.00081 | -0.00317 (-0.02031 to +0.01398) | +0.00982 (-0.02782 to +0.04747) |

For each fit, resample weeks within season 10,000 times. The 95% intervals cover 40 contrasts across groups and comparisons jointly. An easier set of games can make all methods look more accurate. Matching reduces some of those differences, but cannot identify a causal effect of adding a PDF.

**Additional earlier check.** We [fixed this secondary comparison](https://github.com/TommySini/nba-deep-learning-forecasting/blob/670932a95397a4d15520e02d711c01414091373c/docs/autoresearch.md#do-the-two-readings-help-on-the-same-game) separately from the original three contrasts below. On the same 251 priced games, add the Qwen4 paragraph adjustment to the fixed scout forecast. Keep the original 187 and 399 fitting games, two middle layers and kernel ridge penalty of ten times the average diagonal of the centered kernel. Compare against the scout forecast, ordinary paragraph pooling with the same scouts and the moneyline. Jointly cover those three contrasts. Both paragraph models replayed all 459 original rolling TRAIN probabilities. The comparison fingerprint is `a4e849c66dbd2a74af8f46edaf46b060e4f8b408aa3795414628c668240541a7`.

### Can the scouts add to a shooting adjustment?

**Exploratory.** We tried this combination after the 70% shooting adjustment approached the moneyline on DEV. The ordinary lineup network still won the earlier full-slate selection. Start from lineups, adjust how much yesterday’s shooting changes the team ratings, then fit twelve nonnegative coefficients for the three scouts’ four basketball skills. The last model adds a separately fitted, calibrated Qwen4 forecast through a learned weight. The lineup and rating models use all 13,208 training outcomes. Prices enter only the comparison.

Move each set of three readings together. Match within season, number of team PDFs actually read and lineup home probability in 25-point bands. These shuffles test dependence on the matchup. The DEV shuffles are retrospective controls. The intervals below account for the predefined contrasts within this comparison. See the broader search adjustment below.

**646 TRAIN triples. Nonnegative scout weights scored 0.19852 against 0.19915 for the moneyline on 374 priced DEV games. The difference was -0.00063 (joint 95% interval -0.01168 to +0.01042).**

| Games with prices | N | Lineups | 70% adjustment | Add scouts | Also blend Qwen4 | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 TRAIN | 245 | 0.21477 | 0.21502 | 0.21458 | 0.21938 | 0.21454 |
| Original DEV | 246 | 0.19057 | 0.18720 | 0.18589 | 0.19343 | 0.19131 |
| Additional DEV | 128 | 0.22482 | 0.22295 | 0.22277 | 0.22434 | 0.21422 |
| Priced DEV with scouts | 374 | 0.20229 | 0.19944 | 0.19852 | 0.20401 | 0.19915 |
| No PDF supplied | 124 | 0.21105 | 0.21362 | 0.21356 | 0.21355 | 0.21037 |
| One PDF | 178 | 0.20220 | 0.19707 | 0.19549 | 0.20659 | 0.19590 |
| Two PDFs | 72 | 0.18743 | 0.18085 | 0.18008 | 0.18118 | 0.18785 |
| Two in wider index | 90 | 0.18389 | 0.17742 | 0.17724 | 0.18091 | 0.18093 |
| Shorter note under 50 words | 32 | 0.15774 | 0.15500 | 0.15364 | 0.16133 | 0.16006 |
| Shorter note 50–249 words | 199 | 0.21967 | 0.21831 | 0.21731 | 0.22322 | 0.21448 |
| Both notes at least 250 words | 143 | 0.18808 | 0.18311 | 0.18240 | 0.18681 | 0.18657 |
| Full DEV | 1,789 | 0.20422 | 0.20627 | 0.20608 | 0.20722 | 0.20142 |

Fitting the shooting discount on past margins yields 0.19943 before reading the reports and 0.19851 after. This changes Brier by -0.00064 against the market (joint 95% interval -0.01171 to +0.01043). Adjusting the variance as well gives 0.19940 and 0.19848.

We reconstructed 3,063 scout requests from receipts and checked all 6,483 instances of screened documents in the prompts. Each team scout gets its own notes and the shared preview when available. The matchup writer gets both sets of notes and that preview. On DEV, 25 team sides had no deliverable text. Count those as zero words. For the 143 priced games where both sides supplied at least 250 words, scouts changed Brier against the adjusted rating by -0.00071 (joint 95% interval -0.00555 to +0.00412). Compare forecasts within each group. Game difficulty varies with coverage.

On 455 priced TRAIN games with earlier reports for calibration, the adjusted rating and scouts scored 0.22499 against 0.21952. On 269 priced 2023–24 DEV games the pair scored 0.20581 against 0.20294. The later 105 games scored 0.17982 against 0.18943, with 0.17818 from the adjusted rating alone. Using the original lineup forecast outside the report sample brings all 1,789 priced DEV games to 0.20343.

**Which scout signals survive training?** Train on 347 game dates. The table shows the fitted coefficient on each standardized reading. The percentage in parentheses is how often it received positive weight in 1,000 refits. Each refit resamples whole dates within each TRAIN season, computes the scaling again and keeps all three reports for a game together. These are selection frequencies, not probabilities that a conclusion is true.

| Scout | Shooting | Ball security | Offensive boards | Free throws |
| --- | ---: | ---: | ---: | ---: |
| Home | 0.0000 (28.2%) | 0.0000 (12.5%) | 0.0000 (3.9%) | 0.0000 (16.4%) |
| Away | 0.0000 (5.9%) | 0.0000 (26.8%) | 0.0000 (11.8%) | 0.0785 (94.5%) |
| Matchup | 0.0000 (35.3%) | 0.0000 (22.6%) | 0.0000 (47.4%) | 0.0000 (2.9%) |

At most one coefficient survived in 8.6% of refits. Averaging their probabilities gave 0.19846 on the 374 priced games, a change of -0.00005 (joint 95% interval -0.00082 to +0.00072) from the ordinary nonnegative fit. This interval resamples DEV dates, holding the 1,000 training fits fixed.

Removing Cleveland from scoring leaves 320 games at 0.20106 against 0.20362. Repeating the exclusion for each club in turn leaves a lower Brier than the market in 24 of 30 cases. Refitting just the scout weights without either team in each matchup gives 0.19869 across all 374. The lineup model still knows both teams.

Out of 1,000 matched shuffles, 88 matched or beat the real assignment when moving DEV readings, 72 when refitting with moved TRAIN readings, and 147 when moving both. An unrestricted DEV shuffle did so 61 times. The matched DEV average is 0.19957.



### Do the same forecasts improve on additional earlier games?

We [fixed the comparison](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0d7a06ff9816267463ce72bda4f51c50bd2c143f/docs/autoresearch.md#do-the-same-forecasts-improve-on-additional-earlier-games) before scoring any of the new reports. Of the 426 additional TRAIN games, 173 are in 2020–21. No earlier three-scout season exists for those. The remaining 253 have earlier forecasts. Of those, 251 have prices on 167 dates.

- Fit the original 12 nonnegative scout weights on 187 report games to forecast 2021–22. Fit on the original 399 for 2022–23. Exclude all 426 new reports from fitting both sets of weights. Keep the existing lineup forecast with a fixed 70% shooting discount. Use 133 and 118 priced games respectively.
- Compare the adjustment against the unchanged lineup forecast with that discount, the cutoff moneyline and a control reversing which team benefits from every scout judgment. Report all three changes in Brier with simultaneous 95% intervals from 10,000 paired draws of game dates. Keep both unpriced games for a separate comparison with lineups.
- For each Qwen size, replay the original seasonal forecasts and change only the text from the article to the three reports. Compare the two teachers on these same games as a secondary check. Use the probability head without a new calibration fit.

This checks the effect of supplying previously unused reports. The historical game outcomes have served in other development work, and the 70% rate was chosen after inspecting DEV. These games remain part of TRAIN. The subsequent 1,072-game fit may use their reports. The locked manifest covers source and game membership, season cutoffs, baseline probabilities, regression parameters and eight Qwen adapters. Its SHA-256 is `808f3ebe2bb73149e81df59ae95cf0b33fe0190d6e1c547df4df024340280999`.

| Earlier games | N | Discounted lineups | Add scouts | Reverse sides | Market |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–22 | 133 | 0.21411 | 0.21398 | 0.21431 | 0.21105 |
| 2022–23 | 118 | 0.23623 | 0.23411 | 0.23857 | 0.23539 |
| Both seasons | 251 | 0.22451 | 0.22344 | 0.22572 | 0.22249 |
| Including unpriced | 253 | 0.22427 | 0.22322 | 0.22546 | — |

On 251 newly reported TRAIN games, adding scouts changed Brier by -0.00107 (-0.00216 to +0.00002) against discounted lineups, +0.00095 (-0.01336 to +0.01526) against the market and -0.00228 (-0.00451 to -0.00005) against reversing which team benefits.

### Can the reader identify which team wins each skill?

Score the four advantages against [basketball box-score factors](https://arxiv.org/abs/2305.13032) on each of the same 375 DEV games. Give half credit for a tie or no signal. The card uses ridge regression on the 14 pregame inputs that supply Qwen’s game card. A second fit adds season win rate, recent wins and injury counts. For prose, compare support for each side under both assignments of anonymous names, then average the readings across the indicated reports. These scores measure the reader and the reports together. Original uses the initial inputs. Restored includes 22 DEV games with a recovered source.

| Source | Effective shooting | Ball security | Offensive boards | Foul pressure | Mean | Count check |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 14-input card | 63.5% | 55.2% | 58.5% | 56.4% | 58.4% | 60.5% |
| 17 measurements | 64.0% | 56.3% | 59.1% | 56.1% | 58.9% | 60.9% |
| Article | 52.7% | 49.9% | 48.0% | 50.9% | 50.4% | 50.4% |
| Team reports · original | 51.2% | 46.4% | 46.1% | 56.7% | 50.1% | 49.9% |
| Matchup report · original | 48.4% | 50.3% | 50.9% | 49.2% | 49.7% | 49.7% |
| Three scouts · original | 52.0% | 46.8% | 45.9% | 55.9% | 50.1% | 50.6% |
| Team reports · restored | 51.7% | 46.4% | 46.4% | 56.5% | 50.3% | 50.0% |
| Matchup report · restored | 47.1% | 50.4% | 51.3% | 50.0% | 49.7% | 49.7% |
| Three scouts · restored | 51.5% | 46.0% | 46.7% | 56.4% | 50.1% | 50.3% |

Use fewer turnovers per estimated play, a larger share of offensive rebound opportunities and more free throw attempts per shot. The count check keeps effective shooting and uses the raw turnover, offensive rebound and free throw counts to match the wording of the questions more closely.

For the win forecast, use 13,197 complete TRAIN boxes to project the four skill gaps and estimate how many points they imply. Remove the part of each text signal predictable from the card. Use one nonnegative slope per skill and shrink it halfway to zero. Convert those shifts to points and move the shooting-adjusted lineup probability on a normal scale using the TRAIN spread of margin errors. All forecasts are fixed before the DEV skill labels are opened.

With 646 TRAIN triples, the three-scout direction score was 54.7% on 247 later TRAIN games and 50.1% on DEV. The DEV gap to the card was -8.3 percentage points (joint 95% interval -13.4 to -3.1). On 374 priced games the skill adjustment moved Brier from 0.19944 to 0.19941 (-0.00002, -0.00008 to +0.00004), against 0.19915 for the market.

With 1,072 TRAIN triples, the three-scout direction score was 53.5% on 365 later TRAIN games and 50.1% on DEV. The DEV gap to the card was -8.3 percentage points (joint 95% interval -13.5 to -3.0). On 374 priced games the skill adjustment moved Brier from 0.19944 to 0.19929 (-0.00015, -0.00044 to +0.00015), against 0.19915 for the market.

### Does the final column change the basketball judgment?

Average the four skill readings across the usable drafts for each game. Retain the original matchup report when all five fail the screen. Count reversals relative to the three-scout average that pointed towards or away from the correct side, ignoring ties and abstentions. Score direction on all 375 games.

For Brier use the same 374 priced games. Replace only the matchup reading, keeping both team readings and the learned coefficients fixed. Give a separate network the shooting-adjusted lineup forecast, the three-scout forecast and the independent Qwen probability head. The fourth input is the forecast after replacing the matchup report. Train on earlier out-of-season predictions, using Claude’s pregame columns without highlights as stand-ins for the student’s text. Use the actual Qwen drafts on DEV. The final percentage is the mean weight on that fourth forecast.

| Writer · teacher · training count | Direction | Helpful / harmful | Scouts | Replacement | Head | Three-way | Four-way | Weight |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 52.2% | 312 / 282 | 0.19852 | 0.19852 | 0.22736 | 0.20990 | 0.21285 | 73.1% |
| Compact Qwen · pregame · medium · 646 | 49.3% | 316 / 330 | 0.19852 | 0.19852 | 0.20799 | 0.20170 | 0.20196 | 44.9% |
| Compact Qwen · pregame · 646 | 49.2% | 245 / 259 | 0.19852 | 0.19852 | 0.20799 | 0.20170 | 0.20145 | 42.8% |
| Compact Qwen · guided · grounded · 646 | 51.1% | 316 / 302 | 0.19852 | 0.19852 | 0.20816 | 0.20117 | 0.20091 | 42.6% |
| Compact Qwen · guided · medium · 646 | 50.1% | 325 / 325 | 0.19852 | 0.19852 | 0.20816 | 0.20117 | 0.20118 | 42.7% |
| Compact Qwen · guided · 646 | 50.7% | 266 / 256 | 0.19852 | 0.19852 | 0.20816 | 0.20117 | 0.20057 | 41.2% |

**Does the network actually use the column?** Hold the four-way network fixed. Give it a second copy of the original matchup, including its agreement and confidence signals. Then let it read the final column just to set the weights. Last, also replace the fourth probability. The two changes add to the difference between using the column and repeating the original matchup. Count games where replacing the matchup moves the fourth probability by more than 0.0000000001. Each interval resamples dates jointly across comparisons for that writer.

| Writer · teacher · training count | Changed out of 374 | Repeat matchup | Change from weights | Change from probability | Total change (joint 95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 0 | 0.21419 | -0.00134 | +0.00000 | -0.00134 (-0.00928 to +0.00660) |
| Compact Qwen · pregame · medium · 646 | 0 | 0.20302 | -0.00106 | +0.00000 | -0.00106 (-0.00425 to +0.00214) |
| Compact Qwen · pregame · 646 | 0 | 0.20302 | -0.00156 | +0.00000 | -0.00156 (-0.00476 to +0.00164) |
| Compact Qwen · guided · grounded · 646 | 0 | 0.20146 | -0.00055 | +0.00000 | -0.00055 (-0.00295 to +0.00185) |
| Compact Qwen · guided · medium · 646 | 0 | 0.20146 | -0.00028 | +0.00000 | -0.00028 (-0.00260 to +0.00204) |
| Compact Qwen · guided · 646 | 0 | 0.20146 | -0.00089 | +0.00000 | -0.00089 (-0.00354 to +0.00177) |

The nonnegative fit on 646 TRAIN games gave every matchup coefficient zero weight. On that fit the fourth probability repeats the scout forecast for every game. Its weight in the network cannot measure how much the final column helped. Only changes in the network’s weights can transmit new information from the column.

**Train the network on the local model’s actual writing.** Each earlier game gets five columns from an adapter trained before its season. Use only these pregame drafts and the associated held-out forecasts to fit a second network. Compare it to the network trained on Claude’s pregame edits and to repeating the original matchup without refitting. The last two columns compare separate signed adjustments to shooting-adjusted lineups, learned from the four scout averages or the four readings of Qwen’s columns. Intervals resample game dates jointly across the comparisons for that writer.

| Writer | Earlier games | Claude proxy | Actual drafts | Actual minus repeat (joint 95% interval) | Scout correction | Column correction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 459 | 0.21285 | 0.21242 | +0.00721 (-0.00323 to +0.01764) | 0.19995 | 0.19844 |
| Compact Qwen · pregame · medium · 646 | 459 | 0.20196 | 0.20183 | -0.00005 (-0.00525 to +0.00515) | 0.19995 | 0.20291 |
| Compact Qwen · pregame · 646 | 459 | 0.20145 | 0.20039 | -0.00035 (-0.00415 to +0.00346) | 0.19995 | 0.20053 |
| Compact Qwen · guided · grounded · 646 | 459 | 0.20091 | 0.20061 | +0.00099 (-0.00249 to +0.00447) | 0.19995 | 0.19942 |
| Compact Qwen · guided · medium · 646 | 459 | 0.20118 | 0.20184 | -0.00036 (-0.00580 to +0.00508) | 0.19995 | 0.19973 |
| Compact Qwen · guided · 646 | 459 | 0.20057 | 0.20051 | +0.00135 (-0.00271 to +0.00541) | 0.19995 | 0.20043 |

**Which of the five drafts should the reader use?** For each draft, compare its four basketball claims with the home, away and matchup reports and with the average draft. Learn a ranking within each game. Give every earlier TRAIN game equal weight. The target is directional agreement with the postmortem teacher, the pregame teacher or the eventual box score on those earlier games. The selector sees only the pregame judgments and their agreement. It has no access to any win forecasts.

Keep the correction fitted on the earlier mean readings fixed and change only the selected draft. Score skill accuracy on 375 games and Brier on 374 priced games. The last column compares the postmortem selection with averaging the five readings. Its joint 95% interval covers the forecast comparisons for that writer.

Random gives the exact expected Brier from choosing one valid draft uniformly in each game. The next column is the share of 10,000 such selections that match or beat the guided selector on these particular games. This measures sensitivity to the draft choice. The date intervals address sampling different games.

| Writer | Earlier games | Skills mean / guided | Mean | Guided | Pregame | Box | Random | Random as good | Guided minus mean |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 459 | 52.2% / 52.0% | 0.19844 | 0.19875 | 0.19823 | 0.19955 | 0.19892 | 43.3% | +0.00031 (-0.00323 to +0.00385) |
| Compact Qwen · pregame · medium · 646 | 459 | 49.3% / 50.6% | 0.20291 | 0.20287 | 0.20343 | 0.20118 | 0.20189 | 75.5% | -0.00005 (-0.00543 to +0.00534) |
| Compact Qwen · pregame · 646 | 459 | 49.2% / 49.7% | 0.20053 | 0.20142 | 0.20066 | 0.20124 | 0.20111 | 59.4% | +0.00089 (-0.00341 to +0.00518) |
| Compact Qwen · guided · grounded · 646 | 459 | 51.1% / 50.5% | 0.19942 | 0.19958 | 0.20155 | 0.19942 | 0.19990 | 41.2% | +0.00016 (-0.00556 to +0.00588) |
| Compact Qwen · guided · medium · 646 | 459 | 50.1% / 49.8% | 0.19973 | 0.20187 | 0.20031 | 0.20225 | 0.20070 | 75.0% | +0.00215 (-0.00561 to +0.00990) |
| Compact Qwen · guided · 646 | 459 | 50.7% / 49.4% | 0.20043 | 0.20083 | 0.19988 | 0.20071 | 0.20064 | 57.8% | +0.00040 (-0.00319 to +0.00399) |

### Can a trained reader extract the four advantages directly from the preview?

Use the 14,813 screened texts, including team material where there is no separate preview. Keep all 13,208 TRAIN games for the joint win fit. The skill regressions use the 13,197 complete TRAIN boxes. Each article-only forecast comes from predicted skill gaps converted into an expected point margin and then a win probability. A separate correction to the 14-input card learns how much to shrink each change from 3,539 earlier forecasts. The learned blend combines the article-only probability with shooting-adjusted lineups.

For frozen BGE use the difference between team representations under both anonymous label assignments. For Qwen4 read the article state before the game card. Fit ridge models on similarities to 640 fixed games before 2020–21. The adapted BGE model uses estimated skills from the earlier team-mention experiment, averaging three seeds and the one, three and five pass fits with and without pregame supervision.

Skill accuracy uses all 1,794 DEV games and the 375 with three reports. The article reader never receives those reports. Brier uses 1,789 and 374 priced games respectively.

| Input | Skills | Skills on report games | Article Brier | Correct card | Blend | Blend on report games |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Six language judgments | 50.7% | 50.4% | 0.24660 | 0.20817 | 0.20816 | 0.20195 |
| Frozen BGE | 51.6% | 53.1% | 0.24476 | 0.20820 | 0.20918 | 0.20229 |
| Frozen Qwen4 | 50.6% | 50.2% | 0.24832 | 0.20819 | 0.20819 | 0.20169 |
| Adapted BGE | 51.8% | 54.8% | 0.24281 | 0.20860 | 0.20984 | 0.20236 |
| BGE · first 184 tokens | 50.4% | 51.2% | 0.24643 | 0.20821 | 0.20878 | 0.20207 |
| BGE · opening and full article | 51.8% | 52.4% | 0.24292 | 0.20814 | 0.20911 | 0.20281 |

Predicting the historical direction every game scored 50.6% on skills. The 14-input card scored 60.6%, with Brier 0.20819. The adapted and frozen BGE readers differed by +0.20 percentage points (joint 95% interval -1.65 to +2.04). The shooting-adjusted lineup forecast scored 0.20627 overall and 0.19944 on the report games. The corresponding market results were 0.20142 and 0.19915.

**Reading beyond the opening.** Of 12,051,001 BGE tokens, 9,348,397 follow the first 184 of their text. In DEV, 1,792 of 1,794 texts exceed 184. Compare all windows with a single input cut at token 184. The same 640 earlier game IDs define each projection, and each reader learns from the same box scores. Across DEV the extra text changed skill accuracy by +1.25 percentage points (-1.04 to +3.55). Article-only Brier on priced games changed by -0.00166 (-0.00788 to +0.00456). Giving half the weight to the opening and half to the complete article before the same projection changed Brier by -0.00350 (-0.00794 to +0.00093) against the opening alone.

### Does the postmortem teach a better forecast?

On 374 priced DEV games with all three reports, adjusting the Qwen4 home advantage using only the fit games gives 0.20722 with postmortems and 0.20725 with a pregame teacher. The paired difference is -0.00004 (joint 95% interval -0.00126, +0.00119). The same games give 0.20229 for lineups and 0.19915 for the cutoff price.

Home won 57.6% of the 13,208 TRAIN games. The original final heads predicted the home rates in column two on those games. For this diagnostic, shift log odds by one constant per model until its predicted TRAIN rate matches that observed rate. Freeze the shift for every DEV game. This preserves the ordering of games. The 128 newly priced matchups keep the fine-tuned weights and the numerical card fixed, changing only the text. The final column uses the three scouts where available.

| Original fit · 646 triples | Predicted TRAIN rate | 374 raw | 374 adjusted | 128 adjusted · article | 128 adjusted · scouts | 1,789 adjusted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · Forecast only | 56.7% | 0.20710 | 0.20717 | 0.21965 | 0.21964 | 0.21027 |
| Compact Qwen · Pregame | 56.4% | 0.20846 | 0.20803 | 0.21938 | 0.22060 | 0.21049 |
| Compact Qwen · Postmortem | 56.2% | 0.20859 | 0.20804 | 0.21916 | 0.22062 | 0.21051 |
| Qwen4 · Forecast only | 72.2% | 0.22660 | 0.20756 | 0.22015 | 0.22062 | 0.21048 |
| Qwen4 · Pregame | 68.8% | 0.21755 | 0.20725 | 0.22063 | 0.22052 | 0.21033 |
| Qwen4 · Postmortem | 64.3% | 0.21161 | 0.20722 | 0.22124 | 0.22099 | 0.21033 |

For Qwen4 with postmortems, using three reports instead of the article on the additional 128 priced games changes Brier by -0.00026 (-0.00380, +0.00329). The intervals resample game dates and adjust jointly for the contrasts in each row group. The 128 are a subset of the 374. Replaying the original 48-game inference batches reproduced all 1,794 saved Qwen4 probabilities for each fit. Changing batch size introduced small rounding differences.

The exercise adapts [Jajal et al.](https://proceedings.mlr.press/v306/jajal26a.html) to three basketball scouting roles. Only the TRAIN selector sees postgame data. The teacher writes the final column from the pregame reports, with selected paragraphs marked for the guided version. Matching pregame-only columns provide a control. The probability head can use pregame rotation measurements. These models are newer than the games. Removing dates and names reduces recall cues but cannot establish a clean prospective benchmark.

**Separate refits on earlier seasons.** Estimate a new home adjustment from each adapter’s own training games before forecasting the next season. The three postmortem columns compare the default fit, centering the hidden state at each training batch and a learning rate of 0.00004 instead of 0.00012. Selection uses Brier on 9,519 out-of-season TRAIN predictions across those recipes and the three teaching conditions. The next network learns to blend the selected forecast with lineups. The last column learns a three-way blend of lineups, scout signals and the average of the three adjusted postmortem fits. These are fresh fits. Even with the same seed, the default trained weights can differ from the original run.

| Model · TRAIN triples | Default | Center | Slower | TRAIN selection | Selected | With lineups | Three-way |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Compact Qwen · 646 | 0.20804 | 0.20932 | 0.20851 | forecast with default | 0.20717 | 0.20253 | 0.20586 |
| Qwen4 · 646 | 0.20733 | 0.21310 | 0.20813 | forecast with default | 0.20760 | 0.20273 | 0.20593 |

Every score in this table uses the same 374 priced DEV games with reports. The paired scorecard also includes all TRAIN and DEV games in each comparison window.

### Can a stronger encoder tell which team benefits?

Read every token of all 14,813 screened articles. At each of 303,728 team mentions, average the two assignments of the anonymous labels. Learn whether that mention matters and take the difference between the two team summaries. Fit a 16-unit [parallel adapter](https://arxiv.org/abs/2110.04366) alongside the final feed-forward layer in BGE. Interchanging the teams reverses the signed adjustment. The training split retains the 189 games without a screened article at the training base rate. Choose the number of passes and calibrate using earlier seasons.

On 1,789 priced DEV games, averaging frozen mentions scores 0.24270, learning the mention weights scores 0.24194 and training the adapter on wins scores 0.24184. Frozen minus adapted Brier is +0.00086 (simultaneous interval -0.00044, +0.00215). Adding 17 pregame measurements and four game outcomes as auxiliary targets scores 0.24155. The learned lineup blend scores 0.20780 across all priced games and 0.20567 on the 374 with reports. The latter is a coverage check. This encoder reads only the screened pregame article.

### When should the model read team notes? 646 TRAIN triples

Keep all 13,208 training outcomes. Learn to estimate the scouts’ four team advantages and the teacher’s revision using the article embedding and 17 measurements. The second reader gives part of the article weight to signed MiniLM team document embeddings. Both adjust the lineup probability. A network chooses the share of the second reader from document length, note count and PDF count. It trains on 1,230 out-of-season predictions for 2022–23. For TRAIN scores, predict each month from earlier months, starting at an even split. The final column before lineups adds independent compact Qwen to lineups and the learned mix, with separately learned weights. Prices are used for evaluation.

The newer index has 2,977 TRAIN games and 376 DEV games with two usable team texts. Of the games with an injury report and two texts outside the 1,072 planned TRAIN triples, 442 are from before 2020–21 and 108 from 2020–21 onward. The new-pair row covers the final 45 in 2022–23. The readers can use these sources without a new Claude report.

Evaluate on priced games. Of 375 priced DEV games with both sides usable, five lie outside the scout list. Four of the 374 priced scout games lost one side in the newer document screen. Compare sources on the 370 shared games, then score all 379 distinct games in either list. Here PDF count refers to the newer index, including OCR, and can differ from the original packets.

| Group | Games | Article | Add notes | Mean share | Learned | Resampled | With writer | Lineups | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22169 | 0.22241 | 32.9% | 0.22190 | 0.22183 | 0.22271 | 0.22120 | 0.21737 |
| Earlier TRAIN, new note pairs | 45 | 0.19466 | 0.19641 | 25.3% | 0.19510 | 0.19525 | 0.21107 | 0.19349 | 0.20467 |
| Earlier TRAIN, either list | 408 | 0.22158 | 0.22253 | 37.2% | 0.22166 | 0.22169 | 0.22210 | 0.22018 | 0.21948 |
| All DEV | 1,789 | 0.20323 | 0.20373 | 5.6% | 0.20313 | 0.20316 | 0.20540 | 0.20422 | 0.20142 |
| With scouts | 374 | 0.20052 | 0.20060 | 23.7% | 0.20003 | 0.20006 | 0.20260 | 0.20229 | 0.19915 |
| Latest usable pairs | 375 | 0.20019 | 0.20026 | 23.7% | 0.19970 | 0.19973 | 0.20212 | 0.20191 | 0.19880 |
| Either list | 379 | 0.19930 | 0.19939 | 23.4% | 0.19881 | 0.19885 | 0.20140 | 0.20097 | 0.19834 |
| Matched | 370 | 0.20143 | 0.20149 | 24.0% | 0.20094 | 0.20097 | 0.20335 | 0.20326 | 0.19963 |
| Matched, no PDF | 121 | 0.21127 | 0.21257 | 0.6% | 0.21127 | 0.21136 | 0.21365 | 0.21392 | 0.21177 |
| Matched, one PDF | 159 | 0.20374 | 0.20408 | 0.5% | 0.20374 | 0.20374 | 0.20647 | 0.20611 | 0.20097 |
| Matched, two PDFs | 90 | 0.18415 | 0.18204 | 96.9% | 0.18210 | 0.18212 | 0.18398 | 0.18389 | 0.18093 |

- On the matched games the learned mix changed Brier by -0.00050 versus the article reader (simultaneous 95% date interval -0.00122 to +0.00023). On two PDFs, source layout alone scored 0.18231. Keeping weights fixed and hiding the team evidence gave 0.18263. Reversing it gave 0.18335.
- Only 70 games with two PDFs trained the gate. The 90 DEV games include 28 clubs across 71 dates. Exclude one club from gate fitting and scoring, holding earlier readers fixed. The change versus the article on the remaining two-PDF games ranges from -0.00239 to -0.00107. Excluding Cleveland leaves 63 games and a change of -0.00239. Removing one DEV week at a time gives -0.00250 to -0.00161.
- The most influential training month was 2022-12. Without it the mean two-PDF weight falls from 96.9% to 0.9%. [Bootstrap averaging](https://stat-www.berkeley.edu/~breiman/bagging.pdf) estimates a separate bounded weight per PDF count, resampling whole TRAIN dates 2,000 times. Its weight changes from 95.8% to 61.4%. Both the two-PDF-only rule and the conservative variants followed a look at DEV. They remain exploratory.

**Does a stronger encoder preserve team direction?** Give BGE the same team publications. Keep the pregame card, article encoder, training targets, and every game’s learned share fixed. Compare against hiding or reversing the signed BGE contribution at prediction time and learning only from publisher format and length. All scores include the article forecast.

| Group | Games | MiniLM | BGE | Hide | Reverse | Layout | BGE minus MiniLM, simultaneous 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22190 | 0.22160 | 0.22162 | 0.22172 | 0.22151 | -0.00030 (-0.00089, +0.00029) |
| All priced DEV | 1,789 | 0.20313 | 0.20315 | 0.20313 | 0.20311 | 0.20314 | +0.00002 (-0.00012, +0.00017) |
| Three scouts | 374 | 0.20003 | 0.20014 | 0.20003 | 0.19997 | 0.20009 | +0.00011 (-0.00058, +0.00080) |
| Matched | 370 | 0.20094 | 0.20105 | 0.20094 | 0.20088 | 0.20100 | +0.00011 (-0.00059, +0.00082) |
| Matched, two PDFs | 90 | 0.18210 | 0.18256 | 0.18209 | 0.18185 | 0.18236 | +0.00046 (-0.00240, +0.00333) |

On matched games BGE changed Brier by +0.00017 (-0.00160, +0.00195) versus reversed team labels. With both PDFs it changed Brier by +0.00047 (-0.00312, +0.00406) versus hidden text. Intervals use game dates and cover the contrasts within each group.


### How much survives the model search?

Compare the 2061 distinct forecasts from 2614 non-reference rows of the current scorecard, including weak controls. The first selection uses the lowest Brier from 2022–23 out-of-fold TRAIN forecasts in each group. The other selection deliberately picks the best score **after** inspecting that DEV group. These choices can identify different models. Use the DEV minimum to describe the search, never as the expected gain. All 375 DEV games with two team records in the original snapshot have reports and 374 have a pregame price. For the 128 additional priced games use the same 2022–23 selection as for the original 246. Group PDFs by the material supplied to the scouts on first reading. Models trained on earlier deliveries retain their original fallback outside their recorded coverage.

| DEV group | Games | TRAIN pick on DEV | Lowest on DEV | Lineups | Market | Below market before adjustment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Quoted | 1,789 | 0.20647 | 0.20232 | 0.20422 | 0.20142 | 0 |
| All priced with reports | 374 | 0.22193 | 0.19644 | 0.20229 | 0.19915 | 64 |
| Original reports | 246 | 0.21411 | 0.18426 | 0.19057 | 0.19131 | 759 |
| Additional priced reports | 128 | 0.23697 | 0.20975 | 0.22482 | 0.21422 | 30 |
| No team PDF | 124 | 0.26580 | 0.20380 | 0.21105 | 0.21037 | 189 |
| One team PDF | 178 | 0.20260 | 0.19270 | 0.20220 | 0.19590 | 59 |
| Two team PDFs | 72 | 0.19046 | 0.17625 | 0.18743 | 0.18785 | 1243 |
| Two in wider index | 90 | 0.18497 | 0.17260 | 0.18389 | 0.18093 | 214 |

For each of 10,000 resamples, draw all 237 game dates with replacement once. Use the same draw across forecasts, both references and the eight overlapping groups. Subtract losses before aggregating by date. A probability changed by at most four units of double-precision machine epsilon counts as identical. This removes two spurious weekly differences from converting the lineup probability to log odds and back. Take the 95th percentile of the largest absolute centered change divided by its bootstrap standard deviation. This single simultaneous cutoff (4.66) follows the multiple-comparison principle in [Romano and Wolf](https://www.ssc.wisc.edu/~bhansen/718/RomanoWolf2005.pdf). Repeat over 38 calendar weeks as a sensitivity check.

None of the 2061 forecasts had a simultaneous interval entirely below zero against either reference in any group. Monday-based weeks yielded 7 such differences. The lowest score on priced games with reports changes Brier by -0.00271 versus the price (simultaneous 95% interval -0.02449, +0.01907). With two team PDFs the market already scores 0.18785. Lower absolute scores there can reflect easier games. The comparison covers the displayed forecasts conditional on their fits. Earlier development choices, hidden checks and future distribution shifts still require an independent evaluation.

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

On the 72 games with both PDFs supplied, the guided forecast changed Brier by -0.00329 against lineups (simultaneous 95% interval -0.00715 to +0.00056) and -0.00371 against the market (-0.03306 to +0.02564). Excluding one of 28 clubs at a time from scoring leaves changes against lineups from -0.00395 to -0.00266.

The guided forecast reduced total error against lineups in 20 of 24 Monday-based weeks. Moving the week boundary through all seven weekdays gives a simultaneous interval entirely below zero in 1 of seven cases. The date analysis remains primary. The scouts-only target scores 0.18411 versus 0.18414 for the guided target on those 72 games. This comparison cannot attribute the improvement to the postmortem.

### Can observable basketball skills teach the reader? 646 TRAIN triples

Use the same article and 17 measurements to predict four advantages. Compare Claude’s descriptions with measured gaps in the box scores. For the 2022–23 check, start with the 399 earlier games with reports, then train on 11,967 earlier games with complete boxes. The table shows R² on the subsequent TRAIN season against the earlier average. The shuffled control keeps all four labels together within season and strength group.

| Supervision | Shooting | Ball security | Offensive rebounding | Foul pressure |
| --- | ---: | ---: | ---: | ---: |
| Qwen4, matched games | 10.4% | 4.5% | 9.3% | 2.7% |
| Qwen4, all available | 12.7% | 13.8% | 10.7% | 3.9% |
| Qwen4, reassigned | 6.3% | 0.9% | -0.8% | 0.1% |
| BGE, all available | 13.2% | 13.6% | 11.4% | 4.0% |
| Card alone, all available | 14.4% | 14.3% | 11.8% | 4.7% |

For DEV, the skill targets cover 13,197 earlier games. Keep every one of the 13,208 outcomes for the lineup correction, including 11 without all four labels. Use frozen article features and a ridge model fitted with the same landmark games. Omit each TRAIN season before predicting its features. On 1,789 priced games the Qwen4 skill correction scores 0.20430 alone, 0.20504 with predicted guidance and 0.20462 with predicted scouts. The scores with the card alone and guided labels are 0.20498 across the league and 0.20086 on games with three reports.

**Learn when to use the correction.** Start with lineups or the BGE article forecast. Each network allocates weight to that base and two Qwen4 corrections combining measured skills with the predicted guided column or the predicted scouts. It learns from confidence, disagreement, source count, document length and PDF count. Each earlier TRAIN month uses only previous months, starting at the base forecast. The last 1,230 TRAIN games set the weights for DEV. The switch uses the guided correction whenever the wider index has both PDFs and BGE otherwise. That rule was suggested by DEV and excluded from model selection. PDF status can select a type of game even when no reader sees the PDF itself.

| Group | Games | Lineups | Guided | Scouts | Lineup blend | BGE | BGE blend | Switch | Price |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22120 | 0.22139 | 0.22126 | 0.22120 | 0.22169 | 0.22137 | 0.22142 | 0.21737 |
| Earlier TRAIN, two PDFs | 44 | 0.16082 | 0.15689 | 0.15575 | 0.15665 | 0.16104 | 0.15835 | 0.15689 | 0.16787 |
| All priced DEV | 1,789 | 0.20422 | 0.20504 | 0.20462 | 0.20438 | 0.20323 | 0.20429 | 0.20303 | 0.20142 |
| Three reports | 374 | 0.20229 | 0.20095 | 0.20165 | 0.20112 | 0.20052 | 0.20107 | 0.19959 | 0.19915 |
| Two PDFs supplied | 72 | 0.18743 | 0.18345 | 0.18357 | 0.18340 | 0.18794 | 0.18358 | 0.18345 | 0.18785 |
| Two in wider index | 90 | 0.18389 | 0.18029 | 0.17971 | 0.17970 | 0.18415 | 0.17973 | 0.18029 | 0.18093 |
| Other DEV | 1,699 | 0.20530 | 0.20635 | 0.20594 | 0.20569 | 0.20424 | 0.20559 | 0.20424 | 0.20250 |

On the 90 games with both PDFs in the wider index the lineup blend gave 10.1% to lineups, 3.4% to the guided correction and 86.5% to the scout correction. The Brier changes were -0.00419 (-0.00777 to -0.00062) against lineups, -0.00123 (-0.01716 to +0.01470) against price, and -0.00065 (-0.00319 to +0.00189) versus reassigning publication features on TRAIN. These 95% date intervals cover the 45 comparisons within each group. They exclude the broader search that drew attention to these games.

Choosing on 2022–23 selected lineups with confidence and disagreement, scoring 0.20457 on all priced DEV. The full coverage and confidence gate changed Brier by +0.00017 (-0.00051 to +0.00084) against lineups there. A favorable result on the two-PDF group does not establish a market advantage. The wider eight-group scorecard screen gives a simultaneous interval of -0.01006 to +0.00167 against lineups and -0.02764 to +0.02518 against the market on the 90 games. Week blocking gives an interval below zero against lineups with 0 of seven starting weekdays.

**Does the sample explain the gain?** On all 90 two-PDF games, the article model read the shared pregame preview. Of these previews, 88 came from Field Level Media. Match each game to a different game without two PDFs in the wider index, using only the same season, pregame lineup strength, rest, rotation changes, absences and calendar date. Try matching with and without a preference for the same club in the same home or away role. In the last row, also require three scout reports. Every comparison game also has a shared preview.

Compare the lineup blend that uses only confidence and disagreement. It receives no publication counts. Changes are relative to lineups on each set. The last column subtracts the matched change from the two-PDF change. Resample 167 game dates together, keeping matches fixed and adjusting across 42 contrasts.

| Comparison | Same club and role | Mean probability gap | Mean days apart | Two PDFs | Matched | Difference and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prefer same club | 90 | 3.7% | 18.9 | -0.00348 | +0.00065 | -0.00413 (-0.00815, -0.00011) |
| Ignore club | 17 | 2.3% | 13.6 | -0.00348 | -0.00136 | -0.00212 (-0.00577, +0.00154) |
| Require reports | 84 | 5.5% | 24.1 | -0.00348 | +0.00028 | -0.00376 (-0.00785, +0.00032) |

On the 72 games where both PDFs were supplied to the scouts, matching by club gives -0.00424 (-0.00851, +0.00004). The sensitivity to matching and the gains without access to the publications make this poor evidence that the PDF content caused the improvement.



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

**Expanded training and recovered documents.** When neither team contributes to the scout adjustment, 823 to 1060 of 1,072 TRAIN triples remain. Draw the same number from each earlier season and PDF tier for the size comparison. The last two columns average each team’s score with equal weight. Other reports are the additional DEV games outside the initial 246.

| DEV | Games | Lineups | Direct | Remove both | Size control | Price | Equal teams direct | Equal teams lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Other reports | 129 | 0.22416 | 0.22854 | 0.22858 | 0.22742 | — | 0.19569 | 0.19222 |
| Other with prices | 128 | 0.22482 | 0.22904 | 0.22895 | 0.22795 | 0.21422 | 0.19613 | 0.19276 |
| All reports | 375 | 0.20212 | 0.20154 | 0.20116 | 0.20099 | — | 0.17775 | 0.17817 |
| All with prices | 374 | 0.20229 | 0.20163 | 0.20122 | 0.20110 | 0.19915 | 0.17790 | 0.17837 |

On the other 129 games, leaving out one club at a time changes the direct comparison with lineups to between +0.00207 and +0.00692. Reassigning the changes in similar games matched or exceeded the actual pairing 17,562 times out of 20,000.

### Does replacing an article with three scouts help Qwen4?

Change the text for the 129 additional games only, keeping the model and pregame card fixed. Each fit used 13,208 earlier outcomes and 646 sets of reports. Verify all 246 previous DEV report predictions before adding new ones. Count a game in the opening group when either team had played fewer than five games. The PDF groups refer to the material supplied to the scouts. The primary column below compares the postmortem-trained writer’s forecast head with itself.

| Group | Games | Original input | With reports | Lineups | Price | Change and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Additional games | 129 | 0.22221 | 0.22206 | 0.22416 | — | -0.00015 (-0.00333, +0.00303) |
| Additional priced | 128 | 0.22309 | 0.22294 | 0.22482 | 0.21422 | -0.00014 (-0.00333, +0.00304) |
| First five games | 25 | 0.19523 | 0.19619 | 0.18584 | 0.17885 | +0.00096 (-0.00483, +0.00675) |
| After that | 104 | 0.22870 | 0.22828 | 0.23337 | — | -0.00041 (-0.00400, +0.00317) |
| No team PDF | 34 | 0.24233 | 0.24420 | 0.24128 | 0.23626 | +0.00187 (-0.00565, +0.00939) |
| One team PDF | 62 | 0.20606 | 0.20628 | 0.21103 | — | +0.00022 (-0.00397, +0.00442) |
| Two team PDFs | 33 | 0.23182 | 0.22890 | 0.23117 | 0.22612 | -0.00293 (-0.00803, +0.00218) |
| All priced with reports | 374 | 0.21166 | 0.21161 | 0.20229 | 0.19915 | -0.00005 (-0.00113, +0.00104) |
| All priced DEV | 1,789 | 0.21735 | 0.21734 | 0.20422 | 0.20142 | -0.00001 (-0.00024, +0.00022) |

For the original 246 games both columns still use the original reports. On the 129 additional games, the writer with the pregame teacher moved from 0.22682 to 0.22553. Using forecast loss alone moved from 0.23406 to 0.23242. The date bootstrap covers the five comparisons within each group jointly, plus a market comparison on groups with complete prices. It does not adjust for searching across groups.


### Does the correct scout supervision matter?

Predict twelve team advantages from each preview and 17 pregame measurements. The twelve targets come from the three reports. Cross-fit the reader by whole TRAIN seasons for games with teacher reports. Refit the correction to lineups using every earlier outcome. Reassign whole triples within each TRAIN season and 20-point lineup probability band. Refit both stages for each of 199 assignments, with the same assignments for both encoders.

| Encoder | TRAIN triples | DEV judgment R² | Earlier priced TRAIN | Priced DEV | Mean shuffled Brier | Brier of mean forecast | Shuffles as good / 199 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BGE | 646 | -3.4% | 0.22170 | 0.20343 | 0.20441 | 0.20414 | 1 |
| MPNet | 646 | -2.8% | 0.22181 | 0.20438 | 0.20460 | 0.20436 | 56 |
| BGE | 1072 | -3.2% | 0.22146 | 0.20368 | 0.20442 | 0.20415 | 5 |
| MPNet | 1072 | -2.7% | 0.22099 | 0.20438 | 0.20465 | 0.20442 | 44 |

The 1,789 priced DEV games give 0.20422 for lineups and 0.20142 for the moneyline. Negative R² means a constant TRAIN average was more accurate on the standardized judgment targets. The last column counts individual shuffles with a Brier score at least as good as the matched assignment. It is a diagnostic following model exploration.

BGE on 646 triples changed Brier by -0.00098 against the mean of the individual losses (-0.00170 to -0.00027). MPNet on 646 triples changed Brier by -0.00021 against the mean of the individual losses (-0.00080 to +0.00037). BGE on 1,072 triples changed Brier by -0.00074 against the mean of the individual losses (-0.00135 to -0.00012). MPNet on 1,072 triples changed Brier by -0.00028 against the mean of the individual losses (-0.00087 to +0.00032). These 95% intervals resample game dates for a fixed set of models. They exclude uncertainty from choosing the encoder, estimating the weights or drawing another set of permutations.

### Is the BGE reader relying on team familiarity? (1,072 training triples)

For each of 435 matchups, refit the preview reader without any scout reports involving either team. The remaining 823 to 1067 triples still teach the reader about basketball. All 13,208 outcomes are available for the final correction, and the underlying lineup network is unchanged. This checks dependence on team overlap in the teacher examples. It does not hide historical team performance from the statistical models.

| Group | Games | Lineups | All triples | Neither team | Older triples | Mean of subsets | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1228 | 0.22120 | 0.22146 | 0.22148 | 0.22146 | 0.22146 | 0.21737 |
| Priced DEV | 1789 | 0.20422 | 0.20368 | 0.20391 | 0.20388 | 0.20394 | 0.20142 |
| DEV with the three reports | 375 | 0.20212 | 0.20118 | 0.20150 | 0.20157 | 0.20123 | — |
| Priced DEV without them | 1415 | 0.20473 | 0.20432 | 0.20452 | 0.20448 | 0.20463 | 0.20202 |
| 2023–24 with prices | 1194 | 0.20247 | 0.20178 | 0.20195 | 0.20226 | 0.20210 | 0.19887 |
| 2024–25 with prices | 595 | 0.20773 | 0.20750 | 0.20785 | 0.20714 | 0.20763 | 0.20652 |

On priced DEV, omitting both teams changes Brier by +0.00023 versus keeping them (simultaneous 95% date interval -0.00020 to +0.00066). To separate training size from period, retain the 707 triples from the two earliest teacher seasons. Refit on 99 random subsets of that size. Of those, 6 tie or beat the full model. Their middle 95% of individual scores range from 0.20359 to 0.20452. The table shows the score of the averaged forecasts. The earlier TRAIN evaluation has just two eligible teacher seasons, so both size controls keep all available reports.

### Can a separate network combine three independent forecasts? Qwen4 with 646 TRAIN triples

The three models train separately but use overlapping information. Lineups use player and team statistics. BGE estimates the three scouts’ judgments on four basketball topics. A logistic regression combines those estimates with 17 pregame measurements. Qwen4 uses pregame scouting reports when available and a preview otherwise. Fit the forecasts to all 13,208 TRAIN outcomes. The postmortems supervise writing on TRAIN only.

Train a combination network using the 1,230 predictions for 2022–23 made by earlier fits. Its inputs describe the predictions, how much they disagree, variation in estimated judgments, report availability and article length. Average five starts. On DEV it assigned 42.5% to lineups, 41.4% to the BGE forecast and 16.1% to Qwen. In the earlier check only, learn the weights through December 2022 and score the quoted games from January through April 2023.

| Model | Later TRAIN · 682 | Priced DEV · 1,789 | Reports · 246 | Other · 1,543 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.21001 | 0.20142 | 0.19131 | 0.20303 |
| Lineups | 0.21427 | 0.20422 | 0.19057 | 0.20639 |
| Imitate scouts from text alone | 0.24630 | 0.24725 | 0.25084 | 0.24668 |
| 17 measurements alone | 0.21350 | 0.20724 | 0.19724 | 0.20884 |
| Measurements and imitated judgments | 0.21366 | 0.20650 | 0.19799 | 0.20786 |
| Measurements and reassigned judgments | 0.21367 | 0.20732 | 0.19680 | 0.20900 |
| Qwen4 · postmortem teacher | 0.22437 | 0.21735 | 0.20572 | 0.21921 |
| Lineups and Qwen only | 0.21791 | 0.20933 | 0.19300 | 0.21193 |
| Fixed weights on three experts | 0.21513 | 0.20555 | 0.19523 | 0.20720 |
| Learned weights | 0.21759 | 0.20719 | 0.19290 | 0.20947 |
| Confidence and disagreement only | 0.21634 | 0.20641 | 0.19406 | 0.20838 |
| Shuffle quality information | 0.21605 | 0.20622 | 0.19639 | 0.20779 |
| Start with equal weights | 0.21776 | 0.20754 | 0.19350 | 0.20978 |
| Use pregame teacher | 0.21775 | 0.20874 | 0.19261 | 0.21131 |
| Forecast without writing | 0.21619 | 0.20487 | 0.19282 | 0.20679 |
| Adjust lineups using estimated judgments | 0.21507 | 0.20343 | 0.19071 | 0.20546 |
| Blend with adjusted lineup reader | 0.21822 | 0.20916 | 0.19267 | 0.21179 |

On matched DEV games the learned blend changed Brier by +0.00163 (-0.00017 to +0.00343) versus fixed weights, +0.00297 (+0.00026 to +0.00568) versus lineups and +0.00577 (+0.00123 to +0.01032) versus the market. Adding BGE estimates to the 17 measurements changed Brier by -0.00074 (-0.00181 to +0.00032). Intervals cover 27 comparisons jointly using resampled game dates. The last two rows reuse lineups inside the reader.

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

The 2022–23 selection was the unchanged lineup forecast (0.20422 on priced DEV). With the frozen Compact Qwen encoder, adding the predicted change moved Brier by +0.00021 (-0.00028 to +0.00070). With BGE and measurements, adding the predicted change moved Brier by -0.00029 (simultaneous 95% interval -0.00121 to +0.00062). Lineups scored 0.20422 and the moneyline scored 0.20142. These comparisons concern the teacher’s emphasis. They do not establish that the selected arguments caused a win.

### Does the preview add information beyond the numerical card?

For each encoder, estimate the typical directional article representation given 17 pregame measurements by a linear fit on TRAIN. Hold the lineup forecast, measurements, scout reader and forecast adjustment fixed. At evaluation time substitute this estimate for the real text, erase the text component, or negate both vectors that encode the difference between Home and Away. The report groups describe coverage. The forecast reads the original preview and learns from earlier Claude judgments.

| Encoder · TRAIN teachers | Group | Games | Actual text | Expected text | No text | Reversed | Actual minus expected and 95% interval |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BGE · 707 | Earlier TRAIN | 1,228 | 0.22146 | 0.22120 | 0.22113 | 0.22105 | +0.00026 (-0.00060, +0.00112) |
| MPNet · 707 | Earlier TRAIN | 1,228 | 0.22099 | 0.22097 | 0.22094 | 0.22102 | +0.00001 (-0.00063, +0.00065) |
| BGE · 1,072 | All priced DEV | 1,789 | 0.20368 | 0.20406 | 0.20403 | 0.20470 | -0.00038 (-0.00118, +0.00043) |
| MPNet · 1,072 | All priced DEV | 1,789 | 0.20438 | 0.20410 | 0.20410 | 0.20400 | +0.00027 (-0.00032, +0.00087) |
| BGE · 1,072 | Original reports | 246 | 0.18965 | 0.18955 | 0.18945 | 0.18954 | +0.00010 (-0.00187, +0.00207) |
| BGE · 1,072 | Additional reports | 128 | 0.22364 | 0.22455 | 0.22443 | 0.22545 | -0.00090 (-0.00425, +0.00245) |
| BGE · 1,072 | Other priced DEV | 1,415 | 0.20432 | 0.20473 | 0.20472 | 0.20545 | -0.00041 (-0.00130, +0.00047) |
| BGE · 399 | Earlier TRAIN | 1,228 | 0.22170 | 0.22134 | 0.22131 | 0.22115 | +0.00036 (-0.00046, +0.00117) |
| MPNet · 399 | Earlier TRAIN | 1,228 | 0.22181 | 0.22119 | 0.22118 | 0.22071 | +0.00062 (-0.00013, +0.00138) |
| BGE · 646 | All priced DEV | 1,789 | 0.20343 | 0.20398 | 0.20397 | 0.20489 | -0.00055 (-0.00141, +0.00031) |
| MPNet · 646 | All priced DEV | 1,789 | 0.20438 | 0.20403 | 0.20406 | 0.20398 | +0.00035 (-0.00036, +0.00106) |
| BGE · 646 | Original reports | 246 | 0.19071 | 0.18956 | 0.18956 | 0.18879 | +0.00115 (-0.00117, +0.00346) |
| BGE · 646 | Additional reports | 128 | 0.22315 | 0.22541 | 0.22532 | 0.22782 | -0.00225 (-0.00568, +0.00117) |
| BGE · 646 | Other priced DEV | 1,415 | 0.20386 | 0.20455 | 0.20455 | 0.20561 | -0.00069 (-0.00166, +0.00027) |

With 1,072 TRAIN teachers, the actual BGE article signal changed the median DEV probability by 0.77 percentage points relative to the expected one. An independent refit with only the numerical card scored 0.20421 on priced DEV. Refitting the scout reader with text alone gave 0.20366. Both corrections still start from lineups.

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
| Qwen4 | All priced | 0.20454 | 0.20520 | 0.20525 | 0.20560 | 0.20513 | 0.20142 |
| Qwen4 | With reports | 0.20217 | 0.20240 | 0.20243 | 0.20266 | 0.20241 | 0.19915 |
| Qwen4 | Additional reports | 0.21946 | 0.21899 | 0.21894 | 0.21877 | 0.21905 | 0.21422 |
| Compact Qwen | All priced | 0.20454 | 0.20501 | 0.20502 | 0.20489 | 0.20485 | 0.20142 |
| Compact Qwen | With reports | 0.20217 | 0.20269 | 0.20251 | 0.20197 | 0.20251 | 0.19915 |
| Compact Qwen | Additional reports | 0.21946 | 0.21929 | 0.21895 | 0.21869 | 0.21932 | 0.21422 |

### How much should one night of shooting change the ratings?

Adapt the [Nylon Calculus shooting adjustment](https://fansided.com/2018/01/08/nylon-calculus-calculating-luck-adjusted-ratings/) to chronological team ratings. Estimate each shooter’s three-point and foul shooting percentages before each game day. Start with 250 attempts at 36% and 80 free throws at 78%. Discount previous experience by 25% each offseason. After the day ends, subtract 35% of the difference between actual and expected three-point scoring and 35% of 0.78 times the free-throw difference. Keep the ordinary rating update for the 541 TRAIN games without complete player lines. The league comparison gives every shooter the same percentages.

**Estimating the discount.** After seeing the DEV result for the fixed 70% setting, check whether earlier observations support it. For each season, regress past errors in predicted point margin on the shooting surprises, with an intercept. Constrain the slope to the range from zero to one. Recalculate team strength under this discount for the upcoming season. The alternative update takes inspiration from [Manner’s dynamic NBA strength model](https://wisostat.uni-koeln.de/sites/statistik/user_upload/NBA_revision2.pdf). Multiply the observation variance in the strength update by the fraction of margin error variance remaining. A game before tipoff still carries the full uncertainty about shooting.

On 13,197 earlier margins through 2023-04-09, the discount is 70.33% and the remaining variance is 64.61%. Applying the variance change moves Brier by -0.00013 on all priced DEV games (joint 95% interval -0.00095 to +0.00068). The fitted coefficients use TRAIN alone. This check shares the original DEV games and remains exploratory.

| Method | Earlier TRAIN | Earlier reports | 1,789 priced DEV | 374 with reports | 128 additional |
| --- | ---: | ---: | ---: | ---: | ---: |
| Moneyline | — | — | 0.20142 | 0.19915 | 0.21422 |
| Lineups | 0.21808 | 0.21971 | 0.20422 | 0.20229 | 0.22482 |
| League rates | 0.21897 | 0.21923 | 0.20474 | 0.20078 | 0.22476 |
| Player rates | 0.21848 | 0.21948 | 0.20450 | 0.20052 | 0.22433 |
| Double the correction | 0.22039 | 0.22047 | 0.20627 | 0.19944 | 0.22295 |
| Fit discount on earlier margins | 0.22039 | 0.22049 | 0.20629 | 0.19943 | 0.22294 |
| Also fit update variance | 0.22070 | 0.22085 | 0.20616 | 0.19940 | 0.22374 |
| Reverse the correction | 0.21904 | 0.22093 | 0.20523 | 0.20495 | 0.22534 |
| Refit without adjustment | 0.22062 | 0.22439 | 0.20559 | 0.20310 | 0.22498 |
| Refit with league rates | 0.22099 | 0.22392 | 0.20564 | 0.20236 | 0.22587 |
| Refit with player rates | 0.22086 | 0.22416 | 0.20564 | 0.20224 | 0.22544 |
| Pick on earlier forecasts | 0.21862 | 0.21971 | 0.20422 | 0.20229 | 0.22482 |
| Original + Qwen4 | 0.21760 | 0.21867 | 0.20519 | 0.20238 | 0.22275 |
| Player rates + Qwen4 | 0.21757 | 0.21807 | 0.20538 | 0.20094 | 0.22220 |
| Refit with player rates + Qwen4 | 0.21865 | 0.22061 | 0.20628 | 0.20251 | 0.22248 |

The first correction changes the rating in the existing lineup forecast. The refit supplies the change to matched networks learning home wins and point margins on all 13,208 TRAIN games. The last three rows learn how much to trust the same guided Qwen4 forecast, trained with 646 report triples. On all priced DEV games, replacing league with player rates changed Brier by -0.00024 (-0.00089 to +0.00042). The retrained version changed Brier by +0.00005 (-0.00076 to +0.00086) relative to its unadjusted retraining control. Both are simultaneous 95% intervals over game dates.

### Does the writer correct lineup errors?

Use [Tiwari et al.](https://arxiv.org/abs/2609.12101) to separate standalone accuracy from the value of a correction. Define the change as the writer’s probability minus the lineup forecast. **Gain** averages twice the change times the lineup error (outcome minus forecast). **Cost** averages the squared change. Gain minus cost is the Brier improvement from switching entirely to the writer. The same decomposition applies to adjusting lineups with scout judgments. A negative gain argues against moving even a small fixed fraction toward that model on the observed games.

For the **Blend** column, estimate signed weights summing to one on earlier out-of-season probabilities. Refit by season, freeze for DEV and shrink each source group toward the overall coefficients with 50 games of prior weight. Use one group without scouts and three groups with scouts based on how many full team PDFs supplied text. The count refers to the material supplied, independently of other sources collected afterward. Score only games with a pregame price.

| Writer and TRAIN triples | Group | Games | Writer gain | Cost | Scout gain | Cost | Blend | Lineups | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · 646 | Additional DEV | 128 | +0.01205 | 0.01017 | -0.00196 | 0.00214 | 0.22317 | 0.22482 | 0.21422 |
| Qwen4 · 646 | All DEV reports | 374 | +0.00077 | 0.01010 | +0.00210 | 0.00168 | 0.20324 | 0.20229 | 0.19915 |
| Qwen4 · 646 | All priced DEV | 1,789 | -0.00357 | 0.00956 | +0.00044 | 0.00035 | 0.20541 | 0.20422 | 0.20142 |
| Qwen4 · 646 | Earlier TRAIN | 5,811 | +0.00594 | 0.01247 | -0.00006 | 0.00020 | 0.21738 | 0.21799 | 0.21092 |
| Qwen4 · 646 | TRAIN with reports | 455 | +0.00688 | 0.01672 | -0.00075 | 0.00261 | 0.22232 | 0.22318 | 0.21952 |
| Qwen4 · 646 | All priced DEV | 1,789 | -0.00360 | 0.00954 | +0.00058 | 0.00020 | 0.20539 | 0.20422 | 0.20142 |
| Qwen4 · 646 | Reports | 246 | -0.00509 | 0.01006 | +0.00422 | 0.00144 | 0.19288 | 0.19057 | 0.19131 |
| Qwen4 · 646 | Zero PDFs | 90 | -0.00827 | 0.01043 | +0.00108 | 0.00115 | 0.20488 | 0.19963 | 0.20059 |
| Qwen4 · 646 | One PDF | 117 | -0.00717 | 0.01043 | +0.00691 | 0.00173 | 0.19820 | 0.19698 | 0.19611 |
| Qwen4 · 646 | Two PDFs | 39 | +0.00847 | 0.00810 | +0.00337 | 0.00126 | 0.14920 | 0.15042 | 0.15546 |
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

Qwen4 · 646 TRAIN triples. The PDF-specific blend changed Brier by +0.00117 against lineups (-0.00012 to +0.00247). Recalibration gave 0.20484. Using one set of weights gave 0.20530. Adding the direct scout adjustment gave 0.20541. Compact Qwen · 646 TRAIN triples. The PDF-specific blend changed Brier by +0.00094 against lineups (-0.00049 to +0.00237). Recalibration gave 0.20589. Using one set of weights gave 0.20508. Adding the direct scout adjustment gave 0.20522. Intervals use a simultaneous 95% date bootstrap for the 30 contrasts in each comparison. Recalibration fits an isotonic curve to earlier out-of-season predictions. The direct adjustment equals lineups until a prior season of reports is available.

### Compact Qwen and answer bias on 646 TRAIN triples

For each fit, ask the letter question on its own earlier TRAIN reports. The guided adapter’s average log odds for Home were -0.48, +0.45 and +1.47 for the fits with 187, 399 and 646 triples. Home won 206 of the 374 priced DEV games. Every row below asks before the model writes. The row labels describe training.

| Training | Home picks | Raw | Recenter | Calibrate | Standardize first | Four formats | Adjust head | Adjust lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 374 | 0.26735 | 0.24468 | 0.24621 | 0.24521 | 0.24653 | 0.20808 | 0.20184 |
| Guided | 374 | 0.31134 | 0.24328 | 0.24937 | 0.24498 | 0.24523 | 0.20724 | 0.20185 |
| Blind | 374 | 0.34036 | 0.24938 | 0.25577 | 0.24755 | 0.24673 | 0.20762 | 0.20202 |
| Guided · answer first | 374 | 0.26444 | 0.24186 | 0.25172 | 0.23462 | 0.23471 | 0.20766 | 0.20215 |
| Guided · twelve prompts | 374 | 0.28882 | 0.24313 | 0.24705 | 0.24423 | 0.24387 | 0.20769 | 0.20183 |
| Guided · answer twelve first | 374 | 0.25478 | 0.24203 | 0.25077 | 0.23649 | 0.23627 | 0.20914 | 0.20312 |

Adapt [contextual calibration](https://proceedings.mlr.press/v139/zhao21c.html) and [batch calibration](https://arxiv.org/abs/2309.17249) to a chronological forecast. Estimate a prompt’s center and scale exclusively from previous games using that fit. Recenter letter log odds around the home rate from all earlier TRAIN games. For the next two columns calibrate on 459 past forecasts with or without standardization. The last three columns learn from letters, team names, digits and yes/no questions. The guided correction changes lineup Brier by -0.00045 (simultaneous date interval -0.00238 to +0.00149).

### Compact Qwen training more layers

Keep the original joint outcome and writing adapter. Train four preceding layers on all 646 matched teacher reports for one more pass. Sample 128 positions through each report, including the final token, and add a win question after the report. At evaluation use the forecast head before the model writes. Both arms use the same 459 earlier forecasts to learn a separate gate.

| Model | Earlier head | DEV head | DEV gate |
| --- | ---: | ---: | ---: |
| One layer, pregame | 0.22142 | 0.20179 | 0.19411 |
| One layer, postmortem | 0.22161 | 0.20159 | 0.19436 |
| Five layers, pregame | 0.22165 | 0.20161 | 0.19401 |
| Five layers, postmortem | 0.22220 | 0.20153 | 0.19400 |

Against the original guided blend, the final guided blend changed Brier by -0.00036 (simultaneous date interval -0.00154 to +0.00082) on 246 DEV games.

### Qwen4 and answer bias on 646 TRAIN triples

For each fit, ask the letter question on its own earlier TRAIN reports. The guided adapter’s average log odds for Home were -0.38, -0.07 and +0.66 for the fits with 187, 399 and 646 triples. Home won 206 of the 374 priced DEV games. Every row below asks before the model writes. The row labels describe training.

| Training | Home picks | Raw | Recenter | Calibrate | Standardize first | Four formats | Adjust head | Adjust lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 167 | 0.30895 | 0.30411 | 0.22847 | 0.22913 | 0.22657 | 0.21162 | 0.20237 |
| Guided | 362 | 0.24723 | 0.23767 | 0.24913 | 0.23753 | 0.22857 | 0.22786 | 0.20251 |
| Blind | 309 | 0.23592 | 0.22971 | 0.23993 | 0.23261 | 0.22623 | 0.22711 | 0.20230 |
| Guided · answer first | 329 | 0.23664 | 0.22901 | 0.23860 | 0.23261 | 0.22765 | 0.22850 | 0.20264 |

Adapt [contextual calibration](https://proceedings.mlr.press/v139/zhao21c.html) and [batch calibration](https://arxiv.org/abs/2309.17249) to a chronological forecast. Estimate a prompt’s center and scale exclusively from previous games using that fit. Recenter letter log odds around the home rate from all earlier TRAIN games. For the next two columns calibrate on 459 past forecasts with or without standardization. The last three columns learn from letters, team names, digits and yes/no questions. The guided correction changes lineup Brier by +0.00022 (simultaneous date interval -0.00088 to +0.00133).
### Is there enough information for three scouts?

The enlarged packet list covers 1,072 TRAIN games and 375 DEV games. These are input counts. Keep three changes separate.

- Give the existing reader the other 129 DEV reports without changing its weights.
- Restore missing team text for 21 of the original TRAIN games and 22 original DEV games. Replay the unchanged scout by request hash. Recompute the other two scouts and, on TRAIN, both teachers. This comparison holds the number of games fixed.
- Add 426 TRAIN games. Of these, 302 have a shared article and both teams’ notes, while 124 have both teams’ notes. Use all 375 original and follow-up DEV games to check the effect of more training. A supplemental comparison combines both interventions.

Across all packets, OCR recovered 49 team sheets covering 1,502 pages. Verify the source hash, page count, transcription program and pregame timestamp. Four other documents failed the pregame screen and remain excluded. All 30 teams appear in each split. Cleveland appears 54 times on DEV and New York appears once, so league coverage still varies by team.

**Did later material reach the scouts?** Reconstruct all 4,341 Claude requests and answers from the saved receipts. Every request included the full screened text for its role. The team scouts got their own notes and any shared preview. The matchup scout got both sides. The 4,023 source entries contain 8,653,095 tokens under the BGE tokenizer. Of these, 7,960,762 follow the first 184 of their document. This count is for scout inputs. The separate encoder experiment uses the larger article collection.

Count a report if a phrase of four consecutive words appears only after token 184, excluding phrases also present elsewhere in its prompt. Require at least three words with letters other than a masked X. Run a second check with decimal numbers. Compare with up to five other reports from the same role and season, matched on whether a preview exists. For each comparison, exclude words and numbers visible elsewhere in each report’s own prompt. Only reports with later text of that type enter each row. Common basketball language and numbers create accidental matches. A match alone cannot establish whether a claim was correct or changed the prediction.

| Split and source | Reports | Phrase | Other games | Decimal | Other games |
| --- | ---: | ---: | ---: | ---: | ---: |
| TRAIN · Preview | 2,241 | 25.1% | 5.4% | 8.7% | 0.1% |
| TRAIN · Team notes | 2,711 | 53.6% | 32.8% | 16.0% | 1.3% |
| TRAIN · Either | 3,042 | 58.4% | 33.6% | 20.6% | 1.8% |
| DEV · Preview | 1,125 | 33.5% | 6.7% | 10.8% | 0.1% |
| DEV · Team notes | 981 | 52.3% | 35.6% | 13.4% | 1.4% |
| DEV · Either | 1,125 | 65.7% | 39.0% | 22.0% | 2.1% |

This distinction matters for decimals. In DEV team notes, 29.3% of other games’ answers matched a later number if the comparison could also use numbers from its own opening or card. Applying the exclusion to both sides gives 1.4%.

**Should later details earn more trust?** Compare two forecasts, shooting-adjusted lineups and the same baseline with all 12 scout signals. Fit the scout adjustment on 1,072 TRAIN triples. Fit the weighting network on 712 earlier out-of-season forecasts. Its source inputs include document lengths, number of PDFs, and which sources have later text. Add counts of scouts matching a later phrase or decimal. The shuffle moves only the TRAIN match counts between games of the same season with the same PDF count and preview availability. No other game’s report enters the forecast.

**Weighting small changes.** The full scout adjustment raised Brier on the 343 priced report games in 2021–22 and lowered it on the 363 games in 2022–23. Pooling earlier forecasts put the best constant weight at 0%. The original network gave the adjustment 4.5% on DEV. Adding the matches moved its Brier by less than one millionth. Check whether the penalty overwhelms the signal by fitting a second network with and without scaling. Divide the change in Brier by the mean squared difference between its two earlier forecasts (0.000082) before applying the same penalty. This increased the weight from 5.7% to 31.0% and changed DEV Brier by -0.00035 (-0.00138 to +0.00069).

All rows use priced games with three reports. The table uses the scaled network. The scout counts refer to phrase matches. These groups differ in team mix and difficulty. The relevant comparison is within a row.

| Games | N | Baseline | All scouts | Source inputs | Add matches | Shuffle | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 TRAIN | 363 | 0.22192 | 0.22144 | 0.22180 | 0.22182 | 0.22173 | 0.22132 |
| All DEV | 374 | 0.19944 | 0.19834 | 0.19889 | 0.19901 | 0.19878 | 0.19915 |
| Additional DEV | 128 | 0.22295 | 0.22326 | 0.22277 | 0.22291 | 0.22268 | 0.21422 |
| Up to one scout | 95 | 0.22756 | 0.22729 | 0.22756 | 0.22749 | 0.22761 | 0.22552 |
| Two or three scouts | 279 | 0.18986 | 0.18848 | 0.18913 | 0.18932 | 0.18896 | 0.19017 |
| No decimal match | 202 | 0.20719 | 0.20611 | 0.20684 | 0.20705 | 0.20657 | 0.20226 |
| At least one decimal match | 172 | 0.19033 | 0.18921 | 0.18956 | 0.18957 | 0.18963 | 0.19549 |

Adding matches to the scaled network changed DEV Brier by +0.00012 (joint 95% interval -0.00059 to +0.00083). Two fixed rules used the scout adjustment only with at least two phrase matches in distinct reports (0.19841) or at least one matching decimal (0.19892). These are exploratory comparisons.

**Revised documents.** 43 of 43 packets produced complete triples. Keep the original where a replacement was unavailable. The read-only comparison supplies the new DEV text to the original fit. The fit-only comparison uses updated TRAIN reports and original DEV inputs.

| DEV group | Games | Original | Read only | Fit only | Both | Lineups | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Scanned sheets | 15 | 0.16262 | 0.15753 | 0.16429 | 0.15793 | 0.15785 | 0.14432 |
| Revised sources | 7 | 0.24315 | 0.23956 | 0.24223 | 0.24389 | 0.24469 | 0.24577 |
| All changes | 22 | 0.18825 | 0.18363 | 0.18909 | 0.18528 | 0.18548 | 0.17660 |
| Original DEV sample | 246 | 0.18780 | 0.18738 | 0.18851 | 0.18817 | 0.19057 | 0.19131 |

Changing both inputs and training moved Brier by -0.00297 on the 22 affected games (simultaneous 95% date interval -0.01918 to +0.01325).

**More TRAIN games.** The same four-topic adjustment fitted with 646 and 1,072 complete triples scored 0.20187 and 0.20163 on the same 374 priced DEV games. The difference is -0.00024 (-0.00407 to +0.00360). Fitting only on the 758 triples with a common preview scored 0.20147. Restoring the earlier missing documents as well scored 0.20163, compared with 0.20229 for lineups and 0.19915 for prices. The difference from the market is +0.00248 (-0.00676 to +0.01173). On all 1,789 priced DEV games, including the fallback, that reader scored 0.20408 against 0.20142 for the market.

**Compact Qwen with a separate combination network.** For the original fit, insert only the new DEV inputs. Verify that all earlier forecasts are unchanged. The writer learns from postmortem-guided columns. The two-way network combines its probabilities with lineups. The three-way networks also see lineups corrected by the four basketball topics. They compare writers trained on pregame versus guided columns. Train the global network on every earlier forecast and the others on earlier games with scouting reports.

| Training | Priced cases | Games | Writer | Two-way | Three-way pregame | Three-way guided | Guided global | Four topics | Lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original fit | Additional DEV | 128 | 0.22159 | 0.22189 | 0.22211 | 0.22227 | 0.22059 | 0.22891 | 0.22482 | 0.21422 |
| Original fit | Full paired DEV | 374 | 0.20859 | 0.20227 | 0.20464 | 0.20440 | 0.20390 | 0.20187 | 0.20229 | 0.19915 |
| Original fit | All priced DEV | 1,789 | 0.21008 | 0.20421 | 0.20471 | 0.20466 | 0.20523 | 0.20413 | 0.20422 | 0.20142 |

With the original fit, the two-way model changed Brier against lineups by -0.00003 (simultaneous 95% date interval -0.00475 to +0.00470). The guided three-way model changed Brier against prices by +0.00526 over 374 paired games (simultaneous 95% date interval -0.00522 to +0.01573).

**Qwen4 with a separate combination network.** For the original fit, insert only the new DEV inputs. Verify that all earlier forecasts are unchanged. The writer learns from postmortem-guided columns. The two-way network combines its probabilities with lineups. The three-way networks also see lineups corrected by the four basketball topics. They compare writers trained on pregame versus guided columns. Train the global network on every earlier forecast and the others on earlier games with scouting reports.

| Training | Priced cases | Games | Writer | Two-way | Three-way pregame | Three-way guided | Guided global | Four topics | Lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original fit | Additional DEV | 128 | 0.22294 | 0.22532 | 0.22089 | 0.22255 | 0.22328 | 0.22891 | 0.22482 | 0.21422 |
| Original fit | Full paired DEV | 374 | 0.21161 | 0.20444 | 0.20778 | 0.20401 | 0.20325 | 0.20187 | 0.20229 | 0.19915 |
| Original fit | All priced DEV | 1,789 | 0.21734 | 0.20467 | 0.20537 | 0.20458 | 0.20542 | 0.20413 | 0.20422 | 0.20142 |

With the original fit, the two-way model changed Brier against lineups by +0.00214 (simultaneous 95% date interval -0.00280 to +0.00709). The guided three-way model changed Brier against prices by +0.00486 over 374 paired games (simultaneous 95% date interval -0.00594 to +0.01567).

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
| BGE | Priced DEV | 1,789 | 0.23815 | 0.20422 | 0.20481 | 0.20534 | 0.20142 |
| BGE | One note | 920 | 0.24804 | 0.19971 | 0.20070 | 0.20164 | 0.19580 |
| BGE | Both teams | 375 | 0.24520 | 0.20191 | 0.20123 | 0.20177 | 0.19880 |
| BGE | Two PDFs | 90 | 0.22909 | 0.18389 | 0.18289 | 0.18483 | 0.18093 |

With MiniLM, adding the team reader changes Brier by +0.00040 on priced games with both notes (simultaneous date interval -0.00311 to +0.00391). Keeping the gate fixed and replacing the notes forecast with lineups gives a contrast of -0.00051 in favor of the original when negative (-0.00434 to +0.00332).
With BGE, adding the team reader changes Brier by +0.00054 on priced games with both notes (simultaneous date interval -0.00300 to +0.00409). Keeping the gate fixed and replacing the notes forecast with lineups gives a contrast of -0.00053 in favor of the original when negative (-0.00437 to +0.00331).

### Can Compact Qwen read team strength from the scouts?

Use [distillation with training-only information](https://arxiv.org/abs/1511.03643) to separate two questions. Can a language representation recover a measured difference in team strength? Can that improve a win forecast? Give the report reader a continuous TRAIN target computed from opponent-adjusted form and rest. The target uses no price and no lineup network forecast. At inference, read the text before the numerical card. The prompt-end control includes the card. Compare earlier-season fits on 247 TRAIN triples with the fit on all 646 TRAIN triples evaluated on 375 DEV games.

| Reader | Earlier TRAIN | DEV | DEV AUC | Home picks / 375 |
| --- | ---: | ---: | ---: | ---: |
| End of reports | 0.24116 | 0.24888 | 0.511 | 343 |
| End of prompt with numerical card | 0.23560 | 0.23849 | 0.606 | 296 |
| Teach strength at end of reports | 0.24570 | 0.24592 | 0.569 | 373 |
| Pool unmarked paragraphs | 0.24719 | 0.24635 | 0.542 | 305 |
| Teach strength from paragraphs | 0.24442 | 0.24473 | 0.565 | 360 |
| Reassign strength by season | 0.24483 | 0.24812 | 0.480 | 375 |
| Learn teacher emphasis as well | 0.24463 | 0.24541 | 0.558 | 373 |
| Fixed blend with lineups | 0.21530 | 0.20207 | 0.746 | 218 |
| Separate combination network | 0.22251 | 0.20751 | 0.726 | 228 |
| Combine after learning emphasis | 0.22459 | 0.20315 | 0.735 | 224 |

On DEV, predicting strength from the paragraphs changed mean squared error by -0.00270 against the training mean (-0.00420 to -0.00120). Switching from binary to continuous targets changed win Brier by -0.00162 using the same paragraphs (-0.00995 to +0.00672). These are separate simultaneous 95% date intervals for the two questions.

### Can Qwen4 read team strength from the scouts?

Use [distillation with training-only information](https://arxiv.org/abs/1511.03643) to separate two questions. Can a language representation recover a measured difference in team strength? Can that improve a win forecast? Give the report reader a continuous TRAIN target computed from opponent-adjusted form and rest. The target uses no price and no lineup network forecast. At inference, read the text before the numerical card. The prompt-end control includes the card. Compare earlier-season fits on 247 TRAIN triples with the fit on all 646 TRAIN triples evaluated on 375 DEV games.

| Reader | Earlier TRAIN | DEV | DEV AUC | Home picks / 375 |
| --- | ---: | ---: | ---: | ---: |
| End of reports | 0.24744 | 0.24919 | 0.504 | 338 |
| End of prompt with numerical card | 0.24677 | 0.24537 | 0.556 | 353 |
| Teach strength at end of reports | 0.24692 | 0.24561 | 0.555 | 363 |
| Pool unmarked paragraphs | 0.24971 | 0.24342 | 0.575 | 329 |
| Teach strength from paragraphs | 0.24562 | 0.24364 | 0.588 | 350 |
| Reassign strength by season | 0.24336 | 0.24959 | 0.460 | 370 |
| Learn teacher emphasis as well | 0.24573 | 0.24670 | 0.534 | 373 |
| Fixed blend with lineups | 0.21578 | 0.20202 | 0.746 | 219 |
| Separate combination network | 0.21515 | 0.20836 | 0.725 | 222 |
| Combine after learning emphasis | 0.22106 | 0.20736 | 0.728 | 227 |

On DEV, predicting strength from the paragraphs changed mean squared error by -0.00447 against the training mean (-0.00612 to -0.00281). Switching from binary to continuous targets changed win Brier by +0.00022 using the same paragraphs (-0.00711 to +0.00755). These are separate simultaneous 95% date intervals for the two questions.

### What information does fine-tuning add to Qwen4’s answer?

Adapt the idea of comparing model logits from [Liu et al.](https://arxiv.org/abs/2401.08565) to the two possible answers. Hold the reports, pregame numerical card and twelve question variants fixed. Average the log odds within each of four formats before averaging formats. Take differences across checkpoints. Each row either forecasts alone after logistic calibration or shifts the lineup forecast by one fitted coefficient. The shuffle reassigns that signal within each earlier season during fitting. For the centered comparison, subtract each checkpoint’s average response on earlier TRAIN prompts before differencing.

| Answer signal | Earlier TRAIN blend | DEV AUC | DEV calibrated | DEV blend | Shuffled fit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen model | 0.21402 | 0.703 | 0.22398 | 0.19086 | 0.19071 |
| Tuned to answer | 0.21401 | 0.703 | 0.22950 | 0.19085 | 0.19071 |
| Total training change | 0.21403 | 0.299 | 0.22343 | 0.19083 | 0.19070 |
| Joint writing and forecast head | 0.21405 | 0.296 | 0.22646 | 0.19079 | 0.19070 |
| Added probability loss | 0.21409 | 0.303 | 0.22430 | 0.19080 | 0.19059 |
| Added loss after a draft | 0.21394 | 0.303 | 0.22175 | 0.19131 | 0.19095 |
| Change with pregame teacher | 0.21404 | 0.297 | 0.22438 | 0.19085 | 0.19072 |
| Difference between the two teachers | 0.21582 | 0.321 | 0.25592 | 0.19051 | 0.19051 |
| Centered change | 0.21403 | 0.299 | 0.22370 | 0.19087 | 0.19073 |
| Compact change applied to Qwen4 | 0.21401 | 0.703 | 0.22436 | 0.19084 | 0.19070 |

Fit on 212 earlier forecasts to evaluate 247 TRAIN games in 2022–23. Fit on all 459 earlier forecasts to evaluate the 246 original DEV report games. The change in Brier from adding the postmortem training difference to lineups was +0.00026 (simultaneous 95% date interval -0.00069 to +0.00122). AUC refers to the raw signal before calibration. The difference between teachers can include sampling variability in the training columns.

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
| Qwen4 blend from the two probabilities | 0.21741 | 0.20500 | 0.19262 |
| Qwen4 blend with article evidence | 0.21755 | 0.20548 | 0.19345 |
| Cutoff moneyline | — | 0.20142 | 0.19131 |

Relative to the forecast with participation news, four topics changed Brier on priced games by -0.00004 (simultaneous 95% date interval -0.00054, +0.00046). The blend learns the text weight on earlier forecasts. Giving it the reader's opinions and the extent of disagreement between passages did not improve Compact Qwen's blend.

**Hold the fitted article reader fixed and change only its input.** Average the three Claude readings before applying the article coefficients. Brier changed from 0.18997 to 0.19083 on 246 DEV games (+0.00086, simultaneous 95% interval -0.00100, +0.00273). The change was -0.00070 on the first 95 and +0.00185 on the next 151. The separate twelve-weight correction keeps the scouts' roles distinct and starts at the lineup forecast, so it changes more than just the source.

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

**Qwen4.** On games with reports the gate assigns average weights of 80.1% to lineups, 0.3% to adjusted lineups and 19.5% to Qwen. Its Brier change against adjusted lineups is +0.00657 (simultaneous 95% date interval -0.00293, +0.01608). Fitting with the longer history gives Qwen 23.4% on these games.

| Forecast | Paired TRAIN 2022–23 | Paired DEV | Paired 2023–24 | Paired 2024–25 through Jan 15 | All quoted DEV |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cutoff moneyline | — | 0.19131 | 0.20158 | 0.16998 | 0.20142 |
| Lineups | 0.21405 | 0.19057 | 0.20334 | 0.16407 | 0.20422 |
| Lineups with scout adjustment | 0.22217 | 0.18780 | 0.19927 | 0.16399 | 0.20384 |
| Independent Qwen | 0.22241 | 0.20572 | 0.22000 | 0.17608 | 0.21735 |
| Qwen with scout adjustment | 0.23036 | 0.20260 | 0.21540 | 0.17604 | 0.21692 |
| Learned blend of lineups and Qwen | 0.21349 | 0.19357 | 0.20693 | 0.16585 | 0.20463 |
| Three forecasts with fixed weights | 0.22001 | 0.19198 | 0.20511 | 0.16473 | 0.20441 |
| Three forecasts with learned weights | 0.22155 | 0.19437 | 0.20833 | 0.16540 | 0.20474 |
| Learned weights with pregame teacher | 0.21952 | 0.20096 | 0.21593 | 0.16988 | 0.20565 |
| Learned weights without writing loss | 0.22322 | 0.20363 | 0.21672 | 0.17646 | 0.20601 |
| Learned weights with longer history | 0.22197 | 0.19283 | 0.20558 | 0.16637 | 0.20537 |
| Longer history, protect weak seasons with two forecasts | 0.21363 | 0.19138 | 0.20424 | 0.16469 | 0.20483 |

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

### Do players who share minutes need a joint rating?

Extend [Manner’s dynamic team ratings](https://wisostat.uni-koeln.de/sites/statistik/user_upload/NBA_revision2.pdf) to keep the covariance between teams and individual players. Players who usually appear together provide limited evidence about their separate contributions. This filter updates their ratings together. We have whole-game minutes, so we cannot tell how often they were on the court together.

Predict minutes before tipoff. After all forecasts on a date, update from either the projected minutes or the actual minutes in 14,378 complete player boxes. Missing boxes keep the projection. A player without a known rate has a neutral prior contribution. The shooting discount subtracts 70% of the surprise in threes and free throws from the update. The faster response assumes a 10-point observation error instead of 13.3. On a TRAIN replay, changing results and minutes from March 25, 2017 onward left that day’s and all earlier predictions unchanged.

| Daily ratings | TRAIN 5,829 | TRAIN reports 646 | DEV 1,794 | DEV reports 375 | Priced 1,789 | Priced reports 374 | Additional priced 128 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Lineup network | 0.21808 | 0.21971 | 0.20413 | 0.20212 | 0.20422 | 0.20229 | 0.22482 |
| Shooting-adjusted lineups | 0.22039 | 0.22047 | 0.20624 | 0.19933 | 0.20627 | 0.19944 | 0.22295 |
| Separate player uncertainty | 0.22061 | 0.22367 | 0.21074 | 0.20875 | 0.21068 | 0.20863 | 0.21864 |
| Joint · projected minutes | 0.21849 | 0.22063 | 0.20742 | 0.20512 | 0.20736 | 0.20493 | 0.21550 |
| Joint · earlier realized minutes | 0.21877 | 0.22109 | 0.20774 | 0.20461 | 0.20768 | 0.20443 | 0.21479 |
| Joint · projected with discount | 0.21827 | 0.21980 | 0.20663 | 0.20067 | 0.20648 | 0.20035 | 0.21210 |
| Joint · realized with discount | 0.21832 | 0.21952 | 0.20720 | 0.20054 | 0.20707 | 0.20026 | 0.21251 |
| Also respond faster | 0.21959 | 0.22054 | 0.20837 | 0.20174 | 0.20824 | 0.20149 | 0.21269 |
| Smaller player effects | 0.21797 | 0.21902 | 0.20736 | 0.20057 | 0.20724 | 0.20029 | 0.21328 |
| Update expected minutes from news | 0.21828 | 0.21952 | 0.20717 | 0.20065 | 0.20704 | 0.20038 | 0.21271 |
| Move that update to a teammate | 0.21834 | 0.21952 | 0.20732 | 0.20067 | 0.20719 | 0.20039 | 0.21254 |
| Blend three ratings at one weight | 0.21777 | 0.21798 | 0.20590 | 0.19921 | 0.20584 | 0.19910 | 0.21617 |
| Learn the weight per game | 0.21793 | 0.21771 | 0.20595 | 0.19929 | 0.20588 | 0.19917 | 0.21598 |
| News and lineups at one weight | 0.21782 | 0.21807 | 0.20581 | 0.19920 | 0.20575 | 0.19910 | 0.21623 |
| News and lineups per game | 0.21799 | 0.21780 | 0.20589 | 0.19953 | 0.20583 | 0.19942 | 0.21630 |
| Moneyline | — | — | — | — | 0.20142 | 0.19915 | 0.21422 |

On all priced games, tracking the covariance instead of separate uncertainties changed Brier by -0.00332 (-0.00525 to -0.00140). Updating from past realized minutes then changed it by +0.00032 (-0.00079 to +0.00144). Intervals jointly cover this family of date-resampled comparisons. Playing time can depend on the score, so this is a prediction check, with no causal interpretation.

Select the three ratings with lowest Brier on earlier TRAIN forecasts. The DEV fit uses smaller player effects, update expected minutes from news, joint · realized with discount. Blend their average with shooting-adjusted lineups. The fixed blend puts 58.9% on the average, and learned weights average 62.7%. The learned blend changes Brier against shooting-adjusted lineups by -0.00038 (-0.00271 to +0.00195) overall and -0.00026 (-0.00536 to +0.00484) with reports. The additional 128 games were inspected before this experiment.

### Does the same report help a different statistical model?

Freeze the two corrections from Claude’s skill judgments and Qwen4’s predicted paragraph emphasis. Apply their sum to three ratings. The original uses the shooting discount. The player blend combines that rating with three selected joint team and player models. Projected uses the joint model with the shooting discount and updates from historical projections. Half averages the original and player blend after text. On games without reports each variant keeps the unmodified lineup network.

A separate network weights the original rating and the player blend, each with and without the two corrections. The five-way version also has Qwen4’s postmortem-trained forecast. All variants use earlier forecasts to fit the weights. The 128 additional games had already been examined. These are exploratory alternatives, with no change to the chronological holdout.

| TRAIN triples | Games | N | Original with text | Player blend | Blend with text | Half | Projected with text | Four-way | Five-way | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 646 | 2022–23 TRAIN | 247 | 0.22318 | 0.21596 | 0.22534 | 0.22374 | 0.22668 | 0.22010 | 0.22028 | — |
| 646 | Priced reports | 374 | 0.19712 | 0.19917 | 0.19684 | 0.19665 | 0.19818 | 0.19948 | 0.20210 | 0.19915 |
| 646 | Additional | 128 | 0.22058 | 0.21598 | 0.21350 | 0.21672 | 0.20975 | 0.21993 | 0.21590 | 0.21422 |
| 646 | Two PDFs read | 72 | 0.17625 | 0.18384 | 0.17937 | 0.17758 | 0.18374 | 0.18497 | 0.17953 | 0.18785 |
| 646 | All priced | 1,789 | 0.20314 | 0.20357 | 0.20308 | 0.20304 | 0.20336 | 0.20363 | 0.20418 | 0.20142 |

**646 TRAIN triples.** Fit on 459 earlier forecasts. The five-way network gave the writer 47.3% weight on average. Compare the player blend plus readings with the moneyline over 38 weeks. The difference was -0.00231 (-0.01690 to +0.01228). It favored the model after dropping each team’s games in 29 of 30 cases, including a change of -0.00322 without Cleveland. Weighting clubs equally gave -0.00452. Against the market the difference was +0.00177 (-0.01579 to +0.01933) in 2023–24 and -0.01275 (-0.03999 to +0.01449) in the first part of 2024–25. Against the same blend without text the differences were -0.00431 (-0.01208 to +0.00346) and +0.00274 (-0.00654 to +0.01201). The incremental text effect on the 63 matched two-PDF cases relative to their controls was +0.00426 (-0.01921 to +0.02773). Intervals jointly cover these comparisons and resample weeks within each season. The team exclusions overlap.

**Earlier-game diagnostic.** We [registered this diagnostic](https://github.com/TommySini/nba-deep-learning-forecasting/blob/7d3b1e8de0af97a485d1ebacbd73d4e8a17cdbc8/docs/autoresearch.md#does-the-same-report-help-a-different-statistical-model) for the same 251 priced, earlier TRAIN games before scoring the new reports. This uses a separate family from the two preceding checks. The original published TRAIN outcomes were available to earlier model searches. Treat this as a check on new evidence, with no claim of independent game outcomes. Use the three ratings selected on older seasons, blended with the shooting-adjusted lineup network by the existing gate. Transport the fixed scout and paragraph adjustment unchanged. Add the difference between the locked paragraph forecast and its shooting baseline to the blend, then clip to 0.005 through 0.995. Compare against the unchanged blend, the original adjusted forecast and the price, jointly resampling dates. The plan fingerprint is `e20b3916367ddf60a47cd7a2dac7307778d597a6efb97dca0cc286fa44bf5446`.

### What fills the gap when we have fewer than three reports?

There are 375 DEV games with all three reports and 1,419 without. Five games lack a cutoff price. The first comparisons cover the whole schedule directly. The row labeled otherwise lineups uses the two text corrections on top of the player blend where the three reports exist. The remaining methods use the article and team notes model on all other games. A report set can use the shared preview and measurements even if a team document failed screening. The PDF column counts documents the agents actually read.

Fit a separate combination from earlier predictions of the document model, the player blend before and after both text adjustments, and the guided Qwen4 forecast. For the TRAIN comparison, score each month using prior months and keep the document forecast until an earlier sample exists. For DEV, fit on the preceding season only. Input cues include PDF count, length of the shorter source, the article and notes weight, and their disagreement. The learned version also sees disagreements with the statistics and writer forecasts. The shuffle exchanges training cues within pregame lineup strength groups. Thresholds and combinations followed inspection of DEV.

| TRAIN triples | Rule | TRAIN 1,230 | TRAIN reports | DEV 1,794 | All priced | Reports 374 | Other 1,415 | Additional 128 | Two PDFs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 646 | Moneyline | — | — | — | 0.20142 | 0.19915 | 0.20202 | 0.21422 | 0.18785 |
| 646 | Lineups | 0.22104 | 0.21405 | 0.20413 | 0.20422 | 0.20229 | 0.20473 | 0.22482 | 0.18743 |
| 646 | Article only | 0.22151 | 0.21537 | 0.20318 | 0.20323 | 0.20052 | 0.20394 | 0.22124 | 0.18794 |
| 646 | Article and team notes | 0.22172 | 0.21554 | 0.20308 | 0.20313 | 0.20003 | 0.20395 | 0.22082 | 0.18574 |
| 646 | Both readings, otherwise lineups | 0.22331 | 0.22534 | 0.20306 | 0.20308 | 0.19684 | 0.20473 | 0.21350 | 0.17937 |
| 646 | Player blend | 0.22180 | 0.21596 | 0.20293 | 0.20295 | 0.19917 | 0.20395 | 0.21598 | 0.18384 |
| 646 | Player blend with both readings | 0.22369 | 0.22534 | 0.20245 | 0.20246 | 0.19684 | 0.20395 | 0.21350 | 0.17937 |
| 646 | Shooting with both readings | 0.22325 | 0.22318 | 0.20246 | 0.20252 | 0.19712 | 0.20395 | 0.22058 | 0.17625 |
| 646 | Projected minutes with both readings | 0.22396 | 0.22668 | 0.20277 | 0.20274 | 0.19818 | 0.20395 | 0.20975 | 0.18374 |
| 646 | Mean of shooting and player variants | 0.22337 | 0.22374 | 0.20239 | 0.20242 | 0.19665 | 0.20395 | 0.21672 | 0.17758 |
| 646 | Qwen4 writer | 0.22260 | 0.21993 | 0.20494 | 0.20502 | 0.20905 | 0.20395 | 0.22091 | 0.18992 |
| 646 | Require two PDFs | 0.22217 | 0.21776 | 0.20282 | 0.20287 | 0.19880 | 0.20395 | 0.21901 | 0.17937 |
| 646 | Require 250 words per team | 0.22241 | 0.21900 | 0.20264 | 0.20269 | 0.19791 | 0.20395 | 0.21551 | 0.17938 |
| 646 | Hold weights fixed | 0.22188 | 0.21632 | 0.20313 | 0.20318 | 0.20025 | 0.20395 | 0.21758 | 0.18470 |
| 646 | Learn from source quality | 0.22166 | 0.21523 | 0.20298 | 0.20300 | 0.19943 | 0.20395 | 0.21676 | 0.18400 |
| 646 | Also use disagreement | 0.22165 | 0.21517 | 0.20347 | 0.20354 | 0.20197 | 0.20395 | 0.22136 | 0.18803 |
| 646 | Shuffle TRAIN cues | 0.22217 | 0.21777 | 0.20330 | 0.20334 | 0.20103 | 0.20395 | 0.21627 | 0.18590 |

**646 TRAIN triples.** There are 247 earlier training games with reports and 72 priced DEV games where both PDF sources reached the scouts. Replacing the fallback on 1,415 games changes full-schedule Brier by -0.00062 (-0.00173 to +0.00050). The resulting difference from the market is +0.00105 (-0.00345 to +0.00554). Intervals jointly cover the strategies within each group using date resampling.

### Can one team’s document stand in for three reports?

Estimate the adjustment from the scouts and Qwen4’s anticipated teacher highlights on earlier games, using only forecasts from fits that excluded the whole season. Give a game with two publications two equal half-weight examples, one per issuer. Keep a single example when no publication passes screening. Inputs include a pregame card, BGE representations of the complete preview and the available team’s document, with separate measurements for the author, team positions and exchanged team names. Fit on 2021–22 to score 2022–23. Use both preceding seasons for DEV.

Measure direction agreement on the 375 DEV games where we can compare with the actual report adjustment. Keep the original forecast there. Apply the estimate to games with missing reports. Neither and one refer to team documents in the wider index, with only screened text entering the model. The one-PDF subset requires a usable PDF.

| TRAIN triples | Method | Agreement | Priced 1,789 | No reports 1,415 | Neither 501 | One 914 | One PDF 346 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 646 | Moneyline | — | 0.20142 | 0.20202 | 0.21495 | 0.19493 | 0.18458 |
| 646 | Keep the document reader | — | 0.20246 | 0.20395 | 0.21450 | 0.19817 | 0.18995 |
| 646 | Card only | 46.9% | 0.20277 | 0.20433 | 0.21491 | 0.19853 | 0.19056 |
| 646 | Card and preview | 45.6% | 0.20255 | 0.20406 | 0.21454 | 0.19831 | 0.19036 |
| 646 | Pool both issuers | 46.7% | 0.20259 | 0.20412 | 0.21462 | 0.19836 | 0.19047 |
| 646 | One issuer per example | 47.2% | 0.20258 | 0.20409 | 0.21463 | 0.19832 | 0.19035 |
| 646 | Text alone | 48.8% | 0.20232 | 0.20376 | 0.21425 | 0.19801 | 0.18988 |
| 646 | Source style alone with card and preview | 46.7% | 0.20259 | 0.20410 | 0.21462 | 0.19834 | 0.19043 |
| 646 | Reverse the team signal | 45.1% | 0.20266 | 0.20420 | 0.21463 | 0.19848 | 0.19049 |
| 646 | Shuffle teacher changes | 49.6% | 0.20238 | 0.20384 | 0.21436 | 0.19808 | 0.19012 |
| 646 | Half the change | — | 0.20250 | 0.20400 | 0.21454 | 0.19822 | 0.19013 |
| 646 | Reverse the change | — | 0.20248 | 0.20397 | 0.21453 | 0.19817 | 0.18970 |

**646 TRAIN triples.** The direction agreed on 57.1% of earlier TRAIN forecasts and 47.2% on DEV. Correlation with the full adjustment was -0.026 on DEV. Adding the estimated change to the document reader on the remaining 1,415 priced games changed Brier by +0.00014 (-0.00051 to +0.00080, joint date interval).

### Can schedule and workload explain more of the gap?

Motivated by [eastward jet lag in the NBA](https://pubmed.ncbi.nlm.nih.gov/35784873/) and [back-to-back travel](https://pubmed.ncbi.nlm.nih.gov/34170248/), add scheduled hours between tipoffs, nominal time-zone changes and previous minutes for players expected to play. Use the designated host’s time zone, with a common Eastern clock for the [2020 restart](https://www.nba.com/news/nba-comeback-schedule-2019-20-seeding-games). Assume one hour of adaptation per night off. We have no observed itineraries, sleep data or complete neutral-venue list. The east column requires a remaining eastward shift for the home team. Back-to-back means at least one team played the previous day.

Calculate player workloads over the previous 4, 7 and 14 days. Changing minutes from March 29, 2017 onward left forecasts’ inputs through that date unchanged. Fit regularized corrections to earlier out-of-season lineup errors. The shuffle permutes earlier errors within season and back-to-back advantage. The document comparison freezes the 646-game fit.

| Forecast | Priced 1,789 | Reports 374 | Other 1,415 | Back-to-back 535 | East 55 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cutoff moneyline | 0.20142 | 0.19915 | 0.20202 | 0.19364 | 0.15467 |
| Lineups | 0.20422 | 0.20229 | 0.20473 | 0.19780 | 0.16263 |
| Rest and schedule density | 0.20437 | 0.20224 | 0.20494 | 0.19798 | 0.16304 |
| Clock changes | 0.20409 | 0.20178 | 0.20470 | 0.19758 | 0.16009 |
| Home return east | 0.20417 | 0.20228 | 0.20467 | 0.19762 | 0.16047 |
| Recent player minutes | 0.20446 | 0.20224 | 0.20504 | 0.19852 | 0.16476 |
| All schedule signals | 0.20439 | 0.20147 | 0.20517 | 0.19838 | 0.16245 |
| Shuffle earlier errors | 0.20443 | 0.20162 | 0.20518 | 0.19821 | 0.16667 |
| Fit on earlier margins | 0.20463 | 0.20187 | 0.20536 | 0.19968 | 0.16343 |
| Two readings with document fallback | 0.20246 | 0.19684 | 0.20395 | 0.19877 | 0.16658 |
| Add all schedule signals to that forecast | 0.20271 | 0.19644 | 0.20437 | 0.19942 | 0.16619 |

Adding all schedule signals changed Brier by +0.00018 (-0.00081 to +0.00116) against lineups and by +0.00025 (-0.00073 to +0.00123) against the document forecast. These intervals cover the schedule comparisons jointly over resampled game dates.

**Recalibration.** Compare unchanged probabilities with logistic, [beta](https://proceedings.mlr.press/v54/kull17a.html), isotonic and coverage-specific calibration on earlier TRAIN predictions. TRAIN favored logistic calibration for lineups. On 1,789 priced DEV games, applying it moved Brier from 0.20422 to 0.20487. Allowing another slope and intercept on games with three reports gave 0.20490. On the 246 common report games the corresponding scores were 0.19057, 0.19176 and 0.19203. On all priced games market probabilities separated home wins from losses slightly better (AUC 0.750, compared with 0.742). A monotone logistic transformation preserves the ranking.

### Can the combination network limit losses in difficult seasons?

Adapt [group-robust training](https://arxiv.org/abs/1911.08731) to the difference in Brier score against lineups. A difficult season can be hard for both models. Penalize the harm from adding text within each season. The objective gives 25% weight to average excess loss and 75% to a smooth maximum of seasonal excess losses (temperature 0.0005). Fit the same four-unit network across five seeds, using 9,519 earlier forecasts. Year affects only the training loss. The control randomly reassigns TRAIN season labels while preserving group sizes.

On 1,789 DEV games with a pregame moneyline, lineups score 0.20422 and the market scores 0.20142. The confidence columns see both forecasts’ certainty and disagreement. The source columns also see the pregame source types, document length and rotation context. The last column uses these same features with the reassigned years.

| Text model | Fixed weight | Confidence | Confidence with seasonal loss | Source details | Sources with seasonal loss | Reassigned years |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Phrases near teams | 0.20504 | 0.20510 | 0.20457 | 0.20658 | 0.20546 | 0.20653 |
| Compact Qwen | 0.20500 | 0.20494 | 0.20454 | 0.20523 | 0.20485 | 0.20502 |
| Qwen4 | 0.20517 | 0.20520 | 0.20483 | 0.20630 | 0.20564 | 0.20579 |

For phrases, the seasonal loss reduced average text weight from 22.5% to 17.3% when source details were available. The paired change was -0.00112 (simultaneous 95% date interval -0.00217, -0.00007). The resulting forecast still trailed lineups. This interval covers comparisons in this model family only.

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
| Qwen4 · pregame | Confidence only | 0.23186 | 0.21393 | 0.19337 | 0.20723 |
| Qwen4 · pregame | **No constraint** | 0.23165 | 0.21389 | 0.19388 | 0.20728 |
| Qwen4 · pregame | Prefer more PDFs | 0.23171 | 0.21408 | 0.19344 | 0.20724 |
| Qwen4 · pregame | Prefer fewer PDFs | 0.23178 | 0.21394 | 0.19393 | 0.20728 |
| Qwen4 · pregame | Skip zero PDFs | 0.23289 | 0.21512 | 0.19199 | 0.20704 |
| Qwen4 · postmortem | Confidence only | 0.23255 | 0.21393 | 0.19206 | 0.20523 |
| Qwen4 · postmortem | No constraint | 0.23241 | 0.21389 | 0.19237 | 0.20530 |
| Qwen4 · postmortem | Prefer more PDFs | 0.23254 | 0.21401 | 0.19221 | 0.20528 |
| Qwen4 · postmortem | **Prefer fewer PDFs** | 0.23242 | 0.21386 | 0.19242 | 0.20530 |
| Qwen4 · postmortem | Skip zero PDFs | 0.23369 | 0.21470 | 0.19160 | 0.20519 |

Compact Qwen with the pregame teacher changed Brier by -0.00022 (-0.00083 to +0.00040) on 246 DEV triples when requiring the weight to stay flat or rise with PDF count. Compact Qwen with the postmortem teacher changed Brier by -0.00026 (-0.00091 to +0.00040) on 246 DEV triples when requiring the weight to stay flat or rise with PDF count. Qwen4 with the pregame teacher changed Brier by -0.00044 (-0.00149 to +0.00060) on 246 DEV triples when requiring the weight to stay flat or rise with PDF count. Qwen4 with the postmortem teacher changed Brier by -0.00016 (-0.00074 to +0.00042) on 246 DEV triples when requiring the weight to stay flat or rise with PDF count. Intervals cover the ten comparisons within each writer simultaneously by date.

### What do Qwen’s passage rankings learn?

Compare each marked passage with unmarked passages from the same report on later TRAIN games. Each game has equal weight. At prediction time, the selector sees only the three pregame reports. Removing format effects means subtracting the component of the hidden state predicted by paragraph length and position. The control reassigns the same number of highlights within each report.

| Selector · TRAIN triples | Later TRAIN games | All cues | Format only | Remove format | Control after removal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | 459 | 74.2% | 76.0% | 62.7% | 55.9% |
| Qwen4 · 646 | 459 | 77.8% | 76.0% | 64.1% | 58.0% |

Adjust lineups with a ridge model fitted to earlier prediction errors. Compare pooling all paragraphs, weighting by layout, reassigning the teacher marks and using the predicted highlights. The network column instead blends an independent forecast from the highlighted text with lineups. All approaches fall back to lineups when the reports are absent. Count PDFs in the actual prompts. Each DEV row uses games with a price.

| Reader · TRAIN triples | DEV group | Games | Lineups | Pool | Layout | Reassigned | Highlights | Network | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | Original | 246 | 0.19057 | 0.19348 | 0.19482 | 0.19059 | 0.19170 | 0.20125 | 0.19131 |
| Compact Qwen · 646 | Additional | 128 | 0.22482 | 0.22311 | 0.22621 | 0.22043 | 0.22300 | 0.23076 | 0.21422 |
| Compact Qwen · 646 | All priced reports | 374 | 0.20229 | 0.20362 | 0.20556 | 0.20080 | 0.20241 | 0.21135 | 0.19915 |
| Compact Qwen · 646 | Two PDFs read | 72 | 0.18743 | 0.18956 | 0.19224 | 0.18415 | 0.18541 | 0.20507 | 0.18785 |
| Compact Qwen · 646 | Full DEV | 1,789 | 0.20422 | 0.20450 | 0.20490 | 0.20391 | 0.20424 | 0.20611 | 0.20142 |
| Qwen4 · 646 | Original | 246 | 0.19057 | 0.19180 | 0.19203 | 0.19072 | 0.18935 | 0.19497 | 0.19131 |
| Qwen4 · 646 | Additional | 128 | 0.22482 | 0.22244 | 0.22923 | 0.22523 | 0.22205 | 0.22420 | 0.21422 |
| Qwen4 · 646 | All priced reports | 374 | 0.20229 | 0.20229 | 0.20476 | 0.20253 | 0.20054 | 0.20497 | 0.19915 |
| Qwen4 · 646 | Two PDFs read | 72 | 0.18743 | 0.18144 | 0.18568 | 0.18403 | 0.18295 | 0.19179 | 0.18785 |
| Qwen4 · 646 | Full DEV | 1,789 | 0.20422 | 0.20422 | 0.20473 | 0.20427 | 0.20385 | 0.20478 | 0.20142 |

Changes in Brier from the highlight adjustment. The 95% intervals resample dates and cover the comparisons within each model and cohort jointly. Negative changes favor the highlighted text. The 128 are included in the 374.

| Reader · TRAIN triples | vs pool on 128 | vs pool on 374 | vs lineups on 374 | vs price on 374 |
| --- | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | -0.00011 (-0.01076 to +0.01055) | -0.00121 (-0.00671 to +0.00429) | +0.00012 (-0.00593 to +0.00618) | +0.00326 (-0.00827 to +0.01480) |
| Qwen4 · 646 | -0.00039 (-0.01366 to +0.01289) | -0.00175 (-0.00842 to +0.00492) | -0.00175 (-0.00825 to +0.00474) | +0.00139 (-0.01122 to +0.01400) |

**Separate the text from the layout.** Reassign whole patterns of marked positions across TRAIN reports by the same scout in the same season, matching paragraph and highlight counts exactly. This preserves the overall frequency of highlighting the opening, closing and intermediate paragraphs. Refit the selector and the lineup correction 199 times. Count how many draws match or beat the original adjustment in each group. The fraction changed counts reports whose marked positions moved. These checks are exploratory.

| Reader · TRAIN triples | Changed | Later TRAIN | Original 246 | Added 128 | All 374 | Mean shuffled Brier on 374 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | 61.1% | 199 | 0 | 0 | 0 | 0.20362 |
| Qwen4 · 646 | 61.1% | 199 | 0 | 1 | 0 | 0.20285 |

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
| Qwen4 / 646 / forecast only | 0.22660 | 0.24268 | 0.02077 | 0.02807 | 0.03192 | 0.7361 | 0.921 |
| Qwen4 / 646 / pregame | 0.21755 | 0.23031 | 0.01330 | 0.01646 | 0.02088 | 0.7366 | 0.926 |
| Qwen4 / 646 / postmortem | 0.21161 | 0.22120 | 0.00921 | 0.01309 | 0.02064 | 0.7371 | 0.931 |
| Qwen4 / 646 / postmortem with lineups | 0.20444 | 0.20881 | 0.00330 | 0.00615 | 0.01217 | 0.7409 | 0.957 |

**Compact Qwen · 646.** Changing only the teacher changed Brier by +0.00013 (-0.00048 to +0.00073), ten-bin calibration error by -0.00077 (-0.00565 to +0.00410) and AUC by -0.00014 (-0.00150 to +0.00122).

**Qwen4 · 646.** Changing only the teacher changed Brier by -0.00593 (-0.01163 to -0.00024), ten-bin calibration error by -0.00337 (-0.01730 to +0.01057) and AUC by +0.00052 (-0.00234 to +0.00338).

Use [Jajal et al.](https://arxiv.org/pdf/2607.09921) as a guide to ten-bin diagnostics. We choose equal-width bins. For continuous forecasts, Brier equals base uncertainty plus calibration error minus resolution plus [the within-bin correction](https://empslocal.ex.ac.uk/people/staff/dbs202/publications/2008/stephenson-brier.pdf). The scorecard recomputes all four terms with both sets of weights. Resample entire dates in the paired group 10,000 times and recompute all three differences. The approximate 95% intervals cover 30 simultaneous comparisons in this diagnostic, conditional on the fitted forecasts. Sparse bins can inflate both calibration error and resolution. No probabilities were fitted to DEV.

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
| Qwen4 · pregame · 1,789 priced games | 0.20652 | 0.20718 | 0.20595 | 0.20710 | 0.20724 | 0.20660 |
| Qwen4 · postmortem · 1,789 priced games | 0.20575 | 0.20613 | 0.20567 | 0.20637 | 0.20617 | 0.20517 |
| Qwen4 · pregame · 246 with three scouts | 0.19447 | 0.19506 | 0.19183 | 0.19473 | 0.19496 | 0.19306 |
| Qwen4 · postmortem · 246 with three scouts | 0.19379 | 0.19384 | 0.19233 | 0.19499 | 0.19358 | 0.19180 |

For Compact Qwen with a postmortem teacher, adding the nearby ranking loss on 246 DEV triples changes Brier by -0.00032 (simultaneous 95% date interval -0.00175, +0.00112). For Qwen4 with a postmortem teacher, adding the nearby ranking loss on 246 DEV triples changes Brier by -0.00021 (simultaneous 95% date interval -0.00212, +0.00170).

### Compact Qwen · 646 TRAIN triples training choices

Adapt three elements from [Jajal et al.](https://arxiv.org/pdf/2607.09921) to NBA wins. Compare pregame and postmortem teachers, class balancing and soft labels in the same joint writing and forecasting objective. In the [merger study, section 4.2.2](https://arxiv.org/pdf/2607.09921), the authors use a price seven days after the forecast for training and decrease its weight as a deal progresses. The NBA experiment uses one forecast time per game. Its smoothed TRAIN label uses 70% of the observed outcome and 30% of the price at the pregame cutoff where available. Neither prices nor postmortem labels appear in prediction inputs. Weighted training balances the two outcomes and reweights columns in each batch. Repeated training retains every unique game and duplicates the rarer outcome separately for articles and report triples until counts match. The matched control duplicates random games within each route for the same number of extra steps.

| Teacher and recipe | DEV · 1,789 priced | DEV · 374 with reports | Equal class weight on those 374 | AUC on those 374 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.19915 | 0.20232 | 0.7553 |
| Lineups | 0.20422 | 0.20229 | 0.20538 | 0.7451 |
| Forecast only | 0.20990 | 0.20710 | 0.21060 | 0.7347 |
| Pregame · outcome | 0.21011 | 0.20846 | 0.20989 | 0.7331 |
| Pregame · smooth | 0.21061 | 0.20775 | 0.21152 | 0.7346 |
| Pregame · weighted | 0.21258 | 0.21415 | 0.21063 | 0.7332 |
| Pregame · weighted and smooth | 0.20974 | 0.20940 | 0.20944 | 0.7342 |
| Pregame · repeat | 0.21031 | 0.20806 | 0.20954 | 0.7359 |
| Pregame · random repeats | 0.21413 | 0.20926 | 0.21586 | 0.7331 |
| Pregame · repeat and smooth | 0.20934 | 0.20744 | 0.21028 | 0.7357 |
| Pregame · random repeats and smooth | 0.21337 | 0.20886 | 0.21525 | 0.7341 |
| Postmortem · outcome | 0.21008 | 0.20859 | 0.20972 | 0.7330 |
| Postmortem · smooth | 0.21085 | 0.20761 | 0.21139 | 0.7345 |
| Postmortem · weighted | 0.21256 | 0.21459 | 0.21081 | 0.7331 |
| Postmortem · weighted and smooth | 0.20970 | 0.20938 | 0.20923 | 0.7343 |
| Postmortem · repeat | 0.20995 | 0.20797 | 0.20954 | 0.7357 |
| Postmortem · random repeats | 0.21409 | 0.20957 | 0.21682 | 0.7339 |
| Postmortem · repeat and smooth | 0.20926 | 0.20748 | 0.21062 | 0.7357 |
| Postmortem · random repeats and smooth | 0.21346 | 0.20918 | 0.21616 | 0.7349 |
| Selected model plus lineups | 0.20523 | 0.20273 | 0.20600 | 0.7438 |

Ordinary Brier is the primary metric. The class-balanced column gives home wins and away wins equal weight for comparison with the paper. With the ordinary outcome loss, the postmortem teacher changes Brier by +0.00013 versus the pregame teacher (simultaneous date interval -0.00043, +0.00068). For the postmortem writer, smoothing and weighting together change Brier by +0.00080 (-0.00153, +0.00312). Selection on 459 held-out TRAIN triples chose postmortem · smooth. The gate learned from earlier-season forecasts and put 28.2% on the chosen reader on average across DEV.

Use all 375 DEV report triples, including one without a price. For the postmortem teacher, compare the outcome target with the combined changes on the original sample (246 games, 0.20182 to 0.20212), the other priced games (128 games, 0.22159 to 0.22335) and every game with reports (375 games, 0.20857 to 0.20940). The table keeps the price comparison on matched games. For the other 1,419 DEV games the reader uses pregame inputs without the three reports.

Oversampling the rarer outcome with the smoothed target scored 0.20748 with the postmortem teacher. The equal-step random repeat control scored 0.20918. The difference was -0.00170 (simultaneous interval -0.00820, +0.00479). The forecast-only control scored 0.20710.

**Can a second reading teach Qwen to pick better evidence?** Move the paragraphs in one or two of the three reports. Claude reread every TRAIN triple. It retained 56.2% of the marked content that moved and selected 19.8% of the old slots. Train Qwen to anticipate the marks while keeping the target column and win label fixed. Compare the first reading, both readings matched by content and both matched by position. The last comparison deliberately assigns the second reading to the wrong text. No game receives marks at inference.

| Postmortem supervision | No selector | First pass | Two passes | Same slots | Two passes minus slots, simultaneous 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN · 247 | 0.22071 | 0.22051 | 0.22077 | 0.22072 | +0.00005 (-0.00044, +0.00053) |
| Original DEV · 246 | 0.20182 | 0.20250 | 0.20259 | 0.20219 | +0.00040 (-0.00028, +0.00108) |
| Additional priced DEV · 128 | 0.22159 | 0.22251 | 0.22263 | 0.22196 | +0.00067 (-0.00044, +0.00177) |
| All priced with reports · 374 | 0.20859 | 0.20935 | 0.20945 | 0.20896 | +0.00049 (-0.00008, +0.00106) |
| All priced DEV · 1,789 | 0.21008 | 0.21037 | 0.21036 | 0.21024 | +0.00012 (-0.00001, +0.00024) |

The two readings changed Brier by +0.00087 (-0.00080, +0.00253) versus no selector on the 374 priced games with reports. Choosing among the nine forecasts on 459 earlier TRAIN triples selected forecasting alone. Its Brier on those 374 DEV games was 0.20710 alone and 0.20249 in the learned blend with lineups.

### Qwen4 · 646 TRAIN triples training choices

Adapt three elements from [Jajal et al.](https://arxiv.org/pdf/2607.09921) to NBA wins. Compare pregame and postmortem teachers, class balancing and soft labels in the same joint writing and forecasting objective. In the [merger study, section 4.2.2](https://arxiv.org/pdf/2607.09921), the authors use a price seven days after the forecast for training and decrease its weight as a deal progresses. The NBA experiment uses one forecast time per game. Its smoothed TRAIN label uses 70% of the observed outcome and 30% of the price at the pregame cutoff where available. Neither prices nor postmortem labels appear in prediction inputs. Weighted training balances the two outcomes and reweights columns in each batch.

| Teacher and recipe | DEV · 1,789 priced | DEV · 374 with reports | Equal class weight on those 374 | AUC on those 374 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.19915 | 0.20232 | 0.7553 |
| Lineups | 0.20422 | 0.20229 | 0.20538 | 0.7451 |
| Forecast only | 0.23841 | 0.22660 | 0.24268 | 0.7361 |
| Pregame · outcome | 0.22672 | 0.21755 | 0.23031 | 0.7366 |
| Pregame · smooth | 0.21895 | 0.21226 | 0.22209 | 0.7360 |
| Pregame · weighted | 0.21131 | 0.20830 | 0.21392 | 0.7359 |
| Pregame · weighted and smooth | 0.21297 | 0.20842 | 0.21465 | 0.7357 |
| Postmortem · outcome | 0.21734 | 0.21161 | 0.22120 | 0.7371 |
| Postmortem · smooth | 0.21520 | 0.21025 | 0.21837 | 0.7350 |
| Postmortem · weighted | 0.21092 | 0.20810 | 0.21361 | 0.7361 |
| Postmortem · weighted and smooth | 0.21371 | 0.20884 | 0.21568 | 0.7354 |
| Selected model plus lineups | 0.20503 | 0.20208 | 0.20564 | 0.7461 |

Ordinary Brier is the primary metric. The class-balanced column gives home wins and away wins equal weight for comparison with the paper. With the ordinary outcome loss, the postmortem teacher changes Brier by -0.00593 versus the pregame teacher (simultaneous date interval -0.01086, -0.00101). For the postmortem writer, smoothing and weighting together change Brier by -0.00277 (-0.00724, +0.00169). Selection on 459 held-out TRAIN triples chose pregame · weighted and smooth. The gate learned from earlier-season forecasts and put 14.7% on the chosen reader on average across DEV.

Use all 375 DEV report triples, including one without a price. For the postmortem teacher, compare the outcome target with the combined changes on the original sample (246 games, 0.20572 to 0.20232), the other priced games (128 games, 0.22294 to 0.22138) and every game with reports (375 games, 0.21134 to 0.20864). The table keeps the price comparison on matched games. For the other 1,419 DEV games the reader uses pregame inputs without the three reports.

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

**Qwen4** on 246 DEV games with all three reports. The frozen numerical forecast scores 0.19820, lineups 0.19057 and the market 0.19131.

| Training | With numbers | Applied to lineups | Fixed blend | Learned blend | Mean learned weight |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forecast loss alone | 0.19873 | 0.19148 | 0.19057 | 0.19064 | 6.0% |
| Pregame teacher | 0.20137 | 0.19338 | 0.19057 | 0.19068 | 24.2% |
| Postmortem teacher | 0.19957 | 0.19240 | 0.19057 | 0.19129 | 36.9% |

The change from a pregame teacher to a postmortem teacher in the learned blend is +0.00061 (simultaneous 95% interval over 151 dates -0.00405 to +0.00528).

### Can Compact Qwen answer before writing?

Give the model exactly the same unmarked home, away and matchup reports. Ask who will win before drafting the column. Average the log odds across four ways to ask using letters, words, digits and yes or no. Reverse both the option order and, where applicable, which answer denotes Home. Fit a new slope and intercept on 459 earlier-season TRAIN forecasts per row. The recalibrated answers only use the model’s own responses on the 375 matched DEV games.

| Training | Forecast head | Letters | All formats | Recalibrated formats | Letter order changes pick | Letters favor Home |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original weights | — | 0.26684 | 0.25267 | 0.24679 | 92.0% | 100.0% |
| Guided writer | 0.20857 | 0.32827 | 0.27381 | 0.24698 | 10.1% | 100.0% |
| Practice the answer first | 0.20837 | 0.26393 | 0.25103 | 0.24750 | 0.0% | 100.0% |
| Practice after the guided column | 0.20810 | 0.31058 | 0.26874 | 0.24768 | 0.0% | 100.0% |
| Practice after the pregame column | 0.20786 | 0.33950 | 0.26171 | 0.24754 | 0.0% | 100.0% |
| Twelve prompts after writing | 0.20816 | 0.28817 | 0.24686 | 0.24728 | 13.9% | 100.0% |
| Twelve prompts before writing | 0.20814 | 0.25435 | 0.24727 | 0.24779 | 0.3% | 100.0% |

On 375 DEV games, Compact Qwen with guided writing and answer practice changed recalibrated multi-format Brier by +0.00090 against the unadapted model (simultaneous 95% date interval -0.00321, +0.00500). It favored Home on every game after averaging both letter orders. A stable pick can still be uninformative. The separate forecast head can read numerical context. Its performance answers a different question.

Ask for the first digit following the decimal point, once for the home team and once for the away team. Convert the digit distribution to the expected probability using decile midpoints. The gap measures how far the two implied home probabilities differ. The spread measures how much the average changes across games. This comparison covers 375 games.

| Guided training | Mean gap | Spread | Numeric Brier | Calibrated | Head | Adjusted head |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 21.4% | 2.9% | 0.24925 | 0.24724 | — | — |
| Writing alone | 17.0% | 3.3% | 0.24949 | 0.24723 | 0.20857 | 0.20863 |
| Practice first | 2.8% | 1.6% | 0.24847 | 0.24733 | 0.20848 | 0.20902 |
| Practice last | 2.2% | 1.7% | 0.24830 | 0.24732 | 0.20847 | 0.20913 |
| Predict digit · fixed target | 2.3% | 1.3% | 0.24793 | 0.24733 | 0.20837 | 0.20866 |
| Predict digit · smoothed target | 9.5% | 1.2% | 0.24850 | 0.24733 | 0.20820 | 0.20779 |

Practice first and last optimize the win likelihood of the expected probability, before or after the TRAIN column. The last two rows instead maximize the likelihood of the target digit after the column. Compare 70% outcome plus 30% of 0.5 with the same mixture using the earlier game’s pregame price when available. Only the digit target uses the price. The forecast head still trains on actual outcomes. Changing the digit target moved numeric Brier by +0.00057 versus fixed shrinkage (simultaneous 95% interval -0.00047 to +0.00162).

On 374 priced games, practicing after the column yielded 0.24838 for the numeric response, 0.20849 for its separate forecast head and 0.20911 using the response to adjust the head. Consistency between the two directions can improve even when the model gives nearly every game the same probability.

### Can Qwen4 answer before writing?

Give the model exactly the same unmarked home, away and matchup reports. Ask who will win before drafting the column. Average the log odds across four ways to ask using letters, words, digits and yes or no. Reverse both the option order and, where applicable, which answer denotes Home. Fit a new slope and intercept on 459 earlier-season TRAIN forecasts per row. The recalibrated answers only use the model’s own responses on the 375 matched DEV games.

| Training | Forecast head | Letters | All formats | Recalibrated formats | Letter order changes pick | Letters favor Home |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original weights | — | 0.30931 | 0.28854 | 0.22806 | 17.9% | 44.5% |
| Guided writer | 0.21134 | 0.26384 | 0.24910 | 0.22898 | 15.2% | 54.7% |
| Practice the answer first | 0.22663 | 0.23628 | 0.22793 | 0.23323 | 8.8% | 88.0% |
| Practice after the guided column | 0.22691 | 0.24693 | 0.23006 | 0.23605 | 6.4% | 96.8% |
| Practice after the pregame column | 0.22673 | 0.23558 | 0.23129 | 0.22986 | 12.5% | 82.7% |

On 375 DEV games, Qwen4 with guided writing and answer practice changed recalibrated multi-format Brier by +0.00799 against the unadapted model (simultaneous 95% date interval -0.00058, +0.01655). The separate forecast head can read numerical context. Its performance answers a different question.

Ask for the first digit following the decimal point, once for the home team and once for the away team. Convert the digit distribution to the expected probability using decile midpoints. The gap measures how far the two implied home probabilities differ. The spread measures how much the average changes across games. This comparison covers 375 games.

| Guided training | Mean gap | Spread | Numeric Brier | Calibrated | Head | Adjusted head |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 9.8% | 16.7% | 0.21521 | 0.21946 | — | — |
| Writing alone | 9.3% | 14.8% | 0.21571 | 0.21981 | 0.21134 | 0.21141 |
| Practice first | 7.4% | 14.1% | 0.21710 | 0.22167 | 0.21538 | 0.21584 |
| Practice last | 10.1% | 14.3% | 0.21692 | 0.22110 | 0.21651 | 0.21590 |
| Predict digit · fixed target | 9.4% | 10.6% | 0.22150 | 0.22480 | 0.22664 | 0.22600 |
| Predict digit · smoothed target | 8.3% | 8.8% | 0.22495 | 0.22948 | 0.22006 | 0.22148 |

Practice first and last optimize the win likelihood of the expected probability, before or after the TRAIN column. The last two rows instead maximize the likelihood of the target digit after the column. Compare 70% outcome plus 30% of 0.5 with the same mixture using the earlier game’s pregame price when available. Only the digit target uses the price. The forecast head still trains on actual outcomes. Changing the digit target moved numeric Brier by +0.00345 versus fixed shrinkage (simultaneous 95% interval -0.00260 to +0.00950).

On 374 priced games, practicing after the column yielded 0.21684 for the numeric response, 0.21686 for its separate forecast head and 0.21626 using the response to adjust the head. Consistency between the two directions can improve even when the model gives nearly every game the same probability.

### Does the forecast change after the model writes the column?

Hold each adapter fixed across all five drafts. The number next to the teacher is the count of TRAIN games with three reports. Sample five columns for each of the 375 DEV games, including the 129 outside the original comparison. Ask the same Home or Away question in both option orders before and after each column. Average the two log odds, then take the median over the five drafts. Use the direct answer for a rejected draft. The head is the separate numerical forecast from the adapter. The lineup columns use an adjustment to lineup log odds. Both that adjustment and the calibration use earlier TRAIN forecasts made by adapters fit only on preceding seasons. The original fit has 459 such forecasts and the expanded design uses 712. Hold the mapping fixed before and after writing. Use temperature 0.2 unless otherwise indicated. The medium setting starts at 0.65 for 48 tokens, falls to 0.55 and penalizes copied and repeated phrases. Grounded keeps those settings, lowers the preference for starting a number and rewards continuing a number from that game’s three reports. The preference applies only to the prose. The win questions and probability tokens are unchanged.

Brier on 374 priced games. Lineups score 0.20229, the market 0.19915. Completion counts only finished drafts that passed the screen. Intervals resample dates jointly over the comparisons for that writer. The separate decimal check measures where the model puts its probability mass on the first decimal digit. Average the bin midpoints using those weights, convert Away to Home and average the two answers. After writing, take the median of five. This diagnostic skips calibration.

| Model and teacher | Finished | Head | Direct | After | Calibrated direct | Calibrated after | Lineups direct | Lineups after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 95.9% | 0.22736 | 0.24735 | 0.23535 | 0.24918 | 0.24475 | 0.20229 | 0.20230 |
| Compact Qwen · pregame · 646 · medium | 88.6% | 0.20799 | 0.33930 | 0.31222 | 0.25558 | 0.25269 | 0.20285 | 0.20279 |
| Compact Qwen · pregame · 646 | 53.9% | 0.20799 | 0.33930 | 0.31218 | 0.25558 | 0.25250 | 0.20285 | 0.20285 |
| Compact Qwen · guided · 646 · grounded | 90.3% | 0.20816 | 0.30982 | 0.27971 | 0.24930 | 0.24814 | 0.20234 | 0.20217 |
| Compact Qwen · guided · 646 · medium | 89.6% | 0.20816 | 0.30982 | 0.27987 | 0.24930 | 0.24821 | 0.20234 | 0.20224 |
| Compact Qwen · guided · 646 | 34.1% | 0.20816 | 0.30982 | 0.27834 | 0.24930 | 0.24801 | 0.20234 | 0.20226 |

- Qwen4 · guided · 646 changed calibrated Brier by -0.00443 (-0.00858 to -0.00027). On the additional 128 priced games it went from 0.24791 to 0.24186. Asking for a decimal on the 374 priced games moved Brier from 0.21728 to 0.22264.
- Compact Qwen · pregame · 646 · medium changed calibrated Brier by -0.00290 (-0.00580 to +0.00000). On the additional 128 priced games it went from 0.25214 to 0.24962. Asking for a decimal on the 374 priced games moved Brier from 0.24986 to 0.25089.
- Compact Qwen · pregame · 646 changed calibrated Brier by -0.00309 (-0.00590 to -0.00028). On the additional 128 priced games it went from 0.25214 to 0.24962. Asking for a decimal on the 374 priced games moved Brier from 0.24986 to 0.25035.
- Compact Qwen · guided · 646 · grounded changed calibrated Brier by -0.00116 (-0.00292 to +0.00061). On the additional 128 priced games it went from 0.24685 to 0.24618. Asking for a decimal on the 374 priced games moved Brier from 0.24947 to 0.24995.
- Compact Qwen · guided · 646 · medium changed calibrated Brier by -0.00108 (-0.00285 to +0.00069). On the additional 128 priced games it went from 0.24685 to 0.24620. Asking for a decimal on the 374 priced games moved Brier from 0.24947 to 0.24965.
- Compact Qwen · guided · 646 changed calibrated Brier by -0.00129 (-0.00306 to +0.00048). On the additional 128 priced games it went from 0.24685 to 0.24611. Asking for a decimal on the 374 priced games moved Brier from 0.24947 to 0.24961.

**Does the question matter?** After seeing the initial letter results, compare the same writer’s numerical response. Use the same earlier-season games, the same training cutoff and the same regularization to calibrate each answer format. The first difference is decimal minus letter before writing. The next is the change in the calibrated decimal after writing. The last two columns show the separate effect of using the decimal answer to adjust lineups. Fit every slope on earlier direct answers and keep it fixed across drafts. Each row has joint 95% date intervals across 12 numerical comparisons. A smaller Brier score is better.

| Model and teacher | Decimal before | Decimal after | Decimal minus letter | Change from writing | Lineups before | Lineups after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 0.22387 | 0.22636 | -0.02531 (-0.03950 to -0.01113) | +0.00249 (-0.00146 to +0.00645) | 0.20273 | 0.20257 |
| Compact Qwen · pregame · 646 · medium | 0.24740 | 0.24742 | -0.00819 (-0.01964 to +0.00327) | +0.00003 (-0.00023 to +0.00029) | 0.20231 | 0.20227 |
| Compact Qwen · pregame · 646 | 0.24740 | 0.24742 | -0.00819 (-0.01966 to +0.00328) | +0.00003 (-0.00016 to +0.00021) | 0.20231 | 0.20233 |
| Compact Qwen · guided · 646 · grounded | 0.24743 | 0.24744 | -0.00187 (-0.00795 to +0.00422) | +0.00001 (-0.00011 to +0.00012) | 0.20229 | 0.20227 |
| Compact Qwen · guided · 646 · medium | 0.24743 | 0.24745 | -0.00187 (-0.00795 to +0.00421) | +0.00002 (-0.00009 to +0.00014) | 0.20229 | 0.20233 |
| Compact Qwen · guided · 646 | 0.24743 | 0.24744 | -0.00187 (-0.00797 to +0.00424) | +0.00001 (-0.00008 to +0.00009) | 0.20229 | 0.20233 |

**What changed in the writing?** Average over drafts that passed the pregame screen, including those that ran out of space. Both measures mentions of Home and Away. Counter counts a conditional or counterpoint word. Source counts matching eight-word phrases. Repeat counts repeated four-word phrases. The last column counts distinct numeric strings missing from the three reports and all distinct numeric strings per draft. Matching digits can still describe the wrong team or statistic. Rounding and derived quantities can produce new digits.

| Model and teacher | Words | Both | Counter | Source | Repeat | New numbers / all |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 216 | 98.3% | 96.1% | 1.9% | 2.0% | 0.50 / 8.25 |
| Compact Qwen · pregame · 646 · medium | 185 | 81.2% | 62.7% | 1.2% | 0.8% | 3.51 / 10.07 |
| Compact Qwen · pregame · 646 | 266 | 69.8% | 64.2% | 56.5% | 17.0% | 0.15 / 7.70 |
| Compact Qwen · guided · 646 · grounded | 204 | 75.2% | 92.6% | 1.7% | 1.0% | 1.30 / 8.68 |
| Compact Qwen · guided · 646 · medium | 206 | 75.3% | 92.2% | 1.7% | 1.1% | 2.48 / 9.27 |
| Compact Qwen · guided · 646 | 324 | 73.1% | 94.9% | 61.3% | 18.6% | 0.16 / 9.09 |

**Writing and averaging.** [Alur et al., Table 9](https://arxiv.org/pdf/2511.07678) compared pooled forecasts to one randomly selected forecast. Here we score each draft separately and average those five losses to estimate the score for one randomly selected draft. Compare it to answering immediately. Then average each game’s five calibrated probabilities before scoring. The difference between one draft and the mean is exactly the variance of the five probabilities, averaged over games. The final column is the average gap in percentage points between the highest and lowest of the five.

| Model and teacher | Before | One draft | One minus before (joint 95% interval) | Mean | Median | Range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 0.24918 | 0.24476 | -0.00442 (-0.00855 to -0.00029) | 0.24456 | 0.24475 | 3.47 |
| Compact Qwen · pregame · 646 · medium | 0.25558 | 0.25285 | -0.00273 (-0.00548 to +0.00001) | 0.25275 | 0.25269 | 2.52 |
| Compact Qwen · pregame · 646 | 0.25558 | 0.25246 | -0.00312 (-0.00580 to -0.00044) | 0.25240 | 0.25250 | 1.87 |
| Compact Qwen · guided · 646 · grounded | 0.24930 | 0.24813 | -0.00116 (-0.00291 to +0.00059) | 0.24811 | 0.24814 | 1.18 |
| Compact Qwen · guided · 646 · medium | 0.24930 | 0.24820 | -0.00110 (-0.00285 to +0.00065) | 0.24817 | 0.24821 | 1.20 |
| Compact Qwen · guided · 646 | 0.24930 | 0.24804 | -0.00125 (-0.00300 to +0.00050) | 0.24803 | 0.24801 | 0.87 |

**Does learning from Qwen’s own earlier drafts help?** Hold out each of two TRAIN seasons in turn, using only preceding seasons to train Qwen. Generate five drafts per game. Refit the decimal calibrator once on direct answers and once on medians after writing. Use those same games to learn how much to trust the lineup model, Qwen’s probability head and its raw decimal. Compare fixed weights with a network that sees the three confidence levels, their disagreements, PDF count and text length. Estimate separate networks before and after writing.

For the 374 priced DEV games, hold the after-writing network’s weights fixed and restore the direct answer. This splits the total Brier change into the change in the answer and the change in the weights. Each interval covers 12 comparisons for that writer. None accounts for searching across writers.

| Model and teacher | Earlier games | Calibrated before / after | Fixed after | Learned before / after | Total change (joint 95% interval) | Answer | Weights |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · guided · 646 | 459 | 0.22393 / 0.22450 | 0.20177 | 0.21601 / 0.21844 | +0.00243 (-0.00380 to +0.00865) | +0.00215 | +0.00028 |
| Compact Qwen · pregame · 646 · medium | 459 | 0.24739 / 0.24743 | 0.20275 | 0.20658 / 0.20538 | -0.00120 (-0.00408 to +0.00169) | +0.00027 | -0.00146 |
| Compact Qwen · pregame · 646 | 459 | 0.24739 / 0.24746 | 0.20275 | 0.20658 / 0.20762 | +0.00105 (-0.00371 to +0.00581) | -0.00009 | +0.00114 |
| Compact Qwen · guided · 646 · grounded | 459 | 0.24742 / 0.24740 | 0.20288 | 0.20568 / 0.20529 | -0.00038 (-0.00314 to +0.00237) | +0.00020 | -0.00058 |
| Compact Qwen · guided · 646 · medium | 459 | 0.24742 / 0.24745 | 0.20285 | 0.20568 / 0.20396 | -0.00172 (-0.00498 to +0.00154) | +0.00012 | -0.00184 |
| Compact Qwen · guided · 646 | 459 | 0.24742 / 0.24743 | 0.20286 | 0.20568 / 0.20865 | +0.00297 (+0.00051 to +0.00543) | +0.00012 | +0.00284 |

### Does postmortem guidance help through the writing itself?

Use the same games and compare the first method minus the second. Negative values favor the first. Before and after use calibrated answers, with the median of five drafts after writing. The extra change subtracts the difference already present before drafting. A negative after value can mean better direct answers even when writing adds nothing. The last column compares adjustments to the lineup forecast after writing. The 1,072-game fit also has 22 restored DEV inputs, so a comparison with 646 games changes coverage and training together.

| First | Second | Before | After | Extra change from writing | Lineups |
| --- | --- | ---: | ---: | ---: | ---: |
| Qwen4 · 646 · guided · 0.2 | Compact · 646 · guided · 0.2 | -0.00012 (-0.00571 to +0.00547) | -0.00326 (-0.00780 to +0.00128) | -0.00314 (-0.00662 to +0.00034) | +0.00004 |
| Compact · 646 · pregame · medium | Compact · 646 · pregame · 0.2 | +0.00000 (+0.00000 to +0.00000) | +0.00019 (-0.00120 to +0.00158) | +0.00019 (-0.00120 to +0.00158) | -0.00006 |
| Compact · 646 · guided · 0.2 | Compact · 646 · pregame · 0.2 | -0.00629 (-0.01234 to -0.00023) | -0.00449 (-0.00975 to +0.00077) | +0.00180 (+0.00031 to +0.00328) | -0.00059 |
| Compact · 646 · guided · grounded | Compact · 646 · guided · medium | +0.00000 (+0.00000 to +0.00000) | -0.00008 (-0.00040 to +0.00025) | -0.00008 (-0.00040 to +0.00025) | -0.00007 |
| Compact · 646 · guided · medium | Compact · 646 · pregame · medium | -0.00629 (-0.01234 to -0.00023) | -0.00447 (-0.00959 to +0.00064) | +0.00181 (+0.00030 to +0.00332) | -0.00055 |
| Compact · 646 · guided · medium | Compact · 646 · guided · 0.2 | +0.00000 (+0.00000 to +0.00000) | +0.00021 (-0.00035 to +0.00076) | +0.00021 (-0.00035 to +0.00076) | -0.00002 |

All rows use 374 priced DEV games on 192 dates. Resample entire dates 10,000 times, holding the fitted models fixed. Joint intervals cover 42 contrasts in this analysis, including mean probabilities, the separate probability head and the change in the lineup correction. The five drafts per game are repeated measurements.

**Do the numerical preferences just remove detail?** Match 1,873 drafts that passed the screen under both settings, average within each of 375 games, then compare the averages. The grounded setting changed the number of distinct numerical strings absent from all three reports from 2.48 to 1.30, a change of -1.19 (-1.38 to -1.00). The number present in the source reports went from 6.78 to 7.39, a change of +0.60 (+0.40 to +0.80). Word count changed by -2.75 (-6.69 to +1.19). The joint 95% date intervals cover six writing measures. Reusing a number does not establish that the surrounding claim is accurate.

**Can we choose the winning draft method before DEV?** Read each draft for the four basketball advantages, apply the same correction to the shooting-adjusted lineup forecast and then average the five probabilities. This differs from averaging the four readings before correction. The table uses 247 common 2022–23 TRAIN games, 374 priced DEV games and the 128 additional priced DEV games within them. The corresponding DEV moneyline scores are 0.19915 and 0.21422. Intervals resample dates across 43 comparisons for these writers.

| Writer | Earlier TRAIN | DEV | Additional DEV | DEV minus market (joint 95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Qwen4 · 646 · guided · 0.2 | 0.21484 | 0.19853 | 0.22276 | -0.00062 (-0.01221 to +0.01096) |
| Compact · 646 · pregame · 0.2 | 0.21459 | 0.20047 | 0.22250 | +0.00132 (-0.01023 to +0.01287) |
| Compact · 646 · pregame · medium | 0.21472 | 0.20109 | 0.22400 | +0.00194 (-0.00946 to +0.01335) |
| Compact · 646 · guided · 0.2 | 0.21436 | 0.20029 | 0.22334 | +0.00114 (-0.01026 to +0.01255) |
| Compact · 646 · guided · grounded | 0.21382 | 0.19905 | 0.22356 | -0.00010 (-0.01138 to +0.01117) |
| Compact · 646 · guided · medium | 0.21418 | 0.19943 | 0.22280 | +0.00028 (-0.01107 to +0.01163) |

Choose the lowest earlier TRAIN Brier across these writers, the shooting-adjusted baseline, the scout correction, the average reading, the postmortem selector and the learned blend. This chose Qwen4 · 646 · guided · 0.2 with the learned blend at 0.20902. It scored 0.21242 on the 374 and 0.22036 on the 128. The candidate list evolved during DEV work, so this check remains exploratory.

**Does the student learn what the postmortem emphasized?** For the 646-triple fit, use 459 earlier TRAIN games with actual student drafts by models fit only on prior seasons. Within each scout, measure similarity to highlighted paragraphs minus similarity to other paragraphs using TF-IDF word and word-pair frequencies. Average across eligible roles and drafts, then give each of 459 measurable games equal weight. Claude’s gap moved from 0.02943 to 0.04464 with highlights, a change of +0.01522 (+0.01162 to +0.01881). This measures shared wording and can miss paraphrases.

On 508 skill judgments in 327 games the teachers favored opposite sides. Measure how often the student sided with the guided teacher, averaging within games and giving a neutral reading half credit. The two change columns compare guided training to its pregame teacher control at the same settings. Parentheses show simultaneous 95% intervals within each measure. Neither comparison uses DEV outcomes.

| Student | Wording gap | Change with guidance | Sides with guided teacher | Change with guidance |
| --- | ---: | ---: | ---: | ---: |
| Qwen4 · 646 · guided · 0.2 | 0.01521 | — | 50.3% | — |
| Compact · 646 · pregame · 0.2 | 0.02949 | — | 51.8% | — |
| Compact · 646 · pregame · medium | 0.01129 | — | 48.2% | — |
| Compact · 646 · guided · 0.2 | 0.02925 | -0.00024 (-0.00648 to +0.00600) | 49.1% | -2.6% (-9.1% to +3.8%) |
| Compact · 646 · guided · grounded | 0.00877 | — | 49.1% | — |
| Compact · 646 · guided · medium | 0.00855 | -0.00274 (-0.00510 to -0.00039) | 48.2% | -0.0% (-8.2% to +8.2%) |

**Should the network trust five drafts that agree?** Give a separate network four forecasts. These are the shooting-adjusted lineup probability, Qwen’s probability head and two corrections learned from the average scouts and from the average draft. Let the corrections move in either direction. The blend learns only from the 2022–23 TRAIN games with reports. Each forecast on those games comes from a model fit on previous seasons. For the earlier TRAIN comparison alone, fit the blend on 2021–22 games and apply pre-2021 scout coefficients to that season’s drafts.

Add the count of usable drafts and their agreement on who benefits in each of four skills. Keep the probability inputs, architecture and random seeds identical. The final column gives the effect of using the student reading in place of a second copy of the scout reading with weights held fixed. Negative changes favor the new input. Intervals adjust for 84 comparisons on 374 priced games.

| Writer | Earlier TRAIN | Fixed DEV | Probabilities only | With agreement | Additional 128 | Adding agreement (joint 95% interval) | Using student reading |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · 646 · guided · 0.2 | 0.20894 | 0.20095 | 0.22069 | 0.22193 | 0.23697 | +0.00124 (-0.01005 to +0.01253) | -0.00015 |
| Compact · 646 · pregame · 0.2 | 0.21902 | 0.20010 | 0.20574 | 0.20656 | 0.22144 | +0.00082 (-0.00453 to +0.00617) | +0.00031 |
| Compact · 646 · pregame · medium | 0.22176 | 0.19972 | 0.20491 | 0.20038 | 0.21565 | -0.00453 (-0.01116 to +0.00211) | +0.00001 |
| Compact · 646 · guided · 0.2 | 0.22362 | 0.20017 | 0.20458 | 0.19873 | 0.21429 | -0.00585 (-0.01413 to +0.00243) | +0.00078 |
| Compact · 646 · guided · grounded | 0.22351 | 0.19955 | 0.20410 | 0.20350 | 0.22800 | -0.00061 (-0.00613 to +0.00491) | -0.00032 |
| Compact · 646 · guided · medium | 0.22085 | 0.19975 | 0.20387 | 0.20187 | 0.22703 | -0.00200 (-0.01044 to +0.00644) | -0.00018 |

**Sensitivity to the training dates.** Resample entire TRAIN dates 64 times, varying the initialization and holding both fixed within each pair. Refit all blend weights. The weight range covers the middle 90% of the resulting mean weights on the student reading. Count how often agreement improves that individual fit on the same 374 games. The next scores average the predicted probabilities across fits before scoring. Repeat uses the same weights with the original scout reading substituted for the student reading. The counts reflect sensitivity to training, not independent replications.

| Writer | Column weight | Improved fits | Probabilities only | With agreement | Repeat | Additional 128 | Adding agreement (joint 95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · 646 · guided · 0.2 | 0%–61% | 21/64 | 0.21078 | 0.21518 | 0.21566 | 0.23091 | +0.00441 (-0.00132 to +0.01014) |
| Compact · 646 · pregame · 0.2 | 0%–87% | 28/64 | 0.20312 | 0.20307 | 0.20310 | 0.21926 | -0.00004 (-0.00231 to +0.00222) |
| Compact · 646 · pregame · medium | 0%–72% | 49/64 | 0.20290 | 0.20083 | 0.20042 | 0.21833 | -0.00207 (-0.00600 to +0.00185) |
| Compact · 646 · guided · 0.2 | 0%–86% | 44/64 | 0.20203 | 0.20098 | 0.20076 | 0.21916 | -0.00105 (-0.00355 to +0.00145) |
| Compact · 646 · guided · grounded | 0%–86% | 35/64 | 0.20180 | 0.20146 | 0.20160 | 0.22412 | -0.00034 (-0.00257 to +0.00189) |
| Compact · 646 · guided · medium | 0%–78% | 39/64 | 0.20138 | 0.20089 | 0.20106 | 0.22371 | -0.00049 (-0.00420 to +0.00322) |

### Does writing before answering help?

For each adapter, write five columns on each of 459 earlier TRAIN games and all 246 paired DEV games. The model for each TRAIN game predates its season. Generate from unmarked scout reports. The training teachers differ in who selects the important passages. The postmortem teacher can use TRAIN outcomes. Both final writers see only pregame information. Replayed 2,820 pregame forecasts. 2 required another pass at training precision after the faster decoder differed by at least 0.4 percentage points. The largest initial gap was 0.410 points and the largest verified gap was 0.398. The forecast used for scoring stays fixed.

**Writing quality.** Stop at 520 tokens. Count finished attempts out of 1,230. Count games with at least one finished and screened column out of 246. For screened text, measure the share of eight-word sequences from the source, the fraction of repeated four-word sequences, whether both sides are named and the mean count of distinct numbers absent from the scouts. A new number warrants checking and need not be wrong.

| Training and sampling | Finished | Usable games | Copied | Repeated | Both sides | New numbers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 32.8% | 180 | 61.1% | 18.7% | 71.6% | 0.2 |
| Compact Qwen · 0.2 · pregame | 53.3% | 221 | 55.2% | 17.9% | 68.1% | 0.2 |
| Compact Qwen · medium · postmortem | 88.7% | 246 | 1.7% | 1.0% | 75.8% | 2.5 |
| Compact Qwen · medium · pregame | 88.5% | 246 | 1.3% | 0.8% | 80.0% | 3.7 |

**Brier after writing.** Ask which side wins in both label orders before and after writing. Compare recalibrating the answer alone with adding it to the independent forecast head. Fit both readouts on earlier TRAIN forecasts. The median uses all five attempts, including capped text. A failed screen falls back to the direct answer. The finished-only check uses the direct answer when none finish. The last column combines the adjusted forecast with lineups using agreement and draft quality. On the same games lineups score 0.19057 and the moneyline scores 0.19131.

| Model | Forecast head | Ask now | After five | Finished only | Adjust now | Adjust after five | Learned blend |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 0.20159 | 0.25050 | 0.25078 | 0.25003 | 0.20203 | 0.20186 | 0.19134 |
| Compact Qwen · 0.2 · pregame | 0.20179 | 0.25758 | 0.25632 | 0.26294 | 0.20443 | 0.20408 | 0.19316 |
| Compact Qwen · medium · postmortem | 0.20159 | 0.25050 | 0.25081 | 0.25091 | 0.20203 | 0.20206 | 0.19347 |
| Compact Qwen · medium · pregame | 0.20179 | 0.25758 | 0.25221 | 0.25272 | 0.20443 | 0.20306 | 0.19500 |

**Does choosing one draft work better?** Give priority to finished, screened drafts. When none finish, consider all screened drafts. Choose one without seeing its forecast. The agreement rule takes the draft with the highest mean word similarity to the others, inspired by [minimum Bayes risk decoding](https://arxiv.org/abs/2111.09388). The editor uses the predicted probability of a teacher highlight to weight paragraph similarities above each scout’s average. Contrast with a position and length model, the opposite choice and minimizing copying and repetition. All six adjust the head from the same letter and decimal questions. The rightmost column measures how much closer the editor gets to teacher picks than the first usable draft does, on earlier TRAIN games. It is a difference in cosine similarity gaps between chosen and skipped paragraphs. Positive favors the editor.

| Model | First usable | Agreement | Editor | Format | Opposite | Original wording | TRAIN alignment change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 0.20180 | 0.20153 | 0.20149 | 0.20110 | 0.20124 | 0.20136 | +0.0115 |
| Compact Qwen · 0.2 · pregame | 0.20856 | 0.20920 | 0.20752 | 0.20613 | 0.20673 | 0.20763 | +0.0206 |
| Compact Qwen · medium · postmortem | 0.20235 | 0.20243 | 0.20251 | 0.20203 | 0.20173 | 0.20185 | +0.0178 |
| Compact Qwen · medium · pregame | 0.20394 | 0.20311 | 0.20482 | 0.20500 | 0.20180 | 0.20354 | +0.0173 |

The wording check counts possessives such as Home’s and Away’s as team references. Recomputing that feature moved the compact guided letter blend at temperature 0.2 from 0.19116 to 0.19134 on these 246 DEV games, versus 0.19131 for the moneyline. The saved columns and the original answer probabilities are unchanged.

The medium setting uses temperature 0.65 for 48 tokens and 0.55 thereafter. Subtract 2.65 from a token completing a five-token run from the reports and 6 for a repeated four-token run. The setting came from earlier TRAIN drafting checks.

**What survives the rewrite?** A second reader compares both team assignments to extract the same four basketball advantages from Qwen’s columns as from the scouts. Adjust lineups from 459 earlier out-of-season games when comparing averaged readings. Also fit on all 646 sets of scouts or postmortem teacher columns before applying the same adjustment to student writing. This checks for a [difference between training and generated text](https://arxiv.org/abs/2306.13649). The last column tests an additional adjustment on top of all 12 direct scout signals.

| Model | Scout mean | Draft mean | First usable | Editor | Fit on scouts | Fit on teacher | Add to direct |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 0.2 · postmortem | 0.19031 | 0.19203 | 0.19043 | 0.19059 | 0.19280 | 0.19127 | 0.18887 |
| Compact Qwen · 0.2 · pregame | 0.19031 | 0.19227 | 0.19271 | 0.19125 | 0.19118 | 0.19020 | 0.18981 |
| Compact Qwen · medium · postmortem | 0.19031 | 0.19138 | 0.19085 | 0.19044 | 0.18970 | 0.19050 | 0.18840 |
| Compact Qwen · medium · pregame | 0.19031 | 0.19467 | 0.19315 | 0.19320 | 0.18786 | 0.18962 | 0.19171 |

### Can the writer learn which draft to submit?

Adapt the [generate and rank approach](https://arxiv.org/abs/2110.14168). For every pair of drafts of a TRAIN game, model the difference in how closely they match Claude’s final column or the passages selected in the postmortem. Use a ridge regression with equal total weight per game. Inputs cover repetition, copying, length, coverage of the two sides and similarity to each scout and to the other drafts. The selector sees no answers, prices or outcomes.

Fit on 212 earlier games to evaluate alignment on 247 TRAIN games. Use all 459 earlier games to select on DEV. The next two columns after the selection rule measure changes from the first usable draft in similarity to the postmortem column and in the similarity gap between chosen and skipped passages. Both are cosine measures, not factual accuracy. DEV counts refer to switches from the first usable draft. **Copied** measures eight-word overlap. The final two columns use earlier letter and decimal answers to adjust Qwen or lineups on 246 DEV games.

| Model | Writing teacher | Selection rule | Column Δ | Highlights Δ | Switched | Copied | Qwen | Lineups |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · medium | Postmortem | First usable | +0.0000 | +0.0000 | 0 | 1.8% | 0.20235 | 0.19134 |
| Compact Qwen · medium | Postmortem | Postmortem column | +0.0300 | +0.0084 | 187 | 3.3% | 0.20214 | 0.19124 |
| Compact Qwen · medium | Postmortem | Highlights | +0.0167 | +0.0197 | 196 | 2.5% | 0.20251 | 0.19155 |
| Compact Qwen · medium | Postmortem | Pregame column | +0.0295 | +0.0073 | 187 | 3.3% | 0.20195 | 0.19110 |
| Compact Qwen · medium | Postmortem | Difference | +0.0165 | +0.0115 | 188 | 2.3% | 0.20230 | 0.19137 |
| Compact Qwen · medium | Postmortem | Writing features | +0.0252 | +0.0068 | 176 | 2.6% | 0.20198 | 0.19107 |
| Compact Qwen · medium | Postmortem | Shuffled rewards | +0.0141 | +0.0003 | 193 | 4.2% | 0.20194 | 0.19101 |
| Compact Qwen · medium | Postmortem | Consider capped text | +0.0316 | +0.0082 | 209 | 3.1% | 0.20201 | 0.19114 |
| Compact Qwen · medium | Pregame | First usable | +0.0000 | +0.0000 | 0 | 1.5% | 0.20394 | 0.19143 |
| Compact Qwen · medium | Pregame | Postmortem column | +0.0296 | +0.0100 | 192 | 2.6% | 0.20389 | 0.19151 |
| Compact Qwen · medium | Pregame | Highlights | +0.0183 | +0.0177 | 187 | 2.6% | 0.20313 | 0.19060 |
| Compact Qwen · medium | Pregame | Pregame column | +0.0298 | +0.0088 | 190 | 2.7% | 0.20402 | 0.19153 |
| Compact Qwen · medium | Pregame | Difference | +0.0186 | +0.0098 | 186 | 2.1% | 0.20379 | 0.19146 |
| Compact Qwen · medium | Pregame | Writing features | +0.0257 | +0.0066 | 194 | 2.4% | 0.20696 | 0.19427 |
| Compact Qwen · medium | Pregame | Shuffled rewards | -0.0003 | -0.0047 | 195 | 1.4% | 0.20447 | 0.19214 |
| Compact Qwen · medium | Pregame | Consider capped text | +0.0302 | +0.0120 | 209 | 2.4% | 0.20296 | 0.19058 |
| Compact Qwen · temperature 0.2 | Postmortem | First usable | +0.0000 | +0.0000 | 0 | 56.6% | 0.20180 | 0.19068 |
| Compact Qwen · temperature 0.2 | Postmortem | Postmortem column | +0.0230 | -0.0025 | 125 | 68.7% | 0.20159 | 0.19049 |
| Compact Qwen · temperature 0.2 | Postmortem | Highlights | +0.0116 | +0.0117 | 124 | 61.0% | 0.20134 | 0.19045 |
| Compact Qwen · temperature 0.2 | Postmortem | Pregame column | +0.0230 | -0.0028 | 114 | 68.8% | 0.20154 | 0.19043 |
| Compact Qwen · temperature 0.2 | Postmortem | Difference | +0.0090 | +0.0034 | 129 | 57.1% | 0.20155 | 0.19054 |
| Compact Qwen · temperature 0.2 | Postmortem | Writing features | +0.0201 | +0.0001 | 119 | 69.9% | 0.20146 | 0.19034 |
| Compact Qwen · temperature 0.2 | Postmortem | Shuffled rewards | +0.0017 | +0.0029 | 135 | 57.0% | 0.20141 | 0.19028 |
| Compact Qwen · temperature 0.2 | Postmortem | Consider capped text | +0.0430 | +0.0138 | 215 | 83.7% | 0.20164 | 0.19077 |
| Compact Qwen · temperature 0.2 | Pregame | First usable | +0.0000 | +0.0000 | 0 | 52.7% | 0.20856 | 0.19441 |
| Compact Qwen · temperature 0.2 | Pregame | Postmortem column | +0.0298 | +0.0128 | 127 | 67.3% | 0.20690 | 0.19308 |
| Compact Qwen · temperature 0.2 | Pregame | Highlights | +0.0226 | +0.0192 | 138 | 61.8% | 0.20721 | 0.19332 |
| Compact Qwen · temperature 0.2 | Pregame | Pregame column | +0.0295 | +0.0103 | 122 | 67.7% | 0.20718 | 0.19330 |
| Compact Qwen · temperature 0.2 | Pregame | Difference | +0.0222 | +0.0134 | 136 | 51.7% | 0.20797 | 0.19374 |
| Compact Qwen · temperature 0.2 | Pregame | Writing features | +0.0294 | +0.0086 | 122 | 69.1% | 0.20691 | 0.19297 |
| Compact Qwen · temperature 0.2 | Pregame | Shuffled rewards | +0.0169 | -0.0052 | 132 | 53.6% | 0.20656 | 0.19253 |
| Compact Qwen · temperature 0.2 | Pregame | Consider capped text | +0.0582 | +0.0289 | 212 | 81.3% | 0.20624 | 0.19240 |

Compact Qwen · medium. Selecting for teacher wording changed Brier by -0.00021 (-0.00254 to +0.00213) against taking the first usable postmortem-trained draft. Compact Qwen · temperature 0.2. Selecting for teacher wording changed Brier by -0.00022 (-0.00098 to +0.00054) against taking the first usable postmortem-trained draft. Intervals jointly cover the selection variants and both writers for each sampling scheme, with game dates resampled. Here the difference rule favors similarity to the postmortem column over similarity to the pregame one. Shuffling reassigns rewards within each game.



### Earlier archive and baseline results

The [first 646-teacher study](https://github.com/TommySini/nba-deep-learning-forecasting/blob/c3cf99c242c79b40da9bc0f827b580c813a50d05/docs/autoresearch.md#full-training-split-on-the-mac) preserves the original 246-game report analysis, source and team controls, Brier decomposition, margin and participation experiments, writing objectives and 63-game follow-up. The scorecard retains the paired comparisons. The [646-game replication](https://github.com/TommySini/nba-deep-learning-forecasting/blob/2cb6017a90b5b9aa28bb23a9336c50a2feb3be89/docs/autoresearch.md#full-training-split-on-the-mac) records the frozen rule for the other 129 DEV games, the six statistical models, team exclusions, repeated teacher readings, calibration, source quality and draft selection. The [document study](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0940be6ff3ab2368ed5550d4d66e16a0b2a60245/docs/autoresearch.md#full-training-split-on-the-mac) includes the first team publication encoder, the fixed-weight preview replacement for Compact Qwen, and five-way sampling at temperature 0.2. Earlier score tables describe the coverage available at the time.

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
