# Data coverage and provenance

## Final forecasting sample

The model fits on games from 2012–13 through 2022–23 and uses games through January 15, 2025 for validation. Later games through 2025–26 supply the retrospective evaluation. The initial fit contains 13,208 games with 248 paired reports. DEV contains 1,794 with 105 reports. TEST contains 1,819 with 43 reports. A paired report requires accepted evidence from both teams. Collection coverage depends on team publishing practices and the availability of historical captures.

## Statistics and outcomes

The 252 pregame statistics use prior box scores. Rolling aggregates use earlier Eastern-calendar dates within the same season. Missing observations retain coverage and missingness information. The final forecasting cohort includes early-season games. The five-prior-game rule in the historical release belongs to a separate baseline. Raw ESPN responses can contain recaps, results and later news. The pipeline keeps outcome labels separate from pregame inputs.

Historical records were retrieved retrospectively. Checksums identify the bytes used in the experiment. They do not establish when every correction to a historical box score first appeared.

## Notes and availability

The original collection approved 2,144 documents covering 1,997 games. Revision checks removed 80 HTML versions modified after cutoff, leaving 2,064 documents for 1,922 games in the frozen snapshot. Both-team searches yielded 427 candidate pairs across the snapshot and opponent supplement, including 257 full-PDF pairs. These figures describe source discovery. The final model uses the smaller populations above.

A pre-cutoff archive capture or a supported publisher timestamp establishes availability by one hour before tipoff. PDF records retain physical page coordinates. Website records identify the selected article sections. Each accepted source has a URL, timestamp evidence and a content digest. Sources, extracted text and game-level links are preserved separately. [Dataset layout and source lineage](../docs/data_reconstruction.md)

### Expanded working collection

The [local pregame index](../docs/data_reconstruction.md#working-with-the-expanded-pregame-collection) keeps the strongest eligible source for each team and game. Each column counts games with at least one source and games with both teams represented, in that order. Rows are cumulative. Coverage varies substantially by team and season.

| Sources included | 2012–13 to 2025–26 (16,901 games) | 2026–27 through Dec 22 (438 games) |
|---|---:|---:|
| Full team PDFs | 3,118 / 328 | 219 / 143 |
| Add team game notes and labeled notes sections | 5,946 / 951 | 281 / 153 |
| Add team scouting reports and scouting sections | 7,593 / 1,402 | 281 / 153 |
| Add reviewed reprints and excerpts | 7,675 / 1,489 | 281 / 153 |
| Add team-site previews and pregame features | 11,808 / 3,704 | 310 / 169 |

League and wire previews cover 14,410 historical games and 431 current games through Dec 22. Counting each game once across team, league and wire sources gives 16,306 historical games and all 438 current games. Independent previews add 403 historical games, bringing editorial coverage to **16,709 of 16,901 games (98.86%)**. A shared or independent preview cannot supply either side of a team pair.

The final search revisited all 219 historical games without editorial coverage. It recovered 27 editorial reports, including 25 for previously empty games and two that replaced fallback sources. All four seasons from 2022–23 through 2025–26 have editorial coverage for every scheduled game. Of the 192 remaining editorial gaps, 178 fall in the first five seasons.

Four games have only statistical comparisons and 50 have only basketball passages from betting publications. Those additions bring the total to 16,713 and 16,763 respectively, leaving 138 games without a qualifying source in these categories. Exclude `commercial_excerpt` for market-independent analysis.

The cutoff audit excluded 614 previously selected FOX editions whose page metadata showed a later update. For 611 of them, the update fell on March 4 or 5, 2020. The counts above include independently verified earlier copies where available. Denver’s 2015–16 league and wire reprints count only as shared coverage.

Excluding commercial excerpts, the historical total includes 16,633 of the 16,821 games on the published schedule and all 80 additional April games in 2024–26. All 80 additional games have an editorial source. The NBA and ESPN schedules agree on both teams and tip times for all 80. Twenty of those games have a full team packet, including four with both teams’ packets. All 80 have a separate league injury report. The `schedule_scope` field distinguishes `release`, `season_end` and `current` games.

The working calendar uses earlier NBA scheduled starts for 32 historical games and one current game. Four February 2020 fixtures move back from the following morning to the correct Eastern date. This recovers four injury reports. Thirteen games require earlier injury editions. The published calendar and model results are unchanged.

The separate [league injury supplement](../docs/data_reconstruction.md#league-injury-reports) covers 9,010 historical games and all 438 current games through Dec 22. Each current report is dated within 15 minutes of the cutoff. In 417 of those games, both teams have player entries. The other 21 list one team. Injury reports do not affect the counts above.

Cover review identified 19 historical links to packets for other games (11 Oklahoma City, six New York, two Milwaukee). The working index omits those links. Four affected games have paired reports in the published forecast file, all in TRAIN. The original data, generated reports and published scores remain frozen. These new counts measure available sources, independently of the 396 reports in the final experiment.

## Market supervision

During neural training, eligible pregame moneylines provide a no-vig home-win probability. The training target combines 70% realized outcome with 30% market probability. Inference uses the model’s own probability. The historical source CSV has SHA-256 `e91eef1c143a347eeeddb2a3446cc4e4bd1e65d824f6bd94d9401e594f829a75`. Its supplement retains each selected quote, timestamp, source URL and cutoff. [Historical odds source](https://www.kaggle.com/datasets/chevronronson/nba-stats-dataset)

## Storage

The shared processed tables already use Parquet for schedules, features, labels, notes, box scores and market observations. Original PDFs, HTML and source responses remain in raw storage for auditing. The historical dataset release and the final forecasting inputs are separately versioned. [Reproduction guide](../docs/reproduction.md)
