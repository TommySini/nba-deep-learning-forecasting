# NBA data guide

The repository uses shared Parquet tables for statistics,
notes and market observations. Model-specific copies are replaced by one dataset,
separate saved models, and compact run records.

## Downloading data after a clone

Install the `local` dependency group from `pyproject.toml` into the repo `.venv`, then run:

```bash
.venv/bin/python scripts/download_data.py
.venv/bin/python scripts/nba_dataset.py validate
```

The default bundle contains all shared tables, audit metadata, saved boosting model
and required run records. The [release manifest](../config/dataset_release.json)
pins the dataset identity and every archive's URL, byte size and SHA-256 checksum.
The processed bundle has its own release tag. The optional raw bundle reuses the
original 15 checksum-pinned assets. Both downloads are public.

Current release sizes (decimal units):

| Bundle | Download | Installed files | Archive parts |
| --- | ---: | ---: | ---: |
| Processed | 0.522 GB | 0.570 GB | 1 |
| Raw | 8.145 GB | 21.182 GB | 15 |

The installer temporarily holds extracted files before publication and keeps the
compressed cache for retries. Allow space for both during installation.

Add `--include-raw` for the original sources needed by the full boosting, notes,
market and scouting-source validators. Raw bodies and sidecars are installed directly in
the grouped `data/raw/{espn,nba,notes,polymarket}` layout. Their bytes remain
unchanged; the source resolver handles historical paths inside the sidecars.
Neural-network checkpoints and unrelated experiments are not in either bundle.

Downloads are verified before extraction. The installer rejects unsafe archive
paths, reuses matching files, and stops on conflicts instead of overwriting them.
Verified archives are cached under `data/.downloads/<release>/` for retries.
`--assets-dir <directory>` installs the same verified archives offline. `--root`
selects an isolated checkout root for testing; it is not a data-format conversion.

The distribution manifest describes the grouped target layout even when raw files
have not been downloaded. `nba_dataset.py validate` verifies the processed files;
source-level validators require `--include-raw`. Fresh downloads already use the released layout.

## From source collection to final inputs

1. **Schedules and statistics.** `collect_pilot.py` collected historical schedules and summaries; `collect_rich_stats.py` collected box scores. The frozen release stores game IDs, dates, team/player box-score rows, coverage and source provenance in shared Parquet tables. Final forecasting inputs use earlier games' statistics and retain early-season games with limited prior history. The dated feature builder keeps outcomes separate.
2. **Pregame sources.** `collect_notes_v2.py` indexed archived rolling PDFs, dated team packets and team-site notes. Source validation checks the matchup identity, content hashes, source time at or before tipoff minus one hour, and postgame contamination. A later *curated supplement* supplies 285 opponent documents. With the supplement and its raw files installed, run `.venv/bin/python scripts/validate_notes_v2.py --dataset data/supplements/opponent_notes --history-dataset data/processed` to check the documents and the 427-game pair index. These supplementary source decisions postdate the public historical-data release. Live recollection depends on third-party archive availability.
3. **Reports.** The frozen writer cohort identifies 396 eligible PDF/website pairs by ESPN game ID and both source hashes. Its original 277-game writer-training membership is separate from the forecasting split. The maintainer artifacts include 831 teacher targets, the fitted writer, 396 generated reports, and 396 report vectors of width 5,120. The retrospective collection includes manually reviewed candidate sources and OCR. Reuse the accepted source records, saved page text and receipts to replay that evidence selection.
4. **Forecasting dataset.** The feature-preparation stage joins statistics, the frozen report vectors, source formats and eligible dated moneylines by game ID. The final forecasting split is TRAIN through 2022–23, DEV through January 15, 2025 and TEST through the end of 2025–26. For the training-input archive, score verification and rerun instructions, see the [reproduction guide](reproduction.md).

## Working with the expanded pregame collection

The maintainer checkout has a separate, local `data/supplements/pregame_notes.parquet`. It includes every scheduled side in the historical cohort and the current slates on disk, including missing sides. `season` is the starting year. The key is `(game_id, publisher)`. Filter on `kind` **before** counting games with both publishers. All three working tables carry a `schedule_scope` column. Use `release` to reproduce the 16,821 historical franchise games, `season_end` for the remaining 80 regular-season games, and `current` for 2026–27.

The six extra dates are April 11, 12 and 14 in 2024, April 11 and 13 in 2025 and April 12 in 2026. The saved NBA schedules and final ESPN scoreboards live with their receipts under `data/supplements/historical_notes/scoreboards/`. Rebuilds cross-check the complete remaining regular-season schedule by date, away team, home team and UTC tipoff. Only normalized completed scores contribute to subsequent record checks. Outcomes and raw responses stay out of pregame text and the three working tables. These games have no published split.

For completed games, replay earlier scheduled starts from the NBA’s [daily game cards](https://www.nba.com/games?date=2020-02-29) under each supplement’s `tipoffs/` directory. Each receipt pins the page URL, date, retrieval time and digest. Use `gameTimeUtc`. Require a final regular-season or Cup game with the same away and home clubs, identical final scores and a unique start within the preceding 12 hours. The scores check identity only. Recompute the Eastern date and the cutoff before matching any documents. A later NBA time cannot extend the window. These local corrections preserve the original game ID, release membership and published schedule.

This example finds pairs with direct team notes on the published historical schedule.

```python
from collections import Counter
import pyarrow.parquet as pq

notes = pq.read_table("data/supplements/pregame_notes.parquet",
                      columns=["game_id", "publisher", "kind"],
                      filters=[("schedule_scope", "=", "release"), ("kind", "in", ["pdf", "game_notes", "notes_section"])])
pairs = [gid for gid, n in Counter(notes["game_id"].to_pylist()).items() if n == 2]
```

The index prefers a full `pdf`, a dedicated team article (`game_notes`), then a labeled `notes_section`. The last category includes selected game notes pages inside team programs, with their original page numbers. Next come team articles titled *Scouting Report* (`scouting_report`), then explicitly labeled `scouting_section` passages from team previews and packets. Check the full article against syndicated copies before assigning it to a team. A title alone cannot turn an excerpt or wire story into a team report. Reviewed team sections from a secondary publisher (`reprinted_notes`) and partial documents (`pdf_excerpt`, `image_excerpt`) have their own labels. `matchup_preview` is a broader team-site preview. A null `kind` means that side has no accepted source. Only the selected text is in `text`. The index has no outcome fields. The frozen writer and forecast inputs do not consume this collection.

Use `raw_path`, `url`, `archive_url`, `evidence`, `available_utc` and `cutoff_utc` to audit the selected version. The cutoff is one hour before tipoff. Where both pregame and final schedules exist, use the earlier tipoff. `source_sha256` covers the original bytes before local compression, or the canonical article object for a frozen API response. `text_sha256` covers the selected UTF-8 text. PDF markers retain physical page numbers. `source_lines` identifies the inclusive, one-based range in a normalized reprint or on the single PDF page of an Atlanta weekly calendar. Calendar line numbers refer to the text from `pypdf` split at line breaks. If the font produces unreadable glyph codes, use the checksummed transcription in `ocr_path` after verifying the header and upcoming games column against the rendered page. Select only the matchup whose weekday, date, opponent, home or away designation and Eastern tip time match the schedule. Each selection must clear its own cutoff. Count it as a `matchup_preview`. Selections from shared sources must be disjoint.

Archived copies of the [Cavaliers media page](https://www.nba.com/cavaliers/team/game-notes-media-guide) identify dated PDF links. The discovery page may be later than the game. Verify the PDF’s own revision by the cutoff and use the matchup and schedule inside the document. For example, `231112-clebos-notes.pdf` covers December 12, 2023. The January 31, 2024 Detroit visit is filed under `230131-detcle-notes.pdf`. Its cover repeats game 44, but the schedule and prior result identify game 44 as the January 29 Clippers game. The opponents, date, home game number and both records match January 31.

One weekly column can supply several disjoint `matchup_preview` sections. For Orlando’s *Magic Weekly Preview*, Minnesota’s *Week Ahead*, [Washington road reports](https://www.nba.com/wizards/road-trip-report-012120) and [Brooklyn trip previews](https://www.nba.com/nets/news/feature/2020/02/25/brooklyn-nets-hit-the-road-for-four-game-swing), `source_lines` counts normalized article lines starting at one. Check the weekday, opponent, venue and printed tip in Eastern time for Orlando or Central time for Minnesota. Orlando also prints the month and day. Reject a section covering two meetings, repeated headings for one game and any section with an ambiguous fixture. Check the publication and revision against each cutoff and screen each selection for results. The Minnesota selection omits ticket links and broadcast instructions.

For [Atlanta’s weekly features](https://www.nba.com/hawks/features/hawks-see-lebron-first-time-week), take only the opponent capsules between *OPPONENTS* and *MATCHUP TO WATCH*. Require a weekday, the full team name, an Eastern tip and the home arena. Recheck the opponent in the analysis. Omit ticket offers, broadcast listings and the subsequent predictions.

For Washington and Brooklyn, follow dated subheads into the second week of a trip or homestand. Match road opponents, date and venue, and verify any listed tip. The Nets’ six-game road preview prints local arena times. Washington’s standings headings describe the opponent at publication, so compare each record with the standings immediately before that team’s next game. Keep the road section separate from any discussion of the return home.

Charlotte’s [Keys to Beat columns](https://www.nba.com/hornets/keys-beat-76ers-and-pacers-02/06/15) list player matchups followed by scouting reports. Match the headings in order against Charlotte’s next games and check each opponent’s printed record at publication. A later record disqualifies the edition. For a stale record or short scouting section, use a separate, substantial player matchup when available. When one comparison covers two opponents, keep only the separately headed scouting sections. Keep only one disjoint passage per game, labeled `scouting_section` or `matchup_preview`. When checking for a later edit, distinguish repeated final scores only if both teams, winner, score, weekday, date and host city identify an earlier game. Retain that score in the text.

For team features, `match_basis=reviewed_selection` pins one passage. The receipt’s `lines` count nonempty lines in the normalized article or named section, starting at one and including both endpoints. Verify publication and revision times, the opponent in the opening and the selection, and the full story for reports of the final score. Replay from the saved bytes. Exclude betting lines and promotions. The index also omits contact details, empty embeds and standard disclaimers. Keep the original journal for checking line boundaries and credit.

Verify a day-before preview using the fixture tag, both entering records or the named matchup and dated game sentence or tip. For the Knicks’ five-item series, check the opponent across all five items, the item numbers and either the scheduled Eastern tip or a same-day byline. Check the Dallas closing listing against both records and home and away order. Omit Portland’s series table when its home and road records do not sum to the overall record.

For reviewed sections, verify the heading, basketball content and end boundary. Use same-day Pelicans pregame and shootaround notes with a dated game tag or corroborating matchup evidence such as the weekday and opponent or both records. Check the Clippers’ single-paragraph notes against the dated preview URL and Pacific tip. For Denver road series, require the Nuggets’ record and either a dated stop or the named first game of a back-to-back. In a reviewed team section or pregame archive, a record matching the other team’s eventual record is admissible only if it appears once, clearly describes the named team’s entering record and is the only result flag.

For a complete file used only in part, the `packet_excerpt` receipt pins one physical page. The validator extracts the selection again, compares all its text and screens it for results. A complete probable starters cover counts as a `pdf_excerpt`. An interior opponent section counts as a `scouting_section` and stops before the next opponent.

For the March 31, 2023 Memphis packet, retain only the separately headed *Bear Necessities* scouting section. It identifies the rematch and the score of the previous meeting. The cover lists an incorrect Clippers record and the series page is stale. Both are outside the selection.

Check the date and teams on the cover. For a stale date, require both entering records, the correct game number and a separate unscored schedule row matching date, opponent and venue. If an advance cover lists the opponent’s previous record, verify it against the immediately preceding game and require a pre-cutoff archive capture. Exclude both types of cover. For Philadelphia’s December 22, 2015 game against Memphis, the archived cover gives Philadelphia an extra loss. Keep only the separate statistical page as a `pdf_excerpt`. Require both teams’ exact records through the printed date, with no intervening game.

For a truncated PDF, keep the exact archive response, rendered preview and reviewed text together. A Wayback excerpt requires a matching archive digest and a capture before cutoff. A Common Crawl excerpt requires evidence of truncation and a pre-cutoff origin timestamp. When the archive ends before the page index or font tables, a cover can still contain complete text. Keep it as a `pdf_excerpt`. For `utf16be_cover` records the validator reads the drawing commands again. The February 8, 2022 Memphis cover uses the embedded fonts’ character maps and widths. The receipt identifies those fonts and the rendered page by checksum.

For a cover accompanied by a separate current-opponent section, use `notes_section` with scope `matchup_pages`. The receipt gives the original opponent page in `source_page` and the inclusive, one-based range of nonempty lines in `section_lines`. The validator checks both compressed page streams against the original bytes. It then reads the glyphs with PyMuPDF from the local environment and compares the extracted text. The selected lines exclude adjacent previews of later fixtures. Two Phoenix covers omit fields with unreadable fonts. A missing PDF tail always rules out a full packet.

Five Dallas files from March 2020 retain three complete numbered pages, including the roster and opponent notes. Count these as `notes_section` with scope `opening_pages`. The validator decodes all three pages from the archived drawing commands and checks the matchup, date, tip, game number and records at publication. A file issued before the opponent's preceding game can legitimately show an earlier record.

Remove standalone sponsor promotions and trailing score predictions before applying the minimum length. If a team preview carries over another day’s broadcast listing, remove that paragraph only if the preceding preview names the correct weekday. Otherwise exclude the story.

The team index drops Portland’s standalone radio and television listings after verifying the original text. Both `STATS/TSX` and `STAT/TSX` at the start of a story identify syndicated coverage, even on a team site.

Some legacy NBA permalinks are broken or redirect to newer matchups. When `feed_url` is present, the raw file is a saved team feed page. Use the exact article permalink in `url` to select one item. Several articles may share the page checksum. Each item must pass the same fixture, publication time, revision time and outcome checks as a standalone article. Use only the indexed `text` for analysis. Other items on the page can contain results.

When a migrated team article has lost its original dates, check the archived page. For a capture after cutoff, require an intact article with a matching canonical URL, headline, byline, publisher and local posting date. Use Central time for Chicago, Mountain time for Denver and Pacific time for the Lakers, Clippers, Warriors and Trail Blazers. Some Nuggets links encode the posting date, up to a day before tip. Match the stated weekday, opponent and local tip to the game. Ignore whitespace differences in the headline. An HTTP capture may omit the default port 80 in its metadata or cite HTTPS if both metadata links agree and the rest of the URL is identical. Require creation and publication to agree, with the last revision between publication and cutoff. Keep the receipt and digest. Label the timing evidence `site_timestamped` and leave the pregame capture field empty.

A revision timestamp can survive a later edit. Screen retrospective team stories and publisher-timed matchup previews for final scores or updated records from intervening games. Allow at least 90 minutes from scheduled tip before treating a final as plausible. For example, an edition that already names a winner before the previous game starts cannot establish when the story was available. Use prior outcomes only for verification. A conflict in one game section invalidates the edition's clock. Preserve rejected team revisions under `unverified_editions` in the supplement’s `article_search.json`. An independently timed pregame capture or a distinct verified revision can replace one.

On older Warriors game pages, omit hidden HTML, stale embeds and the score widget. A page without publication metadata needs an archive capture by cutoff, a matching canonical path, game identifier and dated headline, and a scouting section naming the scheduled opponent. Use the capture as the upper bound on availability. For a dated Warriors page with structured clocks and no printed byline date, require matching headlines, publication on game day or the previous day, and a game-day revision in Pacific time.

In older team previews, check the full story for timing, matchup, wire credit and result leakage before using a labeled passage. Require at least 60 words of detail naming the opponent and three basketball references. For Portland, take the bullets before *Injury Notes* or *Last Three Games*. For Toronto’s *Game Day* series, check the opposing heading when the Raptors have a separate heading. Retain the full preview when the section cannot stand on its own. A section and its surrounding article count once.

For early [Houston Game Day](https://web.archive.org/web/20131114233158id_/http://www.nba.com/rockets/news/game-day-rockets-knicks) and [Minnesota scouting reports](https://web.archive.org/web/20130119224802id_/http://www.nba.com/timberwolves/news/scouting-report-wolves-vs-rockets-0), require a same-day, pre-cutoff archive, the matching page ID and social URL, and a dated image or submission line. Houston updated the same page after tip. Retain only the signed pregame analysis ending at the statistics credit. Minnesota printed an outdated opponent record and streak in the introduction. Start with the tip listing and end before the social links.

For [archived Sixers Game Night pages](https://web.archive.org/web/20131113055808id_/http://www.nba.com/sixers/games/131113-vs-houston-preview), require a pre-cutoff capture, the dated preview page ID, home or away designation, opponent and Eastern tip time. Keep the opponent scouting or past-season comparison. Exclude the statistics table, video and ticket links.

Use the single article field on migrated Pacers and Cavaliers pages. Stop Indiana’s *Noteworthy* section before *Quotable*. Remove Cleveland’s broadcast and ticket offers while keeping the lineup and matchup sections. On older Portland game hubs and Washington previews without a visible byline date, require the event date in the page, the date in the permalink and the Eastern publication date to agree. The publication and revision timestamps still come from the publisher’s article metadata.

Check byline scripts for wire credits even when a team editor posted the story. Match dates in the headline and permalink using the series’ date order. For older Minnesota road columns, match the opponent and Central tip below the byline. For Portland, match the opponent, weekday and Pacific tip and check any printed entering records. For Cleveland’s *Five Keys* columns, check the game-day matchup sentence and all five headings. For archived shootaround columns, check the named matchup and day in the opening. For availability features, require a same-day headline about a player missing that night’s game, with both entering records and the fixture in one paragraph.

For Cleveland’s *Rocket Mortgage Game Preview*, match the editor, canonical link, date and visitor–home order in the URL. Require the game-day revision and check both entering records, the seven comparison rows and the player and injury labels. Exclude the banner, recap link and next game.

For Milwaukee’s *Bucks Shots*, require a same-day archive capture. Check the date in the URL, title and game code, the opponent tag, host city and Central tip. Extract just the bulleted list in the pregame panel. Consecutive games can share stale text. For Portland’s *Series Notes*, check the first bullet’s matchup date and opponent when printed, including the first game of a back-to-back. Stop before *Last Three Games*.

Some [Jazz features](https://www.nba.com/jazz/news/maintain-your-focus-utah-closes-out-road-trip-with-final-stop-in-memphis) lead with a player profile. For `match_basis=matchup_table`, check both entering records and home or away labels, a dedicated matchup section and the tip in Mountain time. Require a same-day edition and a matching game tag or a named opponent and matchup sentence. Use the broadcast guide only to verify the clock. Restore spaces from the HTML table only when the non-whitespace text agrees.

For brief Jazz previews, check the named opponent, same-day lead and printed Mountain tip. For the Thunder's advance previews, verify the date, Central tip and ordered matchup headings. Short same-day previews can also qualify with an exact game tag and both teams’ entering records in a dated matchup paragraph. In the Suns’ early previews, require both teams in the headline, a reference to tonight and the ordered *Key Matchup*, *Opponent X-Factor* and *Final Thought* sections.

On archived Nets previews, check the dated permalink, opponent heading and opening sentence naming both teams. For the Nets’ *About the* sections, keep a modern capsule with a standalone record only when the heading names the opponent and every record matches that opponent’s entering record. In Miami’s older *Gameday Rundown*, take the three *Series Notes* bullets above *What to watch for*. For New Orleans, verify both lineup records and any record printed in the heading. Isolate the three to five team statistics and two player profiles between the opponent’s *Scouting Report* and *Previous Game Starting Lineups*. For Oklahoma City’s *Opponent Breakdown*, stop before *Matchup Focus*. For Orlando’s *Key Notes*, check the dated byline and shootaround labels, then retain the three paragraphs before *Quick Game Analysis*.

For Sam Smith’s Bulls features, check the printed Central time against the publication date and revision. Require the opponent in the headline and text, and a matching game sentence or dated home opener. In the *MikeCheck* series, the permalink dates the post. Check the credit and the upcoming matchup in both the headline and lead. For the Nets’ *Notebook*, keep the opponent section through starters and injuries only when the dated link and both headings agree.

Six January 2019 Bulls columns carry 2018 in both the title and URL, including the [Denver preview](https://www.nba.com/bulls/gameday/keys-game-bulls-nuggets-011718). Require the archived posting date and all publisher clocks to agree on game day in 2019. Check the exact month, day, venue pairing, opponent and same-day lead or both records. Keep the original metadata and mark these rows `bulls_year_misprint`. The local article audit also identifies two Cleveland previews that show the opponent’s record before an intervening game.

Some Philadelphia previews have a separate dated tab title. Check the visible heading against both the structured story and the sharing metadata. Verify that both headlines name the scheduled opponent and that the tab date matches the game. In Philadelphia profiles, keep only the opponent outlook or keys section before the broadcast footer. Verify the matchup sentence, both records, or the scheduled opponent’s full name and entering record in the section. For older Game Night pages, start at the projected starters and require the printed date, dated link, opponent and both records in the comparison table.

Use the pre-cutoff archive capture for Sixers *Gameday Reports* that later changed. Check the dated opponent link, same-day publication, matchup text and season game number against the entering record. The January 6 and April 7, 2023 headlines misnumber the season. Require both entering records in the opening, the correct weekday and Eastern tip, and an opponent match in the headline for those editions. Keep the source intact and omit standalone giveaways and social links from the indexed passage.

Some pregame columns lead with team news. A player update can introduce a separate matchup section. Check the opponent in the scouting text, even when a heading lists both teams’ records. For a labeled section published within 24 hours of the cutoff, the two pregame records in the opening can establish the fixture. When a game tag is stale, an explicit same-day matchup in the headline and opening can corroborate a labeled section naming the opponent.

Count detailed pregame features and shootaround stories without labeled notes as matchup previews. For the Nov 18, 2026 Pelicans shootaround article, retain the two labeled notes blocks about Detroit. Verify both entering records, the game tag and the same-day publication. For the Pelicans’ *Other notes* blocks, check any weekday in the shootaround heading and stop at the following sponsored section or the end of the column. For the Pelicans’ prose shootaround column, require the same game day, a matching game tag and a lead identifying the fixture. Exclude postgame columns even when the site dates them before tipoff. A recap of the first game in a back-to-back can mention the next meeting. Keep the pregame account of the second game separately.

Rebuilding requires the processed data, raw sources and local `opponent_notes`, `historical_notes`, `recent_notes` and `prospective_notes` supplements. Keep the saved receipts, reviewed page text and `historical_notes/exclusions.jsonl` together. The latter suppresses only a specific wrong-game link by game ID, team and digest. The public release alone cannot reproduce these later captures or manual decisions. The following checks and rebuild work offline.

```sh
.venv/bin/python scripts/validate_notes_v2.py --dataset data/supplements/historical_notes --history-dataset data/processed
.venv/bin/python scripts/collect_recent_articles.py --historical --validate
.venv/bin/python scripts/collect_recent_articles.py --validate
.venv/bin/python scripts/capture_pregame_notes.py --validate-recent
.venv/bin/python scripts/collect_matchup_previews.py
.venv/bin/python scripts/collect_matchup_previews.py --validate
.venv/bin/python scripts/index_pregame_notes.py
.venv/bin/python scripts/index_pregame_notes.py --validate
```

### Matchup previews

Join `data/supplements/matchup_previews.parquet` by `game_id` for at most one source per matchup. For editorial previews, filter `preview_kind` to `league`, `wire` and `independent`. The two fallback categories are statistical comparisons (`statistical`) and basketball passages from betting publications (`commercial_excerpt`), in that order. None contribute a team side.

For previews that print each team's record, compare with the standings before the game. Keep the NBA Cup championship on the schedule and [omit its result from subsequent standings](https://www.nba.com/news/nba-cup-101). The frozen release still uses its original record calculation.

Use a statistical comparison only when no editorial preview is selected. Verify both teams, both records, the Eastern date and tip, publication and last revision. For Fubo, require the matching `lastmod` entry from the saved sitemap. The receipt identifies the compressed XML under `data/raw/matchup_previews/sitemaps/` by SHA-256. For fuboTV Staff, keep the pregame lead and the two Stats and Trends sections. For Fubo Sports Desk, keep only the two five-category player leader tables. The publisher discloses AI-assisted writing. Exclude that prose, live widgets, ads and betting content. The collected leader averages were checked against prior regular-season box scores at the published precision.

For iHeart Sports, confirm the article schema and the page's millisecond revision time. Keep only the two static tables. Player averages use the last 20 **team** games, including games missed. Team tables retain shooting percentage, rebounds and turnovers, with opponent rebounds and turnovers. Check the values against earlier box scores, using player totals for rebounds and turnovers. Omit rankings, opponent shooting percentages, promotional text and odds.

A team can republish wire copy. Check bylines, datelines and copyright notices for wire credits, including STATS/TSX. Treat the dated Spurs series and Denver’s 2015–16 league and wire reprints as shared, including editions that name only the posting editor. To catch other uncredited copies, compare previews of the same game across sites. Treat them as shared when at least 85% of the smaller set of distinct seven-word phrases appear in both texts, with at least 50 phrases in each set. A shared preview cannot supply a team side. This comparison excludes dedicated notes and scouting sections.

Rebuild the preview table after the team journals and before the team index. Without the preview table the index can check copies across team sites only. The current-season coverage CSV uses the same rule. Refresh it with `.venv/bin/python scripts/capture_pregame_notes.py --write-coverage`.

With both indexes present, `index_pregame_notes.py --validate` checks each game’s two team rows against its optional preview. The teams, date, season, scope and cutoff must agree. Each game counts once, first by the number of teams with sources, then by preview type if neither side has a source. Games with no source remain in the denominator. The validator reports upcoming games separately.

The local search log at `data/supplements/historical_notes/preview_search.jsonl` records the 219 games that lacked editorial coverage at the start of the final search. Each entry gives the fixture, cutoff, queries, candidate links, archive lookup and source selection at the end of the search. A candidate link establishes only that the search found it. Use the validated indexes for current coverage. The log is independent of the model inputs.

For Field Level Media and FOX Sports, check both publication and revision times against the cutoff. On current FOX templates, match the displayed Eastern time to the article metadata. Require the page and article timestamps to agree and use the later of their revision and `dcterms.modified`. Some older posts show a 2020 update even when both structured article timestamps give the original publication date. Exclude these editions when the update is late. A separately archived edition can still qualify. For an AP capsule with no section label, also require the NBA path, FOX publisher, visible AP credit and exact article word count. Match the scheduled opponents to the headline and opening text, or to the matchup above a syndicated capsule. A reviewed passage and game ID in a Field Level Media receipt can resolve a mislabeled category or omitted weekday. A reused URL is evidence only for the saved edition. For older Boston previews credited to STATS and the Associated Press, match the path, page identifier, heading and dated byline. Select just the credited story panel from the pre-cutoff capture.

For the KAT Country reprint, require matching publication and edit times in the WordPress feed and station metadata, plus a visible Central publication time. Compare the full article and Field Level Media signature across both copies, allowing only typographic differences. Verify the weekday and each team’s entering record or previous game. Count it as wire coverage.

For [wire stories on theScore](https://www.thescore.com/nba/news/1887057/antetokounmpo-riding-high-as-bucks-host-pistons), verify the canonical URL, free NBA article, wire credit, headline, visible publication time and revision. Match every paragraph and the word count to the structured article. For [older AP copy](https://www.thescore.com/nba/news/2080191/pistons-face-the-warriors-on-3-game-losing-streak), the publisher sometimes joins all paragraphs into a single field. Restore the visible breaks only when concatenating the complete paragraphs reproduces that field exactly. Ignore empty ad slots and timestamps on unrelated cards. For Field Level Media, require a matching signature, both clubs in the heading and lead, a dated matchup and game-day publication. For [AP capsules](https://www.thescore.com/nba/news/2234994/top-scorers-square-off-in-memphis-atlanta-matchup), check both entering records, weekday and Eastern tip. Drop any sportsbook line and the automated production credit.

For [Reuters stories carried by Devdiscourse](https://www.devdiscourse.com/article/sports-games/1167738-grizzlies-eye-play-in-berth-in-finale-vs-bucks), check the canonical URL, headline, byline and syndication footer. Require the visible creation and update times in India Standard Time to match the metadata. Apply the cutoff to the full timestamps, including seconds. Check both teams in the headline and opening and compare any printed team records with the pregame standings. Preserve a Field Level Media credit when present. Exclude the syndication footer and related stories.

For archived Associated Press and STATS previews, check the matchup and isolate the article before any feed, comments or ticker. For wire credit on legacy FOX pages, require the AP credit or a named STATS writer or editor with the Stats LLC credit. Match the byline time and analytics date to the dated URL. Use the capture time for editions with only a publication clock. A later capture with a verified pregame revision is labeled `publisher_revision` and must also match the weekday and ordered team names. Verify every named entering record. If either team’s record is missing, require both clubs in the opening and match the missing team’s most recent score and opponent in one paragraph. For a team at 0–0, require explicit season-opening language and no previous game that season.

For a dated FOX page with an explicit edit time, compare the visible byline to the page metadata. A page credited only to FOX Sports must identify the publisher in the byline and both metadata fields and print both correct entering records. Count that edition as independent. Where the Eastern offset conflicts with the time of year, verify the wall clock against the UTC field and use the later interpretation. For a minute-only revision use the end of the minute. On the preceding template, verify two byline clocks, the update above the story, the analytics date and the dated sharing link. For overnight posts, the analytics date may match the Pacific calendar if all three Eastern clocks agree with the dated link. Leave `published_utc` blank when only the publication date is available.

For the older FOX Sports on MSN template, verify the canonical URL, AP feed credit, publication date, ordered matchup and two revision clocks. Match the visible minute to the second-precision timestamp. Interpret the metadata’s EST label as UTC−5, including during daylight saving time. The template displays the midnight hour as 24 and as 12 a.m. on the same date. Check the dated GameTrax ID, both team IDs and Eastern tip. When the entire GameTrax box is absent, require the game weekday in the opening and corroborate both teams as above. Reject conflicting records even when a previous score matches. A capture after cutoff supplies publisher-revision evidence only. The feed gives no publication time, so `published_utc` is null.

Check archive digests before isolating the AP story. For a Common Crawl length flag, require the complete MSN story with both closing containers, the share footer and the start of the later comments section. On FOX pages with explicit revision metadata, require the publisher block after the story, the closing article tag and both closing document tags. Reject other truncations. Exclude tickers, promotions, sharing controls and comments. Preserve the original capture and its truncation flag.

For [NBC Sports](https://www.nbcsports.com/nba/news/chris-paul-to-make-his-return-for-clippers-sunday-vs-sixers), check the byline, both metadata timestamps and monthly sitemap revision. Some migrated recaps carry timestamps earlier than the scheduled start. Interpret the UTC wall clock as Eastern as well and take the later time. Require a reviewed passage naming both teams and the weekday. A Christmas Day preview can instead identify the holiday in both the title and the opening when the printed team record also matches. Preserve a Field Level Media credit as wire copy, even when the page lists a local editor.

For NBC injury stories without box-score terms, require an availability headline, a specific status and injury details. [Short lineup reports](https://www.nbcsports.com/nba/news/kyle-lowry-out-saturday-for-toronto-raptors) need at least 170 words. They must identify an absence and replacement with scoring and rebounding or assist averages, or give separate lineup updates for the two teams.

On [The Nigerian Voice](https://www.thenigerianvoice.com/sports/100876/iguodalas-boost-for-nuggets-against-76ers.html), check the Sports News section and NBF News byline, the local issue date and the scheduled fixture. The canonical metadata uses the music category for this sports article. Require the same article number, slug, headline and opening in the metadata and visible story. Drop the photo caption.

For AP listings in FOX Sports’ NBA articles and The Gazette’s sports archive, check the explicit Eastern tip, weekday and both teams’ records against the schedule and earlier results. Use the later of the GMT and Mountain timestamps for each Gazette publication and revision. Exclude the sportsbook line and automated production credit from the selected capsule while preserving the original response. To count as editorial coverage, an AP capsule shorter than 230 words must include injuries and at least 80 words of analysis before the injury list, with both teams named and a scouting detail.

For a reviewed FOX rematch, the previous game’s UTC date can equal the new game’s local date. Pin both game IDs and the original capsule text digest. Verify the preceding day’s venue pairing, tip, winner and score before omitting that single prior-result sentence. Apply the usual content and outcome screens to the excerpt.

Some shorter AP listings on FOX give a statistical comparison and both injury lists. For each team, require at least two previous-season averages and two records. For all AP capsules, exclude incomplete prior-season overall records. For short statistical comparisons, check every stated split (overall, conference, division or venue) against the previous regular season, excluding Cup finals. Save the checked records, game ID and exact text digest in the review receipt. Replay requires an exact match and assigns these listings to the statistical tier, behind any editorial source.

For dated FOX previews, both the headline and the URL must give the scheduled date. For an unlabeled, undated FOX story, require both teams in the URL, headline and opening and a same-day Eastern publication. Check the opening for the scheduled weekday or Christmas and language describing the upcoming game. When a reviewed column names the opponent later or omits the weekday, verify the text digest, a passage naming both teams, both previous opponents and scores, and any printed records. Without a dated headline, require the weekday or a reference to New Year’s Eve for a Dec 31 game.

For the FOX Sports Ohio lineup series, match the venue side, both records, Eastern tip and any game number. Require five starters for each club and a pregame notes section. A road TV/radio listing may precede tip by half an hour only with the host city, game number and records in both the headline and lineups. Omit the broadcast listing and keep the scheduled cutoff.

The 2019–20 FOX Sports stories list tips to the hour. Require the weekday, both entering records and the hour to match. Require publication and revision to precede that hour by at least 60 minutes. Preserve the printed time in the receipt and omit it from the extracted text. For short early-season stories, also require both injury lists and at least 80 words comparing the teams, including four win–loss figures. All 120 figures in the 30 qualifying short editions matched the previous regular season.

For [STATS previews on CBS GameTracker](https://web.archive.org/web/20131201212346id_/http://www.cbssports.com/nba/gametracker/preview/NBA_20131201_GS@SAC), use the archive timestamp as the availability bound. Verify both names in order, the game date and the scheduled Eastern tip. Require the story game code to match the URL. For the layout with an inline copyright instead, check the content ID and both canonical and social links against the URL. Extract only the preview paragraphs before the STATS credit, preserving player and team names without feed IDs.

For [previews archived on ESPN](https://web.archive.org/web/20140205190726id_/http://espn.go.com/nba/preview?gameId=400489608), check the original and canonical game IDs, ordered teams, date or tip and story heading. Require a capture within the 48 hours ending at cutoff. The only exception is a pre-tip page with an embedded pregame article. Match that article’s game ID, tip, headline, byline and complete text to the visible preview. Use the later of publication and revision as `publisher_revision` only if both clocks precede or equal the cutoff. Reject in-progress and postgame editions.

Verify the displayed timestamp against that later clock. Data Skrive capsules display publication, as do some signed Field Level Media stories. Require the Field Level Media signature in both copies to accept the earlier display or to attribute a story carried by the Associated Press to Field Level Media. For capsules, verify the AP credit, scheduled weekday and tip and both entering records. A HERO Sports byline also requires the full AP, Data Skrive and Sportradar credit.

In some 2015 STATS boxes on ESPN, the visible time has a literal `null` instead of a time zone. For those editions, require the machine-readable UTC tip and the printed Pacific time to match the schedule exactly. Verify both teams’ entering records in the credited story. For boxes with a printed month and day, check both against the Eastern game date.

For [Yahoo’s archived STATS previews](https://web.archive.org/web/20131107053956id_/http://sports.yahoo.com:80/nba/preview?gid=2013110522), check the game key, ordered teams, scheduled Eastern tip, writer or editor credit and matching byline and footer dates. When both include the minute, require the canonical game URL and use the last instant of that minute. Remove the photo or ad sidebar before extracting the paragraphs. Reject unrecognized markup.

For date-only Yahoo editions, require the day before the game, matching canonical and Open Graph links, the ordered box score link with the game ID, both entering records and a reviewed story digest. The canonical link can identify the game or the exact matchup headline. Use noon UTC on game day as the upper bound on the revision date worldwide. Leave publication time empty. If Common Crawl flags a length limit, require a complete story footer, closing HTML, Yahoo success and terminal comments, and a matching payload digest.

Credit signed STATS, AP and Field Level Media stories to the wire. For unsigned ESPN previews, require a reviewed text digest, both entering records and each team’s most recent opponent and score. Classify these as independent coverage. Verify the same prior games for reviewed wire excerpts. Omit paragraphs that give an incorrect record, including the dated Washington record in the Nov 7, 2016 Rockets preview. Retain the original words in all selected paragraphs. Keep score panels, video, advertising and related stories out of the table and preserve the original response for replay.

For [later GameTracker pages](https://web.archive.org/web/20200131213809id_/https://www.cbssports.com/nba/gametracker/preview/NBA_20200131_MEM@NO/), the archive capture itself must qualify by cutoff. Check the canonical game ID, date, ordered teams, scheduled Unix tip time, displayed publication date, byline and wire footer. In the preview panel, omit empty ad slots and any paragraph projecting a record conditional on winning or losing. Keep the score and recap panels out of the text.

For syndicated STATS pages, match the game's date and home team ID in the archive URL, any additional team IDs, and the ordered teams in the preview heading. Verify the ordered nicknames in the page metadata when present. Without a heading, require both team IDs and check the ordered nicknames against a two-team headline. Two older layouts need additional checks. The [Portland–Dallas edition](https://web.archive.org/web/20180403084434id_/http://scores.ottawasun.com/nba/preview.asp?g=2018040306&home=6&vis=22) names only Portland in the headline but carries both nicknames in order. The [Sacramento–Utah edition](https://web.archive.org/web/20190405191117id_/http://scores.torontosun.com/nba/preview.asp?g=2019040526&home=26&vis=23) lacks that metadata, so require both teams in the headline and an explicit upcoming matchup in the opening. For either layout, keep only consecutive numbered paragraphs and check the weekday and each team’s entering record or preceding opponent and score. For pregame captures require an update dated the game day or the day before and a capture in the 48 hours ending at cutoff. Extract only the scouting list and story paragraphs. For a reviewed story without its scouting list, verify the game ID and the complete opening paragraph naming both teams. Exclude final scores, recaps and adjacent news headlines.

Some later STATS captures retain a separately dated preview, even on links with `final=true`. Require the preceding calendar day as the update date, both team IDs, ordered names in the metadata, the fixture weekday and corroborating records or previous games for both clubs. For an isolated story with a game code alone in the page URL, require exactly one box score link in the discarded scoreboard panel and match its game code and both team IDs against the schedule. For AP stories, check the credit after any city dateline and the ordered matchup headline. For columns from 2016–17 onward, pin the headline and verify its team names and the dated matchup in the opening. If the headline names just one club, also pin an opening paragraph that names both teams and describes the scheduled game on the correct weekday.

A [later capture](https://web.archive.org/web/20160303164512id_/http://scores.nbcsports.com:80/nba/preview.asp?g=2016030220&home=20&vis=30) can display a scoreboard above the article. Require a `story_only` review, match the panel's game code and both team IDs to the archive URL, and discard the panel in full before the headline. Only take contiguous, consecutively numbered plain paragraphs through the story's own revision line. Reject any score widget or recap in the story. Pin the selected text digest, fixture ID and update date in the receipt.

For these editions, `publisher_date_bound` means the printed revision day had ended worldwide by noon UTC on game day. Use that conservative upper bound for `available_utc` and require it to precede or equal both cutoff and capture. Leave `published_utc` empty. Exclude same-day updates without a qualifying capture or a verified clock. Prefer a more precisely timed league or wire preview for the same game.

Modern NBA.com pages require an unstarted game, the scheduled matchup and tipoff, and a pregame capture. For older NBA.com pages, match the date and both clubs in the archived game URL and page title, then check the preview heading and opening. Match `NOH` only to the 2012–13 New Orleans Hornets. Extract only the preview paragraphs from a capture at or before cutoff. Other tabs can contain results. Keep original tracking parameters in archive receipts. For either generation, check the archive timestamp and payload digest. For Common Crawl, also verify the WARC file, byte range and completeness.

Use independent columns only when no league or wire preview qualifies. For regional columns, check the byline, the site’s club and both teams in the opening. Require both teams in the headline unless the reviewed fixture checks below establish the opponent. Match publication in Eastern time to the game date and any date in the canonical URL. Reconcile both publication and revision across the page metadata. For a scheduled post edited before publication, use the later timestamp.

For [On SI](https://www.si.com/nba/mavericks/onsi/news/dallas-mavs-vs-charlotte-hornets-preview-playoffs-kyrie-irving-luka-doncic), confirm the club, signed byline, canonical news article and timestamps against its quarterly sitemap. The sitemap revision must agree with the article update or trail it by exactly one second. Use the later time for the cutoff. A single-club headline needs a reviewed two-team passage with a dated fixture or a same-day game preview explicitly naming the opponent. Count visible paragraphs and headings from one, skip the recorded `omit` positions and verify the resulting text’s digest. Exclude hidden comment copies, unrelated headlines, embedded promotions and betting lines. Signed injury roundups must provide substantive availability details.

For [The Brooklyn Game](https://thebrooklyngame.com/nets-ready-for-challenge-against-new-look-76ers/), match the byline, headline, post and page metadata to the publisher’s sitemap. Check the displayed headline against the Parse.ly metadata and require both metadata blocks to agree on the author and timestamps. For a staff account, verify the individual byline in the article. Drop embedded tables, posts, video and contests. For [EssentiallySports](https://www.essentiallysports.com/nba-active-basketball-news-is-jalen-brunson-playing-tonight-against-the-san-antonio-spurs-latest-update-on-new-york-knicks-star-per-nba-injury-report/), verify the named author, NBA section and monthly sitemap revision. Only keep visible paragraphs that also appear in the article metadata. Both sources require a same-day publication, reviewed matchup passage and digest of the selected paragraphs, numbered from one.

Some dated Lake Show Life, Air Alamo, Space City Scoop and The Smoking Cuban pages show recaps before tipoff even when the metadata agrees. Require both UTC and the site’s local interpretation of the revision to clear cutoff. For older Raptors Republic pages with a one-hour discrepancy, require identical shifts on both timestamps, the same Eastern publication date and a saved sitemap corroborating the later Open Graph time. Use the later interpretation of each clock. A named month followed by a day and slash year, such as `Feb. 10/13`, must match the fixture.

For Raptors Republic, require a pregame category and a Gameday or Pregame headline. For the older Q&A format, verify the selected text by hash and exclude the tables and closing picks. A headline using “Highlights” as a verb also requires a reviewed passage naming the host and visitor with both entering records.

Bulls By The Horns gives the same publication clock time in UTC and with a local offset. Require both fields to agree on the wall clock. For publication and revision, use the latest instant implied by UTC, the printed offset or Chicago local time. Require a signed Game Previews article and verify any game number against the Bulls’ entering record. Keep the team headings on probable lineups and stop before the author profile.

For FanSided injury previews or links without a date, verify the fixture date in the headline or opening. Check any printed Eastern tip or records. For reviewed columns, verify the game ID and a verbatim matchup passage naming both teams. If the URL omits the date, require a same-day fixture reference and the archived quarterly sitemap entry. A single-club headline on a dated FanSided column needs the exact quarterly sitemap revision and a reviewed sentence within the first 1,100 characters that names both clubs, the day and the matchup. For a same-day opening sentence that says the home club is set to host the visitor, allow the day in the first 600 characters. Expand D.C. in a visiting club’s headline only for a verified Washington home game. A dated column published the night before requires a pinned selection, a matching sitemap revision and independent confirmation of the next day’s game in the text or records. Reject passages that refer to today or tonight. Use the latest publication or revision timestamp and stop at the last reviewed paragraph.

For reviewed dated FanSided columns, the text hash pins the selection after recorded paragraph omissions. Number these paragraphs from zero after filtering short or promotional blocks and contributor mentions. Only these columns can establish the matchup in a longer opening (up to 2,200 characters) or count distinct personnel and schedule details alongside basketball terms. Verify paired records printed in the headline. The `reviewed` field marks both single-article and wire-feed passage checks.

For Hoops Habit multi-game previews, require the quarterly sitemap revision to agree with the signed article. The [Christmas slate](https://hoopshabit.com/2012/12/24/the-happiest-day-of-the-year-a-preview-of-nbas-christmas-day-matchups/) provides the ordered cities, Eastern tip and a separate argument for each team. For the [TNT doubleheader](https://hoopshabit.com/2012/12/20/nba-thunder-vs-timberwolves-and-mavericks-vs-heat-preview/), check the same-day introduction, ordered matchup and visitor’s entering record. Keep the opening analysis and all five starting positions, ending before the bench and prediction paragraphs. Verify each selected section against its text checksum.

For Forum Blue & Gold and Warriors World, match the WordPress post IDs, Pacific and UTC publication and revision times, opponent in the title, both teams in the text and the tip. Verify the signed byline in the feed or on the matching Warriors World page saved under `data/raw/matchup_previews/bylines/`. Exclude posts with hidden promotional content. Omit ticket ads, score predictions and broadcast listings from the text.

For Warriors World’s *Inside the Scope*, match the ordered full team names, both entering records and Pacific tip. For Bourbon Street Shots, require the author and Central publication time on the page, plus the opponent or both teams in the opening of a same-day scouting column. For a plain matchup title, require both entering records. In both series, a scheduled post edited before publication must have a same-day edit. Use the later timestamp and retain the reviewed paragraphs by hash.

For short Arizona Sports, Sactown Sports and Cavaliers Nation lineup reports, compare the signed article with its feed and check both timestamp pairs. Verify the annual sitemap revision for Cavaliers Nation. Require both teams, the weekday and either a confirmed absence with lineup and scoring context or separate status lists for both teams with injury analysis. Omit embedded posts and promotions.

For Sactown Royalty posts preserved by The Kings Herald, verify the archive author ID, permalink, Pacific and UTC timestamps and the revision in the publisher’s sitemap. Require both teams and the weekday in the lead. Keep only reviewed paragraphs before the broadcast listings. Count these as independent coverage. For Ballers PH, apply the same timestamp and sitemap checks in Manila time. Match the printed local date and tip to the NBA fixture and verify both entering records. Keep only reviewed basketball passages in the commercial category.

For multi-page FanSided articles, keep consecutive pages linked from the first page. Verify each saved response, the canonical URL, the full article metadata and both timestamps. Use the last retrieval time for the combined text. The receipt pins the reviewed selection before removing closing score picks. Stop before a separate predictions page. For a short Beale Street Bears preview, require 180 words of analysis, both teams, the weekday, the ordered matchup and the correct tip.

For [CLE Sports Talk](https://clesportstalk.com/bucks-at-cavaliers-preview-game-71-of-82/), verify the signed feed entry, Eastern and UTC timestamps, sitemap revision, entering records, arena matchup and Eastern tip. A previous-evening edition must carry Cleveland’s correct game number. Require ten projected starters with scoring averages and keep the player analysis above the injury footer. For a reviewed Cavaliers Nation column, check the selected text against both clubs’ previous results. For the earlier *Game Preview* series in its WordPress feed, verify both UTC timestamps, the revision in the annual sitemap, the canonical link and the byline. Require both entering records, weekday and Eastern tip in the first paragraph. Stop before the embedded social posts.

For [All Heart in Hoop City](https://www.allheartinhoopcity.com/grizzlies-vs-jazz-preview/), match the signed Memphis game preview to the post ID, category, original headline and visible publication date. Check the feed’s local and GMT times in Central time and match the listed start to that night’s fixture. The receipt pins the chosen sentences. Exclude social embeds, unrelated material and injury estimates superseded by a later update in the same post. These independent previews cannot supply a team side.

For free, signed Chron and SFGATE scouting columns, verify the section, byline and canonical article ID. Both visible metadata clocks must agree with the structured article and the revision must match the saved sitemap. Match both clubs and the scheduled tip in Central or Pacific time. Verify the venue side and any listed Houston records or the two entering records in the Warriors game box. Keep reviewed paragraphs that occur in order in the article body. Exclude galleries, broadcast listings and unrelated games.

For [Rockets Fuel](https://rocketsfuel.com/rockets-vs-suns-pre-game-11-4-21/), verify the publication and sitemap revision, the date in the heading and URL, both records in visitor–home order and the scheduled Central tip. Keep the basketball analysis above the arena and uniform listings. For [The Strickland](https://www.thestrick.land/strick/game-day-new-york-knicks-atlanta-hawks-1-4-21), cross-check the author, heading and publication and revision times against the page metadata. Match the opponent, home court and date in the title. Replay only the reviewed paragraphs using the receipt’s selection and checksum, excluding predictions and comment prompts. Both sources count as independent coverage.

For [Oregon Sports News](https://oregonsportsnews.com/portland-trail-blazers-week-preview-munching-on-some-cupcakes-later-in-the-week/), check the signed weekly column, the publisher and the revision in the archived sitemap. Match the weekday, date, opponent and home court in the section heading. Keep the basketball analysis through *Matchup to Watch*. Exclude broadcast listings, picks and the other games in the column.

For Heat Nation's signed Game News previews, verify both records in the opening, the scheduled Eastern tip and the revision against the archived sitemap. For Denver Stiffs, require a named author, both teams in the preview title, both records in the matchup line, a venue and a matching tip. Some imports report the original publication time as the last modification in the sitemap. Use the later of that value and the embedded editorial update time. Reject conflicting creation dates and any revision after cutoff. The two teams and records can identify a preview posted the night before a game. Keep only article paragraphs, excluding betting lines, score predictions, broadcast listings and embedded posts.

Check labeled Eastern, Central, Mountain and Pacific tip times in the opening against the schedule. Some [numbered Oklahoma City previews](https://nowthatsthunderbasketball.com/2014/04/13/oklahoma-city-thunder-vs-indiana-pacers-preview-game-80-of-82/) print CST during daylight time. Omit that listing only when the weekday, date, local wall time, visiting and home teams and Thunder game number all agree, with no second tip in the body. Daily Thunder reuses titles, so verify that the article identifies the exact page and labels it as a preview. For Heartland Sports columns titled only with a game number and opponent, check the number against games already played and require a matching tip time and complete projected starting lineups for both teams. Exclude links to rolling packets.

For Last Word On Basketball, verify the author profile, dated link, article and page metadata, and sitemap revision. The reviewed opening sentence must identify both teams and the scheduled tip. Keep that sentence and the following analysis, excluding the rest of the roundup and embedded posts.

For Heavy, keep only signed same-day columns that name both teams and identify tonight’s game. The team sitemap labels the Eastern clock as UTC. Match that clock to the page’s Eastern time and use the later UTC time shown in the article metadata. Require matching publication and revision times. Pin the opening passage, paragraph count and text digest to exclude embedded posts and unrelated sections.

For Blogger, check the individual entry’s post ID, byline, permalink, publication and update times, including agreement with the server’s last modification time to the second. Gotham City Sports News columns require a printed signature, full date and visitor-first listing matching the headline. For Mavs Madness, match Dallas’s game number, both entering records, date and Central tip. Keep the two projected lineups and notes with the listing, excluding markets and other tables. These short Dallas entries count as statistical sources.

Use commercial excerpts only as a last resort. The receipt pins the game, paragraph numbers, character ranges and selected text hash. Keep complete basketball sentences from at least two passages totaling at least 230 words. Exclude odds, recommendations and promotions. Exposure to the publisher’s market views remains possible. For research independent of market commentary, exclude this category. Use only `text` for analysis. The original URLs, unfiltered pages and byline evidence are for provenance.

For Maddux Sports, check the WordPress post and signed page together. Match the local and UTC timestamps, both teams in order, game day and printed tip. For Doc Sports, match the signed byline, headline and game listing. Early editions can identify the game by weekday in the opening and a dated byline. Check the revision against the publisher’s saved sitemap. The page labels times as CST even when the sitemap observes daylight time. Use the end of the later possible minute for availability. In the comparison templates, check the entering records in the original lead, including lines omitted from the excerpt. Use a neutral matchup label in place of the promotional headline.

For Get More Sports, match the page headline and the GMS Previews byline, publication and revision metadata, and sitemap. Include the visible edit time when determining availability. Verify both teams, the dated Eastern tip and any listed records before selecting basketball passages. Use the same neutral matchup label as for Doc Sports.

Keep matchup analysis and omit embedded feeds, promotions, betting sections and reader polls. Require both teams in the title and lead. Check for a game-day reference in the title or body, or both teams’ exact pregame records.

The offline rebuild requires the saved team journals and `data/raw/matchup_previews/`, including receipts. A source hash covers the entire saved response, which can include several articles. The article ID and text hash identify the selection. Use `--upcoming` after saving the daily schedules. To fetch a Field Level Media window, pass `--after` and `--before` with UTC offsets. Repeat the rebuild after importing finals.

### League injury reports

Join `data/supplements/injury_reports.parquet` separately by `game_id`. Each row contains only the matching date and away-at-home block from the latest eligible saved [NBA injury report](https://official.nba.com/nba-injury-report-2026-27-season/). The printed edition must be within six hours of the cutoff. Both that timestamp and the PDF's last modification must precede or equal the cutoff. Without a modification time, the collector requires a pre-cutoff receipt. It always requires that receipt for games awaiting a final score.

`teams_with_rows` lists the teams with player entries. A missing team is unknown. A block marked as awaiting submission is ineligible. Injury reports never count as a team's game notes.

Use `.venv/bin/python scripts/collect_pilot.py --stage injuries --date YYYY-MM-DD` to capture a scheduled Eastern date. Keep the PDFs and their receipts together in `data/raw/injuries/`. Replay with `--stage injuries --offline` and verify with `--stage injuries --validate`.

### Extending the current season

For a new slate, run `scripts/capture_pregame_notes.py --date YYYY-MM-DD` with the Eastern schedule date, then `scripts/collect_recent_articles.py --upcoming` with the same Python interpreter. The article collector uses the saved fixtures and requires receipt of the actual bytes before or at the cutoff. After the games finish, save outcomes separately with `--date YYYY-MM-DD --outcomes` on the capture script. Import completed fixtures with `--recent-finals-through YYYY-MM-DD` and repeat the offline checks and index build above.

An impossible date on the cover puts the PDF in `needs_review`. The collector retains the file and its receipt. A manual match requires a recorded explanation in `header_review`. Check the rendered cover, unplayed schedule entry, opponent section and pregame records against the saved schedule. Preserve the printed text and flag any conflicting details.

Use the article collector without flags to extend the current-season journal, or with `--historical` for prior seasons. It preserves accepted revisions separately from the frozen snapshot. Some migrated articles describe an intervening game even though both publisher timestamps precede it. When the timestamps are identical and another game for that team intervenes, the collector requires an independent pregame capture. A live search cannot recover every archived version.

## Building a release

The maintainer builds from an already validated shared dataset:

```bash
.venv/bin/python scripts/nba_dataset.py validate
.venv/bin/python scripts/package_data.py --output data/releases/<new-release-tag> --release <new-release-tag>
```

The packager writes deterministic archives and rewrites the checked-in download
manifest only after every source checksum passes. It packages only the published
inventory, preserving source files and excluding unrelated work. Raw parts are
bounded below GitHub's per-asset limit. Portable manifest copies describe the
fresh-clone layout; the maintainer's original manifest is untouched.

Commit the code and download manifest together. Upload the verified archives to a
draft GitHub Release targeting that commit, verify uploaded asset sizes/digests,
then publish and test the public downloader. Published release assets are fixed by
the checked-in checksums; use a new tag and manifest for a changed dataset. A
different release should use a separate checkout/data directory.

## What each table means

| Table | One row represents | Current scope |
| --- | --- | --- |
| `games` | A scheduled game, with identity, date, cutoff, split and eligibility | 16,829 source rows; `franchise_game` identifies the 16,821 NBA franchise games. The 8 exhibitions remain auditable but never enter model features. |
| `features` | An eligible game and its 252 numeric pregame features | 15,717 games; exactly the frozen values and missingness. |
| `labels_train/dev/test` | A game's result, including home-win label and final scores | All catalog outcomes, physically separated by split. Model loaders select eligible game IDs explicitly. |
| `feature_lineage` | A target game, home/away side, and earlier contributing game | 1,328,789 links; ordered histories and missing-box indicators. |
| `box_score_games` | Completed-game metadata such as duration and source identity | 16,810 games; kept outside the pregame catalog. |
| `team_box_scores` | One side's normalized completed-game statistics | 33,620 team-game rows. |
| `player_box_scores` | One player's normalized appearance | 356,205 rows. |
| `sources` | A normalized box score's provenance record | 16,810 entries; provider, original response reference, hash and retrieval evidence. Other source references live with notes and market observations. |
| `notes` | An admitted game/document link | 2,064 documents for 1,922 games; a selected corpus, not league-wide coverage. |
| `note_pages` | An admitted document page, including its exact citation lines | 53,294 pages; existing extracted text, without re-extracting PDFs. |
| `note_texts` | A review/extraction text record | Includes documents outside the admitted BAM corpus; preserves the original review evidence. |
| `market_prices` | A timestamped market observation or derived horizon observation | 9,640 rows across 2,410 games; `record_kind` distinguishes cutoff, tipoff and horizon records. |
| `market_audit` | A market-matching decision and its audit-only fields | 2,424 evaluated games, including unmatched decisions. |
| `predictions` | One model/run/stage's probability for one game | 14,568 historical gradient-boosting forecasts. |

A scheduled game may lack features, a forecast or notes. These are different
coverage questions. The 1,104 feature exclusions are recorded in `games.exclusion`;
all have fewer than the required earlier games. The first TRAIN season has usable
features but no earlier-season boosting model, explaining another forecast gap.

The feature cohort is unchanged:

| Split | Seasons | Feature-eligible games |
| --- | --- | ---: |
| TRAIN | 2012–13 through 2023–24 | 13,457 |
| DEV | 2024–25 | 1,123 |
| TEST | 2025–26 | 1,137 |

## Maintainer storage

Worktrees share the canonical git-ignored data directory. The public processed release already uses Parquet for analytics. It keeps original source bytes separately with digests and a resolver for historical paths. Repacking PDFs or HTML into a table would lose their native audit workflow. Local migration snapshots and legacy directories can overlap the published tables; sizes alone do not establish that they are disposable.

Validate integrity from the repo environment:

```sh
.venv/bin/python scripts/nba_dataset.py validate
.venv/bin/python scripts/validate_gradient_boosting.py
.venv/bin/python scripts/validate_notes_v2.py
.venv/bin/python scripts/validate_polymarket.py
.venv/bin/python scripts/notes_snapshot.py validate data/processed
```
