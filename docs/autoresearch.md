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

**Current recommendation.** Keep the lineup network as the price-free baseline. On all 1,789 priced DEV games it scored .204218, versus .201416 for the moneyline. The strongest practical result from [the new sources](#can-recovered-status-improve-the-lineup-model) concerned playing time. Recovered official statuses reduced mean absolute error from 5.19 to 4.34 minutes across 6,775 player-games with complete boxes on previously unmatched sides. Evidence for a gain in win prediction was much weaker. All results below are exploratory. TEST remains closed.

**[Full schedule](#how-does-the-expanded-forecast-perform-on-the-full-schedule).** We obtained forecasts for every DEV game. The original writer with lineups elsewhere scored .203248. Extending the writer to all 720 priced games with three reports and using one matchup scout plus the shooting adjustment on the remaining 1,069 scored .205816. On the 1,415 games beyond the original sample, adding the new text to the same shooting forecast changed Brier by −.000100 (−.000697 to +.000497). The expanded rule lost ground mainly when we applied the shooting adjustment more broadly. The [wording check](#can-one-matchup-scout-cover-every-game) found one exact final score phrased as a hypothetical. Excluding possible scores left the conclusion unchanged.

**[Five drafts with expanded coverage](#does-the-writer-help-on-the-new-games).** Of the 347 additional DEV games with one team PDF, 346 had a price. On those games the four-skill scout forecast scored 0.193213. Five drafts from the pregame writer gave 0.192806, the postmortem-trained writer gave 0.196064 and plain lineups scored 0.190455. Across the combined 720 priced games, the pregame writer scored 0.195322 versus 0.196603 for lineups and 0.192149 for the market. With ordinary lineups elsewhere the pregame forecast scored 0.203703 on all 1,789. The gain on the original games did not carry over in full.

**Five drafts on the original group.** Read the four basketball advantages in each of five Qwen4 drafts, then adjust the three scouts’ forecast. On 374 priced DEV games, the scouts scored 0.19929, the pregame-trained writer 0.19765 and the postmortem-trained writer 0.19774. The moneyline scored 0.19915. For the pregame writer, the simultaneous 95% interval on the difference from the moneyline is -0.01182 to +0.00882. Changing to postmortem training moved Brier by +0.00009 [-0.00457, +0.00475]. Combining four writers using an earlier-season network gave 0.19807. On 128 additional priced games, the pregame writer scored 0.21843 against 0.21422. With lineups on uncovered games its full-slate result is 0.20325 against 0.20142. The historical comparisons support further study. The data do not establish a market edge. [See the stability checks](#can-the-draft-advantage-survive-new-games-and-changes-in-coverage).

**After inspecting DEV.** Discounting shooting variation in earlier games and fitting nonnegative scout weights on 1,072 TRAIN triples gave 0.19834 against the market’s 0.19915 on 374 games with reports. On the 128 additional priced games, the corresponding scores were 0.22326 and 0.21422. In 107 of 1,000 matched shuffles the reassigned reports did at least as well. This comparison needs independent validation.

**Independent checks.** [Separate what Qwen writes from how its reader uses the text](#is-the-change-in-the-drafts-or-the-reader) and [evaluate additional games with one PDF](#can-the-same-readers-work-on-additional-games-with-a-single-team-pdf).

**Original 646-game fit.** The original 246 games and 129 additional games cover all 375 games with both teams’ documents in this snapshot. Keep one game without a price for the lineup comparison. The reader scores which team has the edge in shooting, ball security, offensive rebounding and foul pressure. Freeze its twelve coefficients from 646 TRAIN games before collecting the additional reports.

| DEV group | Games | Lineups | Lineups with scouts | Moneyline |
| --- | ---: | ---: | ---: | ---: |
| Original | 246 | 0.19057 | 0.18780 | 0.19131 |
| Additional | 129 | 0.22416 | 0.22873 | — |
| Additional priced | 128 | 0.22482 | 0.22891 | 0.21422 |
| All priced with reports | 374 | 0.20229 | 0.20187 | 0.19915 |

Adding scouts on the 129 games changed Brier by +0.00458 relative to lineups (simultaneous 95% interval -0.00534 to +0.01449). The difference against the moneyline on the 128 eligible games was +0.01469 (+0.00062 to +0.02877). With nonnegative weights the combined score is 0.20130 on the 374 priced games. Neither version beat the market on this expanded sample. The unconstrained procedure had lost to lineups on the 247 earlier 2022–23 TRAIN games (0.22217 versus 0.21405). The text was new. The game outcomes had already appeared in aggregate DEV comparisons.

**Independent forecasts.** Train the statistical network and each writer separately. Train the combination on predictions made out of season. The twelve-coefficient reading above is a direct correction to lineups, separate from both Qwen and the learned combination. Use the corresponding comparisons below to evaluate those models.

**Postmortem training.** In 712 earlier TRAIN games, highlighting paragraphs increased Claude’s similarity to those passages. Where the two teachers favored opposite teams on a skill, postmortem training changed compact Qwen’s agreement with the guided teacher by +0.53 percentage points (-4.89 to +5.95 at medium temperature). With 1,072 training triples, balancing the two outcomes moved postmortem Qwen4 from 0.21536 to 0.20835. Selecting the training recipe on earlier games and learning a blend with lineups gave 0.20249 on 374 priced DEV games.

**Same evidence.** With the same three reports and 14 printed ratings, Claude scored 0.21352 raw and 0.21288 after calibration on earlier predictions. The calibrated postmortem Qwen4 scored 0.23623 reading the ratings as text and 0.20750 when its probability head also received the printed categories as numbers. A logistic model using the categories alone scored 0.20387. Claude scored 0.20732 with isotonic calibration. The moneyline scored 0.19915 on these 374 DEV games.

**Draft selection.** After training Qwen4 on 1,072 guided columns, the learned selector’s top draft scored 0.21879 on 374 priced games. Picking the forecast closest to the numerical card scored 0.21726. Keeping the card and exchanging drafts within season and PDF count did at least as well in 0 of 1,000 trials with the learned selector. Starting from the shooting-adjusted lineup and scout forecast, the network using all five drafts to adjust four basketball skills moved Brier from 0.19929 to 0.19774 (difference -0.00155, simultaneous 95% interval -0.00457 to +0.00146).

**Reading the drafts.** With 1,072 TRAIN triples, reading Qwen4’s drafts for the four basketball advantages and averaging the resulting lineup adjustments gave 0.19880 on 374 priced games (gap to the market -0.00035, simultaneous 95% interval -0.01204 to +0.01135). It scored 0.22241 against 0.21422 on the 128 additional games and 0.20614 against 0.20142 on the full priced slate with a statistical fallback. Using a constant blend for each refit beat changing the weights by draft agreement for 10 of 10 writers. Each comparison averaged 64 refits on resampled TRAIN dates. Separately, choosing a writing method by Brier on 247 earlier games gave 0.21242 against 0.19915 for the moneyline on 374 common DEV games (difference +0.01327, simultaneous 95% interval -0.00695 to +0.03348).

**Exploratory text comparison.** Using 1,072 TRAIN triples, adding both text corrections to the shooting-adjusted lineup forecast scored 0.20201 on 374 priced DEV games versus 0.19915 for the moneyline. The separate network scored 0.20066. On the additional 128, the additive forecast scored 0.22618 against 0.21422. We chose this combination after inspecting DEV.

**Team and player ratings.** With 1,072 TRAIN triples, adding both text adjustments to the player blend gave 0.20139 vs 0.19915 on 374 priced cases (-0.01218 to +0.01667 for the gap). On 128 additional games it scored 0.21884 vs 0.21422. The five-way network scored 0.20056 on 374. The earlier TRAIN slice went from 0.22254 to 0.22856 with text. This comparison followed inspection of DEV. [See the matched comparisons](#does-the-same-report-help-a-different-statistical-model).

**What to run next.** Start with a prospective test of the recovered lineup against the original lineup. Check the incremental value of the pregame writer separately, with plain lineup fallback when eligible reports are missing. Keep both versions of each forecast, plus source timestamps, prompts, model revisions and coverage, before tipoff minus one hour. Score the whole schedule and a predeclared matched subset. Use the moneyline only for comparison after the forecasts are locked. Do not promote a writer based on repeated DEV use. For example, on priced games the expanded writer with lineup fallback improved on lineups by .000515, but that includes the original development sample and there is no season-shuffled result with every writing stage cross-fitted.

Brier on priced games, lower is better. Counts are 1,228, 245, 1,789, 374 and 90 respectively. TRAIN here uses a common out-of-season window in 2022–23, with the original 245 priced report games in the second column for every comparison. The final models use all 13,208 training outcomes. Counts beside model names are the numbers of training games with three scouts. The last column requires both PDFs in the wider index.

| Method | Earlier TRAIN | TRAIN reports | DEV | DEV reports | Two PDFs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pregame moneyline | 0.21737 | 0.21454 | 0.20142 | 0.19915 | 0.18093 |
| Lineup network | 0.22120 | 0.21477 | 0.20422 | 0.20229 | 0.18389 |
| Claude with TRAIN calibration | 0.22362 | 0.22592 | 0.20643 | 0.21288 | 0.20087 |
| Claude + lineups with fixed weights | 0.22109 | 0.21455 | 0.20408 | 0.20164 | 0.18394 |
| Claude matchup update | 0.22142 | 0.21404 | 0.20632 | 0.19969 | 0.17751 |
| Article and team notes · 646 | 0.22190 | 0.21639 | 0.20313 | 0.20003 | 0.18210 |
| Compact Qwen forecast only · 646 | 0.22526 | 0.22128 | 0.20990 | 0.20710 | 0.18908 |
| Compact Qwen guided writer · 646 | 0.22511 | 0.22115 | 0.21008 | 0.20859 | 0.19273 |
| Lineups + Compact Qwen writer · 646 | 0.22227 | 0.22014 | 0.20421 | 0.20227 | 0.18481 |
| Compact Qwen + scouts + lineups · three recipes · 646 | 0.22265 | 0.22206 | 0.20496 | 0.20586 | 0.18672 |
| Compact Qwen draft average · 646 | 0.22173 | 0.21486 | 0.20627 | 0.19943 | 0.17902 |
| Compact Qwen with fixed weights · 646 | 0.22228 | 0.21763 | 0.20632 | 0.19968 | 0.18183 |
| Compact Qwen with agreement · 646 | 0.22259 | 0.21918 | 0.20657 | 0.20089 | 0.18404 |
| Qwen4 forecast only · 646 | 0.22469 | 0.22060 | 0.23841 | 0.22660 | 0.19241 |
| Qwen4 guided writer · 646 | 0.22684 | 0.22229 | 0.21734 | 0.21161 | 0.18551 |
| Lineups + Qwen4 writer · 646 | 0.22108 | 0.21421 | 0.20467 | 0.20444 | 0.18582 |
| Qwen4 + scouts + lineups · three recipes · 646 | 0.22270 | 0.22232 | 0.20498 | 0.20593 | 0.18668 |
| Qwen4 draft average · 646 | 0.22185 | 0.21546 | 0.20608 | 0.19853 | 0.17750 |
| Qwen4 with fixed weights · 646 | 0.22172 | 0.21481 | 0.20662 | 0.20111 | 0.17641 |
| Qwen4 with agreement · 646 | 0.22083 | 0.21036 | 0.20956 | 0.21518 | 0.18290 |
| Two readings with document fallback · 646 | 0.22375 | 0.22565 | 0.20246 | 0.19684 | 0.17764 |
| Four-way source network · 646 | 0.22181 | 0.21591 | 0.20354 | 0.20197 | 0.18658 |
| Lineups + projected skills and text · 646 | 0.22120 | 0.21449 | 0.20438 | 0.20112 | 0.17970 |
| Article and team notes · 1,072 | 0.22148 | 0.21598 | 0.20375 | 0.20130 | 0.18345 |
| Compact Qwen forecast only · 1,072 | 0.22566 | 0.22152 | 0.20991 | 0.20710 | 0.18898 |
| Compact Qwen guided writer · 1,072 | 0.22569 | 0.22132 | 0.20999 | 0.20749 | 0.18898 |
| Lineups + Compact Qwen writer · 1,072 | 0.22290 | 0.22051 | 0.20462 | 0.20421 | 0.18611 |
| Compact Qwen + scouts + lineups · three recipes · 1,072 | 0.22246 | 0.21889 | 0.20491 | 0.20561 | 0.18448 |
| Compact Qwen guided writer · three seeds · 1,072 | 0.22514 | 0.22087 | 0.21025 | 0.20774 | 0.18790 |
| Lineups + Compact Qwen with seed deviation · 1,072 | 0.22272 | 0.22002 | 0.20465 | 0.20437 | 0.18694 |
| Compact Qwen before writing + lineups · 1,072 | 0.22096 | 0.21402 | 0.20454 | 0.20381 | 0.18304 |
| Compact Qwen after writing + lineups · 1,072 | 0.22094 | 0.21419 | 0.20425 | 0.20244 | 0.18405 |
| Compact Qwen draft average · 1,072 | 0.22196 | 0.21619 | 0.20627 | 0.19945 | 0.17776 |
| Compact Qwen with fixed weights · 1,072 | 0.22292 | 0.21720 | 0.20630 | 0.19961 | 0.17825 |
| Compact Qwen with agreement · 1,072 | 0.22277 | 0.21746 | 0.20643 | 0.20021 | 0.18182 |
| Qwen4 forecast only · 1,072 | 0.22646 | 0.22213 | 0.22885 | 0.22040 | 0.18921 |
| Qwen4 guided writer · 1,072 | 0.22630 | 0.22135 | 0.21914 | 0.21536 | 0.18688 |
| Lineups + Qwen4 writer · 1,072 | 0.22096 | 0.21508 | 0.20477 | 0.20495 | 0.18034 |
| Qwen4 + scouts + lineups · three recipes · 1,072 | 0.22196 | 0.21741 | 0.20489 | 0.20552 | 0.18425 |
| Qwen4 guided writer · three seeds · 1,072 | 0.22491 | 0.22026 | 0.21034 | 0.20811 | 0.18717 |
| Lineups + Qwen4 with seed deviation · 1,072 | 0.22220 | 0.21835 | 0.20469 | 0.20453 | 0.18590 |
| Qwen4 before writing + lineups · 1,072 | 0.22032 | 0.21330 | 0.20438 | 0.20307 | 0.18363 |
| Qwen4 after writing + lineups · 1,072 | 0.22059 | 0.21336 | 0.20446 | 0.20343 | 0.18345 |
| Qwen4 draft average · 1,072 | 0.22177 | 0.21526 | 0.20614 | 0.19880 | 0.17663 |
| Qwen4 with fixed weights · 1,072 | 0.22151 | 0.21432 | 0.20669 | 0.20144 | 0.17606 |
| Qwen4 with agreement · 1,072 | 0.22128 | 0.21194 | 0.20793 | 0.20736 | 0.17751 |
| Two readings with document fallback · 1,072 | 0.22270 | 0.22601 | 0.20377 | 0.20139 | 0.18289 |
| Four-way source network · 1,072 | 0.22143 | 0.21979 | 0.20390 | 0.20200 | 0.18284 |
| Lineups + projected skills and text · 1,072 | 0.22130 | 0.21490 | 0.20425 | 0.20194 | 0.18155 |

The writer rows use Qwen’s own probability head. The two-way combinations learn how much to trust that forecast relative to lineups. The draft comparisons use the postmortem writers, medium sampling for compact Qwen and the original temperature for Qwen4. They average forecasts from each usable draft or combine the two independent heads and two text corrections across 64 refits. With no draft, they fall back to shooting-adjusted lineups. The projected skills model uses frozen Qwen4 article features to predict basketball skills and what the teachers would say. That model is a correction to lineups, distinct from the fine-tuned writer.

### Does training on more reports help on unchanged games?

Fix the comparison before fitting on all 1,072 TRAIN triples. Subtract each 646-game model’s Brier from its expanded fit on exactly the same 374 priced DEV games. The primary comparison uses the 352 games whose scout reports stay identical. The remaining 22 got new inputs at evaluation, so we show their changes separately. Training also restores one missing source on 21 original games. These fits share 13,208 TRAIN outcomes. The number of training games with three scouts changes by 426.

For each model size, also measure the postmortem teacher’s advantage over the pregame teacher in each fit. A negative change means that postmortem guidance became more helpful. Use the original forecast heads and the guided writer in both networks. Resample game dates 10,000 times for a joint interval over all 14 comparisons on 352 games. The full comparison and the 22 restored cases are descriptive.

| Change from the expanded training fit | All 374 | Same inputs on 352 (joint 95% interval) | Restored 22 |
| --- | ---: | ---: | ---: |
| Compact · forecast only | -0.00000 | +0.00001 (-0.00013 to +0.00015) | -0.00025 |
| Compact · pregame teacher | -0.00091 | -0.00062 (-0.00383 to +0.00260) | -0.00558 |
| Compact · postmortem teacher | -0.00109 | -0.00074 (-0.00452 to +0.00305) | -0.00685 |
| Compact · lineups and guided writer | +0.00194 | +0.00216 (-0.00183 to +0.00615) | -0.00160 |
| Compact · lineups, guided writer and scouts | +0.00027 | +0.00093 (-0.00233 to +0.00419) | -0.01024 |
| Compact · change in guidance effect | -0.00018 | -0.00012 (-0.00077 to +0.00054) | -0.00127 |
| Qwen4 · forecast only | -0.00620 | -0.00639 (-0.01025 to -0.00254) | -0.00310 |
| Qwen4 · pregame teacher | -0.00339 | -0.00343 (-0.00614 to -0.00073) | -0.00267 |
| Qwen4 · postmortem teacher | +0.00374 | +0.00409 (+0.00096 to +0.00722) | -0.00172 |
| Qwen4 · lineups and guided writer | +0.00051 | +0.00077 (-0.00541 to +0.00695) | -0.00364 |
| Qwen4 · lineups, guided writer and scouts | +0.00385 | +0.00396 (-0.00234 to +0.01027) | +0.00205 |
| Qwen4 · change in guidance effect | +0.00713 | +0.00752 (+0.00181 to +0.01322) | +0.00095 |
| Two readings with document fallback | +0.00455 | +0.00365 (-0.00074 to +0.00804) | +0.01901 |
| Four-way source network | +0.00003 | +0.00064 (-0.00392 to +0.00520) | -0.00967 |
### Does the change survive a refit?

Repeat both training sizes with seeds 230, 231 and 232. Each fit sees all 13,208 outcomes. Only the report coverage changes between sizes. Use 352 priced DEV games with identical scouting inputs across fits. Match raw scores to the very same adapters after shifting log odds to reproduce each fit’s TRAIN home win rate. Average the three probabilities before scoring. A negative change favors more training reports.

| Writer | Supervision | Forecast | 646 | 1,072 | Change and joint 95% interval | Changes by seed, 230 / 231 / 232 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| compact Qwen | Forecast only | Raw | 0.20753 | 0.20765 | +0.00012 (-0.00029 to +0.00054) | +0.00001 / +0.00049 / +0.00003 |
| compact Qwen | Forecast only | Adjusted | 0.20742 | 0.20751 | +0.00009 (-0.00028 to +0.00047) | +0.00001 / +0.00022 / +0.00005 |
| compact Qwen | Pregame | Raw | 0.20800 | 0.20844 | +0.00044 (-0.00138 to +0.00226) | -0.00062 / +0.00061 / +0.00025 |
| compact Qwen | Pregame | Adjusted | 0.20779 | 0.20787 | +0.00009 (-0.00179 to +0.00197) | -0.00027 / +0.00031 / +0.00009 |
| compact Qwen | Postmortem | Raw | 0.20788 | 0.20848 | +0.00061 (-0.00109 to +0.00230) | -0.00074 / -0.00032 / +0.00054 |
| compact Qwen | Postmortem | Adjusted | 0.20769 | 0.20795 | +0.00026 (-0.00148 to +0.00200) | -0.00024 / +0.00016 / +0.00029 |
| Qwen4 | Forecast only | Raw | 0.20980 | 0.21026 | +0.00046 (-0.00020 to +0.00113) | -0.00576 / +0.00146 / -0.00070 |
| Qwen4 | Forecast only | Adjusted | 0.20779 | 0.20802 | +0.00023 (-0.00063 to +0.00109) | +0.00042 / +0.00043 / -0.00010 |
| Qwen4 | Pregame | Raw | 0.20715 | 0.20826 | +0.00111 (-0.00075 to +0.00297) | -0.00298 / +0.00110 / -0.00641 |
| Qwen4 | Pregame | Adjusted | 0.20773 | 0.20828 | +0.00055 (-0.00103 to +0.00213) | +0.00038 / +0.00075 / +0.00042 |
| Qwen4 | Postmortem | Raw | 0.20791 | 0.20868 | +0.00077 (-0.00047 to +0.00201) | +0.00214 / -0.00023 / -0.00159 |
| Qwen4 | Postmortem | Adjusted | 0.20797 | 0.20859 | +0.00062 (-0.00069 to +0.00193) | +0.00098 / +0.00001 / +0.00057 |

For each training size, subtract the pregame teacher’s Brier from the postmortem teacher’s Brier. Subtract the effect at 646 from the effect at 1,072. Negative values mean the extra reports made postmortem guidance more useful. Intervals resample 188 game dates together 10,000 times over 13 contrasts per model. They condition on those three fits. Seed differences and repeated runs give a separate view of training variation.

**compact Qwen.** At seed 230 the original 646-game postmortem run scored 0.20826. The raw refit scored 0.20826. Its largest probability difference was 0.00 percentage points. The change in the postmortem effect was +0.00016 (-0.00008 to +0.00041) before adjustment and +0.00017 (-0.00006 to +0.00041) after. With the larger training set, switching from pregame to postmortem gave +0.00008 (-0.00008 to +0.00023) after adjustment.

**Qwen4.** At seed 230 the original 646-game postmortem run scored 0.21258. The raw refit scored 0.21453. Its largest probability difference was 2.34 percentage points. The change in the postmortem effect was -0.00034 (-0.00113 to +0.00045) before adjustment and +0.00007 (-0.00044 to +0.00058) after. With the larger training set, switching from pregame to postmortem gave +0.00031 (-0.00020 to +0.00082) after adjustment.


### What can a new probability layer recover?

Refitting the probability layer on TRAIN improved Brier on 374 priced DEV games. Compact Qwen 0.20749 → 0.20552, Qwen4 0.21536 → 0.20625. The card alone scored 0.20555 and lineups scored 0.20229.

Freeze each writer and fit three regularized linear models to the remaining errors of a 14-variable logistic model, one at each position in the prompt. Average the three adjustments. The first position sees the prose before the numerical card. Use that position alone to forecast the winner or to adjust the card. The last two positions also see the printed card. This experiment adapts the idea of testing a [linear readout on frozen features](https://arxiv.org/abs/2202.10054) and [retraining the final layer](https://arxiv.org/abs/2204.02937). We use earlier NBA outcomes and no group labels.

Fit on all 13,208 TRAIN outcomes for DEV. Use the three scouts on 1,072 of those games and the preview path elsewhere. The article comparison replaces the three reports only at prediction time. For the shuffle, permute TRAIN errors within the same season and predicted probability band. Choose among nine settings using the 712 earlier report forecasts. Combine the new guided forecast and the separate lineup forecast using a fixed weight or a small network fitted to all 2,460 earlier predictions. The report-only network learns on 712 and keeps the lineup forecast elsewhere.

| Forecast | Earlier 363 | Priced DEV 1,789 | Reports 374 | Added 128 | Two PDFs 90 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lineup network | 0.22349 | 0.20422 | 0.20229 | 0.22482 | 0.18389 |
| Moneyline | 0.22132 | 0.20142 | 0.19915 | 0.21422 | 0.18093 |
| Compact Qwen · Joint head | 0.23055 | 0.20999 | 0.20749 | 0.21993 | 0.18898 |
| Compact Qwen · Correct the intercept | 0.23089 | 0.21026 | 0.20752 | 0.21974 | 0.18837 |
| Numeric card alone | 0.21888 | 0.20823 | 0.20555 | 0.21966 | 0.18654 |
| Compact Qwen · Card + base model | 0.21933 | 0.20819 | 0.20552 | 0.21942 | 0.18624 |
| Compact Qwen · Card + pregame writer | 0.21937 | 0.20816 | 0.20559 | 0.21963 | 0.18628 |
| Compact Qwen · Card + guided writer | 0.21939 | 0.20819 | 0.20552 | 0.21953 | 0.18616 |
| Compact Qwen · Guided · text alone | 0.24121 | 0.24646 | 0.24748 | 0.24442 | 0.23702 |
| Compact Qwen · Card + guided text alone | 0.21954 | 0.20837 | 0.20549 | 0.21941 | 0.18631 |
| Compact Qwen · Replace reports with previews | 0.22068 | 0.20831 | 0.20608 | 0.22109 | 0.18711 |
| Compact Qwen · Reassign TRAIN errors | 0.22037 | 0.20815 | 0.20552 | 0.22072 | 0.18727 |
| Compact Qwen · Earlier selection | 0.23089 | 0.20850 | 0.20508 | 0.21907 | 0.18542 |
| Compact Qwen · Fixed combination | 0.21964 | 0.20644 | 0.20399 | 0.22066 | 0.18512 |
| Compact Qwen · Learned combination | 0.22073 | 0.20601 | 0.20326 | 0.22088 | 0.18495 |
| Compact Qwen · Learned on reports only | 0.22103 | 0.20470 | 0.20461 | 0.22347 | 0.18407 |
| Qwen4 · Joint head | 0.22790 | 0.21914 | 0.21536 | 0.22533 | 0.18688 |
| Qwen4 · Correct the intercept | 0.22884 | 0.21037 | 0.20801 | 0.22077 | 0.18731 |
| Qwen4 · Card + base model | 0.21923 | 0.20842 | 0.20597 | 0.22082 | 0.18702 |
| Qwen4 · Card + pregame writer | 0.21888 | 0.20843 | 0.20607 | 0.22071 | 0.18670 |
| Qwen4 · Card + guided writer | 0.21913 | 0.20854 | 0.20625 | 0.22078 | 0.18694 |
| Qwen4 · Guided · text alone | 0.24149 | 0.24879 | 0.24786 | 0.24635 | 0.23670 |
| Qwen4 · Card + guided text alone | 0.21968 | 0.20882 | 0.20724 | 0.22132 | 0.18945 |
| Qwen4 · Replace reports with previews | 0.21915 | 0.20829 | 0.20503 | 0.21922 | 0.18681 |
| Qwen4 · Reassign TRAIN errors | 0.22066 | 0.20847 | 0.20545 | 0.21999 | 0.18880 |
| Qwen4 · Earlier selection | 0.22884 | 0.20835 | 0.20550 | 0.21984 | 0.18641 |
| Qwen4 · Fixed combination | 0.21942 | 0.20683 | 0.20465 | 0.22143 | 0.18579 |
| Qwen4 · Learned combination | 0.22085 | 0.20641 | 0.20385 | 0.22167 | 0.18545 |
| Qwen4 · Learned on reports only | 0.22126 | 0.20491 | 0.20560 | 0.22515 | 0.18550 |

- **Compact Qwen.** Against the intercept correction, the new guided head changed Brier by -0.00200 (-0.01081 to +0.00681). Against the numeric card alone the change was -0.00003 (-0.00098 to +0.00093). Against the new pregame head it was -0.00007 (-0.00028 to +0.00014). Earlier selection chose light shrinkage.
- **Qwen4.** Against the intercept correction, the new guided head changed Brier by -0.00175 (-0.01098 to +0.00747). Against the numeric card alone the change was +0.00071 (-0.00111 to +0.00252). Against the new pregame head it was +0.00018 (-0.00045 to +0.00081). Earlier selection chose strong shrinkage.

The earlier column covers priced games with reports in 2022–23. The 95% intervals resample whole dates together and cover 41 contrasts per model and cohort. The five-draft winner questions below are separate from these probability layers. Compact Qwen used the CPU. The Qwen4 CPU check differed from the original probability by up to 0.01023 on 48 earlier games, exceeding the 0.005 replay tolerance. We discarded it and used the same local Metal backend as training. Maximum discrepancies in the accepted full replays were below 0.00043.

### What does each independent forecast add?

The three-way network gave lineups 62.9% of the weight, Qwen4 36.7% and Claude 0.3% on average. Its regularized constant starting weights put 0.0% on Claude before a small floor allowed all three to contribute. It scored 0.20445 on 374 priced DEV games versus 0.20263 with regularized constant weights and 0.19915 for the moneyline.

This test extends [two-forecaster aggregation](https://arxiv.org/abs/2609.33257) to three separate forecasts with a shared information source. Give each writer the same three scouts and rounded ratings. Give the Qwen4 head the same categories numerically. Fit Platt calibration and the combination on earlier seasons only. The game card, reports and statistical forecasts contain no prices.

**Training the network.** Use 347 earlier out-of-season predictions for the 2022–23 check, then 712 for DEV. Compare dropping either forecaster, minimizing Brier with constant weights, shrinking those weights toward equal shares and learning weights for each game. The network reads confidence, disagreement, the shorter note’s length and PDF count. Use lineups for other games. The last combination substitutes the article and notes model when the scouts are missing.

| Priced games | Count | Lineups | + Qwen | + Claude | Both fixed | Shrunk | Network | Document fallback | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN reports | 363 | 0.22349 | 0.22439 | 0.22585 | 0.22567 | 0.22501 | 0.22764 | 0.22764 | 0.22132 |
| All DEV | 1789 | 0.20422 | 0.20443 | 0.20464 | 0.20428 | 0.20429 | 0.20467 | 0.20441 | 0.20142 |
| DEV reports | 374 | 0.20229 | 0.20331 | 0.20431 | 0.20260 | 0.20263 | 0.20445 | 0.20445 | 0.19915 |
| Additional | 128 | 0.22482 | 0.21814 | 0.22463 | 0.21816 | 0.21809 | 0.22178 | 0.22178 | 0.21422 |
| Two PDFs in wider index | 90 | 0.18389 | 0.18094 | 0.18661 | 0.18223 | 0.18223 | 0.18438 | 0.18438 | 0.18093 |
| Two supplied | 87 | 0.18233 | 0.17972 | 0.18554 | 0.18100 | 0.18100 | 0.18350 | 0.18350 | 0.18034 |
| One supplied | 163 | 0.20628 | 0.20675 | 0.20834 | 0.20605 | 0.20608 | 0.20721 | 0.20721 | 0.20065 |
| None supplied | 124 | 0.21105 | 0.21533 | 0.21217 | 0.21322 | 0.21329 | 0.21552 | 0.21552 | 0.21037 |

On 374 priced games, the network changed Brier by +0.00182 (-0.00188 to +0.00551) versus regularized fixed weights. The difference was +0.00014 (-0.00664 to +0.00693) versus leaving out Qwen, +0.00114 (-0.00323 to +0.00552) versus leaving out Claude and +0.00256 (-0.00318 to +0.00829) versus replacing Qwen with a logistic fit on the printed categories. Intervals use joint 95% date resampling. The network without calibration fits all 1,072 earlier games and scored 0.20740. Replacing the guided teacher with a pregame teacher gave 0.20567.

**Do starting weights explain the result?** The initial fit gave Claude zero weight. Before training the network, reserve 1.5% split equally across all three forecasts so each can contribute. Of 512 refits on earlier dates, 70.9% also gave Claude zero weight before applying the floor. With equal starting weights, Claude’s mean network share over 375 games rose to 29.9%. On 374 priced games this changed Brier by +0.00095 (-0.00367 to +0.00557) versus the original network. Starting with the average across refits changed Brier by -0.00015 (-0.00065 to +0.00035). Keeping the average fixed scored 0.20256. Replacing Platt with isotonic calibration scored 0.20241 for fixed weights and 0.20431 for the network. These sensitivity checks followed inspection of the initial weights.

### Does market smoothing help the article encoder?

On 5,829 earlier predictions, the selector chose BGE to correct the lineup forecast. On all 1,789 priced DEV games, that reader scored 0.20435 with outcome targets and 0.20431 with 30% smoothing. The change with smoothing was -0.00004 (-0.00018 to +0.00009). The lineup score was 0.20422 and the moneyline scored 0.20142.

Adapt [Jajal et al.](https://proceedings.mlr.press/v306/jajal26a.html) to a separate text correction. The target is the label minus the out-of-season lineup forecast, starting from a 55% home prior in 2012–13 when no earlier season is available. Compare the outcome, 70% outcome plus 30% historical price, the historical price as a diagnostic target and a control that exchanges the smoothed errors among similar lineup forecasts within TRAIN season. Use the actual result when a price is missing. A pregame forecast never gets the market price as an input.

The final fit includes all 13,208 TRAIN games, 13,190 available prices as optional labels and 13,019 articles. For the 189 missing articles, the preview gives no correction. Read all 1,794 DEV articles. BGE and MPNet combine the signed change when the two names switch with the difference between their mention embeddings. The claims reader uses six directional comparisons. For the Qwen models use only the article state before the first measurement and center on TRAIN. For Qwen4 combine eight coordinates at a time after a fixed random sign and permutation within each state block. The separate MiniLM reader uses the team notes.

**Length check.** BGE read 12,051,001 tokens across the 14,813 screened articles. Retaining 184 per article keeps 2,702,604. At the same ridge penalty of 32, full BGE scored 0.20467 versus 0.20480 for the start alone. The change was -0.00013 (-0.00191 to +0.00165).

For each encoder, use the lowest chronological TRAIN Brier from penalties 4, 32, 256 and 2,048 with 30% smoothing. Keep that penalty for all four target comparisons. The first score below selects the encoder. All remaining scores are on the same priced DEV games.

| Reader | Penalty | Earlier Brier | Outcome | 30% | Price target | Reassigned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BGE | 2048 | 0.21787 | 0.20435 | 0.20431 | 0.20424 | 0.20420 |
| BGE, first 184 | 2048 | 0.21810 | 0.20449 | 0.20445 | 0.20437 | 0.20417 |
| MPNet | 2048 | 0.21795 | 0.20458 | 0.20452 | 0.20438 | 0.20415 |
| Directional claims | 2048 | 0.21809 | 0.20425 | 0.20425 | 0.20424 | 0.20420 |
| Compact Qwen | 2048 | 0.21802 | 0.20437 | 0.20434 | 0.20428 | 0.20423 |
| Qwen4 | 256 | 0.21800 | 0.20447 | 0.20437 | 0.20422 | 0.20418 |
| Team notes | 2048 | 0.21810 | 0.20424 | 0.20424 | 0.20423 | 0.20425 |

The last two combinations learn how much weight to put on the smoothed correction using earlier predictions. The TRAIN check uses 2022–23 and learns only from seasons before it. The two-PDF row counts the publications supplied after recovery. This study follows earlier DEV comparisons. The 95% date intervals cover the contrasts within each comparison group.

| Priced games | Count | Lineups | Outcome | Smoothed | Fixed | Network | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1228 | 0.22120 | 0.22144 | 0.22128 | 0.22128 | 0.22127 | 0.21737 |
| Earlier TRAIN with reports | 363 | 0.22349 | 0.22373 | 0.22365 | 0.22365 | 0.22363 | 0.22132 |
| All DEV | 1789 | 0.20422 | 0.20435 | 0.20431 | 0.20431 | 0.20430 | 0.20142 |
| DEV with reports | 374 | 0.20229 | 0.20210 | 0.20211 | 0.20211 | 0.20211 | 0.19915 |
| Additional | 128 | 0.22482 | 0.22331 | 0.22356 | 0.22356 | 0.22361 | 0.21422 |
| Two supplied | 87 | 0.18233 | 0.18233 | 0.18232 | 0.18232 | 0.18231 | 0.18034 |
| No three scouts | 1415 | 0.20473 | 0.20494 | 0.20489 | 0.20489 | 0.20488 | 0.20202 |

### What information did the game card miss?

Use the same three anonymous Claude reports, the same rounded game card and a second final writing assignment. Ask for a possession, the opponent’s counter and the strongest reason to doubt the argument. Before giving a probability, mark the **additional** evidence for Home or Away on each of four skills. Do not count something already captured by the card or separately credit two reports repeating the same detail. The [two assignments](../scripts/scouting_prompts.py) share the same source material. Run the second with the `--matchup-adjustments` option of `forecast-reports`. Keep the original receipts unchanged.

**Primary comparison.** Start with the same shooting-adjusted lineup probability. Add 0.05 to its log odds for each level of additional support for Home and subtract the same amount for Away, with zero to three levels per skill. One level moves a 50% forecast to about 51.25%. If all four readings are neutral or the report is invalid, retain the prior. This adapts [LEAP’s evidence aggregation](https://arxiv.org/abs/2609.01337) to basketball. Here the ratings come from one column and can be correlated. The mapping and the shared context differ from the paper. Keep all 374 priced games in the comparison and show the 128 additional games and both definitions of two-PDF coverage separately.

**The four extra judgments changed Brier by +0.00025 (-0.00290 to +0.00340) from 0.19944. Reassigning all four within season, PDF count and lineup probability band did at least as well in 562 of 1,000 draws. Changing the question changed Claude’s own calibrated forecast by +0.00021 (-0.00463 to +0.00504).** Intervals are simultaneous at 95% across the contrasts within a row, with game dates resampled together. The prompt comparison changes the length, question and requested evidence together. We have already examined these DEV outcomes in other experiments.

Learned estimates four nonnegative weights. Conditional first removes the part of each judgment predictable from the printed card. On scouts starts instead from the statistical forecast corrected by the three original scout reports. Fit on earlier TRAIN predictions in all cases. With no reports, fall back to the corresponding statistical model.

| Priced games | Count | Shooting | Four signals | Learned | Conditional | Scouts | On scouts | Lineups | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN with reports | 363 | 0.22192 | 0.22075 | 0.22190 | 0.22199 | 0.22144 | 0.22035 | 0.22349 | 0.22132 |
| All DEV | 1789 | 0.20627 | 0.20632 | 0.20629 | 0.20626 | 0.20604 | 0.20637 | 0.20422 | 0.20142 |
| DEV with reports | 374 | 0.19944 | 0.19969 | 0.19953 | 0.19940 | 0.19834 | 0.19994 | 0.20229 | 0.19915 |
| Original | 246 | 0.18720 | 0.18759 | 0.18699 | 0.18713 | 0.18537 | 0.18725 | 0.19057 | 0.19131 |
| Additional | 128 | 0.22295 | 0.22294 | 0.22363 | 0.22300 | 0.22326 | 0.22433 | 0.22482 | 0.21422 |
| Two PDFs in index | 90 | 0.17742 | 0.17751 | 0.17874 | 0.17853 | 0.17781 | 0.18079 | 0.18389 | 0.18093 |
| Two PDFs supplied | 87 | 0.17680 | 0.17701 | 0.17818 | 0.17799 | 0.17698 | 0.18007 | 0.18233 | 0.18034 |
| One supplied | 163 | 0.20073 | 0.20079 | 0.20038 | 0.20022 | 0.19904 | 0.19893 | 0.20628 | 0.20065 |
| None supplied | 124 | 0.21362 | 0.21414 | 0.21339 | 0.21335 | 0.21240 | 0.21522 | 0.21105 | 0.21037 |

**Direct probability comparison.** The first four columns compare the two requests on their own, before and after Platt calibration. The last three add the new calibrated probability to the shooting-adjusted forecast. Learn a constant weight, a network using forecast confidence and disagreement, or a network that also uses the four signals. For DEV each network fits on 712 earlier out-of-season prediction pairs. The last network changed Brier by +0.00298 (-0.00184 to +0.00780) against a constant blend.

| Priced games | Count | Original | New | Original calibrated | New calibrated | Fixed | Network | With signals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN with reports | 363 | 0.24157 | 0.23963 | 0.23169 | 0.23050 | 0.22103 | 0.22248 | 0.22001 |
| All DEV | 1789 | 0.20657 | 0.20667 | 0.20643 | 0.20648 | 0.20641 | 0.20681 | 0.20703 |
| DEV with reports | 374 | 0.21352 | 0.21400 | 0.21288 | 0.21309 | 0.20011 | 0.20202 | 0.20309 |
| Additional | 128 | 0.23304 | 0.22978 | 0.22365 | 0.22118 | 0.21911 | 0.22057 | 0.22119 |
| Two PDFs in index | 90 | 0.20774 | 0.20947 | 0.20087 | 0.20049 | 0.18061 | 0.18105 | 0.18215 |
| Two PDFs supplied | 87 | 0.20720 | 0.20999 | 0.20013 | 0.20040 | 0.18010 | 0.18057 | 0.18230 |

**Did the right side benefit?** Compare the observed difference in each skill with the projected difference from 14 pregame measurements. The projection fits on earlier complete box scores. A hit means the team named by the new column exceeded that projection. Count only nonzero signals, including the game without a price. Of 375 DEV games, 373 had at least one such claim. Earlier TRAIN uses the 2022–23 season. The final column uses the 90 games in the wider index.

| Skill | Earlier TRAIN | DEV | Additional | Two PDFs |
| --- | ---: | ---: | ---: | ---: |
| Shooting efficiency | 78/168 (46.4%) | 84/174 (48.3%) | 28/55 (50.9%) | 17/38 (44.7%) |
| Ball security | 103/207 (49.8%) | 98/210 (46.7%) | 35/78 (44.9%) | 22/48 (45.8%) |
| Offensive rebounding | 61/138 (44.2%) | 64/127 (50.4%) | 19/46 (41.3%) | 17/33 (51.5%) |
| Free throws per attempt | 90/162 (55.6%) | 82/165 (49.7%) | 24/51 (47.1%) | 24/45 (53.3%) |

### Do five drafts change what the writer knows about the matchup?

Compare Brier before and after writing on 374 priced DEV games, holding the numerical forecast fixed. Qwen4 · pregame 0.20644 → 0.20538, Qwen4 · postmortem 0.20627 → 0.20564, Compact · pregame 0.20550 → 0.20575, Compact · postmortem 0.20564 → 0.20661.

Read the internal state immediately before Qwen would answer the same question, first after the scouts and then after each of its five drafts. Take the last state of the input, the average of the two winner prompts with reversed options, and the average and difference of two complementary decimal prompts. Retain the states before any answer token is emitted. This borrows the timing of [question-only probes](https://arxiv.org/abs/2509.10625) and tests a different target, the eventual game outcome.

Use every earlier outcome in the numerical fit. For the text correction, learn from 712 earlier games where each writer had yet to train on that season. Match the number of games before and after writing. Give each game one vote and replace any rejected draft with the pre-writing state. Use ridge regression on four centered and normalized representations, with a penalty of 0.04 times the number of games. A third fit uses only the change in those states. Reassign the target errors within training season and probability band for a placebo.

The last three combinations fit on 542 earlier predictions. Hold out the start of 2021–22 to fit the first readout and train the combination only on subsequent games. Compare a constant weight with a network that sees the two independent probabilities and a second network with extra information about the drafts. It sees completion, consistency and how far Qwen’s states moved. These cues are available after writing, so the corresponding weight is a post-writing test.

| Writer | Priced games | Before | After | Change only | Placebo | Fixed blend | Network | With draft cues | Lineups | Moneyline |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame | 2022–23 363 | 0.21932 | 0.22087 | 0.21914 | 0.22241 | 0.22218 | 0.22096 | 0.22174 | 0.22349 | 0.22132 |
| Qwen4 · pregame | Reports 374 | 0.20644 | 0.20538 | 0.20634 | 0.20623 | 0.20299 | 0.20371 | 0.20292 | 0.20229 | 0.19915 |
| Qwen4 · pregame | Additional 128 | 0.21916 | 0.21759 | 0.21945 | 0.21831 | 0.22073 | 0.22355 | 0.22322 | 0.22482 | 0.21422 |
| Qwen4 · pregame | Two PDFs 90 | 0.18590 | 0.18516 | 0.18781 | 0.18571 | 0.18396 | 0.18313 | 0.18294 | 0.18389 | 0.18093 |
| Qwen4 · postmortem | 2022–23 363 | 0.22002 | 0.22000 | 0.21883 | 0.22111 | 0.22225 | 0.22142 | 0.21986 | 0.22349 | 0.22132 |
| Qwen4 · postmortem | Reports 374 | 0.20627 | 0.20564 | 0.20616 | 0.20625 | 0.20320 | 0.20343 | 0.20310 | 0.20229 | 0.19915 |
| Qwen4 · postmortem | Additional 128 | 0.21916 | 0.21836 | 0.22063 | 0.21770 | 0.22096 | 0.22304 | 0.22176 | 0.22482 | 0.21422 |
| Qwen4 · postmortem | Two PDFs 90 | 0.18597 | 0.18537 | 0.18711 | 0.18533 | 0.18412 | 0.18345 | 0.18348 | 0.18389 | 0.18093 |
| Compact · pregame | 2022–23 363 | 0.22033 | 0.22084 | 0.22008 | 0.22196 | 0.22209 | 0.22224 | 0.22171 | 0.22349 | 0.22132 |
| Compact · pregame | Reports 374 | 0.20550 | 0.20575 | 0.20643 | 0.20589 | 0.20313 | 0.20351 | 0.20431 | 0.20229 | 0.19915 |
| Compact · pregame | Additional 128 | 0.21953 | 0.22190 | 0.22000 | 0.21911 | 0.22297 | 0.22301 | 0.21980 | 0.22482 | 0.21422 |
| Compact · pregame | Two PDFs 90 | 0.18524 | 0.18690 | 0.18522 | 0.18763 | 0.18473 | 0.18444 | 0.18301 | 0.18389 | 0.18093 |
| Compact · postmortem | 2022–23 363 | 0.21932 | 0.21953 | 0.21922 | 0.22256 | 0.22211 | 0.22261 | 0.22051 | 0.22349 | 0.22132 |
| Compact · postmortem | Reports 374 | 0.20564 | 0.20661 | 0.20819 | 0.20523 | 0.20361 | 0.20244 | 0.20284 | 0.20229 | 0.19915 |
| Compact · postmortem | Additional 128 | 0.21927 | 0.22149 | 0.22322 | 0.22115 | 0.22254 | 0.22084 | 0.22579 | 0.22482 | 0.21422 |
| Compact · postmortem | Two PDFs 90 | 0.18517 | 0.18561 | 0.18553 | 0.18857 | 0.18416 | 0.18405 | 0.18381 | 0.18389 | 0.18093 |

- **Qwen4 · pregame.** After minus before was -0.00106 (-0.00277 to +0.00065). Using the internal changes alone to adjust the numerical model gave +0.00079 (-0.00150 to +0.00308) versus the numerical model. Adding cues from the drafts to the network changed Brier by -0.00007 (-0.00370 to +0.00356) versus a constant weight.
- **Qwen4 · pregame, prompts above 2,048 tokens.** A short TRAIN prompt moved 3.76 probability points under different padding. Matching the original 14-question layout reduced the largest gap across the two pilot games to 0.054 points for the postmortem writer. As a check, refit the readout, calibration and combination after excluding all short prompts. On 365 priced games with 693 earlier examples, writing changed the hidden-state forecast by -0.00133 (-0.00273 to +0.00007), the calibrated answer by +0.00208 (-0.00079 to +0.00495) and the learned combination by +0.00317 (-0.00227 to +0.00861).
- **Qwen4 · postmortem.** After minus before was -0.00063 (-0.00233 to +0.00107). Using the internal changes alone to adjust the numerical model gave +0.00061 (-0.00131 to +0.00254) versus the numerical model. Adding cues from the drafts to the network changed Brier by -0.00010 (-0.00333 to +0.00312) versus a constant weight.
- **Qwen4 · postmortem, prompts above 2,048 tokens.** A short TRAIN prompt moved 3.76 probability points under different padding. Matching the original 14-question layout reduced the largest gap across the two pilot games to 0.054 points for the postmortem writer. As a check, refit the readout, calibration and combination after excluding all short prompts. On 365 priced games with 693 earlier examples, writing changed the hidden-state forecast by -0.00091 (-0.00236 to +0.00054), the calibrated answer by +0.00192 (-0.00140 to +0.00524) and the learned combination by +0.00104 (-0.00624 to +0.00831).
- **Compact · pregame.** After minus before was +0.00025 (-0.00307 to +0.00357). Using the internal changes alone to adjust the numerical model gave +0.00088 (-0.00436 to +0.00612) versus the numerical model. Adding cues from the drafts to the network changed Brier by +0.00118 (-0.00263 to +0.00500) versus a constant weight.
- **Compact · postmortem.** After minus before was +0.00096 (-0.00176 to +0.00369). Using the internal changes alone to adjust the numerical model gave +0.00264 (-0.00128 to +0.00656) versus the numerical model. Adding cues from the drafts to the network changed Brier by -0.00077 (-0.00409 to +0.00255) versus a constant weight.
- **Qwen4 teaching effect.** Subtract the pregame writer’s change from the postmortem writer’s change. The extra effect of guidance during writing was +0.00043 (-0.00098 to +0.00184), with +0.00077 on the additional 128 games.
- **Compact Qwen teaching effect.** Subtract the pregame writer’s change from the postmortem writer’s change. The extra effect of guidance during writing was +0.00071 (-0.00182 to +0.00324), with -0.00015 on the additional 128 games.

**Qwen4 and unfinished drafts.** Out of 1,875 DEV drafts per writer, 1,805 guided and 1,846 pregame drafts passed the screen and finished within 520 tokens. Compare the ordinary readout, which can include a partial draft, with two other rules. The first reads only that writer’s finished drafts. The second uses a draft number only if both writers finished it, retaining 3,377 of 3,560 TRAIN pairs and 1,777 of 1,875 DEV pairs. This last check requires both writers. Refit with each rule on the same 712 earlier games and keep one vote per game. When there is no shared draft, use the state before writing. This happened in 2 of 375 DEV games. Score all 374 priced games.

| Writer and forecast | Before | Ordinary | Own finished | Both finished |
| --- | ---: | ---: | ---: | ---: |
| Postmortem | 0.20627 | 0.20564 | 0.20554 | 0.20558 |
| Pregame | 0.20644 | 0.20538 | 0.20529 | 0.20530 |
| Postmortem plus lineups | 0.20307 | 0.20343 | 0.20340 | 0.20333 |
| Pregame plus lineups | 0.20333 | 0.20371 | 0.20375 | 0.20380 |

With its own finished drafts, the guided combination changed Brier by -0.00003 (-0.00079 to +0.00073) versus ordinary and +0.00425 (-0.00452 to +0.01301) versus the moneyline. With both writers required to finish, the guided combination minus the pregame combination was -0.00047 (-0.00195 to +0.00101). On the 128 additional games the respective combinations scored 0.22358 and 0.22347 versus 0.21422 for the market. These are simultaneous 95% intervals within each completion analysis.

**Compact Qwen and unfinished drafts.** Out of 1,875 DEV drafts per writer, 1,593 guided and 1,743 pregame drafts passed the screen and finished within 520 tokens. Compare the ordinary readout, which can include a partial draft, with two other rules. The first reads only that writer’s finished drafts. The second uses a draft number only if both writers finished it, retaining 3,177 of 3,560 TRAIN pairs and 1,493 of 1,875 DEV pairs. This last check requires both writers. Refit with each rule on the same 712 earlier games and keep one vote per game. When there is no shared draft, use the state before writing. This happened in 1 of 375 DEV games. Score all 374 priced games.

| Writer and forecast | Before | Ordinary | Own finished | Both finished |
| --- | ---: | ---: | ---: | ---: |
| Postmortem | 0.20564 | 0.20661 | 0.20593 | 0.20584 |
| Pregame | 0.20550 | 0.20575 | 0.20513 | 0.20509 |
| Postmortem plus lineups | 0.20381 | 0.20244 | 0.20173 | 0.20077 |
| Pregame plus lineups | 0.20318 | 0.20351 | 0.20314 | 0.20253 |

With its own finished drafts, the guided combination changed Brier by -0.00070 (-0.00178 to +0.00037) versus ordinary and +0.00258 (-0.00599 to +0.01116) versus the moneyline. With both writers required to finish, the guided combination minus the pregame combination was -0.00176 (-0.00424 to +0.00072). On the 128 additional games the respective combinations scored 0.22122 and 0.22085 versus 0.21422 for the market. These are simultaneous 95% intervals within each completion analysis.

**Does averaging lose information?** Adapt the [covariance probe](https://arxiv.org/abs/2607.08046) to the differences among five independent drafts of a game. For each prompt type, center the states within the game and compare their covariance matrices by cosine similarity. Average the four resulting similarities. Add this to the mean-state model and apply identical regularization. One control reassigns the covariances within TRAIN season and forecast band. A second adds quadratic terms of the mean instead. The last network starts from the mean and variation together. All rows use 374 priced DEV games.

| Writer | Mean | Variation | Both | Reassigned | Quadratic | Network | Both minus mean and joint 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame | 0.20538 | 0.20546 | 0.20530 | 0.20546 | 0.20546 | 0.20289 | -0.00008 (-0.00067 to +0.00052) |
| Qwen4 · postmortem | 0.20564 | 0.20575 | 0.20583 | 0.20564 | 0.20620 | 0.20337 | +0.00019 (-0.00024 to +0.00061) |
| Compact · pregame | 0.20575 | 0.20684 | 0.20688 | 0.20703 | 0.20611 | 0.20419 | +0.00113 (-0.00209 to +0.00435) |
| Compact · postmortem | 0.20661 | 0.20647 | 0.20721 | 0.20700 | 0.20727 | 0.20338 | +0.00061 (-0.00108 to +0.00229) |

The 95% intervals resample whole dates together and cover the simultaneous comparisons in each analysis. The 128 additional games and 90 games with two PDFs are subsets of the 374.

### Can the writer predict which basketball advantages will materialize?

For each team, measure shooting by effective field goal percentage, ball security by the negative turnover rate, offensive rebounding by the share of available offensive boards and foul pressure by free throw attempts per shot attempt. Subtract the visiting side from the home side. Learn a baseline for these four differences on 13,197 complete TRAIN box scores using the fourteen pregame measurements. Keep all 13,208 outcomes in the win model. Actual scores and box statistics are training targets or evaluation labels.

Read the internal states immediately before the answer, then read those states after drafting five columns. Use the same ridge regression, same 712 out-of-season TRAIN games and same state representations for both. Predict the errors in the four numerical baselines. Translate the predicted changes into points with a linear fit on past games. Divide by the historical standard deviation of the margin errors and move the game card’s probability by that amount on the normal quantile scale. This tests whether a finer training target helps, a question also studied for ratings in [G-Elo](https://arxiv.org/abs/2010.11187).

Compare against shuffling the four errors together within training season and probability band, predicting the margin error directly and predicting the winner. The last two networks use 542 earlier predictions to learn how much to trust the skill forecasts alongside lineups. Each has access to the same confidence and disagreement measures.

The first three numeric columns show mean squared skill error, with each factor scaled by its TRAIN residual standard deviation. The remaining columns are Brier scores. Lower is better in both cases. Counts give all games for the skill check and priced games for Brier. The additional games and the games where both PDFs reached the scouts are subsets of the 375 DEV games.

| Writer | Games | Card skill error | Before | After | Brier before | After | Shuffled | Margin | Winner | Blend before | After | Lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · postmortem | Earlier 365/363 | 0.99251 | 0.99528 | 0.99279 | 0.21922 | 0.21917 | 0.21896 | 0.21934 | 0.22000 | 0.22008 | 0.21928 | 0.22349 | 0.22132 |
| Qwen4 · postmortem | All reports 375/374 | 0.97381 | 0.97750 | 0.97620 | 0.20583 | 0.20521 | 0.20569 | 0.20504 | 0.20564 | 0.20311 | 0.20409 | 0.20229 | 0.19915 |
| Qwen4 · postmortem | Added 129/128 | 0.99468 | 0.99580 | 0.99721 | 0.21930 | 0.21881 | 0.21810 | 0.21867 | 0.21836 | 0.22157 | 0.22504 | 0.22482 | 0.21422 |
| Qwen4 · postmortem | Two PDFs 87/87 | 1.04578 | 1.04345 | 1.04645 | 0.18484 | 0.18425 | 0.18488 | 0.18397 | 0.18423 | 0.18232 | 0.18195 | 0.18233 | 0.18034 |
| Qwen4 · pregame | Earlier 365/363 | 0.99251 | 0.99654 | 0.99517 | 0.21886 | 0.22009 | 0.21969 | 0.22023 | 0.22087 | 0.22110 | 0.22014 | 0.22349 | 0.22132 |
| Qwen4 · pregame | All reports 375/374 | 0.97381 | 0.97852 | 0.97597 | 0.20583 | 0.20586 | 0.20594 | 0.20569 | 0.20538 | 0.20371 | 0.20450 | 0.20229 | 0.19915 |
| Qwen4 · pregame | Added 129/128 | 0.99468 | 0.99703 | 0.99949 | 0.21925 | 0.21928 | 0.21840 | 0.21942 | 0.21759 | 0.22286 | 0.22492 | 0.22482 | 0.21422 |
| Qwen4 · pregame | Two PDFs 87/87 | 1.04578 | 1.04561 | 1.04564 | 0.18471 | 0.18422 | 0.18489 | 0.18405 | 0.18388 | 0.18244 | 0.18111 | 0.18233 | 0.18034 |
| Compact · postmortem | Earlier 365/363 | 0.99251 | 0.99656 | 0.99677 | 0.21967 | 0.22074 | 0.22015 | 0.22052 | 0.21953 | 0.22098 | 0.22095 | 0.22349 | 0.22132 |
| Compact · postmortem | All reports 375/374 | 0.97381 | 0.97658 | 0.97427 | 0.20584 | 0.20645 | 0.20434 | 0.20663 | 0.20661 | 0.20315 | 0.20343 | 0.20229 | 0.19915 |
| Compact · postmortem | Added 129/128 | 0.99468 | 0.99689 | 0.98980 | 0.21904 | 0.22105 | 0.21867 | 0.22118 | 0.22149 | 0.21894 | 0.22083 | 0.22482 | 0.21422 |
| Compact · postmortem | Two PDFs 87/87 | 1.04578 | 1.03388 | 1.03045 | 0.18511 | 0.18541 | 0.18455 | 0.18508 | 0.18448 | 0.18181 | 0.18201 | 0.18233 | 0.18034 |
| Compact · pregame | Earlier 365/363 | 0.99251 | 0.99495 | 1.00080 | 0.22069 | 0.22098 | 0.22059 | 0.22099 | 0.22084 | 0.22208 | 0.22097 | 0.22349 | 0.22132 |
| Compact · pregame | All reports 375/374 | 0.97381 | 0.97873 | 0.98163 | 0.20573 | 0.20712 | 0.20515 | 0.20680 | 0.20575 | 0.20313 | 0.20379 | 0.20229 | 0.19915 |
| Compact · pregame | Added 129/128 | 0.99468 | 0.99694 | 0.99751 | 0.21943 | 0.22290 | 0.21872 | 0.22291 | 0.22190 | 0.22094 | 0.22426 | 0.22482 | 0.21422 |
| Compact · pregame | Two PDFs 87/87 | 1.04578 | 1.03934 | 1.04435 | 0.18573 | 0.18880 | 0.18477 | 0.18816 | 0.18629 | 0.18292 | 0.18189 | 0.18233 | 0.18034 |

Simultaneous 95% intervals resample dates, separately for each model, cohort and type of error.

- **Qwen4.** For the postmortem writer, after minus before was -0.00129 (-0.00700 to +0.00441) on the four skills and -0.00063 (-0.00182 to +0.00057) on Brier. Compared to the card alone the skill difference was +0.00240 (-0.00714 to +0.01194). Subtracting the pregame writer’s before-to-after change gives +0.00125 (-0.00434 to +0.00685) for skills and +0.00019 (-0.00165 to +0.00202) for the combined Brier. With a lineup fallback the postmortem network scored 0.20459 on 1,789 priced games versus 0.20142 for the moneyline.
- **Compact.** For the postmortem writer, after minus before was -0.00231 (-0.00918 to +0.00457) on the four skills and +0.00062 (-0.00125 to +0.00249) on Brier. Compared to the card alone the skill difference was +0.00047 (-0.00842 to +0.00936). Subtracting the pregame writer’s before-to-after change gives -0.00521 (-0.01459 to +0.00418) for skills and -0.00038 (-0.00270 to +0.00193) for the combined Brier. With a lineup fallback the postmortem network scored 0.20446 on 1,789 priced games versus 0.20142 for the moneyline.

### Can the model pick better drafts before tipoff?

Use the Brier reward and within-question centering from [Jeen and Aitchison](https://thinkingmachines.ai/news/training-llms-to-predict-world-events/). Here a separate model scores already generated drafts. The language model stays fixed during this step.

For each of five columns, subtract its squared probability error from that game’s average error. Regress that reward on within-game differences. The answer model sees the two word choices, the two complementary numbers and how far they move from the card and the other forecasts. The writing model uses the state just before asking a question, plus completion, length, repetition, overlap with sources and other wording cues. Fit a third model using both. Use a ridge penalty of 0.04 per game and a softmax temperature of 0.02 on the reward scale. Also score the top choice alone. For a control, shuffle which words belong to which answer within each TRAIN game. A rejected draft carries the pre-writing answer.

Use all 712 earlier out-of-season forecasts to fit the final selector. Use 542 earlier predictions from selectors fitted before each evaluation period for calibration and for training a separate network that weights the raw forecast against lineups. The intervals account jointly for 23 comparisons using 10,000 date resamples per group.

| Writer | Sample | Mean | Median | Answers | Writing | Both | Top choice | Shuffled | Both calibrated | Both with lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame | 2022–23 363 | 0.24410 | 0.24391 | 0.24113 | 0.24395 | 0.24113 | 0.23721 | 0.24125 | 0.23683 | 0.22541 | 0.22132 |
| Qwen4 · pregame | Reports 374 | 0.22369 | 0.22382 | 0.21993 | 0.22367 | 0.21992 | 0.21559 | 0.22002 | 0.22452 | 0.20547 | 0.19915 |
| Qwen4 · pregame | Additional 128 | 0.23644 | 0.23634 | 0.23234 | 0.23626 | 0.23218 | 0.22646 | 0.23239 | 0.22855 | 0.22722 | 0.21422 |
| Qwen4 · pregame | Two PDFs 90 | 0.22339 | 0.22416 | 0.21810 | 0.22328 | 0.21800 | 0.20914 | 0.21814 | 0.21413 | 0.19050 | 0.18093 |
| Qwen4 · postmortem | 2022–23 363 | 0.24434 | 0.24414 | 0.24295 | 0.24454 | 0.24323 | 0.24235 | 0.24288 | 0.23736 | 0.22627 | 0.22132 |
| Qwen4 · postmortem | Reports 374 | 0.22450 | 0.22496 | 0.22242 | 0.22436 | 0.22232 | 0.21879 | 0.22239 | 0.22698 | 0.20549 | 0.19915 |
| Qwen4 · postmortem | Additional 128 | 0.23604 | 0.23703 | 0.23381 | 0.23583 | 0.23366 | 0.22994 | 0.23376 | 0.23040 | 0.22719 | 0.21422 |
| Qwen4 · postmortem | Two PDFs 90 | 0.22643 | 0.22562 | 0.22326 | 0.22617 | 0.22309 | 0.21953 | 0.22319 | 0.21800 | 0.19097 | 0.18093 |
| Compact · pregame | 2022–23 363 | 0.24632 | 0.24626 | 0.24320 | 0.24625 | 0.24309 | 0.23766 | 0.24316 | 0.24305 | 0.22578 | 0.22132 |
| Compact · pregame | Reports 374 | 0.25261 | 0.25277 | 0.24628 | 0.25267 | 0.24638 | 0.24193 | 0.24628 | 0.24753 | 0.20943 | 0.19915 |
| Compact · pregame | Additional 128 | 0.24889 | 0.24770 | 0.24355 | 0.24897 | 0.24365 | 0.24080 | 0.24354 | 0.24523 | 0.22882 | 0.21422 |
| Compact · pregame | Two PDFs 90 | 0.24846 | 0.24774 | 0.23944 | 0.24852 | 0.23961 | 0.23441 | 0.23941 | 0.23570 | 0.19139 | 0.18093 |
| Compact · postmortem | 2022–23 363 | 0.24717 | 0.24761 | 0.24458 | 0.24717 | 0.24455 | 0.23979 | 0.24458 | 0.24328 | 0.22382 | 0.22132 |
| Compact · postmortem | Reports 374 | 0.25024 | 0.25095 | 0.24649 | 0.25028 | 0.24648 | 0.24242 | 0.24647 | 0.24794 | 0.20525 | 0.19915 |
| Compact · postmortem | Additional 128 | 0.24618 | 0.24762 | 0.24288 | 0.24631 | 0.24293 | 0.23924 | 0.24269 | 0.24578 | 0.22509 | 0.21422 |
| Compact · postmortem | Two PDFs 90 | 0.24617 | 0.24790 | 0.24178 | 0.24628 | 0.24182 | 0.23758 | 0.24172 | 0.23662 | 0.18844 | 0.18093 |

- **Qwen4 · pregame.** Using both sets of cues changed Brier by -0.00377 (-0.00614 to -0.00141) versus averaging and by -0.00001 (-0.00028 to +0.00026) versus using only the answers. After learning how to combine with lineups, weighting versus averaging gave -0.00006 (-0.00118 to +0.00106). The selector gave the highest-ranked draft 31.9% of the weight on average.
- **Qwen4 · postmortem.** Using both sets of cues changed Brier by -0.00218 (-0.00367 to -0.00069) versus averaging and by -0.00010 (-0.00025 to +0.00005) versus using only the answers. After learning how to combine with lineups, weighting versus averaging gave -0.00013 (-0.00072 to +0.00047). The selector gave the highest-ranked draft 27.9% of the weight on average.
- **Compact · pregame.** Using both sets of cues changed Brier by -0.00623 (-0.00867 to -0.00380) versus averaging and by +0.00010 (-0.00003 to +0.00023) versus using only the answers. After learning how to combine with lineups, weighting versus averaging gave +0.00296 (-0.00232 to +0.00823). The selector gave the highest-ranked draft 34.3% of the weight on average.
- **Compact · postmortem.** Using both sets of cues changed Brier by -0.00376 (-0.00557 to -0.00194) versus averaging and by -0.00001 (-0.00011 to +0.00009) versus using only the answers. After learning how to combine with lineups, weighting versus averaging gave -0.00323 (-0.00742 to +0.00097). The selector gave the highest-ranked draft 31.5% of the weight on average.

**Can the same numerical card select a useful answer even from the wrong game?** This diagnostic followed inspection of the first compact results. Move all five probabilities, writing features and internal states together to a different matchup while leaving that matchup’s card in place. Recompute the trained selector’s scores, including the distance to the new card. Also try the simple rule of choosing the closest probability. The shuffled scores are the exact average loss over donor games, first over all games in the sample and then within the same season and PDF count. The last column counts how often 1,000 matched shuffles did as well as the original. Small counts favor having the correct drafts. Rows with 363 and 374 games refer to earlier TRAIN and DEV respectively.

| Writer | N | Selection | Correct drafts | Any game | Matched shuffle | As good or better |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Qwen4 · pregame | 363 | Top choice | 0.23721 | 0.25301 | 0.25339 | 0 |
| Qwen4 · pregame | 363 | Closest to card | 0.23306 | 0.25003 | 0.25027 | 0 |
| Qwen4 · pregame | 363 | Both | 0.24113 | 0.25728 | 0.25743 | 2 |
| Qwen4 · pregame | 374 | Top choice | 0.21559 | 0.25675 | 0.25566 | 0 |
| Qwen4 · pregame | 374 | Closest to card | 0.21601 | 0.25657 | 0.25553 | 0 |
| Qwen4 · pregame | 374 | Both | 0.21992 | 0.26244 | 0.26130 | 0 |
| Qwen4 · postmortem | 363 | Top choice | 0.24235 | 0.25646 | 0.25657 | 4 |
| Qwen4 · postmortem | 363 | Closest to card | 0.23531 | 0.25050 | 0.25075 | 4 |
| Qwen4 · postmortem | 363 | Both | 0.24323 | 0.25957 | 0.25971 | 3 |
| Qwen4 · postmortem | 374 | Top choice | 0.21879 | 0.25682 | 0.25589 | 0 |
| Qwen4 · postmortem | 374 | Closest to card | 0.21726 | 0.25629 | 0.25540 | 0 |
| Qwen4 · postmortem | 374 | Both | 0.22232 | 0.26342 | 0.26241 | 0 |
| Compact · pregame | 363 | Top choice | 0.23766 | 0.23878 | 0.23851 | 324 |
| Compact · pregame | 363 | Closest to card | 0.23722 | 0.23783 | 0.23757 | 459 |
| Compact · pregame | 363 | Both | 0.24309 | 0.24317 | 0.24305 | 557 |
| Compact · pregame | 374 | Top choice | 0.24193 | 0.23998 | 0.24026 | 842 |
| Compact · pregame | 374 | Closest to card | 0.24205 | 0.23990 | 0.24021 | 874 |
| Compact · pregame | 374 | Both | 0.24638 | 0.24434 | 0.24460 | 872 |
| Compact · postmortem | 363 | Top choice | 0.23979 | 0.23951 | 0.23945 | 609 |
| Compact · postmortem | 363 | Closest to card | 0.23770 | 0.23809 | 0.23801 | 458 |
| Compact · postmortem | 363 | Both | 0.24455 | 0.24398 | 0.24397 | 678 |
| Compact · postmortem | 374 | Top choice | 0.24242 | 0.24097 | 0.24134 | 751 |
| Compact · postmortem | 374 | Closest to card | 0.24230 | 0.24083 | 0.24116 | 768 |
| Compact · postmortem | 374 | Both | 0.24648 | 0.24536 | 0.24566 | 707 |

### What does the writer add to the scouts’ basketball judgments?

Test whether Qwen identifies something the scouts and the numerical card missed. Read each of the five drafts for its direction on shooting, ball security, offensive rebounding and foul pressure. Use each game once.

Predict each of the four draft judgments from the 14 measurements and all three scouts’ readings. Subtract the predictable part. Learn the same residual for observed skill gaps in TRAIN. Group dates into five parts within the prior training games so each game gets predictions from a regression that did not fit on its date. Refit on all earlier games before moving to a new season. These fits use 459 earlier out-of-season draft sets for the 646-game writers and 712 for the 1,072-game writers.

Start from shooting-adjusted lineups with the three scout corrections. Compare a common weight, a separate weight for each skill, and a small network that can vary the weight with the drafts’ strength, agreement and coverage. Convert its correction to points using 13,197 earlier complete box scores. The placebo network learns from skill errors reassigned within the same season and lineup forecast band. All adjustments use the same half shrinkage. Keep the scout forecast when a game has no usable draft.

| Writer and TRAIN triples | Priced games | Scouts | Common | By skill | Network | Placebo | Lineups | Moneyline |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | Earlier 363 | 0.22185 | 0.22192 | 0.22207 | 0.22182 | 0.22153 | 0.22349 | 0.22132 |
| Qwen4 · pregame · 1,072 | All 374 | 0.19929 | 0.19913 | 0.19899 | 0.19765 | 0.19947 | 0.20229 | 0.19915 |
| Qwen4 · pregame · 1,072 | Added 128 | 0.22264 | 0.22215 | 0.22185 | 0.21843 | 0.22315 | 0.22482 | 0.21422 |
| Qwen4 · pregame · 1,072 | Two PDFs 90 | 0.17722 | 0.17710 | 0.17696 | 0.17714 | 0.17794 | 0.18389 | 0.18093 |
| Qwen4 · postmortem · 1,072 | Earlier 363 | 0.22185 | 0.22197 | 0.22207 | 0.22198 | 0.22328 | 0.22349 | 0.22132 |
| Qwen4 · postmortem · 1,072 | All 374 | 0.19929 | 0.19844 | 0.19850 | 0.19774 | 0.19905 | 0.20229 | 0.19915 |
| Qwen4 · postmortem · 1,072 | Added 128 | 0.22264 | 0.22180 | 0.22190 | 0.22085 | 0.22226 | 0.22482 | 0.21422 |
| Qwen4 · postmortem · 1,072 | Two PDFs 90 | 0.17722 | 0.17608 | 0.17627 | 0.17485 | 0.17609 | 0.18389 | 0.18093 |
| Qwen4 · postmortem · 646 | Earlier 245 | 0.21502 | 0.21556 | 0.21930 | 0.21803 | 0.21729 | 0.21477 | 0.21454 |
| Qwen4 · postmortem · 646 | All 374 | 0.19941 | 0.19937 | 0.19977 | 0.20057 | 0.20104 | 0.20229 | 0.19915 |
| Qwen4 · postmortem · 646 | Added 128 | 0.22292 | 0.22237 | 0.22192 | 0.22119 | 0.22348 | 0.22482 | 0.21422 |
| Qwen4 · postmortem · 646 | Two PDFs 90 | 0.17735 | 0.17686 | 0.17649 | 0.17691 | 0.17706 | 0.18389 | 0.18093 |
| Compact · pregame · 1,072 | Earlier 363 | 0.22185 | 0.22185 | 0.22184 | 0.22343 | 0.22130 | 0.22349 | 0.22132 |
| Compact · pregame · 1,072 | All 374 | 0.19929 | 0.19930 | 0.19919 | 0.19953 | 0.19924 | 0.20229 | 0.19915 |
| Compact · pregame · 1,072 | Added 128 | 0.22264 | 0.22263 | 0.22238 | 0.22174 | 0.22237 | 0.22482 | 0.21422 |
| Compact · pregame · 1,072 | Two PDFs 90 | 0.17722 | 0.17710 | 0.17690 | 0.17647 | 0.17650 | 0.18389 | 0.18093 |
| Compact · pregame · 646 | Earlier 245 | 0.21502 | 0.21400 | 0.21431 | 0.21446 | 0.21521 | 0.21477 | 0.21454 |
| Compact · pregame · 646 | All 374 | 0.19941 | 0.19941 | 0.19999 | 0.20212 | 0.20114 | 0.20229 | 0.19915 |
| Compact · pregame · 646 | Added 128 | 0.22292 | 0.22292 | 0.22378 | 0.22493 | 0.22583 | 0.22482 | 0.21422 |
| Compact · pregame · 646 | Two PDFs 90 | 0.17735 | 0.17735 | 0.17758 | 0.17939 | 0.17921 | 0.18389 | 0.18093 |
| Compact · postmortem · 1,072 | Earlier 363 | 0.22185 | 0.22203 | 0.22370 | 0.22417 | 0.22213 | 0.22349 | 0.22132 |
| Compact · postmortem · 1,072 | All 374 | 0.19929 | 0.19930 | 0.19987 | 0.20129 | 0.19975 | 0.20229 | 0.19915 |
| Compact · postmortem · 1,072 | Added 128 | 0.22264 | 0.22264 | 0.22290 | 0.22362 | 0.22323 | 0.22482 | 0.21422 |
| Compact · postmortem · 1,072 | Two PDFs 90 | 0.17722 | 0.17723 | 0.17882 | 0.18027 | 0.17811 | 0.18389 | 0.18093 |
| Compact · postmortem · 646 | Earlier 245 | 0.21502 | 0.21415 | 0.21320 | 0.21382 | 0.21421 | 0.21477 | 0.21454 |
| Compact · postmortem · 646 | All 374 | 0.19941 | 0.19951 | 0.19994 | 0.20013 | 0.19991 | 0.20229 | 0.19915 |
| Compact · postmortem · 646 | Added 128 | 0.22292 | 0.22119 | 0.22172 | 0.21923 | 0.22156 | 0.22482 | 0.21422 |
| Compact · postmortem · 646 | Two PDFs 90 | 0.17735 | 0.17710 | 0.17923 | 0.17969 | 0.17765 | 0.18389 | 0.18093 |

The earlier row covers 2022–23. Evaluate the four skill projections against all 375 later box scores only after forecasting. Use the 374 games with moneylines for Brier and compare the network’s contribution to its own scout baseline. Lower is better. Resample game dates for simultaneous 95% intervals within each comparison.

- **Qwen4 · pregame · 1,072.** Network minus scouts gave -0.00041 in average standardized squared error on the four skills (-0.00546 to +0.00464). Brier changed by -0.00164 (-0.00410 to +0.00082).
- **Qwen4 · postmortem · 1,072.** Network minus scouts gave +0.00138 in average standardized squared error on the four skills (-0.00637 to +0.00913). Brier changed by -0.00155 (-0.00457 to +0.00146).
- **Qwen4 · postmortem · 646.** Network minus scouts gave +0.00634 in average standardized squared error on the four skills (-0.00466 to +0.01733). Brier changed by +0.00116 (-0.00333 to +0.00565).
- **Compact · pregame · 1,072.** Network minus scouts gave +0.00539 in average standardized squared error on the four skills (-0.00191 to +0.01269). Brier changed by +0.00023 (-0.00180 to +0.00227).
- **Compact · pregame · 646.** Network minus scouts gave +0.00423 in average standardized squared error on the four skills (-0.00275 to +0.01120). Brier changed by +0.00271 (-0.00128 to +0.00669).
- **Compact · postmortem · 1,072.** Network minus scouts gave -0.00083 in average standardized squared error on the four skills (-0.00622 to +0.00456). Brier changed by +0.00200 (-0.00041 to +0.00440).
- **Compact · postmortem · 646.** Network minus scouts gave +0.00296 in average standardized squared error on the four skills (-0.00629 to +0.01222). Brier changed by +0.00072 (-0.00245 to +0.00389).
- **Qwen4 · postmortem · 1,072 compared with pregame.** The teacher change moved the network’s contribution by +0.00009 (-0.00413 to +0.00431) across all 374 games and +0.00243 on the additional 128.
- **Qwen4 · postmortem · 1,072 compared with 646.** On the 352 games with unchanged reports, increasing the training set changed the network’s contribution by -0.00284 (-0.00844 to +0.00277).
- **Compact · pregame · 1,072 compared with 646.** On the 352 games with unchanged reports, increasing the training set changed the network’s contribution by -0.00300 (-0.00804 to +0.00204).
- **Compact · postmortem · 1,072 compared with pregame.** The teacher change moved the network’s contribution by +0.00176 (-0.00163 to +0.00516) across all 374 games and +0.00188 on the additional 128.
- **Compact · postmortem · 1,072 compared with 646.** On the 352 games with unchanged reports, increasing the training set changed the network’s contribution by +0.00092 (-0.00281 to +0.00464).
- **Compact · postmortem · 646 compared with pregame.** The teacher change moved the network’s contribution by -0.00199 (-0.00741 to +0.00344) across all 374 games and -0.00570 on the additional 128.

### Can the draft advantage survive new games and changes in coverage?

Read the four basketball advantages in each of five Qwen4 drafts, then adjust the three scouts’ forecast. On 374 priced DEV games, the scouts scored 0.19929, the pregame-trained writer 0.19765 and the postmortem-trained writer 0.19774. The moneyline scored 0.19915. For the pregame writer, the simultaneous 95% interval on the difference from the moneyline is -0.01182 to +0.00882. Changing to postmortem training moved Brier by +0.00009 [-0.00457, +0.00475]. Combining four writers using an earlier-season network gave 0.19807. On 128 additional priced games, the pregame writer scored 0.21843 against 0.21422. With lineups on uncovered games its full-slate result is 0.20325 against 0.20142. The historical comparisons support further study. The data do not establish a market edge.

Removing games involving either Indiana or Memphis erased the apparent advantage of pregame Qwen4. Matched reassignments did as well in 828 of 10,000 trials. The postmortem checks below use the other writer.

To test whether the words fit a particular game, swap each set of five drafts as a unit. Match on season, number of PDFs delivered to the scouts, and quartile of the price-free lineup forecast. Recompute how the donor’s claims fit the recipient’s stats and scouts. Draw 10,000 within-group permutations, keeping the one unpriced game in the assignment pool. A low count means few reassignments did as well. This check followed a search across models on DEV.

| Student and teacher | Brier | As good in 10,000 shuffles | Beat market in 96 refits | Led after 30 team exclusions | Team omitted in fitting | Mean of refits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame | 0.19765 | 828 | 88 | 28 | 0.19829 | 0.19807 |
| Qwen4 · postmortem | 0.19774 | 370 | 92 | 28 | 0.19741 | 0.19766 |
| Compact · pregame | 0.19953 | 6,491 | 23 | 7 | 0.19916 | 0.19938 |
| Compact · postmortem | 0.20129 | 9,939 | 0 | 1 | 0.20053 | 0.20056 |

Refit only the small correction network and its regressions on dates sampled with replacement within each of the two earlier seasons. All Qwen weights, lineup predictions and scout forecasts stay fixed. Each refit faces the same 374 priced games. The 96 comparisons are a sensitivity check. They do not supply 96 independent seasons.

The team exclusions remove one club at a time from scoring. Qwen4 with postmortem guidance kept its lead over the scouts in 30 of 30 exclusions. It lost its lead over the market when removing MEM, MIL. Without Cleveland the difference was -0.00301. The next column removes each team from fitting the correction instead. For each game average the two forecasts that omitted its home or away team. Earlier language model fits can still have seen those teams.

**Source quality.** Earlier games are from 2022–23. The additional games are part of DEV. “At least one” pools the one- and two-PDF rows. Count only documents actually supplied to the scouts. Keep the same lineup, three reports and five Qwen4 drafts within a game. Give the small network two PDF indicators and the log word count of the shorter team source.

| Sample | PDFs | Games | Lineups | Add scouts | Add drafts | Learn from coverage | Moneyline |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier | None | 110 | 0.26251 | 0.24952 | 0.24878 | 0.24951 | 0.25511 |
| Earlier | One | 183 | 0.21771 | 0.21844 | 0.21838 | 0.21879 | 0.21444 |
| Earlier | Two | 70 | 0.17727 | 0.18728 | 0.18929 | 0.18903 | 0.18621 |
| Earlier | At least one | 253 | 0.20652 | 0.20982 | 0.21033 | 0.21055 | 0.20663 |
| DEV | None | 124 | 0.21105 | 0.21366 | 0.21499 | 0.21530 | 0.21037 |
| DEV | One | 163 | 0.20628 | 0.20048 | 0.19721 | 0.19705 | 0.20065 |
| DEV | Two | 87 | 0.18233 | 0.17659 | 0.17414 | 0.17238 | 0.18034 |
| DEV | At least one | 250 | 0.19794 | 0.19217 | 0.18918 | 0.18847 | 0.19358 |
| Additional DEV | None | 34 | 0.24128 | 0.24063 | 0.24737 | 0.24908 | 0.23626 |
| Additional DEV | One | 61 | 0.21220 | 0.21156 | 0.20475 | 0.20591 | 0.19550 |
| Additional DEV | Two | 33 | 0.23117 | 0.22460 | 0.22331 | 0.22214 | 0.22612 |
| Additional DEV | At least one | 94 | 0.21886 | 0.21614 | 0.21126 | 0.21161 | 0.20625 |

Measured against the same scouts, the change from adding Qwen4 drafts was -0.00431 different when at least one PDF was available compared with none. A simultaneous 95% interval across the writers runs from -0.01182 to +0.00882. In the earlier season the contrast was +0.00124. These are different games. The same-game text removal experiment below addresses a separate question.

| Student and teacher | Priced sample | Games | Original | Learn PDFs | Also learn length | Shuffled fields | No PDF → scouts | No PDF → lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame | 2022–23 | 363 | 0.22182 | 0.22244 | 0.22228 | 0.22183 | 0.22106 | 0.22500 | 0.22132 |
| Qwen4 · pregame | All reports | 374 | 0.19765 | 0.19787 | 0.19797 | 0.19815 | 0.19825 | 0.19739 | 0.19915 |
| Qwen4 · pregame | Additional | 128 | 0.21843 | 0.21805 | 0.21770 | 0.21989 | 0.22034 | 0.22052 | 0.21422 |
| Qwen4 · pregame | All priced | 1,789 | 0.20325 | 0.20329 | 0.20332 | 0.20335 | 0.20337 | 0.20319 | 0.20142 |
| Qwen4 · postmortem | 2022–23 | 363 | 0.22198 | 0.22265 | 0.22236 | 0.22269 | 0.22220 | 0.22614 | 0.22132 |
| Qwen4 · postmortem | All reports | 374 | 0.19774 | 0.19740 | 0.19736 | 0.19777 | 0.19730 | 0.19643 | 0.19915 |
| Qwen4 · postmortem | Additional | 128 | 0.22085 | 0.22055 | 0.22156 | 0.22000 | 0.21906 | 0.21924 | 0.21422 |
| Qwen4 · postmortem | All priced | 1,789 | 0.20327 | 0.20320 | 0.20319 | 0.20327 | 0.20317 | 0.20299 | 0.20142 |
| Compact · pregame | 2022–23 | 363 | 0.22343 | 0.22222 | 0.22168 | 0.22095 | 0.22229 | 0.22623 | 0.22132 |
| Compact · pregame | All reports | 374 | 0.19953 | 0.19933 | 0.19967 | 0.19933 | 0.19901 | 0.19814 | 0.19915 |
| Compact · pregame | Additional | 128 | 0.22174 | 0.22198 | 0.22222 | 0.22111 | 0.22117 | 0.22134 | 0.21422 |
| Compact · pregame | All priced | 1,789 | 0.20364 | 0.20360 | 0.20367 | 0.20360 | 0.20353 | 0.20335 | 0.20142 |
| Compact · postmortem | 2022–23 | 363 | 0.22417 | 0.22400 | 0.22328 | 0.22481 | 0.22306 | 0.22700 | 0.22132 |
| Compact · postmortem | All reports | 374 | 0.20129 | 0.20032 | 0.20023 | 0.20097 | 0.20026 | 0.19940 | 0.19915 |
| Compact · postmortem | Additional | 128 | 0.22362 | 0.22323 | 0.22327 | 0.22311 | 0.22345 | 0.22363 | 0.21422 |
| Compact · postmortem | All priced | 1,789 | 0.20401 | 0.20381 | 0.20379 | 0.20394 | 0.20379 | 0.20361 | 0.20142 |

The shuffled condition permutes source fields within each earlier season during fitting. Every method uses the lineup model outside the report set. An augmented Qwen4 postmortem gate moved Brier by -0.00037 against the original (-0.00201 to +0.00126). Requiring a PDF before using any text gave 0.19643 against 0.19915 for the moneyline (-0.00272, -0.01361 to +0.00818). It scored 0.22614 against 0.22198 for the ordinary rule on earlier games. The fixed rules were suggested by DEV. Report them as exploratory.



### What if a draft contains information from the future?

**Check the sources separately.** Replay the scout calendar and screen 7,960 document appearances in 3,774 packets for 3,731 games. That includes 43 earlier packet versions replaced after OCR or source review, plus the 614 one-PDF and 1,670 matchup packets. No packet matched the explicit price and postgame screens. A broader filter flagged 1,077 documents from the original and replacement sets. All 15,127 matches were negative numbers, predominantly season suffixes left after masking. The one three-digit match appeared in a sentence about a previous season. The audit did not use outcomes to select pregame sources.

**Check the generated words.** For the original experiment, replay each scout prompt from the local receipts and compare the ordered paragraph hashes with the reader inputs. Check the writer’s fitting cutoff and adapter hash for every game. Compare 4,341 scout reports, 2,144 TRAIN columns and 10,826 accepted Qwen4 drafts with their own games’ completed score pairs, in either order. Of 17,311 texts, 691 contained a score-like pair and none matched its game’s result in the formats checked. Also screen for the final season record, postseason results, awards and later transfers. The broad patterns flag past events and ordinary basketball language too.

Four TRAIN drafts used a year beyond the end of their season. Four TRAIN scout reports, one TRAIN column and eight Qwen4 drafts, three on DEV, contained point-favorite, underdog or spread language. This wording was absent from the verified packets. It does not establish that the generated number was a market quote. Historical pretraining could still let a model recognize a game without reproducing a score.

**Sensitivity check.** Remove only the affected drafts, leave the scouts and writer weights fixed and refit the four-skill reader on earlier TRAIN seasons. The narrow rule uses later years and price-like phrases. The broad rule includes every review flag, including metaphorical uses of betting language. The control removes the same number of drafts as the broad rule by taking the next accepted draft in the same game, wrapping at the end. All four methods use the same 374 priced DEV games.

| Writer training | Original | Narrow | Broad | Control | Narrow removed, TRAIN / DEV | Broad removed, TRAIN / DEV |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pregame | .197650 | .197637 | .197637 | .197845 | 3 / 2 | 15 / 8 |
| Postmortem | .197738 | .197532 | .197594 | .197502 | 6 / 1 | 20 / 6 |

Narrow removal changed Brier by −.000013 [−.000213, +.000188] for pregame training and −.000206 [−.000794, +.000382] for postmortem training. These intervals cover all six comparisons jointly across 10,000 resamples of game dates. The exercise tests the effect of excluding drafts at the reading stage. It leaves the earlier training columns and scout prose unchanged. No prices or outcomes enter the removal rule.

### What if the scouts had not received the PDFs?

For 255 earlier and 251 DEV games remove only the screened PDF prose. Keep the preview, other documents, availability data, anonymous game statistics, prompts and model fixed. Replay the original receipts. Ask Claude to regenerate exactly the team roles losing notes and the matchup role. Reuse every unaffected report. The 1,169 planned replacements took 1,199 responses including any reissues. These are independent generations, so the changes include sampling noise.

**Primary contrast.** On the same 250 priced DEV games, supplying the PDFs changed the four-skill forecast’s Brier by -0.00022 [-0.00072, +0.00027]. Negative values favor supplying PDFs. The direct twelve-weight forecast changed by -0.00127 [-0.00463, +0.00209]. Each interval simultaneously covers the comparisons in that group using 10,000 date resamples.

The middle two treatments restore only the team readings or only the matchup reading. The four-skill mapping, source order and baseline are held fixed. Shift is the average absolute probability movement in percentage points. Keep existing forecasts outside these games and use lineups when no report exists.

| Priced games | n | Without | Teams only | Matchup only | All | Direct without | Direct with | Lineups | Market | Shift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier | 253 | 0.20981 | 0.20975 | 0.20988 | 0.20982 | 0.20982 | 0.20923 | 0.20652 | 0.20663 | 0.24 |
| DEV with PDFs | 250 | 0.19239 | 0.19232 | 0.19221 | 0.19217 | 0.19263 | 0.19136 | 0.19794 | 0.19358 | 0.19 |
| One document | 163 | 0.20067 | 0.20057 | 0.20059 | 0.20048 | 0.20215 | 0.19904 | 0.20628 | 0.20065 | 0.18 |
| Two documents | 87 | 0.17688 | 0.17687 | 0.17651 | 0.17659 | 0.17481 | 0.17698 | 0.18233 | 0.18034 | 0.22 |
| Additional with PDFs | 94 | 0.21613 | 0.21641 | 0.21581 | 0.21614 | 0.21697 | 0.21732 | 0.21886 | 0.20625 | 0.21 |
| All priced with reports | 374 | 0.19944 | 0.19939 | 0.19932 | 0.19929 | 0.19919 | 0.19834 | 0.20229 | 0.19915 | 0.13 |
| All priced | 1789 | 0.20362 | 0.20361 | 0.20360 | 0.20359 | 0.20357 | 0.20339 | 0.20422 | 0.20142 | 0.03 |


#### Does the PDF help after the writer reads the scouts?

Regenerate five Qwen4 drafts from the reports with the PDF removed. Keep the adapter, decoder seed, batch order and prior-season reader fits frozen. Each row evaluates a different way to use the two sets of reports for the same games. “Scouts only” keeps the PDF-informed scout correction but supplies replacement reports to the writer. “Drafts only” does the opposite. Qwen4 sees the PDF through the reports. Its direct forecast is taken before the drafts.

| Training | Priced games | n | No PDF | Scouts only | Drafts only | Both | Direct without | Direct with | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pregame | 2022–23 with PDFs | 253 | .21350 | .21520 | .21088 | .20869 | .21615 | .21699 | .20663 |
| Pregame | DEV with PDFs | 250 | .19173 | .19100 | .19149 | .19061 | .20209 | .20241 | .19358 |
| Pregame | Two PDFs | 87 | .17446 | .17315 | .17698 | .17648 | .18757 | .18601 | .18034 |
| Pregame | Additional with PDFs | 94 | .21265 | .21263 | .21497 | .21300 | .21618 | .21562 | .20625 |
| Pregame | All with reports | 374 | .19840 | .19791 | .19824 | .19765 | .20737 | .20758 | .19915 |
| Pregame | All priced | 1,789 | .20340 | .20330 | .20337 | .20325 | .20528 | .20532 | .20142 |
| Postmortem | 2022–23 with PDFs | 253 | .20872 | .20844 | .20957 | .21033 | .21652 | .21724 | .20663 |
| Postmortem | DEV with PDFs | 250 | .19258 | .19284 | .19117 | .18918 | .20168 | .20271 | .19358 |
| Postmortem | Two PDFs | 87 | .17609 | .17677 | .17625 | .17414 | .18723 | .18719 | .18034 |
| Postmortem | Additional with PDFs | 94 | .21651 | .21570 | .21216 | .21126 | .21629 | .21636 | .20625 |
| Postmortem | All with reports | 374 | .20001 | .20018 | .19906 | .19774 | .20696 | .20765 | .19915 |
| Postmortem | All priced | 1,789 | .20374 | .20378 | .20354 | .20327 | .20519 | .20534 | .20142 |

**Postmortem training.** Supplying the PDFs to both stages moved win probabilities by 2.23 percentage points on average in absolute terms. Brier changed by −.00340 [−.00881, +.00201] on the 250 priced DEV games, compared with +.00161 [−.00364, +.00687] a season earlier. Removing each team in turn from evaluation kept the sign of each result. The direct forecast before drafting changed by +.00104 [−.00154, +.00362] on DEV. Compared with scouts alone, the added effect of PDFs after writing was −.00318 [−.00863, +.00227]. These intervals cover 14 comparisons within each group over 10,000 resamples of game dates. The experiment leaves the contribution of PDFs uncertain.

For the 506 affected games, 2,522 original drafts and 2,525 replacements were usable. Regenerating the 164 unaffected games needed for the same batches reproduced all 815 usable neighboring drafts exactly. These games tested the decoding procedure and do not count toward the 506.

**Pregame training.** On the 250 priced DEV games, the PDF moved probabilities by 1.55 percentage points on average in absolute terms. Brier changed by −.00112 [−.00474, +.00250] overall and −.00481 [−.01294, +.00333] a season earlier. Removing each team in turn preserved both signs. The direct forecast before drafting changed by +.00032 [−.00286, +.00351] on DEV. Compared with scouts alone, the added effect of PDFs after writing was −.00090 [−.00458, +.00278]. The same 14 comparisons apply. Of the affected drafts, 2,523 original and 2,528 replacement drafts were usable. All 818 usable drafts on the 164 unchanged batch partners reproduced exactly.

**Did training change the value of the PDF?** The two writers moved the forecast in the same direction 60.4% of the time on the 250 priced games. The postmortem writer’s Brier change minus the pregame writer’s change was −.00228 [−.00776, +.00320] on DEV and +.00642 [−.00202, +.01486] in 2022–23. For the pregame writer, the 163 games with one PDF moved from .20095 to .19816, while the 87 with two PDFs moved from .17446 to .17648. This second family covers five comparisons per group. The estimates leave open whether postmortem training helps the writer use the PDF.

**Wording sensitivity.** The same screen covered 6,571 scout reports and usable drafts after PDF removal. No detected pair of scores matched the final score. Three earlier drafts mentioned later years. One DEV scout and two DEV drafts used numerical favorite or underdog language. The supplied pregame packets contained no such phrases. Omit a game from both arms if either version of its scouts or drafts mentioned a later year or triggered the price screen beyond the word “betting” alone. This removed five priced games per period. On the remaining 245 DEV games, the changes were −.00112 for the pregame writer and −.00349 for the postmortem writer. These checks cannot rule out pretraining familiarity.

### Can the same readers work on additional games with a single team PDF?

**Plan fixed before generating the new scout reports.** Take every game outside the 1,447 original scout sets with exactly one screened team PDF in the wider index in 2022–23 or DEV. This adds 267 earlier games and 347 DEV games, including 346 with prices. The home team supplied the PDF in 179 of the 347. The agents also have 597 separate previews across the 614 games and any screened second document. The scouts see anonymous pregame data only. Missing team notes carry no excerpts. Omit official availability claims where the feed is absent.

Freeze both readers on their original reports. For the primary comparison, measure Brier on the 346 new priced DEV games for four scout skill adjustments versus their own shooting-adjusted lineup baseline. The second reader uses twelve nonnegative coefficients. Also report ordinary lineups and the moneyline, the earlier 267, the side supplying the PDF, the union with the original group and the full slate. Compare with the same game's price only. These outcomes have been used in prior model development. The experiment tests new evidence on historical games.

**Writer checks fixed before scoring the new games.** Compare each writer to the same scouts, then compare the two writers directly. Reassign each scout and draft adjustment together among games from the same season, with the same PDF publisher side and the same lineup forecast band (boundaries .35, .50 and .65). Repeat 10,000 times. Separately reassign only the draft adjustment, keeping the scout correction on its own game. Compare all writers again after excluding games with later years or explicit price language in any of the new reports or columns. Keep the forecast and the original reader fits fixed in these checks.

The packet digest is `75048e5bf19cf8e946763c693df5fb7426e27a195941352c6c44beb6a97cd869`. The ordered scout prompt digest is `3925546c4894cb2a8053cca6b6422031a5ec0a89715c763d04d20c8cff73d2e7`.

#### What did the additional scouts change?

**The scout correction did not improve the new group.** On 346 priced games across 180 dates, the four skill adjustments moved the forecast by 0.16 percentage points in absolute value on average. Brier changed by +0.000080 (simultaneous 95% interval −0.000236 to +0.000396). The adjustment added +0.000030 with the home PDF and +0.000132 with the away PDF. The larger difference came before the text. Correcting for shooting moved ordinary lineups from .190455 to .193133 on these games. In the original 374 it had improved Brier from .202290 to .199436.

| Games | n | Lineups | Shooting | Add four skills | Use 12 weights instead | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 additions | 267 | .204221 | .209093 | .209055 | .208847 | .200032 |
| DEV additions | 346 | .190455 | .193133 | .193213 | .195567 | .184583 |
| Home team supplied PDF | 179 | .177863 | .180004 | .180034 | .182225 | .176081 |
| Away team supplied PDF | 167 | .203951 | .207206 | .207339 | .209867 | .193696 |
| Original DEV | 374 | .202290 | .199436 | .199291 | .198339 | .199149 |
| All three-scout DEV | 720 | .196603 | .196407 | .196370 | .197007 | .192149 |
| Full priced DEV | 1,789 | .204218 | .204140 | .204125 | .204381 | .201416 |

The home and away rows split the 346 new priced DEV games. Subgroups use the same games and prices for every method. Outside the 720 priced three-report games, all methods except the moneyline use plain lineups. With scouts restricted to the original 374, the full-schedule score was .203591. On all 347 new games including the unpriced one, the change from adding scouts was +0.000082. On all 722 with reports it was −0.000037.

The twelve-weight correction moved probabilities by 1.32 percentage points on average. Its change from shooting was +0.002433 (−0.000075 to +0.004941). Against the price it lost by +0.010984 (+0.001228 to +0.020739). The four-skill method lost by +0.008630 (−0.000831 to +0.018091). These are ten simultaneous contrasts per priced group using 10,000 game-date resamples.

**Coverage and checks.** Of the 347 newly scouted DEV games, four gained documents since December 22. Most gains in scout coverage came from applying the method to existing material. The 614 sets used 1,877 subscription responses including 35 retries. The wording screen found no match to a final score in any of the 1,842 selected reports. One earlier report contained a numeric description of a favorite. The scouts received no market prices. An independent calculation from the skill readings reproduced the Brier scores within $10^{-12}$.

#### Does the writer help on the new games?

We froze the four-skill scout reader trained on 1,072 earlier sets and the draft reader trained on 712 earlier sets. The new writers use the same reports and accept no postgame material at prediction time. Across 347 new DEV games, 1,733 of 1,735 pregame drafts and 1,731 of 1,735 postmortem-trained drafts passed the screen. We verified the report, model, draft and state hashes and reproduced the saved forecasts on the original games.

| Games | n | Lineups | Shooting | Add scouts | Pregame drafts | Postmortem-trained drafts | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| New 2022–23 | 267 | .204221 | .209093 | .209055 | .209918 | .208257 | .200032 |
| Original DEV | 374 | .202290 | .199436 | .199291 | .197650 | .197738 | .199149 |
| New DEV | 346 | .190455 | .193133 | .193213 | .192806 | .196064 | .184583 |
| Both groups | 720 | .196603 | .196407 | .196370 | .195322 | .196934 | .192149 |
| All priced DEV | 1,789 | .204218 | .204140 | .204125 | .203703 | .204351 | .201416 |

On the 346 new games with prices, the pregame writer changed Brier by −.000407 versus the scouts (−.002852 to +.002037). The postmortem-trained writer changed it by +.002851 (−.001166 to +.006869). Pregame minus postmortem was −.003258 (−.007574 to +.001058). On all 347, including the missing price, the two writers scored .192350 and .195565 respectively. With lineups outside the 720 priced games with reports, the pregame writer finished .000515 below lineups and .002287 above the price. Intervals cover ten paired differences per priced group using 10,000 date resamples. The comparison includes games used in development.

Reassigning the entire text correction within 16 season, publisher-side and lineup groups did at least as well in 2,896 of 10,000 draws for the pregame writer and 9,377 for the postmortem-trained writer. Reassigning only the draft adjustment did as well in 2,700 and 9,341 draws. These checks give little evidence that the text corrections were specific enough to the individual game.

**Earlier games and wording.** The 267 earlier additions favored the postmortem-trained writer by .001661 (−.002705 to +.006028), the opposite ordering to the new DEV games. On DEV, omitting each team in turn gave pregame minus postmortem changes from −.004608 to −.002330. The corresponding gap in average squared error for the four skill readings, using each writer against the scouts on all 347, was −.000811 for pregame and +.000211 for postmortem. Both intervals spanned zero.

The audit verified all 1,842 scouts and 6,130 usable drafts. No detected score pair matched the result. One earlier scout and three drafts used numerical favorite language. Two earlier drafts mentioned a later season. Dropping the four affected 2022–23 games and both affected DEV games left the earlier ordering unchanged. In the remaining 344 priced DEV games, pregame scored .193130 and postmortem .196372 (difference −.003242, −.007514 to +.001030).

**Why did the result change?** The pregame writer’s Brier change relative to lineups was .006991 worse on the additional games than on the original games. Of this, .005533 came from the change in the shooting adjustment, .000225 from adding the scouts and .001234 from the drafts, allowing for rounding. The difference for the whole change has a simultaneous interval of −.002944 to +.016927 over seven comparisons. The reported components describe this sample. They do not establish why the two groups differed.

#### Does writing improve the independent forecast on new games?

Apply the [same state readers](#do-five-drafts-change-what-the-writer-knows-about-the-matchup) before and after five Qwen4 drafts. The state reader was fitted on 712 earlier cases and the combination with lineups on 542 earlier forecasts. The direct probability head, state reader and four skill corrections are separate routes to a win probability. The network uses only the two forecasts to weight the lineup and state predictions. Keep lineups alone where the three reports are missing.

| Games | n | Lineups | Direct | Before | After | Fixed blend after | Network before | Network after | Skill reader | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pregame, new DEV | 346 | .190455 | .197150 | .196171 | .196726 | .192748 | .193531 | .191796 | .192806 | .184583 |
| Postmortem, new DEV | 346 | .190455 | .197072 | .196290 | .196078 | .192558 | .193687 | .191911 | .196064 | .184583 |
| Pregame, all triples | 720 | .196603 | .202570 | .201506 | .201221 | .198068 | .198622 | .197986 | .195322 | .192149 |
| Postmortem, all triples | 720 | .196603 | .202566 | .201474 | .201045 | .198088 | .198563 | .197893 | .196934 | .192149 |
| Pregame, full DEV | 1,789 | .204218 | .206620 | .206192 | .206077 | .204808 | .205031 | .204775 | .203703 | .201416 |
| Postmortem, full DEV | 1,789 | .204218 | .206618 | .206179 | .206006 | .204816 | .205007 | .204738 | .204351 | .201416 |

On the new 346 games the pregame state forecast changed by +.000555 after writing (−.001232 to +.002341) and the postmortem-trained state forecast by −.000212 (−.002011 to +.001588). The networks gave larger reductions of .001735 and .001776 after writing. Both still scored worse than lineups on these games. Across the combined 720, letting the weight vary by game changed Brier relative to a fixed mix by −.000082 for pregame and −.000195 for postmortem. All these intervals include zero across eleven comparisons per group and writer.

### Does learning from additional TRAIN reports change the forecast?

**Adding 267 earlier games did not help the writers.** This secondary comparison was fixed before scoring. Increase the scout reader’s training set from 1,072 to 1,339 and the draft readers’ out-of-season training sets from 712 to 979. Keep all texts, text encoders, writer weights and basketball inputs unchanged. The table gives Brier on the same games, with lineups wherever there is no triple.

| Games | n | Scouts | Refit scouts | Pregame | Update scouts | Update drafts | Update both | Postmortem | Postmortem, update both |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original DEV | 374 | .199291 | .199125 | .197650 | .197476 | .197879 | .197714 | .197738 | .197846 |
| New DEV | 346 | .193213 | .193344 | .192806 | .192934 | .193624 | .193760 | .196064 | .196457 |
| All triples | 720 | .196370 | .196347 | .195322 | .195293 | .195834 | .195814 | .196934 | .197178 |
| Priced DEV | 1,789 | .204125 | .204115 | .203703 | .203691 | .203909 | .203901 | .204351 | .204450 |
| All DEV | 1,794 | .204052 | .204043 | .203640 | .203629 | .203843 | .203835 | .204289 | .204385 |

On 720 priced games with all three reports, refitting both stages moved the pregame forecast by 0.70 percentage points in absolute value on average. Brier changed by +.000492 (−.000494 to +.001477). Updating only the scout reader gave −.000029 and updating only the draft reader gave +.000512. Log loss went from .572397 to .573488 with both updated. For the postmortem-trained writer, adjusting both changed Brier by +.000245 (−.000398 to +.000888). On all 1,789 prices the pregame change was +.000198 (−.000195 to +.000591). Intervals cover seven comparisons within each group using paired dates.

**Single matchup scout.** Increasing this reader’s training sample from 1,072 to 1,937 moved probabilities on the other 1,069 priced games by just 0.009 percentage points in absolute value on average. The Brier change was −.0000004 (−.0000065 to +.0000056). On all 1,789 priced games, refitting both the pregame writer’s readers and the matchup reader changed the full coverage rule from .205816 to .206014 (+.000198, −.000158 to +.000553). Log loss rose from .597429 to .597869.

**Sensitivity to possible recall.** After the [score match](#can-one-matchup-scout-cover-every-game), we dropped a new game if any of its accepted reports or drafts contained a score-like number pair, a year beyond the season or explicit price language. The rule ignores the outcome. It can drop benign language. We kept the original sample and writer adapters fixed. This check applies to the newly added material only.

The screen removed 76 of the 267 earlier one-PDF games and 48 of the 598 earlier matchup games. That left 1,263 three-scout, 903 draft and 1,813 matchup training examples. Of 234 flagged DEV games, 233 had prices. On the 1,182 new priced games left, adding the new text to the same shooting forecast with the original fits changed Brier by −.000123 (−.000733 to +.000488). Refitting on the screened additions changed that result by +.000098 (−.000206 to +.000402). On the 243 new priced games with three reports, the pregame writer still scored below the postmortem-trained one by .003322 (difference −.008683 to +.002039). Intervals cover five comparisons per group.

The original 2022–23 forecasts serve as a control. Withhold every fourth report from the 347 available in 2021–22, then restore all 87. Restoring the reports reproduced both writers’ saved probabilities on all 365 games to within $10^{-10}$. Reading only the matchup paragraphs from five earlier triples reproduced their four skill readings within $2\times 10^{-9}$ across 33 paragraphs.

### What did the expanded pregame archive add?

The final [PR 17](https://github.com/TommySini/nba-deep-learning-forecasting/pull/17) source tables match the corrected archive used for these experiments. PR 17 also covers games outside the published TRAIN and DEV split, including 2026–27. We left those games out. Relative to the December 22 snapshot at 18:34 UTC, 2,663 TRAIN games and 22 DEV games gained at least one document. A game could already have another source. TRAIN gained 1,489 shared previews and 1,324 team publications. DEV gained 10 shared previews and 12 team publications.

Use only the final screened text in both conditions. For earlier coverage, keep a document only when the December 22 manifest had a source for the same game and role (shared, home or away). A separate control also requires matching text hashes. These conditions isolate the availability of documents without reintroducing superseded editions.

Use separate BGE features for the shared preview and the average of available team publications. For each channel combine the change when the team labels switch with the difference between the teams’ mention vectors. A team article that filled in for a missing preview appears in the team channel only. Fit ridge regression with no intercept to the outcome minus the earlier-season lineup forecast. The first season uses 0.55 as the historical prior. Keep lineups if both channels are empty. Choose one penalty from 4, 32, 256 and 2,048 on 4,599 out-of-season TRAIN games from 2018–19 through 2021–22. The selected penalty of 256 applies to every condition.

| Priced games | n | Earlier coverage | Expand only at prediction | Expand only in training | Expand both | Exact text matches | Lineups | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 | 1,228 | 0.22119 | 0.22126 | 0.22123 | 0.22128 | 0.22122 | 0.22120 | 0.21737 |
| DEV | 1,789 | 0.20471 | 0.20474 | 0.20466 | 0.20470 | 0.20485 | 0.20422 | 0.20142 |
| Original DEV reports | 374 | 0.20256 | 0.20257 | 0.20248 | 0.20250 | 0.20235 | 0.20229 | 0.19915 |
| Other DEV | 1,415 | 0.20527 | 0.20531 | 0.20524 | 0.20528 | 0.20551 | 0.20473 | 0.20202 |

Expanding both stages moved DEV Brier by −0.000009 (simultaneous 95% interval −0.000263 to +0.000246). Expanding training alone moved it by −0.000043, and expanding only at prediction by +0.000034. The intervals use 10,000 resamples of game dates and cover 11 contrasts per group. Using only shared previews scored 0.20445. Using only team publications also scored 0.20445. Keep lineups as the reference. This comparison measures direct encoding, leaving open whether a scout can extract more useful information.

#### What happens on the games that actually gained a document?

Only 22 DEV games gained a source at prediction time. The eight seasons from 2015–16 to 2022–23 offer a larger historical comparison. Of 9,519 TRAIN games, 1,849 gained at least one document, including 1,846 with a price. Fit on prior seasons only. For each season choose the common ridge penalty with the lowest pooled Brier among earlier out-of-season forecasts using full coverage, starting in 2013–14. This selected 2,048 in all eight seasons. The separate four-season tuning window above chose 256.

| Priced TRAIN games | n | Earlier coverage | New inputs only | New training only | Both | Lineups | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gained a source | 1,846 | .214340 | .214171 | .214386 | .214205 | .214537 | .206931 |
| First source | 94 | .230381 | .230987 | .230381 | .231064 | .230381 | .223569 |
| Already had a source | 1,752 | .213480 | .213269 | .213528 | .213301 | .213687 | .206039 |
| Added shared preview only | 833 | .212673 | .212236 | .212729 | .212237 | .212788 | .203914 |
| Added team material only | 939 | .216288 | .216210 | .216323 | .216240 | .216571 | .209754 |
| Added both kinds | 74 | .208405 | .210094 | .208458 | .210549 | .208404 | .205088 |
| Full schedule | 9,501 | .214791 | .214759 | .214810 | .214775 | .214899 | .208173 |

**Prediction-time change.** On the 1,846 games, adding the new material to the earlier fit moved probabilities by 0.41 percentage points in absolute value on average. Brier changed by −0.000169 (simultaneous 95% interval −0.000497 to +0.000159). It improved in five of eight seasons. Omitting each season in turn gave changes between −0.000220 and −0.000087. Omitting each team gave −0.000245 to −0.000116. These checks hold the forecasts fixed. Including all 1,849 games changed Brier by −0.000160. The 7,655 priced games without a new input retained identical probabilities.

**Training change.** Expanding only training moved Brier by +0.000046 (−0.000024 to +0.000116) on affected games. Adding the documents at prediction time under this expanded fit changed it by −0.000181 (−0.000543 to +0.000181). The combined change was −0.000135 (−0.000504 to +0.000233). Intervals use 10,000 date resamples over six contrasts in each priced group. The input change looks more useful than expanding training alone. Neither effect is clear enough to change the baseline.

### Do team publications help predict who plays?

Use the [PR 17 archive](https://github.com/TommySini/nba-deep-learning-forecasting/pull/17) to add reporting from each side to the existing shared previews. Of 13,846 screened team documents in TRAIN and DEV, 49 had only an anonymized OCR reading for this analysis. Use the remaining 13,797 across 10,493 games. Match a full name only to a player known from earlier dates and still associated with that team in its last 22 recorded rotations. Recheck the cutoff, source hash and masked passage. Keep counts and indicators for absence, doubt, return, health, role and form. This gave 85,815 player-games with a team mention. Require a complete final player box when fitting or evaluating player labels. The win comparison includes games with incomplete boxes.

Start from the existing player forecast based on recent minutes, individual performance and pregame status when matched. Fit a logistic adjustment with the original log odds as an offset. Include mention counts and interactions with the initial probability and whether the status report could be matched to the rotation. Fit shared cues first, then hold them fixed while adding team cues. Use a penalty of 12.5 times the squared coefficients at each stage. Each fit uses earlier TRAIN seasons starting with 2015–16. The control keeps exposure fixed and rotates the team cues among named teammates at prediction time.

| Appearance Brier | Player-games | History | Shared | Team | Shared + team counts | Both | Rotated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 | 10,581 | .05003 | .05053 | .05122 | .05069 | .05160 | .05318 |
| DEV | 12,041 | .05430 | .05432 | .05394 | .05434 | .05407 | .05597 |
| DEV, matched status | 10,605 | .04711 | .04757 | .04749 | .04759 | .04796 | .04890 |
| DEV, unmatched status | 1,436 | .10744 | .10416 | .10151 | .10421 | .09914 | .10817 |
| DEV, absent from shared preview | 7,548 | .06073 | .06073 | .06097 | .06074 | .06077 | .06261 |

On DEV, adding team cues changed appearance Brier by −.000255 [−.001179, +.000668] versus shared cues and −.001901 [−.003270, −.000533] versus rotating them. Mean absolute error in minutes moved from 4.595 to 4.593. Without a matched status report the Brier change was −.005016 [−.010143, +.000112]. The change on that same subgroup a season earlier was +.000227. The intervals resample dates 10,000 times, covering 14 player comparisons simultaneously within each group.

**Win forecasts.** Multiply the change in appearance probability by projected minutes if active, capped at 40. Weight the change by prior game score per 36 minutes above nine. Convert the home minus away difference to a shift in the lineup forecast on the normal scale using 13.3 points per standard deviation. For the last three model columns, use the pregame Qwen4 forecast on games with original scout reports and lineups elsewhere.

| Priced games | n | Lineups | Shared | Both | Both if unmatched | Qwen4 | Qwen4 + shared if unmatched | Qwen4 + both if unmatched | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 | 1,228 | .221197 | .221946 | .221402 | .221062 | .220705 | .220685 | .220562 | .217366 |
| DEV | 1,789 | .204218 | .204346 | .204562 | .203938 | .203248 | .203062 | .202985 | .201416 |
| Original reports | 374 | .202290 | .202102 | .200735 | .200619 | .197650 | .197592 | .196058 | .199149 |
| Other DEV | 1,415 | .204728 | .204939 | .205573 | .204816 | .204728 | .204507 | .204816 | .202015 |

Using both sources without restrictions changed DEV win Brier by +.000215 [−.000752, +.001183] versus shared cues and +.000343 [−.001011, +.001698] versus lineups. These intervals jointly cover eight comparisons.

**Exploratory follow-up after inspecting DEV.** Only update a side when its official status could not be matched. Apply the same probability shift on the normal scale after the writer. Of 249 priced games affected, 52 had original reports. These 52 account for the entire gain. The remaining 197 moved the result slightly in the other direction. The full change from Qwen4 was −.000263 [−.001055, +.000529]. Compared with using shared previews alone under that rule, the change was −.000077 [−.000794, +.000641]. Each follow-up family has four comparisons. The largest single change was 19.2 percentage points. Keep the original forecast as the reference.

**Unmatched status on the one-PDF expansion.** We fixed this check before reading new writer scores. Only change the projection on a side where the original status join failed. Preserve the pregame writer’s other corrections. The “Recover status” column instead recomputes the underlying lineups with all newly linked league reports, including additional labels on previously covered sides. Use lineups wherever the writer has no triple.

| Games | n | Lineups | Writer | Shared cues | Both cues | Recover status | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| New 2022–23 | 267 | .204221 | .209918 | .209786 | .209230 | .209939 | .200032 |
| New DEV | 346 | .190455 | .192806 | .192454 | .191818 | .192522 | .184583 |
| Original DEV | 374 | .202290 | .197650 | .197592 | .196058 | .197419 | .199149 |
| Both DEV groups | 720 | .196603 | .195322 | .195123 | .194020 | .195065 | .192149 |
| All priced DEV | 1,789 | .204218 | .203703 | .203521 | .203428 | .203444 | .201416 |

There were 42 games with an unmatched side among the 346 additions. Using shared and team publications moved Brier by −.000988 versus the writer (−.003194 to +.001217) and −.000637 versus shared cues (−.001739 to +.000466). Recomputing lineups with recovered status changed the writer by −.000284 (−.001569 to +.001001). Among all 720 with three scouts the news adjustment gave −.001302 (−.002588 to −.000016), compared with −.000274 (−.001066 to +.000518) on all 1,789 priced games. These intervals cover four comparisons within each group. The combined 720 include games that informed the choice to use news in gaps.

**Which gaps remain after restoring official status?** This check followed the combined result. Of 94 games with three scouts and an unmatched side, 84 had a league report we could recover. Those 84 accounted for −.001070 of the −.001302 change across the 720, or 82% of the observed reduction. In the additional group 37 of 42 were recoverable. On all 1,789 games an eligible report existed for 212 of 249 unmatched games.

After recomputing lineups with official information, applying news only on the 37 remaining games changed full-schedule Brier from .203444 to .203386 (−.000058, −.000394 to +.000278). This rule changed the writer with lineup fallback by −.000317 (−.000954 to +.000321). On the 720 with three reports the original news change of −.001302 had a wider interval of −.002950 to +.000346 when we covered all 30 comparisons across the five overlapping groups together. The narrow within-group result does not hold up to this broader comparison.

#### Can earlier rotations recover unused official injury reports?

There was an eligible league report in 212 of the 249 priced DEV games with at least one unmatched rotation. The older join requires three earlier games that season per side and complete boxes in at least 80% of each side’s last ten games or available history. A new season or missing boxes can disable the join for both sides.

Use each team’s 22 most recent complete boxes, including the previous season, and require a unique name match to players last seen playing for that team. Keep the original model for covered sides. This procedure recovered all 12,607 previously linked status labels on the eligible 2022–23 and DEV games and reproduced all 101,767 original appearance probabilities exactly. On the 422 previously uncovered sides of the 212 priced games it linked 926 of 1,259 listed absences, doubtful and questionable statuses. Player names serve only to link records.

| Brier on affected cases | n | Original | Report present, labels hidden | Labels shifted to teammates | Shared and team news | Direct match |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Appearance, 2022–23 | 1,311 | .11594 | .12383 | .15955 | .11598 | .10505 |
| Appearance, DEV | 6,775 | .11999 | .12536 | .17525 | .11807 | .09206 |
| Appearance, linked DEV players | 800 | .25473 | .31692 | .32778 | .23232 | .04749 |
| Win, 2022–23 priced | 38 | .210531 | .209796 | .214968 | .211108 | .232199 |
| Win, DEV priced | 212 | .193803 | .200773 | .215526 | .191953 | .193548 |

**Appearance.** The 6,775 observations come from 194 DEV games with complete final boxes. With direct matching, Brier changed by −.02793 [−.03371, −.02216]. Wrong-player controls kept the team’s missing workload fixed. Intervals jointly cover four comparisons within each group.

**Wins.** Translate the appearance changes into expected minutes, then points above replacement. The DEV win probabilities moved by 7.36 percentage points on average and up to 39.05 points in absolute terms. The Brier change was −.000255 [−.015908, +.015398] versus lineups and +.001594 [−.013345, +.016534] versus news on the same 212 games. A season earlier the change versus lineups was +.021668 over just nine dates. On all 1,789 priced games, direct matching moved lineups from .204218 to .204188 and the original pregame writer with lineup fallback from .203248 to .203192. Win intervals jointly cover ten comparisons per group. Keep the original win forecast.

#### Can recovered status improve the lineup model?

Feed the status labels into the minutes model and recompute each projected lineup. Reuse the five models, epochs and seeds selected on earlier TRAIN games. Keep the historical strength updates fixed, including their fallback when earlier boxes were incomplete. The unaltered replay reproduced every 2022–23 and DEV probability exactly. Each intervention also reproduced every forecast outside its target games.

On the same 6,775 DEV player-games, mean absolute error fell from 5.19 to 4.34 minutes. The change was −0.85 minutes [−1.02, −0.68]. In 2022–23, error fell from 5.64 to 5.03. Separately, the longer history recovered 513 more labels on sides already covered in DEV. For 8,094 player-games on those sides, error fell from 3.53 to 3.44 minutes. These are projected minutes before normalizing the team total.

| Priced games | n | Lineups | Shift labels | Fill gaps | All new labels | Original writer | Writer with all new labels | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Unmatched, 2022–23 | 38 | .210531 | .210703 | .212759 | .212759 | .210322 | .212083 | .216550 |
| Unmatched, DEV | 212 | .193803 | .194447 | .191903 | .191903 | .193372 | .191381 | .186539 |
| Additional labels, DEV | 338 | .213145 | .213145 | .213145 | .212990 | .213670 | .213499 | .211893 |
| All 2022–23 | 1,228 | .221197 | .221202 | .221265 | .221243 | .220705 | .220735 | .217366 |
| All DEV | 1,789 | .204218 | .204295 | .203993 | .203964 | .203248 | .202980 | .201416 |
| Original reports, DEV | 374 | .202290 | .201749 | .202049 | .202125 | .197650 | .197419 | .199149 |
| Other DEV | 1,415 | .204728 | .204968 | .204507 | .204450 | .204728 | .204450 | .202015 |

**Interpretation.** Shifting labels assigns statuses to the next teammate on unmatched sides. Filling gaps correctly moved win probabilities on the 212 games by an average of 1.55 percentage points in absolute terms. Brier changed by −.001899 [−.005697, +.001898] against the original lineup and −.001644 [−.015160, +.011871] against the direct points adjustment. On 38 earlier games the change against lineups was +.002229. The 338 other DEV games with additional labels had no overlap with the 212.

For the writer comparison, keep the original pregame writing and shooting adjustments on the normal scale and replace only the lineup prediction. Use the corresponding lineup on games without original reports. Across all 1,789 priced games the change was −.000268 [−.000740, +.000203]. Intervals jointly cover twelve win comparisons per group. The evidence for better minutes is stronger than the evidence for better win forecasts. Keep the original references in the new one-PDF comparison and show this full lineup replacement as a sensitivity check.

### Can one matchup scout cover every game?

We reused the matchup role from the 375 original DEV triples and the 347 new triples with one team PDF. For the remaining 1,072 games, the scout received the same anonymous card and available screened material. Of those games, 497 had only a shared preview, 573 had a preview and team material, and two had team material alone. None had a usable full team PDF. We fixed the matchup reader before generation, using 707 prior TRAIN games for 2022–23 and 1,072 prior TRAIN games for DEV.

**All DEV games now have a matchup reading.** On the 1,069 newly covered games with prices the scout moved the shooting forecast by an average of 0.069 percentage points in absolute value. The change in Brier was −.000027 (simultaneous 95% interval −.000105 to +.000052). Compared with reading the article directly it was −.000039 (−.000119 to +.000041). Intervals cover five contrasts per group using 10,000 date resamples. Reassigning judgments among the 1,072 games within the same season, availability of team material and lineup probability band did at least as well in 2,288 of 10,000 draws.

| Games | n | Lineups | Shooting | Read article | Matchup scout | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| New 2022–23 readings | 598 | .227385 | .227325 | .227329 | .227336 | .222706 |
| New DEV readings | 1,069 | .209348 | .212911 | .212923 | .212884 | .207658 |
| Shared preview only | 494 | .214371 | .220050 | .220048 | .220064 | .213859 |
| Team material | 575 | .205032 | .206777 | .206801 | .206715 | .202330 |
| Original triples | 374 | .202290 | .199436 | .199413 | .199463 | .199149 |
| New one-PDF triples | 346 | .190455 | .193133 | .193149 | .193153 | .184583 |
| All priced DEV | 1,789 | .204218 | .206269 | .206274 | .206262 | .201416 |

**Possible recall.** Of 1,072 new DEV reports, 127 contained a possible score. One game, Boston vs Brooklyn on November 8, 2024, had an exact match in either order. The scout described 108–104 as a hypothetical score. Neither number appeared in the verified prompt. Reassigning final scores within the same 16 groups produced at least one match in 572 of 10,000 draws (mean count 0.059). This retrospective check cannot distinguish chance from recall.

After finding the match, we removed all 134 paragraphs with score-like number pairs from the four skill readings, using only the wording. This changed 59 forecasts. Brier rose by .000005 (−.000007 to +.000017) to .212889. The matched game’s home probability changed by .029 percentage points. Dropping the game entirely left the scout change at −.000027. Dropping all 127 reports with pairs left 942 priced games and a change of −.000009 (−.000076 to +.000058). Two reports also described a seven-point favorite or underdog and one invoked a later year. Dropping those three games and the match gave −.000030. Historical results remain exploratory.

**Earlier check.** The fixed hash order produced all 1,072 DEV and 598 earlier readings. The 1,703 saved responses include 33 retries. On the 598 priced games from 2022–23 the change versus shooting was +.000011 (−.000076 to +.000098). In 6,119 of 10,000 reassignments the score was at least as good. The earlier wording check found no exact score match. Two texts used numerical favorite or underdog language and one mentioned a later year.

The packet digest is `8af30817955e17e3452f4531cb32ae7a9649b69f8a2410caed1f25053becbaf2`. The ordered matchup prompt digest is `71f324f735c4ba7ae1b9c263ce30584f4d77e305f3650255e5558228e7d7338d`.

### How does the expanded forecast perform on the full schedule?

**Primary comparison.** Keep the original 374 priced writer forecasts. On the other 1,415, add the pregame writer on 346 games and the matchup scout on 1,069 to the same shooting-adjusted baseline. We fixed this rule before scoring the new reports. The resulting change from .208075 to .207974 was −.000100 (simultaneous 95% date interval −.000697 to +.000497, week interval −.000594 to +.000393). Log loss moved from .603143 to .602878. Omitting each team in turn gave changes between −.000187 and −.000024. All differences use unrounded forecasts.

| Games | n | Lineups | Original + lineups | Expanded + lineups | Original + shooting | Expanded + matchup | Also recover status | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All priced 2022–23 | 1,228 | .221197 | .220705 | .221943 | .221735 | .221919 | .221960 | .217366 |
| Original DEV reports | 374 | .202290 | .197650 | .197650 | .197650 | .197650 | .197419 | .199149 |
| Outside original reports | 1,415 | .204728 | .204728 | .205303 | .208075 | .207974 | .207705 | .202015 |
| 2023–24 | 1,194 | .202469 | .201228 | .202369 | .204905 | .204849 | .204488 | .198875 |
| 2024–25 through Jan 15 | 595 | .207729 | .207302 | .206380 | .207883 | .207757 | .207694 | .206516 |
| All priced DEV | 1,789 | .204218 | .203248 | .203703 | .205895 | .205816 | .205554 | .201416 |

“Original” uses the pregame writer on the first 374 priced DEV games and “expanded” uses it on all 720 with three scouts. The second term specifies what happens elsewhere. “Matchup” includes the shooting adjustment. The last model also updates the underlying lineups with newly matched official injuries. The 2023–24 and 2024–25 rows partition DEV by season.

In 2022–23 there were 363 original priced games and 865 outside that group. On the 865 the same text addition changed Brier by +.000262 (−.000865 to +.001389). All 1,228 priced games that year together gave +.000185 (−.000614 to +.000983) versus keeping shooting alone outside the original reports.

**Cost of wider coverage.** Relative to the original writer with lineup fallback, the expanded rule lost .002568 (−.000268 to +.005403). Extending the three-report writer accounted for .000455 of that change. Switching the other 1,069 games from lineups to shooting plus a matchup scout accounted for .002113. Recomputing the lineups with recovered official status changed the expanded result by −.000262 (−.000720 to +.000196).

On all 1,789 prices, the expanded rule trailed the moneyline by .004400. The date interval was +.000184 to +.008616 and the week interval was −.000306 to +.009105. Both used 10,000 resamples, covering nine comparisons jointly per group. There were 237 dates and 38 weeks. Full-schedule log loss was .597429 versus .591225 for the original writer with lineup fallback, .593121 for lineups and .587658 for the market. Including the five games without prices gave Brier .205796 for the expanded rule, .203187 for the original writer with lineup fallback and .204135 for lineups.

**Separating shooting and text.** After scoring the one-PDF scouts we specified a diagnostic. Keep the text correction fixed on the normal quantile scale and remove shooting. On all priced games that gave .203776. With shooting alone the score was .206269. Averaging each component’s change with and without the other, shooting contributed +.002045 (−.000771 to +.004861) and text −.000447 (−.001060 to +.000166). Together these give the .001598 loss relative to lineups. On the 1,415 games outside the original group, text on plain lineups changed Brier by only −.000096 (−.000625 to +.000432). These intervals cover seven diagnostic contrasts separately.

#### Did the new readings simply move forecasts toward the market?

For the shooting forecast $b$, prediction after text $a$, cutoff moneyline probability $p$ and result $y$, the change in Brier is $(a-p)^2-(b-p)^2 + 2(a-b)(p-y)$. The first term measures the change in squared distance to the price. The second measures whether the correction moved toward the result relative to the price. Use prices only for scoring. The intervals cover three contrasts within each row.

| Priced games | Moved closer | Change in squared distance | Second term | Change in Brier |
| --- | ---: | ---: | ---: | ---: |
| Original 374 | 158 | +.000548 [+.000103, +.000993] | −.002334 [−.004540, −.000128] | −.001786 |
| New 1,415 | 694 | +.000094 [+.000008, +.000179] | −.000194 [−.000679, +.000291] | −.000100 |
| All 1,789 | 852 | +.000189 [+.000070, +.000307] | −.000641 [−.001233, −.000049] | −.000453 |

The new text moved forecasts slightly farther from the price on average. Its alignment with unexpected outcomes was much weaker outside the original games. The estimates do not establish a trading advantage.

**Prospective precision.** With the same coverage and variation in paired losses, a 1,230-game season would have about 80% power to detect a .000605 change from adding the new text across the full schedule using date clusters (.000516 using weeks). For the entire expanded rule versus lineups the corresponding date estimate is .004018, versus the moneyline .005394. These are single-comparison planning estimates at a two-sided 5% level, using the observed cluster variance scaled by game count. A future season may differ.

#### Can the earlier season tell us how much weight to give the text?

**No clear improvement over plain lineups.** After seeing the DEV cost of the shooting adjustment we fit one set of nonnegative weights summing to one. Minimize Brier across the 1,230 games of 2022–23, including games without a price. Fit only on earlier months for each month of that season, starting from lineups in October. Freeze the weights for DEV. The final mix gave 28.3% to lineups, 41.4% to shooting alone, 30.4% to the text correction on lineups and zero to the full adjustment, subject to rounding.

| Games | n | Lineups | Shooting | Text only | Full adjustment | Fitted blend | Recovered lineup | Blend with recovery | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 by month | 1,228 | .221197 | .221763 | .221390 | .221919 | .221747 | .221243 | .221798 | .217366 |
| Priced DEV | 1,789 | .204218 | .206269 | .203776 | .205816 | .204153 | .203964 | .203894 | .201416 |
| With three scouts | 720 | .196603 | .196407 | .195529 | .195322 | .195408 | .196356 | .195156 | .192149 |
| Matchup only | 1,069 | .209348 | .212911 | .209331 | .212884 | .210043 | .209088 | .209779 | .207658 |
| Outside original reports | 1,415 | .204728 | .208075 | .204631 | .207974 | .205277 | .204450 | .205000 | .202015 |

The DEV blend changed Brier by −.000065 versus lineups (−.001311 to +.001180) and −.001663 versus always taking both corrections (−.003464 to +.000139). Its log loss was .593191 versus .593121 for lineups. Including the five unpriced games, its Brier was .204095. Moving the same correction to the lineup with recovered official status changed Brier by −.000070 versus that improved lineup (−.001315 to +.001175). Intervals cover nine paired comparisons per priced group.

The fitted weights were sensitive to the earlier dates. In 2,000 resamples of those 164 dates the total weight on options using text was zero in 622 fits and one in 308. The central 95% of the corresponding shooting weights ranged from zero to .869. The paired DEV intervals condition on one fit and do not capture this instability.

### How much of the gain comes from the text?

Separate the pregame Qwen4 forecast into the original lineup prediction and three adjustments on the normal quantile scale. These account for shooting variation in earlier games, what Claude’s scouts say about four skills, and what five drafts add beyond the scouts. Keep each adjustment fixed when omitting the others. The drafts still depend on reading the three scouts.

Take the average change in Brier from including each adjustment across all six possible orders, an application of [additive importance measures](https://arxiv.org/abs/2004.00668) to three fixed prediction changes. On the 374 priced DEV games the shooting adjustment contributed **-0.00287 [-0.00939, +0.00364]**, the direct scout correction **-0.00013 [-0.00044, +0.00017]** and the incremental draft reading **-0.00163 [-0.00416, +0.00089]**. These contributions sum to the complete change for each game. They do not measure causal effects of removing source material.

| Games | n | Lineups | Shooting | Scouts | Scouts + drafts | Shooting + scouts | All three | Half | Fixed weights | Network | Shuffled | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original 2022–23 | 363 | .22349 | .22192 | .22337 | .22347 | .22185 | .22182 | .22170 | .22234 | .22289 | .22214 | .22132 |
| New 2022–23 | 267 | .20422 | .20909 | .20418 | .20509 | .20906 | .20992 | .20621 | .20646 | .20533 | .20559 | .20003 |
| Original DEV | 374 | .20229 | .19944 | .20218 | .20054 | .19929 | .19765 | .19925 | .19887 | .19833 | .19931 | .19915 |
| Additional within original | 128 | .22482 | .22295 | .22452 | .22075 | .22264 | .21843 | .22103 | .22077 | .22030 | .21994 | .21422 |
| New DEV | 346 | .19045 | .19313 | .19055 | .19011 | .19321 | .19281 | .19061 | .19110 | .19164 | .18975 | .18458 |
| Both DEV groups | 720 | .19660 | .19641 | .19659 | .19553 | .19637 | .19532 | .19510 | .19513 | .19512 | .19472 | .19215 |
| All priced DEV | 1,789 | .20422 | .20414 | .20421 | .20379 | .20412 | .20370 | .20361 | .20363 | .20362 | .20346 | .20142 |

On the original 374 games, starting from unmodified lineups, using both text updates changed Brier by -0.00175 [-0.00425, +0.00075]. The draft update on its own changed the scouts’ score by -0.00164 [-0.00413, +0.00086]. Intervals are simultaneous across 17 contrasts per group using 10,000 date resamples. The additional 128 games are a subset of the original 374.

Learn three weights between zero and one using 365 earlier out-of-season forecasts. The five-unit network sees lineup confidence, correction sizes and agreement. Retain half of each change before 40 earlier cases, then refit monthly during TRAIN. Freeze after 2022–23. Average three seeds. The shuffled comparison reassigns only training cues. The average DEV weights in the original cohort were 0.50 for shooting, 0.52 for scouts and 0.40 for drafts. The full row above uses lineups outside the 720.

The network retained the same 365 fitting cases and parameters on the one-PDF expansion. The new 346 DEV games received average weights of .52 for shooting, .53 for scouts and .41 for drafts. The network improved on taking all three adjustments by .001162 (interval for network minus all three −.004832 to +.002509). It trailed a simple half adjustment by .001031 (−.001384 to +.003446). On all 720 games it scored .195119 versus .195099 for half and .194715 for shuffled training cues. There is little evidence for weighting by game.

Averaging over the six orders on the additional 346, shooting contributed +.002687, scouts +.000088 and drafts −.000424. The combined .002351 loss against lineups appeared in the same direction on the 267 earlier additions. On all 720, shooting contributed −.000201, scouts −.000027 and drafts −.001053. The intervals include zero for all three.

#### Does the result depend on which teams have reports?

With the expanded sample, the least represented team on DEV goes from one appearance to 21. The Knicks go from one to 30 games, Cleveland from 54 to 117. Cleveland plays in 16.25% of the 720 priced games with reports, versus 6.65% of the full priced schedule. Of the 347 added team PDFs, 63 come from Cleveland.

Before scoring the additional reports, we specified a sensitivity analysis using [minimum dispersion weights](https://arxiv.org/abs/1705.00998). Give each game a single nonnegative weight. Match the share of each season exactly and bring the appearance rate of each team within one percentage point of its rate on the full priced schedule. Minimize the sum of squared weights with a cap of three times equal weight. The exact comparison drops the cap and matches every team’s rate exactly. Use only schedule, coverage and whether a price exists to calculate weights. Keep forecast inputs, fits and holdout rules unchanged.

The capped design reduces Cleveland’s weighted share to 7.65%. Effective sample size is the reciprocal of the sum of squared normalized weights. We keep the fits fixed in the date resamples, with 21 paired contrasts per group.

| Team weights on 720 priced games | Effective games | Lineups | Shooting | Pregame writer | Network | Moneyline | Writer minus lineups, 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Equal | 720 | .196603 | .196407 | .195322 | .195119 | .192149 | −.001281 [−.006834, +.004272] |
| Capped | 434 | .195740 | .196510 | .195187 | .195022 | .191544 | −.000554 [−.007379, +.006272] |
| Exact | 313 | .194921 | .195204 | .194065 | .194218 | .191053 | −.000856 [−.008884, +.007173] |

The observed reduction versus lineups was smaller under either weighting rule. The writer trailed the moneyline in each case. Reweighting changes team representation and cannot supply missing matchups or publications.


### Does a larger reader understand which team benefits?

In each game pick up to two whole sentences per skill from distinct Qwen4 drafts. Require an explicit team name and a related term. Prefer sentences naming both teams, then more relevant terms, numbers and lengths near 22 words. Compare [small DeBERTa](https://huggingface.co/cross-encoder/nli-deberta-v3-small) and [large DeBERTa](https://huggingface.co/MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli) on identical passages. Repeat every question after reversing the team labels. The original reading averages the five full drafts.

Fit separate four-skill networks from the 712 earlier out-of-season forecasts. Leave a skill unchanged if no sentence qualified. Also try keeping the original network and halving its update only on skills where the two readings point in opposite directions. Compare that to a fixed discount based on the disagreement frequency for that skill on TRAIN.

The two percentages measure whether the reading favors the team that actually led in that skill. Give ties half credit and weight games with at least one explicit claim equally. The remaining columns use Brier on the same priced games. Intervals are simultaneous within outcome and cohort over resampled dates.

| Teacher | Games | Priced | Small direction | Large direction | Full | Small | Large | Average | Halve on conflict | Fixed discount | Scouts | Moneyline |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pregame | 2022–23 | 363 | 49.7% | 51.4% | 0.22182 | 0.22225 | 0.22104 | 0.22159 | 0.22162 | 0.22164 | 0.22185 | 0.22132 |
| Pregame | DEV | 374 | 50.3% | 54.3% | 0.19765 | 0.19934 | 0.19895 | 0.19912 | 0.19781 | 0.19786 | 0.19929 | 0.19915 |
| Pregame | Additional | 128 | 48.9% | 54.8% | 0.21843 | 0.22232 | 0.22140 | 0.22182 | 0.21887 | 0.21910 | 0.22264 | 0.21422 |
| Postmortem | 2022–23 | 363 | 52.8% | 52.0% | 0.22198 | 0.22200 | 0.22165 | 0.22176 | 0.22217 | 0.22195 | 0.22185 | 0.22132 |
| Postmortem | DEV | 374 | 51.5% | 51.3% | 0.19774 | 0.20026 | 0.19903 | 0.19956 | 0.19797 | 0.19799 | 0.19929 | 0.19915 |
| Postmortem | Additional | 128 | 50.3% | 50.5% | 0.22085 | 0.22262 | 0.22306 | 0.22279 | 0.22186 | 0.22125 | 0.22264 | 0.21422 |

**Pregame.** Across 1,198 explicit game and skill pairs, the large model disagreed with the five-draft average 470 times. Large minus small gave +0.04022 [+0.00043, +0.08002] in directional accuracy, -0.00084 [-0.00302, +0.00133] in standardized squared skill error and -0.00038 [-0.00148, +0.00071] in Brier. Reducing the original correction only on disagreements versus reducing it by the earlier disagreement rate gave -0.00006 [-0.00064, +0.00053] in Brier.


**Postmortem.** The larger model disagreed with the five-draft average in 482 of 1,236 game and skill pairs. Its directional accuracy changed by −0.00212 [−0.03606, +0.03182] versus the smaller reader. Its standardized squared skill error changed by −0.00185 [−0.00702, +0.00332] and its Brier by −0.00123 [−0.00341, +0.00096]. Relative to reading the full drafts, the larger sentence reader raised Brier by 0.00129 [−0.00200, +0.00459]. Halving on disagreements changed Brier by −0.00001 [−0.00070, +0.00067] relative to a fixed discount. Keep the full five-draft reading for both writers.

### Can documents predict the corrections without generating the reports?

Adapt [distillation with privileged information](https://arxiv.org/abs/1511.03643) to the three scouts and five Qwen4 drafts. On each of 1,072 TRAIN scout sets learn twelve signed skill readings. On 712 out-of-season draft sets learn the mean, directional agreement and variation for each skill plus the fraction of usable drafts. BGE uses the complete pregame preview, the home and away references in it, each publication separately and the numerical card. Give each game weight one. Fit the two regressions and the normal forecast adjustments on earlier seasons. Supplying the actual statistics of the five drafts reproduces every original forecast within 0.00000001.

With the original kernel penalty of four, on the first 374 priced DEV cases the imitation achieved 48.1% direction agreement, -0.088 correlation and 2.2% of the standard deviation of actual adjustments. Lowering it to 0.03125 gave 54.3% direction agreement, +0.004 correlation and 43.8% of the standard deviation of actual adjustments. Matching the variation in 365 earlier predictions required a factor of 109.2, capped at the 99th percentile of absolute adjustments on the normal scale. This check followed inspection of DEV. It gave 0.20571 over the full priced schedule.

The imitation column adds the estimated text correction to lineups on every game. The four fallback columns preserve the pregame writer on the 720 priced DEV games or the 630 priced earlier games with three reports. On the rest, start from lineups or a document network and test whether adding the estimated correction helps.

| Games | n | Lineups | Imitation | Keep lineups | Add estimates | Keep documents | Add estimates to documents | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 | 1,228 | .221197 | .221203 | .221943 | .221950 | .221400 | .221405 | .217366 |
| DEV | 1,789 | .204218 | .204216 | .203703 | .203698 | .203791 | .203787 | .201416 |
| Original reports | 374 | .202290 | .202307 | .197650 | .197650 | .197650 | .197650 | .199149 |
| New one-PDF games | 346 | .190455 | .190451 | .192806 | .192806 | .192806 | .192806 | .184583 |
| Three scouts | 720 | .196603 | .196609 | .195322 | .195322 | .195322 | .195322 | .192149 |
| No triple | 1,069 | .209348 | .209339 | .209348 | .209339 | .209495 | .209488 | .207658 |

On the 346 newly covered games the prediction agreed with the writer’s direction 47.4% of the time. Correlation was −.049 and the estimate’s standard deviation was 2.0% of the writer’s. The lower penalty raised the standard deviation ratio to 39.3% but agreement was 50.0% and correlation +.016. On the 1,069 games without three reports, adding the estimated correction to lineups changed Brier by −.000008 (−.000037 to +.000021). Across all 1,789 the change was −.000005 (−.000023 to +.000013). Intervals cover 18 contrasts per group using paired dates.


### How many drafts are worth generating?

Refit each four-skill reader on every nonempty subset of the five drafts. For a given number of drafts, average the **losses** of all possible subsets for that game. This gives the expected Brier at that budget. An average of the forecasts would quietly use all five. The scorecard also shows the actual first drafts in generation order.

With two drafts in hand, request three more if either fails the screen or the mean absolute disagreement across the four advantages exceeds the median in earlier games. Estimate that median separately for each pair of draft positions. Compare with spending the same total number of drafts on games reassigned within each season. This shuffle is a retrospective control. Average counts measure draft volume. Batching and shared prompt processing can make time savings smaller.

| Fit | Priced games | One | Two | Three | Four | Five | Extend | Reassigned | Mean drafts | Five minus one, 95% interval |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 pregame | Earlier | 0.22195 | 0.22221 | 0.22243 | 0.22227 | 0.22182 | 0.22178 | 0.22171 | 3.63 | -0.00012 [-0.00467, +0.00443] |
| Qwen4 pregame | DEV | 0.19884 | 0.19869 | 0.19838 | 0.19807 | 0.19765 | 0.19780 | 0.19857 | 3.64 | -0.00119 [-0.00346, +0.00107] |
| Qwen4 pregame | Additional | 0.22179 | 0.22108 | 0.22035 | 0.21926 | 0.21843 | 0.21939 | 0.22002 | 3.65 | -0.00336 [-0.00807, +0.00134] |
| Qwen4 postmortem | Earlier | 0.22137 | 0.22149 | 0.22132 | 0.22132 | 0.22198 | 0.22183 | 0.22206 | 3.43 | +0.00061 [-0.00200, +0.00322] |
| Qwen4 postmortem | DEV | 0.19902 | 0.19876 | 0.19858 | 0.19788 | 0.19774 | 0.19840 | 0.19847 | 3.54 | -0.00128 [-0.00407, +0.00150] |
| Qwen4 postmortem | Additional | 0.22247 | 0.22163 | 0.22139 | 0.22070 | 0.22085 | 0.22131 | 0.22101 | 3.63 | -0.00162 [-0.00608, +0.00285] |
| Compact pregame | Earlier | 0.22241 | 0.22230 | 0.22241 | 0.22277 | 0.22343 | 0.22346 | 0.22367 | 3.84 | +0.00102 [-0.00402, +0.00606] |
| Compact pregame | DEV | 0.19946 | 0.19969 | 0.19957 | 0.19927 | 0.19953 | 0.19953 | 0.19956 | 3.78 | +0.00006 [-0.00216, +0.00229] |
| Compact pregame | Additional | 0.22249 | 0.22250 | 0.22242 | 0.22193 | 0.22174 | 0.22241 | 0.22147 | 3.74 | -0.00075 [-0.00530, +0.00379] |
| Compact postmortem | Earlier | 0.22289 | 0.22340 | 0.22357 | 0.22374 | 0.22417 | 0.22379 | 0.22390 | 4.04 | +0.00127 [-0.00224, +0.00478] |
| Compact postmortem | DEV | 0.19965 | 0.19986 | 0.20042 | 0.20082 | 0.20129 | 0.20094 | 0.20032 | 3.88 | +0.00164 [-0.00085, +0.00413] |
| Compact postmortem | Additional | 0.22304 | 0.22326 | 0.22320 | 0.22338 | 0.22362 | 0.22366 | 0.22340 | 3.88 | +0.00058 [-0.00345, +0.00461] |

Earlier covers 363 games, DEV 374 and additional DEV 128. For Qwen4 pregame on DEV, individual draft positions ranged from 0.19815 to 0.20005. Extending on disagreement changed Brier by -0.00077 against reassignment [-0.00179, +0.00025]. The uncertainty intervals resample dates and cover all 60 comparisons in each sample. The five drafts do not count as five independent games.


### Do different writers help with different parts of the game?

Each writer produces five drafts. Combine four sets of skill adjustments from the two sizes of Qwen and both teachers. The fifth option retains the three scouts without any writer adjustment. Compute separate weights for shooting, ball security, offensive rebounding and foul pressure. The network sees draft disagreement, size of the proposed change, source length, PDF availability and lineup confidence. The two training objectives are home-win Brier and standardized skill error. Compare constant weights, equal shares and shuffled TRAIN cues. The conditional weights shrink toward shared weights, an adaptation of [hierarchical stacking](https://arxiv.org/abs/2101.08954) with a penalized network.

Use only earlier months for each prediction in 2022–23. Start with equal shares until 50 earlier forecasts are available. The DEV blend trains on 365 out-of-season predictions from that season. Its components use all available TRAIN outcomes, with postmortem targets for 1,072 games and a separate draft reader fitted on 712 earlier games. All models keep lineups where the three scouts are absent. The PDF counts refer to the packets actually delivered. These are exploratory comparisons after seeing the individual writer results.

| Priced sample | Earlier 363 | DEV 374 | Extra 128 | PDF 250 | None 124 | Both 87 | All 1,789 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Lineups | 0.22349 | 0.20229 | 0.22482 | 0.19794 | 0.21105 | 0.18233 | 0.20422 |
| Three scouts | 0.22185 | 0.19929 | 0.22264 | 0.19217 | 0.21366 | 0.17659 | 0.20359 |
| Qwen4 postmortem | 0.22198 | 0.19774 | 0.22085 | 0.18918 | 0.21499 | 0.17414 | 0.20327 |
| Qwen4 pregame | 0.22182 | 0.19765 | 0.21843 | 0.19061 | 0.21183 | 0.17648 | 0.20325 |
| Compact postmortem | 0.22417 | 0.20129 | 0.22362 | 0.19362 | 0.21675 | 0.17974 | 0.20401 |
| Compact pregame | 0.22343 | 0.19953 | 0.22174 | 0.19174 | 0.21522 | 0.17593 | 0.20364 |
| Equal writers | 0.22213 | 0.19874 | 0.22081 | 0.19101 | 0.21433 | 0.17636 | 0.20348 |
| Equal writers and scouts | 0.22203 | 0.19883 | 0.22115 | 0.19122 | 0.21417 | 0.17639 | 0.20349 |
| Global weights | 0.22252 | 0.19827 | 0.22034 | 0.19074 | 0.21344 | 0.17597 | 0.20338 |
| Network trained on winners | 0.22291 | 0.19807 | 0.22009 | 0.18949 | 0.21537 | 0.17331 | 0.20334 |
| Winners with shuffled cues | 0.22321 | 0.19760 | 0.21981 | 0.19007 | 0.21278 | 0.17397 | 0.20324 |
| Network trained on four skills | 0.22238 | 0.19870 | 0.22122 | 0.19070 | 0.21484 | 0.17553 | 0.20347 |
| Four skills with shuffled cues | 0.22179 | 0.19874 | 0.22070 | 0.19095 | 0.21443 | 0.17616 | 0.20348 |
| Moneyline | 0.22132 | 0.19915 | 0.21422 | 0.19358 | 0.21037 | 0.18034 | 0.20142 |

On the 374 report games, training on skill errors changed Brier by +0.00063 [-0.00087, +0.00213] against training on winners, -0.00004 [-0.00130, +0.00122] against equal writer shares, -0.00059 [-0.00243, +0.00126] against the scouts and -0.00045 [-0.01058, +0.00969] against the moneyline. Simultaneous 95% intervals resample game dates within this comparison. The mean standardized skill error changed by +0.00032 [-0.00385, +0.00450] against scouts across all 375 games, including the one without a price.

| Fit | Skill | Keep scouts | Compact pregame | Compact postmortem | Qwen4 pregame | Qwen4 postmortem |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Skill errors | Shooting | 14.4% | 19.8% | 12.9% | 21.9% | 31.0% |
| Skill errors | Ball security | 12.8% | 29.9% | 13.1% | 18.8% | 25.5% |
| Skill errors | Rebounding | 13.6% | 23.7% | 13.0% | 23.4% | 26.4% |
| Skill errors | Foul pressure | 15.0% | 24.1% | 14.0% | 20.9% | 26.0% |
| Winners | Shooting | 6.6% | 26.9% | 8.7% | 16.0% | 41.8% |
| Winners | Ball security | 7.5% | 37.1% | 9.8% | 23.1% | 22.7% |
| Winners | Rebounding | 9.8% | 25.0% | 12.0% | 24.3% | 28.9% |
| Winners | Foul pressure | 8.9% | 35.9% | 9.3% | 15.0% | 30.9% |


### Is the change in the drafts or the reader?

Fit two networks on earlier games, one reading five pregame-trained drafts and one reading five postmortem-trained drafts. Give each network the drafts from both writers on the same held-out games. Keep the scouts, baseline, scale and combination weights fixed when changing drafts. The final two columns show the effect of changing the drafts with each reader frozen. Their average is the writing effect. The reader effect averages the two changes of reader at fixed drafts. The two effects add to the joint change on each game. Negative values favor the postmortem version.

| Model | Games with reports and prices | n | Joint change | Writing | Reader | Pregame reader | Postmortem reader |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 | Earlier TRAIN | 363 | +0.00016 | +0.00045 | -0.00029 | +0.00105 | -0.00015 |
| Qwen4 | DEV | 374 | +0.00009 | -0.00015 | +0.00024 | +0.00074 | -0.00104 |
| Qwen4 | Additional DEV | 128 | +0.00243 | +0.00241 | +0.00002 | +0.00253 | +0.00229 |
| Qwen4 | PDF supplied | 250 | -0.00143 | -0.00019 | -0.00125 | +0.00078 | -0.00115 |
| Qwen4 | No PDF | 124 | +0.00315 | -0.00008 | +0.00323 | +0.00067 | -0.00083 |
| Compact Qwen | Earlier TRAIN | 363 | +0.00074 | +0.00239 | -0.00165 | +0.00160 | +0.00318 |
| Compact Qwen | DEV | 374 | +0.00176 | +0.00148 | +0.00028 | +0.00075 | +0.00222 |
| Compact Qwen | Additional DEV | 128 | +0.00188 | +0.00162 | +0.00026 | +0.00107 | +0.00216 |
| Compact Qwen | PDF supplied | 250 | +0.00188 | +0.00141 | +0.00047 | +0.00095 | +0.00186 |
| Compact Qwen | No PDF | 124 | +0.00153 | +0.00164 | -0.00011 | +0.00034 | +0.00293 |

**Qwen4.** The change from the writing alone was -0.00015 [-0.00382, +0.00352]. The four contributions were shooting -0.00061, ball security +0.00054, rebounding -0.00006, foul pressure -0.00001. On 375 games with observed skills, the mean standardized squared skill error changed by -0.00116 [-0.00910, +0.00678].

**Compact Qwen.** The change from the writing alone was +0.00148 [-0.00163, +0.00460]. The four contributions were shooting +0.00168, ball security +0.00008, rebounding -0.00025, foul pressure -0.00003. On 375 games with observed skills, the mean standardized squared skill error changed by -0.00509 [-0.01239, +0.00221].

For each reader, replace each skill adjustment in all 24 possible orders and average its Brier contribution. Skills are measured against the box score only after generating the forecasts. Intervals resample dates jointly across both models and the contrasts within each table and cohort. This separates two parts of the fitted system on historical games. Sampling and the language models’ prior knowledge can still affect the comparison.


### Can variation across independent fits tell us when to trust Qwen?

Train each forecast three times with the same settings and seeds 230, 231 and 232. Center the predictions using TRAIN before averaging. Forecast, pregame and postmortem are standalone forecasts with different writing objectives. The next three columns combine the postmortem forecast with lineups. The second blend also sees the standard deviation of the three forecasts. For a control, shuffle those deviations within each earlier training season. The last blend adds the separate scout forecast to lineups and Qwen. Use earlier out-of-season predictions to learn all blend weights. Outside the three-report cohort these local blends fall back to lineups.

| Model | Priced games | n | Forecast | Pregame | Postmortem | Blend | + deviation | Shuffled | Three forecasts | Lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 | Earlier TRAIN reports | 363 | 0.22999 | 0.22957 | 0.22954 | 0.22743 | 0.22688 | 0.22903 | 0.22569 | 0.22349 | 0.22132 |
| Qwen4 | DEV reports | 374 | 0.20774 | 0.20781 | 0.20811 | 0.20513 | 0.20453 | 0.20575 | 0.20525 | 0.20229 | 0.19915 |
| Qwen4 | Additional DEV | 128 | 0.22069 | 0.22045 | 0.22057 | 0.22534 | 0.22281 | 0.22554 | 0.22259 | 0.22482 | 0.21422 |
| Qwen4 | Two PDFs delivered | 87 | 0.18722 | 0.18592 | 0.18606 | 0.18506 | 0.18446 | 0.18546 | 0.18274 | 0.18233 | 0.18034 |
| Qwen4 | All priced DEV | 1,789 | 0.21031 | 0.21035 | 0.21034 | 0.20481 | 0.20469 | 0.20494 | 0.20484 | 0.20422 | 0.20142 |
| Compact Qwen | Earlier TRAIN reports | 363 | 0.22982 | 0.22988 | 0.22965 | 0.22861 | 0.22864 | 0.22809 | 0.22702 | 0.22349 | 0.22132 |
| Compact Qwen | DEV reports | 374 | 0.20736 | 0.20765 | 0.20774 | 0.20459 | 0.20437 | 0.20277 | 0.20510 | 0.20229 | 0.19915 |
| Compact Qwen | Additional DEV | 128 | 0.21983 | 0.21962 | 0.21964 | 0.22439 | 0.22395 | 0.22069 | 0.22160 | 0.22482 | 0.21422 |
| Compact Qwen | Two PDFs delivered | 87 | 0.18751 | 0.18686 | 0.18704 | 0.18510 | 0.18550 | 0.18283 | 0.18371 | 0.18233 | 0.18034 |
| Compact Qwen | All priced DEV | 1,789 | 0.21031 | 0.21026 | 0.21025 | 0.20470 | 0.20465 | 0.20432 | 0.20481 | 0.20422 | 0.20142 |

Qwen4’s mean weight in the lineup blend moved from 10.7% to 21.1% when the network saw disagreement. The Brier change was -0.00060 [-0.00315, +0.00195]. Compact Qwen’s mean weight in the lineup blend moved from 12.5% to 14.2% when the network saw disagreement. The Brier change was -0.00021 [-0.00161, +0.00119]. These comparisons use the same 374 priced DEV report games and simultaneous date intervals within each model’s comparison. The shuffle moved in opposite directions across models. Neither blend beat lineups here. Keep the three independent fits separate from the earlier experiment averaging three training settings, and from sampling five drafts from a single fit.

### Does it help to choose between the two teacher reports?

For each of 1,072 TRAIN games the writer sees the same pregame prompt for both answers. Use the difference between the two reports’ signed claims about shooting, ball security, offensive rebounds and free throws. Multiply by the actual change from the pregame expectation for each skill, scaled by the earlier-season residual standard deviation and clipped at three. Sum the four terms. This measures alignment with realized surprises, which can include luck. The calculation is restricted to TRAIN.

The postmortem teacher led on 540 games and the pregame teacher on 529. There were 3 ties. Counting each tie as half gives 50.5% for the postmortem teacher (simultaneous date interval 46.7% to 54.4%). Break ties with a fixed coin during training. Shuffle choices within seasons for the matched control.

Adapt [SimPO](https://arxiv.org/abs/2405.14734) to the same low-rank writer. Prefer a column by its average conditional log probability. Use twice the log-probability difference, a target margin of one, a half-weight logistic loss and a 0.2-weight likelihood term for the preferred answer. Keep the same win loss across all 13,208 examples. Score fixed and game-dependent combinations of the lineup and writer on earlier forecasts from unseen seasons. The gate sees each probability’s confidence and the disagreement between them. Lineups cover games without three scout reports.

**Qwen4**. All probabilities use the same training-only intercept correction. The calibrated forecast also fits a slope and intercept on 2,460 earlier predictions. The writing check covers 712 earlier out-of-season comparisons. It asks how often the locally fitted model assigns a lower loss per token to the teacher whose basketball claims better align with the observed residuals. Both language models could favor one teacher’s style.

| Fit | More likely | Loss per preferred token | Earlier 363 | DEV 374 | Calibrated | Fixed 374 | Gate 374 | Gate 128 additional | Gate 1,789 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Forecast only | — | — | 0.22936 | 0.20793 | 0.20550 | 0.20350 | 0.20467 | 0.22411 | 0.20472 |
| Supervise on postmortem | 48.6% | 1.6124 | 0.22884 | 0.20801 | 0.20565 | 0.20335 | 0.20497 | 0.22485 | 0.20478 |
| Supervise on pregame | 48.7% | 1.6061 | 0.22909 | 0.20741 | 0.20525 | 0.20310 | 0.20455 | 0.22483 | 0.20469 |
| Always favor postmortem | 48.6% | 1.7553 | 0.22853 | 0.20896 | 0.20622 | 0.20354 | 0.20437 | 0.22374 | 0.20465 |
| Always favor pregame | 49.6% | 1.7500 | 0.22884 | 0.20831 | 0.20579 | 0.20323 | 0.20461 | 0.22318 | 0.20470 |
| Fair coin | 48.6% | 1.7269 | 0.22904 | 0.20807 | 0.20599 | 0.20325 | 0.20373 | 0.22357 | 0.20452 |
| Closer to actual surprises | 48.7% | 1.7358 | 0.22972 | 0.20727 | 0.20514 | 0.20300 | 0.20409 | 0.22396 | 0.20459 |
| Shuffle the choices by season | 48.0% | 1.7462 | 0.22857 | 0.20783 | 0.20549 | 0.20323 | 0.20469 | 0.22371 | 0.20472 |

Learning from those choices instead of their within-season permutation changed the rate by +0.70 percentage points (-1.34 to +2.75). With the learned blend the corresponding Brier contrast on 374 games was -0.00061 (-0.00241 to +0.00119). Market references are 0.19915 on 374, 0.21422 on 128 and 0.20142 overall.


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
| 1,072 | 2022–23 TRAIN | 365 | 0.22295 | 0.22091 | 0.22745 | 0.22692 | 0.22354 | 0.22278 | — |
| 1,072 | Original DEV | 246 | 0.19057 | 0.18537 | 0.19133 | 0.18944 | 0.19083 | 0.19076 | 0.19131 |
| 1,072 | Additional DEV | 128 | 0.22482 | 0.22326 | 0.22593 | 0.22618 | 0.21956 | 0.21970 | 0.21422 |
| 1,072 | All priced reports | 374 | 0.20229 | 0.19834 | 0.20317 | 0.20201 | 0.20066 | 0.20066 | 0.19915 |
| 1,072 | Two PDFs read | 87 | 0.18233 | 0.17698 | 0.17753 | 0.17781 | 0.17888 | 0.18147 | 0.18034 |
| 1,072 | Full DEV | 1,789 | 0.20422 | 0.20339 | 0.20440 | 0.20416 | 0.20388 | 0.20388 | 0.20142 |

**646 TRAIN triples.** On 374 games, adding both corrections changed Brier by -0.00140 (-0.00796 to +0.00517) against the scouts alone and -0.00203 (-0.01657 to +0.01251) against the market. The 95% intervals resample game dates and cover the contrasts within the cohort. The separate network trained on 459 earlier forecasts. It put 57.0% on the scout adjustment, 0.2% on the paragraph adjustment and 42.8% on the writer on average.

**1,072 TRAIN triples.** On 374 games, adding both corrections changed Brier by +0.00368 (-0.00332 to +0.01068) against the scouts alone and +0.00287 (-0.01192 to +0.01765) against the market. The 95% intervals resample game dates and cover the contrasts within the cohort. The separate network trained on 712 earlier forecasts. It put 64.4% on the scout adjustment, 0.3% on the paragraph adjustment and 35.2% on the writer on average.

**Hold the fitted coefficients fixed.** Decompose the paragraph correction into the pooled representation and the deviation from equal paragraph weights learned from teacher highlights. Keep the same scout forecast. Turn the deviation off, apply it or reverse it. This differs from fitting a new model using ordinary pooling. The last column compares emphasis with switching that term off, using simultaneous 95% date intervals within each group.

| TRAIN triples | Group | N | Scouts | Off | On | Reversed | On minus off |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 646 | Earlier TRAIN | 247 | 0.21381 | 0.21480 | 0.22318 | 0.21280 | +0.00838 (+0.00121 to +0.01555) |
| 646 | Priced DEV | 374 | 0.19852 | 0.19818 | 0.19712 | 0.20265 | -0.00106 (-0.00514 to +0.00301) |
| 646 | Additional DEV | 128 | 0.22277 | 0.22176 | 0.22058 | 0.22628 | -0.00118 (-0.00934 to +0.00698) |
| 646 | Two PDFs read | 72 | 0.18008 | 0.17793 | 0.17625 | 0.18270 | -0.00167 (-0.01097 to +0.00762) |
| 1,072 | Earlier TRAIN | 365 | 0.22091 | 0.22105 | 0.22692 | 0.22011 | +0.00587 (+0.00085 to +0.01090) |
| 1,072 | Priced DEV | 374 | 0.19834 | 0.19856 | 0.20201 | 0.19828 | +0.00346 (-0.00087 to +0.00779) |
| 1,072 | Additional DEV | 128 | 0.22326 | 0.22363 | 0.22618 | 0.22460 | +0.00255 (-0.00562 to +0.01072) |
| 1,072 | Two PDFs read | 87 | 0.17698 | 0.17703 | 0.17781 | 0.17882 | +0.00078 (-0.00785 to +0.00941) |

**Does the result depend on a few teams or better documents?**

**646 TRAIN triples.** Cleveland accounts for 54 of the 374 games. Without those games, the additive forecast scored 0.19994 against 0.20362 for the moneyline. Giving each team equal weight, the Brier difference was -0.00551. The additive forecast beat the price in 28 of 30 single-team exclusions. The exceptions were MEM, MIL. We held the trained models fixed. The difference across all 374 games was -0.00203 (-0.01494 to +0.01089) when resampling 38 weeks. On 269 games in 2023–24 it scored 0.20351 against 0.20294. The later 105 gave 0.18074 against 0.18943.

**1,072 TRAIN triples.** Cleveland accounts for 54 of the 374 games. Without those games, the additive forecast scored 0.20495 against 0.20362 for the moneyline. Giving each team equal weight, the Brier difference was -0.00275. The additive forecast beat the price in 1 of 30 single-team exclusions. The exceptions were ATL, BKN, BOS, CHA, CHI, CLE, DAL, DEN, DET, GSW, HOU, IND, LAC, LAL, MEM, MIA, MIL, MIN, NOP, NYK, OKC, ORL, PHX, POR, SAC, SAS, TOR, UTA, WAS. We held the trained models fixed. The difference across all 374 games was +0.00287 (-0.01071 to +0.01644) when resampling 38 weeks. On 269 games in 2023–24 it scored 0.20742 against 0.20294. The later 105 gave 0.18817 against 0.18943.

Compare the text correction with the same shooting-adjusted forecast on both sides of each match. Within the same season, pair games without replacement if a team appears in the same home or away role, dates are at most 60 days apart and the two pregame lineup estimates after the shooting adjustment are within ten percentage points. Match on these facts before reading outcomes or prices. Controls lack the condition in column two. A negative difference in changes favors the group in that column. The last column uses the market as the reference for both groups.

| TRAIN triples | Group | Pairs | Change in group | Change in controls | Difference in changes | Same contrast vs price |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 646 | Two PDFs read | 63 of 72 | -0.00656 | -0.01095 | +0.00438 (-0.01768 to +0.02645) | -0.01000 (-0.05846 to +0.03845) |
| 646 | Both sides 250+ words | 115 of 143 | -0.00732 | -0.00456 | -0.00276 (-0.02366 to +0.01814) | -0.01562 (-0.05017 to +0.01892) |
| 646 | Additional reports | 117 of 128 | -0.00397 | -0.00081 | -0.00317 (-0.02031 to +0.01398) | +0.00982 (-0.02782 to +0.04747) |
| 1,072 | Two PDFs read | 77 of 87 | -0.00057 | -0.00050 | -0.00007 (-0.01756 to +0.01742) | -0.01026 (-0.05423 to +0.03372) |
| 1,072 | Both sides 250+ words | 122 of 162 | +0.00376 | +0.00100 | +0.00276 (-0.01397 to +0.01949) | -0.00388 (-0.03161 to +0.02386) |
| 1,072 | Additional reports | 117 of 128 | +0.00125 | +0.00394 | -0.00269 (-0.01747 to +0.01210) | +0.01030 (-0.02572 to +0.04632) |

For each fit, resample weeks within season 10,000 times. The 95% intervals cover 40 contrasts across groups and comparisons jointly. An easier set of games can make all methods look more accurate. Matching reduces some of those differences, but cannot identify a causal effect of adding a PDF.

**Additional earlier check.** We [fixed this secondary comparison](https://github.com/TommySini/nba-deep-learning-forecasting/blob/670932a95397a4d15520e02d711c01414091373c/docs/autoresearch.md#do-the-two-readings-help-on-the-same-game) separately from the original three contrasts below. On the same 251 priced games, add the Qwen4 paragraph adjustment to the fixed scout forecast. Keep the original 187 and 399 fitting games, two middle layers and kernel ridge penalty of ten times the average diagonal of the centered kernel. Compare against the scout forecast, ordinary paragraph pooling with the same scouts and the moneyline. Jointly cover those three contrasts. Both paragraph models replayed all 459 original rolling TRAIN probabilities. The comparison fingerprint is `a4e849c66dbd2a74af8f46edaf46b060e4f8b408aa3795414628c668240541a7`.

On the 251 additional earlier games, the additive forecast scored 0.22835, compared with 0.22344 for the scouts, 0.22515 with ordinary pooling and 0.22249 for the market. Corresponding changes with joint 95% intervals were +0.00491 (-0.00327 to +0.01309), +0.00321 (-0.00433 to +0.01075), +0.00586 (-0.01130 to +0.02302).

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

**1,072 TRAIN triples. Nonnegative scout weights scored 0.19834 against 0.19915 for the moneyline on 374 priced DEV games. The difference was -0.00081 (joint 95% interval -0.01196 to +0.01033).**

| Games with prices | N | Lineups | 70% adjustment | Add scouts | Also blend Qwen4 | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–23 TRAIN | 363 | 0.22349 | 0.22192 | 0.22144 | 0.22597 | 0.22132 |
| Original DEV | 246 | 0.19057 | 0.18720 | 0.18537 | 0.19136 | 0.19131 |
| Additional DEV | 128 | 0.22482 | 0.22295 | 0.22326 | 0.21757 | 0.21422 |
| Priced DEV with scouts | 374 | 0.20229 | 0.19944 | 0.19834 | 0.20033 | 0.19915 |
| No PDF supplied | 124 | 0.21105 | 0.21362 | 0.21240 | 0.21404 | 0.21037 |
| One PDF | 163 | 0.20628 | 0.20073 | 0.19904 | 0.20202 | 0.20065 |
| Two PDFs | 87 | 0.18233 | 0.17680 | 0.17698 | 0.17763 | 0.18034 |
| Two in wider index | 90 | 0.18389 | 0.17742 | 0.17781 | 0.17853 | 0.18093 |
| Shorter note under 50 words | 10 | 0.09669 | 0.09923 | 0.09717 | 0.09263 | 0.12367 |
| Shorter note 50–249 words | 202 | 0.21922 | 0.21779 | 0.21591 | 0.21728 | 0.21466 |
| Both notes at least 250 words | 162 | 0.18770 | 0.18274 | 0.18267 | 0.18585 | 0.18446 |
| Full DEV | 1,789 | 0.20422 | 0.20627 | 0.20604 | 0.20646 | 0.20142 |

Fitting the shooting discount on past margins yields 0.19943 before reading the reports and 0.19833 after. This changes Brier by -0.00081 against the market (joint 95% interval -0.01197 to +0.01035). Adjusting the variance as well gives 0.19940 and 0.19832.

We reconstructed 4,341 scout requests from receipts and checked all 9,179 instances of screened documents in the prompts. Each team scout gets its own notes and the shared preview when available. The matchup writer gets both sets of notes and that preview. On DEV, 3 team sides had no deliverable text. Count those as zero words. For the 162 priced games where both sides supplied at least 250 words, scouts changed Brier against the adjusted rating by -0.00006 (joint 95% interval -0.00402 to +0.00389). Compare forecasts within each group. Game difficulty varies with coverage.

On 706 priced TRAIN games with earlier reports for calibration, the adjusted rating and scouts scored 0.22525 against 0.22058. On 269 priced 2023–24 DEV games the pair scored 0.20587 against 0.20294. The later 105 games scored 0.17905 against 0.18943, with 0.17818 from the adjusted rating alone. Using the original lineup forecast outside the report sample brings all 1,789 priced DEV games to 0.20339.

**Which scout signals survive training?** Train on 421 game dates. The table shows the fitted coefficient on each standardized reading. The percentage in parentheses is how often it received positive weight in 1,000 refits. Each refit resamples whole dates within each TRAIN season, computes the scaling again and keeps all three reports for a game together. These are selection frequencies, not probabilities that a conclusion is true.

| Scout | Shooting | Ball security | Offensive boards | Free throws |
| --- | ---: | ---: | ---: | ---: |
| Home | 0.0249 (66.1%) | 0.0000 (3.2%) | 0.0000 (31.8%) | 0.0000 (22.6%) |
| Away | 0.0000 (19.9%) | 0.0126 (60.4%) | 0.0000 (35.2%) | 0.0687 (91.2%) |
| Matchup | 0.0000 (24.3%) | 0.0000 (28.4%) | 0.0390 (79.8%) | 0.0000 (6.4%) |

At most one coefficient survived in 0.6% of refits. Averaging their probabilities gave 0.19842 on the 374 priced games, a change of +0.00008 (joint 95% interval -0.00072 to +0.00088) from the ordinary nonnegative fit. This interval resamples DEV dates, holding the 1,000 training fits fixed.

Removing Cleveland from scoring leaves 320 games at 0.20074 against 0.20362. Repeating the exclusion for each club in turn leaves a lower Brier than the market in 26 of 30 cases. Refitting just the scout weights without either team in each matchup gives 0.19845 across all 374. The lineup model still knows both teams.

Out of 1,000 matched shuffles, 107 matched or beat the real assignment when moving DEV readings, 36 when refitting with moved TRAIN readings, and 113 when moving both. An unrestricted DEV shuffle did so 60 times. The matched DEV average is 0.19930.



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

The original article probabilities matched exactly on all 2,460 earlier games for each teacher. The last column shows the change when swapping in the scouts, with simultaneous intervals within each Qwen size.

| Writer and teacher | Article | Three scouts | Change |
| --- | ---: | ---: | ---: |
| Compact Qwen, postmortem | 0.22752 | 0.22809 | +0.00058 (-0.00155 to +0.00270) |
| Compact Qwen, pregame | 0.22783 | 0.22902 | +0.00119 (-0.00166 to +0.00403) |
| Qwen4, postmortem | 0.22569 | 0.22828 | +0.00260 (-0.00067 to +0.00587) |
| Qwen4, pregame | 0.22360 | 0.22522 | +0.00162 (-0.00066 to +0.00390) |

### Does the final column change the basketball judgment?

Average the four skill readings across the usable drafts for each game. Retain the original matchup report when all five fail the screen. Count reversals relative to the three-scout average that pointed towards or away from the correct side, ignoring ties and abstentions. Score direction on all 375 games.

For Brier use the same 374 priced games. Replace only the matchup reading, keeping both team readings and the learned coefficients fixed. Give a separate network the shooting-adjusted lineup forecast, the three-scout forecast and the independent Qwen probability head. The fourth input is the forecast after replacing the matchup report. Train on earlier out-of-season predictions, using Claude’s pregame columns without highlights as stand-ins for the student’s text. Use the actual Qwen drafts on DEV. The final percentage is the mean weight on that fourth forecast.

| Writer · teacher · training count | Direction | Helpful / harmful | Scouts | Replacement | Head | Three-way | Four-way | Weight |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 50.9% | 313 / 296 | 0.19834 | 0.19878 | 0.23377 | 0.21141 | 0.20829 | 0.2% |
| Qwen4 · guided · 1,072 | 52.2% | 325 / 286 | 0.19834 | 0.19870 | 0.23111 | 0.21055 | 0.20605 | 0.2% |
| Qwen4 · guided · 646 | 52.2% | 312 / 282 | 0.19852 | 0.19852 | 0.22736 | 0.20990 | 0.21285 | 73.1% |
| Compact Qwen · pregame · medium · 1,072 | 48.9% | 300 / 317 | 0.19834 | 0.19900 | 0.20849 | 0.20128 | 0.20334 | 0.1% |
| Compact Qwen · pregame · medium · 646 | 49.3% | 316 / 330 | 0.19852 | 0.19852 | 0.20799 | 0.20170 | 0.20196 | 44.9% |
| Compact Qwen · pregame · 646 | 49.2% | 245 / 259 | 0.19852 | 0.19852 | 0.20799 | 0.20170 | 0.20145 | 42.8% |
| Compact Qwen · guided · grounded · 646 | 51.1% | 316 / 302 | 0.19852 | 0.19852 | 0.20816 | 0.20117 | 0.20091 | 42.6% |
| Compact Qwen · guided · medium · 1,072 | 50.7% | 334 / 325 | 0.19834 | 0.19880 | 0.20782 | 0.20265 | 0.20271 | 0.1% |
| Compact Qwen · guided · medium · 646 | 50.1% | 325 / 325 | 0.19852 | 0.19852 | 0.20816 | 0.20117 | 0.20118 | 42.7% |
| Compact Qwen · guided · 646 | 50.7% | 266 / 256 | 0.19852 | 0.19852 | 0.20816 | 0.20117 | 0.20057 | 41.2% |

**Does the network actually use the column?** Hold the four-way network fixed. Give it a second copy of the original matchup, including its agreement and confidence signals. Then let it read the final column just to set the weights. Last, also replace the fourth probability. The two changes add to the difference between using the column and repeating the original matchup. Count games where replacing the matchup moves the fourth probability by more than 0.0000000001. Each interval resamples dates jointly across comparisons for that writer.

| Writer · teacher · training count | Changed out of 374 | Repeat matchup | Change from weights | Change from probability | Total change (joint 95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 369 | 0.21343 | -0.00514 | +0.00000 | -0.00514 (-0.01116 to +0.00088) |
| Qwen4 · guided · 1,072 | 372 | 0.21196 | -0.00591 | +0.00000 | -0.00591 (-0.01207 to +0.00025) |
| Qwen4 · guided · 646 | 0 | 0.21419 | -0.00134 | +0.00000 | -0.00134 (-0.00928 to +0.00660) |
| Compact Qwen · pregame · medium · 1,072 | 373 | 0.20435 | -0.00101 | +0.00000 | -0.00101 (-0.00444 to +0.00242) |
| Compact Qwen · pregame · medium · 646 | 0 | 0.20302 | -0.00106 | +0.00000 | -0.00106 (-0.00425 to +0.00214) |
| Compact Qwen · pregame · 646 | 0 | 0.20302 | -0.00156 | +0.00000 | -0.00156 (-0.00476 to +0.00164) |
| Compact Qwen · guided · grounded · 646 | 0 | 0.20146 | -0.00055 | +0.00000 | -0.00055 (-0.00295 to +0.00185) |
| Compact Qwen · guided · medium · 1,072 | 373 | 0.20403 | -0.00133 | +0.00000 | -0.00133 (-0.00413 to +0.00147) |
| Compact Qwen · guided · medium · 646 | 0 | 0.20146 | -0.00028 | +0.00000 | -0.00028 (-0.00260 to +0.00204) |
| Compact Qwen · guided · 646 | 0 | 0.20146 | -0.00089 | +0.00000 | -0.00089 (-0.00354 to +0.00177) |

The nonnegative fit on 646 TRAIN games gave every matchup coefficient zero weight. On that fit the fourth probability repeats the scout forecast for every game. Its weight in the network cannot measure how much the final column helped. Only changes in the network’s weights can transmit new information from the column.

**Train the network on the local model’s actual writing.** Each earlier game gets five columns from an adapter trained before its season. Use only these pregame drafts and the associated held-out forecasts to fit a second network. Compare it to the network trained on Claude’s pregame edits and to repeating the original matchup without refitting. The last two columns compare separate signed adjustments to shooting-adjusted lineups, learned from the four scout averages or the four readings of Qwen’s columns. Intervals resample game dates jointly across the comparisons for that writer.

| Writer | Earlier games | Claude proxy | Actual drafts | Actual minus repeat (joint 95% interval) | Scout correction | Column correction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 712 | 0.20829 | 0.21885 | +0.00914 (-0.00154 to +0.01982) | 0.19974 | 0.20054 |
| Qwen4 · guided · 1,072 | 712 | 0.20605 | 0.21617 | +0.01237 (+0.00087 to +0.02387) | 0.19974 | 0.19865 |
| Qwen4 · guided · 646 | 459 | 0.21285 | 0.21242 | +0.00721 (-0.00323 to +0.01764) | 0.19995 | 0.19844 |
| Compact Qwen · pregame · medium · 1,072 | 712 | 0.20334 | 0.20133 | -0.00155 (-0.00672 to +0.00361) | 0.19974 | 0.20074 |
| Compact Qwen · pregame · medium · 646 | 459 | 0.20196 | 0.20183 | -0.00005 (-0.00525 to +0.00515) | 0.19995 | 0.20291 |
| Compact Qwen · pregame · 646 | 459 | 0.20145 | 0.20039 | -0.00035 (-0.00415 to +0.00346) | 0.19995 | 0.20053 |
| Compact Qwen · guided · grounded · 646 | 459 | 0.20091 | 0.20061 | +0.00099 (-0.00249 to +0.00447) | 0.19995 | 0.19942 |
| Compact Qwen · guided · medium · 1,072 | 712 | 0.20271 | 0.20168 | -0.00219 (-0.00938 to +0.00499) | 0.19974 | 0.19960 |
| Compact Qwen · guided · medium · 646 | 459 | 0.20118 | 0.20184 | -0.00036 (-0.00580 to +0.00508) | 0.19995 | 0.19973 |
| Compact Qwen · guided · 646 | 459 | 0.20057 | 0.20051 | +0.00135 (-0.00271 to +0.00541) | 0.19995 | 0.20043 |

**Which of the five drafts should the reader use?** For each draft, compare its four basketball claims with the home, away and matchup reports and with the average draft. Learn a ranking within each game. Give every earlier TRAIN game equal weight. The target is directional agreement with the postmortem teacher, the pregame teacher or the eventual box score on those earlier games. The selector sees only the pregame judgments and their agreement. It has no access to any win forecasts.

Keep the correction fitted on the earlier mean readings fixed and change only the selected draft. Score skill accuracy on 375 games and Brier on 374 priced games. The last column compares the postmortem selection with averaging the five readings. Its joint 95% interval covers the forecast comparisons for that writer.

Random gives the exact expected Brier from choosing one valid draft uniformly in each game. The next column is the share of 10,000 such selections that match or beat the guided selector on these particular games. This measures sensitivity to the draft choice. The date intervals address sampling different games.

| Writer | Earlier games | Skills mean / guided | Mean | Guided | Pregame | Box | Random | Random as good | Guided minus mean |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 712 | 50.9% / 51.2% | 0.20054 | 0.20005 | 0.19996 | 0.20148 | 0.20087 | 27.1% | -0.00048 (-0.00458 to +0.00361) |
| Qwen4 · guided · 1,072 | 712 | 52.2% / 51.1% | 0.19865 | 0.19967 | 0.19879 | 0.19723 | 0.19900 | 83.7% | +0.00101 (-0.00104 to +0.00306) |
| Qwen4 · guided · 646 | 459 | 52.2% / 52.0% | 0.19844 | 0.19875 | 0.19823 | 0.19955 | 0.19892 | 43.3% | +0.00031 (-0.00323 to +0.00385) |
| Compact Qwen · pregame · medium · 1,072 | 712 | 48.9% / 48.6% | 0.20074 | 0.20213 | 0.20059 | 0.20270 | 0.20067 | 87.1% | +0.00139 (-0.00310 to +0.00588) |
| Compact Qwen · pregame · medium · 646 | 459 | 49.3% / 50.6% | 0.20291 | 0.20287 | 0.20343 | 0.20118 | 0.20189 | 75.5% | -0.00005 (-0.00543 to +0.00534) |
| Compact Qwen · pregame · 646 | 459 | 49.2% / 49.7% | 0.20053 | 0.20142 | 0.20066 | 0.20124 | 0.20111 | 59.4% | +0.00089 (-0.00341 to +0.00518) |
| Compact Qwen · guided · grounded · 646 | 459 | 51.1% / 50.5% | 0.19942 | 0.19958 | 0.20155 | 0.19942 | 0.19990 | 41.2% | +0.00016 (-0.00556 to +0.00588) |
| Compact Qwen · guided · medium · 1,072 | 712 | 50.7% / 50.6% | 0.19960 | 0.19917 | 0.19925 | 0.19924 | 0.19954 | 21.2% | -0.00044 (-0.00190 to +0.00102) |
| Compact Qwen · guided · medium · 646 | 459 | 50.1% / 49.8% | 0.19973 | 0.20187 | 0.20031 | 0.20225 | 0.20070 | 75.0% | +0.00215 (-0.00561 to +0.00990) |
| Compact Qwen · guided · 646 | 459 | 50.7% / 49.4% | 0.20043 | 0.20083 | 0.19988 | 0.20071 | 0.20064 | 57.8% | +0.00040 (-0.00319 to +0.00399) |

### What if Claude makes the final forecast?

Claude and Qwen both receive three independent research reports and a card showing 14 pregame advantages in strength bins. Claude writes a column and ends with a home-win percentage. Qwen uses a probability head. All Qwen fits use 13,208 TRAIN outcomes. The writing variants also use 1,072 columns. The last two versions give the head the card's categories numerically or restore the precise measurements. The first row uses logistic regression on the categories alone.

| Forecaster | Raw | Platt | Isotonic | Platt with lineup network |
| --- | ---: | ---: | ---: | ---: |
| Printed bins alone | 0.20432 | 0.20387 | 0.20636 | 0.20237 |
| Claude | 0.21352 | 0.21288 | 0.20732 | 0.20431 |
| Qwen4 probability only | 0.23806 | 0.24378 | 0.24655 | 0.20407 |
| Qwen4 pregame teacher | 0.23528 | 0.23758 | 0.23391 | 0.20536 |
| Qwen4 guided | 0.23611 | 0.23623 | 0.22941 | 0.20568 |
| Qwen4 guided + printed bins | 0.21577 | 0.20750 | 0.20935 | 0.20331 |
| Qwen4 guided + precise measurements | 0.21536 | 0.20822 | 0.20965 | 0.20449 |
| Compact Qwen probability only | 0.24381 | 0.24207 | 0.24660 | 0.20928 |
| Compact Qwen pregame teacher | 0.23827 | 0.23298 | 0.23594 | 0.20759 |
| Compact Qwen guided | 0.24269 | 0.24142 | 0.24104 | 0.20607 |
| Compact Qwen guided + printed bins | 0.20710 | 0.20605 | 0.20786 | 0.20355 |
| Compact Qwen guided + precise measurements | 0.20749 | 0.20586 | 0.21220 | 0.20299 |

All 374 priced DEV games with three reports. Lineups scored 0.20229 and the cutoff moneyline scored 0.19915. Fit each calibrator on the earlier TRAIN forecasts. The last column uses a separate network trained on 712 chronological prediction pairs. The 2022–23 check uses only previous seasons. The full-slate comparison in the scorecard defaults to lineups outside the 375 DEV games. Across TRAIN and DEV, 0 invalid Claude answers used the preceding home rate.

With only the printed evidence, calibrated Qwen4 with postmortems changed Brier by +0.02335 relative to calibrated Claude (simultaneous 95% interval +0.00860 to +0.03810). With only the printed evidence, calibrated Compact Qwen with postmortems changed Brier by +0.02854 relative to calibrated Claude (simultaneous 95% interval +0.00948 to +0.04760). Matching the evidence still leaves the model, training procedure and probability readout different. These historical games may have been seen in pretraining.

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

**Changing the random seed.** Change initialization, example order and dropout together. Within each fit size, keep the same teacher games, the rest of TRAIN and the learning rate fixed. For each seed apply the TRAIN home correction. Average the three probabilities before scoring the same 374 priced games. Range is the average gap in percentage points from the lowest to highest forecast per game. The final network blends the mean with the lineup model.

| Fit | Seed 230 | Seed 231 | Seed 232 | Mean forecast | Range | With lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 · Forecast only | 0.20717 | 0.20741 | 0.20739 | 0.20730 | 0.83 | 0.20258 |
| Compact Qwen · 646 · Pregame teacher | 0.20803 | 0.20798 | 0.20792 | 0.20772 | 3.42 | 0.20273 |
| Compact Qwen · 646 · Postmortem teacher | 0.20804 | 0.20806 | 0.20768 | 0.20763 | 3.77 | 0.20270 |
| Compact Qwen · 1,072 · Forecast only | 0.20717 | 0.20757 | 0.20738 | 0.20736 | 0.79 | 0.20257 |
| Compact Qwen · 1,072 · Pregame teacher | 0.20755 | 0.20820 | 0.20782 | 0.20765 | 3.09 | 0.20264 |
| Compact Qwen · 1,072 · Postmortem teacher | 0.20752 | 0.20822 | 0.20780 | 0.20774 | 2.23 | 0.20267 |
| Qwen4 · 646 · Forecast only | 0.20760 | 0.20759 | 0.20769 | 0.20760 | 1.09 | 0.20265 |
| Qwen4 · 646 · Pregame teacher | 0.20736 | 0.20790 | 0.20749 | 0.20750 | 1.93 | 0.20266 |
| Qwen4 · 646 · Postmortem teacher | 0.20733 | 0.20832 | 0.20778 | 0.20769 | 2.32 | 0.20269 |
| Qwen4 · 1,072 · Forecast only | 0.20793 | 0.20782 | 0.20762 | 0.20774 | 1.40 | 0.20266 |
| Qwen4 · 1,072 · Pregame teacher | 0.20741 | 0.20838 | 0.20779 | 0.20781 | 1.50 | 0.20269 |
| Qwen4 · 1,072 · Postmortem teacher | 0.20801 | 0.20826 | 0.20815 | 0.20811 | 1.08 | 0.20272 |

Compare the postmortem teacher with each control. Intervals resample game dates jointly within each model size. Three seeds provide a sensitivity check on training, with no separate guarantee for new random starts.

- With 646 TRAIN triples, Compact Qwen changed Brier by -0.00009 (-0.00028 to +0.00009) against the pregame teacher, +0.00033 (-0.00080 to +0.00146) against probability training alone, +0.00041 (-0.00311 to +0.00392) against lineups after combining the two forecasts.
- With 1,072 TRAIN triples, Compact Qwen changed Brier by +0.00009 (-0.00008 to +0.00027) against the pregame teacher, +0.00039 (-0.00079 to +0.00156) against probability training alone, +0.00038 (-0.00311 to +0.00387) against lineups after combining the two forecasts.
- With 646 TRAIN triples, Qwen4 changed Brier by +0.00019 (-0.00072 to +0.00109) against the pregame teacher, +0.00009 (-0.00132 to +0.00149) against probability training alone, +0.00040 (-0.00321 to +0.00401) against lineups after combining the two forecasts.
- With 1,072 TRAIN triples, Qwen4 changed Brier by +0.00030 (-0.00029 to +0.00090) against the pregame teacher, +0.00037 (-0.00143 to +0.00216) against probability training alone, +0.00043 (-0.00321 to +0.00408) against lineups after combining the two forecasts.

**Separate refits on earlier seasons.** Estimate a new home adjustment from each adapter’s own training games before forecasting the next season. The three postmortem columns compare the default fit, centering the hidden state at each training batch and a learning rate of 0.00004 instead of 0.00012. Selection uses Brier on 9,519 out-of-season TRAIN predictions across those recipes and the three teaching conditions. The next network learns to blend the selected forecast with lineups. The last column learns a three-way blend of lineups, scout signals and the average of the three adjusted postmortem fits. These are fresh fits. Even with the same seed, the default trained weights can differ from the original run.

| Model · TRAIN triples | Default | Center | Slower | TRAIN selection | Selected | With lineups | Three-way |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Compact Qwen · 646 | 0.20804 | 0.20932 | 0.20851 | forecast with default | 0.20717 | 0.20253 | 0.20586 |
| Compact Qwen · 1,072 | 0.20752 | 0.21211 | 0.20846 | pregame with default | 0.20755 | 0.20264 | 0.20561 |
| Qwen4 · 646 | 0.20733 | 0.21310 | 0.20813 | forecast with default | 0.20760 | 0.20273 | 0.20593 |
| Qwen4 · 1,072 | 0.20801 | 0.21227 | 0.20864 | pregame with default | 0.20741 | 0.20261 | 0.20552 |

Every score in this table uses the same 374 priced DEV games with reports. The paired scorecard also includes all TRAIN and DEV games in each comparison window.

### Qwen4 and 1,072 TRAIN columns

Fit on all 13,208 outcomes. Practice answering two reversed letter prompts before or after the training column. At evaluation, all prompts immediately follow the same unmarked pregame reports. No teacher appears at inference. The balanced version averages the log odds across twelve presentations of the question. Calibrate each answer on 712 earlier out-of-season predictions.

| Training | Forecast head | Letters | Balanced | Calibrated balanced |
| --- | ---: | ---: | ---: | ---: |
| Frozen | — | 0.31657 | 0.29060 | 0.23141 |
| Guided writer | 0.21536 | 0.25856 | 0.24031 | 0.23241 |
| Practice before writing | 0.22275 | 0.24662 | 0.23006 | 0.23670 |
| Practice after writing | 0.23111 | 0.24052 | 0.23383 | 0.24347 |
| After writing, pregame teacher | 0.23377 | 0.23959 | 0.23370 | 0.24044 |

On the 374 priced DEV games, the calibrated balanced score with guided practice after writing changed by +0.01106 against the same readout after writing training alone (simultaneous 95% interval +0.00150 to +0.02063).

### Compact Qwen and 1,072 TRAIN columns

Fit on all 13,208 outcomes. Practice answering two reversed letter prompts before or after the training column. At evaluation, all prompts immediately follow the same unmarked pregame reports. No teacher appears at inference. The balanced version averages the log odds across twelve presentations of the question. Calibrate each answer on 712 earlier out-of-season predictions.

| Training | Forecast head | Letters | Balanced | Calibrated balanced |
| --- | ---: | ---: | ---: | ---: |
| Frozen | — | 0.26752 | 0.25378 | 0.24788 |
| Guided writer | 0.20749 | 0.33148 | 0.26900 | 0.24817 |
| Practice before writing | 0.20800 | 0.24422 | 0.25123 | 0.24845 |
| Practice after writing | 0.20782 | 0.28544 | 0.26326 | 0.24817 |
| After writing, pregame teacher | 0.20849 | 0.27834 | 0.25294 | 0.24773 |

On the 374 priced DEV games, the calibrated balanced score with guided practice after writing changed by -0.00000 against the same readout after writing training alone (simultaneous 95% interval -0.00139 to +0.00138).

### Can a stronger encoder tell which team benefits?

Read every token of all 14,813 screened articles. At each of 303,728 team mentions, average the two assignments of the anonymous labels. Learn whether that mention matters and take the difference between the two team summaries. Fit a 16-unit [parallel adapter](https://arxiv.org/abs/2110.04366) alongside the final feed-forward layer in BGE. Interchanging the teams reverses the signed adjustment. The training split retains the 189 games without a screened article at the training base rate. Choose the number of passes and calibrate using earlier seasons.

On 1,789 priced DEV games, averaging frozen mentions scores 0.24270, learning the mention weights scores 0.24194 and training the adapter on wins scores 0.24184. Frozen minus adapted Brier is +0.00086 (simultaneous interval -0.00044, +0.00215). Adding 17 pregame measurements and four game outcomes as auxiliary targets scores 0.24155. The learned lineup blend scores 0.20780 across all priced games and 0.20567 on the 374 with reports. The latter is a coverage check. This encoder reads only the screened pregame article.
### Can the reader separate new information from recurring descriptions?

Test a version of the question in [Tetlock’s study of repeated news](https://business.columbia.edu/sites/default/files-efs/pubfiles/3099/Tetlock%20Fit%20to%20Reprint%2010%2010.pdf) and [Lazy Prices](https://www.nber.org/papers/w25084). An NBA preview can repeat a team’s established strengths. Does the change from earlier coverage help?

Use the full BGE representations of 14,813 screened previews and 13,846 team documents. Average the two assignments of team labels. For a shared preview use the states at mentions of each team. For a team publication use its document average. Center on earlier TRAIN documents of the same kind. Subtract the mean of up to five previous readings of that team in the same season and category before normalizing. Use the current text for a first appearance. Each earlier game must precede both the date and the forecast cutoff. In DEV, 3,288 of 3,588 team readings in previews and 1,374 of 1,673 team documents had five earlier readings.

Take home minus away. Separate ridge fits with penalty 128 use all 13,208 training outcomes to predict the correction to lineups or an independent deviation from a 55% home prior. The first season, with no previous lineup fit, also uses that prior. The two networks learn from 9,519 earlier forecasts to blend each independent text model with lineups. The networks receive forecast disagreement, availability, history length, PDF coverage and text similarity. The unrelated history control subtracts recent documents of the same kind from a team outside the matchup when available.

| Priced games | Count | Lineups | Current | Changes | History only | Unrelated | Current network | Change network | Moneyline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 5,811 | 0.21799 | 0.21820 | 0.21825 | 0.21864 | 0.21829 | 0.21870 | 0.21866 | 0.21092 |
| All DEV | 1,789 | 0.20422 | 0.20443 | 0.20478 | 0.20431 | 0.20432 | 0.20542 | 0.20568 | 0.20142 |
| Three reports | 374 | 0.20229 | 0.20133 | 0.20213 | 0.20187 | 0.20152 | 0.20197 | 0.20236 | 0.19915 |
| Additional | 128 | 0.22482 | 0.22543 | 0.22537 | 0.22567 | 0.22356 | 0.21426 | 0.21698 | 0.21422 |
| No PDF | 1,193 | 0.20952 | 0.20991 | 0.20996 | 0.20943 | 0.20955 | 0.21064 | 0.21120 | 0.20794 |
| One PDF | 506 | 0.19532 | 0.19524 | 0.19595 | 0.19634 | 0.19568 | 0.19719 | 0.19680 | 0.18968 |
| Two PDFs | 90 | 0.18389 | 0.18349 | 0.18567 | 0.18124 | 0.18354 | 0.18243 | 0.18229 | 0.18093 |
| At least one PDF | 596 | 0.19360 | 0.19347 | 0.19440 | 0.19406 | 0.19384 | 0.19497 | 0.19461 | 0.18836 |

Across all priced DEV games, replacing current readings with changes moved Brier by +0.00035 (-0.00071 to +0.00140). With the separate combination network the difference was +0.00026 (-0.00075 to +0.00127). Simultaneous 95% intervals resample dates within each group.

**Isolate the PDF contribution.** On the very same games, remove only the signed contribution of the current team PDFs. Hold the fitted coefficients, the shared preview and other documents fixed. This isolates the direct contribution of those BGE vectors. Claude did not regenerate the three reports. These counts refer to the wider document index.

| Priced games | Count | Current | Without PDF | Changes | Without PDF | Changes with minus without |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One PDF | 506 | 0.19524 | 0.19462 | 0.19595 | 0.19545 | +0.00050 (-0.00083 to +0.00184) |
| Two PDFs | 90 | 0.18349 | 0.18463 | 0.18567 | 0.18274 | +0.00293 (-0.00101 to +0.00688) |
| At least one PDF | 596 | 0.19347 | 0.19311 | 0.19440 | 0.19353 | +0.00087 (-0.00040 to +0.00215) |

For current text on 596 priced games the difference with minus without PDFs was +0.00036 (-0.00128 to +0.00200). The games with two PDFs also had a lower lineup Brier than those without PDFs. Their raw Brier difference mixes any effect of text with differences in the underlying matchups.


### When should the model read team notes? 1,072 TRAIN triples

Keep all 13,208 training outcomes. Learn to estimate the scouts’ four team advantages and the teacher’s revision using the article embedding and 17 measurements. The second reader gives part of the article weight to signed MiniLM team document embeddings. Both adjust the lineup probability. A network chooses the share of the second reader from document length, note count and PDF count. It trains on 1,230 out-of-season predictions for 2022–23. For TRAIN scores, predict each month from earlier months, starting at an even split. The final column before lineups adds independent compact Qwen to lineups and the learned mix, with separately learned weights. Prices are used for evaluation.

The newer index has 2,977 TRAIN games and 376 DEV games with two usable team texts. Of the games with an injury report and two texts outside the 1,072 planned TRAIN triples, 442 are from before 2020–21 and 108 from 2020–21 onward. The new-pair row covers the final 45 in 2022–23. The readers can use these sources without a new Claude report.

Evaluate on priced games. Of 375 priced DEV games with both sides usable, five lie outside the scout list. Four of the 374 priced scout games lost one side in the newer document screen. Compare sources on the 370 shared games, then score all 379 distinct games in either list. Here PDF count refers to the newer index, including OCR, and can differ from the original packets.

| Group | Games | Article | Add notes | Mean share | Learned | Resampled | With writer | Lineups | Market |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22129 | 0.22125 | 73.5% | 0.22148 | 0.22135 | 0.22243 | 0.22120 | 0.21737 |
| Earlier TRAIN, new note pairs | 45 | 0.19200 | 0.19036 | 83.6% | 0.19102 | 0.19182 | 0.21147 | 0.19349 | 0.20467 |
| Earlier TRAIN, either list | 408 | 0.22093 | 0.22043 | 80.4% | 0.22098 | 0.22093 | 0.22288 | 0.22018 | 0.21948 |
| All DEV | 1,789 | 0.20340 | 0.20384 | 66.2% | 0.20375 | 0.20365 | 0.20508 | 0.20422 | 0.20142 |
| With scouts | 374 | 0.20113 | 0.20151 | 66.3% | 0.20130 | 0.20124 | 0.20212 | 0.20229 | 0.19915 |
| Latest usable pairs | 375 | 0.20069 | 0.20100 | 66.5% | 0.20080 | 0.20075 | 0.20159 | 0.20191 | 0.19880 |
| Either list | 379 | 0.19985 | 0.20018 | 66.5% | 0.19998 | 0.19993 | 0.20080 | 0.20097 | 0.19834 |
| Matched | 370 | 0.20199 | 0.20235 | 66.3% | 0.20215 | 0.20208 | 0.20293 | 0.20326 | 0.19963 |
| Matched, no PDF | 121 | 0.21093 | 0.21143 | 91.2% | 0.21137 | 0.21129 | 0.21402 | 0.21392 | 0.21177 |
| Matched, one PDF | 159 | 0.20559 | 0.20615 | 32.0% | 0.20571 | 0.20562 | 0.20546 | 0.20611 | 0.20097 |
| Matched, two PDFs | 90 | 0.18361 | 0.18345 | 93.6% | 0.18345 | 0.18345 | 0.18356 | 0.18389 | 0.18093 |

- On the matched games the learned mix changed Brier by +0.00016 versus the article reader (simultaneous 95% date interval -0.00134 to +0.00166). On two PDFs, source layout alone scored 0.18488. Keeping weights fixed and hiding the team evidence gave 0.18397. Reversing it gave 0.18470.
- Only 70 games with two PDFs trained the gate. The 90 DEV games include 28 clubs across 71 dates. Exclude one club from gate fitting and scoring, holding earlier readers fixed. The change versus the article on the remaining two-PDF games ranges from -0.00098 to +0.00055. Excluding Cleveland leaves 63 games and a change of -0.00022. Removing one DEV week at a time gives -0.00068 to +0.00011.
- The most influential training month was 2022-12. Without it the mean two-PDF weight falls from 93.6% to 13.3%. [Bootstrap averaging](https://stat-www.berkeley.edu/~breiman/bagging.pdf) estimates a separate bounded weight per PDF count, resampling whole TRAIN dates 2,000 times. Its weight changes from 75.0% to 47.1%. Both the two-PDF-only rule and the conservative variants followed a look at DEV. They remain exploratory.

**Does a stronger encoder preserve team direction?** Give BGE the same team publications. Keep the pregame card, article encoder, training targets, and every game’s learned share fixed. Compare against hiding or reversing the signed BGE contribution at prediction time and learning only from publisher format and length. All scores include the article forecast.

| Group | Games | MiniLM | BGE | Hide | Reverse | Layout | BGE minus MiniLM, simultaneous 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22148 | 0.22120 | 0.22087 | 0.22067 | 0.22080 | -0.00028 (-0.00117, +0.00061) |
| All priced DEV | 1,789 | 0.20375 | 0.20373 | 0.20353 | 0.20341 | 0.20361 | -0.00002 (-0.00070, +0.00067) |
| Three scouts | 374 | 0.20130 | 0.20129 | 0.20100 | 0.20086 | 0.20154 | -0.00002 (-0.00168, +0.00164) |
| Matched | 370 | 0.20215 | 0.20216 | 0.20184 | 0.20167 | 0.20241 | +0.00001 (-0.00168, +0.00171) |
| Matched, two PDFs | 90 | 0.18345 | 0.18373 | 0.18322 | 0.18293 | 0.18479 | +0.00029 (-0.00327, +0.00385) |

On matched games BGE changed Brier by +0.00049 (-0.00178, +0.00276) versus reversed team labels. With both PDFs it changed Brier by +0.00051 (-0.00222, +0.00324) versus hidden text. Intervals use game dates and cover the contrasts within each group.


### How much survives the model search?

Compare 3,897 distinct forecasts from 4,801 non-reference rows in the current scorecard, including weak controls. Select the lowest Brier on the matching out-of-season 2022–23 TRAIN games and report its DEV score. Also show the minimum found by inspecting DEV directly. That minimum is optimistic. The initial 246 priced reports and the follow-up 128 share the same TRAIN selection. The first 374 use all 363 matching earlier games. The two report groups together use 630 earlier games for selection. Restoring text by OCR moved 15 games from one to two delivered PDFs. The wider index includes three more games where the files existed but the full text could not be read. The PDF rows refer to the first 374. Models retain their own fallback on missing games.

| DEV group | Games | TRAIN pick on DEV | Lowest on DEV | Lineups | Market | Below market before adjustment |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All priced | 1,789 | 0.20517 | 0.20232 | 0.20422 | 0.20142 | 0 |
| First 374 priced with reports | 374 | 0.20684 | 0.19606 | 0.20229 | 0.19915 | 191 |
| New one-PDF reports | 346 | 0.19170 | 0.18807 | 0.19045 | 0.18458 | 0 |
| All three-scout reports | 720 | 0.19896 | 0.19292 | 0.19660 | 0.19215 | 0 |
| Outside the first 374 | 1,415 | 0.20666 | 0.20376 | 0.20473 | 0.20202 | 0 |
| Without three reports | 1,069 | 0.21007 | 0.20826 | 0.20935 | 0.20766 | 0 |
| Initial reports | 246 | 0.21411 | 0.18426 | 0.19057 | 0.19131 | 1,292 |
| Follow-up reports | 128 | 0.23697 | 0.20975 | 0.22482 | 0.21422 | 39 |
| No team PDF | 124 | 0.25042 | 0.20380 | 0.21105 | 0.21037 | 274 |
| One PDF delivered | 163 | 0.20722 | 0.19504 | 0.20628 | 0.20065 | 302 |
| Two PDFs delivered | 87 | 0.18663 | 0.17026 | 0.18233 | 0.18034 | 669 |
| At least one delivered | 250 | 0.19942 | 0.18814 | 0.19794 | 0.19358 | 403 |
| One PDF before OCR | 178 | 0.20021 | 0.19270 | 0.20220 | 0.19590 | 155 |
| Two PDFs before OCR | 72 | 0.19018 | 0.17184 | 0.18743 | 0.18785 | 2,444 |
| Two in wider index | 90 | 0.18588 | 0.17112 | 0.18389 | 0.18093 | 575 |

For each of 10,000 resamples, draw all 237 game dates with replacement once. Use the same draw across forecasts, both references and all 15 overlapping groups. Subtract losses before aggregating by date. A probability change within four units of double-precision machine epsilon counts as identical. This removes numerical artifacts from conversions to log odds and back. Take the 95th percentile of the largest absolute centered change divided by its bootstrap standard deviation. This simultaneous cutoff (4.86) follows the multiple-comparison principle in [Romano and Wolf](https://www.ssc.wisc.edu/~bhansen/718/RomanoWolf2005.pdf). Repeat over 38 calendar weeks as a sensitivity check.

On the full priced schedule even the lowest score selected on DEV (.202316) trailed the market (.201416). The gap was +.000899 (simultaneous 95% interval −.006349 to +.008148). On the 720 priced games with three reports, the DEV minimum trailed the market by .000769 (−.010691 to +.012229).

No forecast had a simultaneous date interval entirely below zero against either reference in any group. Resampling Monday-based weeks gave eight such comparisons with lineups, all in the three overlapping groups with two PDFs, and none with the market. The moneyline itself scored .18785 on games with two delivered PDFs before OCR. Lower absolute scores there can reflect easier games. The adjustment covers the displayed forecasts conditional on their fits. Earlier development decisions and future distribution shifts still require an independent evaluation.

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

On the 72 games with both PDFs supplied, the guided forecast changed Brier by -0.00329 against lineups (simultaneous 95% interval -0.00727 to +0.00068) and -0.00371 against the market (-0.03399 to +0.02657). Excluding one of 28 clubs at a time from scoring leaves changes against lineups from -0.00395 to -0.00266.

The guided forecast reduced total error against lineups in 20 of 24 Monday-based weeks. Moving the week boundary through all seven weekdays gives a simultaneous interval entirely below zero in 0 of seven cases. The date analysis remains primary. The scouts-only target scores 0.18411 versus 0.18414 for the guided target on those 72 games. This comparison cannot attribute the improvement to the postmortem.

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

Choosing on 2022–23 selected lineups with confidence and disagreement, scoring 0.20457 on all priced DEV. The full coverage and confidence gate changed Brier by +0.00017 (-0.00051 to +0.00084) against lineups there. A favorable result on the two-PDF group does not establish a market advantage. The wider eight-group scorecard screen gives a simultaneous interval of -0.01024 to +0.00186 against lineups and -0.02848 to +0.02602 against the market on the 90 games. Week blocking gives an interval below zero against lineups with 0 of seven starting weekdays.

**Does the sample explain the gain?** On all 90 two-PDF games, the article model read the shared pregame preview. Of these previews, 88 came from Field Level Media. Match each game to a different game without two PDFs in the wider index, using only the same season, pregame lineup strength, rest, rotation changes, absences and calendar date. Try matching with and without a preference for the same club in the same home or away role. In the last row, also require three scout reports. Every comparison game also has a shared preview.

Compare the lineup blend that uses only confidence and disagreement. It receives no publication counts. Changes are relative to lineups on each set. The last column subtracts the matched change from the two-PDF change. Resample 167 game dates together, keeping matches fixed and adjusting across 42 contrasts.

| Comparison | Same club and role | Mean probability gap | Mean days apart | Two PDFs | Matched | Difference and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prefer same club | 90 | 3.7% | 18.9 | -0.00348 | +0.00065 | -0.00413 (-0.00815, -0.00011) |
| Ignore club | 17 | 2.3% | 13.6 | -0.00348 | -0.00136 | -0.00212 (-0.00577, +0.00154) |
| Require reports | 84 | 5.5% | 24.1 | -0.00348 | +0.00028 | -0.00376 (-0.00785, +0.00032) |

On the 72 games where both PDFs were supplied to the scouts, matching by club gives -0.00424 (-0.00851, +0.00004). The sensitivity to matching and the gains without access to the publications make this poor evidence that the PDF content caused the improvement.

### Can observable basketball skills teach the reader? 1,072 TRAIN triples

Use the same article and 17 measurements to predict four advantages. Compare Claude’s descriptions with measured gaps in the box scores. For the 2022–23 check, start with the 707 earlier games with reports, then train on 11,967 earlier games with complete boxes. The table shows R² on the subsequent TRAIN season against the earlier average. The shuffled control keeps all four labels together within season and strength group.

| Supervision | Shooting | Ball security | Offensive rebounding | Foul pressure |
| --- | ---: | ---: | ---: | ---: |
| Qwen4, matched games | 12.1% | 9.1% | 10.1% | 2.4% |
| Qwen4, all available | 12.2% | 13.6% | 10.4% | 3.4% |
| Qwen4, reassigned | 6.5% | 0.6% | -1.3% | -0.6% |
| BGE, all available | 12.9% | 13.1% | 11.4% | 3.2% |
| Card alone, all available | 14.4% | 14.3% | 11.8% | 4.7% |

For DEV, the skill targets cover 13,197 earlier games. Keep every one of the 13,208 outcomes for the lineup correction, including 11 without all four labels. Use frozen article features and a ridge model fitted with the same landmark games. Omit each TRAIN season before predicting its features. On 1,789 priced games the Qwen4 skill correction scores 0.20433 alone, 0.20492 with predicted guidance and 0.20438 with predicted scouts. The scores with the card alone and guided labels are 0.20495 across the league and 0.20186 on games with three reports.

**Learn when to use the correction.** Start with lineups or the BGE article forecast. Each network allocates weight to that base and two Qwen4 corrections combining measured skills with the predicted guided column or the predicted scouts. It learns from confidence, disagreement, source count, document length and PDF count. Each earlier TRAIN month uses only previous months, starting at the base forecast. The last 1,230 TRAIN games set the weights for DEV. The switch uses the guided correction whenever the wider index has both PDFs and BGE otherwise. That rule was suggested by DEV and excluded from model selection. PDF status can select a type of game even when no reader sees the PDF itself.

| Group | Games | Lineups | Guided | Scouts | Lineup blend | BGE | BGE blend | Switch | Price |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier TRAIN | 1,228 | 0.22120 | 0.22157 | 0.22165 | 0.22130 | 0.22129 | 0.22153 | 0.22118 | 0.21737 |
| Earlier TRAIN, two PDFs | 44 | 0.16082 | 0.15622 | 0.15905 | 0.15966 | 0.16008 | 0.16090 | 0.15622 | 0.16787 |
| All priced DEV | 1,789 | 0.20422 | 0.20492 | 0.20438 | 0.20425 | 0.20340 | 0.20366 | 0.20328 | 0.20142 |
| Three reports | 374 | 0.20229 | 0.20177 | 0.20231 | 0.20194 | 0.20113 | 0.20165 | 0.20057 | 0.19915 |
| Two PDFs supplied | 72 | 0.18743 | 0.18443 | 0.18513 | 0.18534 | 0.18662 | 0.18449 | 0.18443 | 0.18785 |
| Two in wider index | 90 | 0.18389 | 0.18129 | 0.18125 | 0.18155 | 0.18361 | 0.18134 | 0.18129 | 0.18093 |
| Other DEV | 1,699 | 0.20530 | 0.20617 | 0.20560 | 0.20546 | 0.20445 | 0.20484 | 0.20445 | 0.20250 |

On the 90 games with both PDFs in the wider index the lineup blend gave 29.7% to lineups, 9.6% to the guided correction and 60.7% to the scout correction. The Brier changes were -0.00234 (-0.00448 to -0.00020) against lineups, +0.00062 (-0.01468 to +0.01591) against price, and +0.00002 (-0.00033 to +0.00037) versus reassigning publication features on TRAIN. These 95% date intervals cover the 45 comparisons within each group. They exclude the broader search that drew attention to these games.

Choosing on 2022–23 selected lineups, scoring 0.20422 on all priced DEV. The full coverage and confidence gate changed Brier by +0.00003 (-0.00029 to +0.00036) against lineups there. A favorable result on the two-PDF group does not establish a market advantage. The wider eight-group scorecard screen gives a simultaneous interval of -0.00597 to +0.00128 against lineups and -0.02521 to +0.02645 against the market on the 90 games. Week blocking gives an interval below zero against lineups with 0 of seven starting weekdays.

**Does the sample explain the gain?** On all 90 two-PDF games, the article model read the shared pregame preview. Of these previews, 88 came from Field Level Media. Match each game to a different game without two PDFs in the wider index, using only the same season, pregame lineup strength, rest, rotation changes, absences and calendar date. Try matching with and without a preference for the same club in the same home or away role. In the last row, also require three scout reports. Every comparison game also has a shared preview.

Compare the lineup blend that uses only confidence and disagreement. It receives no publication counts. Changes are relative to lineups on each set. The last column subtracts the matched change from the two-PDF change. Resample 167 game dates together, keeping matches fixed and adjusting across 42 contrasts.

| Comparison | Same club and role | Mean probability gap | Mean days apart | Two PDFs | Matched | Difference and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Prefer same club | 90 | 3.7% | 18.9 | -0.00046 | +0.00077 | -0.00123 (-0.00335, +0.00089) |
| Ignore club | 17 | 2.3% | 13.6 | -0.00046 | -0.00016 | -0.00030 (-0.00270, +0.00209) |
| Require reports | 84 | 5.5% | 24.1 | -0.00046 | -0.00040 | -0.00006 (-0.00146, +0.00133) |

On the 72 games where both PDFs were supplied to the scouts, matching by club gives -0.00076 (-0.00288, +0.00137). The sensitivity to matching and the gains without access to the publications make this poor evidence that the PDF content caused the improvement.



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

### Can a separate network combine three independent forecasts? Qwen4 with 1,072 TRAIN triples

The three models train separately but use overlapping information. Lineups use player and team statistics. BGE estimates the three scouts’ judgments on four basketball topics. A logistic regression combines those estimates with 17 pregame measurements. Qwen4 uses pregame scouting reports when available and a preview otherwise. Fit the forecasts to all 13,208 TRAIN outcomes. The postmortems supervise writing on TRAIN only.

Train a combination network using the 1,230 predictions for 2022–23 made by earlier fits. Its inputs describe the predictions, how much they disagree, variation in estimated judgments, report availability and article length. Average five starts. On DEV it assigned 44.9% to lineups, 38.7% to the BGE forecast and 16.4% to Qwen. In the earlier check only, learn the weights through December 2022 and score the quoted games from January through April 2023.

| Model | Later TRAIN · 682 | Priced DEV · 1,789 | Reports · 374 | Other · 1,415 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.21001 | 0.20142 | 0.19915 | 0.20202 |
| Lineups | 0.21427 | 0.20422 | 0.20229 | 0.20473 |
| Imitate scouts from text alone | 0.24621 | 0.24881 | 0.24739 | 0.24919 |
| 17 measurements alone | 0.21350 | 0.20724 | 0.20550 | 0.20770 |
| Measurements and imitated judgments | 0.21392 | 0.20667 | 0.20461 | 0.20721 |
| Measurements and reassigned judgments | 0.21459 | 0.20657 | 0.20531 | 0.20690 |
| Qwen4 · postmortem teacher | 0.22372 | 0.21914 | 0.21536 | 0.22014 |
| Lineups and Qwen only | 0.21762 | 0.20738 | 0.20363 | 0.20837 |
| Fixed weights on three experts | 0.21529 | 0.20557 | 0.20334 | 0.20616 |
| Learned weights | 0.21636 | 0.20717 | 0.20332 | 0.20819 |
| Confidence and disagreement only | 0.21602 | 0.20603 | 0.20184 | 0.20714 |
| Shuffle quality information | 0.21540 | 0.20604 | 0.20652 | 0.20592 |
| Start with equal weights | 0.21669 | 0.20794 | 0.20282 | 0.20929 |
| Use pregame teacher | 0.21621 | 0.20727 | 0.20346 | 0.20828 |
| Forecast without writing | 0.21605 | 0.20832 | 0.20332 | 0.20964 |
| Adjust lineups using estimated judgments | 0.21447 | 0.20368 | 0.20128 | 0.20432 |
| Blend with adjusted lineup reader | 0.21817 | 0.20787 | 0.20483 | 0.20867 |

On matched DEV games the learned blend changed Brier by +0.00160 (-0.00045 to +0.00365) versus fixed weights, +0.00295 (+0.00037 to +0.00553) versus lineups and +0.00575 (+0.00132 to +0.01018) versus the market. Adding BGE estimates to the 17 measurements changed Brier by -0.00057 (-0.00139 to +0.00024). Intervals cover 27 comparisons jointly using resampled game dates. The last two rows reuse lineups inside the reader.

### Can a separate network combine three independent forecasts? Compact Qwen with 1,072 TRAIN triples

The three models train separately but use overlapping information. Lineups use player and team statistics. BGE estimates the three scouts’ judgments on four basketball topics. A logistic regression combines those estimates with 17 pregame measurements. Compact Qwen uses pregame scouting reports when available and a preview otherwise. Fit the forecasts to all 13,208 TRAIN outcomes. The postmortems supervise writing on TRAIN only.

Train a combination network using the 1,230 predictions for 2022–23 made by earlier fits. Its inputs describe the predictions, how much they disagree, variation in estimated judgments, report availability and article length. Average five starts. On DEV it assigned 49.4% to lineups, 50.2% to the BGE forecast and 0.4% to Qwen. In the earlier check only, learn the weights through December 2022 and score the quoted games from January through April 2023.

| Model | Later TRAIN · 682 | Priced DEV · 1,789 | Reports · 374 | Other · 1,415 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.21001 | 0.20142 | 0.19915 | 0.20202 |
| Lineups | 0.21427 | 0.20422 | 0.20229 | 0.20473 |
| Imitate scouts from text alone | 0.24621 | 0.24881 | 0.24739 | 0.24919 |
| 17 measurements alone | 0.21350 | 0.20724 | 0.20550 | 0.20770 |
| Measurements and imitated judgments | 0.21392 | 0.20667 | 0.20461 | 0.20721 |
| Measurements and reassigned judgments | 0.21459 | 0.20657 | 0.20531 | 0.20690 |
| Compact Qwen · postmortem teacher | 0.22101 | 0.20999 | 0.20749 | 0.21065 |
| Lineups and Qwen only | 0.21625 | 0.20615 | 0.20292 | 0.20700 |
| Fixed weights on three experts | 0.21379 | 0.20543 | 0.20340 | 0.20596 |
| Learned weights | 0.21512 | 0.20511 | 0.20365 | 0.20549 |
| Confidence and disagreement only | 0.21477 | 0.20534 | 0.20244 | 0.20611 |
| Shuffle quality information | 0.21411 | 0.20528 | 0.20297 | 0.20589 |
| Start with equal weights | 0.21592 | 0.20640 | 0.20354 | 0.20716 |
| Use pregame teacher | 0.21501 | 0.20510 | 0.20368 | 0.20548 |
| Forecast without writing | 0.21446 | 0.20507 | 0.20367 | 0.20544 |
| Adjust lineups using estimated judgments | 0.21447 | 0.20368 | 0.20128 | 0.20432 |
| Blend with adjusted lineup reader | 0.21771 | 0.20648 | 0.20485 | 0.20691 |

On matched DEV games the learned blend changed Brier by -0.00032 (-0.00133 to +0.00068) versus fixed weights, +0.00089 (-0.00093 to +0.00270) versus lineups and +0.00369 (-0.00013 to +0.00751) versus the market. Adding BGE estimates to the 17 measurements changed Brier by -0.00057 (-0.00138 to +0.00024). Intervals cover 27 comparisons jointly using resampled game dates. The last two rows reuse lineups inside the reader.

### Can the model anticipate the postmortem? Qwen4, 1,072 TRAIN teachers

This experiment uses Qwen4 as a frozen article encoder. The independent writer has a separate fit. Compare what each of the two Claude columns emphasized about shooting, turnovers, offensive rebounds and foul pressure. The second writer sees highlights chosen by the TRAIN postmortem, the first sees the same paragraphs without marks. Predict the difference in the four directional readings from pregame information. A game never receives a reconstruction from teachers in its own season. Fit a correction to the lineup forecast using all 13,208 TRAIN outcomes, including games without teachers. No teacher column is supplied at prediction time.

The second column measures recovery of the actual change on 365 games from 2022–23. Negative values mean that using the earlier mean would give a lower squared error. The other columns show Brier on all 1,789 priced DEV games. Reassign differences within comparable TRAIN games or add a prediction of the binary result instead as controls.

| Pregame reader | Change R² on TRAIN | Imitate scouts | Add predicted change | Add reassigned change | Add predicted winner |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen4 | -6.1% | 0.20415 | 0.20404 | 0.20403 | 0.20423 |
| 17 measurements | -4.4% | 0.20417 | 0.20422 | 0.20404 | 0.20417 |
| BGE + measurements | -5.8% | 0.20364 | 0.20340 | 0.20345 | 0.20371 |
| Qwen4 + measurements | -7.2% | 0.20426 | 0.20420 | 0.20422 | 0.20425 |
| Both + measurements | -6.2% | 0.20402 | 0.20388 | 0.20405 | 0.20403 |

The 2022–23 selection was the unchanged lineup forecast (0.20422 on priced DEV). With the frozen Qwen4 encoder, adding the predicted change moved Brier by -0.00011 (-0.00065 to +0.00043). With BGE and measurements, adding the predicted change moved Brier by -0.00024 (simultaneous 95% interval -0.00089 to +0.00041). Lineups scored 0.20422 and the moneyline scored 0.20142. These comparisons concern the teacher’s emphasis. They do not establish that the selected arguments caused a win.

### Can the model anticipate the postmortem? Compact Qwen, 1,072 TRAIN teachers

This experiment uses Compact Qwen as a frozen article encoder. The independent writer has a separate fit. Compare what each of the two Claude columns emphasized about shooting, turnovers, offensive rebounds and foul pressure. The second writer sees highlights chosen by the TRAIN postmortem, the first sees the same paragraphs without marks. Predict the difference in the four directional readings from pregame information. A game never receives a reconstruction from teachers in its own season. Fit a correction to the lineup forecast using all 13,208 TRAIN outcomes, including games without teachers. No teacher column is supplied at prediction time.

The second column measures recovery of the actual change on 365 games from 2022–23. Negative values mean that using the earlier mean would give a lower squared error. The other columns show Brier on all 1,789 priced DEV games. Reassign differences within comparable TRAIN games or add a prediction of the binary result instead as controls.

| Pregame reader | Change R² on TRAIN | Imitate scouts | Add predicted change | Add reassigned change | Add predicted winner |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen | -5.8% | 0.20449 | 0.20473 | 0.20433 | 0.20438 |
| 17 measurements | -4.4% | 0.20417 | 0.20422 | 0.20404 | 0.20417 |
| BGE + measurements | -5.8% | 0.20364 | 0.20340 | 0.20345 | 0.20371 |
| Compact Qwen + measurements | -7.7% | 0.20452 | 0.20496 | 0.20457 | 0.20448 |
| Both + measurements | -6.7% | 0.20400 | 0.20396 | 0.20403 | 0.20403 |

The 2022–23 selection was document layout with the predicted change (0.20363 on priced DEV). With the frozen Compact Qwen encoder, adding the predicted change moved Brier by +0.00023 (-0.00043 to +0.00089). With BGE and measurements, adding the predicted change moved Brier by -0.00024 (simultaneous 95% interval -0.00093 to +0.00045). Lineups scored 0.20422 and the moneyline scored 0.20142. These comparisons concern the teacher’s emphasis. They do not establish that the selected arguments caused a win.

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
| Qwen4 with expanded training | All priced | 0.20454 | 0.20594 | 0.20616 | 0.20717 | 0.20567 | 0.20142 |
| Qwen4 with expanded training | With reports | 0.20217 | 0.20290 | 0.20288 | 0.20367 | 0.20271 | 0.19915 |
| Qwen4 with expanded training | Additional reports | 0.21946 | 0.21869 | 0.21781 | 0.21712 | 0.21862 | 0.21422 |
| Compact Qwen | All priced | 0.20454 | 0.20501 | 0.20502 | 0.20489 | 0.20485 | 0.20142 |
| Compact Qwen | With reports | 0.20217 | 0.20269 | 0.20251 | 0.20197 | 0.20251 | 0.19915 |
| Compact Qwen | Additional reports | 0.21946 | 0.21929 | 0.21895 | 0.21869 | 0.21932 | 0.21422 |
| Compact Qwen with expanded training | All priced | 0.20454 | 0.20501 | 0.20499 | 0.20554 | 0.20484 | 0.20142 |
| Compact Qwen with expanded training | With reports | 0.20217 | 0.20259 | 0.20241 | 0.20224 | 0.20244 | 0.19915 |
| Compact Qwen with expanded training | Additional reports | 0.21946 | 0.21911 | 0.21886 | 0.21827 | 0.21920 | 0.21422 |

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
| Qwen4 · 1,072 | Additional DEV | 128 | +0.01356 | 0.01408 | -0.00321 | 0.00101 | 0.22256 | 0.22482 | 0.21422 |
| Qwen4 · 1,072 | All DEV reports | 374 | +0.00081 | 0.01388 | +0.00150 | 0.00085 | 0.20517 | 0.20229 | 0.19915 |
| Qwen4 · 1,072 | All priced DEV | 1,789 | -0.00369 | 0.01123 | +0.00031 | 0.00018 | 0.20590 | 0.20422 | 0.20142 |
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
| Compact Qwen · 1,072 | Additional DEV | 128 | +0.00945 | 0.00457 | -0.00321 | 0.00101 | 0.22196 | 0.22482 | 0.21422 |
| Compact Qwen · 1,072 | All DEV reports | 374 | -0.00063 | 0.00457 | +0.00150 | 0.00085 | 0.20312 | 0.20229 | 0.19915 |
| Compact Qwen · 1,072 | All priced DEV | 1,789 | -0.00137 | 0.00440 | +0.00031 | 0.00018 | 0.20510 | 0.20422 | 0.20142 |
| Compact Qwen · 646 | Earlier TRAIN | 5,811 | +0.00570 | 0.00916 | -0.00006 | 0.00020 | 0.21722 | 0.21799 | 0.21092 |
| Compact Qwen · 646 | TRAIN with reports | 455 | +0.00655 | 0.00784 | -0.00075 | 0.00261 | 0.22239 | 0.22318 | 0.21952 |
| Compact Qwen · 646 | All priced DEV | 1,789 | -0.00123 | 0.00448 | +0.00058 | 0.00020 | 0.20516 | 0.20422 | 0.20142 |
| Compact Qwen · 646 | Reports | 246 | -0.00613 | 0.00512 | +0.00422 | 0.00144 | 0.19375 | 0.19057 | 0.19131 |
| Compact Qwen · 646 | Zero PDFs | 90 | -0.00641 | 0.00561 | +0.00108 | 0.00115 | 0.20507 | 0.19963 | 0.20059 |
| Compact Qwen · 646 | One PDF | 117 | -0.00606 | 0.00523 | +0.00691 | 0.00173 | 0.19863 | 0.19698 | 0.19611 |
| Compact Qwen · 646 | Two PDFs | 39 | -0.00569 | 0.00367 | +0.00337 | 0.00126 | 0.15296 | 0.15042 | 0.15546 |

Qwen4 · 1,072 TRAIN triples. The PDF-specific blend changed Brier by +0.00168 against lineups (-0.00013 to +0.00349). Recalibration gave 0.20508. Using one set of weights gave 0.20561. Adding the direct scout adjustment gave 0.20625. Qwen4 · 646 TRAIN triples. The PDF-specific blend changed Brier by +0.00117 against lineups (-0.00012 to +0.00247). Recalibration gave 0.20484. Using one set of weights gave 0.20530. Adding the direct scout adjustment gave 0.20541. Compact Qwen · 1,072 TRAIN triples. The PDF-specific blend changed Brier by +0.00088 against lineups (-0.00051 to +0.00227). Recalibration gave 0.20553. Using one set of weights gave 0.20511. Adding the direct scout adjustment gave 0.20538. Compact Qwen · 646 TRAIN triples. The PDF-specific blend changed Brier by +0.00094 against lineups (-0.00049 to +0.00237). Recalibration gave 0.20589. Using one set of weights gave 0.20508. Adding the direct scout adjustment gave 0.20522. Intervals use a simultaneous 95% date bootstrap for the 30 contrasts in each comparison. Recalibration fits an isotonic curve to earlier out-of-season predictions. The direct adjustment equals lineups until a prior season of reports is available.

### Compact Qwen and answer bias on 1,072 TRAIN triples

For each fit, ask the letter question on its own earlier TRAIN reports. The guided adapter’s average log odds for Home were -0.63, +1.05 and +1.15 for the fits with 360, 707 and 1,072 triples. Home won 206 of the 374 priced DEV games. Every row below asks before the model writes. The row labels describe training.

| Training | Home picks | Raw | Recenter | Calibrate | Standardize first | Four formats | Adjust head | Adjust lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 374 | 0.26752 | 0.24509 | 0.24785 | 0.24752 | 0.24831 | 0.20680 | 0.20177 |
| Guided | 374 | 0.28544 | 0.24351 | 0.24921 | 0.24625 | 0.24599 | 0.20685 | 0.20178 |
| Blind | 374 | 0.27834 | 0.24203 | 0.24879 | 0.24448 | 0.24406 | 0.20807 | 0.20206 |
| Guided · answer first | 374 | 0.24422 | 0.23992 | 0.25047 | 0.23322 | 0.23241 | 0.20707 | 0.20151 |

Adapt [contextual calibration](https://proceedings.mlr.press/v139/zhao21c.html) and [batch calibration](https://arxiv.org/abs/2309.17249) to a chronological forecast. Estimate a prompt’s center and scale exclusively from previous games using that fit. Recenter letter log odds around the home rate from all earlier TRAIN games. For the next two columns calibrate on 712 past forecasts with or without standardization. The last three columns learn from letters, team names, digits and yes/no questions. The guided correction changes lineup Brier by -0.00051 (simultaneous date interval -0.00316 to +0.00214).

### Qwen4 and answer bias on 1,072 TRAIN triples

For each fit, ask the letter question on its own earlier TRAIN reports. The guided adapter’s average log odds for Home were -0.33, -0.11 and +0.25 for the fits with 360, 707 and 1,072 triples. Home won 206 of the 374 priced DEV games. Every row below asks before the model writes. The row labels describe training.

| Training | Home picks | Raw | Recenter | Calibrate | Standardize first | Four formats | Adjust head | Adjust lineups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen | 168 | 0.31657 | 0.31154 | 0.23163 | 0.23219 | 0.22938 | 0.21653 | 0.20235 |
| Guided | 335 | 0.24052 | 0.24099 | 0.24980 | 0.23959 | 0.23263 | 0.23340 | 0.20289 |
| Blind | 356 | 0.23959 | 0.23855 | 0.25139 | 0.23582 | 0.23082 | 0.23558 | 0.20240 |
| Guided · answer first | 345 | 0.24662 | 0.23222 | 0.25659 | 0.23463 | 0.23024 | 0.22448 | 0.20247 |

Adapt [contextual calibration](https://proceedings.mlr.press/v139/zhao21c.html) and [batch calibration](https://arxiv.org/abs/2309.17249) to a chronological forecast. Estimate a prompt’s center and scale exclusively from previous games using that fit. Recenter letter log odds around the home rate from all earlier TRAIN games. For the next two columns calibrate on 712 past forecasts with or without standardization. The last three columns learn from letters, team names, digits and yes/no questions. The guided correction changes lineup Brier by +0.00060 (simultaneous date interval -0.00306 to +0.00425).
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

**Expanded coverage.** We repeated the check on all 3,512 additional reports from 2,284 games. Every reconstructed prompt included all the screened text for its role. We verified the source hashes and cutoffs. Of 5,966,403 tokens across 3,854 source entries, 5,281,002 came after token 184. We selected comparison reports within each expansion separately. Three games had no other game in their season with the same preview availability, so we matched them on role and season alone.

| Split and scout coverage | Reports with later text | Phrase | Other games | Decimal | Other games |
| --- | ---: | ---: | ---: | ---: | ---: |
| TRAIN · One PDF, three scouts | 786 | 64.4% | 44.0% | 14.8% | 2.2% |
| DEV · One PDF, three scouts | 1,039 | 69.3% | 43.6% | 21.0% | 2.5% |
| TRAIN · Matchup scout only | 583 | 47.3% | 13.9% | 15.3% | 0.1% |
| DEV · Matchup scout only | 1,070 | 51.4% | 12.4% | 15.9% | 0.2% |

The scouts often repeated details from later in a document. The [full-schedule comparison](#how-does-the-expanded-forecast-perform-on-the-full-schedule) found little improvement in win forecasts from the new text.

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
| Expanded fit with restored documents | Additional DEV | 128 | 0.21993 | 0.22256 | 0.22188 | 0.22192 | 0.22317 | 0.22904 | 0.22482 | 0.21422 |
| Expanded fit with restored documents | Full paired DEV | 374 | 0.20749 | 0.20421 | 0.20478 | 0.20468 | 0.20462 | 0.20163 | 0.20229 | 0.19915 |
| Expanded fit with restored documents | All priced DEV | 1,789 | 0.20999 | 0.20462 | 0.20474 | 0.20472 | 0.20536 | 0.20408 | 0.20422 | 0.20142 |

With the expanded fit with restored documents, the two-way model changed Brier against lineups by +0.00192 (simultaneous 95% date interval -0.00210 to +0.00593). The guided three-way model changed Brier against prices by +0.00553 over 374 paired games (simultaneous 95% date interval -0.00443 to +0.01548).

**Qwen4 with a separate combination network.** For the original fit, insert only the new DEV inputs. Verify that all earlier forecasts are unchanged. The writer learns from postmortem-guided columns. The two-way network combines its probabilities with lineups. The three-way networks also see lineups corrected by the four basketball topics. They compare writers trained on pregame versus guided columns. Train the global network on every earlier forecast and the others on earlier games with scouting reports.

| Training | Priced cases | Games | Writer | Two-way | Three-way pregame | Three-way guided | Guided global | Four topics | Lineups | Market |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original fit | Additional DEV | 128 | 0.22294 | 0.22532 | 0.22089 | 0.22255 | 0.22328 | 0.22891 | 0.22482 | 0.21422 |
| Original fit | Full paired DEV | 374 | 0.21161 | 0.20444 | 0.20778 | 0.20401 | 0.20325 | 0.20187 | 0.20229 | 0.19915 |
| Original fit | All priced DEV | 1,789 | 0.21734 | 0.20467 | 0.20537 | 0.20458 | 0.20542 | 0.20413 | 0.20422 | 0.20142 |
| Expanded fit with restored documents | Additional DEV | 128 | 0.22533 | 0.22141 | 0.22153 | 0.22182 | 0.21969 | 0.22904 | 0.22482 | 0.21422 |
| Expanded fit with restored documents | Full paired DEV | 374 | 0.21536 | 0.20495 | 0.20692 | 0.20786 | 0.20556 | 0.20163 | 0.20229 | 0.19915 |
| Expanded fit with restored documents | All priced DEV | 1,789 | 0.21914 | 0.20477 | 0.20519 | 0.20538 | 0.20618 | 0.20408 | 0.20422 | 0.20142 |

With the expanded fit with restored documents, the two-way model changed Brier against lineups by +0.00265 (simultaneous 95% date interval -0.00706 to +0.01237). The guided three-way model changed Brier against prices by +0.00871 over 374 paired games (simultaneous 95% date interval -0.00380 to +0.02123).

### Can Compact Qwen read team strength from the scouts?

Use [distillation with training-only information](https://arxiv.org/abs/1511.03643) to separate two questions. Can a language representation recover a measured difference in team strength? Can that improve a win forecast? Give the report reader a continuous TRAIN target computed from opponent-adjusted form and rest. The target uses no price and no lineup network forecast. At inference, read the text before the numerical card. The prompt-end control includes the card. Compare earlier-season fits on 365 TRAIN triples with the fit on all 1,072 TRAIN triples evaluated on 375 DEV games.

| Reader | Earlier TRAIN | DEV | DEV AUC | Home picks / 375 |
| --- | ---: | ---: | ---: | ---: |
| End of reports | 0.24329 | 0.24765 | 0.513 | 368 |
| End of prompt with numerical card | 0.24269 | 0.23597 | 0.636 | 323 |
| Teach strength at end of reports | 0.24463 | 0.24595 | 0.556 | 374 |
| Pool unmarked paragraphs | 0.24377 | 0.24501 | 0.548 | 328 |
| Teach strength from paragraphs | 0.24358 | 0.24442 | 0.567 | 347 |
| Reassign strength by season | 0.24356 | 0.24803 | 0.493 | 371 |
| Learn teacher emphasis as well | 0.24326 | 0.24526 | 0.560 | 370 |
| Fixed blend with lineups | 0.22190 | 0.20219 | 0.746 | 219 |
| Separate combination network | 0.22598 | 0.21186 | 0.711 | 240 |
| Combine after learning emphasis | 0.22737 | 0.21000 | 0.718 | 236 |

On DEV, predicting strength from the paragraphs changed mean squared error by -0.00282 against the training mean (-0.00454 to -0.00110). Switching from binary to continuous targets changed win Brier by -0.00059 using the same paragraphs (-0.00979 to +0.00861). These are separate simultaneous 95% date intervals for the two questions.

### Can Qwen4 read team strength from the scouts?

Use [distillation with training-only information](https://arxiv.org/abs/1511.03643) to separate two questions. Can a language representation recover a measured difference in team strength? Can that improve a win forecast? Give the report reader a continuous TRAIN target computed from opponent-adjusted form and rest. The target uses no price and no lineup network forecast. At inference, read the text before the numerical card. The prompt-end control includes the card. Compare earlier-season fits on 365 TRAIN triples with the fit on all 1,072 TRAIN triples evaluated on 375 DEV games.

| Reader | Earlier TRAIN | DEV | DEV AUC | Home picks / 375 |
| --- | ---: | ---: | ---: | ---: |
| End of reports | 0.24331 | 0.24980 | 0.524 | 342 |
| End of prompt with numerical card | 0.24446 | 0.24094 | 0.607 | 344 |
| Teach strength at end of reports | 0.24523 | 0.24558 | 0.549 | 354 |
| Pool unmarked paragraphs | 0.24553 | 0.24490 | 0.572 | 327 |
| Teach strength from paragraphs | 0.24350 | 0.24218 | 0.606 | 343 |
| Reassign strength by season | 0.24477 | 0.24777 | 0.507 | 368 |
| Learn teacher emphasis as well | 0.24334 | 0.24486 | 0.573 | 364 |
| Fixed blend with lineups | 0.22200 | 0.20215 | 0.746 | 219 |
| Separate combination network | 0.22560 | 0.21178 | 0.712 | 217 |
| Combine after learning emphasis | 0.23124 | 0.20813 | 0.724 | 233 |

On DEV, predicting strength from the paragraphs changed mean squared error by -0.00552 against the training mean (-0.00734 to -0.00370). Switching from binary to continuous targets changed win Brier by -0.00271 using the same paragraphs (-0.01135 to +0.00592). These are separate simultaneous 95% date intervals for the two questions.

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
| 1,072 | 2022–23 TRAIN | 365 | 0.22692 | 0.22254 | 0.22856 | 0.22720 | 0.22955 | 0.22224 | 0.22380 | — |
| 1,072 | Priced reports | 374 | 0.20201 | 0.19917 | 0.20139 | 0.20137 | 0.20247 | 0.19923 | 0.20056 | 0.19915 |
| 1,072 | Additional | 128 | 0.22618 | 0.21598 | 0.21884 | 0.22219 | 0.21485 | 0.21882 | 0.21609 | 0.21422 |
| 1,072 | Two PDFs read | 87 | 0.17781 | 0.18197 | 0.18329 | 0.18024 | 0.18877 | 0.17991 | 0.18084 | 0.18034 |
| 1,072 | All priced | 1,789 | 0.20416 | 0.20357 | 0.20403 | 0.20403 | 0.20426 | 0.20358 | 0.20386 | 0.20142 |

**646 TRAIN triples.** Fit on 459 earlier forecasts. The five-way network gave the writer 47.3% weight on average. Compare the player blend plus readings with the moneyline over 38 weeks. The difference was -0.00231 (-0.01690 to +0.01228). It favored the model after dropping each team’s games in 29 of 30 cases, including a change of -0.00322 without Cleveland. Weighting clubs equally gave -0.00452. Against the market the difference was +0.00177 (-0.01579 to +0.01933) in 2023–24 and -0.01275 (-0.03999 to +0.01449) in the first part of 2024–25. Against the same blend without text the differences were -0.00431 (-0.01208 to +0.00346) and +0.00274 (-0.00654 to +0.01201). The incremental text effect on the 63 matched two-PDF cases relative to their controls was +0.00426 (-0.01921 to +0.02773). Intervals jointly cover these comparisons and resample weeks within each season. The team exclusions overlap.

**1,072 TRAIN triples.** Fit on 712 earlier forecasts. The five-way network gave the writer 30.1% weight on average. Compare the player blend plus readings with the moneyline over 38 weeks. The difference was +0.00224 (-0.01218 to +0.01667). It favored the model after dropping each team’s games in 1 of 30 cases, including a change of +0.00138 without Cleveland. Weighting clubs equally gave -0.00223. Against the market the difference was +0.00552 (-0.01069 to +0.02173) in 2023–24 and -0.00616 (-0.03681 to +0.02449) in the first part of 2024–25. Against the same blend without text the differences were -0.00056 (-0.00855 to +0.00744) and +0.00933 (-0.00155 to +0.02021). The incremental text effect on the 77 matched two-PDF cases relative to their controls was +0.00088 (-0.01760 to +0.01937). Intervals jointly cover these comparisons and resample weeks within each season. The team exclusions overlap.

**Earlier-game diagnostic.** We [registered this diagnostic](https://github.com/TommySini/nba-deep-learning-forecasting/blob/7d3b1e8de0af97a485d1ebacbd73d4e8a17cdbc8/docs/autoresearch.md#does-the-same-report-help-a-different-statistical-model) for the same 251 priced, earlier TRAIN games before scoring the new reports. This uses a separate family from the two preceding checks. The original published TRAIN outcomes were available to earlier model searches. Treat this as a check on new evidence, with no claim of independent game outcomes. Use the three ratings selected on older seasons, blended with the shooting-adjusted lineup network by the existing gate. Transport the fixed scout and paragraph adjustment unchanged. Add the difference between the locked paragraph forecast and its shooting baseline to the blend, then clip to 0.005 through 0.995. Compare against the unchanged blend, the original adjusted forecast and the price, jointly resampling dates. The plan fingerprint is `e20b3916367ddf60a47cd7a2dac7307778d597a6efb97dca0cc286fa44bf5446`. The player blend scored 0.22317 on 251 games. With both readings it scored 0.22739, a change of +0.00421 (-0.00415 to +0.01257). The original adjusted forecast scored 0.22835 and the price scored 0.22249.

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
| 1,072 | Moneyline | — | — | — | 0.20142 | 0.19915 | 0.20202 | 0.21422 | 0.18034 |
| 1,072 | Lineups | 0.22104 | 0.22295 | 0.20413 | 0.20422 | 0.20229 | 0.20473 | 0.22482 | 0.18233 |
| 1,072 | Article only | 0.22114 | 0.22397 | 0.20334 | 0.20340 | 0.20113 | 0.20400 | 0.22249 | 0.18181 |
| 1,072 | Article and team notes | 0.22133 | 0.22415 | 0.20368 | 0.20375 | 0.20130 | 0.20440 | 0.22253 | 0.18166 |
| 1,072 | Both readings, otherwise lineups | 0.22271 | 0.22856 | 0.20400 | 0.20403 | 0.20139 | 0.20473 | 0.21884 | 0.18329 |
| 1,072 | Player blend | 0.22085 | 0.22254 | 0.20328 | 0.20330 | 0.19917 | 0.20440 | 0.21598 | 0.18197 |
| 1,072 | Player blend with both readings | 0.22263 | 0.22856 | 0.20374 | 0.20377 | 0.20139 | 0.20440 | 0.21884 | 0.18329 |
| 1,072 | Shooting with both readings | 0.22215 | 0.22692 | 0.20382 | 0.20390 | 0.20201 | 0.20440 | 0.22618 | 0.17781 |
| 1,072 | Projected minutes with both readings | 0.22293 | 0.22955 | 0.20400 | 0.20399 | 0.20247 | 0.20440 | 0.21485 | 0.18877 |
| 1,072 | Mean of shooting and player variants | 0.22223 | 0.22720 | 0.20371 | 0.20376 | 0.20137 | 0.20440 | 0.22219 | 0.18024 |
| 1,072 | Qwen4 writer | 0.22269 | 0.22874 | 0.20529 | 0.20538 | 0.20908 | 0.20440 | 0.22100 | 0.18586 |
| 1,072 | Require two PDFs | 0.22232 | 0.22749 | 0.20376 | 0.20383 | 0.20168 | 0.20440 | 0.22177 | 0.18329 |
| 1,072 | Require 250 words per team | 0.22240 | 0.22776 | 0.20371 | 0.20378 | 0.20145 | 0.20440 | 0.22043 | 0.18326 |
| 1,072 | Hold weights fixed | 0.22142 | 0.22445 | 0.20343 | 0.20347 | 0.19998 | 0.20440 | 0.21722 | 0.18094 |
| 1,072 | Learn from source quality | 0.22202 | 0.22648 | 0.20401 | 0.20408 | 0.20288 | 0.20440 | 0.22135 | 0.18157 |
| 1,072 | Also use disagreement | 0.22135 | 0.22422 | 0.20385 | 0.20390 | 0.20200 | 0.20440 | 0.22045 | 0.18174 |
| 1,072 | Shuffle TRAIN cues | 0.22242 | 0.22783 | 0.20358 | 0.20360 | 0.20061 | 0.20440 | 0.21701 | 0.18212 |

**646 TRAIN triples.** There are 247 earlier training games with reports and 72 priced DEV games where both PDF sources reached the scouts. Replacing the fallback on 1,415 games changes full-schedule Brier by -0.00062 (-0.00173 to +0.00050). The resulting difference from the market is +0.00105 (-0.00345 to +0.00554). Intervals jointly cover the strategies within each group using date resampling.

**1,072 TRAIN triples.** There are 365 earlier training games with reports and 87 priced DEV games where both PDF sources reached the scouts. Replacing the fallback on 1,415 games changes full-schedule Brier by -0.00026 (-0.00144 to +0.00092). The resulting difference from the market is +0.00235 (-0.00206 to +0.00676). Intervals jointly cover the strategies within each group using date resampling.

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
| 1,072 | Moneyline | — | 0.20142 | 0.20202 | 0.21495 | 0.19493 | 0.18458 |
| 1,072 | Keep the document reader | — | 0.20377 | 0.20440 | 0.21513 | 0.19851 | 0.18864 |
| 1,072 | Card only | 47.7% | 0.20405 | 0.20475 | 0.21577 | 0.19871 | 0.18914 |
| 1,072 | Card and preview | 49.6% | 0.20391 | 0.20457 | 0.21538 | 0.19865 | 0.18890 |
| 1,072 | Pool both issuers | 50.1% | 0.20391 | 0.20458 | 0.21545 | 0.19861 | 0.18874 |
| 1,072 | One issuer per example | 49.6% | 0.20391 | 0.20457 | 0.21545 | 0.19861 | 0.18876 |
| 1,072 | Text alone | 50.1% | 0.20368 | 0.20429 | 0.21484 | 0.19850 | 0.18835 |
| 1,072 | Source style alone with card and preview | 49.9% | 0.20394 | 0.20461 | 0.21545 | 0.19868 | 0.18895 |
| 1,072 | Reverse the team signal | 52.0% | 0.20398 | 0.20466 | 0.21546 | 0.19875 | 0.18911 |
| 1,072 | Shuffle teacher changes | 57.1% | 0.20375 | 0.20437 | 0.21530 | 0.19837 | 0.18849 |
| 1,072 | Half the change | — | 0.20383 | 0.20447 | 0.21528 | 0.19855 | 0.18869 |
| 1,072 | Reverse the change | — | 0.20371 | 0.20432 | 0.21489 | 0.19853 | 0.18863 |

**646 TRAIN triples.** The direction agreed on 57.1% of earlier TRAIN forecasts and 47.2% on DEV. Correlation with the full adjustment was -0.026 on DEV. Adding the estimated change to the document reader on the remaining 1,415 priced games changed Brier by +0.00014 (-0.00051 to +0.00080, joint date interval).

**1,072 TRAIN triples.** The direction agreed on 52.6% of earlier TRAIN forecasts and 49.6% on DEV. Correlation with the full adjustment was -0.034 on DEV. Adding the estimated change to the document reader on the remaining 1,415 priced games changed Brier by +0.00018 (-0.00035 to +0.00070, joint date interval).

### What do Qwen’s passage rankings learn?

Compare each marked passage with unmarked passages from the same report on later TRAIN games. Each game has equal weight. At prediction time, the selector sees only the three pregame reports. Removing format effects means subtracting the component of the hidden state predicted by paragraph length and position. The control reassigns the same number of highlights within each report.

| Selector · TRAIN triples | Later TRAIN games | All cues | Format only | Remove format | Control after removal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | 459 | 74.2% | 76.0% | 62.7% | 55.9% |
| Compact Qwen · 1,072 | 712 | 73.8% | 75.8% | 62.7% | 43.8% |
| Qwen4 · 646 | 459 | 77.8% | 76.0% | 64.1% | 58.0% |
| Qwen4 · 1,072 | 712 | 77.3% | 75.8% | 64.3% | 41.1% |

Adjust lineups with a ridge model fitted to earlier prediction errors. Compare pooling all paragraphs, weighting by layout, reassigning the teacher marks and using the predicted highlights. The network column instead blends an independent forecast from the highlighted text with lineups. All approaches fall back to lineups when the reports are absent. Count PDFs in the actual prompts. Each DEV row uses games with a price.

| Reader · TRAIN triples | DEV group | Games | Lineups | Pool | Layout | Reassigned | Highlights | Network | Price |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | Original | 246 | 0.19057 | 0.19348 | 0.19482 | 0.19059 | 0.19170 | 0.20125 | 0.19131 |
| Compact Qwen · 646 | Additional | 128 | 0.22482 | 0.22311 | 0.22621 | 0.22043 | 0.22300 | 0.23076 | 0.21422 |
| Compact Qwen · 646 | All priced reports | 374 | 0.20229 | 0.20362 | 0.20556 | 0.20080 | 0.20241 | 0.21135 | 0.19915 |
| Compact Qwen · 646 | Two PDFs read | 72 | 0.18743 | 0.18956 | 0.19224 | 0.18415 | 0.18541 | 0.20507 | 0.18785 |
| Compact Qwen · 646 | Full DEV | 1,789 | 0.20422 | 0.20450 | 0.20490 | 0.20391 | 0.20424 | 0.20611 | 0.20142 |
| Compact Qwen · 1,072 | Original | 246 | 0.19057 | 0.19244 | 0.19509 | 0.19012 | 0.19417 | 0.20912 | 0.19131 |
| Compact Qwen · 1,072 | Additional | 128 | 0.22482 | 0.22516 | 0.22658 | 0.22702 | 0.22408 | 0.22154 | 0.21422 |
| Compact Qwen · 1,072 | All priced reports | 374 | 0.20229 | 0.20364 | 0.20587 | 0.20275 | 0.20441 | 0.21337 | 0.19915 |
| Compact Qwen · 1,072 | Two PDFs read | 87 | 0.18233 | 0.18985 | 0.18305 | 0.18326 | 0.18495 | 0.19710 | 0.18034 |
| Compact Qwen · 1,072 | Full DEV | 1,789 | 0.20422 | 0.20450 | 0.20497 | 0.20431 | 0.20466 | 0.20653 | 0.20142 |
| Qwen4 · 646 | Original | 246 | 0.19057 | 0.19180 | 0.19203 | 0.19072 | 0.18935 | 0.19497 | 0.19131 |
| Qwen4 · 646 | Additional | 128 | 0.22482 | 0.22244 | 0.22923 | 0.22523 | 0.22205 | 0.22420 | 0.21422 |
| Qwen4 · 646 | All priced reports | 374 | 0.20229 | 0.20229 | 0.20476 | 0.20253 | 0.20054 | 0.20497 | 0.19915 |
| Qwen4 · 646 | Two PDFs read | 72 | 0.18743 | 0.18144 | 0.18568 | 0.18403 | 0.18295 | 0.19179 | 0.18785 |
| Qwen4 · 646 | Full DEV | 1,789 | 0.20422 | 0.20422 | 0.20473 | 0.20427 | 0.20385 | 0.20478 | 0.20142 |
| Qwen4 · 1,072 | Original | 246 | 0.19057 | 0.19260 | 0.19337 | 0.19421 | 0.19426 | 0.20132 | 0.19131 |
| Qwen4 · 1,072 | Additional | 128 | 0.22482 | 0.22540 | 0.23270 | 0.22727 | 0.22697 | 0.23307 | 0.21422 |
| Qwen4 · 1,072 | All priced reports | 374 | 0.20229 | 0.20382 | 0.20683 | 0.20552 | 0.20545 | 0.21218 | 0.19915 |
| Qwen4 · 1,072 | Two PDFs read | 87 | 0.18233 | 0.18190 | 0.18093 | 0.18715 | 0.18280 | 0.19403 | 0.18034 |
| Qwen4 · 1,072 | Full DEV | 1,789 | 0.20422 | 0.20454 | 0.20517 | 0.20489 | 0.20488 | 0.20629 | 0.20142 |

Changes in Brier from the highlight adjustment. The 95% intervals resample dates and cover the comparisons within each model and cohort jointly. Negative changes favor the highlighted text. The 128 are included in the 374.

| Reader · TRAIN triples | vs pool on 128 | vs pool on 374 | vs lineups on 374 | vs price on 374 |
| --- | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | -0.00011 (-0.01076 to +0.01055) | -0.00121 (-0.00671 to +0.00429) | +0.00012 (-0.00593 to +0.00618) | +0.00326 (-0.00827 to +0.01480) |
| Compact Qwen · 1,072 | -0.00107 (-0.01234 to +0.01019) | +0.00077 (-0.00514 to +0.00668) | +0.00212 (-0.00443 to +0.00867) | +0.00526 (-0.00661 to +0.01713) |
| Qwen4 · 646 | -0.00039 (-0.01366 to +0.01289) | -0.00175 (-0.00842 to +0.00492) | -0.00175 (-0.00825 to +0.00474) | +0.00139 (-0.01122 to +0.01400) |
| Qwen4 · 1,072 | +0.00158 (-0.01325 to +0.01641) | +0.00163 (-0.00570 to +0.00896) | +0.00316 (-0.00378 to +0.01011) | +0.00630 (-0.00634 to +0.01895) |

**Separate the text from the layout.** Reassign whole patterns of marked positions across TRAIN reports by the same scout in the same season, matching paragraph and highlight counts exactly. This preserves the overall frequency of highlighting the opening, closing and intermediate paragraphs. Refit the selector and the lineup correction 199 times. Count how many draws match or beat the original adjustment in each group. The fraction changed counts reports whose marked positions moved. These checks are exploratory.

| Reader · TRAIN triples | Changed | Later TRAIN | Original 246 | Added 128 | All 374 | Mean shuffled Brier on 374 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Compact Qwen · 646 | 61.1% | 199 | 0 | 0 | 0 | 0.20362 |
| Compact Qwen · 1,072 | 63.0% | 199 | 0 | 0 | 0 | 0.20510 |
| Qwen4 · 646 | 61.1% | 199 | 0 | 1 | 0 | 0.20285 |
| Qwen4 · 1,072 | 63.0% | 199 | 0 | 0 | 0 | 0.20753 |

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
| Compact Qwen / 1072 / forecast only | 0.20710 | 0.21068 | 0.00866 | 0.01323 | 0.01834 | 0.7348 | 0.933 |
| Compact Qwen / 1072 / pregame | 0.20755 | 0.21100 | 0.00783 | 0.01270 | 0.01691 | 0.7337 | 0.933 |
| Compact Qwen / 1072 / postmortem | 0.20749 | 0.21100 | 0.00810 | 0.01288 | 0.01647 | 0.7338 | 0.933 |
| Compact Qwen / 1072 / postmortem with lineups | 0.20421 | 0.20744 | 0.00414 | 0.00616 | 0.00714 | 0.7399 | 0.960 |
| Qwen4 / 1072 / forecast only | 0.22040 | 0.23412 | 0.01499 | 0.01867 | 0.02515 | 0.7362 | 0.926 |
| Qwen4 / 1072 / pregame | 0.21416 | 0.22524 | 0.01254 | 0.01694 | 0.02143 | 0.7363 | 0.927 |
| Qwen4 / 1072 / postmortem | 0.21536 | 0.22685 | 0.01265 | 0.01634 | 0.01930 | 0.7358 | 0.927 |
| Qwen4 / 1072 / postmortem with lineups | 0.20495 | 0.21093 | 0.00395 | 0.00525 | 0.01218 | 0.7384 | 0.939 |

**Compact Qwen · 646.** Changing only the teacher changed Brier by +0.00013 (-0.00054 to +0.00079), ten-bin calibration error by -0.00077 (-0.00609 to +0.00454) and AUC by -0.00014 (-0.00163 to +0.00134).

**Qwen4 · 646.** Changing only the teacher changed Brier by -0.00593 (-0.01215 to +0.00028), ten-bin calibration error by -0.00337 (-0.01856 to +0.01183) and AUC by +0.00052 (-0.00260 to +0.00364).

**Compact Qwen · 1072.** Changing only the teacher changed Brier by -0.00006 (-0.00037 to +0.00025), ten-bin calibration error by +0.00018 (-0.00150 to +0.00187) and AUC by +0.00012 (-0.00155 to +0.00178).

**Qwen4 · 1072.** Changing only the teacher changed Brier by +0.00120 (-0.00009 to +0.00248), ten-bin calibration error by -0.00060 (-0.00687 to +0.00567) and AUC by -0.00046 (-0.00341 to +0.00249).

Use [Jajal et al.](https://arxiv.org/pdf/2607.09921) as a guide to ten-bin diagnostics. We choose equal-width bins. For continuous forecasts, Brier equals base uncertainty plus calibration error minus resolution plus [the within-bin correction](https://empslocal.ex.ac.uk/people/staff/dbs202/publications/2008/stephenson-brier.pdf). The scorecard recomputes all four terms with both sets of weights. Resample entire dates in the paired group 10,000 times and recompute all three differences. The approximate 95% intervals cover 57 simultaneous comparisons in this diagnostic, conditional on the fitted forecasts. Sparse bins can inflate both calibration error and resolution. No probabilities were fitted to DEV.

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

### Compact Qwen · 1,072 TRAIN triples training choices

Adapt three elements from [Jajal et al.](https://arxiv.org/pdf/2607.09921) to NBA wins. Compare pregame and postmortem teachers, class balancing and soft labels in the same joint writing and forecasting objective. In the [merger study, section 4.2.2](https://arxiv.org/pdf/2607.09921), the authors use a price seven days after the forecast for training and decrease its weight as a deal progresses. The NBA experiment uses one forecast time per game. Its smoothed TRAIN label uses 70% of the observed outcome and 30% of the price at the pregame cutoff where available. Neither prices nor postmortem labels appear in prediction inputs. Weighted training balances the two outcomes and reweights columns in each batch. Repeated training retains every unique game and duplicates the rarer outcome separately for articles and report triples until counts match. The matched control duplicates random games within each route for the same number of extra steps.

| Teacher and recipe | DEV · 1,789 priced | DEV · 374 with reports | Equal class weight on those 374 | AUC on those 374 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.19915 | 0.20232 | 0.7553 |
| Lineups | 0.20422 | 0.20229 | 0.20538 | 0.7451 |
| Forecast only | 0.20991 | 0.20710 | 0.21068 | 0.7348 |
| Pregame · outcome | 0.21007 | 0.20755 | 0.21100 | 0.7337 |
| Pregame · smooth | 0.21143 | 0.20824 | 0.21435 | 0.7343 |
| Pregame · weighted | 0.21132 | 0.21093 | 0.20942 | 0.7336 |
| Pregame · weighted and smooth | 0.20934 | 0.20783 | 0.21000 | 0.7340 |
| Pregame · repeat | 0.21010 | 0.20813 | 0.20995 | 0.7345 |
| Pregame · random repeats | 0.21192 | 0.20925 | 0.21584 | 0.7334 |
| Pregame · repeat and smooth | 0.20923 | 0.20777 | 0.21045 | 0.7347 |
| Pregame · random repeats and smooth | 0.21149 | 0.20897 | 0.21546 | 0.7346 |
| Postmortem · outcome | 0.20999 | 0.20749 | 0.21100 | 0.7338 |
| Postmortem · smooth | 0.21142 | 0.20825 | 0.21449 | 0.7345 |
| Postmortem · weighted | 0.21139 | 0.21070 | 0.20928 | 0.7337 |
| Postmortem · weighted and smooth | 0.20935 | 0.20759 | 0.21013 | 0.7345 |
| Postmortem · repeat | 0.21008 | 0.20825 | 0.20984 | 0.7351 |
| Postmortem · random repeats | 0.21217 | 0.20938 | 0.21648 | 0.7340 |
| Postmortem · repeat and smooth | 0.20924 | 0.20789 | 0.21027 | 0.7347 |
| Postmortem · random repeats and smooth | 0.21176 | 0.20911 | 0.21607 | 0.7346 |
| Postmortem · highlighted phrases | 0.20992 | 0.20759 | 0.21027 | 0.7339 |
| Postmortem · shifted phrase weights | 0.20996 | 0.20765 | 0.21092 | 0.7336 |
| Selected model plus lineups | 0.20549 | 0.20294 | 0.20707 | 0.7432 |

Ordinary Brier is the primary metric. The class-balanced column gives home wins and away wins equal weight for comparison with the paper. With the ordinary outcome loss, the postmortem teacher changes Brier by -0.00006 versus the pregame teacher (simultaneous date interval -0.00032, +0.00021). For the postmortem writer, smoothing and weighting together change Brier by +0.00010 (-0.00186, +0.00206). Selection on 712 held-out TRAIN triples chose pregame · random repeats and smooth. The gate learned from earlier-season forecasts and put 30.9% on the chosen reader on average across DEV.

Use all 375 DEV report triples, including one without a price. For the postmortem teacher, compare the outcome target with the combined changes on the original sample (246 games, 0.20102 to 0.20074), the other priced games (128 games, 0.21993 to 0.22077) and every game with reports (375 games, 0.20740 to 0.20751). The table keeps the price comparison on matched games. For the other 1,419 DEV games the reader uses pregame inputs without the three reports.

**Apply the same calibration procedure to every choice.** First shift the home log odds to match the home-win frequency across the unique games used in each fit. Then fit an intercept and slope to 2,460 earlier predictions from 2021–22 and 2022–23. The first three scores use the same 374 report games. Rows below the two teachers use postmortem supervision.

| Method | Raw | Restore home rate | Calibrate | Calibrated on 1,789 priced DEV |
| --- | ---: | ---: | ---: | ---: |
| Forecast only | 0.20710 | 0.20717 | 0.20548 | 0.20962 |
| Pregame | 0.20755 | 0.20755 | 0.20577 | 0.20967 |
| Postmortem | 0.20749 | 0.20752 | 0.20569 | 0.20969 |
| Balanced | 0.21070 | 0.20759 | 0.20571 | 0.20969 |
| Smoothed | 0.20825 | 0.20747 | 0.20557 | 0.20935 |
| Both | 0.20759 | 0.20749 | 0.20558 | 0.20936 |
| Marked phrases | 0.20759 | 0.20749 | 0.20569 | 0.20969 |
| Shifted weights | 0.20765 | 0.20765 | 0.20578 | 0.20967 |
| Repeat minority outcome | 0.20825 | 0.20855 | 0.20589 | 0.20928 |
| Repeat at random | 0.20938 | 0.20830 | 0.20593 | 0.20955 |

After calibration the change from balancing was +0.00003 [-0.00023, +0.00029]. Emphasis on marked phrases versus shifted weights gave -0.00009 [-0.00066, +0.00048]. The simultaneous intervals use the expanded set of comparisons.

**Emphasizing the selected evidence.** Give six times the ordinary loss weight to tokens in four-token sequences found in highlighted paragraphs but absent from all other passages in that game. Shift the same weights within the column for a matched control. Preserve the extra opening and ending weights. Against this control, the change in guided writing loss on 712 held TRAIN games was +0.00121 (-0.00121 to +0.00364). Brier on the 374 priced DEV games changed by -0.00006 (-0.00119 to +0.00108).

Oversampling the rarer outcome with the smoothed target scored 0.20789 with the postmortem teacher. The equal-step random repeat control scored 0.20911. The difference was -0.00122 (simultaneous interval -0.00921, +0.00677). The forecast-only control scored 0.20710.

### Qwen4 · 1,072 TRAIN triples training choices

Adapt three elements from [Jajal et al.](https://arxiv.org/pdf/2607.09921) to NBA wins. Compare pregame and postmortem teachers, class balancing and soft labels in the same joint writing and forecasting objective. In the [merger study, section 4.2.2](https://arxiv.org/pdf/2607.09921), the authors use a price seven days after the forecast for training and decrease its weight as a deal progresses. The NBA experiment uses one forecast time per game. Its smoothed TRAIN label uses 70% of the observed outcome and 30% of the price at the pregame cutoff where available. Neither prices nor postmortem labels appear in prediction inputs. Weighted training balances the two outcomes and reweights columns in each batch.

| Teacher and recipe | DEV · 1,789 priced | DEV · 374 with reports | Equal class weight on those 374 | AUC on those 374 |
| --- | ---: | ---: | ---: | ---: |
| Moneyline | 0.20142 | 0.19915 | 0.20232 | 0.7553 |
| Lineups | 0.20422 | 0.20229 | 0.20538 | 0.7451 |
| Forecast only | 0.22885 | 0.22040 | 0.23412 | 0.7362 |
| Pregame · outcome | 0.21856 | 0.21416 | 0.22524 | 0.7363 |
| Pregame · smooth | 0.21611 | 0.21120 | 0.22033 | 0.7363 |
| Pregame · weighted | 0.21153 | 0.20846 | 0.21505 | 0.7369 |
| Pregame · weighted and smooth | 0.21332 | 0.20906 | 0.21692 | 0.7368 |
| Postmortem · outcome | 0.21914 | 0.21536 | 0.22685 | 0.7358 |
| Postmortem · smooth | 0.21533 | 0.21073 | 0.21974 | 0.7367 |
| Postmortem · weighted | 0.21113 | 0.20835 | 0.21443 | 0.7360 |
| Postmortem · weighted and smooth | 0.21333 | 0.20952 | 0.21759 | 0.7364 |
| Postmortem · highlighted phrases | 0.21862 | 0.21356 | 0.22424 | 0.7365 |
| Postmortem · shifted phrase weights | 0.22037 | 0.21588 | 0.22767 | 0.7358 |
| Selected model plus lineups | 0.20570 | 0.20249 | 0.20742 | 0.7444 |

Ordinary Brier is the primary metric. The class-balanced column gives home wins and away wins equal weight for comparison with the paper. With the ordinary outcome loss, the postmortem teacher changes Brier by +0.00120 versus the pregame teacher (simultaneous date interval +0.00005, +0.00234). For the postmortem writer, smoothing and weighting together change Brier by -0.00584 (-0.01196, +0.00028). Selection on 712 held-out TRAIN triples chose postmortem · shifted phrase weights. The gate learned from earlier-season forecasts and put 19.1% on the chosen reader on average across DEV.

Use all 375 DEV report triples, including one without a price. For the postmortem teacher, compare the outcome target with the combined changes on the original sample (246 games, 0.21017 to 0.20328), the other priced games (128 games, 0.22533 to 0.22152) and every game with reports (375 games, 0.21503 to 0.20930). The table keeps the price comparison on matched games. For the other 1,419 DEV games the reader uses pregame inputs without the three reports.

**Apply the same calibration procedure to every choice.** First shift the home log odds to match the home-win frequency across the unique games used in each fit. Then fit an intercept and slope to 2,460 earlier predictions from 2021–22 and 2022–23. The first three scores use the same 374 report games. Rows below the two teachers use postmortem supervision.

| Method | Raw | Restore home rate | Calibrate | Calibrated on 1,789 priced DEV |
| --- | ---: | ---: | ---: | ---: |
| Forecast only | 0.22040 | 0.20793 | 0.20550 | 0.20923 |
| Pregame | 0.21416 | 0.20741 | 0.20525 | 0.20959 |
| Postmortem | 0.21536 | 0.20801 | 0.20565 | 0.20949 |
| Balanced | 0.20835 | 0.20780 | 0.20556 | 0.20954 |
| Smoothed | 0.21073 | 0.20717 | 0.20521 | 0.20924 |
| Both | 0.20952 | 0.20718 | 0.20527 | 0.20912 |
| Marked phrases | 0.21356 | 0.20736 | 0.20530 | 0.20966 |
| Shifted weights | 0.21588 | 0.20782 | 0.20563 | 0.20973 |

After calibration the change from balancing was -0.00010 [-0.00056, +0.00036]. Emphasis on marked phrases versus shifted weights gave -0.00033 [-0.00124, +0.00058]. The simultaneous intervals use the expanded set of comparisons.

**Emphasizing the selected evidence.** Give six times the ordinary loss weight to tokens in four-token sequences found in highlighted paragraphs but absent from all other passages in that game. Shift the same weights within the column for a matched control. Preserve the extra opening and ending weights. Against this control, the change in guided writing loss on 712 held TRAIN games was +0.01600 (+0.01399 to +0.01802). Brier on the 374 priced DEV games changed by -0.00232 (-0.00433 to -0.00031).

### Does the forecast change after the model writes the column?

Hold each adapter fixed across all five drafts. The number next to the teacher is the count of TRAIN games with three reports. Sample five columns for each of the 375 DEV games, including the 129 outside the original comparison. Ask the same Home or Away question in both option orders before and after each column. Average the two log odds, then take the median over the five drafts. Use the direct answer for a rejected draft. The head is the separate numerical forecast from the adapter. The lineup columns use an adjustment to lineup log odds. Both that adjustment and the calibration use earlier TRAIN forecasts made by adapters fit only on preceding seasons. The original fit has 459 such forecasts and the expanded design uses 712. Hold the mapping fixed before and after writing. Use temperature 0.2 unless otherwise indicated. The medium setting starts at 0.65 for 48 tokens, falls to 0.55 and penalizes copied and repeated phrases. Grounded keeps those settings, lowers the preference for starting a number and rewards continuing a number from that game’s three reports. The preference applies only to the prose. The win questions and probability tokens are unchanged.

Brier on 374 priced games. Lineups score 0.20229, the market 0.19915. Completion counts only finished drafts that passed the screen. Intervals resample dates jointly over the comparisons for that writer. The separate decimal check measures where the model puts its probability mass on the first decimal digit. Average the bin midpoints using those weights, convert Away to Home and average the two answers. After writing, take the median of five. This diagnostic skips calibration.

| Model and teacher | Finished | Head | Direct | After | Calibrated direct | Calibrated after | Lineups direct | Lineups after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 98.5% | 0.23377 | 0.23959 | 0.24244 | 0.25139 | 0.25317 | 0.20221 | 0.20221 |
| Qwen4 · guided · 1,072 | 96.3% | 0.23111 | 0.24051 | 0.24100 | 0.24980 | 0.25140 | 0.20234 | 0.20247 |
| Qwen4 · guided · 646 | 95.9% | 0.22736 | 0.24735 | 0.23535 | 0.24918 | 0.24475 | 0.20229 | 0.20230 |
| Compact Qwen · pregame · 1,072 · medium | 93.0% | 0.20849 | 0.27714 | 0.25526 | 0.24875 | 0.24822 | 0.20224 | 0.20223 |
| Compact Qwen · pregame · 646 · medium | 88.6% | 0.20799 | 0.33930 | 0.31222 | 0.25558 | 0.25269 | 0.20285 | 0.20279 |
| Compact Qwen · pregame · 646 | 53.9% | 0.20799 | 0.33930 | 0.31218 | 0.25558 | 0.25250 | 0.20285 | 0.20285 |
| Compact Qwen · guided · 646 · grounded | 90.3% | 0.20816 | 0.30982 | 0.27971 | 0.24930 | 0.24814 | 0.20234 | 0.20217 |
| Compact Qwen · guided · 1,072 · medium | 85.0% | 0.20782 | 0.28446 | 0.25727 | 0.24919 | 0.24832 | 0.20226 | 0.20223 |
| Compact Qwen · guided · 646 · medium | 89.6% | 0.20816 | 0.30982 | 0.27987 | 0.24930 | 0.24821 | 0.20234 | 0.20224 |
| Compact Qwen · guided · 646 | 34.1% | 0.20816 | 0.30982 | 0.27834 | 0.24930 | 0.24801 | 0.20234 | 0.20226 |

- Qwen4 · pregame · 1,072 changed calibrated Brier by +0.00178 (-0.00021 to +0.00376). On the additional 128 priced games it went from 0.24930 to 0.24928. Asking for a decimal on the 374 priced games moved Brier from 0.21806 to 0.22382.
- Qwen4 · guided · 1,072 changed calibrated Brier by +0.00161 (-0.00128 to +0.00449). On the additional 128 priced games it went from 0.24855 to 0.24846. Asking for a decimal on the 374 priced games moved Brier from 0.21807 to 0.22496.
- Qwen4 · guided · 646 changed calibrated Brier by -0.00443 (-0.00858 to -0.00027). On the additional 128 priced games it went from 0.24791 to 0.24186. Asking for a decimal on the 374 priced games moved Brier from 0.21728 to 0.22264.
- Compact Qwen · pregame · 1,072 · medium changed calibrated Brier by -0.00053 (-0.00167 to +0.00060). On the additional 128 priced games it went from 0.24646 to 0.24591. Asking for a decimal on the 374 priced games moved Brier from 0.25100 to 0.25277.
- Compact Qwen · pregame · 646 · medium changed calibrated Brier by -0.00290 (-0.00580 to +0.00000). On the additional 128 priced games it went from 0.25214 to 0.24962. Asking for a decimal on the 374 priced games moved Brier from 0.24986 to 0.25089.
- Compact Qwen · pregame · 646 changed calibrated Brier by -0.00309 (-0.00590 to -0.00028). On the additional 128 priced games it went from 0.25214 to 0.24962. Asking for a decimal on the 374 priced games moved Brier from 0.24986 to 0.25035.
- Compact Qwen · guided · 646 · grounded changed calibrated Brier by -0.00116 (-0.00292 to +0.00061). On the additional 128 priced games it went from 0.24685 to 0.24618. Asking for a decimal on the 374 priced games moved Brier from 0.24947 to 0.24995.
- Compact Qwen · guided · 1,072 · medium changed calibrated Brier by -0.00087 (-0.00222 to +0.00048). On the additional 128 priced games it went from 0.24675 to 0.24606. Asking for a decimal on the 374 priced games moved Brier from 0.25079 to 0.25095.
- Compact Qwen · guided · 646 · medium changed calibrated Brier by -0.00108 (-0.00285 to +0.00069). On the additional 128 priced games it went from 0.24685 to 0.24620. Asking for a decimal on the 374 priced games moved Brier from 0.24947 to 0.24965.
- Compact Qwen · guided · 646 changed calibrated Brier by -0.00129 (-0.00306 to +0.00048). On the additional 128 priced games it went from 0.24685 to 0.24611. Asking for a decimal on the 374 priced games moved Brier from 0.24947 to 0.24961.

**Does the question matter?** After seeing the initial letter results, compare the same writer’s numerical response. Use the same earlier-season games, the same training cutoff and the same regularization to calibrate each answer format. The first difference is decimal minus letter before writing. The next is the change in the calibrated decimal after writing. The last two columns show the separate effect of using the decimal answer to adjust lineups. Fit every slope on earlier direct answers and keep it fixed across drafts. Each row has joint 95% date intervals across 12 numerical comparisons. A smaller Brier score is better.

| Model and teacher | Decimal before | Decimal after | Decimal minus letter | Change from writing | Lineups before | Lineups after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 0.22399 | 0.22638 | -0.02740 (-0.04136 to -0.01344) | +0.00239 (-0.00105 to +0.00583) | 0.20294 | 0.20267 |
| Qwen4 · guided · 1,072 | 0.22432 | 0.22744 | -0.02548 (-0.03811 to -0.01286) | +0.00312 (-0.00035 to +0.00659) | 0.20291 | 0.20255 |
| Qwen4 · guided · 646 | 0.22387 | 0.22636 | -0.02531 (-0.03950 to -0.01113) | +0.00249 (-0.00146 to +0.00645) | 0.20273 | 0.20257 |
| Compact Qwen · pregame · 1,072 · medium | 0.24803 | 0.24805 | -0.00073 (-0.00314 to +0.00169) | +0.00002 (-0.00026 to +0.00029) | 0.20213 | 0.20203 |
| Compact Qwen · pregame · 646 · medium | 0.24740 | 0.24742 | -0.00819 (-0.01964 to +0.00327) | +0.00003 (-0.00023 to +0.00029) | 0.20231 | 0.20227 |
| Compact Qwen · pregame · 646 | 0.24740 | 0.24742 | -0.00819 (-0.01966 to +0.00328) | +0.00003 (-0.00016 to +0.00021) | 0.20231 | 0.20233 |
| Compact Qwen · guided · 646 · grounded | 0.24743 | 0.24744 | -0.00187 (-0.00795 to +0.00422) | +0.00001 (-0.00011 to +0.00012) | 0.20229 | 0.20227 |
| Compact Qwen · guided · 1,072 · medium | 0.24805 | 0.24813 | -0.00114 (-0.00398 to +0.00170) | +0.00009 (-0.00013 to +0.00030) | 0.20213 | 0.20229 |
| Compact Qwen · guided · 646 · medium | 0.24743 | 0.24745 | -0.00187 (-0.00795 to +0.00421) | +0.00002 (-0.00009 to +0.00014) | 0.20229 | 0.20233 |
| Compact Qwen · guided · 646 | 0.24743 | 0.24744 | -0.00187 (-0.00797 to +0.00424) | +0.00001 (-0.00008 to +0.00009) | 0.20229 | 0.20233 |

**What changed in the writing?** Average over drafts that passed the pregame screen, including those that ran out of space. Both measures mentions of Home and Away. Counter counts a conditional or counterpoint word. Source counts matching eight-word phrases. Repeat counts repeated four-word phrases. The last column counts distinct numeric strings missing from the three reports and all distinct numeric strings per draft. Matching digits can still describe the wrong team or statistic. Rounding and derived quantities can produce new digits.

| Model and teacher | Words | Both | Counter | Source | Repeat | New numbers / all |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 207 | 95.9% | 96.4% | 2.9% | 1.3% | 0.47 / 8.14 |
| Qwen4 · guided · 1,072 | 215 | 96.8% | 95.9% | 3.3% | 2.1% | 0.45 / 8.52 |
| Qwen4 · guided · 646 | 216 | 98.3% | 96.1% | 1.9% | 2.0% | 0.50 / 8.25 |
| Compact Qwen · pregame · 1,072 · medium | 177 | 64.0% | 72.9% | 1.3% | 0.6% | 2.43 / 8.10 |
| Compact Qwen · pregame · 646 · medium | 185 | 81.2% | 62.7% | 1.2% | 0.8% | 3.51 / 10.07 |
| Compact Qwen · pregame · 646 | 266 | 69.8% | 64.2% | 56.5% | 17.0% | 0.15 / 7.70 |
| Compact Qwen · guided · 646 · grounded | 204 | 75.2% | 92.6% | 1.7% | 1.0% | 1.30 / 8.68 |
| Compact Qwen · guided · 1,072 · medium | 218 | 81.4% | 88.8% | 1.5% | 0.7% | 3.40 / 11.22 |
| Compact Qwen · guided · 646 · medium | 206 | 75.3% | 92.2% | 1.7% | 1.1% | 2.48 / 9.27 |
| Compact Qwen · guided · 646 | 324 | 73.1% | 94.9% | 61.3% | 18.6% | 0.16 / 9.09 |

**Writing and averaging.** [Alur et al., Table 9](https://arxiv.org/pdf/2511.07678) compared pooled forecasts to one randomly selected forecast. Here we score each draft separately and average those five losses to estimate the score for one randomly selected draft. Compare it to answering immediately. Then average each game’s five calibrated probabilities before scoring. The difference between one draft and the mean is exactly the variance of the five probabilities, averaged over games. The final column is the average gap in percentage points between the highest and lowest of the five.

| Model and teacher | Before | One draft | One minus before (joint 95% interval) | Mean | Median | Range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 0.25139 | 0.25303 | +0.00164 (-0.00033 to +0.00361) | 0.25296 | 0.25317 | 2.13 |
| Qwen4 · guided · 1,072 | 0.24980 | 0.25143 | +0.00163 (-0.00126 to +0.00452) | 0.25133 | 0.25140 | 2.56 |
| Qwen4 · guided · 646 | 0.24918 | 0.24476 | -0.00442 (-0.00855 to -0.00029) | 0.24456 | 0.24475 | 3.47 |
| Compact Qwen · pregame · 1,072 · medium | 0.24875 | 0.24820 | -0.00055 (-0.00167 to +0.00056) | 0.24819 | 0.24822 | 0.77 |
| Compact Qwen · pregame · 646 · medium | 0.25558 | 0.25285 | -0.00273 (-0.00548 to +0.00001) | 0.25275 | 0.25269 | 2.52 |
| Compact Qwen · pregame · 646 | 0.25558 | 0.25246 | -0.00312 (-0.00580 to -0.00044) | 0.25240 | 0.25250 | 1.87 |
| Compact Qwen · guided · 646 · grounded | 0.24930 | 0.24813 | -0.00116 (-0.00291 to +0.00059) | 0.24811 | 0.24814 | 1.18 |
| Compact Qwen · guided · 1,072 · medium | 0.24919 | 0.24829 | -0.00089 (-0.00221 to +0.00042) | 0.24828 | 0.24832 | 0.91 |
| Compact Qwen · guided · 646 · medium | 0.24930 | 0.24820 | -0.00110 (-0.00285 to +0.00065) | 0.24817 | 0.24821 | 1.20 |
| Compact Qwen · guided · 646 | 0.24930 | 0.24804 | -0.00125 (-0.00300 to +0.00050) | 0.24803 | 0.24801 | 0.87 |

**Does learning from Qwen’s own earlier drafts help?** Hold out each of two TRAIN seasons in turn, using only preceding seasons to train Qwen. Generate five drafts per game. Refit the decimal calibrator once on direct answers and once on medians after writing. Use those same games to learn how much to trust the lineup model, Qwen’s probability head and its raw decimal. Compare fixed weights with a network that sees the three confidence levels, their disagreements, PDF count and text length. Estimate separate networks before and after writing.

For the 374 priced DEV games, hold the after-writing network’s weights fixed and restore the direct answer. This splits the total Brier change into the change in the answer and the change in the weights. Each interval covers 12 comparisons for that writer. None accounts for searching across writers.

| Model and teacher | Earlier games | Calibrated before / after | Fixed after | Learned before / after | Total change (joint 95% interval) | Answer | Weights |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · pregame · 1,072 | 712 | 0.22398 / 0.22591 | 0.20321 | 0.21599 / 0.21977 | +0.00378 (-0.00181 to +0.00938) | +0.00239 | +0.00139 |
| Qwen4 · guided · 1,072 | 712 | 0.22431 / 0.22614 | 0.20296 | 0.21470 / 0.21566 | +0.00096 (-0.00606 to +0.00797) | +0.00323 | -0.00227 |
| Qwen4 · guided · 646 | 459 | 0.22393 / 0.22450 | 0.20177 | 0.21601 / 0.21844 | +0.00243 (-0.00380 to +0.00865) | +0.00215 | +0.00028 |
| Compact Qwen · pregame · 1,072 · medium | 712 | 0.24803 / 0.24802 | 0.20272 | 0.20958 / 0.21040 | +0.00081 (-0.00277 to +0.00440) | +0.00048 | +0.00033 |
| Compact Qwen · pregame · 646 · medium | 459 | 0.24739 / 0.24743 | 0.20275 | 0.20658 / 0.20538 | -0.00120 (-0.00408 to +0.00169) | +0.00027 | -0.00146 |
| Compact Qwen · pregame · 646 | 459 | 0.24739 / 0.24746 | 0.20275 | 0.20658 / 0.20762 | +0.00105 (-0.00371 to +0.00581) | -0.00009 | +0.00114 |
| Compact Qwen · guided · 646 · grounded | 459 | 0.24742 / 0.24740 | 0.20288 | 0.20568 / 0.20529 | -0.00038 (-0.00314 to +0.00237) | +0.00020 | -0.00058 |
| Compact Qwen · guided · 1,072 · medium | 712 | 0.24805 / 0.24797 | 0.20278 | 0.20954 / 0.21051 | +0.00097 (-0.00245 to +0.00439) | +0.00030 | +0.00067 |
| Compact Qwen · guided · 646 · medium | 459 | 0.24742 / 0.24745 | 0.20285 | 0.20568 / 0.20396 | -0.00172 (-0.00498 to +0.00154) | +0.00012 | -0.00184 |
| Compact Qwen · guided · 646 | 459 | 0.24742 / 0.24743 | 0.20286 | 0.20568 / 0.20865 | +0.00297 (+0.00051 to +0.00543) | +0.00012 | +0.00284 |

### Does postmortem guidance help through the writing itself?

Use the same games and compare the first method minus the second. Negative values favor the first. Before and after use calibrated answers, with the median of five drafts after writing. The extra change subtracts the difference already present before drafting. A negative after value can mean better direct answers even when writing adds nothing. The last column compares adjustments to the lineup forecast after writing. The 1,072-game fit also has 22 restored DEV inputs, so a comparison with 646 games changes coverage and training together.

| First | Second | Before | After | Extra change from writing | Lineups |
| --- | --- | ---: | ---: | ---: | ---: |
| Qwen4 · 646 · guided · 0.2 | Compact · 646 · guided · 0.2 | -0.00012 (-0.00610 to +0.00587) | -0.00326 (-0.00812 to +0.00160) | -0.00314 (-0.00686 to +0.00058) | +0.00004 |
| Qwen4 · 1,072 · guided · 0.2 | Qwen4 · 1,072 · pregame · 0.2 | -0.00159 (-0.00390 to +0.00072) | -0.00176 (-0.00371 to +0.00018) | -0.00017 (-0.00220 to +0.00186) | +0.00026 |
| Qwen4 · 1,072 · guided · 0.2 | Qwen4 · 646 · guided · 0.2 | +0.00062 (-0.00161 to +0.00286) | +0.00666 (+0.00156 to +0.01176) | +0.00604 (+0.00028 to +0.01179) | +0.00018 |
| Compact · 646 · pregame · medium | Compact · 646 · pregame · 0.2 | +0.00000 (+0.00000 to +0.00000) | +0.00019 (-0.00129 to +0.00167) | +0.00019 (-0.00129 to +0.00167) | -0.00006 |
| Compact · 1,072 · pregame · medium | Compact · 646 · pregame · medium | -0.00683 (-0.01458 to +0.00092) | -0.00446 (-0.01052 to +0.00159) | +0.00236 (+0.00014 to +0.00459) | -0.00056 |
| Compact · 646 · guided · 0.2 | Compact · 646 · pregame · 0.2 | -0.00629 (-0.01277 to +0.00019) | -0.00449 (-0.01011 to +0.00113) | +0.00180 (+0.00021 to +0.00338) | -0.00059 |
| Compact · 646 · guided · grounded | Compact · 646 · guided · medium | +0.00000 (+0.00000 to +0.00000) | -0.00008 (-0.00043 to +0.00027) | -0.00008 (-0.00043 to +0.00027) | -0.00007 |
| Compact · 646 · guided · medium | Compact · 646 · pregame · medium | -0.00629 (-0.01277 to +0.00019) | -0.00447 (-0.00995 to +0.00100) | +0.00181 (+0.00020 to +0.00343) | -0.00055 |
| Compact · 646 · guided · medium | Compact · 646 · guided · 0.2 | +0.00000 (+0.00000 to +0.00000) | +0.00021 (-0.00039 to +0.00080) | +0.00021 (-0.00039 to +0.00080) | -0.00002 |
| Compact · 1,072 · guided · medium | Compact · 1,072 · pregame · medium | +0.00043 (-0.00016 to +0.00102) | +0.00009 (-0.00053 to +0.00072) | -0.00034 (-0.00089 to +0.00021) | -0.00000 |
| Compact · 1,072 · guided · medium | Compact · 646 · guided · medium | -0.00011 (-0.00088 to +0.00066) | +0.00010 (-0.00061 to +0.00082) | +0.00021 (-0.00058 to +0.00100) | -0.00001 |

All rows use 374 priced DEV games on 192 dates. Resample entire dates 10,000 times, holding the fitted models fixed. Joint intervals cover 77 contrasts in this analysis, including mean probabilities, the separate probability head and the change in the lineup correction. The five drafts per game are repeated measurements.

**Do the numerical preferences just remove detail?** Match 1,873 drafts that passed the screen under both settings, average within each of 375 games, then compare the averages. The grounded setting changed the number of distinct numerical strings absent from all three reports from 2.48 to 1.30, a change of -1.19 (-1.38 to -1.00). The number present in the source reports went from 6.78 to 7.39, a change of +0.60 (+0.40 to +0.80). Word count changed by -2.75 (-6.69 to +1.19). The joint 95% date intervals cover six writing measures. Reusing a number does not establish that the surrounding claim is accurate.

**Can we choose the winning draft method before DEV?** Read each draft for the four basketball advantages, apply the same correction to the shooting-adjusted lineup forecast and then average the five probabilities. This differs from averaging the four readings before correction. The table uses 247 common 2022–23 TRAIN games, 374 priced DEV games and the 128 additional priced DEV games within them. The corresponding DEV moneyline scores are 0.19915 and 0.21422. Intervals resample dates across 72 comparisons for these writers.

| Writer | Earlier TRAIN | DEV | Additional DEV | DEV minus market (joint 95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Qwen4 · 1,072 · pregame · 0.2 | 0.21444 | 0.20013 | 0.22431 | +0.00098 (-0.01135 to +0.01330) |
| Qwen4 · 646 · guided · 0.2 | 0.21484 | 0.19853 | 0.22276 | -0.00062 (-0.01271 to +0.01146) |
| Qwen4 · 1,072 · guided · 0.2 | 0.21452 | 0.19880 | 0.22241 | -0.00035 (-0.01204 to +0.01135) |
| Compact · 646 · pregame · 0.2 | 0.21459 | 0.20047 | 0.22250 | +0.00132 (-0.01072 to +0.01337) |
| Compact · 646 · pregame · medium | 0.21472 | 0.20109 | 0.22400 | +0.00194 (-0.00996 to +0.01384) |
| Compact · 1,072 · pregame · medium | 0.21533 | 0.19996 | 0.22404 | +0.00081 (-0.01119 to +0.01280) |
| Compact · 646 · guided · 0.2 | 0.21436 | 0.20029 | 0.22334 | +0.00114 (-0.01075 to +0.01304) |
| Compact · 646 · guided · grounded | 0.21382 | 0.19905 | 0.22356 | -0.00010 (-0.01186 to +0.01166) |
| Compact · 646 · guided · medium | 0.21418 | 0.19943 | 0.22280 | +0.00028 (-0.01156 to +0.01212) |
| Compact · 1,072 · guided · medium | 0.21543 | 0.19945 | 0.22282 | +0.00030 (-0.01139 to +0.01199) |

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

**Does the student learn what the postmortem emphasized?** For the 1,072-triple fit, use 712 earlier TRAIN games with actual student drafts by models fit only on prior seasons. Within each scout, measure similarity to highlighted paragraphs minus similarity to other paragraphs using TF-IDF word and word-pair frequencies. Average across eligible roles and drafts, then give each of 712 measurable games equal weight. Claude’s gap moved from 0.02870 to 0.04335 with highlights, a change of +0.01465 (+0.01168 to +0.01763). This measures shared wording and can miss paraphrases.

On 813 skill judgments in 518 games the teachers favored opposite sides. Measure how often the student sided with the guided teacher, averaging within games and giving a neutral reading half credit. The two change columns compare guided training to its pregame teacher control at the same settings. Parentheses show simultaneous 95% intervals within each measure. Neither comparison uses DEV outcomes.

| Student | Wording gap | Change with guidance | Sides with guided teacher | Change with guidance |
| --- | ---: | ---: | ---: | ---: |
| Qwen4 · 1,072 · pregame · 0.2 | 0.01622 | — | 49.8% | — |
| Qwen4 · 1,072 · guided · 0.2 | 0.01530 | -0.00092 (-0.00240 to +0.00056) | 47.0% | -2.8% (-8.5% to +3.0%) |
| Compact · 1,072 · pregame · medium | 0.00945 | — | 49.6% | — |
| Compact · 1,072 · guided · medium | 0.00902 | -0.00043 (-0.00208 to +0.00121) | 50.1% | +0.5% (-4.9% to +6.0%) |

**Should the network trust five drafts that agree?** Give a separate network four forecasts. These are the shooting-adjusted lineup probability, Qwen’s probability head and two corrections learned from the average scouts and from the average draft. Let the corrections move in either direction. The blend learns only from the 2022–23 TRAIN games with reports. Each forecast on those games comes from a model fit on previous seasons. For the earlier TRAIN comparison alone, fit the blend on 2021–22 games and apply pre-2021 scout coefficients to that season’s drafts.

Add the count of usable drafts and their agreement on who benefits in each of four skills. Keep the probability inputs, architecture and random seeds identical. The final column gives the effect of using the student reading in place of a second copy of the scout reading with weights held fixed. Negative changes favor the new input. Intervals adjust for 140 comparisons on 374 priced games.

| Writer | Earlier TRAIN | Fixed DEV | Probabilities only | With agreement | Additional 128 | Adding agreement (joint 95% interval) | Using student reading |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · 1,072 · pregame · 0.2 | 0.21542 | 0.20243 | 0.21088 | 0.21230 | 0.22244 | +0.00142 (-0.00654 to +0.00937) | -0.00046 |
| Qwen4 · 646 · guided · 0.2 | 0.20894 | 0.20095 | 0.22069 | 0.22193 | 0.23697 | +0.00124 (-0.01051 to +0.01298) | -0.00015 |
| Qwen4 · 1,072 · guided · 0.2 | 0.21078 | 0.20127 | 0.20929 | 0.21037 | 0.22595 | +0.00108 (-0.00691 to +0.00908) | -0.00108 |
| Compact · 646 · pregame · 0.2 | 0.21902 | 0.20010 | 0.20574 | 0.20656 | 0.22144 | +0.00082 (-0.00474 to +0.00638) | +0.00031 |
| Compact · 646 · pregame · medium | 0.22176 | 0.19972 | 0.20491 | 0.20038 | 0.21565 | -0.00453 (-0.01142 to +0.00237) | +0.00001 |
| Compact · 1,072 · pregame · medium | 0.21881 | 0.19943 | 0.19966 | 0.20387 | 0.22411 | +0.00421 (-0.00463 to +0.01306) | +0.00004 |
| Compact · 646 · guided · 0.2 | 0.22362 | 0.20017 | 0.20458 | 0.19873 | 0.21429 | -0.00585 (-0.01446 to +0.00276) | +0.00078 |
| Compact · 646 · guided · grounded | 0.22351 | 0.19955 | 0.20410 | 0.20350 | 0.22800 | -0.00061 (-0.00635 to +0.00513) | -0.00032 |
| Compact · 646 · guided · medium | 0.22085 | 0.19975 | 0.20387 | 0.20187 | 0.22703 | -0.00200 (-0.01078 to +0.00678) | -0.00018 |
| Compact · 1,072 · guided · medium | 0.21966 | 0.19955 | 0.19938 | 0.20134 | 0.21845 | +0.00196 (-0.00616 to +0.01007) | -0.00000 |

**Sensitivity to the training dates.** Resample entire TRAIN dates 64 times, varying the initialization and holding both fixed within each pair. Refit all blend weights. The weight range covers the middle 90% of the resulting mean weights on the student reading. Count how often agreement improves that individual fit on the same 374 games. The next scores average the predicted probabilities across fits before scoring. Repeat uses the same weights with the original scout reading substituted for the student reading. The counts reflect sensitivity to training, not independent replications.

| Writer | Column weight | Improved fits | Probabilities only | With agreement | Repeat | Additional 128 | Adding agreement (joint 95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · 1,072 · pregame · 0.2 | 0%–77% | 20/64 | 0.20815 | 0.20920 | 0.20939 | 0.22119 | +0.00105 (-0.00390 to +0.00601) |
| Qwen4 · 646 · guided · 0.2 | 0%–61% | 21/64 | 0.21078 | 0.21518 | 0.21566 | 0.23091 | +0.00441 (-0.00155 to +0.01036) |
| Qwen4 · 1,072 · guided · 0.2 | 0%–76% | 22/64 | 0.20755 | 0.20736 | 0.20786 | 0.22256 | -0.00018 (-0.00445 to +0.00409) |
| Compact · 646 · pregame · 0.2 | 0%–87% | 28/64 | 0.20312 | 0.20307 | 0.20310 | 0.21926 | -0.00004 (-0.00240 to +0.00231) |
| Compact · 646 · pregame · medium | 0%–72% | 49/64 | 0.20290 | 0.20083 | 0.20042 | 0.21833 | -0.00207 (-0.00616 to +0.00201) |
| Compact · 1,072 · pregame · medium | 0%–75% | 25/64 | 0.20058 | 0.20122 | 0.20106 | 0.22210 | +0.00064 (-0.00297 to +0.00424) |
| Compact · 646 · guided · 0.2 | 0%–86% | 44/64 | 0.20203 | 0.20098 | 0.20076 | 0.21916 | -0.00105 (-0.00365 to +0.00155) |
| Compact · 646 · guided · grounded | 0%–86% | 35/64 | 0.20180 | 0.20146 | 0.20160 | 0.22412 | -0.00034 (-0.00265 to +0.00198) |
| Compact · 646 · guided · medium | 0%–78% | 39/64 | 0.20138 | 0.20089 | 0.20106 | 0.22371 | -0.00049 (-0.00435 to +0.00337) |
| Compact · 1,072 · guided · medium | 0%–57% | 21/64 | 0.20012 | 0.20021 | 0.20022 | 0.21968 | +0.00009 (-0.00388 to +0.00405) |

**Training on more reports with the same DEV inputs.** Subtract the 646-game fit from the 1,072-game fit for each writer. The first four comparisons use the same 352 priced games with unchanged scouts. The new fit has more training games, 21 revised training inputs and a larger calibration sample. The last column isolates the 22 priced games that also got a new source at inference. The intervals cover 21 comparisons together on the 352 unchanged games.

| Expanded fit | Forecast head | Before | After | Lineups after | After on 22 restored games |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen4 · 1,072 · guided · 0.2 | +0.00413 (+0.00192 to +0.00633) | +0.00059 (-0.00131 to +0.00249) | +0.00633 (+0.00179 to +0.01087) | +0.00023 (-0.00359 to +0.00406) | +0.01189 |
| Compact · 1,072 · pregame · medium | +0.00079 (-0.00211 to +0.00370) | -0.00720 (-0.01420 to -0.00020) | -0.00469 (-0.01017 to +0.00080) | -0.00076 (-0.00464 to +0.00312) | -0.00093 |
| Compact · 1,072 · guided · medium | -0.00002 (-0.00365 to +0.00361) | -0.00015 (-0.00082 to +0.00051) | +0.00013 (-0.00049 to +0.00075) | -0.00006 (-0.00146 to +0.00134) | -0.00033 |

### Earlier archive and baseline results

The [first 646-teacher study](https://github.com/TommySini/nba-deep-learning-forecasting/blob/c3cf99c242c79b40da9bc0f827b580c813a50d05/docs/autoresearch.md#full-training-split-on-the-mac) preserves the original 246-game report analysis, source and team controls, Brier decomposition, margin and participation experiments, writing objectives and 63-game follow-up. The scorecard retains the paired comparisons. The [646-game replication](https://github.com/TommySini/nba-deep-learning-forecasting/blob/2cb6017a90b5b9aa28bb23a9336c50a2feb3be89/docs/autoresearch.md#full-training-split-on-the-mac) records the frozen rule for the other 129 DEV games, the six statistical models, team exclusions, repeated teacher readings, calibration, source quality and draft selection. The [document study](https://github.com/TommySini/nba-deep-learning-forecasting/blob/0940be6ff3ab2368ed5550d4d66e16a0b2a60245/docs/autoresearch.md#full-training-split-on-the-mac) includes the first team publication encoder, the fixed-weight preview replacement for Compact Qwen, and five-way sampling at temperature 0.2. The [646-game comparisons](https://github.com/TommySini/nba-deep-learning-forecasting/blob/7d8cc308207b044bc64d1ecefb931a6448195175/docs/autoresearch.md#full-training-split-on-the-mac) preserve the original source and teacher ablations, writer depth and calibration checks, team and scheduling controls, and selection of drafts. Current comparisons use all 1,072 training triples wherever specified.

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
| done | Local | Screen the original scouts, training columns and out-of-season Qwen4 drafts for score matches, final records, playoff results, awards and later trades. Repeat the reader fit after exclusions |
| done | Data | Replay the price-language, pregame and calendar checks on the original and expanded scout packets |
| done | Local | Measure Qwen2.5-14B and Qwen4-35B-A3B LoRA training and inference on the M5 Pro |
| queued | Local | Season-fold cross-fitted writer adapters, required before any report-arm claim on shuffled seasons |
| done | Local | Cross-fit the 646-game structured Qwen4 pilot and train a separate network to combine its predictions with statistics |
| done | Local | Fit full-split lineup networks and Qwen adapters, compare intermediate targets and text encoders, and learn combinations on earlier-season forecasts |
| done | Local | Generate three long-form reports for all 1,447 paired games. Compare the 1,072 postmortem-guided TRAIN columns with pregame-only columns and forecast-only training |
| done | Local | Compare the same teacher change before and after five drafts per game, with and without the statistical network. Check how much survives when both writers finish their drafts |
| done | Local | Extend the frozen readers to 347 one-PDF and 1,072 matchup-only DEV games and compare against lineups and the cutoff price |
| done | Local | Complete the 2022–23 controls, refit readers with the added games, exclude suspect wording and test a blend fitted only on that season |
| done | Local | Compare Claude and Qwen on the same isolated scout reports and game card, with calibration fitted on TRAIN. Exclude the earlier batched forecasts |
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
