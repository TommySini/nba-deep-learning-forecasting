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

**What to run next.** Evaluate the lineup model, the article and notes correction and each independent writer on the same pregame information. Report the league-wide result even when the source-rich subset looks promising. Keep the probability head separate from the generated number.

Brier on priced games, lower is better. Counts are 1,228, 245, 1,789, 374 and 90 respectively. TRAIN here uses a common out-of-season window in 2022–23. The final models use all 13,208 training outcomes. Counts beside model names are the numbers of training games with three scouts. The last column requires both PDFs in the wider index.

| Method | Earlier TRAIN | TRAIN reports | DEV | DEV reports | Two PDFs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pregame moneyline | 0.21737 | 0.21454 | 0.20142 | 0.19915 | 0.18093 |
| Lineup network | 0.22120 | 0.21477 | 0.20422 | 0.20229 | 0.18389 |
| Article and team notes · 646 | 0.22190 | 0.21639 | 0.20313 | 0.20003 | 0.18210 |
| Compact Qwen forecast only · 646 | 0.22526 | 0.22128 | 0.20990 | 0.20710 | 0.18908 |
| Compact Qwen guided writer · 646 | 0.22511 | 0.22115 | 0.21008 | 0.20859 | 0.19273 |
| Lineups + Compact Qwen writer · 646 | 0.22227 | 0.22014 | 0.20421 | 0.20227 | 0.18481 |
| Lineups + projected skills and text · 646 | 0.22120 | 0.21449 | 0.20438 | 0.20112 | 0.17970 |

The writer rows use Qwen’s own probability head. The two-way combinations learn how much to trust that forecast relative to lineups. The last model in each group uses frozen Qwen4 article features to predict basketball skills and what the teachers would say. That model is a correction to lineups, distinct from the fine-tuned writer.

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

Compare the 984 distinct forecasts from 1231 non-reference rows of the current scorecard, including weak controls. The first selection uses the lowest Brier from 2022–23 out-of-fold TRAIN forecasts in each group. The other selection deliberately picks the best score **after** inspecting that DEV group. These choices can identify different models. Use the DEV minimum to describe the search, never as the expected gain. All 375 DEV games with two team records in the original snapshot have reports and 374 have a pregame price. For the 128 additional priced games use the same 2022–23 selection as for the original 246. Group PDFs by the material supplied to the scouts on first reading. Models trained on earlier deliveries retain their original fallback outside their recorded coverage.

| DEV group | Games | TRAIN pick on DEV | Lowest on DEV | Lineups | Market | Below market before adjustment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Quoted | 1,789 | 0.20647 | 0.20303 | 0.20422 | 0.20142 | 0 |
| All priced with reports | 374 | 0.20309 | 0.19934 | 0.20229 | 0.19915 | 0 |
| Original reports | 246 | 0.19178 | 0.18671 | 0.19057 | 0.19131 | 399 |
| Additional priced reports | 128 | 0.22482 | 0.21557 | 0.22482 | 0.21422 | 0 |
| No team PDF | 124 | 0.25533 | 0.20702 | 0.21105 | 0.21037 | 114 |
| One team PDF | 178 | 0.20260 | 0.19704 | 0.20220 | 0.19590 | 0 |
| Two team PDFs | 72 | 0.18845 | 0.17954 | 0.18743 | 0.18785 | 551 |
| Two in wider index | 90 | 0.18821 | 0.17798 | 0.18389 | 0.18093 | 29 |

For each of 10,000 resamples, draw all 237 game dates with replacement once. Use the same draw across forecasts, both references and the eight overlapping groups. Subtract losses before aggregating by date. A probability changed by at most four units of double-precision machine epsilon counts as identical. This removes two spurious weekly differences from converting the lineup probability to log odds and back. Take the 95th percentile of the largest absolute centered change divided by its bootstrap standard deviation. This single simultaneous cutoff (4.56) follows the multiple-comparison principle in [Romano and Wolf](https://www.ssc.wisc.edu/~bhansen/718/RomanoWolf2005.pdf). Repeat over 38 calendar weeks as a sensitivity check.

1 difference had a simultaneous interval entirely below zero. Monday-based weeks yielded 7 such differences. The lowest score on priced games with reports changes Brier by +0.00019 versus the price (simultaneous 95% interval -0.01593, +0.01631). With two team PDFs the market already scores 0.18785. Lower absolute scores there can reflect easier games. The comparison covers the displayed forecasts conditional on their fits. Earlier development choices, hidden checks and future distribution shifts still require an independent evaluation.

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

On the 72 games with both PDFs supplied, the guided forecast changed Brier by -0.00329 against lineups (simultaneous 95% interval -0.00706 to +0.00048) and -0.00371 against the market (-0.03240 to +0.02498). Excluding one of 28 clubs at a time from scoring leaves changes against lineups from -0.00395 to -0.00266.

The guided forecast reduced total error against lineups in 20 of 24 Monday-based weeks. Moving the week boundary through all seven weekdays gives a simultaneous interval entirely below zero in 1 of seven cases. The date analysis remains primary. The scouts-only target scores 0.18411 versus 0.18414 for the guided target on those 72 games. This comparison cannot attribute the improvement to the postmortem.

**Rows passing the joint date comparison**

- Can source quality tell us when to use the skill forecasts? · 646 TRAIN triples · Lineups · reassign source information on TRAIN on 72 games changed Brier by -0.00371 (-0.00737, -0.00006) against lineups. The change on the other priced games was +0.00051.

Only reassignment controls cleared the joint date comparison. This provides no evidence that correct source assignments helped.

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

Choosing on 2022–23 selected lineups with confidence and disagreement, scoring 0.20457 on all priced DEV. The full coverage and confidence gate changed Brier by +0.00017 (-0.00051 to +0.00084) against lineups there. A favorable result on the two-PDF group does not establish a market advantage. The wider eight-group scorecard screen gives a simultaneous interval of -0.00993 to +0.00154 against lineups and -0.02705 to +0.02458 against the market on the 90 games. Week blocking gives an interval below zero against lineups with 0 of seven starting weekdays.

**Does the sample explain the gain?** On all 90 two-PDF games, the article model read the shared pregame preview. Of these previews, 88 came from Field Level Media. Match each game to a different game without two PDFs in the wider index, using only the same season, pregame lineup strength, rest, rotation changes, absences and calendar date. Try matching with and without a preference for the same club in the same home or away role. In the last row, also require three scout reports. Every comparison game also has a shared preview.

Compare the lineup blend that uses only confidence and disagreement. It receives no publication counts. Changes are relative to lineups on each set. The last column subtracts the matched change from the two-PDF change. Resample 167 game dates together, keeping matches fixed and adjusting across 42 contrasts.

| Comparison | Same club and role | Mean probability gap | Mean days apart | Two PDFs | Matched | Difference and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prefer same club | 90 | 3.7% | 18.9 | -0.00348 | +0.00065 | -0.00413 (-0.00815, -0.00011) |
| Ignore club | 17 | 2.3% | 13.6 | -0.00348 | -0.00136 | -0.00212 (-0.00577, +0.00154) |
| Require reports | 84 | 5.5% | 24.1 | -0.00348 | +0.00028 | -0.00376 (-0.00785, +0.00032) |

On the 72 games where both PDFs were supplied to the scouts, matching by club gives -0.00424 (-0.00851, +0.00004). The sensitivity to matching and the gains without access to the publications make this poor evidence that the PDF content caused the improvement.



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

On 374 priced games, practicing after the column yielded 0.24838 for the numeric response, 0.20849 for its separate forecast head and 0.20911 using the response to adjust the head. Consistency between the two directions can improve even when the model gives nearly every game the same probability.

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
| Compact Qwen · 0.2 · pregame | 0.19031 | 0.19227 | 0.19271 | 0.19125 | 0.19118 | 0.19020 | 0.18981 |

### Earlier archive and baseline results

The [first 646-teacher study](https://github.com/TommySini/nba-deep-learning-forecasting/blob/c3cf99c242c79b40da9bc0f827b580c813a50d05/docs/autoresearch.md#full-training-split-on-the-mac) preserves the original 246-game report analysis, source and team controls, Brier decomposition, margin and participation experiments, writing objectives and 63-game follow-up. The scorecard retains the paired comparisons. The [646-game replication](https://github.com/TommySini/nba-deep-learning-forecasting/blob/2cb6017a90b5b9aa28bb23a9336c50a2feb3be89/docs/autoresearch.md#full-training-split-on-the-mac) records the frozen rule for the other 129 DEV games, the six statistical models, team exclusions, repeated teacher readings, calibration, source quality and draft selection. Earlier score tables describe the coverage available at the time.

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
