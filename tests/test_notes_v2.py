"""Checks for pregame source matching, timing, extraction and indexing."""
import base64
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from datetime import date
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_notes_v2 as notes
import capture_pregame_notes as prospective
import collect_matchup_previews as previews
import collect_recent_articles as articles
import index_pregame_notes as pregame
from notes_snapshot import availability_time
from collect_pilot import stamp
from validate_notes_v2 import api_notes_blocks, archived_notes_list, validate_packet_excerpt

CONFIG = json.loads(notes.CONFIG_PATH.read_text())


def game(game_id, start, home, away, season=2024, home_score=110, away_score=100, date=None):
    return {"game_id": game_id, "scheduled_start_utc": start, "game_date_et": date or start[:10], "season": season,
            "home_abbr": home, "away_abbr": away, "home_team": {"BOS": "Boston Celtics", "NYK": "New York Knicks",
            "PHI": "Philadelphia 76ers", "CLE": "Cleveland Cavaliers"}[home],
            "away_team": {"BOS": "Boston Celtics", "NYK": "New York Knicks", "PHI": "Philadelphia 76ers",
                          "CLE": "Cleveland Cavaliers"}[away], "home_score": home_score, "away_score": away_score}


def capture(ts, original, digest, status="200"):
    return {"timestamp": ts, "original": original, "digest": digest, "statuscode": status, "cdx_source": "x"}


class NotesV2Tests(unittest.TestCase):
    def test_revision_cannot_report_an_intervening_result_or_updated_standings(self):
        prior = game("prior", "2024-12-17T23:30:00Z", "BOS", "PHI", home_score=101, away_score=92)
        target = game("match", "2024-12-19T00:00:00Z", "NYK", "BOS", date="2024-12-18")
        index = articles.game_index([prior, target])
        records = {("match", "away"): (16, 7), ("match", "home"): (13, 9)}
        cutoff = notes.cutoff_of(target, CONFIG)

        def invalid(text, updated="2024-12-18T00:05:00Z"):
            revision = stamp(updated)
            nearby = articles.nearby_games(index, target, revision)
            return articles.premature_result(target, nearby, records, text, revision, cutoff)

        story = "The Celtics are coming off a 101–92 victory over the Sixers."
        self.assertTrue(invalid(story))
        self.assertTrue(invalid("Boston (16-7) visits New York.", "2024-12-17T17:25:00Z"))
        self.assertFalse(invalid("A win would bring Boston to 16-7."))
        self.assertFalse(invalid("Boston (15-7) faces the Sixers tonight."))
        self.assertFalse(invalid(story, "2024-12-18T03:00:00Z"))
        self.assertFalse(invalid("An earlier 110-100 victory."))
        other = game("other", prior["scheduled_start_utc"], "CLE", "PHI", home_score=99, away_score=88)
        for text, expected in (("Cleveland beat the Sixers 99-88.", True), ("Boston beat the Sixers 99-88.", False)):
            self.assertEqual(articles.premature_result(target, [other], records, text,
                                                      stamp("2024-12-17T18:00:00Z"), cutoff), expected)

    def test_archived_cover_requires_complete_first_stream_and_page_marker(self):
        def prefix(title="PAGE 1"):
            def operand(value):
                return b"<" + value.encode("utf-16-be").hex().encode() + b">"
            stream = zlib.compress(b"BT " + operand(title) + b" Tj ET\nBT [" + operand("Cavs")
                                   + b" -240 " + operand("at Boston") + b"] TJ ET\n")
            return (b"%PDF-1.4\n3 0 obj\n<</Type /Page\n/Parent 1 0 R\n/Contents 4 0 R>>\nendobj\n"
                    b"4 0 obj\n<</Filter /FlateDecode /Length " + str(len(stream)).encode() + b">>\nstream\n"
                    + stream + b"\nendstream\nendobj\n5 0 obj\n")

        raw = prefix()
        self.assertEqual(notes.archived_cover_text(raw), "=== PDF PAGE 1 ===\nPAGE 1\nCavs at Boston")
        for malformed in (prefix("PAGE 2"), prefix("PAGE 1\x00"), raw.split(b"endstream")[0],
                          raw.replace(b"Contents 4", b"Contents 5"), raw.replace(b"3 0 obj", b"6 0 obj")):
            with self.assertRaises(ValueError):
                notes.archived_cover_text(malformed)

    def test_truncated_packet_retains_only_the_reviewed_opponent_section(self):
        def page(obj, lines):
            commands = b"BT /F1 10 Tf 36 740 Td " + b"".join(
                b"(" + line + b") Tj 0 -14 Td " for line in lines) + b"ET"
            stream = zlib.compress(commands)
            return (b"%d 0 obj\r\n<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]"
                    b"/Resources<</Font<</F1 9 0 R>>>>/Contents %d 0 R>>\r\nendobj\r\n"
                    b"%d 0 obj\r\n<</Filter/FlateDecode/Length %d>>\r\nstream\r\n"
                    % (obj, obj + 1, obj + 1, len(stream)) + stream + b"\r\nendstream\r\nendobj\r\n")

        raw = (b"%PDF-1.5\r\n1 0 obj\r\n<</Type/Catalog/Pages 2 0 R>>\r\nendobj\r\n"
               b"2 0 obj\r\n<</Type/Pages/Count 3/Kids[3 0 R 5 0 R 7 0 R]>>\r\nendobj\r\n"
               b"9 0 obj\r\n<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>\r\nendobj\r\n"
               + page(3, [b"Nets at Knicks"] + [b"Last game 111 points 44 rebounds"] * 22)
               + page(5, [b"Schedule"])
               + page(7, [b"CURRENT OPPONENT - KNICKS"] + [b"Knicks lead series 2 to 1"] * 22
                      + [b"NEXT OPPONENT - BULLS"]))
        text = notes.archived_matchup_excerpt(raw, 3, [1, 23], "Knicks")
        self.assertIn("111 points 44 rebounds", text)
        self.assertIn("=== PDF PAGE 3 ===", text)
        self.assertNotIn("BULLS", text)
        self.assertNotIn("Schedule", text)
        source = dict(scope="matchup_pages", raw_format="pdf_prefix", extraction="matchup_trace", source_page=3)
        self.assertEqual(pregame.pdf_selection(source, text), ("notes_section", text))
        with self.assertRaises(ValueError):
            pregame.pdf_selection(dict(source, source_page=2), text)
        for number, lines, name in [(3, [1, 24], "Knicks"), (3, [1, 23], "Bulls"), (3, [0, 23], "Knicks"),
                                    (3, [1, 25], "Knicks"), (1, [1, 23], "Knicks"), (2, [1, 1], "Knicks")]:
            with self.assertRaises(ValueError):
                notes.archived_matchup_excerpt(raw, number, lines, name)
        with self.assertRaises(ValueError):
            notes.archived_matchup_excerpt(raw.rsplit(b"endstream", 1)[0], 3, [1, 23], "Knicks")

    def test_dallas_forms_require_all_three_complete_pages_and_the_current_series(self):
        fixture = dict(season=2019, game_id="dal", home_abbr="DAL", away_abbr="MEM",
                       home_team="Dallas Mavericks", away_team="Memphis Grizzlies",
                       scheduled_start_utc="2020-03-07T01:30:00Z")
        records = {("dal", "home"): (38, 25), ("dal", "away"): (31, 31)}

        def stream(label, command=b""):
            content = command + b"BT <" + label.encode("utf-16-be").hex().encode() + b"> Tj ET"
            body = zlib.compress(content)
            return str(len(body)).encode(), b">>\nstream\n" + body + b"\nendstream\nendobj\n"

        raw = b"%PDF-1.4\n"
        for i in range(1, 4):
            n = 2 * i + 2
            size, payload = stream(f"2019-20 DALLAS MAVERICKS Game Notes PAGE {i}", b"/TPL%d Do\n" % i)
            raw += (b"%d 0 obj\n<</Type /Page\n/Parent 1 0 R\n/Contents %d 0 R>>\nendobj\n"
                    b"%d 0 obj\n<</Filter /FlateDecode /Length " % (n - 1, n, n)) + size + payload
        for i, text in enumerate(("DALLAS MAVERICKS (38-25) VS. MEMPHIS GRIZZLIES (31-31) "
                                  "Regular Season Game #64 PROBABLE STARTERS", "HOW THE MAVERICKS WERE BUILT",
                                  "3/6/20 Dallas 7:30 pm SERIES HISTORY VS. GRIZZLIES", "NEXT GAME"), 10):
            size, payload = stream(text)
            raw += (b"%d 0 obj\n<</Filter /FlateDecode /Type /XObject\n/Subtype /Form\n/FormType 1\n"
                    b"/BBox [0.00 0.00 576.00 756.00]\n/Resources <<>>\n/Length " % i) + size + b" " + payload
        text = notes.mavericks_excerpt(raw, fixture, records)
        self.assertEqual(text.count("=== PDF PAGE"), 3)
        self.assertIn("SERIES HISTORY VS. GRIZZLIES", text)
        self.assertNotIn("NEXT GAME", text)
        source = dict(scope="opening_pages", raw_format="pdf_prefix", extraction="utf16be_forms")
        self.assertEqual(pregame.pdf_selection(source, text), ("notes_section", text))
        with self.assertRaises(ValueError):
            pregame.pdf_selection(source, text.partition("=== PDF PAGE 3")[0])
        for bad in (raw.split(b"13 0 obj")[0][:-30], raw.replace(b"/Contents 6", b"/Contents 4")):
            with self.assertRaises(ValueError):
                notes.mavericks_excerpt(bad, fixture, records)
        with self.assertRaises(ValueError):
            notes.mavericks_excerpt(raw, fixture, {**records, ("dal", "away"): (31, 32)})
        with self.assertRaises(ValueError):
            notes.mavericks_excerpt(raw, dict(fixture, scheduled_start_utc="2020-03-07T02:30:00Z"), records)

    def test_program_notes_keep_only_reviewed_pages_and_original_numbers(self):
        text = pregame.page_text({1: "Sponsor", 2: "Team notes", 3: "Other game", 4: "Head to head", 5: ""})
        source = {"scope": "program_notes", "program_pages": [2, 4]}
        self.assertEqual(pregame.pdf_selection(source, text),
                         ("notes_section", "=== PDF PAGE 2 ===\nTeam notes\n\n=== PDF PAGE 4 ===\nHead to head"))
        self.assertEqual(pregame.pdf_selection({}, text), ("pdf", text))
        for selection in ([], [4, 2], [2, 2], [0], [5], [6]):
            with self.assertRaises(ValueError):
                pregame.pdf_selection(dict(source, program_pages=selection), text)

    def test_reviewed_packet_sections_keep_the_physical_page_and_stop_at_the_next_opponent(self):
        analysis = "The guards defend well on the road. " * 25
        first = "PROBABLE STARTING LINEUP\n" + analysis
        page = "OTHER GAMES\nTONIGHT’S OPPONENT\nBoston Celtics\n" + analysis + "\nNEXT OPPONENT\nChicago"
        cover = notes.packet_excerpt(first, 1)
        excerpt = notes.packet_excerpt(page, 4, "Celtics")
        self.assertEqual(excerpt, "=== PDF PAGE 4 ===\nTONIGHT’S OPPONENT\nBoston Celtics\n" + analysis.strip())
        source = dict(scope="packet_excerpt", source_page=4)
        self.assertEqual(pregame.pdf_selection(source, excerpt), ("scouting_section", excerpt))
        self.assertEqual(pregame.pdf_selection(dict(source, source_page=1), cover), ("pdf_excerpt", cover))
        with self.assertRaises(ValueError):
            pregame.pdf_selection(source, cover)
        for value in (analysis, page + "\n" + page, page.replace("Boston Celtics", "Knicks"), "OPPONENT NOTES Celtics"):
            self.assertIsNone(notes.packet_excerpt(value, 4, "Celtics"))
        self.assertIsNone(notes.packet_excerpt(analysis, 1))

    def test_front_page_scouting_column_keeps_neither_standings_nor_anniversary(self):
        column = "BEAR NECESSITIES\nGrizzlies host the Clippers. " + "The second unit has played well. " * 25
        footer = "THIS DAY IN GRIZZLIES HISTORY"
        page = "Clippers 41-37\n" + column + "\n.\n+\n" + footer + "\nOlder game"
        text = notes.packet_excerpt(page, 1, "Clippers")
        self.assertEqual(text, "=== PDF PAGE 1 ===\n" + column.strip())
        source = dict(scope="packet_excerpt", source_page=1, header_checks={"section": "BEAR NECESSITIES"})
        self.assertEqual(pregame.pdf_selection(source, text), ("scouting_section", text))
        for bad in (column, page.replace("host the Clippers", "host the Kings"), page + "\n" + footer,
                    footer + "\n" + column, column + "\n" + page):
            self.assertIsNone(notes.packet_excerpt(bad, 1, "Clippers"))
        self.assertIsNone(notes.packet_excerpt(page, 1))

    def test_advance_packet_requires_the_actual_previous_record_and_never_exposes_that_cover(self):
        prior = game("first", "2024-11-20T22:00:00Z", "BOS", "PHI")
        other = game("other", "2024-11-20T23:00:00Z", "CLE", "NYK")
        today = game("second", "2024-11-21T23:00:00Z", "NYK", "BOS")
        history = [prior, other, today]
        before = notes.records_before(history)
        analysis = "The Celtics have two guards back in the rotation. " * 20
        front = "Boston Celtics (0-0) at New York Knicks (0-1) on November 21, 2024\nProbable starters\n" + analysis
        page = "OPPONENT NOTES\n" + analysis
        source = dict(raw_path="packet.pdf", source_page=2, header_checks={"manual_date_and_matchup_verified": True})
        doc = dict(team="NYK", pages=1, tier="archive_proven", source=source)
        text = notes.packet_excerpt(page, 2, "Celtics")

        def replay(cover=front, article=doc, selected=text):
            with patch("validate_notes_v2.pdf_pages", return_value=[cover, page]):
                validate_packet_excerpt(article, selected, today, history, before, CONFIG)

        replay()
        columns = "Boston Celtics\nNovember 21, 2024\nNew York Knicks\n(0-0) (0-1)\n" + analysis
        replay(columns)
        with self.assertRaises(AssertionError):
            replay(columns.replace("(0-0) (0-1)", "(0-1) (0-0)"))
        for replacement in ("Celtics (0-1)", "Celtics (2-0)", "Celtics (12-5)"):
            with self.assertRaises(AssertionError):
                replay(front.replace("Celtics (0-0)", replacement))
        with self.assertRaises(AssertionError):
            replay(article=dict(doc, tier="site_timestamped"))
        with self.assertRaises(AssertionError):
            replay(article=dict(doc, source=dict(source, source_page=1)), selected=notes.packet_excerpt(front, 1))
        with self.assertRaises(AssertionError):
            replay(selected=text + " Unrelated.")

    def test_stale_date_requires_matching_records_game_number_and_unplayed_schedule_row(self):
        fixture = game("second", "2024-11-21T23:00:00Z", "NYK", "BOS")
        before = {("second", "home"): (8, 6), ("second", "away"): (10, 5)}
        analysis = "The Celtics have two guards back in the rotation. " * 20
        front = "Boston Celtics (10-5) at New York Knicks (8-6)\nSeason Game #15\nNovember 19, 2024\n" + analysis
        page = "TONIGHT’S OPPONENT\n" + analysis
        source = dict(raw_path="packet.pdf", source_page=2,
                      header_checks={"manual_date_and_matchup_verified": True, "schedule_page": 3})
        doc = dict(team="NYK", pages=1, tier="site_timestamped", source=source)

        def replay(cover=front, row="11/21 vs. Boston"):
            with patch("validate_notes_v2.pdf_pages", return_value=[cover, page, row]):
                validate_packet_excerpt(doc, notes.packet_excerpt(page, 2, "Celtics"), fixture, [fixture], before, CONFIG)

        replay()
        for row in ("11/21 vs. Boston 22-25", "11/21 at Boston", "11/22 vs. Boston", "11/21 vs. Philadelphia"):
            with self.assertRaises(AssertionError):
                replay(row=row)
        for wrong in (front.replace("#15", "#14"), front.replace("10-5", "10-4")):
            with self.assertRaises(AssertionError):
                replay(cover=wrong)

    def test_packet_statistics_verify_both_table_headings_and_preceding_games(self):
        fixture = game("a", "2024-11-21T23:00:00Z", "PHI", "BOS")
        before = {("a", "home"): (4, 9), ("a", "away"): (10, 5)}
        cover = "Philadelphia 76ers (4-10) vs. Boston Celtics (10-5)\nSeason Game #14\nNovember 21, 2024\n" + "Player " * 100
        page = ("Through November 19 (4-9) PHILADELPHIA 76ERS 2024-2025 REGULAR SEASON STATISTICS\n"
                + "1 2 3 4 " * 40 + "\nThrough November 19 (10-5) BOSTON CELTICS 2024-2025 REGULAR SEASON STATISTICS\n"
                + "5 6 7 8 " * 40)
        source = dict(scope="packet_excerpt", raw_path="packet.pdf", source_page=2,
                      header_checks={"manual_date_and_matchup_verified": True, "statistics_through": "2024-11-19"})
        doc = dict(team="PHI", pages=1, tier="archive_proven", source=source)
        selected = notes.packet_statistics(page, 2, fixture, before, "2024-11-19")
        self.assertEqual(pregame.pdf_selection(source, selected), ("pdf_excerpt", selected))
        with patch("validate_notes_v2.pdf_pages", return_value=[cover, page]):
            validate_packet_excerpt(doc, selected, fixture, [fixture], before, CONFIG)
            intervening = game("b", "2024-11-20T22:00:00Z", "BOS", "CLE")
            with self.assertRaises(AssertionError):
                validate_packet_excerpt(doc, selected, fixture, [intervening, fixture], before, CONFIG)
            with self.assertRaises(AssertionError):
                validate_packet_excerpt(dict(doc, tier="site_timestamped"), selected, fixture, [fixture], before, CONFIG)
        for bad in (page.replace("4-9", "4-10"), page.replace("BOSTON CELTICS", "NEW YORK KNICKS"),
                    page.replace("November 19", "November 21"), page + "\n" + page):
            self.assertIsNone(notes.packet_statistics(bad, 2, fixture, before, "2024-11-19"))

    def test_archived_preview_bullets_require_the_right_opponent_and_both_boundaries(self):
        fixture = dict(game("g", "2020-03-01T23:00Z", "PHI", "BOS"),
                       home_abbr="POR", home_team="Portland Trail Blazers")
        detail = "• Boston's starting lineup has averaged eight more rebounds per game over the last four meetings. " * 2
        notes = "\n".join(["GAME NOTES", detail.strip(), detail.strip(), detail.strip()])
        text = f"SERIES NOTES\nAll time record\n{notes}\nINJURY NOTES\nRoster\nBROADCAST NOTES\nCoverage"
        row = dict(publisher="POR", kind="matchup_preview", title="Portland hosts Boston", text=text)
        self.assertEqual(articles.preview_notes(fixture, row), ("notes_section", notes))
        self.assertIsNone(articles.preview_notes(fixture, dict(row, byline="Associated Press")))
        for broken in [text.replace("INJURY NOTES", "Channels"), text.replace("Boston", "Cleveland"),
                       text.replace("•", "Result:", 1), text.replace("•", "• Tickets ", 1)]:
            self.assertIsNone(articles.preview_notes(fixture, dict(row, text=broken)))

    def test_nets_capsule_requires_an_unambiguous_entering_record(self):
        fixture = dict(game("g", "2020-02-01T23:00Z", "PHI", "BOS"),
                       home_abbr="BKN", home_team="Brooklyn Nets")
        detail = "Boston has averaged seven more rebounds per game over the last three meetings. " * 5
        notes = "ABOUT THE CELTICS\nThe Celtics are 32-15.\n" + detail.strip()
        row = dict(publisher="BKN", kind="matchup_preview", title="Nets vs. Celtics", text="Game day\n" + notes)
        before = {("g", "away"): (32, 15), ("g", "home"): (21, 26)}
        self.assertEqual(articles.preview_notes(fixture, row, before), ("scouting_section", notes))
        self.assertIsNone(articles.preview_notes(fixture, row))
        for text in (notes.replace("32-15", "21-26"), notes.replace("CELTICS", "KNICKS"), notes + "\n" + notes,
                     notes + "\nARENA BAG POLICY\nLeave bags at home.", notes + "\nThey are 6-4 at home."):
            self.assertIsNone(articles.preview_notes(fixture, dict(row, text=text), before))

    def test_thunder_opponent_scouting_requires_both_headings(self):
        fixture = dict(game("g", "2020-02-01T23:00Z", "PHI", "BOS"),
                       home_abbr="OKC", home_team="Oklahoma City Thunder")
        detail = "Boston has averaged seven more rebounds per game over the last three meetings. " * 5
        notes = "Opponent Breakdown\n" + detail.strip()
        text = f"Thunder Status\n{notes}\nMatchup Focus\nOther content"
        row = dict(publisher="OKC", kind="matchup_preview", title="Thunder host Celtics", text=text)
        self.assertEqual(articles.preview_notes(fixture, row), ("scouting_section", notes))
        for broken in (text.replace("Matchup Focus", "Video"), text.replace("Boston", "Atlanta"),
                       text.replace("Matchup Focus", "Video\nMatchup Focus"), text + "\nOpponent Breakdown"):
            self.assertIsNone(articles.preview_notes(fixture, dict(row, text=broken)))

    def test_raptors_game_day_requires_the_opposing_heading(self):
        fixture = dict(game("g", "2015-01-01T23:00Z", "PHI", "BOS"),
                       home_abbr="TOR", home_team="Toronto Raptors")
        detail = "The Celtics are shooting well above their season average and lead the league in assists. " * 5
        notes = "Game Notes\nRaptors\nThe starters are healthy.\nCeltics\n" + detail.strip()
        row = dict(publisher="TOR", kind="matchup_preview", title="Game Day: Raptors vs. Celtics",
                   text="Starting lineups\nGame preview\n" + notes)
        self.assertEqual(articles.preview_notes(fixture, row), ("notes_section", notes))
        self.assertIsNone(articles.preview_notes(fixture, dict(row, text=notes.replace("\nCeltics\n", "\nHeat\n"))))
        self.assertIsNone(articles.preview_notes(fixture, dict(row, title="Weekend roundup")))

    def test_preview_removes_the_voting_guide_and_win_total_but_keeps_injuries(self):
        def paragraphs(*lines):
            return articles.story_text([dict(type="paragraph", text=s) for s in lines])

        self.assertEqual(paragraphs("Rebounding", "VOTE THE NORTH", "The 2016 NBA All-Star Game",
                                    "Cast your ballot."), "Rebounding")
        self.assertEqual(paragraphs("Defense", "Overcoming The Odds", "Last year", "An over/under of 45.",
                                    "Injury Report:", "Backup unavailable."),
                         "Defense\nInjury Report:\nBackup unavailable.")
        self.assertIn("Rim protection", paragraphs("Overcoming The Odds", "Rim protection", "Injury Report:"))
        self.assertEqual(paragraphs("Injuries", "The Mavericks are favored according to ESPNBET by 1½ points.",
                                    "Dallas (26-22) at Detroit (23-24)"),
                         "Injuries\nDallas (26-22) at Detroit (23-24)")

    def test_scouting_sections_keep_the_matchup_without_site_furniture(self):
        def extract(team, *lines):
            item = dict(title="Game Preview", contentExpanded=[dict(type="paragraph", text=s) for s in lines])
            return articles.article_body(team, item)

        text = "The Cavaliers average over ten offensive rebounds per game. " * 8
        for parts in (["INDIANA SCOUTING REPORT" + text], ["CLEVELAND SCOUTING REPORT", text]):
            kind, body = extract("GSW", "Warriors visit the Cavaliers", "(8-0)", "(3-5)", "Tickets",
                                 *parts, "Featured promotion", "Live stats")
            self.assertEqual(kind, "scouting_section")
            self.assertEqual(body, "Warriors visit the Cavaliers\n(8-0)\n(3-5)\nSCOUTING REPORT\n" + text.strip())
        archived = "Warriors vs. Cleveland\n\nFIND TICKETS\n CLEVELAND SCOUTING REPORT \n\n" + text
        self.assertEqual(extract("GSW", archived), ("scouting_section", "SCOUTING REPORT\n" + text.strip()))
        half = "Cleveland has been scoring fewer points despite a rotation featuring the same starters. " * 3
        kind, body = extract("GSW", "CLEVELAND SCOUTING REPORT" + half, half, "Featured promotion", text)
        self.assertEqual((kind, body), ("scouting_section", "SCOUTING REPORT\n" + half.strip() + "\n" + half.strip()))
        self.assertEqual(extract("OKC", "Quotable", "Scouting Report", text)[0], "scouting_section")
        matchup = ["SCOUTING THE BOBCATS", text, "SCOUTING THE CAVALIERS", text]
        self.assertEqual(extract("CHA", *matchup, "Tune in")[0], "scouting_section")
        self.assertEqual(extract("CHA", *matchup, "SCOUTING THE HEAT", text)[0], "matchup_preview")
        self.assertEqual(extract("GSW", "CLEVELAND SCOUTING REPORT", "Tune in")[0], "matchup_preview")
        self.assertEqual(extract("BKN", "News\nABOUT THE CAVALIERS\n" + text),
                         ("scouting_section", "ABOUT THE CAVALIERS\n" + text.strip()))
        for team in ("PHI", "LAC"):
            self.assertEqual(extract(team, "Shoots", "Opponent Outlook:", text, "Injury Report", "Unrelated"),
                             ("scouting_section", "Opponent Outlook:\n" + text.strip()))
            self.assertEqual(extract(team, "Opponent Outlook", text, "Live scores")[0], "matchup_preview")

    def test_team_preview_omits_sponsor_blocks_before_measuring_content(self):
        lines = ["Last meeting: Boston won at home.", "Find season-long&nbsp;NBA odds on the Betway Sportsbook.",
                 "Not in Betway's sports betting states? Register here.",
                 "The Knicks rely on their bench.PREDICTION: Boston 108, New York 102",
                 "Come join us at the game!"]
        text = articles.story_text([dict(type="paragraph", text=s) for s in lines])
        self.assertEqual(text, "Last meeting: Boston won at home.\nThe Knicks rely on their bench.")

    def test_dallas_capsules_need_both_teams_and_exclude_the_betting_line(self):
        paragraph = "The starters have improved their shooting over the last five games. " * 5
        mavs = "About the Mavs: " + paragraph.strip()
        cavs = "About the Cavaliers (7-3): " + paragraph.strip()
        blocks = [dict(type="paragraph", text=s) for s in
                  [mavs + " . . . The Mavericks are favored by two points.", cavs, "Twitter"]]
        self.assertEqual(articles.scouting_section("DAL", blocks), mavs + "\n" + cavs)
        blocks[1]["text"] += " Standings pending CHECK TONIGHT’S BOS-NYK RESULTS here. Another observation."
        self.assertEqual(articles.scouting_section("DAL", blocks), mavs + "\n" + cavs + " Another observation.")
        self.assertFalse(articles.scouting_section("DAL", blocks[1:]))
        self.assertFalse(articles.scouting_section("DAL", [blocks[1]] * 2))

    def test_paired_lineup_notes_are_one_publishers_section(self):
        def extract(lines):
            item = dict(title="Behind the Numbers", contentExpanded=[dict(type="paragraph", text=s) for s in lines])
            return articles.article_body("NOP", item)

        first = ["NEW ORLEANS (4-5)", "Last game", "First lineup", "Notes: This unit has started four games."]
        second = ["MIAMI (6-3)", "Last game", "Second lineup", "Notes: Miami had twenty assists on Friday."]
        self.assertEqual(extract(["Overview", *first, *second, "Sponsor"]), ("notes_section", "\n".join(first + second)))
        compact = [first[0] + " Last game", first[-1], second[0] + " Last game", second[-1]]
        self.assertEqual(extract(compact + ["Sponsor"]), ("notes_section", "\n".join(compact)))
        self.assertEqual(extract(first)[0], "matchup_preview")
        self.assertEqual(extract(first + ["Other section"] + second)[0], "matchup_preview")

    def test_pelicans_notes_require_both_team_sections_for_the_right_day(self):
        fixture = dict(game("no", "2024-12-02T23:00Z", "BOS", "CLE"),
                       home_abbr="NOP", home_team="New Orleans Pelicans")
        url = "https://www.nba.com/pelicans/news/shootaround"

        def parse(second, day="2024-12-02"):
            item = dict(title="Pelicans shootaround update: Starting guard ruled out", permalink=url,
                        type="article", status="publish", date=day + "T15:00Z", modified=day + "T16:00Z")
            parts = ["NEW ORLEANS (9-9)", "Projected starters", "Notes: The home team has won two straight.",
                     second + " (12-6)", "Projected starters", "Notes: The visitors allow few second chances."]
            item["contentExpanded"] = [dict(type="paragraph", text=p) for p in parts]
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("NOP", url, b"html", [fixture], notes.records_before([fixture]), 60)

        self.assertEqual(parse("CLEVELAND")["kind"], "notes_section")
        self.assertIsNone(parse("DETROIT"))
        self.assertIsNone(parse("CLEVELAND", "2024-12-01"))
        self.assertFalse(articles.candidate_title("Starting guard ruled out vs Cavaliers"))

    def test_shootaround_about_prior_win_requires_both_printed_records_and_tag(self):
        fixture = dict(game("no", "2024-12-02T23:00Z", "BOS", "CLE"),
                       home_abbr="NOP", home_team="New Orleans Pelicans")
        url = "https://www.nba.com/pelicans/news/shootaround"
        before = {("no", "home"): (9, 9), ("no", "away"): (12, 6)}

        def parse(record="12-6", tag="20241202/CLENOP", last=6):
            parts = ["CLEVELAND (" + record + ")", "Projected starters", "Notes: The visitors are healthy.",
                     "NEW ORLEANS (9-9)", "Projected starters", "Notes: The home team may rest a guard."]
            item = dict(title="Pelicans shootaround update: Guards shine in win over Warriors", permalink=url,
                        type="article", status="publish", date="2024-12-02T15:00Z", modified="2024-12-02T16:00Z",
                        taxonomy={"games": {"1": tag}} if tag else {},
                        contentExpanded=[dict(type="paragraph", text=p) for p in parts])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("NOP", url, b"html", [fixture], before, 60,
                                               retrieved="2024-12-03T12:00Z", reviewed_lines=[1, last])

        self.assertEqual(parse()["kind"], "notes_section")
        self.assertIsNone(parse(record="13-6"))
        self.assertIsNone(parse(tag=None))
        self.assertIsNone(parse(tag="20241202/BOSNOP"))
        self.assertIsNone(parse(last=3))

    def test_prose_shootaround_needs_the_fixture_tag_and_a_detailed_matchup(self):
        fixture = dict(game("no", "2024-12-02T23:00Z", "BOS", "CLE"),
                       home_abbr="NOP", home_team="New Orleans Pelicans")
        url = "https://www.nba.com/pelicans/news/shootaround"
        item = dict(title="Pelicans shootaround: Center questionable", permalink=url,
                    type="article", status="publish", date="2024-12-02T15:00Z", modified="2024-12-02T16:00Z")

        def parse(tag="20241202/CLENOP", opponent="Cleveland", paragraphs=20):
            item["taxonomy"] = {"games": {"1": tag}}
            lead = f"New Orleans will host {opponent} tonight at the arena."
            story = "The visitors will look to pressure the guards to force turnovers and score in transition."
            item["contentExpanded"] = [dict(type="paragraph", text=p) for p in [lead] + [story] * paragraphs]
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("NOP", url, b"html", [fixture], notes.records_before([fixture]), 60)

        self.assertEqual(parse()["kind"], "matchup_preview")
        self.assertIsNone(parse("20241202/BOSNOP"))
        self.assertIsNone(parse(opponent="Boston"))
        self.assertIsNone(parse(paragraphs=6))

    def test_brooklyn_column_needs_a_matching_scouting_heading_and_fixture_tag(self):
        fixture = dict(game("nets", "2024-12-02T23:00Z", "BOS", "CLE"),
                       home_abbr="BKN", home_team="Brooklyn Nets")
        url = "https://www.nba.com/nets/news/feature"
        item = dict(title="Nets vs. Cavaliers: A larger role for the bench", permalink=url, type="article",
                    status="publish", date="2024-12-02T15:00Z", modified="2024-12-02T16:00Z")
        with patch.object(articles, "article_state", return_value=item):
            def parse(name):
                item["contentExpanded"] = [dict(type="paragraph", text=p) for p in (
                    "A long feature about Brooklyn. " * 90, "ABOUT THE " + name,
                    "The Cavaliers (12-6) allow few second chances. " * 10)]
                return articles.article_record("BKN", url, b"html", [fixture], notes.records_before([fixture]), 60)

            self.assertIsNone(parse("CAVALIERS"))
            item["taxonomy"] = {"games": {"1": "20241202/CLEBKN"}}
            self.assertEqual(parse("CAVALIERS")["kind"], "matchup_preview")
            self.assertIsNone(parse("BULLS"))

    def test_team_feed_selects_only_one_exact_permalink_and_its_original_credit(self):
        fixture = game("g", "2024-12-02T23:00Z", "BOS", "CLE")
        url = "https://www.nba.com/celtics/game_preview/preview-20241202-CLEBOS"
        api = "https://www.nba.com/celtics/api/content/tag/game-preview?page=3"
        item = dict(title="Game Preview: Cavaliers at Celtics", permalink=url, date="2024-12-02T15:00Z",
                    modified="2024-12-02T16:00Z", status="publish", type="article", author={"name": "Posting editor"},
                    contentExpanded=[dict(type="paragraph", text='addByline("Writer","STATS LLC");'),
                                     dict(type="paragraph", text="Boston will host the Cavaliers tonight. " * 18)])
        other = dict(item, permalink=url + "-recap", contentExpanded=[dict(type="paragraph", text="Final score")])

        def parse(items, source=api):
            raw = json.dumps(dict(entity={"slug": "game-preview"}, pages=4, pageNext=4, items=items)).encode()
            return articles.article_record("BOS", url, raw, [fixture], notes.records_before([fixture]), 60, api_url=source)

        row = parse([other, item])
        self.assertEqual(articles.wire_credit(row), "STATS")
        self.assertEqual(row["api_url"], api)
        self.assertTrue(row["path"].endswith(".json.gz"))
        self.assertNotRegex(row["text"], "Final score|addByline")
        self.assertIsNone(parse([other]))
        self.assertIsNone(parse([item, item]))
        self.assertIsNone(parse([item], api.replace("celtics", "cavaliers")))
        self.assertIsNone(parse([item], api.replace("page=3", "page=2")))
        self.assertIsNone(parse([dict(item, timestamp=1000)]))
        self.assertIsNone(parse([dict(item, modified="2024-12-02T22:01Z")]))
        item["contentExpanded"][0]["text"] = 'addByline("FIELD LEVEL MEDIA");'
        self.assertEqual(articles.wire_credit(parse([item])), "Field Level Media")

    def test_scouting_column_must_look_ahead_to_the_correct_weekday(self):
        fixture = game("g", "2024-12-02T23:00Z", "BOS", "CLE")

        def column(weekday):
            url = "https://www.nba.com/celtics/news/rebounding-against-cleveland"
            lead = f"Entering {weekday}'s home game against Cleveland, the Celtics lead the league in rebounds."
            item = dict(title="Rebounding against Cleveland", permalink=url, date="2024-12-02T15:00Z",
                        modified="2024-12-02T16:00Z", status="publish", type="article",
                        contentExpanded=[dict(type="paragraph", text='addPhoto("shot chart");'),
                                         dict(type="paragraph", text=lead + " The Celtics average ten rebounds. " * 22)])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("BOS", url, b"html", [fixture], notes.records_before([fixture]), 60)

        accepted = column("Monday")
        self.assertEqual(accepted["kind"], "matchup_preview")
        self.assertNotIn("addPhoto", accepted["text"])
        self.assertIsNone(column("Saturday"))

    def test_upcoming_story_requires_observation_before_cutoff_and_rechecks_after_final(self):
        final = game("g", "2024-12-02T23:00Z", "BOS", "CLE")
        pending = {k: v for k, v in final.items() if not k.endswith("_score")}
        url = "https://www.nba.com/celtics/news/preview-cavs"
        item = dict(title="Game Preview: Celtics vs Cavaliers", permalink=url, date="2024-12-02T15:00Z",
                    modified="2024-12-02T16:00Z", status="publish", type="article",
                    contentExpanded=[dict(type="paragraph", text="Boston will host the Cavaliers tonight. " * 18)])

        def payload():
            return ('<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": {"pageObject": item}}})
                    + '</script>').encode()

        def record(fixture, receipt):
            before = notes.records_before([final]) if "home_score" in fixture else {}
            return articles.article_record("BOS", url, payload(), [fixture], before, 60, retrieved=receipt)

        for bad in (None, "2024-12-02T15:59Z", "2024-12-02T22:00:01Z"):
            self.assertIsNone(record(pending, bad))
        receipt = "2024-12-02T22:00Z"
        saved = record(pending, receipt)
        self.assertEqual(saved["game_id"], "g")
        self.assertEqual(record(final, receipt), saved)
        with tempfile.TemporaryDirectory() as tmp:
            recent = Path(tmp) / "recent_notes"
            slate = Path(tmp) / "prospective_notes" / "2024-12-02"
            slate.mkdir(parents=True)
            fixture = dict(pending, tipoff_utc=final["scheduled_start_utc"])
            (slate / "manifest.json").write_text(json.dumps({"games": {"g": fixture}}))
            (recent / "articles").mkdir(parents=True)
            (recent / saved["path"]).write_bytes(gzip.compress(payload()))
            (recent / "articles.jsonl").write_text(json.dumps(dict(saved, retrieved_at_utc=receipt)) + "\n")
            (recent / "manifest.json").write_text('{"games": {}}')
            (recent / "outcomes.jsonl").write_text('{"game_id": "earlier"}\n')
            with patch.object(prospective, "season_finals", return_value={"earlier": {"game_id": "earlier"}}):
                prospective.validate_recent(recent, CONFIG)
        item["contentExpanded"][0]["text"] += "In a 110-100 home win over the Cavaliers."
        self.assertIsNone(record(final, receipt))

    def test_recap_with_publisher_in_another_paragraph(self):
        g = game("g", "2024-12-02T23:00Z", "BOS", "CLE")
        self.assertTrue(articles.reports_final(g, "BOS", "In a 110–100 home win over the Cavaliers, they rallied."))
        self.assertTrue(articles.reports_final(g, "CLE", "A 100-110 loss to Boston."))
        self.assertTrue(articles.reports_final(g, "BOS", "After tonight’s 110-100 trouncing of the Cavaliers."))
        self.assertTrue(articles.reports_final(g, "CLE", "After losing to the Celtics, 110-100, on Monday."))
        self.assertFalse(articles.reports_final(g, "CLE", "After losing to the Celtics, 110-100, on Saturday."))
        self.assertFalse(articles.reports_final(g, "CLE", "After losing to Chicago, 110-100, on Monday."))
        self.assertFalse(articles.reports_final(g, "CLE", "In a 100-110 loss to Chicago on Friday."))
        self.assertFalse(articles.reports_final(g, "CLE", "Last week’s 112-110 win over the Celtics."))

    def test_previous_meeting_does_not_become_a_rematch_preview(self):
        recap = "March 26, 2014\nDenver Nuggets\n103\nSan Antonio Spurs\n108\nSpurs hold off Nuggets\nKEY MOMENT"
        self.assertFalse(articles.preview_content("DEN", "Nuggets at Spurs Gameday", recap))
        for lead in ["They found their rhythm when they downed the Nets, 120-95, at home.",
                     "A 108-106 victory versus the Nets in front of a sellout crowd."]:
            story = lead + ' "We fought hard tonight." Next up, the same teams play on Friday.'
            self.assertFalse(articles.preview_content("BOS", "Celtics find rhythm versus Nets", story))
        self.assertFalse(articles.candidate_title("Blazers Bounce Back In NBA Cup Win Versus Timberwolves"))
        self.assertTrue(articles.candidate_title("Nets Look to Start Win Streak Versus the 76ers"))
        fixture = dict(game("rematch", "2014-01-31T00:00Z", "BOS", "CLE", date="2014-01-30"),
                       home_abbr="IND", home_team="Indiana Pacers")

        def parse(suffix):
            url = "https://www.nba.com/pacers/preview-pacers-cavaliers-" + suffix
            item = dict(title="Game Preview: Pacers vs Cavaliers", permalink=url, type="article", status="publish",
                        date="2014-01-30T15:00Z", modified="2014-01-30T16:00Z",
                        contentExpanded=[dict(type="paragraph", text="The Cavaliers visit Indiana tonight. " * 20)])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("IND", url, b"html", [fixture], notes.records_before([fixture]), 60)

        self.assertIsNone(parse("140122"))
        self.assertEqual(parse("140130")["game_id"], "rematch")

    def test_an_untitled_opponent_needs_the_same_days_labeled_outlook(self):
        fixture = game("preview", "2024-12-02T23:00Z", "PHI", "CLE")
        url = "https://www.nba.com/sixers/news/game-preview"

        def parse(opponent, day):
            item = dict(title="Game Preview | Home Opener", permalink=url, type="article", status="publish",
                        date=day + "T15:00Z", modified=day + "T16:00Z",
                        contentExpanded=[dict(type="paragraph", text=s) for s in (
                            "Philadelphia takes on Cleveland.", "Opponent Outlook:",
                            f"The {opponent} have improved on defense in their last three games. " * 9, "Follow Along")])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("PHI", url, b"html", [fixture], notes.records_before([fixture]), 60)

        self.assertEqual(parse("Cavaliers", "2024-12-02")["kind"], "scouting_section")
        self.assertIsNone(parse("Bulls", "2024-12-02"))
        self.assertIsNone(parse("Cavaliers", "2024-12-01"))

    def test_recycled_series_notes_are_never_the_report_for_another_team(self):
        def parse(team, lead, extra=False):
            fixture = dict(game("preview", "2024-12-02T23:00Z", "BOS", "CLE"), home_abbr=team,
                           home_team="Denver Nuggets" if team == "DEN" else "Phoenix Suns")
            url = "https://www.nba.com/" + articles.SLUGS[team] + "/news/preview"
            stale = "The Mavericks won their last four games in this series. " * 4
            blocks = [dict(type="paragraph", text=lead * 12)]
            if team == "DEN":
                blocks.append(dict(type="paragraph", text="SERIES NOTES\n" + stale))
            else:
                blocks.extend([dict(type="heading", text="Series Notes"), dict(type="paragraph", text=stale)])
            if extra:
                blocks.extend([dict(type="heading", text="Notes"),
                               dict(type="paragraph", text="The Suns have improved on defense. " * 5)])
            item = dict(title="Game Preview vs Cavaliers", permalink=url, type="article", status="publish",
                        date="2024-12-02T15:00Z", modified="2024-12-02T16:00Z", contentExpanded=blocks)
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record(team, url, b"html", [fixture], notes.records_before([fixture]), 60)

        lead = "The Cavaliers will try to improve their defensive record tonight. "
        self.assertIsNone(parse("DEN", "The Nuggets host Washington tonight. "))
        self.assertIsNone(parse("PHX", lead))
        for row, kind in [(parse("DEN", lead), "matchup_preview"), (parse("PHX", lead, True), "notes_section")]:
            self.assertEqual(row["kind"], kind)
            self.assertNotIn("Mavericks", row["text"])

    def test_live_game_blogs_can_keep_their_pregame_timestamp(self):
        self.assertTrue(articles.RESULT.search("End Q4: The Wolves fell at home."))
        self.assertTrue(articles.RESULT.search("[block:boxes=game_night_01112014]"))
        title = "GameDay Blog: Wolves vs. Jazz"
        self.assertFalse(articles.preview_content("MIN", title, "The game is underway."))
        self.assertTrue(articles.preview_content("MIN", title, "Pregame 1:30 PM: The Wolves will host Utah."))

    def test_older_notes_sections_stop_before_unrelated_content(self):
        def extract(team, *paras):
            blocks = [dict(type="paragraph", text=p) for p in paras]
            return articles.article_body(team, dict(title="Game Preview", contentStructured=blocks))

        notes = "The teams have split the first two meetings of the season. " * 3
        for team, parts in [
            ("MIA", ["Series Notes:", "- " + notes, "What to watch for:"]),
            ("DEN", ["SERIES NOTES\n" + notes]),
            ("IND", ["Matchup\nNoteworthy\n" + notes + "\nTickets\nBuy tickets"]),
            ("NYK", ["News and Notes:", notes]),
            ("OKC", ["In the Notes:", "- " + notes, "Broadcast info:"]),
        ]:
            kind, text = extract(team, "Intro", *parts, "More information")
            self.assertEqual(kind, "notes_section")
            self.assertIn("meetings of the season", text)
            self.assertNotRegex(text, "Intro|Tickets|More information|Broadcast|What to watch")
        self.assertEqual(extract("MIA", "Game Notes:", "- Short note")[0], "matchup_preview")

    def test_chicago_columns_separate_pregame_scouting_from_roundups_and_finals(self):
        g = dict(game("g", "2022-12-02T23:00Z", "BOS", "CLE", 2022),
                 away_abbr="CHI", away_team="Chicago Bulls")
        url = "https://www.nba.com/bulls/news/chuck-checks-in-12-02-22"
        preview = "CCI PREVIEW: " + "The Bulls face the Celtics tonight in Boston. " * 15

        def record(header, section=preview):
            lines = [header, section, "CCI 24 SECONDS NBA NEWS AND NOTES", "Unrelated game scores"]
            item = dict(title="Chuck Checks In - 12.02.22", permalink=url, date="2022-12-02T14:00Z",
                        modified="2022-12-02T15:00Z", status="publish", type="article",
                        contentExpanded=[dict(type="paragraph", text=p) for p in lines])
            raw = ('<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": {"pageObject": item}}})
                   + '</script>').encode()
            return articles.article_record("CHI", url, raw, [g], notes.records_before([g]), 60)

        row = record("GAME NIGHT FROM BOSTON: Bulls at Celtics")
        self.assertEqual(row["kind"], "matchup_preview")
        self.assertNotIn("Unrelated", row["text"])
        self.assertIsNone(record("FINAL FROM BOSTON: Bulls at Celtics"))
        self.assertIsNone(record("GAME NIGHT FROM BOSTON: Bulls at Celtics", "TV and radio " * 40))
        self.assertIsNone(record("GAME NIGHT FROM MIAMI: Heat at Bulls", "CCI PREVIEW: " + "Matchup " * 90))

    def test_denver_reprints_remain_shared_without_a_second_copy(self):
        row = dict(kind="matchup_preview", publisher="DEN", published_utc="2016-01-06T16:38:00Z",
                   title="Nuggets vs. Timberwolves Preview", byline="admin", text="A look at Minnesota.")
        self.assertEqual(articles.wire_credit(row), "Syndicated preview")
        alt = dict(row, title="Timberwolves vs. Nuggets Preview", text="By Taylor Bechtold/NBA.com\nMinnesota.")
        self.assertEqual(articles.wire_credit(alt), "Syndicated preview")
        for changes in (dict(kind="game_notes"), dict(publisher="MIN"), dict(published_utc="2017-01-06T16:38:00Z"),
                        dict(title="Nuggets discuss defending Minnesota")):
            self.assertIsNone(articles.wire_credit(dict(row, **changes)))

    def test_dated_spurs_column_is_a_shared_preview(self):
        fixture = dict(game("sa", "2015-03-20T23:30Z", "CLE", "BOS", 2014),
                       home_abbr="SAS", home_team="San Antonio Spurs")
        url = "https://www.nba.com/spurs/spurs-vs-celtics-3/20/15"
        body = "The San Antonio Spurs face the Boston Celtics Friday night. " + (
            "Boston averages 40 rebounds per game and ranks first in assists. " * 23)

        def record(title, text=body):
            item = dict(title=title, permalink=url, type="article", status="publish", date="2015-03-20T12:00Z",
                        modified="2015-03-20T12:30Z", contentExpanded=[dict(type="paragraph", text=text)])
            raw = ('<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": {"pageObject": item}}})
                   + '</script>').encode()
            return articles.article_record("SAS", url, raw, [fixture], notes.records_before([fixture]), 60)

        for title in ("Spurs vs Celtics 3/20/15", "Spurs vs. Celtics: 3/20/15"):
            self.assertEqual(articles.wire_credit(record(title)), "Syndicated preview")
        self.assertIsNone(record("Spurs vs Celtics 3/21/15"))
        self.assertIsNone(record("Spurs vs Hawks 3/20/15"))
        self.assertIsNone(record("Spurs vs Celtics 3/20/15", body.replace("Boston Celtics", "Miami Heat")
                                 .replace("Boston", "Miami")))

    def test_title_dates_records_and_result_headlines(self):
        title = "Wizards wrap homestand with Monday matinee against Bucks"
        self.assertFalse(articles.title_date_matches(title, "2018-01-06"))
        self.assertTrue(articles.title_date_matches(title, "2018-01-15"))
        for title in ["Things to Know: Cavs at Boston 11-29-26", "Game Preview | Sixers (12-10, 7-6 away) at Boston",
                      "Preview: Wizards face Raptors with Play-In seeding at stake",
                      "Preview: Nuggets wrap up road trip against the Raptors",
                      "Mavs-Suns preview: Playoff rematch should be entertaining",
                      "Game Notes: Celtics vs Sixers, Nov. 29, 2026", "Game Preview | Sixers 31/82"]:
            self.assertTrue(articles.candidate_title(title), title)
            self.assertTrue(articles.title_date_matches(title, "2026-11-29"), title)
        for title in ["Game Preview: Cavs at Boston 11/28", "Game Preview 11-29-25", "Game Preview November 28, 2026"]:
            self.assertFalse(articles.title_date_matches(title, "2026-11-29"))
        for title in ["Post-Game Notes: Celtics 107, 76ers 106", "Gameday: Celtics win 100-95",
                      "Game Preview and Wrap Up: Celtics vs Sixers", "Playoffs Game 4 Preview: Hawks vs Celtics",
                      "Cavs vs Celtics Game Time Change", "Knicks vs Celtics Injury Report",
                      "Magic's Top Performers vs. Pelicans: Nikola Vucevic",
                      "Oladipo Gives Advice to Current Indiana Hoosiers Basketball Team"]:
            self.assertFalse(articles.candidate_title(title, fixture_hint=True), title)

    def test_regular_season_stakes_are_distinct_from_playoff_games(self):
        for title in ("Nets vs. Pacers: Brooklyn Closes in on Playoffs on Way to Indiana",
                      "Playoff-Bound Brooklyn Hosts Miami in Regular Season Finale",
                      "Blazers Host Clippers in Early Season Playoff Re-Match",
                      "Hornets, Heat Meet Again in Potentially Playoff-Altering Showdown",
                      "Playoffs or Play-In? Sixers Host Nets Sunday Afternoon"):
            self.assertTrue(articles.candidate_title(title), title)
        for title in ("Celtics at Pacers: NBA Playoffs Game 2 Preview",
                      "Play-In Preview: Hawks vs. Heat", "Nets vs. Bucks Playoff Series Preview",
                      "Playoff-Bound Nets vs. Pacers Postgame Quotes", "Game Preview: Playoff Race Highlights"):
            self.assertFalse(articles.candidate_title(title, fixture_hint=True), title)

    def test_back_to_back_and_stale_game_tags(self):
        first = game("g1", "2024-11-01T23:00Z", "BOS", "CLE")
        second = game("g2", "2024-11-02T23:00Z", "PHI", "BOS")
        games = [first, second]
        before = notes.records_before(games)
        self.assertTrue(articles.tagged_game(first, "BOS", {"x": "20241101/CLEBOS"}))
        self.assertTrue(articles.tagged_game(first, "BOS", {"7": "11/1/2024 @ CLE (7)"}))
        self.assertFalse(articles.tagged_game(first, "BOS", {"7": "11/1/2024 @ PHI (7)"}))
        item = dict(title="Game Preview: Celtics at Sixers", date="2024-11-01T20:00Z",
                    modified="2024-11-01T21:00Z", type="article", status="publish",
                    contentStructured=[{"type": "paragraph", "text": "After facing the Cavs the Celtics play the Sixers. " * 12}])

        def record(slug):
            item["permalink"] = "https://www.nba.com/celtics/" + slug
            raw = ('<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": {"pageObject": item}}})
                   + '</script>').encode()
            return articles.article_record("BOS", item["permalink"], raw, articles.game_index(games), before, 60)

        self.assertIsNone(record("preview"))
        self.assertEqual(record("preview-241102")["game_id"], "g2")
        item["taxonomy"] = {"games": {"9": "20241030/NYKBOS"}}
        self.assertIsNone(record("preview"))
        self.assertEqual(record("preview-20241102")["match_basis"], "dated_path")
        self.assertEqual(record("preview-november-2-2024")["match_basis"], "dated_path")
        item["modified"] = item["date"]
        self.assertIsNone(record("preview-20241102"))
        item["modified"] = "2024-11-01T21:00Z"
        item["title"] = "Game Notes: Celtics (1-0) at Sixers (0-0)"
        self.assertEqual(record("preview")["match_basis"], "both_pregame_records")
        item["contentStructured"][0]["text"] = "Rockets scoring and defense. " * 35
        self.assertIsNone(record("preview-20241102"))

    def test_opening_records_must_be_attached_to_the_correct_sides(self):
        fixture = game("g", "2024-11-01T23:00Z", "BOS", "CLE")
        before = {("g", "away"): (4, 1), ("g", "home"): (2, 3)}
        tags = {"old": "20241019/CHIBOS"}

        def match(header, published="2024-11-01T13:00Z"):
            return articles.match_article([fixture], "BOS", stamp(published), tags, "/news/preview",
                                          "Game Preview: A second opportunity", header, before)

        lead = "Game Info: Boston (2-3) vs. Cleveland (4-1)"
        self.assertEqual(match(lead), (fixture, "printed_team_records"))
        self.assertEqual(match("Cavs (4-1) at Celtics (2-3)"), (fixture, "printed_team_records"))
        self.assertEqual(match("Cavs (2-3) at Celtics (4-1)"), (None, None))
        self.assertEqual(match("Knicks (4-1) at Boston (2-3)"), (None, None))
        self.assertEqual(match(lead, "2024-10-31T17:00Z"), (None, None))

    def test_road_trip_headline_requires_a_matching_lead_and_both_records(self):
        fixture = game("opening", "2024-11-01T23:00Z", "CLE", "BOS")
        url = "https://www.nba.com/celtics/news/road-trip"

        def record(title="Road trip ends in Cleveland", home="Cavaliers (0-0)", lead=None,
                   day="2024-11-01", paragraphs=10):
            text = (lead or f"Boston Celtics (0-0) at {home}. ") + (
                "The visitors rely on defense and rebounding to score points. " * paragraphs)
            item = dict(title=title, permalink=url, status="publish", type="article",
                        date=day + "T15:00Z", modified=day + "T16:00Z",
                        contentExpanded=[dict(type="paragraph", text=text)])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("BOS", url, b"html", [fixture], notes.records_before([fixture]), 60)

        self.assertEqual(record()["kind"], "matchup_preview")
        self.assertIsNone(record(home="Cavaliers (0-1)"))
        self.assertIsNone(record(home="Knicks (0-0)"))
        self.assertIsNone(record(title="Road trip ends in Chicago"))
        self.assertIsNone(record(title="Postgame quotes from Cleveland"))
        lead = "Boston will face Cleveland tonight. "
        self.assertEqual(record(lead=lead, paragraphs=24)["kind"], "matchup_preview")
        self.assertIsNone(record(lead=lead, day="2024-10-31", paragraphs=24))
        self.assertIsNone(record(lead=lead))

    def test_opponent_outlook_requires_a_fixture_in_the_lead(self):
        fixture = game("g", "2024-11-01T23:00Z", "BOS", "PHI")
        url = "https://www.nba.com/sixers/news/road-trip"

        def record(title="Starting a road trip", opponent="Boston", weekday="Friday", stale=False, section=True,
                   preface=None, published="2024-11-01T15:00Z"):
            blocks = [dict(type="paragraph", text=preface or f"Philadelphia will face Boston on {weekday}. "),
                      dict(type="paragraph", text="The starters force turnovers and score in transition. " * 12)]
            if section:
                blocks.extend([dict(type="heading", text="Opponent Outlook"),
                               dict(type="paragraph", text=f"{opponent} relies on its perimeter shooting. " * 12),
                               dict(type="heading", text="Follow Along")])
            item = dict(title=title, permalink=url, status="publish", type="article", contentExpanded=blocks,
                        taxonomy={"games": {"1": "20241031/PHICLE"}} if stale else {},
                        date=published, modified="2024-11-01T16:00Z")
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("PHI", url, b"html", [fixture], notes.records_before([fixture]), 60)

        row = record()
        self.assertEqual(row["kind"], "scouting_section")
        self.assertNotIn("starters", row["text"])
        self.assertIsNone(record(opponent="Cleveland"))
        self.assertIsNone(record(title="Sixers vs. Cavaliers"))
        self.assertIsNone(record(stale=True))
        title = "Sixers start their trip in Boston"
        self.assertEqual(record(title, stale=True)["match_basis"], "game_day_sentence")
        self.assertIsNone(record(title, stale=True, weekday="Thursday"))
        self.assertIsNone(record(title, stale=True, section=False))
        preface = "Philadelphia (0-0) at Boston (0-0)"
        previous = "2024-10-31T22:00Z"
        self.assertEqual(record(preface=preface, published=previous)["kind"], "scouting_section")
        self.assertIsNone(record(preface=preface, published="2024-10-31T21:59Z"))
        self.assertIsNone(record(preface="Philadelphia (0-1) at Boston (0-0)", published=previous))
        self.assertIsNone(record(preface=preface, published=previous, opponent="Cleveland"))

    def test_feed_discovery_reads_headings_when_the_title_omits_the_fixture(self):
        link = "https://www.nba.com/sixers/news/back-on-the-road"
        game_day = "2024-11-01"
        fixture = game("g", game_day + "T23:00Z", "BOS", "PHI")
        blocks = [dict(type="heading", text="Opponent Outlook"),
                  dict(type="paragraph", text="Boston relies on its perimeter shooting. " * 14),
                  dict(type="heading", text="Follow Along")]
        item = dict(permalink=link, title="A short trip", type="article", date=game_day, contentExpanded=blocks)
        other = dict(item, permalink=link + "-other", contentExpanded=blocks[1:])

        def read(url):
            return json.dumps({"items": [item, other]}).encode(), {"resolved_url": url}

        with patch.object(articles, "fetch", side_effect=read), patch.object(articles.time, "sleep"):
            urls, failures, _ = articles.discover("PHI", "76ers", game_day, game_day,
                                                  articles.game_index([fixture]), upcoming=True)
        self.assertEqual((urls, failures), ([link], {}))

    def test_reviewed_preview_requires_a_dated_game_and_a_substantive_exact_selection(self):
        fixture = game("g", "2024-11-01T23:00Z", "BOS", "PHI")
        url = "https://www.nba.com/sixers/news/starting-five"
        lead = "Philadelphia will face the Boston Celtics Friday evening."
        analysis = "The starters will need to force turnovers and score in transition. " * 22

        def record(span=(2, 3), title="A different starting five", opening=lead, tail="Related Content", **changes):
            blocks = [dict(type="paragraph", text=t) for t in ("By Writer", opening, analysis, tail)]
            item = dict(title=title, permalink=url, status="publish", type="article", contentExpanded=blocks,
                        date="2024-11-01T15:00Z", modified="2024-11-01T16:00Z") | changes
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("PHI", url, b"html", [fixture], notes.records_before([fixture]), 60,
                                               reviewed_lines=list(span), retrieved="2026-01-01T00:00Z")

        row = record()
        self.assertEqual((row["match_basis"], row["lines"]), ("reviewed_selection", [2, 3]))
        self.assertEqual(row["text"], lead + "\n" + analysis.strip())
        self.assertIsNone(record(tail="After losing to the Celtics, 110-100, on Friday, they fly home."))
        self.assertIsNone(record(tail="More Coverage: Game Action Gallery | Postgame Cleanup: The win"))
        self.assertIsNone(record(tail="“Defense helped,” he said after the win against the Celtics."))
        self.assertEqual(record(tail="“Defense helped,” he said after the win against the Knicks.")["text"],
                         row["text"])
        for span in ((0, 3), (2, 2), (3, 3), (2, 4), (2, 5)):
            self.assertIsNone(record(span))
        self.assertIsNone(record(opening=lead.replace("Friday", "Saturday")))
        self.assertIsNone(record(title="76ers vs. Cavaliers"))
        self.assertIsNone(record(modified="2024-11-01T22:01Z"))
        self.assertIsNone(record(date="2024-10-31T23:00Z"))
        self.assertIsNone(record(taxonomy={"games": {"7": "20241101/PHICLE"}}))
        early = dict(date="2024-10-31T23:00Z", modified="2024-10-31T23:00Z")
        self.assertEqual(record(title="76ers at Celtics", **early)["text"], row["text"])
        for lead_in in ("Friday's 7 p.m. game against Boston is the opener.",
                        "Game No. 2 against Boston will tip off Friday.",
                        "Boston and Philadelphia collide Friday."):
            self.assertIsNotNone(record(opening=lead_in))
        pair = ("Philadelphia’s matchup against Boston will be a rematch. "
                "Everyone expects it will be a close game at the arena on Friday.")
        self.assertIsNotNone(record(title="76ers prepare for Celtics", opening=pair, **early))
        for invalid in (pair.replace("Friday", "Thursday"), pair.replace("Boston", "Denver"),
                        pair.replace("Everyone", "The next trip starts soon. Everyone")):
            self.assertIsNone(record(title="76ers prepare for Celtics", opening=invalid, **early))
        self.assertIsNone(record(opening=pair, **early))
        self.assertEqual(record(**early, taxonomy={"games": {"7": "20241101/PHIBOS"}})["text"], row["text"])
        self.assertIsNone(record(title="76ers at Celtics", opening=lead.replace("Friday", "tonight"), **early))
        self.assertIsNone(record(title="76ers at Celtics", date="2024-10-30T23:00Z"))

    def test_reviewed_records_require_the_dated_game_or_a_correct_closing_listing(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "PHI"),
                       away_abbr="DAL", away_team="Dallas Mavericks")
        before = {("g", "away"): (12, 11), ("g", "home"): (14, 9)}
        listing = "DALLAS MAVERICKS (12-11) at BOSTON CELTICS (14-9)"
        paragraph = "Friday's game pits the Mavericks (12-11) against the Celtics (14-9)."

        def matches(selection):
            return articles.reviewed_records(fixture, "DAL", selection, before, same_day=True)

        self.assertTrue(matches("Scouting details\n" + listing))
        self.assertTrue(matches(paragraph + "\nScouting details"))
        self.assertFalse(matches(paragraph.replace("Friday", "Saturday")))
        self.assertFalse(matches(listing.replace("12-11", "11-12")))
        self.assertFalse(matches("BOSTON CELTICS (14-9) at DALLAS MAVERICKS (12-11)"))
        self.assertFalse(matches(listing + "\nAn unrelated game"))

        title = "Mavs-Celtics preview: A guard's All-Star snub"
        detail = "The Celtics are forcing turnovers and limiting points in the paint. " * 23
        body = "Here’s what else to look for in Boston:\n" + detail + "\n" + listing

        def select(text=body, headline=title):
            return articles.reviewed_selection(fixture, "DAL", "matchup_preview", headline, text, text,
                                               [1, 3], {}, before, True)

        self.assertEqual(select()[0], "matchup_preview")
        self.assertIsNone(select(body.replace("12-11", "11-12")))
        self.assertIsNone(select(body.replace("Here’s what else", "What")))
        self.assertIsNone(select(headline=title + " and betting odds"))

    def test_short_named_previews_require_a_confirmed_fixture(self):
        fixture = dict(game("g", "2024-11-02T00:00Z", "BOS", "PHI", date="2024-11-01"),
                       away_abbr="UTA", away_team="Utah Jazz")
        detail = "Boston has made more shots and taken more rebounds per game over the last six road trips. " * 9
        text = "The Utah Jazz will play the Celtics tonight.\nTipoff is set for 6 p.m. MT.\n" + detail

        def select(body=text, today=True):
            return articles.reviewed_selection(fixture, "UTA", "matchup_preview", "Jazz head to Boston",
                                               body, body, [1, 3], {}, {}, today)

        self.assertEqual(select()[0], "matchup_preview")
        self.assertIsNone(select(text.replace("6 p.m.", "7 p.m.")))
        self.assertIsNone(select(text.replace("tonight", "tomorrow")))
        self.assertIsNone(select(today=False))
        preview = "GAME PREVIEW\nDate: Nov. 1, 2024Tip-Off Time: 7 p.m. CT\nOpponent Breakdown\nBoston\nMatchup Focus\n"
        self.assertTrue(articles.reviewed_tip(fixture, "OKC", preview, False))
        self.assertFalse(articles.reviewed_tip(fixture, "OKC", preview.replace("Nov. 1", "Nov. 2"), False))
        self.assertFalse(articles.reviewed_tip(fixture, "OKC", preview.replace("7 p.m.", "7:30 p.m."), False))

    def test_jazz_table_below_a_player_feature_matches_the_fixture_and_clock(self):
        fixture = dict(game("g", "2024-11-02T00:00Z", "BOS", "PHI", date="2024-11-01"),
                       away_abbr="UTA", away_team="Utah Jazz")
        url = "https://www.nba.com/jazz/news/starting-five"
        before = {("g", "away"): (3, 2), ("g", "home"): (2, 4)}
        text = "Utah will use its starters to put pressure on the ball and force turnovers. " * 26

        def record(opponent="Boston", record="2-4", side="home", clock="6 p.m.", heading="KEY MATCHUP",
                   edited="2024-11-01T14:00Z", tag="20241101/UTABOS", archive=None):
            blocks = [dict(type="paragraph", text=s) for s in [
                text, "STATSUtah (3-2, 2-1 away / No. 5)", f"{opponent} ({record}, 1-2 {side} / No. 10)",
                heading + " *The Celtics defend the perimeter.", "BROADCAST INFORMATION Time: " + clock + " MT"]]
            blocks[0]["html"] = "<p>Different words</p>"
            blocks[1]["html"] = "<strong>STATS<br>Utah (3-2, 2-1 away / No. 5)</strong>"
            item = dict(title="A new look for the starting five", permalink=url, status="publish", type="article",
                        taxonomy={"games": {"1": tag}}, contentExpanded=blocks,
                        date="2024-11-01T16:00Z", modified=edited)
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("UTA", url, b"__NEXT_DATA__", [fixture], before, 60, archive=archive)

        row = record()
        self.assertEqual(row["match_basis"], "matchup_table")
        self.assertIn("STATS Utah", row["text"])
        self.assertTrue(row["text"].startswith(text.rstrip()))
        self.assertNotIn("BROADCAST", row["text"])
        with patch.object(articles, "archive_time", return_value=stamp("2024-11-01T20:00Z")):
            self.assertEqual(record(archive={"captured": True})["text"], row["text"])
            self.assertIsNone(record(archive={"captured": True}, side="away"))
        for mismatch in (dict(opponent="Cleveland"), dict(side="away"), dict(record="3-4"), dict(clock="7 p.m."),
                         dict(heading="HIGHLIGHTS"), dict(edited="2024-11-01T23:01Z"), dict(tag="20241101/UTACLE")):
            with self.subTest(mismatch=mismatch):
                self.assertIsNone(record(**mismatch))

    def test_reviewed_magic_key_notes_require_a_dated_shootaround_and_both_boundaries(self):
        fixture = dict(game("g", "2016-01-08T23:00Z", "BOS", "PHI"),
                       away_abbr="ORL", away_team="Orlando Magic")
        detail = "Boston has averaged seven more rebounds per game over the last six meetings. " * 2
        body = "\n".join(["By StaffJan. 8, 2016", "Injury Report", "Availability", "Key Notes",
                          detail, detail, detail, "Quick Game Analysis", "Quote of the Shootaround"])

        def select(text=body):
            return articles.reviewed_selection(fixture, "ORL", "matchup_preview", "On the Fast Break: Magic vs. Celtics",
                                               text, text, [4, 7], {}, {}, True)

        kind, passage = select()
        self.assertEqual(kind, "notes_section")
        self.assertTrue(passage.startswith("Key Notes\n"))
        self.assertNotIn("Injury Report", passage)
        for part in ("Jan. 8", "Quick Game Analysis", "Key Notes", "Quote of the Shootaround"):
            self.assertIsNone(select(body.replace(part, "Missing")))

    def test_suns_preview_requires_the_named_matchup_and_all_three_sections(self):
        fixture = dict(game("g", "2013-11-11T01:00Z", "PHI", "BOS", date="2013-11-10"),
                       home_abbr="PHX", home_team="Phoenix Suns")
        detail = "Boston has averaged seven more rebounds per game over the last six meetings. " * 6
        body = "\n".join(["The Celtics have a deep bench.", "KEY MATCHUP", detail,
                          "OPPONENT X-FACTOR", detail, "FINAL THOUGHT", "The center is available tonight. " + detail])

        def select(text=body, headline="Suns seek a repeat against the Celtics", today=True):
            return articles.reviewed_selection(fixture, "PHX", "matchup_preview", headline,
                                               text, text, [1, 7], {}, {}, today)

        self.assertEqual(select()[0], "matchup_preview")
        self.assertIsNone(select(body.replace("OPPONENT X-FACTOR", "Other coverage")))
        self.assertIsNone(select(body.replace("tonight", "tomorrow")))
        self.assertIsNone(select(headline="Suns prepare for the Knicks"))
        self.assertIsNone(select(today=False))

    def test_knicks_numbered_preview_requires_the_tag_and_exact_tip_or_same_day_byline(self):
        fixture = game("g", "2024-11-01T23:00Z", "NYK", "PHI")
        tags = {"1": "20241101/PHINYK"}
        lines = [f"{i}. " + "Philadelphia has forced turnovers and collected rebounds on the road. " * 3
                 for i in range(1, 6)]
        tip = "7:00 PM ET | Madison Square Garden"
        byline = "5 Things to Know, by Author"

        def select(header=tip, body=lines, games=tags, same_day=False):
            text = "\n".join([header, *body])
            return articles.reviewed_selection(fixture, "NYK", "matchup_preview", "Knicks Host Sixers",
                                               text, text, [1, 6], games, {}, same_day)

        self.assertEqual(select()[0], "matchup_preview")
        self.assertEqual(select(byline, same_day=True)[0], "matchup_preview")
        self.assertIsNone(select(byline))
        self.assertIsNone(select(tip.replace("7:00", "7:30")))
        self.assertIsNone(select(games={}))
        self.assertIsNone(select(games={"1": "20241102/PHINYK"}))
        self.assertIsNone(select(body=lines[:4] + [lines[0]]))
        self.assertIsNone(select(body=[f"{i}. Philadelphia points." for i in range(1, 6)]))

    def test_reviewed_notes_end_at_the_confirmed_section_boundary(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "PHI"), away_abbr="NOP",
                       away_team="New Orleans Pelicans")
        title = "Pelicans shootaround update"
        detail = "The Boston Celtics lead in rebounds, points, assists and steals. " * 8
        text = "Other notes from shootaround\n" + detail
        end = "FanDuel Keys to the Game"
        def section(selected=text, following=end, tagged=True):
            return articles.reviewed_heading(fixture, "NOP", title, selected, following, tagged, True)
        self.assertEqual(section(), "notes_section")
        self.assertEqual(section(text.replace("from shootaround", "after shootaround:"), ""), "notes_section")
        self.assertEqual(section(text.replace("from shootaround", "from Friday morning shootaround:")),
                         "notes_section")
        self.assertEqual(section(text.replace("from shootaround", "from Friday shootaround and Thursday’s practice:")),
                         "notes_section")
        self.assertIsNone(section(text.replace("from shootaround", "after Saturday’s shootaround:")))
        self.assertIsNone(section(tagged=False))
        self.assertIsNone(section(following="Highlights"))
        self.assertIsNone(section(text + "\n" + end, ""))
        self.assertIsNone(section(text.replace("Boston Celtics", "visitors")))
        self.assertIsNone(section(text + "Buy tickets."))
        update = ("Other notes from Friday’s shootaround at the arena:\n"
                  "The Boston Celtics listed their guard as questionable on the injury report. "
                  "The coach called him a game-time decision. " + "The team will check again before warmups. " * 7)
        self.assertEqual(section(update), "notes_section")
        self.assertIsNone(section(update, tagged=False))
        self.assertIsNone(section(update.replace("Friday", "Sunday")))
        self.assertIsNone(section(update.replace("game-time decision", "key player")))

    def test_untagged_pregame_notes_need_the_dated_opponent_or_verified_road_records(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "PHI"), away_abbr="NOP",
                       away_team="New Orleans Pelicans")
        before = {("g", "away"): (7, 7), ("g", "home"): (9, 5)}
        title = "A new starter for the Pelicans"
        lead = "BOSTON – The Pelicans (7-7) have made a lineup change."
        section = ("Other notes from pregame at the arena:\nFriday’s game is on the road. Boston is 9-5.\n"
                   + "The Celtics will try to force turnovers and score in transition. " * 6)

        def selection(first=lead, text=section, same=True, tags=None):
            return articles.reviewed_selection(fixture, "NOP", "matchup_preview", title, first, text,
                                                [1, 3], tags or {}, before, same)

        self.assertEqual(selection()[0], "notes_section")
        self.assertIsNone(selection(same=False))
        self.assertIsNone(selection(lead.replace("7-7", "7-8")))
        self.assertIsNone(selection(text=section.replace("9-5", "10-5")))
        self.assertIsNone(selection(text=section.replace("Friday", "Saturday")))
        self.assertIsNone(selection(text=section.replace("pregame", "yesterday")))
        self.assertIsNone(selection(first=lead.replace("BOSTON", "CHICAGO")))

    def test_short_team_sections_require_the_matching_trip_or_tip(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "PHI"), away_abbr="LAC",
                       away_team="LA Clippers")
        body = "NOTES: " + "Boston forces turnovers, attacks the glass and scores in transition. " * 7
        title = "Clippers Finish Trip At Celtics"
        lead = "The Clippers will play in Boston.\nTipoff: 4:00PM PT\nLAST TIME OUT\nEarlier results."
        path = "/clippers/preview-241101"

        def preview(url=path, intro=lead, headline=title):
            return articles.reviewed_selection(fixture, "LAC", "notes_section", headline, intro, body,
                                                [1, 1], {}, {}, True, url)

        self.assertEqual(preview()[0], "notes_section")
        self.assertIsNone(preview("/clippers/preview-241102"))
        self.assertIsNone(preview(intro=lead.replace("4:00", "4:30")))
        self.assertIsNone(preview(headline=title.replace("Celtics", "Knicks")))
        fixture.update(away_abbr="DEN", away_team="Denver Nuggets")
        calendar = "The Nuggets (12-8) are on the road.\nNovember 1 at Boston\nNovember 3 at New York"
        before = {("g", "away"): (12, 8)}
        def trip(intro):
            return articles.preview_notes_fixture(fixture, "DEN", "", "The road ahead", intro,
                                                   "SERIES NOTES\nBoston vs. Denver", before, False)
        self.assertTrue(trip(calendar))
        self.assertFalse(trip(calendar.replace("12-8", "11-9")))
        self.assertFalse(trip(calendar.replace("November 1", "November 3")))

    def test_index_omits_promotions_and_empty_embeds_without_losing_scouting(self):
        text = ("Your browser does not support iframes.\nThe starters practiced.\n"
                "CLICK HERE TO WATCH\nA post shared by the team\nThe center is available. https://t.co/abc\n"
                "Player Pin Giveaway!\nThe first 2,001 fans in attendance will receive a pin.\n"
                "Friday night’s game can be seen locally on NBC Sports. Listen on Rip City Radio.\n"
                "Brian Wheeler will have the call on Rip City Radio 620 AM.\n"
                "CLICK HERE FOR NEXT PAGE>>\nThe offense has a low giveaway percentage.\n"
                "The contents of this page have not been reviewed by the team.\nTwitter: @Reporter")
        self.assertEqual(pregame.article_passage(text), "The starters practiced.\nThe center is available.\n"
                         "The offense has a low giveaway percentage.")
        with self.assertRaises(ValueError):
            pregame.article_passage("View this post on Instagram\nBUY TICKETS")

    def test_scouting_labels_follow_wire_checks_and_keep_attached_matchup(self):
        text = ("Alex ConoverWeb Editorial AssociateEmail Wolves host the Bulls.\n"
                'var opponent = "bulls";\nplayer-1.jpg\n[block:boxes=preview]\n'
                "The starters practiced. Daily fantasy players, get Towns on your roster.")
        self.assertEqual(pregame.article_passage(text), "Wolves host the Bulls.\nThe starters practiced.")
        report = dict(kind="matchup_preview", publisher="MIN", game_id="1",
                      title="Scouting Report | Wolves vs. Bulls", text=text)
        rows = [report, dict(report, game_id="2", byline="AP"),
                dict(report, game_id="3", lines=[0, 2]),
                dict(report, game_id="4", title="Breaking down the scouting report")]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "team"
            directory.mkdir()
            (directory / "articles.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            self.assertEqual([r["kind"] for r, _ in pregame.journal_articles(directory)],
                             ["scouting_report", "matchup_preview", "matchup_preview"])
            wire, = pregame.journal_articles(directory, syndicated=True)
            self.assertEqual((wire[0]["kind"], wire[1]), ("matchup_preview", "Associated Press"))

    def test_story_removes_market_lines_but_keeps_basketball_numbers(self):
        lead = "Boston scores 114.5 points per game."
        text = [lead, "LINE: Boston -7.5", "The Celtics are favored by three points.",
                "The Halftime FanCash Drop", "The bench adds 34 points."]
        self.assertEqual(articles.story_text([dict(type="paragraph", text=t) for t in text]),
                         lead + "\n" + text[-1])

    def test_series_notes_omit_a_last_win_dated_on_or_after_the_game(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "PHI"),
                       away_abbr="POR", away_team="Portland Trail Blazers")
        url = "https://www.nba.com/blazers/news/series"
        for day, keep in [("10/31/2024", True), ("11/1/2024", False), ("2/14/2025", False)]:
            blocks = [dict(type="paragraph", text="The Blazers travel to Boston tonight."),
                      dict(type="heading", text="Series Notes"),
                      dict(type="paragraph", text=f"Overall: 21-18Last Portland win: {day}"),
                      dict(type="paragraph", text="Boston and Portland meet for the first time this season. " * 3)]
            item = dict(title="Game Preview: Blazers at Celtics", permalink=url, type="article", status="publish",
                        contentExpanded=blocks, date="2024-11-01T15:00Z", modified="2024-11-01T16:00Z")
            with patch.object(articles, "article_state", return_value=item):
                row = articles.article_record("POR", url, b"html", [fixture], notes.records_before([fixture]), 60)
            self.assertEqual(row["kind"], "notes_section")
            self.assertEqual("Last Portland win" in row["text"], keep)
            self.assertIn("21-18", row["text"])
        for split, keep in (("11-10", True), ("11-11", False)):
            blocks[2]["text"] = f"Overall: 21-18Home: 10-8 | Away: {split}Streak: Won 2"
            with patch.object(articles, "article_state", return_value=item):
                row = articles.article_record("POR", url, b"html", [fixture], notes.records_before([fixture]), 60)
            self.assertEqual("Overall:" in row["text"], keep)
            self.assertIn("Streak: Won 2", row["text"])

    def test_thunder_preview_path_requires_printed_date_and_opponent(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "CLE"),
                       home_abbr="OKC", home_team="Oklahoma City Thunder")

        def record(day="Nov. 1, 2024", path="preview/cavaliers-241101", opponent="Cleveland"):
            url = "https://www.nba.com/thunder/" + path
            lead = f"Date: {day}Tip-Off Time: 6 p.m. CT. The Thunder welcome {opponent}."
            item = dict(title="Back to the Basics", permalink=url, type="article", status="publish",
                        date="2024-11-01T15:00Z", modified="2024-11-01T16:00Z",
                        contentExpanded=[dict(type="paragraph", text=lead + " Focus on perimeter defense." * 25)])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("OKC", url, b"html", [fixture], notes.records_before([fixture]), 60)

        self.assertEqual(record()["kind"], "matchup_preview")
        self.assertIsNone(record(day="Nov. 2, 2024"))
        self.assertIsNone(record(path="preview/celtics-241101"))
        self.assertIsNone(record(opponent="New York"))
        self.assertEqual(record(path="news/preview_cavaliers_241101")["kind"], "matchup_preview")
        self.assertIsNone(record(path="news/preview_cavaliers_241031"))
        self.assertIsNone(record(path="news/preview_celtics_241101"))

    def test_rockets_column_needs_a_dated_matchup_in_the_selected_story(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "CLE"),
                       home_abbr="HOU", home_team="Houston Rockets")
        url = "https://www.nba.com/rockets/news/notes"

        def record(lead):
            body = lead + " The defense has improved its rebounding and rotation." * 12
            item = dict(title="News and Notes: Back to Work", permalink=url, type="article", status="publish",
                        date="2024-11-01T15:00Z", modified="2024-11-01T16:00Z",
                        contentExpanded=[dict(type="paragraph", text=body),
                                         dict(type="paragraph", text="******** League ballot and other news")])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("HOU", url, b"html", [fixture], notes.records_before([fixture]), 60)

        row = record("Houston will face Cleveland tonight.")
        self.assertEqual(row["kind"], "matchup_preview")
        self.assertNotIn("ballot", row["text"])
        self.assertIsNone(record("Houston will face Cleveland tomorrow."))
        self.assertIsNone(record("After a stop in Cleveland. Houston will face Dallas tonight."))

    def test_printed_fixture_distinguishes_rematches_with_stale_tags(self):
        games = [game(f"g{d}", f"2024-11-0{d}T23:00Z", "BOS", "CLE") for d in (1, 2)]
        index = articles.game_index(games)

        def match(header):
            return articles.match_article(index, "BOS", stamp("2024-11-01T15:00Z"),
                                          {"7": "20241018/PHIBOS"}, "/notes", "Game Notes: Boston vs. Cleveland",
                                          "Cleveland Cavaliers @ Boston Celtics" + header + " • 7:00 pm ET",
                                          notes.records_before(games))

        self.assertEqual(match("Friday, November 1, 2024"), (games[0], "dated_header"))
        self.assertEqual(match("Saturday, November 2, 2024"), (games[1], "dated_header"))
        self.assertEqual(match("Friday, November 2, 2024"), (None, None))
        self.assertEqual(match("Saturday, November 2, 2023"), (None, None))

    def test_early_preview_requires_next_opponent_and_correct_weekday(self):
        games = [game("g1", "2024-11-01T23:00Z", "BOS", "CLE")]

        def match(lead):
            return articles.match_article(games, "BOS", stamp("2024-10-30T22:00Z"), {}, "/preview",
                                          "Game Preview: Boston vs. Cavs", lead, {})

        self.assertEqual(match("The Celtics host Cleveland on Friday."), (games[0], "early_preview"))
        self.assertEqual(match("The Celtics host Cleveland on Tuesday."), (None, None))
        self.assertEqual(match("The Celtics host Dallas on Friday."), (None, None))

    def test_stale_broadcast_listing_needs_a_corroborating_game_day(self):
        fixture = game("g1", "2024-11-01T23:00Z", "BOS", "CLE")
        url = "https://www.nba.com/celtics/news/preview-cavaliers"
        item = dict(title="Game Preview: Celtics vs. Cavaliers", permalink=url,
                    type="article", status="publish", date="2024-11-01T15:00Z", modified="2024-11-01T16:00Z")

        def parse(day, listing):
            parts = [f"The Celtics will host Cleveland on {day} night.",
                     "The Cavaliers will rely on defense and rebounds against Boston. " * 12,
                     f"Tipoff for {listing}'s game is set for 7 PM.", "More matchup notes follow."]
            item["contentExpanded"] = [dict(type="paragraph", text=p) for p in parts]
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("BOS", url, b"html", [fixture], notes.records_before([fixture]), 60)

        text = parse("Friday", "Thursday")["text"]
        self.assertNotIn("Thursday", text)
        self.assertIn("More matchup notes", text)
        self.assertIn("Tipoff", parse("Friday", "Friday")["text"])
        self.assertIsNone(parse("Thursday", "Thursday"))
        self.assertFalse(articles.candidate_title("Forward Comes Through In The Fourth Versus Cleveland"))

    def test_archived_wire_story_requires_the_dated_byline_and_matchup(self):
        url = "http://www.nba.com/celtics/game_preview/preview-20140317-BOSDAL.html"
        captured = stamp("2014-03-17T21:49:55Z")
        markup = ('<title>Game Preview: Celtics at Mavericks | Boston</title>'
                  '<body id="pid-game-preview-preview-20140317-bosdalhtml">'
                  '<h1 class="title">Game Preview: Celtics at Mavericks</h1>'
                  '<div class="content clearfix">Other headlines</div>'
                  '<div class="content clearfix"><p class="byline">By STATS LLC and Associated Press<br />'
                  'March 17, 2014<br /></p><p>Boston heads to Dallas.</p></div><div>Scoreboard</div>')
        item = articles.legacy_article(markup, url, captured)
        body = item["contentExpanded"][0]["text"]
        self.assertIn("Boston heads to Dallas.", body)
        self.assertNotIn("Other headlines", body)
        self.assertNotIn("Scoreboard", body)
        self.assertEqual(articles.wire_credit(dict(kind="matchup_preview", text=body)), "STATS / Associated Press")
        for changed in ("March 17", "bosdalhtml", "STATS LLC", "Celtics at Mavericks |"):
            with self.assertRaises(ValueError):
                articles.legacy_article(markup.replace(changed, "wrong"), url, captured)

    def test_archived_rockets_game_day_requires_the_pregame_edition(self):
        captured = stamp("2013-11-14T23:31:58Z")
        url = "http://www.nba.com/rockets/news/game-day-rockets-knicks"
        markup = (f'<title>Game Day: Rockets at Knicks</title><meta property="og:url" content="{url}">'
                  '<body id="pid-news-game-day-rockets-knicks"><img src="/2013/11/con11142013.jpg">'
                  '<div id="node-88" class="node odd full-node node-type-story"><div class="inner">'
                  '<div class="content clearfix">Jason Friedman<p>Pre-game:</p><p>The Rockets face New York.</p>'
                  '<p>All stats courtesy of NBA.com except where otherwise noted.</p></div></div></div>'
                  '<div>Other results</div>')
        item = articles.legacy_article(markup, url, captured)
        text = articles.story_text(articles.story_blocks(item))
        self.assertIn("The Rockets face New York.", text)
        self.assertNotIn("Other results", text)
        for changed in (markup.replace("con1114", "con1113"), markup.replace("Pre-game:", "Halftime:"),
                        markup.replace("noted.", "noted. POST-GAME OBSERVATIONS")):
            with self.assertRaises(ValueError):
                articles.legacy_article(changed, url, captured)

    def test_cavaliers_comparison_requires_the_dated_fixture_and_both_records(self):
        fixture = game("g", "2024-12-17T23:00:00Z", "CLE", "BOS")
        before = {("g", "home"): (6, 4), ("g", "away"): (7, 3)}
        path = "/cavaliers/preview/boscle-241217"
        lines = ["Broadcast information", "GAME PREVIEW", "Cleveland hosts Boston tonight.", "LAST TIME OUT",
                 "Cleveland held its last opponent to 91 points.", "Read Friday's game recap here.",
                 "HOW THE TEAMS STACK UP", "CLE", "BOS", "6-4", "Record", "7-3"]
        for label in ("Standing", "PPG", "RPG", "APG", "BPG", "SPG"):
            lines.extend(["4", label, "3"])
        lines.extend(["PLAYERS TO WATCH", "Cavs: Mitchell", "Celtics: Brown", "INJURY REPORT*", "Cavs:",
                      "None", "Celtics:", "TBD", "Subject to change*", "WHAT’S NEXT?"])
        body = "\n".join(lines)

        def parse(text, url=path, title="Cavs vs Celtics | Rocket Mortgage Game Preview"):
            return articles.cavaliers_matchup(fixture, url, title, text, before)

        self.assertEqual(parse(body).splitlines(), lines[1:5] + lines[6:-1])
        for old, new in (("6-4", "7-4"), ("7-3", "8-3"), ("BOS", "NYK"), ("PPG", "APG"),
                         ("Celtics: Brown", "Knicks: Brunson"), ("Subject to change*", "")):
            self.assertIsNone(parse(body.replace(old, new)))
        self.assertIsNone(parse(body, path.replace("boscle", "clebos")))
        self.assertIsNone(parse(body, path.replace("241217", "241216")))
        self.assertIsNone(parse(body, title="Cavs at Celtics | Rocket Mortgage Game Preview"))

    def test_bucks_shots_require_a_same_day_capture_and_the_correct_pregame_panel(self):
        fixture = dict(game("g", "2015-02-01T01:30:00Z", "NYK", "BOS", date="2015-01-31"),
                       home_abbr="MIL", home_team="Milwaukee Bucks")
        before = {("g", "home"): (21, 20), ("g", "away"): (19, 22)}
        url = "http://www.nba.com/bucks/gameday/20150131"
        bullet = "The Bucks will face a Celtics team that protects the paint and forces turnovers."
        bullets = f"<li>{bullet}</li>" * 8
        page = (f'<title>Gameday: 01/31/15 | Milwaukee Bucks</title><link rel="canonical" href="{url}">'
                '<div id="detailStatus">7:30PM</div><div id="detailLocation"><p>Milwaukee, WI: Arena</p></div>'
                '<div id="pregameStory"><div class="story col-sm-8"><h3>Bucks Shots</h3>'
                f'<p>ALL-TIME SERIES:</p><ul>{bullets}</ul></div></div><div>Other scores</div>'
                '<script>initGameday({gamedayGameCode: "20150131", tags: "MILvBOS - 01/31/15"})</script>')

        def extract(markup, time="2015-01-31T15:30:00Z"):
            with patch.object(articles, "archive_time", return_value=stamp(time)):
                return articles.article_record("MIL", url, markup.encode(), [fixture], before, 60,
                                               archive={"captured": True})

        row = extract(page)
        self.assertEqual(row["kind"], "notes_section")
        self.assertEqual(row["text"].splitlines(), ["Bucks Shots"] + [bullet] * 8)
        for old, new in (("7:30PM", "8:30PM"), ("MILvBOS", "MILvATL"), ("Milwaukee, WI", "Boston, MA"),
                         ("Celtics", "Hawks")):
            self.assertIsNone(extract(page.replace(old, new)))
        for bad in (page.replace("pregameStory", "postgameStory"), page.replace("</li>", "", 1)):
            with self.assertRaises(ValueError):
                extract(bad)
        with self.assertRaises(ValueError):
            extract(page, "2015-01-30T23:00:00Z")

    def test_archived_wolves_report_excludes_the_broadcast_header(self):
        captured = stamp("2013-01-19T22:48:02Z")
        url = "http://www.nba.com/timberwolves/news/scouting-report-wolves-vs-rockets"
        markup = (f'<title>Scouting Report: Wolves vs. Rockets</title><meta property="og:url" content="{url}">'
                  '<body id="pid-news-scouting-report-wolves-vs-rockets">'
                  '<div id="node-12" class="node odd full-node node-type-story"><div class="inner">'
                  '<div class="meta"><span class="submitted">Submitted by editor on Sat, 2013-01-19 08:55</span></div>'
                  '<div class="content clearfix">Alex Conover<p>Rockets (21-19)</p>'
                  '<p>Houston has a five-game losing streak. Tipoff is set for 7 p.m.</p>'
                  '<p>Injury Report</p><p>Tonight’s Probable Starters</p>'
                  '<p>For more news and notes on the team follow us.</p></div></div></div>')
        item = articles.legacy_article(markup, url, captured)
        text = articles.story_text(articles.story_blocks(item))
        self.assertIn("Injury Report", text)
        self.assertNotIn("21-19", text)
        self.assertNotIn("streak", text)
        with self.assertRaises(ValueError):
            articles.legacy_article(markup.replace("2013-01-19", "2013-01-18"), url, captured)
        modern = (f'<title>Scouting Report | Wolves vs. Rockets</title><link rel="canonical" href="{url}">'
                  '<span class="article__post-date">Posted: Jan 19, 2013</span>'
                  '<div class="field field-name-body"><p>Newer story layout</p></div>')
        item = articles.legacy_article(modern, url, captured)
        self.assertEqual(articles.story_text(articles.story_blocks(item)), "Newer story layout")

    def test_archived_preview_tabs_must_belong_to_the_dated_fixture(self):
        captured = stamp("2014-01-10T17:51:00Z")
        url = "http://www.nba.com/warriors/gameday/20140110"
        markup = ('<title>Gameday: Warriors vs. Celtics - 1/10/14 | Warriors</title>'
                  '<body id="pid-gameday-20140110"><div id="pagecontainer" name="20140110">'
                  '<div id="previewText"><div>BOSTON SCOUTING REPORT</div><div>Boston notes</div></div>'
                  '<div>Live scoreboard</div></div>')
        item = articles.legacy_article(markup, url, captured)
        self.assertEqual(articles.story_lines(articles.story_blocks(item)), ["BOSTON SCOUTING REPORT", "Boston notes"])
        with self.assertRaises(ValueError):
            articles.legacy_article(markup, url[:-2] + "11", captured)
        url = "http://www.nba.com/pacers/preview-pacers-cavaliers-140105"
        markup = (f'<title>Game Preview: Pacers at Cavaliers</title><meta property="og:url" content="{url}">'
                  '<body id="pid-preview-pacers-cavaliers-140105"><div id="left_side">'
                  '<h2>Noteworthy</h2><ul><li>Indiana notes.</li></ul><h2>Last Meeting</h2></div>')
        item = articles.legacy_article(markup, url, stamp("2014-01-04T17:00:00Z"))
        self.assertEqual(articles.printed_notes("IND", articles.story_blocks(item)), "Noteworthy\nIndiana notes.")
        with self.assertRaises(ValueError):
            articles.legacy_article(markup, url[:-1] + "6", captured)

    def test_dated_warriors_scouting_page_requires_a_pregame_receipt(self):
        target = dict(game("g", "2015-11-07T03:30Z", "NYK", "BOS", 2015, date="2015-11-06"),
                      home_abbr="GSW", home_team="Golden State Warriors")
        url = "http://www.nba.com/warriors/gameday/20151106/preview"
        column = "The Celtics look to force turnovers with pressure defense. " * 16
        markup = (f'<title>Game Preview: Warriors vs. Celtics - 11/6/15 | Warriors</title>'
                  f'<link rel="canonical" href="{url}"><div class="field-name-body">'
                  '<div ng-init="thisGameID=20151106">Warriors host Boston.</div>'
                  '<p>(3-0)</p><p>(1-2)</p><!--<p>DRAFT SCOUTING REPORT</p>-->'
                  f'<p><strong>BOSTON SCOUTING REPORT</strong><br />{column}</p></div>')

        def select(page, when):
            with patch.object(articles, "archive_time", return_value=stamp(when)):
                return articles.article_record("GSW", url, page.encode(), [target], notes.records_before([target]),
                                               60, archive={"replay_url": url}, retrieved="2026-01-01T12:30Z")

        received = "2015-11-06T19:40Z"
        row = select(markup, received)
        self.assertIsNone(row["published_utc"])
        self.assertEqual(row["text"], "SCOUTING REPORT\n" + column.strip())
        self.assertIsNone(select(markup, "2015-11-07T02:30:01Z"))
        for old, wrong in (("thisGameID=20151106", "thisGameID=20151107"), ("11/6/15", "11/7/15")):
            with self.assertRaises(ValueError):
                select(markup.replace(old, wrong), received)

    def test_cleveland_summary_is_bounded_by_two_headings_on_the_same_preview(self):
        url = "http://www.nba.com/cavaliers/news/gameday-preview-sixers-140107"
        captured = stamp("2014-01-07T20:35:20Z")
        markup = (f'<title>GameDay Preview: Cavs vs. 76ers</title><meta property="og:url" content="{url}">'
                  '<body id="pid-news-gameday-preview-sixers-140107">Unrelated news'
                  '<h3>Game Summary</h3><p>Philadelphia visits Cleveland tonight.</p>'
                  '<h3>Key Matchup</h3><p>Rebounding.</p><h3>Where to Catch the Action</h3>Ticket offers')
        story = articles.legacy_article(markup, url, captured)
        text = articles.blocks_text(articles.story_blocks(story))
        self.assertEqual(" ".join(text.split()), "Philadelphia visits Cleveland tonight. Key Matchup Rebounding.")
        with self.assertRaises(ValueError):
            articles.legacy_article(markup.replace("Where to Catch the Action", "Tickets"), url, captured)
        with self.assertRaises(ValueError):
            articles.legacy_article(markup.replace("pid-news-", "pid-"), url, captured)

    def test_archived_preview_series_use_month_day_year(self):
        def record(team, name, path, headline, digits):
            g = dict(game("g", "2021-02-17T23:00Z", "BOS", "CLE"), away_abbr=team, away_team=name)
            url = "https://www.nba.com/" + path + digits
            raw = (f'<title>{headline}</title><link rel="canonical" href="{url}">'
                   '<span class="article__post-date">Posted: Feb 17, 2021</span>'
                   f'<div class="field-name-body"><p>GAME NIGHT FROM BOSTON: {name} at Celtics</p>'
                   '<p>CCI PREVIEW: ' + f"The {name} face the Celtics tonight in Boston. " * 15 + '</p></div>').encode()
            receipt = dict(cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode(),
                           replay_url=f"https://web.archive.org/web/20210217180000id_/{url}",
                           memento_datetime="Wed, 17 Feb 2021 18:00:00 GMT")
            return articles.article_record(team, url, raw, [g], notes.records_before([g]), 60, archive=receipt)

        for series in [
            ("CHI", "Chicago Bulls", "bulls/gameday/chuck-checks-", "Chuck Checks In - 02.17.21"),
            ("CHI", "Chicago Bulls", "bulls/gameday/keys-game-bulls-celtics-", "Keys to the Game: Bulls at Celtics"),
            ("CHI", "Chicago Bulls", "bulls/news/gameday-bulls-celtics-", "Keys to the Game: Bulls at Celtics"),
            ("TOR", "Toronto Raptors", "raptors/gameday-", "Game Preview: Raptors at Celtics"),
            ("TOR", "Toronto Raptors", "raptors/game-day-", "Game Day: Raptors at Celtics"),
            ("TOR", "Toronto Raptors", "raptors/gamepreview-", "Game Day: Raptors at Celtics"),
            ("SAC", "Sacramento Kings", "kings/blog/preview-kings-celtics-", "Preview: Kings at Celtics"),
            ("WAS", "Washington Wizards", "wizards/wizards-celtics-preview-", "Preview: Wizards at Celtics"),
        ]:
            with self.subTest(path=series[2]):
                self.assertEqual(record(*series, "021721")["game_id"], "g")
                self.assertIsNone(record(*series, "021621"))
                self.assertIsNone(record(*series, "210217"))
        self.assertTrue(articles.dated_path("/nets/news/preview/2021/02/17/home", "2021-02-17"))

    def test_legacy_publisher_revision_survives_migration_but_is_not_pregame_capture(self):
        games = [game("g", "2024-11-01T23:00Z", "BOS", "CLE")]
        url = "https://www.nba.com/celtics/preview-241101"
        title = "Game Preview: Celtics vs Cavaliers"
        meta = {"@type": "NewsArticle", "url": url, "mainEntityOfPage": url, "headline": title,
                "publisher": {"name": "NBA.com/celtics"}, "author": ["editor"],
                "dateCreated": "2024-11-01T15:00:00Z", "datePublished": "2024-11-01T15:00:00Z",
                "dateModified": "2024-11-01T21:59:59Z"}

        def record(changes=None, receipt=None, posted="Nov 01"):
            story = "The Celtics face the Cavaliers tonight in Boston. " * 15
            raw = (f'<title>{title} | Boston</title><link rel="canonical" href="{url}">'
                   f'<script type="application/ld+json">{json.dumps(meta | (changes or {}))}</script>'
                   f'<span class="post__post-date">Posted: {posted}, 2024</span>'
                   '<script>addByline("STATS LLC");</script><div class="field-name-body">'
                   f'<p>{story}</p><blockquote class="twitter-tweet">Widget</blockquote></div>Scores').encode()
            archive = dict(publisher_revision=True, url=url, filename="crawl-data/article",
                           warc_url="https://data.commoncrawl.org/crawl-data/article", timestamp="20241202030000",
                           warc_date="2024-12-02T03:00:00Z", warc_truncated=None,
                           offset="400", length="511", warc_offset=400, warc_length=511,
                           digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return articles.article_record("BOS", url, raw, games, notes.records_before(games), 60,
                                           archive=archive | (receipt or {}), retrieved="2024-12-03T11:00:00Z")

        row = record()
        self.assertEqual(row["game_id"], "g")
        self.assertEqual(articles.wire_credit(row), "STATS")
        self.assertNotIn("captured_utc", row)
        self.assertNotIn("Widget", row["text"])
        self.assertNotIn("Scores", row["text"])
        self.assertIsNone(record({"dateModified": "2024-11-01T22:00:01Z"}))
        for changes in ({"headline": "Game recap"}, {"datePublished": None}, {"dateModified": ""},
                        {"dateCreated": "2024-11-01T13:30:00Z"}, {"mainEntityOfPage": url + "-another"},
                        {"publisher": {"name": "Other"}}, {"dateModified": "2024-11-01T12:00:00Z"}):
            with self.assertRaises(ValueError):
                record(changes)
        for changes in ({"publisher_revision": False}, {"digest": "bad"}, {"warc_length": 510},
                        {"url": url + "-other"}, {"warc_truncated": "length"}):
            with self.assertRaises(ValueError):
                record(receipt=changes)
        with self.assertRaises(ValueError):
            record(posted="Oct 31")

    def test_archived_http_page_can_cite_the_same_https_article(self):
        def archived(path, posted="Dec 28", headline="Game  Day", suffix="", split=False, port=""):
            url = "http://www.nba.com" + port + path
            secure = "https://www.nba.com" + path
            clock = "2017-12-29T05:18:59Z"
            meta = {"@type": "NewsArticle", "url": secure + suffix,
                    "mainEntityOfPage": url if split else secure + suffix, "headline": headline,
                    "publisher": {"name": "NBA.com/" + path.split("/")[1]}, "author": ["editor"],
                    "dateCreated": clock, "datePublished": clock, "dateModified": clock}
            markup = (f'<title>Game Day | NBA</title><link rel="canonical" href="{secure}">'
                      f'<script type="application/ld+json">{json.dumps(meta)}</script>'
                      f'<span class="post__post-date">Posted: {posted}, 2017</span>'
                      '<div class="field-name-body"><p>Rotation update. Watch more from the coach '
                      '( mobile users click here ).</p><p>#WeTheNorth</p></div>')
            return articles.legacy_article(markup, url, stamp("2019-01-01T01:00:00Z"), revision=True)

        self.assertEqual(archived("/bulls/gameday/keys")["posted_day"], "2017-12-28")
        for team in ("blazers", "clippers", "warriors"):
            self.assertEqual(archived(f"/{team}/news/preview", port=":80")["posted_day"], "2017-12-28")
            with self.assertRaises(ValueError):
                archived(f"/{team}/news/preview", posted="Dec 29")
        for changes in ({"suffix": "-other"}, {"split": True}, {"posted": "Dec 29"},
                        {"headline": "Recap"}, {"port": ":8080"}):
            with self.assertRaises(ValueError):
                archived("/bulls/gameday/keys", **changes)
        for path in ("/raptors/gameday_122917", "/raptors/gameday122917", "/raptors/game-day-122917"):
            row = archived(path, posted="Dec 29")
            self.assertEqual(row["contentExpanded"][0]["text"], "Rotation update.")

    def test_revised_team_pages_use_one_story_field_and_verify_the_fixture_date(self):
        def read(path, date_field, story):
            url = "https://www.nba.com" + path
            published = "2016-04-06T15:00:00Z"
            meta = dict(url=url, mainEntityOfPage=url, headline="Game Preview", author=["editor"],
                        publisher={"name": "NBA.com/" + path.split("/")[1]}, dateCreated=published,
                        datePublished=published, dateModified="2016-04-06T16:00:00Z")
            meta["@type"] = "NewsArticle"
            markup = (f'<title>Game Preview | NBA</title><link rel="canonical" href="{url}">'
                      f'<script type="application/ld+json">{json.dumps(meta)}</script>{date_field}'
                      f'<div id="left_side">Scoreboard<div class="field-name-body">{story}</div></div>')
            return articles.legacy_article(markup, url, stamp("2019-01-01T01:00:00Z"), revision=True)

        posted = '<span class="author-block__post-date">Posted: Apr 06, 2016</span>'
        cleaned = read("/timberwolves/news/preview", posted, "<p>Tip time.</p><p>team-5.jpg</p><p>Lineups.</p>")
        self.assertEqual(cleaned["contentExpanded"][0]["text"], "Tip time.\nLineups.")
        notes = read("/pacers/preview-pacers-bulls-160406", posted,
                     "<h3>Noteworthy</h3><p>Road record.</p><h3>Quotable</h3><p>Unrelated quote.</p>")
        self.assertEqual(articles.printed_notes("IND", articles.story_blocks(notes)), "Noteworthy\nRoad record.")
        cavs = read("/cavaliers/news/gameday-preview-bulls-160406", posted,
                    "<p>Game Summary</p><p>Game Info</p><p>Radio</p><p>Probable Starters/Status Update</p>"
                    "<p>Rotation.</p><p>Where to Catch the Action</p><p>Tickets</p>")
        self.assertEqual(cavs["contentExpanded"][0]["text"], "Game Summary\nProbable Starters/Status Update\nRotation.")
        for path, field in (("/wizards/game-preview-wizards-vs-bulls-040616", "<li>April 6, 2016 - 7:00 pm</li>"),
                            ("/blazers/gamedayhub/thunder/040616", '<i data-gameurl="20160406/OKCPOR"></i>')):
            self.assertEqual(read(path, field, "Pregame")["posted_day"], "2016-04-06")
            for slug, value in ((path, ""), (path, field * 2), (path[:-1] + "5", field)):
                with self.assertRaises(ValueError):
                    read(slug, value, "Pregame")

    def test_warriors_hub_needs_matching_page_heading_and_revision_on_the_game_day(self):
        url = "https://www.nba.com/warriors/gameday/20160303/preview"
        title = "Game Preview: Warriors vs. Thunder - 3/3/16"
        published = "2016-03-02T22:00:00Z"

        def read(heading=title, modified="2016-03-03T16:00:00Z"):
            item = dict(headline=title, author=["editor"], url=url, mainEntityOfPage=url,
                        publisher={"name": "NBA.com/warriors"}, datePublished=published, dateCreated=published,
                        dateModified=modified, **{"@type": "NewsArticle"})
            page = (f'<title>{title} | Warriors</title><h1>{heading}</h1><link rel="canonical" href="{url}">'
                    f'<script type="application/ld+json">{json.dumps(item)}</script>'
                    '<div ng-init="thisGameID=20160303"><div class="field-name-body">Scouting</div></div>')
            return articles.legacy_article(page, url, stamp("2019-01-01T01:00:00Z"), revision=True)

        self.assertEqual(read()["date"], published)
        for changes in ({"heading": "Final"}, {"modified": "2016-03-03T04:00:00Z"},
                        {"modified": "2016-03-04T13:00:00Z"}):
            with self.assertRaises(ValueError):
                read(**changes)

    def test_sixers_secondary_headline_must_name_the_same_dated_opponent(self):
        fixture = game("g", "2024-11-01T23:00Z", "PHI", "BOS")
        url = "https://www.nba.com/sixers/2024/11/01/76ers-vs-celtics-preview"
        title = "Philadelphia 76ers vs. Boston Celtics Preview: Nov. 1, 2024"
        published = "2024-11-01T14:00:00Z"

        def parse(heading="76ers Host Boston", social=None):
            item = dict(headline=heading, author=["editor"], url=url, mainEntityOfPage=url,
                        publisher={"name": "NBA.com/sixers"}, datePublished=published, dateCreated=published,
                        dateModified=published, **{"@type": "NewsArticle"})
            markup = (f'<title>{title} | Philadelphia 76ers</title><link rel="canonical" href="{url}">'
                      f'<script type="application/ld+json">{json.dumps(item)}</script><h1>{heading}</h1>'
                      f'<meta property="og:title" content="{social or heading} | Philadelphia 76ers">'
                      '<span class="article__post-date">Posted: Nov 01, 2024</span>'
                      '<div class="field-name-body"><p>Philadelphia will host Boston tonight. '
                      + 'The Celtics rely on their guards for assists and rebounds. ' * 24 + '</p></div>')
            raw = gzip.compress(markup.encode(), mtime=0)
            archive = dict(cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode(),
                           replay_url=f"https://arquivo.pt/noFrame/replay/20241102220000id_/{url}",
                           memento_datetime="Sat, 02 Nov 2024 22:00:00 GMT", publisher_revision=True)
            return articles.article_record("PHI", url, raw, [fixture], notes.records_before([fixture]), 60,
                                           archive=archive, retrieved="2026-12-22T12:00:00Z")

        self.assertEqual(parse()["game_id"], "g")
        self.assertIsNone(parse("76ers Host Houston"))
        with self.assertRaises(ValueError):
            parse(social="Other story")

    def test_bulls_column_requires_a_credible_local_byline_and_matchup_sentence(self):
        fixture = dict(game("g", "2016-03-16T23:00Z", "BOS", "CLE"), home_abbr="CHI", home_team="Chicago Bulls")
        detail = "The Bulls rely on points and rebounds from the second unit. " * 24

        def parse(byline="3.16.2016 | 3:40 p.m.", opponent="Cleveland"):
            body = f"By  Sam Smith  | {byline}\nChicago will play against {opponent} on Wednesday.\n" + detail
            return articles.bulls_feature(fixture, body, stamp("2016-03-16T20:30:00Z"),
                                          stamp("2016-03-16T20:47:00Z"), True)

        self.assertTrue(parse().startswith("By Sam Smith\nChicago"))
        for printed in ("3.16.2016 | 3:48 p.m.", "3.16.2015 | 3:40 p.m.", "2.31.2016 | 3:40 p.m."):
            self.assertIsNone(parse(printed))
        self.assertIsNone(parse(opponent="Houston"))

    def test_archived_team_sections_need_the_same_opponent_and_complete_boundaries(self):
        fixture = game("g", "2018-02-10T23:00Z", "BOS", "CLE", season=2017)
        detail = "The defense will have to box out and limit second chance points. " * 12
        pelicans = dict(fixture, away_abbr="NOP", away_team="New Orleans Pelicans")
        lead = "BOSTON – The Celtics (24-16) enter the game in fourth place."
        notes_text = "Other notes from shootaround at the Garden:\nA victory Saturday would put Boston ahead. " + detail

        def shootaround(day="Saturday", record=(24, 16)):
            return articles.archived_edition(
                pelicans, "NOP", "/pelicans/news/shootaround", "Pelicans shootaround update in Boston", lead,
                "matchup_preview", lead + "\n" + notes_text.replace("Saturday", day), {("g", "home"): record}, same=True)

        self.assertEqual(shootaround()[:2], ("notes_section", notes_text))
        self.assertIsNone(shootaround(day="Friday"))
        self.assertIsNone(shootaround(record=(25, 16)))

        nets = dict(fixture, home_abbr="BKN", home_team="Brooklyn Nets")
        scout = "Nets prepare for rematch vs. Cleveland\n" + detail + "\nProjected Starters: Five\nInjuries: None"

        def notebook(section):
            return articles.archived_edition(
                nets, "BKN", "/nets/news/2018/02/10/nets-notebook-preview-cavs",
                "Brooklyn Nets Notebook: Insights ahead of game vs. Cleveland", "Practice report.",
                "matchup_preview", "Practice report.\n" + section, {}, same=True)

        self.assertEqual(notebook(scout)[:2], ("scouting_section", scout))
        self.assertIsNone(notebook(scout.replace("Cleveland", "Washington")))
        self.assertIsNone(notebook(scout.split("\nInjuries")[0]))

    def test_memphis_feature_must_identify_the_game_in_both_the_title_and_lead(self):
        fixture = dict(game("g", "2024-11-01T23:00Z", "BOS", "CLE"), home_abbr="MEM", home_team="Memphis Grizzlies")
        text = ("A guard intends to play Friday against Cleveland. "
                + "The Memphis guards have scored points and recorded assists. " * 28)
        credit = "\nThe contents of this page have not been reviewed. All opinions expressed by Michael Wallace."

        def parse(lead=text, byline=credit):
            return articles.archived_edition(fixture, "MEM", "/grizzlies/news/grind-city-media/mikecheck-241031",
                                             "MikeCheck: Guard plans to play Friday against Cleveland", lead[:1500],
                                             "matchup_preview", lead + byline, {}, same=False)

        self.assertEqual(parse()[1], text)
        self.assertIsNone(parse(lead=text.replace("Friday", "Wednesday")))
        self.assertIsNone(parse(byline=""))
        blocks = [{"type": "paragraph", "text": "The first 5,000 fans will receive a poster.\nLineups."}]
        self.assertEqual(articles.story_text(blocks), "Lineups.")

    def test_sixers_game_night_needs_a_dated_pre_tip_capture_and_an_opponent_section(self):
        fixture = game("g", "2024-12-18T00:00:00Z", "PHI", "BOS", date="2024-12-17")
        url = "http://www.nba.com/sixers/games/241217-vs-boston-preview"
        detail = "Boston relies on its frontcourt for rebounds. " * 15
        page = ('<title>Game Night: Celtics vs. Sixers | Sixers</title>'
                '<body id="pid-games-241217-vs-boston-preview">'
                '<div id="node-123" class="node odd full-node node-type-story">'
                '<div class="inner"><div class="content clearfix">'
                '<p>Tuesday, December 17, 7:00PM (EST) at Wells Fargo Center</p><p>Tickets</p>'
                f'<p>The Enemy</p><p>{detail}</p><p>Tale of the Tape</p><p>Dashboard</p></div></div></div>')

        def parse(p, minute="00"):
            raw = p.encode()
            receipt = dict(replay_url=f"https://web.archive.org/web/2024121723{minute}00id_/" + url,
                           memento_datetime=f"Tue, 17 Dec 2024 23:{minute}:00 GMT",
                           cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return articles.article_record("PHI", url, raw, [fixture], notes.records_before([fixture]), 60,
                                           archive=receipt)

        result = parse(page)
        self.assertEqual(result["kind"], "scouting_section")
        self.assertEqual(result["text"], "The Enemy\n" + detail.strip())
        alternate = (page.replace("7:00PM (EST)", "2024, 7:00PM")
                     .replace("Tickets", "Posted: December 17, 2024 (7pm eastern)")
                     .replace("Tale of the Tape", "Tale of the Tape   Category"))
        self.assertEqual(parse(alternate)["text"], result["text"])
        self.assertIsNone(parse(alternate.replace("7pm eastern", "8pm eastern")))
        self.assertIsNone(parse(alternate.replace("Posted: December 17", "Posted: December 16")))
        self.assertIsNone(parse(page, "01"))
        for changed in ("7:00PM", "Tuesday", "The Enemy", "Tale of the Tape", "Boston"):
            self.assertIsNone(parse(page.replace(changed, "Wrong")))
        with self.assertRaises(ValueError):
            parse(page.replace("241217", "241218"))

    def test_archived_columns_require_an_independent_matchup(self):
        fixture = game("g", "2024-11-01T23:00Z", "PHI", "CLE")
        before = {("g", "home"): (3, 1), ("g", "away"): (1, 3)}
        detail = "The Cavaliers have been using a smaller starting lineup. " * 26

        def check(title, text, same=True, path="/sixers/news"):
            return articles.archived_edition(fixture, "PHI", path, title, text[:1500],
                                             "matchup_preview", text, before, same=same)

        lead = "Philadelphia (3-1) will host Cleveland (1-3) tonight."
        title = "Forward Ruled Out Tonight"
        self.assertTrue(check(title, lead + detail)[-1])
        self.assertIsNone(check(title, lead + detail, False))
        self.assertIsNone(check(title, lead))
        for old, new in (("3-1", "0-4"), ("tonight", "tomorrow"), ("host", "host\n")):
            self.assertIsNone(check(title, lead.replace(old, new) + detail))

        section = "Opponent Outlook:\nCleveland visits on Friday. " + detail.strip()
        profile = "About the player. " * 120 + "\n" + section + "\nFollow Along:\nTickets"
        self.assertEqual(check("Game Preview", profile)[:2], ("scouting_section", section))
        self.assertIsNone(check("Game Preview", profile.replace("Follow Along:", "")))
        self.assertTrue(check("Shootaround Notes", "Philadelphia faces Cleveland Friday. " + detail))
        self.assertIsNone(check("Shootaround Notes", "Philadelphia faces Cleveland Thursday. " + detail))
        title = "Game Preview vs Cavaliers 11/01/24"
        self.assertTrue(check(title, detail, path="/sixers/news/cle11012024"))
        self.assertIsNone(check(title, detail, path="/sixers/news/cle11022024"))

    def test_pelicans_scouting_section_excludes_lineups_and_verifies_both_records(self):
        fixture = dict(game("g", "2022-01-08T01:00Z", "BOS", "PHI", date="2022-01-07"),
                       away_abbr="NOP", away_team="New Orleans Pelicans")
        before = {("g", "home"): (21, 15), ("g", "away"): (14, 22)}
        detail = "The starting guard creates transition chances and keeps turnovers low. " * 3
        passage = ("BOSTON SCOUTING REPORT\nOffensive efficiency rank: 5\nDefensive efficiency rank: 8\n"
                   "Net rating: 6\nPace: 15\nStreak: Won 2\nGo-to guy: " + detail + "\nOn the rise: " + detail)
        text = ("Pregame notes\n" + passage + "\nPREVIOUS GAME STARTING LINEUPS\nNEW ORLEANS (14-22)\n"
                "BOSTON (21-15, 4TH IN EAST)\nKEYS TO THE GAME")

        def parse(body):
            row = dict(publisher="NOP", text=body, kind="matchup_preview", title="Pelicans shootaround update")
            return articles.preview_notes(fixture, row, before)

        self.assertEqual(parse(text), ("scouting_section", "\n".join(p.strip() for p in passage.splitlines())))
        early = text.replace("BOSTON SCOUTING REPORT", "Boston (21-15) scouting report")
        early = early.replace("PREVIOUS GAME STARTING LINEUPS", "Previous game starting lineups")
        early = early.replace("NEW ORLEANS (", "New Orleans (").replace("Pace: 15\n", "")
        for edition in (early, early.replace("Net rating: 6\n", "")):
            kind, body = parse(edition)
            self.assertEqual(kind, "scouting_section")
            self.assertTrue(body.startswith("Boston (21-15) scouting report\n"))
            self.assertNotIn("starting lineups", body)
            self.assertIsNone(parse(edition.replace("21-15", "21-16", 1)))
            self.assertIsNone(parse(edition.replace("New Orleans (14-22)", "New Orleans (14-21)")))
            self.assertIsNone(parse(edition.replace("Streak: Won 2\n", "")))
            self.assertIsNone(parse(edition.split("\nPrevious game")[0]))
            self.assertIsNone(parse(edition + "\nMiami scouting report\n"))
        for src, bad in (("21-15", "22-14"), ("14-22", "15-22"), ("BOSTON SCOUTING", "UTAH SCOUTING"),
                         ("On the rise", "Highlights"), ("PREVIOUS GAME", "CURRENT GAME")):
            self.assertIsNone(parse(text.replace(src, bad)))

    def test_archived_portland_requires_the_weekday_and_pacific_tip(self):
        fixture = dict(game("g", "2018-11-09T03:00Z", "NYK", "BOS", date="2018-11-08"),
                       home_abbr="POR", home_team="Portland Trail Blazers")
        before = {("g", "home"): (8, 3), ("g", "away"): (6, 4)}
        lead = ("The Portland Trail Blazers (8-3) will host the Celtics Thursday night at the Moda Center. "
                "Tipoff is scheduled for 7 p.m.")
        text = lead + "\n" + "The visitors force turnovers and score points in transition. " * 27

        def parse(body):
            return articles.archived_edition(fixture, "POR", "/blazers/news/homestand-continues-with-celtics",
                                             "Homestand continues with Celtics", body[:1500],
                                             "matchup_preview", body, before, same=False)

        self.assertEqual(parse(text)[1], text)
        for src, bad in (("Thursday", "Wednesday"), ("7 p.m.", "10 p.m."), ("8-3", "8-4"),
                         ("Celtics", "Pistons")):
            self.assertIsNone(parse(text.replace(src, bad)))

    def test_portland_series_notes_check_the_first_matchup_in_a_two_game_set(self):
        fixture = dict(game("g", "2021-03-14T01:00Z", "BOS", "NYK", date="2021-03-13"),
                       away_abbr="POR", away_team="Portland Trail Blazers")
        intro = "The Trail Blazers are spending the weekend in Boston."
        lead = "• Portland's March 13 game against the Celtics will be the first of two games this weekend."
        notes = "• Boston has averaged ten more points per game and five more rebounds per game. " * 5
        section = f"SERIES NOTES\n{lead}\n{notes.strip()}"

        def parse(text):
            return articles.reviewed_selection(fixture, "POR", "matchup_preview", "Weekend with the Celtics",
                                               intro, f"{intro}\n{text}\nLAST THREE GAMES", (2, 4), {}, {}, False)

        self.assertEqual(parse(section), ("notes_section", section))
        for old, new in (("March 13", "March 14"), ("against the Celtics", "against the Knicks"),
                         ("SERIES NOTES", "LAST MEETING")):
            self.assertIsNone(parse(section.replace(old, new)))

    def test_older_wolves_columns_need_the_away_fixture_and_local_tip(self):
        fixture = dict(game("g", "2018-03-03T03:30Z", "BOS", "NYK", date="2018-03-02"),
                       away_abbr="MIN", away_team="Minnesota Timberwolves")
        text = "Timberwolves at Celtics, 9:30 p.m.\nBoston protects the rim."

        def parse(report):
            body = "A. Writer\nWeb Editorial Associate\nTwitter\n" + report
            return articles.archived_edition(fixture, "MIN", "/timberwolves/scouting-report-wolves-celtics",
                                             "Scouting Report | Wolves at Celtics", body,
                                             "matchup_preview", body, {}, same=True)

        self.assertEqual(parse(text)[1], text)
        self.assertIsNone(parse(text.replace("9:30", "8:30")))
        self.assertIsNone(parse("8 p.m., Madison Square Garden\nThe Knicks host the Wolves."))

    def test_archived_knicks_need_five_points_and_a_matching_clock(self):
        fixture = game("g", "2018-02-22T00:00Z", "NYK", "PHI", date="2018-02-21")
        points = "\n".join(f"{i}. " + "Philadelphia's defense forces turnovers and controls rebounds. " * 5
                            for i in range(1, 6))
        title = "Knicks host Sixers"
        header = "7:00 PM EST | Madison Square Garden\nRadio: ESPN\n"

        def extract(head=header, items=points, same=True):
            text = head + items
            return articles.archived_edition(fixture, "NYK", "/knicks/5-things-know/knicks-host-sixers",
                                             title, text[:1000], "matchup_preview", text, {}, same=same)

        self.assertEqual(extract()[1], points)
        self.assertEqual(extract("5 Things to Know, by Sports Editor\n")[1], points)
        for bad in ("7:30 PM EST", "7:00 PM EDT", "7:00 AM EST"):
            self.assertIsNone(extract(header.replace("7:00 PM EST", bad)))
        self.assertIsNone(extract(items=points.replace("4. ", "3. ")))
        self.assertIsNone(extract(items=points.replace("Philadelphia", "Boston")))
        self.assertIsNone(extract(same=False))

    def test_archived_nets_require_the_dated_series_and_matching_meeting(self):
        fixture = dict(game("g", "2020-02-09T00:00Z", "BOS", "PHI", date="2020-02-08"),
                       away_abbr="BKN", away_team="Brooklyn Nets")
        path = "/nets/news/preview/2020/02/08/nets-vs-celtics"
        text = "ABOUT THE CELTICS\nThis is the third meeting of the season between the Nets and Celtics."

        def extract(link=path, body=text):
            return articles.archived_edition(fixture, "BKN", link, "Nets vs. Celtics: Brooklyn Hits the Road",
                                             "The Nets begin a trip.", "scouting_section", body, {}, same=False)

        self.assertEqual(extract()[1], text)
        self.assertIsNone(extract(path.replace("02/08", "02/05")))
        self.assertIsNone(extract(body=text.replace("CELTICS", "MAGIC")))
        self.assertIsNone(extract(body=text.replace("Celtics.", "Magic.")))

    def test_legacy_miami_rundown_separates_series_notes_from_ticket_links_and_tables(self):
        bullets = "- The HEAT and Pacers meet for the second time.\n- Last season Miami led.\n- Miami leads at home."
        for space in ("\n", ""):
            item = dict(title="Gameday Rundown: HEAT host Pacers", contentExpanded=[
                {"type": "paragraph", "text": "Attend the game: Buy tickets\nSeries Notes:" + space
                 + bullets + "\nWhat to watch for:\nMore news\nEfficiencies (Rank):\n105"}])
            self.assertEqual(articles.article_body("MIA", item), ("notes_section", "Series Notes:\n" + bullets))

    def test_archived_edition_checks_the_series_clock_or_dated_permalink(self):
        fixture = dict(game("g", "2020-01-08T01:00:00Z", "BOS", "CLE", date="2020-01-07"),
                       away_abbr="MIN", away_team="Minnesota Timberwolves")

        def check(clock, suffix=""):
            body = f"The Celtics have a strong defense.\nWhen: {clock} CT"
            return articles.archived_edition(fixture, "MIN", "/timberwolves/news/scouting-report" + suffix,
                                             "Scouting Report | Wolves at Celtics", body, "matchup_preview",
                                             body, notes.records_before([fixture]), same=False)

        self.assertTrue(check("7 p.m."))
        self.assertIsNone(check("6 p.m."))
        self.assertTrue(check("TBD", "-01-07-20"))
        self.assertIsNone(check("TBD", "-01-07-19"))
        self.assertIsNone(check("TBD", "-01-07/20"))

    def test_wolves_home_preview_requires_both_records_and_the_local_tip(self):
        fixture = dict(game("one", "2018-01-11T01:00Z", "CLE", "BOS", 2017, date="2018-01-10"),
                       home_abbr="MIN", home_team="Minnesota Timberwolves")
        lead = ("The Wolves host the Celtics. Minnesota heads into Wednesday with a 26-16 record, "
                "fourth in the West, while Boston is 22-19, just behind. Tipoff is set for 7 p.m. on TV.")

        def parse(body):
            return articles.archived_edition(
                fixture, "MIN", "/timberwolves/matchup", "Matchup as Wolves Host Celtics", body, "matchup_preview",
                body, {("one", "home"): (26, 16), ("one", "away"): (22, 19)}, same=False)

        self.assertTrue(parse(lead))
        for source, wrong in (("22-19", "21-19"), ("26-16", "25-16"), ("7 p.m.", "6 p.m."), ("Boston", "Chicago")):
            self.assertIsNone(parse(lead.replace(source, wrong)))

    def test_bulls_wrong_year_requires_exact_series_and_same_day_evidence(self):
        fixture = dict(game("g", "2019-01-21T18:00:00Z", "CLE", "BOS"), away_abbr="CHI", away_team="Chicago Bulls")
        before = {("g", "home"): (9, 38), ("g", "away"): (10, 36)}
        title = "Keys to the Game: Bulls at Cavaliers (01.21.18)"
        path = "/bulls/gameday/keys-game-bulls-cavaliers-012118"
        lead = "The Chicago Bulls (10-36) visit the Cleveland Cavaliers (9-38)."
        self.assertTrue(articles.bulls_year_misprint(fixture, title, path, lead, before))
        for changed in [(title, path, lead.replace("10-36", "10-35")), (title, path[:-1] + "7", lead),
                        (title.replace("at", "vs"), path, lead), (title, path, "The Bulls faced the Cavs.")]:
            self.assertFalse(articles.bulls_year_misprint(fixture, *changed, before))
        fixture["game_date_et"] = "2020-01-21"
        self.assertFalse(articles.bulls_year_misprint(fixture, title, path, lead, before))

    def test_sixers_archived_gameday_report_checks_clock_and_record_for_numbering_error(self):
        fixture = game("g", "2024-11-01T23:00Z", "PHI", "BOS")
        url = "https://www.nba.com/sixers/news/76ers-vs-boston-celtics-nov-01-2024"
        data = b"__NEXT_DATA__"
        before = {("g", "home"): (3, 1), ("g", "away"): (2, 2)}
        receipt = dict(cdx_digest=base64.b32encode(hashlib.sha1(data).digest()).decode(),
                       replay_url=f"https://web.archive.org/web/20241101220000id_/{url}",
                       memento_datetime="Fri, 01 Nov 2024 22:00:00 GMT")

        def record(title="Sixers host Celtics | Gameday Report 5/83", opponent="2-2", clock="7 p.m.",
                   day="Friday", archive=receipt, link=url):
            sentences = [f"The 76ers (3-1) host the Boston Celtics ({opponent}) on {day}.",
                         "Boston will rely on its starters to defend the perimeter and control rebounds. " * 12,
                         f"The matchup tips at {clock} ET.", "@Sixers Social:", "Follow Along: Watch tonight"]
            item = dict(title=title, permalink=link, status="publish", type="article", date="2024-11-01T15:00Z",
                        modified="2024-11-01T16:00Z", contentExpanded=[dict(type="paragraph", text=s) for s in sentences])
            with patch.object(articles, "article_state", return_value=item):
                return articles.article_record("PHI", link, data, [fixture], before, 60, archive=archive)

        row = record()
        self.assertEqual(row["match_basis"], "gameday_report")
        self.assertEqual(row["captured_utc"], row["cutoff_utc"])
        self.assertNotIn("@Sixers", row["text"])
        self.assertIsNone(record(archive=None))
        self.assertIsNone(record(clock="8 p.m."))
        self.assertIsNone(record(opponent="3-2"))
        self.assertIsNone(record(day="Saturday"))
        self.assertIsNone(record(title="Sixers host Celtics | Gameday Report 6/83"))
        self.assertIsNone(record(title="Game recap vs Celtics | Gameday Report 5/83"))
        link = url.replace("nov-01", "nov-02")
        self.assertIsNone(record(link=link, archive=dict(receipt, replay_url=receipt["replay_url"].replace(url, link))))

    def test_sixers_opponent_outlook_can_share_a_line_with_the_first_paragraph(self):
        lines = ["Intro", "Opponent Outlook:The Bulls defend the perimeter.", "Their bench helps.",
                 "@Sixers Social:", "Follow Along: Watch tonight"]
        section = articles.scouting_section("PHI", [dict(type="paragraph", text=s) for s in lines])
        self.assertEqual(section, "Opponent Outlook:\nThe Bulls defend the perimeter.\nTheir bench helps.")

    def test_archived_story_verifies_bytes_time_and_only_extracts_the_body(self):
        games = [game("g", "2024-11-01T23:00Z", "BOS", "CLE")]
        url = "http://www.nba.com/celtics/preview-241101"
        markup = (f'<title>Game Preview: Celtics vs Cavs | Boston</title><link rel="canonical" href="{url}">'
                  '<span class="article__post-date">Posted: Nov 01, 2024</span>'
                  '<div class="field field-name-body"><div><p>' + "The Cavs offense will face Boston tonight. " * 15
                  + '</p><script>live ticker</script></div></div><div>Final score: 110-100</div>')
        raw = gzip.compress(markup.encode(), mtime=0)
        receipt = dict(cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode(),
                       replay_url=f"https://arquivo.pt/noFrame/replay/20241101220000id_/{url}",
                       memento_datetime="Fri, 01 Nov 2024 22:00:00 GMT")

        def record(data):
            return articles.article_record("BOS", url, data, games, notes.records_before(games), 60, archive=receipt)

        found = record(raw)
        self.assertIsNone(found["published_utc"])
        self.assertEqual(found["captured_utc"], found["cutoff_utc"])
        self.assertNotIn("live ticker", found["text"])
        self.assertNotIn("Final score", found["text"])
        with self.assertRaises(ValueError):
            record(raw + b"x")
        receipt["memento_datetime"] = "Fri, 01 Nov 2024 22:00:01 GMT"
        with self.assertRaises(ValueError):
            record(raw)
        receipt["replay_url"] = f"https://web.archive.org/web/20241101220001id_/{url}"
        self.assertIsNone(record(raw))

    def test_reprints_keep_reviewed_lines_and_require_both_team_names(self):
        games = [game("g", "2024-11-01T23:00Z", "BOS", "CLE")]
        post = dict(site_ID=158151163, status="publish", ID=17, URL="https://manyhats.press/story",
                    title="Cavs at Celtics pregame notes", date="2024-11-01T01:00Z", modified="2024-11-01T03:00Z",
                    content="<p>Cavs notes</p><p>" + "Boston Celtics defense. " * 32 + "</p>")

        def record():
            return articles.reprinted_notes("BOS", json.dumps(post).encode(), articles.game_index(games),
                                            notes.records_before(games), 60, [2, 2])

        self.assertNotIn("Cavs notes", record()["text"])
        post["title"] = "Knicks at Celtics pregame notes"
        with self.assertRaises(ValueError):
            record()
        post.update(title="Cavs at Celtics pregame notes", modified="2024-11-01T22:00:01Z")
        with self.assertRaises(ValueError):
            record()

    def test_earlier_pregame_tip_controls_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current = root / "recent_notes"
            manifest = root / "prospective_notes" / "2024-11-01" / "manifest.json"
            manifest.parent.mkdir(parents=True)
            (current / "raw").mkdir(parents=True)
            (current / "raw" / "2024-11-01.json").write_text('{"events":[{}]}')
            final = game("g", "2024-11-01T23:15Z", "BOS", "CLE")
            manifest.write_text(json.dumps({"games": {"g": dict(final, tipoff_utc="2024-11-01T23:00Z")}}))
            with patch.object(articles, "normalize_game", return_value=final):
                self.assertEqual(articles.season_games(current)[0]["scheduled_start_utc"], "2024-11-01T23:00:00Z")

    def test_rejected_publisher_revision_is_not_reinstated_by_a_new_download(self):
        url = "https://www.nba.com/warriors/gameday/preview"
        revision = dict(url=url, modified_utc="2019-02-04T10:00Z")
        blocked = articles.unverified_editions({"GSW": {"unverified_editions": [revision]}, "IND": {}})
        row = dict(revision, publisher="GSW", url=url + "/", sha256="different-page-shell")
        self.assertTrue(articles.rejected_revision(row, blocked))
        self.assertFalse(articles.rejected_revision(dict(row, modified_utc="2019-02-05T14:00Z"), blocked))
        self.assertFalse(articles.rejected_revision(dict(row, captured_utc="2019-02-05T14:00Z"), blocked))

    def test_nuggets_preview_can_be_posted_one_day_before_the_printed_mountain_tip(self):
        target = dict(game("one", "2024-12-19T02:30Z", "PHI", "BOS", date="2024-12-18"),
                      home_abbr="DEN", home_team="Denver Nuggets")
        path = "/nuggets/news/nuggets-celtics-preview-121724"
        title = "Preview: Denver Nuggets host Boston Celtics"
        body = "Denver hosts Boston on Wednesday.\nTUNE-IN: 7:30 p.m. MT"
        parse = articles.denver_preview
        self.assertEqual(parse(target, path, "2024-12-17", title, body), body.splitlines()[0])
        self.assertIsNone(parse(target, path, "2024-12-18", title, body))
        for source, wrong in (("7:30", "7:00"), ("Wednesday", "Tuesday"), ("Boston", "Knicks")):
            self.assertIsNone(parse(target, path, "2024-12-17", title, body.replace(source, wrong)))

    def test_wizards_trip_uses_the_record_at_publication_and_stops_before_returning_home(self):
        games = [game("earlier", "2024-12-14T21:00Z", "BOS", "NYK"),
                 dict(game("one", "2024-12-17T23:00Z", "BOS", "PHI"), away_abbr="WAS",
                      away_team="Washington Wizards"),
                 dict(game("two", "2024-12-22T22:00Z", "CLE", "PHI"), away_abbr="WAS",
                      away_team="Washington Wizards")]
        url = "https://www.nba.com/wizards/road-trip-report-121224"
        item = dict(title="Wizards Road Trip Report: 12/17 - 12/22", status="publish", type="article",
                    permalink=url, date="2024-12-12T14:00Z", modified="2024-12-12T14:30Z")
        text = "SERIES HISTORY\n" + "The guards control rebounds and turnovers. " * 19
        text += "\nTEAM LEADERS\nGuards lead the offense."
        first = "Boston Celtics (0-0; East)\nDecember 17 // 6 p.m. ET // Boston // TV\n" + text
        second = "Cleveland Cavaliers (0-0; East)\nDecember 22 // 5 p.m. ET // Ohio // TV\n" + text

        def select(opening):
            parts = ["THE MATCHUPS", opening, second, "RETURNING HOME", "Excluded closing remarks"]
            entry = dict(item, contentExpanded=[dict(type="paragraph", text=line) for line in parts])
            with patch.object(articles, "article_state", return_value=entry):
                return list(articles.article_records("WAS", url, b"html", articles.game_index(games),
                                                     notes.records_before(games), 60, retrieved="2026-01-01T00:00Z"))

        one, two = select(first)
        self.assertEqual([one["game_id"], two["game_id"]], ["one", "two"])
        self.assertLess(one["lines"][1], two["lines"][0])
        self.assertNotIn("TV", one["text"])
        self.assertNotIn("RETURNING HOME", two["text"])
        # Printing the intervening win discredits the timestamp of the entire edition.
        self.assertEqual(select(first.replace("0-0", "1-0")), [])
        for wrong in (first.replace("0-0", "3-4"), first.replace("6 p.m.", "7 p.m.")):
            self.assertEqual([r["game_id"] for r in select(wrong)], ["two"])

    def test_nets_road_trip_checks_arena_time_and_venue(self):
        target = dict(game("one", "2021-11-09T01:00Z", "NYK", "PHI", date="2021-11-08"),
                      home_abbr="CHI", home_team="Chicago Bulls", away_abbr="BKN", away_team="Brooklyn Nets")
        header = "Monday, November 8 at Bulls, 7:00PM"
        title = "Brooklyn Nets Open Six-Game Road Trip"
        self.assertEqual(articles.weekly_matchup("BKN", target, header, title=title), header)
        for source, wrong in (("7:00", "8:00"), ("Monday", "Tuesday"), (" at ", " vs. "), ("Bulls", "Knicks")):
            self.assertIsNone(articles.weekly_matchup("BKN", target, header.replace(source, wrong), title=title))

    def test_magic_weekly_preview_matches_each_header_and_rejects_shared_analysis(self):
        games = [dict(game("one", "2012-11-02T23:00Z", "NYK", "BOS", 2012),
                      home_abbr="ORL", home_team="Orlando Magic"),
                 dict(game("two", "2012-11-04T23:00Z", "CLE", "NYK", 2012),
                      away_abbr="ORL", away_team="Orlando Magic")]
        url = "https://www.nba.com/magic/magic-weekly-preview-week-1"
        item = dict(title="Magic Weekly Preview (Week 1)", status="publish", type="article", permalink=url,
                    date="2012-10-29T14:30Z", modified="2012-10-29T14:30Z")
        analysis = "Key Matchup: Guards. Instant Analysis: " + "Rebounds and turnovers will be important. " * 17
        first = "MAGIC VS. CELTICSGame Time Info: Date: Friday, Nov. 2 Time: 7 p.m. Location: Orlando " + analysis
        later = "MAGIC AT CAVALIERS Game Time Info: Date: Sunday, Nov. 4 Time: 6 p.m. Location: Cleveland " + analysis

        def select(text, **changes):
            entry = dict(item, contentExpanded=[dict(type="paragraph", text=text)], **changes)
            with patch.object(articles, "article_state", return_value=entry):
                return list(articles.article_records("ORL", url, b"html", articles.game_index(games),
                                                     notes.records_before(games), 60, retrieved="2026-01-01T00:00Z"))

        one, two = select(first + later)
        self.assertEqual([one["lines"], two["lines"]], [[1, 2], [3, 4]])
        self.assertNotIn("CAVALIERS", one["text"])
        self.assertNotIn("CELTICS", two["text"])
        pregame.check_shared(*(dict(r, source_lines=r["lines"]) for r in (one, two)))
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            pregame.check_shared(dict(one, source_lines=one["lines"]), dict(two, source_lines=[2, 4]))
        for old, new in (("AT ", "VS. "), ("Sunday,", "Friday,"), ("Nov. 4", "Nov. 5"),
                         ("6 p.m.", "5 p.m."), ("Game Time Info:", "Missing time:")):
            bad = later.replace(old, new)
            self.assertEqual([r["game_id"] for r in select(first + bad)], ["one"])
        self.assertEqual([r["game_id"] for r in select(first + later + " Game Time Info: second meeting")], ["one"])
        self.assertEqual([r["game_id"] for r in select(first + later + later)], ["one"])
        self.assertEqual(select(first + later, modified="2012-11-05T00:00Z"), [])
        self.assertEqual(select(first + later, permalink=url + "-other"), [])

    def test_hawks_weekly_features_check_the_arena_and_stop_at_the_next_heading(self):
        games = [dict(game("one", "2014-11-11T00:30Z", "NYK", "BOS", 2014, date="2014-11-10"),
                      away_abbr="ATL", away_team="Atlanta Hawks"),
                 dict(game("two", "2014-11-13T00:30Z", "NYK", "CLE", 2014, date="2014-11-12"),
                      home_abbr="ATL", home_team="Atlanta Hawks")]
        url = "https://www.nba.com/hawks/features/hawks-see-lebron-first-time-week"
        item = dict(title="Hawks See Wade, LeBron For First Time This Week", status="publish",
                    type="article", permalink=url, date="2014-11-10T16:00Z", modified="2014-11-10T16:00Z")
        paragraphs = ["OPPONENTS", "Monday: New York Knicks",
                      "Details: 7:30 p.m. (ET) | Madison Square Garden | Radio",
                      "The Knicks will try to win rebounds and limit turnovers. " * 12,
                      "Wednesday: Cleveland Cavaliers", "Details: 7:30 p.m. (ET) | Philips Arena | Get Tickets",
                      "Cleveland relies on outside shooting to get more points from its bench. " * 10,
                      "MATCHUP TO WATCH", "Next week's games"]

        def select(lines):
            entry = dict(item, contentExpanded=[dict(type="paragraph", text=s) for s in lines])
            with patch.object(articles, "article_state", return_value=entry):
                return list(articles.article_records("ATL", url, b"html", articles.game_index(games),
                                                     notes.records_before(games), 60, retrieved="2026-01-01T00:00Z"))

        one, two = select(paragraphs)
        self.assertEqual([one["lines"], two["lines"]], [[2, 4], [5, 7]])
        self.assertNotIn("Radio", one["text"])
        self.assertNotIn("Get Tickets", two["text"])
        self.assertNotIn("MATCHUP TO WATCH", two["text"])
        for old, new in (("Monday", "Tuesday"), ("Madison Square Garden", "Philips Arena"),
                         ("7:30", "8:30"), ("The Knicks", "The Celtics")):
            rows = select([s.replace(old, new) for s in paragraphs[:4]] + paragraphs[4:])
            self.assertEqual([r["game_id"] for r in rows], ["two"])
        self.assertEqual(select(paragraphs[:-2]), [])

    def test_charlotte_columns_match_both_lists_in_fixture_order(self):
        games = [dict(game("one", "2013-01-03T23:00Z", "NYK", "BOS", 2012),
                      home_abbr="CHA", home_team="Charlotte Bobcats"),
                 dict(game("two", "2013-01-05T23:00Z", "CLE", "NYK", 2012),
                      away_abbr="CHA", away_team="Charlotte Bobcats")]
        url = "https://www.nba.com/hornets/news/preview-keys-beat-celtics-cavs"
        item = dict(title="Preview: Keys to Beat Celtics, Cavs", status="publish", type="article", permalink=url,
                    date="2013-01-03T16:00Z", modified="2013-01-03T16:00Z")
        analysis = "The defense will need to limit second chance points. " * 12
        column = ["By Team Writer, bobcats.com", "January 3, 2013",
                  "KEY MATCHUP vs. CELTICS", "Boston guards " + analysis,
                  "KEY MATCHUP at CAVS", "Cleveland forwards " + analysis,
                  "SCOUTING THE BOBCATS", "Shared team news",
                  "SCOUTING THE CELTICS (0-0)", "Boston rotation " + analysis,
                  "SCOUTING THE CAVALIERS (0-0)", "Cleveland injuries " + analysis,
                  "TUNE IN", "Broadcast times"]

        def select(lines, **changes):
            blocks = [dict(type="paragraph", text=s) for s in lines]
            with patch.object(articles, "article_state", return_value=dict(item, contentExpanded=blocks, **changes)):
                return list(articles.article_records("CHA", url, b"html", articles.game_index(games),
                                                     notes.records_before(games), 60, retrieved="2026-01-01T00:00Z"))

        first, second = select(column)
        self.assertEqual([(r["game_id"], r["kind"], r["lines"]) for r in (first, second)],
                         [("one", "scouting_section", [9, 10]), ("two", "scouting_section", [11, 12])])
        self.assertEqual(first["text"], "\n".join(column[8:10]).strip())
        self.assertEqual(second["text"], "\n".join(column[10:12]).strip())
        short = select(column[:11] + ["Brief notice"] + column[12:])[1]
        self.assertEqual((short["kind"], short["lines"]), ("matchup_preview", [5, 6]))
        pregame.check_shared(*(dict(r, source_lines=r["lines"]) for r in (first, short)))
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            pregame.check_shared(dict(first, source_lines=first["lines"]), dict(short, source_lines=[6, 9]))
        for i, value in [(4, "KEY MATCHUP vs. KNICKS"), (10, "SCOUTING THE SIXERS")]:
            self.assertEqual([r["game_id"] for r in select(column[:i] + [value] + column[i + 1:])], ["one"])
        self.assertEqual(select(column[:10] + ["SCOUTING THE CAVS (1-0)"] + column[11:]), [])
        self.assertEqual(select(column[:1] + ["January 4, 2013"] + column[2:]), [])
        self.assertEqual(select(column, modified="2013-01-06T00:00Z"), [])
        shared = column[:2] + ["Key Matchups: the guards on both visiting teams"] + column[6:]
        for headline in ("Keys to Beat the Celtics and Cavaliers - 01/03/13",
                         "Keys to Beat the Celtics and Cavs"):
            self.assertEqual([r["game_id"] for r in select(shared, title=headline)], ["one", "two"])
        self.assertEqual(select(shared, title="Keys to Beat the Celtics and Cavs - 01/02/13"), [])
        self.assertEqual([r["game_id"] for r in select(shared, title="Keys to Beat the Celtics")], ["one"])

    def test_weekly_clock_check_verifies_repeated_score_against_earlier_game(self):
        previous = dict(game("prior", "2015-03-13T23:00Z", "NYK", "BOS", 2014, 101, 91),
                        home_abbr="CHA", home_team="Charlotte Hornets")
        index = articles.game_index([previous])
        published = articles.stamp("2015-03-19T18:00Z")
        sentence = "The Celtics faced the Hornets and fell, 101-91, on Friday, Mar. 13 in Charlotte."
        column = [sentence, "Another game ended 101-91."]
        checked = articles.weekly_clock_text(column, "CHA", index, published)
        self.assertEqual(checked.count("101-91"), 1)
        self.assertIn("101-91", column[0])
        for key, wrong in (("Celtics", "Knicks"), ("Celtics", "Hornets"), ("Friday", "Saturday"),
                           ("Mar. 13", "Mar. 12"), ("Charlotte", "New York"), ("101-91", "99-91")):
            altered = sentence.replace(key, wrong)
            self.assertEqual(articles.weekly_clock_text([altered], "CHA", index, published), altered)

    def test_wolves_weekly_preview_uses_central_time_and_omits_broadcast_lines(self):
        fixture = dict(game("one", "2017-02-07T01:00Z", "NYK", "BOS", 2016, date="2017-02-06"),
                       home_abbr="MIN", home_team="Minnesota Timberwolves")
        section = "Monday\nWolves vs. Celtics, 7 p.m.\n830 WCCO\nTickets\nWhy you should attend: Defense."
        text = articles.weekly_matchup("MIN", fixture, section)
        self.assertEqual(text, "Monday Wolves vs. Celtics, 7 p.m.\nWhy you should attend: Defense.")
        self.assertIsNone(articles.weekly_matchup("MIN", fixture, section.replace("7 p.m.", "8 p.m.")))

    def test_weekly_calendar_selects_only_the_dated_matchup(self):
        first = dict(game("one", "2012-11-20T00:30Z", "NYK", "BOS", 2012, date="2012-11-19"),
                     home_abbr="ATL", home_team="Atlanta Hawks")
        second = dict(game("two", "2012-11-22T00:00Z", "CLE", "NYK", 2012, date="2012-11-21"),
                      away_abbr="ATL", away_team="Atlanta Hawks")
        first_header = "Monday, Nov. 19, 2012 vs. Boston Celtics (7:3 0 p.m.)"
        second_header = "Wednesday, Nov. 21, 2012 at Cleveland Cavaliers (7 p.m.)"
        page = "\n".join(["ATLANTA HAWKS WEEKLY CALENDAR", "UPCOMING GAMES", first_header,
                          "The Hawks lead the series against Boston. " * 13, "", second_header,
                          "Cleveland won the last meeting in Atlanta. " * 13, "PRACTICE/SHOOTAROUND SCHEDULE",
                          "Unrelated results and other announcements."])
        lines, text = notes.hawks_weekly_preview(page, first)
        self.assertEqual(lines, [3, 4])
        self.assertNotIn("Cleveland", text)
        other_lines, other_text = notes.hawks_weekly_preview(page, second)
        self.assertEqual(other_lines, [6, 7])
        abbreviated = page.replace("Wednesday,", "Wed,")
        self.assertEqual(notes.hawks_weekly_preview(abbreviated, first), (lines, text))
        self.assertEqual(notes.hawks_weekly_preview(abbreviated, second)[0], other_lines)
        wrong_day = page.replace("Wednesday,", "Sat,")
        self.assertEqual(notes.hawks_weekly_preview(wrong_day, first), (lines, text))
        self.assertIsNone(notes.hawks_weekly_preview(wrong_day, second))
        self.assertNotIn("Boston", other_text)
        self.assertNotIn("Unrelated", other_text)
        for bad in ("Celtics", "Nov. 19", "Monday", "vs.", "7:3 0", "UPCOMING GAMES", "PRACTICE/SHOOTAROUND"):
            self.assertIsNone(notes.hawks_weekly_preview(page.replace(bad, "wrong"), first))
        self.assertIsNone(notes.hawks_weekly_preview(page.replace(second_header, first_header), first))
        self.assertEqual(pregame.pdf_selection({"scope": "weekly_calendar"}, text), ("matchup_preview", text))
        item = dict(game_id="one", publisher="ATL", kind="matchup_preview", source_sha256="a" * 64,
                    raw_path="calendar.pdf", url="calendar", available_utc=stamp("2012-11-19T12:00Z"),
                    text=text, source_lines=lines)
        later = dict(item, game_id="two", text=other_text, source_lines=other_lines)
        rows = pregame.indexed_rows([first, second], [item, later], CONFIG)
        self.assertEqual([r["source_lines"] for r in rows if r.get("kind")], [lines, other_lines])
        with self.assertRaises(ValueError):
            pregame.indexed_rows([first, second], [item, dict(later, source_lines=[4, 7])], CONFIG)
        third = dict(second, game_id="three", scheduled_start_utc="2012-11-24T00:00Z", game_date_et="2012-11-23")
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            pregame.indexed_rows([first, second, third],
                                 [item, later, dict(item, game_id="three", source_lines=[7, 13])], CONFIG)

    def test_index_keeps_gaps_ranks_sources_and_rejects_wrong_assignments(self):
        games = [game("g", "2024-11-01T23:00Z", "BOS", "CLE"), game("h", "2024-11-03T23:00Z", "BOS", "PHI")]
        item = dict(game_id="g", publisher="BOS", kind="pdf", available_utc=stamp("2024-11-01T22:00Z"),
                    source_sha256="1" * 64, text="=== PDF PAGE 1 ===\nBoston", url="one")
        preview = dict(item, source_sha256="2" * 64, kind="matchup_preview", text="preview " * 100)
        rows = pregame.indexed_rows(games, [preview, item], CONFIG)
        self.assertEqual([r.get("kind") for r in rows], [None, "pdf", None, None])
        self.assertFalse(any("home_score" in row or "away_score" in row for row in rows))
        first = dict(preview, feed_url="team feed")
        second = dict(first, game_id="h", url="two", text="second preview")
        self.assertEqual(pregame.indexed_rows(games, [first, second], CONFIG)[-1]["url"], "two")
        with self.assertRaises(ValueError):
            pregame.indexed_rows(games, [first, dict(second, url=first["url"])], CONFIG)
        for change in [dict(publisher="PHI"), dict(available_utc=stamp("2024-11-01T22:00:01Z")),
                       dict(game_id="h"), dict(publisher="CLE")]:
            with self.assertRaises(ValueError):
                pregame.indexed_rows(games, [item, item | change], CONFIG)
        other = dict(item, publisher="CLE", text=pregame.page_text({1: "host", 2: "Cavs"}, [2, 2]))
        self.assertEqual(pregame.indexed_rows(games, [item, other], CONFIG)[0]["text"], "=== PDF PAGE 2 ===\nCavs")
        with self.assertRaises(ValueError):
            pregame.check_shared(dict(item, kind="reprinted_notes", source_lines=[1, 4]),
                                 dict(other, kind="reprinted_notes", source_lines=[4, 7]))

    def test_game_coverage_counts_each_scheduled_game_once_and_rejects_stale_previews(self):
        games = [game("g", "2024-11-01T23:00Z", "BOS", "CLE"), game("h", "2024-11-03T23:00Z", "BOS", "PHI")]
        rows = pregame.indexed_rows(games, [], CONFIG)
        preview = {k: rows[0][k] for k in ("game_id", "game_date_et", "season", "schedule_scope", "cutoff_utc")}
        preview.update(away_abbr="CLE", home_abbr="BOS", preview_kind="wire", available_utc=rows[0]["cutoff_utc"])

        def coverage(teams=rows, shared=(preview,)):
            return list(pregame.game_coverage(teams, shared))

        for kind in ("wire", "independent", "statistical", "commercial_excerpt"):
            self.assertEqual(coverage(shared=[dict(preview, preview_kind=kind)]),
                             [("g", "release", kind), ("h", "release", "missing")])
        rows[0]["kind"] = "pdf"
        self.assertEqual(coverage()[0][-1], "one_team")
        rows[1]["kind"] = "game_notes"
        self.assertEqual(coverage()[0][-1], "pair")
        for change in (dict(game_id="extra"), dict(away_abbr="BOS"), dict(season=2025),
                       dict(available_utc=stamp("2024-11-01T22:00:01Z")), dict(preview_kind="unknown")):
            with self.assertRaises(ValueError):
                coverage(shared=[preview | change])
        with self.assertRaises(ValueError):
            coverage(shared=[preview, preview])
        for bad in (rows[:-1], rows + rows[:1]):
            with self.assertRaises(ValueError):
                coverage(bad)

    def test_team_site_revision_and_game_tag(self):
        first = game("g1", "2026-11-01T23:00Z", "BOS", "CLE")
        second = game("g2", "2026-11-03T23:00Z", "NYK", "BOS")
        games = [first, second]
        url = "https://www.nba.com/celtics/news/knicks-preview"
        item = dict(title="11/3 Game Preview: Celtics at Knicks", date="2026-11-01T12:00Z",
                    modified="2026-11-03T22:00Z", type="article", status="publish", permalink=url,
                    taxonomy={"games": {"2": "11/03/2026 BOS@NYK 2"}},
                    contentExpanded=[{"type": "paragraph", "text": "A pregame matchup against the Knicks. " * 18},
                                     {"type": "nba/standings", "text": "live scores"}])

        def record():
            props = {"props": {"pageProps": {"pageObject": item}}}
            raw = ('<script id="__NEXT_DATA__">' + json.dumps(props) + '</script>').encode()
            return articles.article_record("BOS", url, raw, games, notes.records_before(games), 60)

        self.assertEqual(record()["game_id"], "g2")
        self.assertNotIn("live scores", record()["text"])
        # A copied story about a different game can retain a correct heading and tag.
        item["contentExpanded"][0]["text"] = "A pregame matchup against the Rockets. " * 18
        self.assertIsNone(record())
        item["contentExpanded"][0]["text"] = "A pregame matchup against the Knicks. " * 18
        item["modified"] = "2026-11-03T22:00:01Z"
        self.assertIsNone(record())
        item["modified"] = item["date"]
        item["title"] = "11/1 Game Preview: Celtics at Knicks"
        self.assertIsNone(record())

    def test_game_notes_section_stops_at_end_of_list(self):
        blocks = [{"type": "heading", "text": "Noteworthy"},
                  {"type": "list", "html": "<ul><li>" + "Three-point defense " * 12 + "</li></ul>"},
                  {"type": "heading", "text": "Broadcast information"},
                  {"type": "paragraph", "text": "Buy tickets"}]
        genre, body = articles.article_body("IND", {"title": "Game Preview", "contentExpanded": blocks})
        self.assertEqual(genre, "notes_section")
        self.assertIn("Three-point defense", body)
        self.assertNotIn("Buy tickets", body)

    def test_scheduled_pass_uses_eastern_date_and_retries_only_unfinished_prior_slates(self):
        with tempfile.TemporaryDirectory() as staging:
            directory = Path(staging)
            for day in ("2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29", "2026-11-30"):
                (directory / day).mkdir()
                (directory / day / "manifest.json").write_text("{}")
            (directory / "2026-11-26/outcomes.jsonl").touch()
            with patch.object(prospective, "capture") as capture, patch.object(prospective, "save_outcomes") as finals:
                finals.side_effect = [ValueError("unfinished"), None]
                with self.assertRaisesRegex(RuntimeError, "unfinished"):
                    prospective.scheduled_pass(stamp("2026-11-30T01:30Z"), directory, CONFIG)
                capture.assert_called_once_with(date(2026, 11, 29), directory / "2026-11-29", CONFIG)
                self.assertEqual([c.args[0].day for c in finals.call_args_list], [27, 28])

    def test_prospective_stale_masthead_overrides_future_schedule_mention(self):
        g = game("g", "2026-12-04T23:00Z", "PHI", "CLE")
        before = {("g", "home"): (9, 8), ("g", "away"): (8, 9)}
        front = ("Cleveland Cavaliers at Boston Celtics Tuesday, December 1st, 2026. "
                 "Upcoming: December 4 Philadelphia 76ers. " + "notes " * 110)
        self.assertIn("masthead_date_mismatch", prospective.slate_header_flags(front, g, "CLE", before, CONFIG))
        impossible = front.replace("1st,", "32,")
        self.assertIn("invalid_masthead_date", prospective.slate_header_flags(impossible, g, "CLE", before, CONFIG))

    def test_masthead_after_stats_table_overrides_incidental_date(self):
        g = game("g", "2026-12-04T23:00Z", "PHI", "CLE")
        before = {("g", "home"): (9, 8), ("g", "away"): (8, 9)}
        front = ("Cleveland Cavaliers at Philadelphia 76ers. " + "stats " * 140
                 + "On this day in history December 4. TUESDAY , DECEMBER 1, 2026 "
                   "7:30 P.M. EST REGULAR SEASON GAME #18")
        self.assertIn("masthead_date_mismatch", prospective.slate_header_flags(front, g, "CLE", before, CONFIG))
        current = front.replace("TUESDAY , DECEMBER 1", "FRIDAY , DECEMBER 4")
        self.assertNotIn("masthead_date_mismatch", prospective.slate_header_flags(current, g, "CLE", before, CONFIG))

    def test_nba_final_only_tightens_collection_cutoff_and_can_correct_the_day(self):
        fixture = game("game", "2025-03-01T12:30Z", "BOS", "NYK")
        tip = "2025-03-01T02:00:00Z"
        row = dict(gameId="0022400811", gameStatus=3, gameTimeUtc=tip, actualStartTimeUTC="2025-03-01T02:11Z",
                   awayTeam=dict(teamTricode="NYK", score="100"), homeTeam=dict(teamTricode="BOS", score="110"))
        day = "2025-02-28"
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "tipoffs"
            base.mkdir()
            def save(*rows):
                cards = [{"cardData": r} for r in rows]
                page = dict(selectedDate=day, gameCardFeed=dict(modules=[dict(cards=cards)]))
                raw = (b'<script id="__NEXT_DATA__">' + json.dumps({"props": {"pageProps": page}}).encode()
                       + b'</script>')
                url = "https://www.nba.com/games?date=" + day
                meta = dict(url=url, resolved_url=url, retrieved_at_utc="2025-03-03T00:00Z",
                            sha256=hashlib.sha256(raw).hexdigest())
                (base / (day + ".json")).write_text(json.dumps(meta))
                (base / (day + ".html.gz")).write_bytes(gzip.compress(raw))
            save(row)
            result, = notes.earlier_tipoffs([fixture], directory)
            self.assertEqual(result, dict(fixture, scheduled_start_utc=tip, game_date_et=day))
            self.assertEqual(fixture["game_date_et"], "2025-03-01")
            early = dict(result, scheduled_start_utc="2025-03-01T01:30Z")
            self.assertEqual(notes.earlier_tipoffs([early], directory), [early])
            self.assertEqual(notes.earlier_tipoffs([dict(fixture, away_abbr="CLE")], directory)[0]["game_date_et"],
                             "2025-03-01")
            with self.assertRaisesRegex(ValueError, "disagrees"):
                notes.earlier_tipoffs([dict(fixture, away_score=101)], directory)
            save(dict(row, gameStatus=1))
            self.assertEqual(notes.earlier_tipoffs([fixture], directory), [fixture])
            save(row, row)
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                notes.earlier_tipoffs([fixture], directory)
            (base / (day + ".html.gz")).write_bytes(gzip.compress(b"wrong"))
            with self.assertRaisesRegex(ValueError, "receipt"):
                notes.earlier_tipoffs([fixture], directory)

    def test_season_end_games_need_exact_league_schedule_and_final_scoreboards(self):
        previous = game("espn:5", "2025-04-10T22:00Z", "BOS", "NYK")
        row = dict(gid="0022401230", gdte="2025-04-11", gcode="20250411/PORPHI",
                   gdtutc="2025-04-12", utctm="01:00")
        event = {"id": "6", "season": {"type": 2, "year": 2025}, "status": {"type": {"completed": True}},
                 "competitions": [{"date": "2025-04-12T01:00Z", "competitors": [
                     {"homeAway": s, "score": pts, "team": {"abbreviation": name, "displayName": name}}
                     for s, pts, name in (("home", "99", "PHI"), ("away", "104", "POR"))]}]}
        with tempfile.TemporaryDirectory() as directory, patch.object(notes, "load_history", return_value=[previous]):
            base = Path(directory) / "scoreboards"
            self.assertEqual(notes.working_history(CONFIG, directory), [previous])
            base.mkdir()
            manifest = {}
            def save(key, url, data):
                raw = json.dumps(data).encode()
                (base / (key + ".json.gz")).write_bytes(gzip.compress(raw))
                manifest[key] = dict(url=url, resolved_url=url, retrieved_at_utc="2026-01-01T00:00Z",
                                     sha256=hashlib.sha256(raw).hexdigest())
                (base / "manifest.json").write_text(json.dumps(manifest))
            url = prospective.scoreboard_url(date(2025, 4, 11))
            save("2024", "https://data.nba.com/data/10s/v2015/json/mobile_teams/nba/2024/league/00_full_schedule.json",
                 {"lscd": [{"mscd": {"g": [row]}}]})
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                notes.working_history(CONFIG, directory)
            save("2025-04-11", url, {"events": [event]})
            games = notes.working_history(CONFIG, directory)
            sides = pregame.indexed_rows(games, [], CONFIG)
            self.assertEqual([s["schedule_scope"] for s in sides], ["release"] * 2 + ["season_end"] * 2)
            self.assertFalse(any("home_score" in s or "away_score" in s for s in sides))
            save("2025-04-11", url, {"events": [dict(event, id="5")]})
            with self.assertRaisesRegex(ValueError, "overlapping"):
                notes.working_history(CONFIG, directory)
            event["competitions"][0]["date"] = "2025-04-12T01:30Z"
            save("2025-04-11", url, {"events": [event]})
            with self.assertRaisesRegex(ValueError, "Unconfirmed"):
                notes.working_history(CONFIG, directory)
            (base / "2024.json.gz").write_bytes(gzip.compress(b"{}"))
            with self.assertRaisesRegex(ValueError, "receipt"):
                notes.working_history(CONFIG, directory)

    def test_final_scoreboard_requires_completed_matching_games_and_keeps_labels_separate(self):
        day = date(2026, 11, 23)
        teams = [{"homeAway": side, "score": score, "team": {"abbreviation": team, "displayName": team}}
                 for side, score, team in (("home", "99", "PHI"), ("away", "104", "POR"))]
        event = {"id": "1", "season": {"type": 2, "year": 2027},
                 "status": {"type": {"completed": False, "description": "Final"}},
                 "competitions": [{"date": "2026-11-24T01:00Z", "competitors": teams}]}
        games = {"espn:1": {"game_date_et": day.isoformat(), "home_abbr": "PHI", "away_abbr": "POR"}}
        def records():
            return prospective.final_records(day, games, json.dumps({"events": [event]}).encode(), "scoreboard")
        with self.assertRaisesRegex(ValueError, "awaiting confirmed finals"):
            records()
        event["status"]["type"]["completed"] = True
        result, = records()
        self.assertEqual((result["home_points"], result["away_points"], result["home_win"]), (99, 104, 0))
        games["espn:1"].update(home_abbr="POR", away_abbr="PHI")
        with self.assertRaisesRegex(ValueError, "unexpected final matchup"):
            records()

    def test_prospective_capture_excludes_finished_games_and_pdfs_received_after_cutoff(self):
        day = date(2099, 11, 23)
        event = {"id": "123", "season": {"type": 2}, "date": "2099-11-24T00:00Z", "status": {"type": {"state": "pre"}},
                 "competitions": [{"competitors": [
                     {"homeAway": side, "team": {"abbreviation": team, "displayName": name}, "records": []}
                     for side, team, name in (("home", "PHI", "Philadelphia 76ers"), ("away", "POR", "Portland Trail Blazers"))]}]}
        slate = {"events": [event, dict(event, id="final", status={"type": {"state": "post"}})]}
        def fetch(url, *, pdf=False):
            if pdf:
                return b"%PDF-1.5", {"retrieved_at_utc": "2099-11-23T23:00:01Z"}
            return json.dumps(slate).encode(), {"sha256": "a" * 64}
        with tempfile.TemporaryDirectory() as staging, patch.object(prospective, "fetch", side_effect=fetch):
            prospective.capture(day, Path(staging), CONFIG)
            games = json.loads((Path(staging) / "manifest.json").read_text())["games"]
            self.assertEqual(set(games), {"espn:123"})
            self.assertEqual(games["espn:123"]["sources"], {})

    def test_archived_section_uses_only_the_list_next_to_its_heading(self):
        markup = ("<h3>Game recap</h3><ul><li>Other game</li></ul>"
                  "<h3>Noteworthy</h3><ul><li>First &amp; second</li><li>Third</li></ul>"
                  "<h3>Tickets</h3><ul><li>Promotions</li></ul>")
        self.assertEqual(archived_notes_list(markup, "IND", ["Noteworthy"]),
                         "Noteworthy\n• First & second\n• Third")
        with self.assertRaises(AssertionError):
            archived_notes_list(markup.replace("Noteworthy", "Preview"), "IND", ["Noteworthy"])

    def test_archived_html_with_no_revision_date_uses_its_capture_time(self):
        article = {"kind": "html_post", "tier": "archive_proven",
                   "source": {"memento_datetime": "Fri, 01 Mar 2024 18:30:00 GMT"}}
        self.assertEqual(availability_time(article), stamp("2024-03-01T18:30:00Z"))

    def test_suns_notes_require_the_dated_home_and_away_pairing(self):
        fixture = {"game_date_et": "2025-03-21", "away_abbr": "CLE", "home_abbr": "PHX"}
        item = {"taxonomy": {"games": {"123": "03/21/2025 CLE@PHX 123"}},
                "contentExpanded": [{"type": "heading", "text": "Notes"}, {"type": "list"},
                                    {"type": "heading", "text": "Tickets"}, {"type": "list"}]}
        self.assertEqual(api_notes_blocks(item, fixture, "PHX"), ([0, 1], ["Notes"]))
        with self.assertRaises(AssertionError):
            api_notes_blocks(item, dict(fixture, home_abbr="CLE", away_abbr="PHX"), "PHX")

    def test_slugs_follow_franchise_history_and_query_variants(self):
        when = stamp("2013-01-05T12:00:00Z")
        self.assertEqual(notes.slug_team("http://www.nba.com/gamenotes/hornets.pdf", when, CONFIG), "NOP")
        self.assertEqual(notes.slug_team("https://www.nba.com/gamenotes/hornets.pdf", stamp("2016-01-05T12:00:00Z"), CONFIG), "CHA")
        self.assertIsNone(notes.slug_team("https://www.nba.com/gamenotes/hornets.pdf", stamp("2014-01-05T12:00:00Z"), CONFIG))
        self.assertEqual(notes.slug_team("https://www.nba.com/gamenotes/lakers.pdf?ls=footer_nav", when, CONFIG), "LAL")
        self.assertEqual(notes.slug_team("http://www.nba.com/gamenotes//warriors.pdf", when, CONFIG), "GSW")

    def test_placeholder_shared_across_teams_is_dropped(self):
        caps = [capture("20250101120000", "https://www.nba.com/gamenotes/celtics.pdf", "EMPTY"),
                capture("20250101120500", "https://www.nba.com/gamenotes/knicks.pdf", "EMPTY"),
                capture("20250101121000", "https://www.nba.com/gamenotes/knicks.pdf", "REAL")]
        self.assertEqual([v["digest"] for v in notes.rolling_versions(caps, CONFIG)], ["REAL"])

    def test_stale_previous_game_packet_is_not_matched(self):
        history = [game("g1", "2025-01-02T00:30:00Z", "BOS", "NYK", date="2025-01-01"),
                   game("g2", "2025-01-04T00:30:00Z", "BOS", "PHI", date="2025-01-03")]
        caps = [capture("20250101150000", "https://www.nba.com/gamenotes/celtics.pdf", "D1"),   # notes for g1
                capture("20250102150000", "https://www.nba.com/gamenotes/celtics.pdf", "D1")]   # same file, after g1
        matched = notes.match_rolling(notes.rolling_versions(caps, CONFIG), history, CONFIG)
        self.assertEqual([(m["game_id"], m["digest"]) for m in matched], [("g1", "D1")])

    def test_latest_new_version_before_cutoff_wins_and_after_cutoff_is_ignored(self):
        history = [game("g1", "2025-01-02T00:30:00Z", "BOS", "NYK", date="2025-01-01")]
        caps = [capture("20250101140000", "https://www.nba.com/gamenotes/celtics.pdf", "A"),
                capture("20250101210000", "https://www.nba.com/gamenotes/celtics.pdf", "B"),
                capture("20250101233500", "https://www.nba.com/gamenotes/celtics.pdf", "C")]  # after 23:30 cutoff
        matched = notes.match_rolling(notes.rolling_versions(caps, CONFIG), history, CONFIG)
        self.assertEqual([(m["digest"], m["alternates"]) for m in matched if m["team"] == "BOS"], [("B", 1)])

    def test_dated_file_maps_to_exact_game(self):
        history = [game("g9", "2025-02-22T00:30:00Z", "CLE", "NYK", date="2025-02-21")]
        caps = [capture("20250221150000", "https://cdn.nba.com/teams/uploads/sites/1610612739/2025/02/250221-nykcle-notes.pdf", "X")]
        archived, live = notes.match_dated(caps, history, CONFIG)
        self.assertEqual([(c["game_id"], c["tier"]) for c in archived], [("g9", "archive_proven")])
        self.assertTrue(live[0]["url"].endswith("2025/02/250221-nykcle-notes.pdf"))

    def test_header_checks_accept_matching_and_reject_contradicting_records(self):
        g = game("g1", "2025-01-02T00:30:00Z", "BOS", "NYK", date="2025-01-01")
        before = {("g1", "home"): (20, 10), ("g1", "away"): (18, 12)}
        front = "BOSTON CELTICS (20-10) vs NEW YORK KNICKS (18-12) January 1, 2025 TD Garden " + "word " * 120
        self.assertEqual(notes.header_checks(front, g, "BOS", before, CONFIG)[0], [])
        stale = "BOSTON CELTICS (19-10) vs NEW YORK KNICKS (18-12) January 1, 2025 " + "word " * 120
        self.assertIn("home_record_contradicts_history", notes.header_checks(stale, g, "BOS", before, CONFIG)[0])
        wrong_day = "BOSTON CELTICS vs NEW YORK KNICKS December 30, 2024 " + "word " * 120
        self.assertIn("header_date_missing", notes.header_checks(wrong_day, g, "BOS", before, CONFIG)[0])
        undated = "BOSTON CELTICS (20-10) vs NEW YORK KNICKS (18-12) Game #31 TD Garden " + "word " * 120
        self.assertEqual(notes.header_checks(undated, g, "BOS", before, CONFIG)[0], [])
        undated_stale = "BOSTON CELTICS (19-10) vs NEW YORK KNICKS (18-12) Game #30 " + "word " * 120
        self.assertIn("header_date_missing", notes.header_checks(undated_stale, g, "BOS", before, CONFIG)[0])

    def test_one_document_per_team_game_prefers_archive_proof(self):
        site = {"game_id": "g1", "team": "CLE", "tier": "site_timestamped", "reasons": [], "words": 900}
        archive = {"game_id": "g1", "team": "CLE", "tier": "archive_proven", "reasons": [], "words": 500,
                   "capture_timestamp": "20250101120000"}
        rejected = {"game_id": "g1", "team": "CLE", "tier": "archive_proven", "reasons": ["postgame_content"],
                    "capture_timestamp": "20250101220000"}
        self.assertIs(notes.choose([site, rejected, archive])[0], archive)

    def test_post_title_date_maps_to_game(self):
        history = [game("g5", "2026-10-31T00:00:00Z", "NYK", "PHI", season=2026, date="2026-10-30")]
        post = {"team": "NYK", "title": "Knicks vs 76ers Game Notes | October 30, 2026"}
        self.assertEqual(notes.post_game(post, history, CONFIG)["game_id"], "g5")
        post = {"team": "NYK", "title": "Game Notes: Knicks at 76ers (Oct. 30, 2026)"}
        self.assertEqual(notes.post_game(post, history, CONFIG)["game_id"], "g5")

    def test_undated_post_maps_to_next_game_against_named_opponent(self):
        history = [game("g5", "2026-10-31T00:00:00Z", "NYK", "PHI", season=2026, date="2026-10-30")]
        post = {"team": "NYK", "title": "Game Notes: Knicks (3-2) vs. 76ers (2-3)", "published_utc": "2026-10-30T15:00:00Z"}
        self.assertEqual(notes.post_game(post, history, CONFIG)["game_id"], "g5")
        self.assertIsNone(notes.post_game(dict(post, title="Game Notes: Knicks vs. Celtics"), history, CONFIG))
        self.assertIsNone(notes.post_game(dict(post, published_utc="2026-10-31T01:00:00Z"), history, CONFIG))


class MatchupPreviewTests(unittest.TestCase):
    def setUp(self):
        self.game = game("first", "2024-12-18T00:00:00Z", "NYK", "BOS", date="2024-12-17")
        self.rematch = game("second", "2024-12-19T00:00:00Z", "BOS", "NYK", date="2024-12-18")
        self.received = stamp("2026-12-19T00:00:00Z")
        self.cutoff = notes.cutoff_of(self.game, CONFIG)
        self.fixtures = {date(2024, 12, 17): [(self.cutoff, self.game), (notes.cutoff_of(self.rematch, CONFIG), self.rematch)]}
        self.lead = "The New York Knicks will host the Boston Celtics on Tuesday night."
        self.item = dict(id=8, type="news", status="publish", date_gmt="2024-12-17T12:00:00",
                         modified_gmt="2024-12-17T16:00:00", link=previews.WIRE + "/nba/knicks-celtics/",
                         class_list=["news_cat-preview", "news_cat-nba"], title={"rendered": "Knicks host Celtics"},
                         content={"rendered": "<p>" + self.lead + "</p>", "protected": False})

    def test_cup_final_has_pregame_records_but_does_not_change_standings(self):
        final = dict(self.game, game_id="espn:401734908")
        games = [self.game, final, self.rematch]
        before = notes.records_before(games, standings=True)
        self.assertEqual(before[final["game_id"], "home"], (1, 0))
        self.assertEqual(before["second", "away"], (1, 0))
        self.assertEqual(before["second", "home"], (0, 1))
        self.assertEqual(notes.records_before(games)["second", "away"], (2, 0))

    def test_imported_preview_checks_the_original_edit_time_and_mountain_clock(self):
        matchup = dict(self.game, home_team="Denver Nuggets", home_abbr="DEN")
        fixtures = {date(2024, 12, 17): [(self.cutoff, matchup)]}
        before = {("first", "away"): (20, 5), ("first", "home"): (18, 7)}
        item = dict(headline="Preview: Celtics at Nuggets", articleSection=["Game Previews"],
                    author={"name": "Reporter"})
        meta = dict(url=previews.DENVER + "preview-celtics-at-nuggets/")
        posted = "2024-12-17T14:00:00Z"
        updated = "2024-12-17T15:00:00Z"
        page = ('<div class="post-content"><p>Who: Boston Celtics (20-5) at Denver Nuggets (18-7)</p>'
                '<p>When: 5:00 PM MST</p><p>Where: Denver</p><p>Rebounds and points per game</p>'
                '<p>Prediction: skip</p><!-- ImportComments='
                + json.dumps(dict(createdAt=posted, updatedAt=updated)) + ' --></div>')

        def parse(html):
            revision = (html, item, stamp(posted), stamp(posted), self.received)
            with patch.object(previews, "wordpress_revision", return_value=revision):
                return previews.denver_story(b"", meta, fixtures, before)

        _, row = parse(page)
        self.assertEqual(row["available_utc"], stamp(updated))
        self.assertNotIn("Prediction", row["text"])
        for a, b in [(posted, updated), (updated, "2024-12-17T23:01:00Z"), ("ImportComments", "other"),
                     ("18-7", "18-8"), ("5:00", "6:00"), ("MST", "MDT"), ("PM", "AM")]:
            self.assertIsNone(parse(page.replace(a, b)))
        early = dict(matchup, scheduled_start_utc="2024-12-17T17:30:00Z")
        self.assertTrue(previews.printed_tip_matches(early, "When: 10:30 AM MST"))

    def sitemap_receipt(self, url, link, revision):
        path = previews.RAW / "sitemaps"
        path.mkdir(exist_ok=True)
        xml = f"<url><loc>{url}</loc><lastmod>{revision}</lastmod></url>".encode()
        sha = previews.digest(xml)
        (path / (sha + ".gz")).write_bytes(gzip.compress(xml))
        return dict(url=link, resolved_url=link, sha256=sha, retrieved_at_utc=self.received.isoformat())

    def test_oregon_weekly_column_keeps_only_the_dated_matchup_above_the_pick(self):
        url = previews.OREGON + "portland-trail-blazers-week-preview/"
        link = previews.OREGON + "post-sitemap2.xml"
        author = {"name": "Reporter", "@id": previews.OREGON + "#writer"}
        person = dict(author, url=previews.OREGON + "author/reporter/", **{"@type": "Person"})
        website = {"@id": previews.OREGON + "#website", "@type": "WebSite",
                   "name": "Oregon Sports News", "url": previews.OREGON}
        title = "Portland Trail Blazers Week Preview"
        posted = "2024-12-17T13:00:00Z"
        item = dict(headline=title, articleSection=["Portland Trail Blazers"], author=author, datePublished=posted,
                    mainEntityOfPage={"@id": url}, **{"@id": url + "#article", "@type": "Article"})
        web = dict(datePublished=posted, url=url, isPartOf={"@id": website["@id"]}, **{"@id": url, "@type": "WebPage"})
        game_row = dict(self.game, away_abbr="POR", away_team="Portland Trail Blazers")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game_row)]}
        section = ["Tuesday, Dec. 17: @ the New York Knicks", "The Skinny: The Knicks will host on Tuesday.",
                   "The guards will look to score in transition and create assists. " * 20, "Matchup to Watch: Guards."]
        section[2] = section[2].strip()
        review = dict(game_id="first", paragraphs=len(section),
                      text_sha256=previews.digest("\n".join(section).encode()))
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            def read(heading=section[0], end="Prediction: Winner", revision=posted, writer="Reporter"):
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), review=review,
                            sitemap=self.sitemap_receipt(url, link, revision))
                graph = json.dumps({"@graph": [website, person, web, item]})
                lines = ["Prior game.", heading + ", TV", *section[1:], end, "Next game."]
                markup = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                          f'<script type="application/ld+json">{graph}</script><h1 class="entry-title">{title}</h1>'
                          f'<a href="{person["url"]}">{writer}</a><div class="entry-content clearfix">'
                          + "".join(f"<p>{line}</p>" for line in lines) + "</div></article>")
                return previews.oregon_story(markup.encode(), meta, fixtures, {})

            self.assertEqual(read()[1]["text"], "\n".join(section))
            self.assertIsNone(read(heading=section[0].replace("@", "vs.")))
            self.assertIsNone(read(heading=section[0].replace("17", "15")))
            self.assertIsNone(read(end="Next matchup"))
            self.assertIsNone(read(writer="Unrelated"))
            self.assertIsNone(read(revision="2024-12-17T13:00:01Z"))

    def test_rockets_fuel_checks_records_tip_order_date_and_sitemap(self):
        url = previews.ROCKETS_FUEL + "rockets-vs-celtics-pre-game-12-17-24/"
        fixture = dict(self.game, home_team="Houston Rockets", home_abbr="HOU")
        fixtures = {date(2024, 12, 17): [(self.cutoff, fixture)]}
        before = {("first", "home"): (15, 7), ("first", "away"): (16, 8)}
        posted, revision = "2024-12-17T16:00Z", "2024-12-17T16:20Z"
        lines = ["The Rockets will host the Celtics tonight.", "Both teams defend the three.",
                 "Toyota Center: Houston, Texas", "Jersey Colors:", "Boston Celtics (16-8): Green",
                 "Houston Rockets (15-7): White", "TV: 6 PM CT"]
        page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                f'<meta property="article:modified_time" content="{revision}">'
                '<article id="post-15" class="post-15 post type-post status-publish category-news">'
                '<h1 class="entry-title">Rockets vs. Celtics Pre-Game 12/17/24</h1>'
                f'<time class="entry-date published" datetime="{posted}"></time>'
                f'<a class="url fn n" href="{previews.ROCKETS_FUEL}author/editor/">Editor</a>'
                '<div class="entry-content">' + "".join(f"<p>{v}</p>" for v in lines) + '</div></article>')
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            def parse(markup, modified=revision):
                source = self.sitemap_receipt(url, previews.ROCKETS_FUEL + "sitemap-1.xml", modified)
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), sitemap=source)
                return previews.rockets_story(markup.encode(), meta, fixtures, before)

            self.assertEqual(parse(page)[1]["text"], "\n".join(lines[:2]))
            self.assertEqual(parse(page.replace("TV: 6 PM CT", "Tip-Off: 6 PM CT</p><p>TV: National"))[0], fixture)
            for src, bad in (("6 PM CT", "7 PM CT"), ("16-8", "16-9"), ("12/17/24", "12/18/24"),
                             ("defend", "betting"), ("Boston Celtics", "Houston Rockets")):
                self.assertIsNone(parse(page.replace(src, bad)))
            self.assertIsNone(parse(page, posted))
            late = "2024-12-17T23:01Z"
            self.assertIsNone(parse(page.replace(revision, late), late))

    def test_strickland_uses_reviewed_paragraphs_and_checks_signed_dated_fixture(self):
        url = previews.STRICKLAND + "game-day-knicks-celtics-12-17-24"
        item = dict(headline="Game Day: Knicks vs. Celtics, 12/17/24", author="A. Writer",
                    datePublished="2024-12-17T12:00Z", dateModified="2024-12-17T13:00Z")
        review = dict(game_id="first", paragraphs=1, text_sha256=previews.digest(self.lead.encode()))

        def parse(selection=review, visible=None, **changes):
            data = dict(item, **changes)
            story = dict(data, url=url, publisher={"name": "The Strickland: Knicks"}, **{"@type": "Article"})
            fields = "".join(f'<meta itemprop="{k}" content="{v}">' for k, v in data.items())
            page = (f'<link rel="canonical" href="{url}"><script type="application/ld+json">{json.dumps(story)}</script>'
                    f'{fields}<article id="article-a1"><a>Game Previews</a><h1>{data["headline"]}</h1>'
                    f'<a class="blog-author-name">{visible or data["author"]}</a>'
                    f'<div class="sqs-html-content"><p>{self.lead}</p><p>Knicks by 7</p></div></article>')
            meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), review=selection)
            return previews.strickland_story(page.encode(), meta, self.fixtures, notes.records_before([self.game]))

        self.assertEqual(parse()[1]["text"], self.lead)
        self.assertIsNone(parse(visible="Another author"))
        self.assertIsNone(parse(selection=dict(review, game_id="second")))
        self.assertIsNone(parse(selection=dict(review, paragraphs=2,
                                               text_sha256=previews.digest((self.lead + "\nKnicks by 7").encode()))))
        self.assertIsNone(parse(headline="Game Day: Knicks @ Celtics, 12/17/24"))
        self.assertIsNone(parse(headline="Game Day: Knicks vs. Celtics, 12/18/24"))
        self.assertIsNone(parse(dateModified="2024-12-17T23:01Z"))

    def test_chronicle_matches_the_visible_report_and_skips_the_results_gallery(self):
        posted = "2024-12-17T16:00:00Z"
        link = "https://www.chron.com/sitemap/web-2024-12.xml"
        url = previews.CHRON + "Rockets-vs-Celtics-123.php"
        game = dict(self.game, home_team="Houston Rockets", home_abbr="HOU")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game)]}
        before = {("first", "home"): (15, 7), ("first", "away"): (16, 8)}
        lines = ["When/where: 6 p.m. Tuesday/Toyota Center", "TV/radio: Local station",
                 "So far: Rockets 15-7, Celtics 16-8", "The Rockets face the Celtics tonight."]

        def parse(parts, **changes):
            story = {"@type": "NewsArticle", "mainEntityOfPage": url, "url": url, "datePublished": posted,
                     "author": [{"@type": "Person", "name": "Writer"}], "publisher": {"name": "Chron"},
                     "articleSection": "Sports/Rockets", "dateModified": posted, "isAccessibleForFree": True,
                     "headline": "Scouting report: Rockets vs. Celtics", "articleBody": " ".join(parts)}
            story.update(changes)
            page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                    f'<meta property="article:modified_time" content="{posted}">'
                    f'<script type="application/ld+json">{json.dumps(story)}</script>'
                    '<article class="game"><p>Final score</p>' + "".join(f"<p>{s}</p>" for s in parts) +
                    '<p>Latest news</p></article>')
            selected = "\n".join([parts[0], *parts[2:]])
            review = dict(game_id="first", paragraphs=4, omit=[2], text_sha256=previews.digest(selected.encode()))
            meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), review=review,
                        sitemap=self.sitemap_receipt(url, link, posted))
            return previews.chronicle_story(page.encode(), meta, fixtures, before)

        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            _, row = parse(lines)
            self.assertEqual(row["text"], "\n".join([lines[0], *lines[2:]]))
            for old, new in (("6 p.m.", "7 p.m."), ("Tuesday", "Monday"), ("15-7", "16-7"),
                             ("Toyota Center", "TD Garden")):
                self.assertIsNone(parse([s.replace(old, new) for s in lines]))
            self.assertIsNone(parse(lines, articleBody=" ".join(lines[:3])))
            self.assertIsNone(parse(lines, dateModified="2024-12-17T23:01:00Z"))
            self.assertIsNone(parse(lines, isAccessibleForFree=False))

    def test_heat_preview_requires_a_signed_column_both_records_and_the_annual_sitemap(self):
        url = previews.HEAT + "game-news/celtics-heat-game-preview/"
        link = previews.HEAT + "sitemap-posttype-post.2024.xml"
        posted = "2024-12-17T02:41:00Z"
        base = dict(datePublished=posted)
        item = dict(base, headline="Miami Heat vs. Boston Celtics Game Preview", articleSection=["Game News"],
                    publisher={"@id": previews.HEAT + "#organization"}, author={"name": "Reporter"},
                    mainEntityOfPage={"@id": url}, **{"@id": url + "#article", "@type": "Article"})
        web = dict(base, url=url, **{"@id": url, "@type": "WebPage"})
        page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                '<script type="application/ld+json">' + json.dumps({"@graph": [web, item]}) + '</script>'
                '<div class="entry-content rbct clearfix"><p class="p1">The Miami Heat (16-9) will host the '
                'Boston Celtics (18-7) at home.</p><p>' + 'Both teams rely on scoring in the paint. ' * 30 +
                '[xyz-ihs snippet="Ad"]</p><p>Tipoff is set for 7:00 pm EST on Sun Sports.</p>'
                '<div class="e-shared-sec entry-sec"><p>The home team won by a wide margin.</p>')
        matchup = dict(self.game, home_team="Miami Heat", home_abbr="MIA")
        fixtures = {date(2024, 12, 17): [(self.cutoff, matchup)]}
        before = {("first", "away"): (18, 7), ("first", "home"): (16, 9)}
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            def parse(body, source=link, revision=posted):
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(),
                            sitemap=self.sitemap_receipt(url, source, revision))
                return previews.heat_story(body.encode(), meta, fixtures, before)

            fixture, row = parse(page)
            self.assertEqual(fixture, matchup)
            self.assertNotRegex(row["text"], "Sun Sports|xyz-ihs|won by")
            self.assertIsNone(parse(page, source=link.replace("2024", "2025")))
            self.assertIsNone(parse(page, revision="2024-12-17T23:01:00Z"))
            for old, new in (("16-9", "17-9"), ("18-7", "18-8"), ("7:00 pm", "7:30 pm"),
                             ("Reporter", ""), ("Game News", "Recaps"), ("e-shared-sec", "unrelated")):
                self.assertIsNone(parse(page.replace(old, new)))

    def test_last_word_requires_the_dated_reviewed_matchup_and_tip(self):
        url = previews.LAST_WORD + "2024/12/17/injury-update/"
        posted = "2024-12-17T12:41:00Z"
        listing = "The Boston Celtics will face the New York Knicks at the 7 pm ET tip."
        item = dict(datePublished=posted, headline="Knicks face Celtics on Tuesday",
                    publisher={"@id": previews.LAST_WORD + "#organization"},
                    author={"name": "Reporter", "@id": previews.LAST_WORD + "author/reporter/"},
                    mainEntityOfPage={"@id": url + "#webpage"}, **{"@id": url + "#richSnippet", "@type": "NewsArticle"})
        web = dict(datePublished=posted, url=url, **{"@id": url + "#webpage", "@type": "WebPage"})
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            source = self.sitemap_receipt(url, previews.LAST_WORD + "post-sitemap4.xml", posted)

            def parse(quote=listing, **changes):
                graph = json.dumps({"@graph": [item | changes, web]})
                page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                        f'<script type="application/ld+json">{graph}</script><article>'
                        f'<div class="entry-content content-styled max-w-none"><p>Roundup. {quote} Favorites.</p>'
                        '<p>Their defense, starters, rotation and shooting are all affected.</p>'
                        '<blockquote><p>Later updates.</p></blockquote></div></article>')
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), sitemap=source,
                            review=dict(game_id="first", passage=quote))
                return previews.last_word_story(page.encode(), meta, self.fixtures, {})

            match, row = parse()
            self.assertEqual(match, self.game)
            self.assertEqual(row["text"], listing + "\nTheir defense, starters, rotation and shooting are all affected.")
            self.assertIsNone(parse(listing.replace("7 pm", "noon")))
            self.assertIsNone(parse(dateModified="2024-12-17T23:05:00Z"))
            self.assertIsNone(parse(mainEntityOfPage={"@id": url}))

    def test_brooklyn_game_requires_a_signed_edition_and_ignores_tables(self):
        site = previews.BROOKLYN
        url, posted = site + "nets-host-celtics/", "2024-12-17T18:00:00Z"
        fixture = dict(self.game, game_id="nets", home_abbr="BKN", home_team="Brooklyn Nets")
        fixtures = {date(2024, 12, 17): [(self.cutoff, fixture)]}
        lead = "The Brooklyn Nets will host the Boston Celtics tonight."
        web = {"@id": url + "#webpage", "@type": "WebPage", "url": url, "datePublished": posted}
        item = {"@type": "BlogPosting", "@id": url + "#richSnippet", "datePublished": posted,
                "mainEntityOfPage": {"@id": web["@id"]}, "publisher": {"@id": site + "#organization"},
                "author": {"@id": site + "author/writer/", "name": "Writer"},
                "articleSection": "Nets", "headline": "Nets host Celtics &ndash; The Brooklyn Game"}
        edition = {"@type": "NewsArticle", "url": url, "creator": ["Writer"], "headline": "A trip to Brooklyn",
                   "datePublished": posted, "dateModified": posted}
        page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                '<script type="application/ld+json">' + json.dumps({"@graph": [web, item]}) + '</script>'
                f'<script type="application/ld+json" class="wp-parsely-metadata">{json.dumps(edition)}</script>'
                f'<a href="{site}author/writer/" title="Posts by Writer">Writer</a>'
                '<h1 class="article-title">A trip to Brooklyn</h1><div class="article-content">'
                f'<table><tr><td><p>Widget</p></td></tr></table><p>{lead}</p></div><!-- .article-content -->')
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            def parse(body, updated=posted):
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(),
                            sitemap=self.sitemap_receipt(url, site + "post-sitemap34.xml", updated),
                            review=dict(game_id="nets", paragraphs=1, passage=lead, text_sha256=previews.digest(lead.encode())))
                return previews.brooklyn_story(body.encode(), meta, fixtures, {})

            self.assertEqual(parse(page)[1]["text"], lead)
            self.assertIsNone(parse(page.replace("Posts by Writer", "Posts by Guest")))
            self.assertIsNone(parse(page.replace("A trip to Brooklyn</h1>", "A different story</h1>")))
            self.assertIsNone(parse(page, "2024-12-17T18:01:00Z"))

    def test_injury_column_matches_original_paragraphs_and_monthly_sitemap(self):
        site = previews.ESSENTIALLY
        url, posted = site + "nba-news-celtics-at-knicks/", "2024-12-17T15:00:00Z"
        lead = "The Knicks will host the Boston Celtics tonight without their starting guard."
        person = {"@id": site + "#writer", "@type": "Person", "url": site + "author/writer/", "name": "Writer"}
        item = {"@id": url + "#article", "@type": "NewsArticle", "headline": "Knicks host Celtics",
                "publisher": {"@id": site + "#organization"}, "mainEntityOfPage": {"@id": url},
                "author": {"@id": person["@id"], "name": "Writer"}, "articleSection": ["NBA"],
                "articleBody": lead, "datePublished": posted, "dateModified": posted}
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            def parse(updated=posted, **changes):
                graph = json.dumps({"@graph": [dict(item, **changes), person]})
                body = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                        f'<script type="application/ld+json">{graph}</script>'
                        f'<article class="body"><p>Live update</p><p>{lead}</p></article>')
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(),
                            sitemap=self.sitemap_receipt(url, site + "sitemap-pt-post-2024-12.xml", updated),
                            review=dict(game_id="first", paragraphs=1, passage=lead, text_sha256=previews.digest(lead.encode())))
                return previews.essentially_story(body.encode(), meta, self.fixtures, {})

            self.assertEqual(parse()[1]["text"], lead)
            self.assertIsNone(parse(articleBody="Unrelated copy"))
            self.assertIsNone(parse(author={"@id": site + "#unknown"}))
            self.assertIsNone(parse("2024-12-17T15:01:00Z"))
            late = "2024-12-17T23:01:00Z"
            self.assertIsNone(parse(late, dateModified=late))

    def test_contributors_in_a_rotation_are_distinct_from_recruitment(self):
        self.assertIsNone(previews.PROMO.search("The Bulls will rely on their young contributors."))
        for text in ("Seeking new contributors", "Contributors wanted", "Become a contributor"):
            self.assertRegex(text, previews.PROMO)

    def test_on_si_verifies_the_visible_preview_with_its_team_sitemap(self):
        site = previews.ON_SI + "knicks/onsi/"
        url = site + "news/knicks-host-boston"
        link = site + "articles-sitemap.xml?quarter_year=q4y2024"
        posted = "2024-12-17T20:04:00Z"
        text = self.lead + "\nKnicks injury report\nNone"
        review = dict(game_id="first", paragraphs=3, passage=self.lead, text_sha256=previews.digest(text.encode()))
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            def parse(clock=posted, updated=posted, injury="None", insert="", **changes):
                item = {"@type": "NewsArticle", "mainEntityOfPage": {"@type": "WebPage", "@id": url},
                        "author": {"@type": "Person", "name": "Writer", "url": site + "author/writer"},
                        "headline": "Knicks host Celtics", "datePublished": posted, "dateModified": updated}
                page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                        f'<meta property="article:modified_time" content="{updated}">'
                        f'<script type="application/ld+json">{json.dumps(item | changes)}</script>'
                        '<script type="application/ld+json">{"@type":"NewsArticle","headline":"Later news"}</script>'
                        f'<article class="article-content"><!--<p>{self.lead}</p>-->'
                        f'<p>{self.lead}<br/>Spread: Knicks -3</p>{insert}<h2>Knicks injury report</h2><p>{injury}</p>'
                        '<p>Other news</p></article>')
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), review=review,
                            sitemap=self.sitemap_receipt(url, link, clock))
                return previews.on_si_story(page.encode(), meta, self.fixtures, {})

            match, row = parse()
            self.assertEqual((match, row["text"], row["available_utc"]), (self.game, text, stamp(posted)))
            extra = "2024-12-17T20:04:01Z"
            self.assertEqual(parse(clock=extra)[1]["available_utc"], stamp(extra))
            self.assertIsNone(parse(clock="2024-12-17T20:04:02Z"))
            self.assertIsNone(parse(clock="2024-12-17T23:00:01Z", updated="2024-12-17T23:00:00Z"))
            self.assertIsNone(parse(clock="2024-12-17T20:14:00Z"))
            self.assertIsNone(parse(clock="2024-12-17T23:04:00Z", updated="2024-12-17T23:04:00Z"))
            self.assertIsNone(parse(mainEntityOfPage={"@id": url + "-elsewhere"}))
            self.assertIsNone(parse(injury="Questionable"))
            self.assertIsNone(parse(headline="Knicks host Celtics, betting tips"))
            self.assertEqual(parse(headline="Knicks injury update")[0], self.game)
            self.assertEqual(parse(headline="Game Preview: Boston Celtics")[0], self.game)
            self.assertIsNone(parse(headline="Knicks vs. Nets"))
            self.assertIsNone(parse(headline="Nets visit Celtics"))
            self.assertIsNone(parse(headline="League injury update"))
            insert = "<p>Follow us</p><p>Embedded tweet</p>"
            review.update(paragraphs=5, omit=[2, 3])
            self.assertEqual(parse(insert=insert)[1]["text"], text)
            for bad in ([2], [2, 3, 3], [3, 2], [0, 2, 3], [2, 3, 6], [2.0, 3], "23"):
                review["omit"] = bad
                self.assertIsNone(parse(insert=insert))

    def test_heavy_requires_signed_selection_and_resolves_sitemap_clock_in_eastern(self):
        url = previews.HEAVY + "new-york-knicks/celtics-preview/"
        link = "https://heavy.com/post-new-york-knicks-sitemap-1.xml"
        posted = "2024-12-17T20:04:00Z"
        lead = self.lead.replace("on Tuesday night", "tonight")
        text = lead + "\nThe starting lineup will change."
        review = dict(game_id="first", paragraphs=2, passage=lead, text_sha256=previews.digest(text.encode()))
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            def parse(clock="2024-12-17T15:04:00Z", published=posted, **changes):
                item = {"@type": "NewsArticle", "publisher": {"name": "Heavy"}, "url": url, "mainEntityOfPage": url,
                        "author": {"@type": "Person", "name": "Writer"}, "headline": "Knicks host Celtics",
                        "articleBody": text + "\nhttps://example.org/\nOther news", "datePublished": published,
                        "dateModified": published}
                page = (f'<link rel="canonical" href="{url}"><meta name="author" content="Writer">'
                        f'<time itemprop="dateModified" datetime="{published}"></time>'
                        f'<meta property="article:published_time" content="{published}">'
                        f'<script type="application/ld+json">{json.dumps(item | changes)}</script>')
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), review=review,
                            sitemap=self.sitemap_receipt(url, link, clock))
                return previews.heavy_story(page.encode(), meta, self.fixtures, {})

            match, row = parse()
            self.assertEqual((match, row["text"], row["available_utc"]), (self.game, text, stamp(posted)))
            self.assertIsNone(parse(clock=posted))
            self.assertIsNone(parse(clock="2024-12-17T18:04:00Z", published="2024-12-17T23:04:00Z"))
            self.assertIsNone(parse(articleBody=text + " Edited."))
            self.assertIsNone(parse(dateModified="2024-12-17T23:05:00Z"))
            self.assertIsNone(parse(author={"@type": "Person", "name": "Elsewhere"}))

    def test_gotham_requires_signed_dated_visitor_first_listing_and_pregame_revision(self):
        url = previews.GOTHAM + "feeds/posts/default/82?alt=json"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(),
                    last_modified="Tue, 17 Dec 2024 15:30:00 GMT")
        body = ("By Nick Ziegler (@Ziggy26x)<br>December 17<sup>th</sup>, 2024<br>"
                "Boston Celtics vs. New York Knicks<br>Pre-Game News and Notes<br>" + self.lead +
                " The Knicks need defense, rebounds, scoring and assists.<br><table>Photo credit</table>")

        def parse(text=body, title="W2W4: Celtics vs. Knicks, December 17", receipt=meta):
            entry = {"id": {"$t": "tag:blogger.com,1999:blog-4060809367948636866.post-82"},
                     "published": {"$t": "2024-12-17T14:30:00Z"}, "updated": {"$t": "2024-12-17T15:30:00Z"},
                     "title": {"$t": title}, "author": [{"name": {"$t": "Anonymous"}}],
                     "link": [{"rel": "alternate", "href": previews.GOTHAM + "2024/12/w2w4-celtics.html"}],
                     "content": {"$t": text}}
            return previews.gotham_story(json.dumps(dict(entry=entry)).encode(), receipt, self.fixtures, {})

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertNotIn("Photo credit", row["text"])
        self.assertIsNone(parse(body.replace("Nick Ziegler", "Anonymous")))
        self.assertIsNone(parse(body.replace("17<", "18<")))
        self.assertIsNone(parse(body.replace("Boston Celtics vs. New York Knicks", "Knicks vs. Celtics")))
        self.assertIsNone(parse(title="W2W4: Celtics vs. Knicks, December 15"))
        self.assertIsNone(parse(receipt=dict(meta, last_modified="Tue, 17 Dec 2024 23:30:00 GMT")))

    def test_dallas_entry_checks_revision_date_records_and_each_projected_position(self):
        fixture = dict(self.game, home_abbr="DAL", home_team="Dallas Mavericks")
        fixtures = {date(2024, 12, 17): [(self.cutoff, fixture)]}
        before = {("first", "away"): (10, 5), ("first", "home"): (9, 6)}
        feed = previews.MAVS_BLOG + "feeds/posts/default/25?alt=json"
        meta = dict(url=feed, resolved_url=feed, retrieved_at_utc=self.received.isoformat(),
                    last_modified="Tue, 17 Dec 2024 15:30:00 GMT")
        five = [p + ": Player Name" for p in ("PG", "SG", "SF", "PF", "C")]
        body = "<br />".join(["Dallas Mavericks (9-6) vs. Boston Celtics (10-5)", "Tue. Dec. 17, 6:00 CST at the AAC",
                             "Line: Mavs by 3", "Projected Starters", "Mavs", *five, "Celtics", *five,
                             "Team Leaders", "PPG: Player, 20", "Notes", ("The Celtics will visit Dallas to face a new starting lineup. " * 5)])

        def parse(markup=body, receipt=meta):
            entry = {"id": {"$t": "tag:blogger.com,1999:blog-2714957488288259130.post-25"},
                     "published": {"$t": "2024-12-17T09:00:00-06:00"},
                     "updated": {"$t": "2024-12-17T09:30:00.012-06:00"},
                     "title": {"$t": "Mavericks vs. Celtics: Game 16 Preview"},
                     "link": [{"rel": "alternate", "href": previews.MAVS_BLOG + "2024/12/mavs-celtics.html"}],
                     "author": [{"name": {"$t": "Writer"}}], "content": {"$t": markup}}
            return previews.dallas_lineups(json.dumps({"entry": entry}).encode(), receipt, fixtures, before)

        game, row = parse()
        self.assertTrue(previews.substantial_preview(game, row))
        self.assertNotRegex(row["text"], "Line:|PPG:")
        self.assertIsNone(parse(receipt=dict(meta, last_modified="Wed, 18 Dec 2024 15:30:00 GMT")))
        for original, changed in (("Dec. 17", "Dec. 16"), ("6:00", "6:30"), ("Tue.", "Thu."),
                                  ("10-5", "10-6"), ("PG:", "SF:"), ("vs.", "at"), ("Notes", "Other")):
            self.assertIsNone(parse(body.replace(original, changed, 1)))

    def scouting_passages(self, first, extra=""):
        a = self.lead + " " + "Boston has scored more points in the paint in recent games. " * 11 + extra
        b = "New York will need to limit turnovers and control the defensive glass. " * 11
        a, b = a.strip(), b.strip()
        review = dict(game_id="first", passages=[[first, 0, len(a)], [first + 1, 0, len(b)]],
                      text_sha256=previews.digest((a + "\n" + b).encode()))
        return f"<p>{a}</p><p>{b}</p>", review

    def test_station_wire_needs_both_signed_copies_and_matching_clocks(self):
        lead = "Boston Celtics (16-8) will visit the Knicks (12-12) on Tuesday."
        before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
        item = dict(self.item, content={"rendered": f"<p>{lead}</p><p></p><p>--Field Level Media</p>"})
        published = stamp("2024-12-17T17:00Z")
        page = (f'"timestamp_published":"{int(published.timestamp())}",'
                f'"timestamp_modified":"{int(self.cutoff.timestamp())}"'
                '<h1>Knicks host Celtics</h1></svg>Dec 17, 2024 | 11:00 AM</span></span>'
                "<span class='sc-author'>By Syndicated Content</span>"
                f"<article class='mainArticle'><p>{lead}</p><p>–Field Level Media</p>"
                '<div class="clear">')

        def read(source):
            return previews.radio_wire_text(source.encode(), item, self.game, self.fixtures, before,
                                            published, self.cutoff)

        self.assertEqual(read(page), lead)
        for old in ("11:00", "timestamp_modified", "Field Level Media", "Knicks host", "Tuesday"):
            self.assertIsNone(read(page.replace(old, "other")))
        before["first", "away"] = (17, 8)
        self.assertIsNone(read(page))

    def test_reviewed_game_columns_check_byline_tip_and_team_records(self):
        game = dict(self.game, away_team="New Orleans Hornets", away_abbr="NOP")
        published = stamp("2024-12-17T17:00Z")
        page = ('<time datetime="2024-12-17T11:00:00-06:00">December 17, 2024</time>'
                '<p class="wp-block-post-author__name">Reporter</p>')
        title = "Game On: Hornets @ Knicks"
        lead = "The Hornets will visit the Knicks tonight. They must defend the paint and force turnovers. " * 5
        lines = ["Keys to the Game", lead.strip()]
        item = dict(link=previews.BOURBON + "2024/12/17/game-on/", author=1,
                    _embedded={"author": [dict(id=1, name="Reporter")]})

        def check(game, item, page, title, lines, records=None):
            body = "\n".join(f"<p>{s}</p>" for s in lines)
            proof = dict(game_id="first", paragraphs=len(lines), text_sha256=previews.digest("\n".join(lines).encode()))
            return previews.game_column(dict(item, content={"rendered": body}), title, game, page, proof,
                                        records or {}, published)

        self.assertEqual(check(game, item, page, title, lines), "\n".join(lines))
        self.assertIsNone(check(game, item, page.replace("Reporter", "Editor"), title, lines))
        self.assertIsNone(check(game, item, page.replace("11:00", "12:00"), title, lines))
        game = dict(self.game, away_team="Golden State Warriors", away_abbr="GSW")
        item = dict(link="https://www.warriorsworld.net/inside-the-scope/")
        title = "Inside the Scope: Golden State Warriors (7-3) x New York Knicks (6-4)"
        page = '<time class="updated" datetime="2024-12-17">'
        records = {("first", "home"): (6, 4), ("first", "away"): (7, 3)}
        lines = ["Game Info", "Tip Off: 4:00 PM PT", "Knicks Team Profile", "Preview: " + lead.replace(
            "Hornets", "Warriors").strip()]
        self.assertEqual(check(game, item, page, title, lines, records), "\n".join(lines))
        self.assertIsNone(check(game, item, page, title.replace("7-3", "8-3"), lines, records))
        self.assertIsNone(check(game, item, page, title, [lines[0], "Tip Off: 4:30 PM PT", *lines[2:]], records))

    def test_commercial_passages_require_a_matching_byline_tip_and_basketball_only_text(self):
        url = previews.MADDUX + "celtics-knicks-42/"
        listing = "<p>Boston Celtics at New York Knicks<br>Time: 7 PM ET, Dec 17, 2024</p>"
        page = (f'<link rel="canonical" href="{url}"><body class="postid-42">'
                f'<span class="byline"><a href="{previews.MADDUX}author/writer/">Writer</a></span>'
                '<time class="entry-date published updated" datetime="2024-12-17T10:00:00-05:00">').encode()
        feed = previews.MADDUX + "wp-json/wp/v2/posts?include=42&per_page=20&_embed=author"
        post = dict(id=42, slug="celtics-knicks", link=url, title={"rendered": "Boston betting odds"},
                    date="2024-12-17T10:00:00", date_gmt="2024-12-17T15:00:00", modified="2024-12-17T10:00:00",
                    modified_gmt="2024-12-17T15:00:00", author=27, categories=[133], type="post", status="publish")
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            (Path(folder) / "bylines").mkdir()

            def parse(header=listing, source=page, extra="", **changes):
                body, review = self.scouting_passages(1, extra)
                raw = json.dumps([dict(post, content=dict(rendered=header + body, protected=False))]).encode()
                sha = previews.digest(source)
                (Path(folder) / "bylines" / (sha + ".gz")).write_bytes(gzip.compress(source))
                by = dict(url=url, resolved_url=url, sha256=sha, retrieved_at_utc=self.received.isoformat())
                meta = dict(url=feed, resolved_url=feed, bylines={"42": by}, reviews={url: dict(review, **changes)},
                            retrieved_at_utc=self.received.isoformat())
                return next(previews.wordpress_articles(raw, meta, self.fixtures, notes.records_before([self.game])), None)

            game, row = parse()
            self.assertEqual(game, self.game)
            self.assertNotIn("odds", row["title"])
            self.assertIsNone(parse(source=page.replace(b"byline", b"footer")))
            self.assertIsNone(parse(source=page.replace(b"10:00", b"10:01")))
            self.assertIsNone(parse(listing.replace("7 PM", "8 PM")))
            self.assertIsNone(parse(listing.replace("Dec 17", "Dec 18")))
            self.assertIsNone(parse(game_id="second"))
            self.assertIsNone(parse(text_sha256="0" * 64))
            for extra in ("Check the spread.", "My pick is New York.", "Boston is +120.", "They are 6-2 ATS.",
                          "I think it adds up to an easy Boston win.", "Take Boston and the over."):
                self.assertIsNone(parse(extra=extra))

    def test_gms_requires_dated_tip_and_revision_and_keeps_only_basketball(self):
        url = previews.GMS + "celtics-knicks-preview/"
        posted = "2024-12-17T14:00:00Z"
        headline = "Boston Celtics at New York Knicks Odds"
        item = {"@id": url + "#article", "@type": "Article", "datePublished": posted, "headline": headline,
                "mainEntityOfPage": {"@id": url}, "publisher": {"@id": previews.GMS + "#organization"},
                "author": {"name": "GMS Previews"}}
        web = {"@id": url, "@type": "WebPage", "url": url, "datePublished": posted}
        body, review = self.scouting_passages(1)
        page = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{posted}">'
                '<script type="application/ld+json">' + json.dumps({"@graph": [web, item]}) + '</script>'
                f'<meta name="author" content="GMS Previews"><h1>{headline}</h1>'
                '<time class="updated-date" datetime="2024-12-17T22:57:00Z"></time>'
                '<div class="entry-content rbct clearfix is-highlight-shares">'
                '<p>Celtics (0-0) visit Knicks (0-0) at 7 p.m. ET on Tuesday, December 17, 2024.</p>'
                + body + '<div class="entry-bottom"><p>Odds and picks</p>')
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)), \
                patch.object(previews, "ROOT", Path(folder)):
            xml = self.sitemap_receipt(url, previews.GMS + "post-sitemap5.xml", posted)
            meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(),
                        sitemap=xml, review=review, sha256=previews.digest(page.encode()))
            previews.store(page.encode(), meta)
            row, = previews.preview_rows([self.game], CONFIG)
            self.assertEqual(row["preview_kind"], "commercial_excerpt")
            self.assertEqual(row["available_utc"], stamp("2024-12-17T22:57:00Z"))
            self.assertNotRegex(row["text"] + row["title"], r"Odds|picks")
            for old, new in (("Tuesday,", "Wednesday,"), ("December 17", "December 18"), ("7 p.m.", "7:30 p.m."),
                             ("(0-0)", "(1-0)"), ("22:57", "23:01"), ("GMS Previews", "Other")):
                raw = page.replace(old, new).encode()
                self.assertIsNone(previews.gms_preview(raw, meta, self.fixtures, notes.records_before([self.game])))

    def test_market_headings_stop_the_extract_even_if_a_later_paragraph_has_no_odds(self):
        lines = ["Menu", "Mail", "Title", "Story Lines", "The teams meet tonight."]
        for label in ("Picks and Betting Predictions", "Betting Trends", "Who will win tonight?"):
            self.assertEqual(previews.column_paragraphs(lines + [label, "Expect a close game."], 2013), lines)
        page = [""] * 6 + ["Matchup", "Standings", "Market", "Comment", "Player Spotlight", "Stats"]
        self.assertEqual(previews.column_paragraphs(page, 2018)[6:], ["Matchup", "Standings", "", "", "", "Stats"])
        page = [""] * 6 + ["Teams", "Odds", "Total", "", "Lineups", "Trends", "Player Spotlight", "Starters"]
        self.assertEqual(previews.column_paragraphs(page, 2019)[6:], ["Teams", "", "", "", "Lineups", "", "", "Starters"])

    def test_doc_sports_checks_the_full_listing_and_latest_possible_revision(self):
        url = previews.DOCS + "free-picks/nba/boston-new-york.html"
        link = previews.DOCS + "sitemap-0002.xml"
        body, review = self.scouting_passages(5)
        listing = ("<p>Our betting odds</p><p>Location</p><p>Writer - 12/17/2024</p>"
                   "<p>Date: Tuesday, December 17, 2024</p><p>Knicks (0-0) host Celtics (0-0).</p>")
        schema = {"@type": "NewsArticle", "publisher": {"name": "Doc Sports"}, "mainEntityOfPage": url,
                  "author": {"@type": "Person", "name": "Writer"}, "datePublished": "2024-12-17T11:00CST",
                  "dateModified": "2024-12-17T16:59CST", "headline": "Boston Celtics vs New York Knicks Picks",
                  "description": "Game starts at 7:00 PM ET."}
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)), \
                patch.object(previews, "ROOT", Path(folder)):
            def save(revision="16:59", header=listing, **changes):
                xml = self.sitemap_receipt(url, link, f"2024-12-17T{revision}:12-06:00")
                head = json.dumps(dict(schema, **changes))
                raw = (f'<script type="application/ld+json">{head}</script>' + header + body).encode()
                meta = dict(url=url, resolved_url=url, sha256=previews.digest(raw), review=review,
                            retrieved_at_utc=self.received.isoformat(), sitemap=xml)
                return raw, meta

            previews.store(*save())
            row, = previews.preview_rows([self.game], CONFIG)
            self.assertEqual(row["preview_kind"], "commercial_excerpt")
            self.assertTrue(row["reviewed"])
            self.assertNotRegex(row["text"] + row["title"], r"Picks|betting")
            self.assertEqual(row["available_utc"], stamp("2024-12-17T22:59:59Z"))
            raw, meta = save(header=listing.replace("Knicks (0-0) host Celtics (0-0)",
                                                    "Knicks (9-6, 1st in division) host Celtics (10-5, 2nd)"))
            before = {("first", "home"): (9, 6), ("first", "away"): (10, 5)}
            self.assertIsNotNone(previews.docsports_article(raw, meta, self.fixtures, before))
            self.assertIsNone(previews.docsports_article(raw, meta, self.fixtures, dict.fromkeys(before, (9, 6))))
            for raw, meta in (save("16:58"), save("17:00", dateModified="2024-12-17T17:00CST"),
                              save(header=listing.replace("0-0", "1-0")), save(header=listing.replace("17,", "18,")),
                              save(description="Starts at 7:30 PM ET."), save(headline="Boston Celtics vs Miami Heat")):
                self.assertIsNone(previews.docsports_article(raw, meta, self.fixtures, notes.records_before([self.game])))

    def test_sacramento_preview_ends_before_the_listings_and_requires_a_matching_revision(self):
        fixture = dict(self.game, home_team="Sacramento Kings", home_abbr="SAC")
        lead = "The Sacramento Kings will host the Boston Celtics on Tuesday."
        url = previews.KINGS_HERALD + "str-archive/kings-vs-celtics/"
        item = dict(link=url, title={"rendered": "Kings vs. Celtics Preview: Back home"},
                    _embedded={"author": [{"name": "Str Archive"}]})
        revision = stamp("2024-12-17T18:00:00Z")
        review = dict(game_id="first", paragraphs=1, text_sha256=previews.digest(lead.encode()))
        body = f"<p>{lead}</p><p>How to Watch/Listen: TV</p><p>Spread: Kings -3</p>"

        def parse(text=body, listing=revision):
            post = dict(item, content={"rendered": text})
            with patch.object(previews, "sitemap_revision", return_value=listing):
                return previews.reviewed_feed_text(fixture, post, {"reviews": {url: review}}, {},
                                                   revision, previews.KINGS_HERALD)

        self.assertEqual(parse(), lead)
        self.assertIsNone(parse(listing=self.received))
        self.assertIsNone(parse(body.replace("Listen", "Bet")))
        self.assertIsNone(parse(body.replace("Tuesday", "Friday")))
        self.assertIsNone(parse(body.replace("Boston", "New York")))

    def test_manila_edition_needs_both_standings_and_the_converted_tip(self):
        url = previews.BALLERS + "nba-previews/knicks-vs-celtics/"
        title = "Game Preview: New York Knicks vs. Boston Celtics – December 18, 2024"
        lead = ("<p>Catch this game live on Wednesday, December 18, at 8 AM, Manila time.</p>"
                "<p>HOME TEAM: New York Knicks (9-6, 6-3 at home)</p>"
                "<p>ROAD TEAM: Boston Celtics (10-5, 4-3 on the road)</p>")
        before = {("first", "away"): (10, 5), ("first", "home"): (9, 6)}
        meta = {"reviews": {url: {"game_id": "first"}}}

        def parse(text=lead, heading=title):
            item = dict(link=url, title={"rendered": heading}, content={"rendered": text})
            with patch.object(previews, "sitemap_revision", return_value=self.cutoff), \
                    patch.object(previews, "commercial_excerpt", return_value="checked passage"):
                return previews.reviewed_feed_text(self.game, item, meta, before, self.cutoff, previews.BALLERS)

        self.assertEqual(parse(), "checked passage")
        for change in ("8 AM", "10-5", "9-6", "Wednesday", "HOME TEAM"):
            self.assertIsNone(parse(lead.replace(change, "wrong")))
        self.assertIsNone(parse(heading=title.replace("18", "17")))

    def test_pacific_columns_bind_each_post_to_its_local_clock_author_and_matchup(self):
        game_day = date(2024, 12, 17)
        fixture = dict(self.game, home_abbr="LAL", home_team="Los Angeles Lakers")
        fixtures = {game_day: [(self.cutoff, fixture)]}
        before = {("first", "away"): (10, 5), ("first", "home"): (9, 6)}
        url = "https://www.forumblueandgold.com/wp-json/wp/v2/posts?include=25&per_page=20&_embed=author"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        body = ("<p>Records: Lakers 9-6, Celtics 10-5</p>"
                "<p>The Lakers will host Boston tonight and need to defend the paint.</p>"
                "<p>Where you can watch: 4:00pm start time.</p>")
        item = dict(id=25, date="2024-12-17T09:00:00", date_gmt="2024-12-17T17:00:00",
                    modified="2024-12-17T09:10:00", modified_gmt="2024-12-17T17:10:00",
                    status="publish", type="post", slug="preview-celtics", author=7,
                    link="https://www.forumblueandgold.com/2024/12/17/preview-celtics/",
                    title={"rendered": "Preview and Chat: The Celtics"},
                    _embedded={"author": [{"id": 7, "name": "Writer"}]})

        def parse(text=body, **changes):
            post = dict(item, content=dict(rendered=text, protected=False)) | changes
            return list(previews.wordpress_articles(json.dumps([post]).encode(), meta, fixtures, before))

        [(match, row)] = parse()
        self.assertEqual(match, fixture)
        self.assertEqual(row["available_utc"], stamp("2024-12-17T17:10:00Z"))
        self.assertIn("Lakers 9-6, Celtics 10-5", row["text"])
        self.assertNotIn("Where you can watch", row["text"])
        self.assertFalse(parse(body + '<div style="position:absolute;left:-4000px">promotion</div>'))
        self.assertFalse(parse(body.replace("4:00pm", "4:30pm")))
        self.assertFalse(parse(body.replace("9-6", "8-7")))
        self.assertFalse(parse(modified_gmt="2024-12-17T18:10:00"))
        self.assertFalse(parse(modified="2024-12-17T15:00:01", modified_gmt="2024-12-17T23:00:01"))
        self.assertFalse(parse(author=8))
        self.assertFalse(parse(link=item["link"].replace("12/17", "12/16")))
        self.assertFalse(parse(title={"rendered": "Preview and Chat: The Knicks"}))
        with self.assertRaises(ValueError):
            parse(id=26)

        base = "https://www.warriorsworld.net/"
        url = base + "wp-json/wp/v2/posts?include=25&per_page=20&_embed=author"
        fixture.update(home_abbr="GSW", home_team="Golden State Warriors")
        item.update(link=base + "preview-celtics/", _embedded={})
        page = (f'<link rel="canonical" href="{item["link"]}"><body class="postid-25">'
                f'<div class="cb-author cb-byline-element"><i class="icon"></i> '
                f'<a href="{base}author/writer/">Writer</a></div>').encode()
        checksum = hashlib.sha256(page).hexdigest()
        meta.update(url=url, resolved_url=url, bylines={})
        body = body.replace("Lakers", "Warriors") + "<p>Prediction: Warriors 110 Boston 105</p>"
        self.assertFalse(parse(body))
        with tempfile.TemporaryDirectory() as directory, patch.object(previews, "RAW", Path(directory)):
            source = Path(directory) / "bylines" / (checksum + ".gz")
            source.parent.mkdir()
            source.write_bytes(gzip.compress(page))
            meta["bylines"]["25"] = dict(sha256=checksum, url=item["link"], resolved_url=item["link"],
                                         retrieved_at_utc=self.received.isoformat())
            self.assertNotIn("Prediction", parse(body)[0][1]["text"])
            source.write_bytes(gzip.compress(b"unrelated"))
            with self.assertRaises(ValueError):
                parse(body)

    def test_radio_tables_bind_the_visible_matchup_and_precise_revision(self):
        url = previews.IHEART + "2024-12-17-knicks-vs-celtics-injury-report-december-17/"
        posted = int(stamp("2024-12-17T08:00:00Z").timestamp() * 1000)
        changed = int(self.cutoff.timestamp() * 1000)
        item = {"@type": "NewsArticle", "mainEntityOfPage": {"@id": url}, "publisher": {"name": "iHeart Sports"},
                "headline": "Knicks vs. Celtics Injury Report – December 17", "datePublished": "2024-12-17T08:00:00Z",
                "dateModified": "2024-12-17T23:00:00Z"}
        header = (f'<link rel="canonical" type="" title="" href="{url}"><time class="card-date" dateTime="{posted}">'
                  f'<script>["script-newsarticle",{json.dumps({"value": item})}]</script>'
                  f'<script>{{"pub_start":{posted},"pub_until":9999999999999,"pub_changed":{changed}}}</script>'
                  '<article class="content-detail-container"><p>The New York Knicks (12-3) host Boston Celtics (11-4).</p>'
                  '<li><strong>When:</strong> Tuesday, December 17, 2024 at 7 p.m. ET</li>')
        table = ('<table class="table"><tr>' + ''.join(f"<th>{k}</th>" for k in "Name PTS REB ASST STL BLK 3PM".split())
                 + '</tr>' + ''.join(f"<tr><th>Player {name}</th>" + "<td>1.5</td>" * 6 + "</tr>"
                                      for name in "ABCDE") + '</table>')
        body = ''.join(f"<h3>{t}' Top Players (Last 20 Games)</h3>{table}" for t in ("Knicks", "Celtics"))
        page = header + body + '<p>Tomorrow’s game and betting odds</p></article>'
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        before = {("first", "home"): (12, 3), ("first", "away"): (11, 4),
                  ("second", "home"): (11, 5), ("second", "away"): (13, 3)}

        def parse(source):
            return previews.radio_story(source.encode(), meta, self.fixtures, before)

        game, row = parse(page)
        self.assertEqual(game, self.game)
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertEqual(row["text"].count("20 team games"), 2)
        self.assertEqual(row["text"].count("Player "), 10)
        self.assertNotIn("odds", row["text"])
        for old, new in ((str(changed), str(changed + 1)), ("11-4", "11-3"), ("Tuesday", "Monday"),
                         ("7 p.m.", "7:30 p.m."), ("Player B", "Player A"), ("3PM", "FTM"),
                         ("Celtics' Top", "Knicks' Top"), ("1.5", "nan"), ("20 Games", "10 Games")):
            with self.subTest(old=old):
                self.assertIsNone(parse(page.replace(old, new, 1)))

    def test_radio_team_comparisons_exclude_ranks_and_opposing_shooting_rates(self):
        fields = [("", "Stat", "Rank"), ("Field Goal %", "45%", "22"), ("Opp. Field Goal %", "48%", "9")]
        fields.extend((f"{prefix}{field} Per Game", "15.1", "25") for field in ("Rebounds", "Turnovers")
                      for prefix in ("", "Opp. "))
        rows = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in fields)
        body = "".join(f'<h3>{name}\' 2024-25 Stats</h3><table class="table">{rows}</table>'
                       for name in ("Celtics", "Knicks"))
        text = previews.radio_tables(body, self.game)
        self.assertEqual(text.count("15.1"), 8)
        self.assertNotRegex(text, "48%|Rank|22")
        self.assertIsNone(previews.radio_tables(body.replace("2024-25", "2025-26"), self.game))
        self.assertIsNone(previews.radio_tables(body.replace("Rebounds", "Steals"), self.game))

    def test_static_stats_require_matching_records_tip_and_sitemap_and_exclude_widgets(self):
        url = previews.FUBO + "nba/knicks-celtics/"
        published = "2024-12-17T13:15:00Z"
        base = dict(datePublished=published)
        item = dict(base, headline="Boston Celtics at New York Knicks", articleSection=["NBA"],
                    publisher={"@id": previews.FUBO + "#organization"}, author={"name": "Fubo Sports Desk"},
                    mainEntityOfPage={"@id": url}, **{"@id": url + "#article", "@type": "NewsArticle"})
        web = dict(base, url=url, **{"@id": url, "@type": "WebPage"})
        header = (f'<link rel="canonical" href="{url}"><meta property="article:published_time" content="{published}">'
                  '<script type="application/ld+json">' + json.dumps({"@graph": [web, item]}) + '</script>'
                  '<div class="entry-content single-post__content"><p>AI introduction</p>'
                  '<strong>Game Date:</strong> December 17, 2024<br><strong>Game Time:</strong> 07:00 PM ET<br>')
        stats = "<br>".join(f"<strong>{k} Leader:</strong> Player, 7.5 {k[0]}PG"
                            for k in ("Points", "Rebounds", "Assists", "Steals", "Blocks"))
        body = "".join(f"<h4>{team} ({record}, #1 in division)</h4><p>{stats}</p>"
                       for team, record in (("Boston Celtics", "12-3"), ("New York Knicks", "11-4")))
        raw = (header + body + "<div>Live results</div></article>").encode()
        before = {("first", "away"): (12, 3), ("first", "home"): (11, 4)}
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            def parse(response, revision=published):
                source = self.sitemap_receipt(url, previews.FUBO + "post-sitemap4.xml", revision)
                meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), sitemap=source)
                return previews.statistical_story(response, meta, self.fixtures, before)

            game, row = parse(raw)
            self.assertEqual(game, self.game)
            self.assertEqual(row["text"].count("Leader:"), 10)
            self.assertNotIn("AI introduction", row["text"])
            self.assertNotIn("Live results", row["text"])
            for a, b in [(b"12-3", b"12-4"), (b"07:00", b"08:00"), (b"Boston Celtics (", b"Bobcats ("),
                         (b"December 17", b"December 18"), (b"PPG", b"PPG betting")]:
                self.assertIsNone(parse(raw.replace(a, b)))
            self.assertIsNone(parse(raw, "2024-12-17T23:01:00Z"))

    def test_wire_chooses_the_first_game_and_never_moves_a_late_edit_to_the_rematch(self):
        first, row = previews.wire_game(self.item, self.received, self.fixtures)
        self.assertEqual(first, self.game)
        self.assertEqual(row["available_utc"], stamp("2024-12-17T16:00:00Z"))
        self.assertEqual(row["text"], self.lead)
        edited = dict(self.item, modified_gmt="2024-12-17T23:00:01")
        self.assertIsNone(previews.wire_game(edited, self.received, self.fixtures))
        self.assertIsNone(previews.wire_game(self.item, stamp("2024-12-17T15:00:00Z"), self.fixtures))

    def test_misclassified_preview_needs_review_bound_to_lead_and_game(self):
        item = dict(self.item, class_list=["news_cat-nba", "news_cat-recap"])
        self.assertIsNone(previews.wire_game(item, self.received, self.fixtures))
        review = {"game_id": "first", "passage": self.lead}
        self.assertEqual(previews.wire_game(item, self.received, self.fixtures, review)[0], self.game)
        for bad in (dict(review, game_id="second"), dict(review, passage=self.lead.replace("host", "visit"))):
            with self.assertRaises(ValueError):
                previews.wire_game(item, self.received, self.fixtures, bad)

    def test_matchup_replay_requires_an_eligible_copy_and_screens_result_when_final_arrives(self):
        text = self.lead + " " + "The teams will look for open shots. " * 38
        item = dict(self.item, content={"rendered": text, "protected": False})
        scheduled = {k: v for k, v in self.game.items() if not k.endswith("_score")}
        with tempfile.TemporaryDirectory(dir=previews.ROOT) as tmp, patch.object(previews, "RAW", Path(tmp)):
            def save(post, received):
                raw = json.dumps([post]).encode()
                previews.store(raw, {"sha256": previews.digest(raw), "url": previews.FEED + "page=1",
                                     "retrieved_at_utc": received})

            save(item, "2024-12-17T23:00:01Z")
            self.assertFalse(previews.preview_rows([scheduled], CONFIG))
            self.assertEqual(len(previews.preview_rows([self.game], CONFIG)), 1)
            result = dict(item, content={"rendered": text + " The Knicks 110-100 win over the Celtics.", "protected": False})
            save(result, "2024-12-17T22:59:00Z")
            self.assertEqual(len(previews.preview_rows([scheduled], CONFIG)), 1)
            rows = previews.preview_rows([self.game], CONFIG)
            self.assertEqual(len(rows), 1)
            self.assertNotIn("110-100", rows[0]["text"])
            self.assertNotIn("home_score", rows[0])
            next(Path(tmp).glob("*.gz")).write_bytes(gzip.compress(b"[]"))
            with self.assertRaisesRegex(ValueError, "Corrupt preview"):
                previews.preview_rows([self.game], CONFIG)

    def test_upcoming_keeps_accepted_snapshots_until_schedule_changes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "INDEX", Path(tmp) / "index.parquet"), \
                patch.object(previews, "datetime") as clock, patch.object(previews, "fetch") as get:
            clock.now.return_value = stamp("2024-12-17T18:00:00Z")
            previews.write_table(previews.INDEX, [dict(game_id="first", publisher="NBA.com", evidence="captured",
                                                       cutoff_utc=notes.cutoff_of(self.game, CONFIG))])
            previews.capture_upcoming([self.game], CONFIG)
            get.assert_not_called()
            markup = b'<script id="__NEXT_DATA__">{"props":{"pageProps":{"selectedDate":"2024-12-17"}}}</script>'
            get.return_value = (markup, {})
            previews.capture_upcoming([dict(self.game, scheduled_start_utc="2024-12-18T01:00:00Z")], CONFIG)
            get.assert_called_once_with(previews.NBA + "/games?date=2024-12-17")

    def test_unavailable_preview_does_not_block_the_rest_of_the_slate(self):
        def page(**props):
            data = json.dumps({"props": {"pageProps": props}})
            return f'<script id="__NEXT_DATA__">{data}</script>'.encode()

        slate = (page(selectedDate="2024-12-17") + b'<a href="/game/bos-vs-nyk-0022400001"></a>'
                 b'<a href="/game/cle-vs-phi-0022400002"></a>')
        other = game("other", "2024-12-18T01:00:00Z", "PHI", "CLE", date="2024-12-17")
        good = page(story={"storyType": "preview"}), {"retrieved_at_utc": "2024-12-17T18:00:00Z"}
        bad = previews.HTTPError("url", 502, "Bad Gateway", {}, BytesIO())
        with patch.object(previews, "INDEX", Path("/missing")), patch.object(previews, "datetime") as clock, \
                patch.object(previews.time, "sleep"), patch.object(previews, "store") as save, \
                patch.object(previews, "fetch", side_effect=[(slate, {}), bad, bad, good]) as get, \
                patch.object(previews.sys, "stderr") as log:
            clock.now.return_value = stamp("2024-12-17T18:00:00Z")
            previews.capture_upcoming([self.game, other], CONFIG)
            self.assertEqual(get.call_count, 4)
            self.assertEqual(get.call_args_list[1], get.call_args_list[2])
            self.assertIn("502", str(log.write.call_args_list))
            save.assert_called_once_with(*good)
        with patch.object(previews, "fetch", side_effect=previews.HTTPError("url", 429, "Limited", {}, BytesIO())):
            with self.assertRaises(previews.HTTPError):
                previews.fetch_upcoming("url")

    def test_near_identical_previews_cannot_manufacture_two_team_reports(self):
        body = " ".join(f"word{i}" for i in range(200))
        first = dict(publisher="BOS", kind="matchup_preview", text=body, byline="Staff")
        second = dict(first, publisher="CLE", text="Game Preview\n" + body.upper() + "\nCavaliers")
        shared = "Syndicated preview"
        self.assertEqual(pregame.preview_credits([first, second]), [shared, shared])
        self.assertEqual(pregame.preview_credits([first], second["text"]), [shared])
        self.assertEqual(pregame.preview_credits([first, dict(second, kind="notes_section")]), [None, None])
        different = body.replace("word", "other") + " " + " ".join(body.split()[:90])
        self.assertEqual(pregame.preview_credits([first, dict(second, text=different)]), [None, None])
        self.assertEqual(pregame.preview_credits([first, dict(second, byline="AP")]), [shared, "Associated Press"])
        spurs = dict(first, publisher="SAS", title="Spurs at Kings Preview 11/15/14")
        self.assertEqual(pregame.preview_credits([spurs]), [shared])
        self.assertEqual(pregame.preview_credits([dict(spurs, kind="game_notes")]), [None])

    def test_wire_copy_on_a_team_site_is_available_only_as_a_neutral_preview(self):
        with tempfile.TemporaryDirectory(dir=previews.ROOT) as tmp, patch.object(previews, "RAW", Path(tmp)), \
                patch.object(pregame, "HISTORICAL", Path(tmp)), patch.object(pregame, "DIRECTORY", Path(tmp) / "other"):
            body = b"saved page"
            Path(tmp, "story.gz").write_bytes(gzip.compress(body))
            item = dict(game_id="first", publisher="BOS", kind="matchup_preview",
                        url="https://www.nba.com/celtics/news/preview", title="Celtics at Knicks",
                        path="story.gz", sha256=previews.digest(body), text="Provided by Field Level Media\n" + self.lead,
                        published_utc="2024-12-17T15:00Z", modified_utc="2024-12-17T15:01Z",
                        retrieved_at_utc=self.received.isoformat(), cutoff_utc=self.cutoff.isoformat())
            Path(tmp, "articles.jsonl").write_text(json.dumps(item) + "\n")
            self.assertEqual(list(pregame.articles()), [])
            rows = previews.preview_rows([self.game], CONFIG, pregame.articles(syndicated=True))
            self.assertEqual([r["publisher"] for r in rows], ["Field Level Media"])
            self.assertEqual(rows[0]["text"], item["text"])
            self.assertIsNone(articles.wire_credit(dict(item, text="According to STATS LLC, the Knicks average 112.")))
            self.assertIsNone(articles.wire_credit(dict(item, text="According to STATS/TSX, the Knicks average 112.")))
            story = "The Knicks host the Celtics tonight. " * 10
            self.assertEqual(articles.wire_credit(dict(item, text=story + "\nby\xa0The Associated Press")),
                             "Associated Press")
            self.assertIsNone(articles.wire_credit(dict(item, text=story + "As reported by The Associated Press.")))
            for credit in ("STATS/TSX -- The Knicks host Boston.", "STAT/TSX -- The Knicks host Boston.",
                           "Game preview. Copyright 2018 by STATS/TSX."):
                self.assertEqual(articles.wire_credit(dict(item, text=credit)), "STATS / The Sports Xchange")
            self.assertIsNone(articles.wire_credit(dict(item, kind="notes_section")))
            self.assertEqual(articles.wire_credit(dict(item, text="Copyright 2013 by STATS LLC and Associated Press.")),
                             "STATS / Associated Press")

    def local_page(self, *, slug="dailyknicks", headline="Game Preview: Celtics at Knicks",
                   modified="2024-12-17T18:10:00Z", day="2024/12/17"):
        url = f"https://{slug}.com/{day}/preview-celtics-knicks/"
        item = {"@type": "NewsArticle", "headline": headline, "mainEntityOfPage": {"@id": url},
                "publisher": {"name": slug}, "author": {"name": "Reporter"},
                "datePublished": "2024-12-17T16:00:00Z", "dateModified": modified}
        raw = f'''<link rel="canonical" href="{url}">
        <script type="application/ld+json">{json.dumps(item)}</script>
        <meta property="article:published_time" content="{item['datePublished']}">
        <meta property="article:modified_time" content="{modified}">
        <article><div id="article-body">
        <h2 id="inline-text-0">{self.lead}</h2>
        <p id="inline-text-1">{'Both teams will rely on scoring in the paint. ' * 30}</p>
        <ul id="inline-text-2"><li>Related story from another season</li></ul>
        <blockquote><p id="inline-text-3">A recent embedded quote from a different game.</p></blockquote>
        <p id="inline-text-4">Follow us on social media to get the latest news.</p>
        <p id="inline-text-5">These are the latest odds for the game.</p>
        <p id="inline-text-6">December 1, 2023; Boston, MA, USA; Players warm up before tipoff.</p>
        <p id="inline-text-7">Vegas has the Knicks as four point favorites here.</p>
        <p id="inline-text-9">Radio broadcast tonight from the Garden. Money Line: New York -140 Boston +130.</p>
        <p id="inline-text-10">Game time is seven this evening. Line: Knicks by 8.5</p>
        <p id="inline-text-11">The Knicks are -2.5 favourites to win tonight.</p>
        <p id="inline-text-12">I would take Boston with the points and the under here.</p>
        </div></article><p id="inline-text-8">The Knicks won the game by ten points.</p>'''.encode()
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), sha256=previews.digest(raw))
        return raw, meta

    def test_independent_preview_requires_the_market_and_two_consistent_dates(self):
        raw, meta = self.local_page()
        fixture, row = previews.local_story(raw, meta, self.fixtures)
        self.assertEqual(fixture, self.game)
        self.assertEqual(row["text"], self.lead + "\n" + ("Both teams will rely on scoring in the paint. " * 30).strip())
        self.assertIsNone(previews.local_story(raw.replace(b'content="2024', b'content="2025'), meta, self.fixtures))
        for title in ("Knicks host Celtics", "Knicks vs. Celtics pre-game report", "Celtics at Knicks: Game Outlook"):
            self.assertEqual(previews.local_story(*self.local_page(headline=title), self.fixtures)[0], self.game)
        for changes in ({"modified": "2024-12-17T23:00:01Z"}, {"slug": "soaringdownsouth"}, {"slug": "unknown"},
                        {"day": "2024/12/18"}, {"headline": "Preview: Bucks at Knicks"},
                        {"headline": "Knicks handle business against Celtics"},
                        {"headline": "Knicks host Celtics and look to cover the spread"},
                        {"headline": "Preview: Celtics at Knicks, picks and odds"}):
            with self.subTest(changes=changes):
                self.assertIsNone(previews.local_story(*self.local_page(**changes), self.fixtures))

    def test_reviewed_continuation_pages_must_match_the_article_and_edition(self):
        raw, meta = self.local_page()
        url = meta["url"] + "2/"
        raw += json.dumps([url]).encode()
        continuation = "Defense and rebounding will decide the final possession."
        second = raw.split(b'<h2 id=')[0] + f'<p id="inline-text-1">{continuation}</p></article>'.encode()
        original = previews.local_story(raw, meta, self.fixtures)[1]["text"]
        text = original + "\n" + continuation
        review = dict(game_id="first", passage=self.lead, text_sha256=previews.digest(text.encode()))
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            (Path(tmp) / "pages").mkdir()

            def parse(content=second, link=url, receipt=review):
                checksum = previews.digest(content)
                (Path(tmp) / "pages" / (checksum + ".gz")).write_bytes(gzip.compress(content))
                page = dict(url=link, resolved_url=link, retrieved_at_utc=self.received.isoformat(), sha256=checksum)
                saved = dict(meta, sha256=previews.digest(raw), pages=[page], review=receipt)
                return previews.local_story(raw, saved, self.fixtures)

            self.assertEqual(parse()[1]["text"], text)
            self.assertIsNone(parse(receipt=None))
            with self.assertRaisesRegex(ValueError, "page sequence"):
                parse(link=meta["url"] + "3/")
            for change in ((b"18:10:00", b"18:11:00"), (b"Reporter", b"Someone"), (b"canonical", b"other")):
                with self.assertRaisesRegex(ValueError, "article or revision"):
                    parse(second.replace(*change))
            with self.assertRaisesRegex(ValueError, "column text changed"):
                parse(second.replace(b"Defense", b"Turnovers"))

    def test_short_scouting_column_requires_a_matching_game_card(self):
        text = ("The Celtics will visit the Knicks on Tuesday. " + "Scoring in the paint matters. " * 35
                + "\nWho : Boston Celtics @ New York Knicks\nWhen : 6:00 PM CST")
        row = dict(text=text, url="https://bealestreetbears.com/preview/")
        self.assertTrue(previews.substantial_preview(self.game, row))
        for old, new in (("6:00", "6:30"), ("Tuesday", "Monday"), ("@ New York Knicks", "@ Indiana Pacers"),
                         ("Scoring", "Finishing"), ("Who :", "TV :")):
            self.assertFalse(previews.substantial_preview(self.game, dict(row, text=text.replace(old, new))))

    def test_editorial_score_picks_are_distinct_from_prior_results(self):
        past = "Last week Toronto won 101-97. They need more rebounds tonight."
        for ending in (" Golden State 109-Toronto 99.", " In a close one, we call Toronto 98-Miami 95.",
                       "\nSpurs win a close game, 104-98.",
                       " I expect the Lakers to win by a score of 96-92.",
                       " In this matchup I predict the Bulls winning by five points."):
            self.assertEqual(previews.remove_score_picks(past + ending), past)
        self.assertEqual(previews.remove_score_picks("They were routed 142-94."), "They were routed 142-94.")
        self.assertEqual(previews.remove_score_picks(past + " Raptors 114, Kings 98.\nTV: TSN"), past + "\nTV: TSN")
        meeting = "Previous Meeting: January 26, 2014. Suns 99, Cavaliers 90."
        self.assertEqual(previews.remove_score_picks(meeting), meeting)

    def test_imported_column_must_clear_cutoff_under_the_local_clock_too(self):
        home = dict(self.game, home_abbr="HOU", home_team="Houston Rockets")
        fixtures = {date(2024, 12, 17): [(self.cutoff, home)]}

        def parse(t):
            raw, meta = self.local_page(slug="spacecityscoop", headline="Preview: Celtics at Rockets",
                                        modified=f"2024-12-17T{t}Z")
            return previews.local_story(raw.replace(b"New York Knicks", b"Houston Rockets"), meta, fixtures)

        _, row = parse("17:00:00")
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertEqual(row["published_utc"], stamp("2024-12-17T16:00:00Z"))
        self.assertIsNone(parse("17:00:01"))

    def test_previous_day_column_requires_pinned_text_revision_and_fixture_evidence(self):
        raw, meta = self.local_page(day="2024/12/16")
        raw = raw.replace(b"2024-12-17", b"2024-12-16").replace(b"<h2 ", b"<p ").replace(b"</h2>", b"</p>")
        fixtures = {date(2024, 12, 16): [(self.cutoff, self.game)]}
        link = "https://dailyknicks.com/articles-sitemap.xml?quarter_year=q4y2024"
        revision = "2024-12-16T18:10:00Z"
        detail = ("Both teams will rely on scoring in the paint. " * 30).strip()

        def parse(when, modified=revision, pin=True, tip=None, single=False):
            quote = self.lead.replace("on Tuesday night", when)
            page = raw.replace(self.lead.encode(), quote.encode())
            if single:
                page = page.replace(b"Celtics at Knicks", b"Knicks prepare for home opener")
            body = detail
            if tip:
                body += " Date/Time: Tuesday, Dec. 17 @ " + tip
                page = page.replace(b"Game Preview", b"Injury report").replace(detail.encode(), body.encode())
            review = dict(game_id="first", passage=quote, next_day=True)
            if pin:
                review["text_sha256"] = previews.digest((quote + "\n" + body).encode())
            item = dict(meta, review=review)
            if modified:
                item["sitemap"] = self.sitemap_receipt(meta["url"], link, modified)
            return previews.local_story(page, item, fixtures)

        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            self.assertIsNone(previews.local_story(raw, meta, fixtures))
            for when in ("tomorrow", "on Tuesday night", "on December 17", "on Dec. 17"):
                self.assertEqual(parse(when)[0], self.game)
            for when in ("tonight", "soon", "on Wednesday night", "on December 18", "on Dec. 18",
                         "tomorrow, December 20"):
                self.assertIsNone(parse(when))
            self.assertIsNone(parse("tomorrow", pin=False))
            self.assertIsNone(parse("tomorrow", None))
            self.assertIsNone(parse("tomorrow", "2024-12-16T18:11:00Z"))
            self.assertEqual(parse("tomorrow", single=True)[0], self.game)
            self.assertIsNone(parse("tonight", single=True))
            self.assertIsNone(parse("tomorrow", None, single=True))
            self.assertEqual(parse("tomorrow", tip="7 PM ET")[0], self.game)
            self.assertIsNone(parse("tomorrow", tip="7 PM CT"))

    def test_reviewed_personnel_column_binds_the_full_text_and_matchup(self):
        raw, meta = self.local_page()
        opening = ("Several players from the bench are questionable after a knee injury. " * 19).strip()
        passage = self.lead + " The starting guard and the rookie will be a key part of the rotation."
        raw = raw.replace(self.lead.encode(), opening.encode()).replace(
            ("Both teams will rely on scoring in the paint. " * 30).encode(), passage.encode())
        self.assertIsNone(previews.local_story(raw, meta, self.fixtures))
        review = dict(game_id="first", passage=self.lead, text_sha256=previews.digest((opening + "\n" + passage).encode()))
        saved = dict(meta, review=review)
        self.assertEqual(previews.local_story(raw, saved, self.fixtures)[0], self.game)
        trimmed = dict(meta, review=dict(review, omit=[0], text_sha256=previews.digest(passage.encode())))
        self.assertEqual(previews.local_story(raw, trimmed, self.fixtures)[1]["text"], passage)
        with self.assertRaisesRegex(ValueError, "Unknown paragraph"):
            previews.local_story(raw, dict(meta, review=dict(review, omit=[2])), self.fixtures)
        with self.assertRaisesRegex(ValueError, "column text changed"):
            previews.local_story(raw.replace(b"knee", b"foot"), saved, self.fixtures)

    def test_single_club_title_requires_one_dated_matchup_sentence_and_sitemap(self):
        raw, meta = self.local_page(headline="Knicks prepare for home opener")
        text = self.lead + "\n" + ("Both teams will rely on scoring in the paint. " * 30).strip()
        review = dict(game_id="first", passage=self.lead, text_sha256=previews.digest(text.encode()))
        meta["review"] = review
        self.assertIsNone(previews.local_story(raw, meta, self.fixtures))
        link = "https://dailyknicks.com/articles-sitemap.xml?quarter_year=q4y2024"
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            meta["sitemap"] = self.sitemap_receipt(meta["url"], link, "2024-12-17T18:10:00Z")
            self.assertEqual(previews.local_story(raw, meta, self.fixtures)[0], self.game)
            for lead in ("The New York Knicks will host the Boston Celtics very soon.",
                         "The New York Knicks are waiting. The Boston Celtics will play tonight."):
                changed = raw.replace(self.lead.encode(), lead.encode())
                pin = dict(review, passage=lead, text_sha256=previews.digest(text.replace(self.lead, lead).encode()))
                self.assertIsNone(previews.local_story(changed, dict(meta, review=pin), self.fixtures))
            meta["sitemap"] = self.sitemap_receipt(meta["url"], link, "2024-12-17T18:11:00Z")
            self.assertIsNone(previews.local_story(raw, meta, self.fixtures))

    def test_unlabeled_column_requires_a_reviewed_fixture_in_a_dated_article(self):
        title = "Knicks vs. Celtics: The battle in the paint"
        raw, meta = self.local_page(headline=title)
        quote = "The New York Knicks will host the Boston Celtics at the Garden."
        raw = raw.replace(self.lead.encode(), quote.encode())
        self.assertIsNone(previews.local_story(raw, meta, self.fixtures))
        review = dict(game_id="first", passage=quote)
        saved = dict(meta, review=review)
        self.assertEqual(previews.local_story(raw, saved, self.fixtures)[0], self.game)
        self.assertIsNone(previews.local_story(raw.replace(b" vs. Celtics", b" vs. Bulls"), saved, self.fixtures))
        self.assertIsNone(previews.local_story(raw.replace(b"paint", b"paint on Dec. 18"), saved, self.fixtures))
        self.assertIsNone(previews.local_story(raw.replace(b"2024-12-17T16:", b"2024-12-17T23:"), saved, self.fixtures))
        url = meta["url"].replace("2024/12/17/", "")
        self.assertIsNone(previews.local_story(raw.replace(meta["url"].encode(), url.encode()),
                                               dict(saved, url=url, resolved_url=url), self.fixtures))
        for bad in (dict(review, game_id="other"), dict(review, passage=quote.replace("host", "meet")),
                    dict(review, passage="Both teams will rely on scoring in the paint.")):
            with self.assertRaisesRegex(ValueError, "review disagrees"):
                previews.local_story(raw, dict(meta, review=bad), self.fixtures)

    def test_doubleheader_keeps_only_the_verified_game_and_five_positions(self):
        raw, meta = self.local_page(slug="hoopshabit", headline="NBA Doubleheader Preview")
        lead = "Tonight the Boston Celtics face the New York Knicks before the late game."
        section = ["Boston vs. New York: Boston is 17-9 overall and will need more scoring in the paint."]
        section.extend(f"{p}: The Celtics have an advantage in rebounding and assists tonight."
                       for p in ("PG", "SG", "SF", "PF", "C"))
        lines = [lead, *section, "The Benches: Prediction for tonight.", "Coverage of the second matchup."]
        body = "".join(f'<p id="inline-text-{i}">{s}</p>' for i, s in enumerate(lines))
        raw = raw.partition(b'<h2 id=')[0] + body.encode() + b"</div></article>"
        text = "\n".join(section)
        review = dict(game_id="first", paragraphs=6, text_sha256=previews.digest(text.encode()))
        before = {("first", "away"): (17, 9)}
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            link = "https://hoopshabit.com/articles-sitemap.xml?quarter_year=q4y2024"
            receipt = self.sitemap_receipt(meta["url"], link, "2024-12-17T18:10:00Z")
            saved = dict(meta, review=review, sitemap=receipt)
            self.assertEqual(previews.local_story(raw, saved, self.fixtures, before)[1]["text"], text)
            self.assertIsNone(previews.local_story(raw, dict(meta, review=review), self.fixtures, before))
            self.assertIsNone(previews.local_story(raw, saved, self.fixtures, {("first", "away"): (18, 9)}))
            self.assertIsNone(previews.local_story(raw.replace(b"Benches:", b"Final:"), saved, self.fixtures, before))

    def test_reviewed_excerpt_requires_the_quarterly_revision_and_exact_last_paragraph(self):
        raw, meta = self.local_page(headline="Knicks vs. Celtics: The battle in the paint")
        url = meta["url"].replace("2024/12/17/", "")
        raw = raw.replace(meta["url"].encode(), url.encode()).replace(
            b"</div></article>", b'<p id="inline-text-9">The next game will be against a different opponent.</p>'
            b"</div></article>")
        review = dict(game_id="first", passage=self.lead, through_paragraph=1)
        meta.update(url=url, resolved_url=url, review=review)
        self.assertIsNone(previews.local_story(raw, meta, self.fixtures))
        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            path = Path(folder) / "sitemaps"
            link = "https://dailyknicks.com/articles-sitemap.xml?quarter_year=q4y2024"

            def listing(revision):
                return dict(meta, sitemap=self.sitemap_receipt(url, link, revision))

            revision = "2024-12-17T18:15:00Z"
            saved = listing(revision)
            game, row = previews.local_story(raw, saved, self.fixtures)
            self.assertEqual(game, self.game)
            self.assertEqual(row["available_utc"], stamp(revision))
            self.assertNotIn("different opponent", row["text"])
            with patch.object(previews, "ROOT", Path(folder)):
                previews.store(raw, dict(saved, sha256=previews.digest(raw)))
                selected, = previews.preview_rows([self.game], CONFIG)
                self.assertTrue(selected["reviewed"])
                self.assertEqual(selected["text"], row["text"])
            for bad in ("2024-12-17T23:00:01Z", "2024-12-16T18:15:00Z"):
                self.assertIsNone(previews.local_story(raw, listing(bad), self.fixtures))
            wrong = dict(review, passage=self.lead.replace("Tuesday", "Monday"))
            self.assertIsNone(previews.local_story(raw.replace(b"Tuesday", b"Monday"),
                                                   dict(saved, review=wrong), self.fixtures))
            for last in (None, True, 8):
                with self.assertRaisesRegex(ValueError, "final paragraph"):
                    previews.local_story(raw, dict(saved, review=dict(review, through_paragraph=last)), self.fixtures)
            (path / (saved["sitemap"]["sha256"] + ".gz")).write_bytes(gzip.compress(b"<url/>"))
            with self.assertRaisesRegex(ValueError, "Corrupt preview sitemap"):
                previews.local_story(raw, saved, self.fixtures)

    def test_independent_column_requires_game_day_or_printed_team_records(self):
        def read(title):
            raw, meta = self.local_page(headline=title)
            return previews.local_story(raw.replace(b"on Tuesday night", b"at their arena"),
                                        meta, self.fixtures, notes.records_before([self.game]))

        self.assertIsNotNone(read("Gameday: Knicks host the Celtics"))
        self.assertIsNone(read("Gameday: Knicks host the Celtics, Dec 16"))
        self.assertIsNone(read("Celtics at Knicks: Three things to watch"))
        self.assertIsNotNone(read("Celtics (0-0) at Knicks (0-0): Three things to watch"))
        self.assertIsNone(read("Celtics (0-0) at Knicks (0-1): Three things to watch"))

    def test_injury_preview_with_an_inline_tip_requires_both_matching_records(self):
        before = {("first", "home"): (3, 4), ("first", "away"): (6, 1)}
        raw, meta = self.local_page(headline="Knicks vs. Celtics injury report Dec. 17")
        url = meta["url"].replace("2024/12/17/", "")
        lead = b"On Tuesday, the 3-4 New York Knicks will host the 6-1 Boston Celtics at 7 p.m. ET."
        raw = raw.replace(meta["url"].encode(), url.encode()).replace(self.lead.encode(), lead)
        meta.update(url=url, resolved_url=url)
        self.assertEqual(previews.local_story(raw, meta, self.fixtures, before)[0], self.game)
        for old, new in ((b"7 p.m.", b"7:30 p.m."), (b"3-4", b"6-1"), (b"6-1", b"3-4"),
                         (b"Dec. 17", b"Dec. 18"), (b"7 p.m. ET", b"the arena")):
            self.assertIsNone(previews.local_story(raw.replace(old, new), meta, self.fixtures, before))

    def test_injury_preview_without_a_clock_requires_an_explicit_fixture_date(self):
        def read(title, lead):
            raw, meta = self.local_page(headline="Knicks vs Celtics injury report" + title)
            url = meta["url"].replace("2024/12/17/", "")
            raw = raw.replace(meta["url"].encode(), url.encode()).replace(self.lead.encode(), lead.encode())
            return previews.local_story(raw, dict(meta, url=url, resolved_url=url), self.fixtures)

        lead = "The Knicks will host the Boston Celtics tonight at the Garden."
        self.assertIsNone(read("", lead))
        self.assertIsNone(read(" Dec. 16", lead))
        self.assertEqual(read(" Dec. 17", lead)[0], self.game)
        meeting = "The Knicks and Celtics will meet on December 17 for the second time."
        self.assertEqual(read("", meeting)[0], self.game)
        for bad in ("December 16", "December 17, 2023", "December 17, 2025"):
            self.assertIsNone(read("", meeting.replace("December 17", bad)))
        self.assertIsNone(read("", "The Celtics play tonight. The Knicks and Heat will meet on December 17."))

    def test_scheduled_toronto_column_checks_both_clocks_and_omits_embeds(self):
        game = dict(self.game, home_abbr="TOR", home_team="Toronto Raptors")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game)]}
        origin = "https://raptorsrepublic.com/"
        url = origin + "2024/12/17/gameday-celtics-raptors/"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        published = "2024-12-17T14:00:00Z"

        headline = "Gameday: Celtics at Raptors"
        opening = "The Toronto Raptors will host the Boston Celtics tonight. Defense, shooting, turnovers and rebounds matter."

        def parse(edited="2024-12-16T21:00:00Z", override=None, reported=published, before=None):
            times = dict(datePublished=published, dateModified=edited)
            page = {"@id": url + "#webpage", "@type": "WebPage", "url": url, **times}
            author = {"@id": origin + "#writer", "@type": "Person", "name": "Staff"}
            outlet = {"@id": origin + "#outlet", "@type": "Organization", "name": "Raptors Republic", "url": origin}
            post = {"@id": url + "#blogposting", "@type": "BlogPosting", "mainEntityOfPage": {"@id": page["@id"]},
                    "author": {"@id": author["@id"]}, "publisher": {"@id": outlet["@id"]}, "articleSection": "Pre-Game",
                    "headline": headline, **times}
            schema = {"@graph": [page, author, outlet, post]}
            raw = f'''<link rel="canonical" href="{url}">
            <script type="application/ld+json">{json.dumps(schema)}</script>
            <meta property="article:published_time" content="{reported}">
            <meta property="article:modified_time" content="{override or edited}">
            <article><div class="entry-content" itemprop="text">
            <p>{opening}</p>
            <blockquote><p>Future news from an unrelated game in another season.</p></blockquote>
            <p>The Pick</p><p>The line for this game opened at five points.</p></div></article>'''
            return previews.local_story(raw.encode(), meta, fixtures, before)

        fixture, row = parse()
        self.assertEqual(fixture, game)
        self.assertEqual(row["available_utc"], stamp(published))
        self.assertNotIn("Future", row["text"])
        self.assertNotIn("five points", row["text"])
        self.assertIsNone(parse(edited="2024-12-17T23:00:01Z"))
        self.assertIsNone(parse(override="2024-12-16T22:00:00Z"))
        headline = "Pregame: Celtics at Raptors"
        self.assertEqual(parse()[0], game)
        clocks = dict(override="2024-12-16T22:00:00Z", reported="2024-12-17T15:00:00Z")
        self.assertIsNone(parse(**clocks))
        with tempfile.TemporaryDirectory() as tmp, patch.object(previews, "RAW", Path(tmp)):
            link = origin + "post-sitemap17.xml"
            meta["sitemap"] = self.sitemap_receipt(url, link, "<![CDATA[2024-12-17T15:00:00Z]]>")
            self.assertEqual(parse(**clocks)[1]["available_utc"], stamp("2024-12-17T15:00:00Z"))
            self.assertIsNone(parse(override=clocks["override"]))
            meta["sitemap"] = self.sitemap_receipt(url, link, "2024-12-17T14:00:00Z")
            self.assertIsNone(parse(**clocks))

        game.update(home_abbr="BOS", home_team="Boston Celtics", away_abbr="TOR", away_team="Toronto Raptors")
        meta.pop("sitemap")
        headline = "Gameday: A Player Highlights Raptors @ Celtics, Dec. 17"
        opening = ("Tonight will feature the 20-5 Celtics hosting the 6-19 Raptors at 7 p.m. "
                   "Defense, shooting, turnovers and rebounds matter.")
        records = {("first", "home"): (20, 5), ("first", "away"): (6, 19)}
        self.assertIsNone(parse(before=records))
        meta["review"] = dict(game_id="first", passage=opening, text_sha256=previews.digest(opening.encode()))
        self.assertEqual(parse(before=records)[0], game)
        records["first", "away"] = (5, 20)
        self.assertIsNone(parse(before=records))

    def test_bulls_preview_needs_both_clocks_and_the_right_game_number(self):
        bulls = dict(self.game, home_abbr="CHI", home_team="Chicago Bulls")
        fixtures = {date(2024, 12, 17): [(self.cutoff, bulls)]}
        url = "https://bullsbythehorns.com/celtics-bulls-preview/"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        page = f'''<link rel="canonical" href="{url}">
            <meta property="og:url" content="{url}">
            <meta property="og:site_name" content="Bulls By The Horns">
            <meta property="article:section" content="Game Previews">
            <meta property="article:published_time" content="2024-12-17T14:00:00+00:00">
            <meta property="article:modified_time" content="2024-12-17T17:00:00+00:00">
            <article class="hentry category-game-previews">
            <h1 class="title">Game #1 Preview: Chicago Bulls vs Boston Celtics</h1>
            <a rel="author">Local Writer</a><abbr class="date time published" title="2024-12-17T14:00:00-0500"></abbr>
            <section class="entry"><p>Chicago will face Boston tonight. Defense, rebounds, turnovers and shooting
            are the keys for the Bulls and Celtics.</p>
            <p>Probable Starters</p><p>Chicago Bulls</p><p>PG: A point guard with five assists per game.</p>
            </section><p>Other stories from later in the season.</p></article>'''

        def parse(source):
            return previews.local_story(source.encode(), meta, fixtures, notes.records_before([bulls]))

        fixture, row = parse(page)
        self.assertEqual(fixture, bulls)
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertIn("Probable Starters\nChicago Bulls\nPG:", row["text"])
        self.assertNotIn("Other stories", row["text"])
        self.assertIsNone(parse(page.replace("17:00:00", "17:00:01")))
        self.assertIsNone(parse(page.replace("14:00:00-0500", "14:30:00-0500")))
        self.assertIsNone(parse(page.replace("article:modified_time", "unrelated")))
        self.assertIsNone(parse(page.replace("Game #1", "Game #2")))

    def test_numbered_thunder_column_requires_the_actual_central_fixture_in_daylight_time(self):
        fixture = dict(self.game, game_date_et="2014-04-13", scheduled_start_utc="2014-04-13T17:00:00Z",
                       away_abbr="OKC", away_team="Oklahoma City Thunder")
        posted = stamp("2014-04-13T14:00:00Z")
        fixtures = {posted.date(): [(notes.cutoff_of(fixture, CONFIG), fixture)]}
        host = previews.THUNDER_COLUMNS["nowthatsthunderbasketball"]
        lead = "When: Sunday, 13 April 2014 at 12:00 PM CST"
        text = "The Knicks will host the Thunder."

        def parse(listing=lead, number=80, publisher=host):
            title = f"Oklahoma City Thunder vs. New York Knicks preview (Game {number} of 82)"
            return previews.published_story(fixtures, self.received, posted, posted, publisher,
                                            "url", "id", title, listing + "\n" + text,
                                            market="OKC", before={("first", "away"): (58, 21)})

        self.assertEqual(parse()[1]["text"], text)
        self.assertIsNone(parse(lead.replace("12:00", "1:00")))
        self.assertIsNone(parse(lead.replace("13 April", "14 April")))
        self.assertIsNone(parse(number=81))
        self.assertIsNone(parse(publisher="Heartland Sports"))

    def test_signed_thunder_columns_preserve_lineups_and_exclude_rolling_links(self):
        game = dict(self.game, home_abbr="OKC", home_team="Oklahoma City Thunder")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game)]}
        for host, name in previews.THUNDER_COLUMNS.items():
            origin = f"https://{host}.com/"
            url = origin + "2024/12/17/celtics-thunder-preview/"
            meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
            title = "Thunder vs. Celtics Preview"
            published = "2024-12-17T14:00:00Z"
            writer = {"@id": origin + "#person", "@type": "Person", "name": "Writer"}
            outlet = {"@id": origin + "#organization", "@type": "Organization", "name": name, "url": origin}
            article = {"@type": "Article", "mainEntityOfPage": {"@id": url}, "author": {"@id": writer["@id"]},
                       "publisher": {"@id": outlet["@id"]}, "headline": title,
                       "datePublished": published, "dateModified": published}
            graph = {"@graph": [writer, outlet, article]}
            raw = f'''<link rel="canonical" href="{url}">
            <script type="application/ld+json">{json.dumps(graph)}</script>
            <meta property="article:published_time" content="{published}">
            <meta property="article:modified_time" content="{published}">
            <article><h1 class="entry-title">{title}</h1><div class="entry-content">
            <ul><li>When: Tuesday, 17 December 2024 at 6:00 PM CST</li><li>Where: Arena</li></ul>
            <p>Tonight the Thunder will face the Celtics. Turnovers, rebounds, defense and shooting matter.</p>
            <p>Game Notes : Thunder Official Game Notes, Boston Official Game Notes</p>
            <h2>Projected Starters</h2><h4>Thunder</h4><ul><li>PG: First Player</li><li>C: Second Player</li></ul>
            <h2>Game Notes</h2><p>Rolling links to the teams' most recent notes.</p>
            <div class="sharedaddy"><p>More information from a later matchup on another day.</p></div>
            </div></article>'''.encode()
            fixture, row = previews.local_story(raw, meta, fixtures)
            self.assertEqual(fixture, game)
            self.assertIn("Projected Starters Thunder PG: First Player C: Second Player", row["text"])
            self.assertNotIn("Official Game Notes", row["text"])
            self.assertNotIn("Rolling", row["text"])
            self.assertNotIn("later matchup", row["text"])
            for bad in (raw.replace(b"Tuesday, 17", b"Monday, 16"), raw.replace(b"PM CST", b"PM EST"),
                        raw.replace(b"Person", b"Organization"), raw.replace(b"h1 class", b"h3 class"),
                        raw.replace(b"/#organization", b"/#other", 1)):
                self.assertIsNone(previews.local_story(bad, meta, fixtures))
            if host == "heartland-sports":
                numbered = raw.replace(title.encode(), b"OKC Thunder | Game #1: Celtics")
                lineups = (b"<p>Tip-Off: 6 PM CT</p><h2>Projected Starters</h2>"
                           b"<h4>Thunder</h4><ul>PG: A SG: B SF: C PF: D C: E</ul>"
                           b"<h4>Celtics</h4><ul>PG: F SG: G SF: H PF: I C: J</ul>")
                numbered = numbered.replace(b"<h2>Projected Starters</h2><h4>Thunder</h4><ul>"
                                            b"<li>PG: First Player</li><li>C: Second Player</li></ul>", lineups)
                before = notes.records_before([game])
                self.assertTrue(previews.local_story(numbered, meta, fixtures, before))
                for bad in (numbered.replace(b"#1:", b"#2:"), numbered.replace(b"6 PM CT", b"6 PM CDT"),
                            numbered.replace(b"6 PM CT", b"5 PM CT"), numbered.replace(b"<h4>Celtics", b"<h4>Mavs"),
                            numbered.replace(b"PF: I", b"")):
                    self.assertIsNone(previews.local_story(bad, meta, fixtures, before))

    def test_daily_thunder_primer_needs_a_dated_edition_and_ignores_the_reader_poll(self):
        game = dict(self.game, home_abbr="OKC", home_team="Oklahoma City Thunder")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game)]}
        origin = "https://www.dailythunder.com/"
        url = origin + "celtics-vs-thunder-pregame-primer-2/"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        published = "2024-12-17T14:00:00Z"
        item = {"@type": "Article", "url": url, "mainEntityOfPage": url,
                "headline": "Celtics vs. Thunder: Pregame Primer - Daily Thunder", "keywords": "Featured, Preview",
                "author": {"@type": "Person", "name": "Writer"},
                "publisher": {"url": origin, "name": "Daily Thunder"},
                "datePublished": published, "dateModified": "2024-12-17T12:00:00Z"}

        def parse(**changes):
            article = dict(item, **changes)
            raw = f'''<link rel="canonical" href="{url}">
            <script type="application/ld+json">{json.dumps(article)}</script>
            <meta property="article:published_time" content="{article["datePublished"]}">
            <meta property="article:modified_time" content="{article["dateModified"]}">
            <div class="single-content gh-content gh-canvas">
            <h3>Boston Celtics (0-0) at Oklahoma City Thunder (0-0)</h3>
            <p>TV: Channels for the broadcast of the game.</p>
            <ul><li>Tonight the Thunder will face the Celtics. Turnovers, rebounds, defense and shooting matter.</li></ul>
            <h2>Game poll:</h2><p>A reader comment on a previous game belongs elsewhere.</p></div>
            <div class="gh-canvas"><p>Newer stories appear in the footer of the page.</p></div>'''
            return previews.local_story(raw.encode(), meta, fixtures)

        fixture, row = parse()
        self.assertEqual(fixture, game)
        self.assertEqual(row["available_utc"], stamp(published))
        self.assertEqual(row["title"], "Celtics vs. Thunder: Pregame Primer")
        self.assertIn("Turnovers", row["text"])
        self.assertNotRegex(row["text"], r"Channels|reader comment|Newer stories")
        self.assertIsNone(parse(mainEntityOfPage=origin + "another-game/"))
        self.assertIsNone(parse(datePublished="2024-12-16T14:00:00Z"))
        self.assertIsNone(parse(dateModified="2024-12-17T23:00:01Z"))
        self.assertIsNone(parse(headline="Celtics Pregame Primer - Daily Thunder"))

    def test_cleveland_column_requires_a_preview_and_stops_before_the_shared_links(self):
        origin = "https://cavaliersnation.com/"
        url = origin + "2024/12/17/cleveland-cavaliers-vs-boston-celtics-game-preview/"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        game = dict(self.game, home_abbr="CLE", home_team="Cleveland Cavaliers")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game)]}
        times = dict(datePublished="2024-12-17T14:00:00Z", dateModified="2024-12-17T14:30:00Z")
        page = {"@id": url, "@type": "WebPage", "url": url, **times}
        author = {"@id": origin + "#writer", "@type": "Person", "name": "Contributor"}
        outlet = {"@id": origin + "#organization", "name": "Cavaliers Nation", "url": origin}
        post = {"@id": url + "#article", "@type": "NewsArticle", "mainEntityOfPage": {"@id": url},
                "author": {"@id": author["@id"]}, "publisher": {"@id": outlet["@id"]},
                "articleSection": ["Game Reports"], "headline": "Cavaliers vs. Celtics Game Preview", **times}
        schema = {"@graph": [page, author, outlet, post]}
        raw = f'''<link rel="canonical" href="{url}">
        <script type="application/ld+json">{json.dumps(schema)}</script>
        <meta property="article:published_time" content="{times["datePublished"]}">
        <meta property="article:modified_time" content="{times["dateModified"]}">
        <article><div class="entry-content rbct clearfix"><p>The Cavaliers host the Celtics tonight.
        Cleveland needs defense, shooting, rebounds, steals and assists.</p></div>
        <div class="e-shared-sec entry-sec"><p>Later coverage of the result follows this paragraph.</p></div>
        </article>'''.encode()
        fixture, row = previews.local_story(raw, meta, fixtures)
        self.assertEqual(fixture, game)
        self.assertNotIn("Later coverage", row["text"])
        for marker in (b"Game Preview", b"Game Reports", b"e-shared-sec", b"Contributor"):
            self.assertIsNone(previews.local_story(raw.replace(marker, b""), meta, fixtures))

    def test_clippers_column_checks_the_local_tip_and_skips_related_stories(self):
        game = dict(self.game, home_abbr="LAC", home_team="LA Clippers")
        fixtures = {date(2024, 12, 17): [(self.cutoff, game)]}
        origin = "https://213hoops.com/"
        url = origin + "clippers-vs-celtics-preview/"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        times = dict(datePublished="2024-12-17T14:00:00Z", dateModified="2024-12-17T14:30:00Z")
        page = {"@id": url + "#webpage", "@type": "WebPage", "url": url, **times}
        author = {"@id": origin + "#writer", "@type": ["Person"], "name": "Contributor"}
        outlet = {"@id": origin + "#organization", "@type": "Organization", "name": "213 Hoops", "url": origin}
        post = {"@id": url + "#article", "@type": "Article", "mainEntityOfPage": {"@id": page["@id"]},
                "author": {"@id": author["@id"]}, "publisher": {"@id": outlet["@id"]}, "articleSection": "Game Coverage",
                "headline": "Clippers vs Celtics Preview", **times}
        schema = {"@graph": [page, author, outlet, post]}
        raw = f'''<link rel="canonical" href="{url}">
        <script type="application/ld+json">{json.dumps(schema)}</script>
        <meta property="article:published_time" content="{times["datePublished"]}">
        <meta property="article:modified_time" content="{times["dateModified"]}">
        <article><div class="content-inner">
        <p>The LA Clippers will host the Boston Celtics. Turnovers, rebounds, defense and shooting matter.</p>
        <p><strong>When:</strong> 4:00 PM PT</p></div></article>
        <p>Read about what happened in the next game.</p>'''.encode()
        fixture, row = previews.local_story(raw, meta, fixtures)
        self.assertEqual(fixture, game)
        self.assertNotIn("next game", row["text"])
        joined = raw.replace(b"<strong>When:", b"Where: Los Angeles<br><br><strong>When:").replace(
            b"PM PT", b"PM PST<br>How to Watch: TV")
        self.assertEqual(previews.local_story(joined, meta, fixtures)[0], game)
        for wrong in (raw.replace(b"PM PT", b"PM ET"), raw.replace(b"4:00", b"4:30"),
                      joined.replace(b"PST", b"PDT"),
                      raw.replace(b"Game Coverage", b"Recap"), raw.replace(b"Contributor", b"")):
            self.assertIsNone(previews.local_story(wrong, meta, fixtures))

    def test_independent_preview_is_labeled_and_yields_to_a_wire_copy(self):
        with tempfile.TemporaryDirectory(dir=previews.ROOT) as tmp, patch.object(previews, "RAW", Path(tmp)):
            previews.store(*self.local_page())
            local, = previews.preview_rows([self.game], CONFIG)
            self.assertEqual(local["preview_kind"], "independent")
            syndicated = dict(local, publisher="Associated Press", url="https://www.nba.com/knicks/news/preview")
            wire, = previews.preview_rows([self.game], CONFIG, [syndicated])
            self.assertEqual((wire["publisher"], wire["preview_kind"]), ("Associated Press", "wire"))

    def test_league_game_state_identity_and_story_only(self):
        url = previews.NBA + "/game/bos-vs-nyk-0022400299/preview"
        meta = dict(url=url, retrieved_at_utc="2024-12-17T22:31:09Z")
        state = dict(gameStatus=1, gameId="0022400299", gameCode="20241217/BOSNYK",
                     homeTeam={"score": 0, "teamTricode": "NYK"}, awayTeam={"score": 0, "teamTricode": "BOS"},
                     gameTimeUTC="2024-12-18T00:00:00Z")
        story = dict(storyType="preview", content=[self.lead], header={"headline": "Knicks host Celtics"})

        def read(game_state, article, receipt=meta):
            page = dict(game=game_state, story=article, unrelated="Celtics 100, Knicks 110")
            data = json.dumps({"props": {"pageProps": page}})
            raw = f'<script id="__NEXT_DATA__">{data}</script>'.encode()
            return previews.league_story(raw, receipt, {"20241217/BOSNYK": self.game})

        fixture, row = read(state, story)
        self.assertEqual(fixture, self.game)
        self.assertEqual(row["text"], self.lead)
        self.assertEqual(row["available_utc"], stamp(meta["retrieved_at_utc"]))
        for change in (dict(gameId="0022400300"), dict(gameStatus=2), dict(gameTimeUTC="2024-12-18T00:01:00Z"),
                       dict(homeTeam={"score": 1, "teamTricode": "NYK"})):
            self.assertIsNone(read(state | change, story))
        self.assertIsNone(read(state, dict(story, storyType="recap")))
        self.assertIsNone(read(state, story, dict(meta, url=url.replace("bos", "phi"))))

    def test_matchup_spelling_still_requires_opponent_and_date_in_one_sentence(self):
        for term in ("matchup", "match-up", "match up"):
            phrase = f"The Celtics and Knicks {term} on Tuesday."
            self.assertTrue(articles.fixture_sentence(self.game, "BOS", phrase, True))
            for changes in (("Tuesday", "Thursday"), ("Knicks", "Raptors"), (" on", ". Next on")):
                self.assertFalse(articles.fixture_sentence(self.game, "BOS", phrase.replace(*changes), True))

    def test_signed_leads_link_the_matchup_to_the_right_market_and_day(self):
        def match(game, market, title, passage, day, signed=True):
            posted = stamp("2024-12-17T15:00:00Z")
            fixtures = {posted.date(): [(self.cutoff, game)]}
            proof = dict(game_id=game["game_id"], passage=passage)
            return previews.published_story(fixtures, self.received, posted, posted, "FanSided",
                                            "https://example.org", "article", title, passage + " " + day,
                                            proof, market=market, signed_lead=signed)

        lead = "The New York Knicks are set to host the Boston Celtics."
        self.assertTrue(match(self.game, "NYK", "Knicks Preview", lead, "Tip is tonight."))
        self.assertIsNone(match(self.game, "NYK", "Knicks Preview", lead, "Tip is tomorrow."))
        self.assertIsNone(match(self.game, "BOS", "Celtics Preview", lead, "Tip is tonight."))
        self.assertIsNone(match(self.game, "NYK", "Knicks Preview", lead, "Tip is tonight.", False))
        washington = dict(self.game, home_abbr="WAS", home_team="Washington Wizards")
        title = "Celtics Play in D.C."
        lead = "The Celtics will face the Washington Wizards on Tuesday."
        self.assertTrue(match(washington, "BOS", title, lead, ""))
        self.assertIsNone(match(washington, "BOS", title, lead.replace("Tuesday", "Wednesday"), ""))
        self.assertIsNone(match(self.game, "BOS", title, self.lead, ""))

    def test_cleveland_lineups_require_both_records_tip_and_ten_players(self):
        game = dict(self.game, home_team="Cleveland Cavaliers", home_abbr="CLE")
        url = previews.CLE_SPORTS + "celtics-at-cavaliers-preview/"
        lineup = [position + ": A player, 11.0 PPG" for position in ("PG", "SG", "SF", "PF", "C")]
        lines = ["Celtics (7-3) @ Cavaliers (6-4)", "The Celtics will visit Cleveland on Tuesday.",
                 "Boston Celtics at Cleveland Cavaliers – Arena", "Game Start: 7:00 p.m. TV – FSOhio",
                 "Projected Starting Lineups", "Cavaliers:", *lineup, "Celtics:", *lineup,
                 "Players to Watch For:", "The starters will need to protect the ball."]
        before = {("first", "home"): (6, 4), ("first", "away"): (7, 3)}

        def read(body, footer=False):
            all_lines = body + ["Injury Report", "Previous opponent"]
            item = dict(link=url, title={"rendered": "Celtics at Cavaliers Preview"},
                        content={"rendered": "".join(f"<p>{s}</p>" for s in all_lines)})
            chosen = all_lines if footer else body
            review = dict(game_id="first", paragraphs=len(chosen), text_sha256=previews.digest("\n".join(chosen).encode()))
            with patch.object(previews, "sitemap_revision", return_value=self.cutoff):
                return previews.reviewed_feed_text(game, item, {"reviews": {url: review}}, before,
                                                   self.cutoff, previews.CLE_SPORTS)

        self.assertEqual(read(lines), "\n".join(lines))
        self.assertIsNone(read(lines, footer=True))
        for old, new in (("7-3", "8-3"), ("7:00", "8:00"), ("PG:", "C:"), ("PPG", "APG"), ("Boston", "Chicago")):
            self.assertIsNone(read([s.replace(old, new) for s in lines]))

    def test_injury_update_replays_both_status_lists_and_the_last_edit(self):
        title = "Knicks vs Celtics Injury Report"
        lines = ["The Knicks host the Celtics on Tuesday.", "New York Knicks", "One (ankle) – OUT",
                 "Two (back tightness) – OUT", "Boston Celtics", "Three (injury) – QUESTIONABLE",
                 "Four (ankle) – OUT", "Five (ankle) – OUT", "The coach explained the injury. " * 32]
        tags = ["h3", "h3", "li", "li", "h3", "li", "li", "li", "p"]
        markup = "".join(f"<{tag}>{line.strip()}</{tag}>" for tag, line in zip(tags, lines))
        text = "\n".join(lines).strip()
        url = previews.SACTOWN_SPORTS + "nba/status"
        item = dict(link=url, content={"rendered": markup})
        page = ('<meta name="author" content="Reporter"><span class="author">BY REPORTER</span>'
                '<meta property="article:published_time" content="2024-12-17T13:00:00-08:00">'
                '<meta property="article:modified_time" content="2024-12-17T15:00:00-08:00">'
                f'<h1>{title}</h1>{markup}')
        review = dict(game_id="first", paragraphs=len(lines), text_sha256=previews.digest(text.encode()))

        def read(source=page, **changes):
            meta = {"reviews": {url: dict(review, **changes)}}
            return previews.injury_update(item, source, self.game, meta, title,
                                          stamp("2024-12-17T21:00:00Z"), self.cutoff)

        self.assertEqual(read(), text)
        self.assertIsNone(read(page.replace("15:00:00", "15:00:01")))
        self.assertIsNone(read(page.replace("BY REPORTER", "BY STAFF")))
        self.assertIsNone(read(page.replace("Three (injury)", "Another")))
        self.assertIsNone(read(game_id="second"))
        self.assertIsNone(read(paragraphs=5))
        row = dict(url=url, publisher="Sactown Sports", title=title, text=text)
        self.assertTrue(previews.availability_report(row))
        self.assertTrue(previews.substantial_preview(self.game, row))
        row["text"] = text.replace("Boston Celtics", "Other club")
        self.assertFalse(previews.substantial_preview(self.game, row))

    def test_cavaliers_nation_requires_the_dated_matchup_and_stops_before_social_posts(self):
        fixture = dict(self.game, home_abbr="CLE", home_team="Cleveland Cavaliers")
        url = previews.CAVS_NATION + "2024/12/17/cavaliers-vs-celtics-game-preview/"
        before = {("first", "home"): (6, 4), ("first", "away"): (7, 3)}
        lead = ("Cavaliers (6-4) host the Celtics (7-3) on Tuesday night. "
                "The game is scheduled to tip off shortly after 7:00 pm ET.")

        def read(line, count=1):
            title = "Cavaliers vs. Celtics Game Preview"
            html = f'<p>{line}</p><blockquote class="twitter-tweet"><p>Unrelated</p></blockquote>'
            item = dict(link=url, title={"rendered": title}, content={"rendered": html})
            text = line + ("\nUnrelated" if count > 1 else "")
            review = dict(game_id="first", paragraphs=count, text_sha256=previews.digest(text.encode()))
            with patch.object(previews, "sitemap_revision", return_value=self.cutoff):
                return previews.reviewed_feed_text(fixture, item, {"reviews": {url: review}}, before,
                                                   self.cutoff, previews.CAVS_NATION)

        self.assertEqual(read(lead), lead)
        self.assertIsNone(read(lead, 2))
        for old, new in (("6-4", "7-4"), ("7-3", "7-4"), ("Tuesday", "Monday"), ("7:00", "8:00")):
            self.assertIsNone(read(lead.replace(old, new)))

    def test_memphis_column_requires_signed_game_day_post_and_central_tip(self):
        fixture = dict(self.game, home_abbr="MEM", home_team="Memphis Grizzlies")
        posted = stamp("2024-12-17T19:30:00Z")
        page = (f'<span class="author vcard"><a href="{previews.MEMPHIS}author/writer/" rel="author">Writer</a>'
                '<h1 class="entry-title post-title">Grizzlies Preview</h1>'
                '<time class="entry-date published updated" datetime="2024-12-17T13:30:00-06:00">').encode()
        lead = "The Grizzlies will host the Celtics tonight."

        def parse(opener=lead, tip="6 pm", source=page, when=posted, categories=(22,)):
            last = "Tipoff is at " + tip + "."
            item = dict(title={"rendered": "Grizzlies Preview"}, categories=categories,
                        content={"rendered": f"<p>{opener} An old injury update.</p><p>{last}</p>"})
            review = dict(game_id="first", paragraphs=3, omit=[2],
                          text_sha256=previews.digest((opener + "\n" + last).encode()))
            return previews.memphis_preview(source, item, review, fixture, when)

        self.assertEqual(parse(), lead + "\nTipoff is at 6 pm.")
        self.assertIsNone(parse(lead.replace("Celtics", "Knicks")))
        self.assertIsNone(parse(tip="7 pm"))
        self.assertIsNone(parse(source=page.replace(b"vcard", b"unrelated")))
        self.assertIsNone(parse(when=self.received))
        self.assertIsNone(parse(categories=[5]))

    def test_nbc_brief_requires_impact_and_replacement_or_two_teams_with_updates(self):
        lead = self.lead + " " + "Both teams are coming off wins. " * 25
        row = dict(publisher="NBC Sports", url=previews.NBC + "lineups")
        injured = ("The starter is out and a reserve will start for him. "
                   "The starter is averaging 16 points and 6 rebounds per game.")
        lineup = ("The Knicks' guard will return to the lineup after a knee injury.\n"
                  "The Celtics listed both starting guards as out for the game.")

        def substantial(brief):
            return previews.substantial_preview(self.game, dict(row, text=lead + "\n" + brief))

        self.assertTrue(substantial(injured))
        self.assertFalse(substantial(injured.replace("will start for", "may replace")))
        self.assertTrue(substantial(lineup))
        self.assertFalse(substantial(lineup.replace("Celtics", "Knicks")))
        self.assertFalse(substantial(lineup.replace("knee injury", "rest day")))

    def test_nbc_column_checks_migrated_clock_and_preserves_wire_credit(self):
        url = previews.NBC + "knicks-host-celtics"
        link = "https://www.nbcsports.com/sitemap-202412.xml"
        author = dict(name="A. Writer", url="https://www.nbcsports.com/author/a-writer")
        title = "Knicks host Celtics"
        review = dict(game_id="first", paragraphs=1, passage=self.lead, text_sha256=previews.digest(self.lead.encode()))

        def parse(updated="2024-12-17T17:59:59", revision=None, footer="", heading=title, before=None,
                  holiday=False, **changes):
            item = {"@type": "NewsArticle", "url": url, "mainEntityOfPage": {"@id": url},
                    "publisher": {"name": "NBC Sports"}, "author": [author], "headline": title,
                    "datePublished": "2024-12-17T14:00:00Z", "dateModified": updated + "Z"}
            page = (f'<link rel="canonical" href="{url}"><h1 class="Page-headline">{heading}</h1>'
                    f'<a href="{author["url"]}">{author["name"]}</a>'
                    '<meta property="article:published_time" content="2024-12-17T14:00:00">'
                    f'<meta property="article:modified_time" content="{updated}">'
                    f'<script type="application/ld+json">{json.dumps(item | changes)}</script>'
                    f'<div class="RichTextArticleBody RichTextBody"><p>{self.lead}</p>{footer}</div>'
                    '<div class="ArticlePage-branding"><p>Latest scores</p></div>')
            fixtures = self.fixtures
            if holiday:
                page = page.replace("2024-12-17", "2024-12-25")
                updated = updated.replace("2024-12-17", "2024-12-25")
                fixture = game("first", "2024-12-26T00:00:00Z", "NYK", "BOS", date="2024-12-25")
                fixtures = {date(2024, 12, 25): [(notes.cutoff_of(fixture, CONFIG), fixture)]}
            meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(),
                        sitemap=self.sitemap_receipt(url, link, revision or updated + "Z"), review=review)
            return previews.nbc_story(page.encode(), meta, fixtures, before or {})

        with tempfile.TemporaryDirectory() as folder, patch.object(previews, "RAW", Path(folder)):
            self.assertEqual(parse()[1]["available_utc"], stamp("2024-12-17T22:59:59Z"))
            self.assertEqual(parse()[1]["publisher"], "NBC Sports")
            self.assertIsNotNone(parse(heading='Knicks “host” Celtics', headline='Knicks "host" Celtics'))
            self.assertIsNone(parse(heading="Knicks visit Celtics"))
            _, row = parse(footer="<p>--Field Level Media</p>")
            self.assertEqual(row["publisher"], "Field Level Media")
            self.assertEqual(row["text"], self.lead)
            self.assertIsNone(parse(updated="2024-12-17T18:00:01"))
            self.assertIsNone(parse(revision="2024-12-17T17:59:58Z"))
            self.assertIsNone(parse(author=[dict(author, name="Someone else")]))
            self.lead = "On Christmas the Knicks will host the 19-8 Boston Celtics."
            review.update(passage=self.lead, text_sha256=previews.digest(self.lead.encode()))
            headline = "Christmas Day preview: A look at the Knicks"
            self.assertIsNone(parse(heading=headline, headline=headline, before={("first", "away"): (19, 8)}))
            self.assertIsNone(parse(heading=headline, headline=headline, holiday=True, before={("first", "away"): (9, 8)}))
            self.assertIsNotNone(parse(heading=headline, headline=headline, holiday=True,
                                       before={("first", "away"): (19, 8)}))

    def test_availability_article_needs_a_status_and_injury_details(self):
        row = dict(publisher="NBC Sports", title="Will the guard play Friday?",
                   text="He is questionable with ankle soreness, and another player has a knee injury.")
        self.assertTrue(previews.availability_report(row))
        for change in (dict(title="Roster changes"), dict(text="He is questionable with an injury."),
                       dict(text="Ankle soreness and a knee injury."), dict(publisher="Other")):
            self.assertFalse(previews.availability_report(row | change))

    def test_reuters_wire_isolates_the_story_and_checks_the_india_time_revision(self):
        url = previews.DEVDISCOURSE + "123-knicks-host-celtics"
        title = "Knicks host Celtics"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        article = {"@type": "NewsArticle", "author": {"name": "Reuters"},
                   "mainEntityOfPage": {"@id": url}, "publisher": {"name": "Devdiscourse"},
                   "datePublished": "2024-12-17T18:00:00&#x2B;05:30",
                   "dateModified": "2024-12-18T04:30:00&#x2B;05:30",
                   "headline": title + " | Sports-Games"}
        page = (f'<link rel="canonical" href="{url}"><h1 class="title">{title}</h1>'
                f'<script type="application/ld&#x2B;json">{json.dumps(article)}</script>'
                '<meta name="article:author" content="Reuters">'
                f'<meta itemprop="datePublished" content="{article["datePublished"]}">'
                f'<meta itemprop="dateModified" content="{article["dateModified"]}">'
                '<a href="/reuters-stories">Reuters</a>'
                '<span>Updated: 18-12-2024 04:30 IST | Created: 17-12-2024 18:00 IST</span>'
                f'<section class="article-cont"><p>{self.lead}</p><p>Boston (16-8) has won three.</p>'
                '<p>The Knicks (12-12) will be at home. --Field Level Media</p>'
                '<p>(This story has not been edited by Devdiscourse staff and is auto-generated from a syndicated feed.)</p>'
                '</section><p>Final score 110-100.</p>')

        def parse(source, **changes):
            before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
            return previews.reuters_story(source.encode(), meta | changes, self.fixtures, before)

        match, row = parse(page)
        self.assertEqual(match, self.game)
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertEqual(row["publisher"], "Field Level Media")
        self.assertEqual(row["text"], self.lead + "\nBoston (16-8) has won three.\nThe Knicks (12-12) will be at home.")
        self.assertEqual(parse(page.replace(" --Field Level Media", ""))[1]["publisher"], "Reuters")
        draft = parse(page.replace("has won three", "has two second-round picks"))
        self.assertIn("two second-round picks", draft[1]["text"])
        self.assertIsNone(parse(page.replace("has won three", "has two free picks")))
        self.assertIsNone(parse(page, resolved_url=url + "-other"))
        for old, new in (("04:30:00", "04:30:01"), ("18:00 IST", "19:00 IST"), ("05:30", "05:00"),
                         ("16-8", "15-8"), ("12-12", "12-13"), ("Reuters</a>", "Staff</a>"),
                         ("syndicated feed", "edited draft"), ("Tuesday", "Friday"),
                         ('"author":', '"staff":'), ('"NewsArticle"', 'invalid'),
                         ("</section>", ""), ("<p>Boston", "<p><a>Boston</a>"),
                         (title + "</h1>", "Bulls host Celtics</h1>")):
            self.assertIsNone(parse(page.replace(old, new)), old)

    def test_nbf_issue_must_match_the_fixture_and_the_credited_article(self):
        url = previews.NIGERIAN_VOICE + "123/celtics-at-knicks.html"
        link = url.replace("/sports/", "/music/")
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        title = "Celtics at Knicks"
        story = {"@type": "NewsArticle", "url": link, "mainEntityOfPage": {"@id": link},
                 "author": {"name": "NBF News"}, "publisher": {"name": "The Nigerian Voice"},
                 "headline": title, "description": "Boston " + self.lead,
                 "datePublished": "2024-12-17T13:30:00+01:00", "dateModified": "2024-12-17T13:30:00+01:00"}

        def parse(**changes):
            page = (f'<link rel="canonical" href="{link}"><h1>{title}</h1>'
                    '<span class="author"><b>By </b> NBF News</span><span class="date1">December 17, 2024</span>'
                    '<a title="View all posts in Sports News"></a>'
                    f'<script type="application/ld+json">{json.dumps(story | changes)}</script>'
                    f'<div id="bodytext"><p>Boston<br>{self.lead}</p></div><p>New headlines</p>')
            return previews.nbf_story(page.encode(), meta, self.fixtures)

        self.assertEqual(parse()[1]["text"], self.lead)
        for change in (dict(url=link.replace("123", "124")), dict(author={"name": "Uncredited"}),
                       dict(description="A different article"), dict(datePublished="2024-12-16T16:00:00Z"),
                       dict(dateModified="2024-12-17T23:00:01Z")):
            self.assertIsNone(parse(**change))

    def test_archived_fox_preview_checks_ap_byline_and_capture_and_excludes_ticker(self):
        canonical = "http://www.foxsports.com/nba/story/celtics-knicks-preview-121724"
        url = canonical + "?cmpid=feed:-sports-WIS-SportsData-NBA"
        page = (f'<link rel="canonical" href="{canonical}"><h1 class="story-headline">Celtics-Knicks Preview</h1>'
                '<span class="byline-name antenna-bold">AP </span>'
                '<time class="byline-timestamp">Dec 17, 2024 at 10:23a ET</time>"publish_date":"12/17/2024"'
                '<p>Score ticker</p><div class="flex-article-content content-body story-body">'
                f'<p>{self.lead}</p><div class="parsys parbase esi inlineParsys articleInline"><p>Current news</p>')

        def parse(markup=page, hour=16, **changes):
            raw = markup.encode()
            meta = dict(url=url, replay_url=f"https://web.archive.org/web/20241217{hour}0001id_/" + url,
                        retrieved_at_utc=self.received.isoformat(), memento_datetime=f"Tue, 17 Dec 2024 {hour}:00:01 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.archived_fox_story(raw, meta | changes, self.fixtures)

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertEqual(row["available_utc"], stamp("2024-12-17T16:00:01Z"))
        self.assertEqual(row["published_utc"], stamp("2024-12-17T15:23:00Z"))
        self.assertEqual(row["text"], self.lead)
        self.assertEqual(row["evidence"], "archive")
        stats = page.replace("AP ", "A REPORTER, STATS Senior Editor Stats LLC ")
        self.assertEqual(parse(stats)[1]["publisher"], "STATS")
        self.assertIsNone(parse(stats.replace("Senior Editor", "Advertiser")))
        self.assertIsNone(parse(stats.replace("A REPORTER, STATS Senior Editor", "")))
        self.assertIsNone(parse(stats, hour=23))
        self.assertIsNone(parse(stats.replace(self.lead, self.lead + " See our picks and betting odds.")))
        for change in (("AP ", "FOX "), ("articleInline", "other"), ("121724", "121624"),
                       ("12/17/2024", "12/18/2024"), ("Celtics-Knicks", "Celtics-Hawks")):
            self.assertIsNone(parse(page.replace(*change)))
        self.assertIsNone(parse(hour=15))
        self.assertIsNone(parse(hour=23))
        self.assertIsNone(parse(replay_url=None))
        with self.assertRaises(ValueError):
            parse(cdx_digest="different bytes")

    def parsed_fox_issue(self, template, truncated=None, **changes):
        url = "https://www.foxsports.com/nba/story/celtics-knicks-preview-121724"
        text = "Boston (16-8) will visit the Knicks (12-12) on Tuesday."
        raw = (f'<link rel="canonical" href="{url}"><meta property="og:url" content="{url}">'
               '<h1>Celtics-Knicks Preview</h1><p>Outside ticker</p>'
               + template.format(url=url, text=text)).encode()
        meta = dict(url=url, retrieved_at_utc=self.received.isoformat(), warc_date="2024-12-19T11:00:00Z",
                    timestamp="20241219110000", warc_truncated=truncated, filename="crawl-data/item",
                    warc_url="https://data.commoncrawl.org/crawl-data/item", offset="1", warc_offset=1,
                    length="123", warc_length=123, digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
        before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
        return previews.archived_fox_story(raw, meta | changes, self.fixtures, before)

    def test_fox_revision_is_tied_to_both_clocks_and_a_complete_article(self):
        page = ('filename="{url}" story-title="Celtics-Knicks Preview" source=" ap" publish-date="December 17, 2024"'
                '<meta property="article:published_time" content="2024-12-17T16:12:03-04:00">'
                '<span itemprop="datePublished" class="screen-reader-text" content="2024-12-17T21:12:03Z">'
                '<time datetime="2024-12-17" pubdate></time></span>'
                '<time class="byline-timestamp" itemprop="dateModified" content="2024-12-17T22:59:59Z">'
                '<span datetime="2024-12-17" pubdate>Dec 17, 2024 at 5:59p ET</span></time>'
                '<div itemprop="articleBody"><p>{text}</p></div><div itemprop="publisher">'
                '<p>Latest scores</p></div></article></body></html>')
        match, row = self.parsed_fox_issue(page, "length")
        self.assertEqual(match, self.game)
        self.assertEqual(row["published_utc"], stamp("2024-12-17T21:12:03Z"))
        self.assertEqual(row["available_utc"], stamp("2024-12-17T22:59:59Z"))
        self.assertEqual(row["evidence"], "publisher_revision")
        self.assertEqual(row["text"], "Boston (16-8) will visit the Knicks (12-12) on Tuesday.")
        repeated = page.replace('<time class=', '<time datetime="2024-12-17T22:59:59Z" class=')
        self.assertEqual(self.parsed_fox_issue(repeated)[1], row)
        self.assertIsNone(self.parsed_fox_issue(repeated.replace('22:59:59Z" class=', '22:59:58Z" class=')))
        for old, new in [("21:12:03", "20:12:03"), ("5:59p", "4:59p"), ('source=" ap"', 'source=" other"'),
                         ("{text}", "Boston (16-7) will visit the Knicks (12-12) on Tuesday."),
                         ("articleBody", "other"), ("December 17", "December 16")]:
            self.assertIsNone(self.parsed_fox_issue(page.replace(old, new)))
        late = page.replace("22:59:59", "23:00:01").replace("5:59p", "6:00p")
        self.assertIsNone(self.parsed_fox_issue(late))
        self.assertIsNotNone(self.parsed_fox_issue(page.replace('source=" ap"', 'source="ap"')))
        staff = page.replace('source=" ap"', 'source="" author="foxsports"')
        self.assertIsNone(self.parsed_fox_issue(staff))
        staff += '<span itemprop="author">foxsports</span><meta name="parsely-author" content="foxsports">'
        self.assertEqual(self.parsed_fox_issue(staff)[1]["publisher"], "FOX Sports")
        wrong = "Boston (16-7) will visit the Knicks (12-12) on Tuesday."
        self.assertIsNone(self.parsed_fox_issue(staff.replace("{text}", wrong)))
        for footer in ("</article>", "</html>"):
            with self.assertRaises(ValueError):
                self.parsed_fox_issue(page.replace(footer, ""), "length")

    def test_fox_date_only_feed_needs_three_clocks_and_matching_records(self):
        page = ('"publish_date": "12/17/2024", "source": "AP"<h3 class="only_source">AP</h3>'
                '<p>DEC 17, 2024 5:59p ET </p><p>DEC 17, 2024 5:59p ET </p>'
                '<div class="story-timestamp">Updated DEC 17, 2024 5:59p ET</div>'
                '<p>{text}</p></p></body></div><div class="story-share-bar-top">'
                "data-href='/content/fsdigital/fscom/nba/story/2024/12/17/celtics-knicks-preview.html'")
        _, row = self.parsed_fox_issue(page)
        self.assertIsNone(row["published_utc"])
        self.assertEqual(row["available_utc"], stamp("2024-12-17T22:59:59.999999Z"))
        self.assertIsNone(self.parsed_fox_issue(page.replace("5:59p", "6:00p")))
        early = page.replace("5:59p", "12:27a").replace("12/17/2024", "12/16/2024")
        self.assertIsNotNone(self.parsed_fox_issue(early))
        self.assertIsNone(self.parsed_fox_issue(early.replace("12:27a", "3:27a")))
        for old, new in [("5:59p", "5:58p"), ("12/17/2024", "12/16/2024"), ("12/17/", "12/16/"),
                         ("{text}", self.lead), ("share-bar-top", "other")]:
            self.assertIsNone(self.parsed_fox_issue(page.replace(old, new, 1)))

    def test_msn_ap_edition_requires_both_clocks_and_the_exact_gametrax_fixture(self):
        slug = "CelticsKnicks-Preview-86753090"
        url = "http://msn.foxsports.com/nba/story/" + slug
        footer = '<div class="story-share-bar-bottom"><p>Other scores</p><div class="fs-comments">'
        page = (f'<meta property="og:url" content="{url}" />'
                '<!-- meta name="modDate" content="December 17, 2024 17:59:59 EST"-->'
                f'&filename={slug}&source=AP Feed&orig_source=&author=&publish_date=12/17/2024'
                '&story_title=Celtics-Knicks Preview&<p>Score ticker</p>'
                '<div id="gameStoryGameTraxHdrTime">Tue, Dec 17, 2024 - 7:00 PM ET</div>'
                '<div id="gameStoryGameTraxHdrStatus">Game Preview</div>'
                '<a href="/nba/headToHeadTeamResults?statsId1=2&statsId2=18&gameId=2024121718">'
                '<h1>Celtics-Knicks Preview</h1><div class="story-timestamp">Updated&nbsp;Dec 17, 2024 5:59 PM ET</div>'
                f'<p>{self.lead}</p><p>Read more about fantasy picks.</p></div></div><!--  -->' + footer)

        def parse(content, **changes):
            raw = content.encode()
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(), warc_date="2024-12-19T11:00:00Z",
                        timestamp="20241219110000", warc_truncated="length", filename="crawl-data/item",
                        warc_url="https://data.commoncrawl.org/crawl-data/item", offset="1", warc_offset=1,
                        length="123", warc_length=123, digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.archived_fox_story(raw, meta | changes, self.fixtures)

        match, row = parse(page)
        self.assertEqual(match, self.game)
        self.assertEqual(row["text"], self.lead)
        self.assertEqual(row["evidence"], "publisher_revision")
        self.assertEqual(row["available_utc"], stamp("2024-12-17T22:59:59Z"))
        self.assertIsNone(row["published_utc"])
        midnight = page.replace("17:59:59", "24:05:01").replace("5:59 PM", "12:05 AM")
        self.assertEqual(parse(midnight)[1]["available_utc"], stamp("2024-12-17T05:05:01Z"))
        self.assertIsNone(parse(page.replace("17:59:59", "18:00:01").replace("5:59 PM", "6:00 PM")))
        for old, new in (("5:59 PM", "5:58 PM"), ("7:00 PM", "7:30 PM"), ("12/17/2024", "12/16/2024"),
                         ("statsId1=2", "statsId1=7"), ("statsId2=18", "statsId2=2"), ("2024121718", "2024121818"),
                         ("Game Preview", "Final"), ("AP Feed", "Other Feed"), ("Celtics-Knicks", "Celtics-Bulls"),
                         ("<!--  -->", ""), ("og:url", "other")):
            with self.subTest(old=old):
                self.assertIsNone(parse(page.replace(old, new)))
        with self.assertRaises(ValueError):
            parse(page.replace(footer, ""))
        with self.assertRaises(ValueError):
            parse(page, digest="bad")
        with self.assertRaises(ValueError):
            parse(page, warc_truncated="time")

    def test_msn_missing_fixture_box_requires_weekday_and_evidence_for_both_teams(self):
        before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
        text = self.lead + " Boston (16-8) has won three straight. The Knicks (12-12) are at .500."
        self.assertTrue(previews.msn_fixture(self.game, "", text, before))
        for old, new in (("Tuesday", "Monday"), ("Boston (16-8)", "Boston (16-9)"),
                         ("Knicks (12-12)", "Celtics (12-12)"), ("Knicks (12-12)", "Knicks")):
            self.assertFalse(previews.msn_fixture(self.game, "", text.replace(old, new), before))
        self.assertFalse(previews.msn_fixture(self.game, "gameStoryGameTraxHdrStatus", text, before))

    def test_ap_can_verify_a_missing_record_against_the_last_game_only(self):
        prior = game("prior", "2024-12-15T20:00:00Z", "BOS", "CLE")
        fixtures = self.fixtures | {date(2024, 12, 15): [(notes.cutoff_of(prior, CONFIG), prior)]}
        before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
        text = self.lead + " The Knicks (12-12) are home. Boston beat Cleveland 110-100."

        def matches(story, revised=self.cutoff):
            return previews.msn_fixture(self.game, "", story, before, fixtures, revised)

        self.assertTrue(matches(text))
        for old, new in (("110-100", "110-101"), ("Cleveland", "Philadelphia"),
                         ("Cleveland 110", "Cleveland.\nThe score was 110"), ("Boston beat", "Boston (16-7) beat")):
            self.assertFalse(matches(text.replace(old, new)))
        self.assertFalse(matches(text, stamp(prior["scheduled_start_utc"])))
        next_game = game("next", "2024-12-16T20:00:00Z", "PHI", "BOS", home_score=115)
        fixtures[date(2024, 12, 16)] = [(notes.cutoff_of(next_game, CONFIG), next_game)]
        self.assertFalse(matches(text))
        fixtures = self.fixtures
        before = {("first", "away"): (0, 0), ("first", "home"): (1, 0)}
        self.assertFalse(matches(self.lead + " The Knicks (1-0) are home."))
        self.assertTrue(matches(self.lead + " Boston opens its season against the Knicks (1-0)."))

    def test_verified_archive_distinguishes_opponent_entering_record_from_result(self):
        scored = dict(self.game, home_score=95, away_score=103, home_record_before=(7, 16), away_record_before=(7, 17))
        for sentence in ("The Celtics have lost two in a row and are 7-17.",
                         "The Celtics are riding a two-game win streak and currently hold a 7-17 record.",
                         "Despite a poor overall record (7-17), the Celtics are improving.",
                         "The Celtics (7-17) face the Knicks.", "Boston (7-17) will face the Knicks."):
            self.assertFalse(articles.article_has_result(sentence, scored, check_attribution=True))
            self.assertTrue(articles.article_has_result(sentence, scored))
            for text in (sentence.replace("Celtics", "Knicks").replace("Boston", "New York"),
                         sentence + " New York fell to 7–17.",
                         sentence + " Tonight's victory over the Knicks was surprising."):
                self.assertTrue(articles.article_has_result(text, scored, check_attribution=True))
            self.assertTrue(articles.article_has_result(sentence, dict(scored, away_record_before=(9, 15)),
                                                        check_attribution=True))

    def test_espn_wire_preview_isolates_the_signed_story_and_requires_a_pregame_capture(self):
        url = "http://espn.go.com/nba/preview?gameId=400123456"
        fixture = dict(self.game, game_id="espn:400123456")
        games = {self.cutoff.date(): [(self.cutoff, fixture)]}
        page = ('<title>Boston Celtics vs. New York Knicks - Preview - December 17, 2024 - ESPN</title>'
                f'<link rel="canonical" href="{url}"/><p>Adjacent live scores</p>'
                '<h2>Celtics-Knicks&nbsp;Preview</h2><cite class="source">STATS LLC</cite></div></div>'
                f'<p><p>{self.lead}</p><p>Boston will rely on <a href="/players">its guards</a>.</p></p>'
                '</div><div class="bg-opaque mod-outbrain mod-no-border"><p>Unrelated headlines</p></div>')

        def parse(body=page, minute="00", url=url, before=None):
            raw = body.encode("cp1252")
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(),
                        replay_url=f"https://web.archive.org/web/2024121723{minute}00id_/" + url,
                        memento_datetime=f"Tue, 17 Dec 2024 23:{minute}:00 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.espn_wire_preview(raw, meta, games, before)

        match, row = parse()
        self.assertEqual(match, fixture)
        self.assertEqual(row["text"], self.lead + "\nBoston will rely on its guards.")
        for phrase in ("their odds of catching Indiana for the No. 1 spot", "he apologized via Twitter",
                       "the coach told NBA.com", "other top picks", "they need more from him"):
            self.assertIn(phrase, parse(page.replace("Boston will", phrase + ". Boston will"))[1]["text"])
        for phrase in ("latest odds", "follow us on Twitter", "ESPN.com", "other top picks and betting lines"):
            self.assertIsNone(parse(page.replace("Boston will", phrase + ". Boston will")))
        old = '<meta charset=utf-8>' + page.replace("will rely", "will … rely")
        self.assertIn("will … rely", parse(old)[1]["text"])
        self.assertIsNone(parse(old.replace("…", "é")))
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertIsNone(parse(minute="01"))
        for old, new in (("400123456", "400123457"), ("December 17", "December 18"),
                         ("Celtics-Knicks", "Knicks-Celtics"), ("STATS LLC", "Staff"),
                         ("guards", "<script>score</script>"), ("</p></p>", "</p>")):
            self.assertIsNone(parse(page.replace(old, new)), old)
        ap = page.replace("STATS LLC", "").replace("<p><p>", "<p><p>NEW YORK (AP) -- ")
        ap = ap.replace("</p></p>", "</p><p>---</p><p>Follow the reporter on Twitter</p></p>")
        self.assertEqual(parse(ap)[1]["text"], "NEW YORK (AP) -- " + row["text"])
        before = {(fixture["game_id"], "home"): (12, 5), (fixture["game_id"], "away"): (11, 6)}
        feature = ap.replace(self.lead, "Knicks (12-5) " + "defense " * 200 + "Boston (11-6) visits Tuesday.")
        self.assertIsNotNone(parse(feature, before=before))
        self.assertIsNone(parse(feature.replace("11-6", "11-7"), before=before))
        self.assertIsNone(parse(feature.replace("Tuesday", "Wednesday"), before=before))
        slug = url.split("?")[0] + "/_/id/400123456/gameId/400123456/boston-celtics-vs-new-york-knicks"
        extended = page.replace(url, slug) + "<div><p>Unrelated betting panel</p></p></div>"
        self.assertEqual(parse(extended)[1]["text"], row["text"])
        self.assertEqual(parse(extended, url=slug)[1]["text"], row["text"])
        self.assertIsNone(parse(extended.replace("celtics-vs", "nets-vs")))
        self.assertIsNone(parse(extended.replace("/id/400123456/", "/id/400123457/")))
        earlier = page.replace('</div><div class="bg-opaque mod-outbrain mod-no-border">',
                               '<!-- begin sp links --><h2>Share ESPN with your friends</h2>')
        self.assertEqual(parse(earlier)[1]["text"], row["text"])

    def test_unsigned_espn_preview_needs_review_both_records_and_both_previous_results(self):
        fixture = dict(self.game, game_id="espn:400123456")
        prior = [game("a", "2024-12-15T22:00:00Z", "BOS", "CLE"),
                 game("b", "2024-12-15T23:00:00Z", "PHI", "NYK", home_score=99, away_score=98)]
        before = notes.records_before([*prior, fixture], standings=True)
        games = {self.cutoff.date(): [(self.cutoff, fixture)],
                 date(2024, 12, 15): [(notes.cutoff_of(g, CONFIG), g) for g in prior]}
        url = "http://espn.go.com/nba/preview?gameId=400123456"
        first = "The Celtics (1-0) will visit New York after beating Cleveland 110-100."
        second = "The Knicks (0-1) lost 99-98 to Philadelphia despite contributions from both draft picks."

        def parse(line, reviewed=True):
            raw = ('<title>Boston Celtics vs. New York Knicks - Preview - December 17, 2024 - ESPN</title>'
                   f'<link rel="canonical" href="{url}"/><meta property="og:site_name" content="ESPN.com">'
                   f'<h2>Celtics-Knicks&nbsp;Preview</h2><p><p>{first}</p><p>{line}</p></p>'
                   '</div><div class="bg-opaque mod-outbrain mod-no-border"></div>').encode()
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(),
                        replay_url="https://web.archive.org/web/20241217220000id_/" + url,
                        memento_datetime="Tue, 17 Dec 2024 22:00:00 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            if reviewed:
                meta["review"] = dict(game_id=fixture["game_id"], paragraphs=2,
                                      text_sha256=previews.digest((first + "\n" + line).encode()))
            return previews.espn_wire_preview(raw, meta, games, before)

        self.assertEqual(parse(second)[1]["publisher"], "ESPN")
        self.assertIsNone(parse(second, reviewed=False))
        for old, new in (("99-98", "100-98"), ("Philadelphia", "Cleveland"), ("(0-1)", "(1-0)"),
                         ("(0-1)", ""), ("draft picks", "betting picks")):
            self.assertIsNone(parse(second.replace(old, new)), old)

    def test_espn_article_checks_the_game_clock_and_stops_before_the_footer(self):
        url = "http://scores.espn.go.com/nba/preview?gameId=400123456"
        fixture = dict(self.game, game_id="espn:400123456")
        games = {self.cutoff.date(): [(self.cutoff, fixture)]}
        page = ('<meta charset=utf-8><title>Boston Celtics vs New York Knicks - Preview</title>'
                f'<link rel="canonical" href="{url}"/><p>Live scores</p>'
                '<article class="article" data-id="nbaid400123456" data-behavior="story_scroll story_progress" '
                'data-src="/nba/preview?gameId=400123456"><header class="article-header">'
                '<h1>Celtics-Knicks Preview</h1></header>'
                '<div class="dateWrapper" data-behavior="date_time" data-date="2024-12-18T00:00:00Z">'
                '<span class="time" data-dateFormat="time1">7:00 PM ET</span></div>'
                '<div class="article-body"><div class="article-meta"><ul class="authors">'
                '<li><div class="author"><span>STATS LLC </span></div></li></ul></div>'
                '<ul><li>Video</li></ul>'
                f'<p>{self.lead}</p><p>Boston’s <a href="/player">guards</a> return.</p></div>'
                '<footer class="article-footer"><p>Extra scores</p></footer></article>')

        def parse(body, hour="22", minute="00", before=None):
            raw = body.encode()
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(),
                        replay_url=f"https://web.archive.org/web/20241217{hour}{minute}00id_/" + url,
                        memento_datetime=f"Tue, 17 Dec 2024 {hour}:{minute}:00 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.espn_wire_preview(raw, meta, games, before)

        self.assertEqual(parse(page)[1]["text"], self.lead + "\nBoston’s guards return.")
        dated = page.replace('class="dateWrapper" ', 'class="dateWrapper"  ').replace(
            '<span class="time"', '<span class="date" data-dateFormat="date8">12/17</span> - <span class="time"')
        self.assertEqual(parse(dated), parse(page))
        self.assertIsNone(parse(dated.replace("12/17", "12/18")))
        before = {(fixture["game_id"], "away"): (7, 3), (fixture["game_id"], "home"): (6, 4)}
        pacific = dated.replace("7:00 PM ET", "4:00 PM null")
        self.assertIsNone(parse(pacific, before=before))
        pacific = pacific.replace("Knicks will", "Knicks (6-4) will").replace("Celtics on", "Celtics (7-3) on")
        self.assertIn("Celtics (7-3)", parse(pacific, before=before)[1]["text"])
        self.assertIsNone(parse(pacific))
        for old, new in (("4:00 PM", "4:15 PM"), ("null", "ET"), ("6-4", "7-4"), ("7-3", "7-4"),
                         ("00:00:00Z", "00:15:00Z"), ("STATS LLC", "Staff")):
            self.assertIsNone(parse(pacific.replace(old, new), before=before))
        for old, new in (("7:00 PM", "7:30 PM"), ("00:00:00Z", "00:01:00Z"), ("STATS LLC", "Staff"),
                         ("nbaid400123456", "nbaid400123450"), ("Celtics-Knicks", "Knicks-Celtics"),
                         ("/nba/preview?", "/nba/recap?"), ("article-footer", "other-footer"),
                         ("return.", 'return.<div id="score">113-99</div>')):
            self.assertIsNone(parse(page.replace(old, new)), old)

        header = ('<span class="timestamp" data-behavior="date_time" data-date="2024-12-17T15:00:02Z">'
                  '10:00 AM ET</span><ul class="authors"></ul>')
        start = page.split('<div class="dateWrapper"')[0].replace(
            "Boston Celtics vs New York Knicks - Preview", "Celtics vs. Knicks - Game Preview - December 17, 2024 - ESPN")
        visible = start + '<div class="article-body"><div class="article-meta">' + header + page.split("</li></ul>", 1)[1]
        meta = ('espn.gamepackage.gameId = "400123456"; espn.gamepackage.type = "preview"; '
                'espn.gamepackage.timestamp = "2024-12-18T00:00Z"; espn.gamepackage.status = "pre"; '
                'espn.gamepackage.data = ')
        item = dict(gameId="400123456", type="Preview", source="STATS LLC", headline="Celtics-Knicks Preview",
                    published="2024-12-17T15:00:01Z", lastModified="2024-12-17T15:00:02Z",
                    story=self.lead + "\n\nBoston’s guards return.")
        package = visible + meta + json.dumps({"article": item})
        self.assertEqual(parse(package)[1]["published_utc"], stamp(item["published"]))
        row = parse(package, "23", "40")[1]
        self.assertEqual(row["evidence"], "publisher_revision")
        self.assertEqual(row["available_utc"], stamp(item["lastModified"]))
        self.assertIsNone(parse(page, "23", "40"))
        self.assertIsNone(parse(package.replace("15:00:02", "23:00:01"), "23", "40"))
        self.assertIsNone(parse(package.replace('"pre"', '"in"'), "23", "40"))
        self.assertIsNone(parse(package.replace('"pre"', '"post"')))
        self.assertIsNone(parse(package.replace("15:00:02", "22:00:01")))
        for changes in (dict(gameId="400123457"), dict(type="Recap"), dict(story="An unrelated article."),
                        dict(source=""), dict(published="2024-12-17T15:00:03Z")):
            self.assertIsNone(parse(visible + meta + json.dumps({"article": dict(item, **changes)})))

        signed = visible.replace('<ul class="authors"></ul>', '<ul class="authors"><li><div class="author">'
                                 '<span>Associated Press </span></div></li></ul>').replace(
                                     '</p></div><footer', '</p><p>--Field Level Media</p></div><footer')
        record = dict(item, source="Associated Press", story=item["story"] + "\n\n--Field Level Media")
        edition = signed + meta + json.dumps({"article": record})
        row = parse(edition)[1]
        self.assertEqual(row["publisher"], "Field Level Media")
        self.assertEqual(row["text"], self.lead + "\nBoston’s guards return.")
        self.assertIsNone(parse(edition.replace("--Field Level Media", "--Other")))
        self.assertIsNone(parse(edition.replace("Associated Press", "Other", 1)))
        direct = edition.replace("Associated Press", "Field Level Media").replace("15:00:02", "15:00:01", 1)
        self.assertEqual(parse(direct, "23", "40")[1]["available_utc"], stamp(item["lastModified"]))
        self.assertIsNone(parse(direct.replace("15:00:02", "23:00:01"), "23", "40"))

    def test_espn_capsule_checks_the_canonical_id_both_clocks_and_teams(self):
        url = "https://www.espn.com/nba/preview/_/gameId/400123456"
        fixture = dict(self.game, game_id="espn:400123456")
        games = {self.cutoff.date(): [(self.cutoff, fixture)]}
        records = {("espn:400123456", "home"): (11, 4), ("espn:400123456", "away"): (12, 3)}
        text = ("Boston Celtics (12-3) vs. New York Knicks (11-4) New York; Tuesday, 7 p.m. EST "
                "BOTTOM LINE: Boston visits New York.")
        story = text + " ------ The Associated Press created this story using Data Skrive."
        item = dict(gameId="400123456", type="Preview", source="Data Skrive", headline="Boston visits New York",
                    published="2024-12-17T15:00:01Z", lastModified="2024-12-17T15:00:02Z", story=story)
        page = (f'<meta charset=utf-8><link rel="canonical" href="{url}"/>'
                '<title>Celtics vs. Knicks - Game Preview - December 17, 2024 - ESPN</title>'
                '<article class="article" data-id="400123456" data-behavior="story_scroll story_progress" '
                'data-src="/nba/preview?gameId=400123456"><header class="article-header">'
                '<h1>Boston visits New York</h1></header><div class="article-body">'
                '<span class="timestamp" data-behavior="date_time" data-date="2024-12-17T15:00:01Z"></span>'
                '<ul class="authors"><li><div class="author"><span>Data Skrive </span></div></li></ul>'
                f'<p>{story}</p></div><footer class="article-footer">Unrelated scores</footer></article>'
                'espn.gamepackage.gameId = "400123456"; espn.gamepackage.type = "preview"; '
                'espn.gamepackage.timestamp = "2024-12-18T00:00Z"; espn.gamepackage.status = "pre"; '
                'espn.gamepackage.data = ' + json.dumps({"article": item}))

        def parse(body):
            raw = body.encode()
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(),
                        replay_url=f"https://web.archive.org/web/20241217234000id_/{url}",
                        memento_datetime="Tue, 17 Dec 2024 23:40:00 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.espn_wire_preview(raw, meta, games, records)

        _, row = parse(page)
        self.assertEqual(row["publisher"], "Associated Press")
        self.assertEqual(row["available_utc"], stamp(item["lastModified"]))
        self.assertEqual(row["text"], text)
        for old, new in ((url, url[:-1] + "7"), ("15:00:02", "23:00:01"), ("11-4", "10-4"),
                         ("7 p.m.", "8 p.m."), ("The Associated Press", "An editor")):
            self.assertIsNone(parse(page.replace(old, new)), old)
        self.assertIsNone(parse(page.replace("Boston visits New York.", "Other story.", 1)))
        hero = page.replace("Data Skrive", "HERO Sports").replace(
            "using HERO Sports.", "using technology provided by Data Skrive and data from Sportradar.")
        self.assertEqual(parse(hero), parse(page))
        self.assertIsNone(parse(hero.replace("Data Skrive", "another provider")))
        self.assertIsNone(parse(hero.replace("7 p.m.", "8 p.m.")))

    def test_game_tracker_requires_a_timed_archive_and_complete_identified_wire_story(self):
        url = "http://www.cbssports.com/nba/gametracker/preview/NBA_20241217_BOS@NY"
        page = ('<title>NBA Preview - Boston Celtics at New York Knicks - Dec 17, 2024 - CBSSports.com </title>'
                '<time class="gameTime"><b>Time:</b> 07:00 P.M. EST</time><div><div class="storyCopy">'
                f'<!-- T1234 for NBA_20241217_BOS@NY --><p>{self.lead}</p><p>Boston’s guards return.</p>'
                '</div></div><i>Copyright 2024 by STATS LLC.</i><p>Other games</p>')

        def parse(body=page, minute="00", **changes):
            raw = body.encode("cp1252")
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(),
                        replay_url=f"https://web.archive.org/web/2024121723{minute}00id_/" + url,
                        memento_datetime=f"Tue, 17 Dec 2024 23:{minute}:00 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.cbs_preview(raw, meta | changes, self.fixtures)

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertEqual(row["text"], self.lead + "\nBoston’s guards return.")
        tagged = page.replace("Boston’s guards", '<team idref="32">Boston</team>’s '
                              '<player idref="9"><player idref="10">guards</player></player>')
        self.assertEqual(parse(tagged)[1]["text"], row["text"])
        self.assertIsNone(parse(tagged.replace('idref="9"', 'href="other"')))
        links = (f'<meta property="og:url" content="{url}"><link rel="canonical" href="{url}">'
                 '<meta name="vr:content_id" content="NBA_20241217_BOS@NY">')
        alternate = links + (page.replace("07:00 P.M.", "7:00 PM")
                             .replace('storyCopy"><!-- T1234 for NBA_20241217_BOS@NY -->',
                                      'storyCopy" itemprop="articleBody">')
                             .replace('</p></div></div><i>', '</p><p><i>')
                             .replace('</i>', '</i></p></div></div>'))
        self.assertEqual(parse(alternate)[1]["text"], row["text"])
        for term in ("og:url", "canonical", "vr:content_id", "7:00 PM", "articleBody", "STATS LLC"):
            self.assertIsNone(parse(alternate.replace(term, "Other")))
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertIsNone(parse(minute="01"))
        self.assertIsNone(parse(replay_url=None))
        for term in ("BOS@NY", "07:00", "Dec 17", "STATS LLC", "Boston Celtics at", "</p></div>"):
            self.assertIsNone(parse(page.replace(term, "Wrong")))
        with self.assertRaises(ValueError):
            parse(cdx_digest="unrelated capture")

    def test_archived_field_level_preview_requires_the_capture_and_excludes_the_scoreboard(self):
        url = "https://www.cbssports.com/nba/gametracker/preview/NBA_20241217_BOS@NY/"
        tip = int(self.cutoff.timestamp()) + 3600
        page = (f'<link rel="canonical" href="{url}">'
                '<title>Boston Celtics vs. New York Knicks Live Score and Stats - '
                'December 17, 2024 Gametracker - CBSSports.com</title>'
                f"""<div class="gametime" data-format-datetime='{{"value": "{tip}", "format": "h:mmA"}}'></div>"""
                '<p>Scoreboard</p><div id="preview-container">'
                '<h1 class="article-headline">Knicks prepare for Boston</h1>'
                '<ul><li class="author-name"><span>FLM</span></li>'
                f'<li class="date-published" data-timestamp="{tip - 7200}">Dec 17, 2024</li></ul>'
                f'<div class="Article-bodyContent"><p>{self.lead}</p>'
                '<div class="ad-pos-div"></div><p>Boston plans a change.</p>'
                '<p>--Field Level Media</p><div class="shortcode marker"><p class="StatsincCopyright">'
                'Copyright 2024 STATS LLC and Associated Press.</p></div></div></div>'
                '<div id="recap-container"><p>Final score</p></div>')

        def parse(body=page, minute="00"):
            raw = body.encode()
            meta = dict(url=url, retrieved_at_utc=self.received.isoformat(),
                        replay_url=f"https://web.archive.org/web/2024121723{minute}00id_/" + url,
                        memento_datetime=f"Tue, 17 Dec 2024 23:{minute}:00 GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.cbs_preview(raw, meta, self.fixtures)

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertEqual(row["available_utc"], self.cutoff)
        self.assertEqual(row["publisher"], "Field Level Media")
        self.assertEqual(row["text"], self.lead + "\nBoston plans a change.")
        self.assertEqual(parse(page.replace("Scoreboard", "110-100").replace("Final score", "120-98"))[1], row)
        self.assertEqual(parse(page.replace("--Field Level", "-Field Level"))[1], row)
        tsx = page.partition("<p>--Field")[0].replace("FLM", "STATS TSX") + "<p><i>Copyright 2024 by STATS.</i></p>"
        self.assertEqual(parse(tsx)[1], dict(row, publisher="STATS TSX"))
        self.assertIsNone(parse(tsx.replace("STATS TSX", "FLM")))
        for case in ("win", "loss"):
            projected = f"<p>A {case} against the Celtics would place the Knicks at 30-8.</p>"
            self.assertEqual(parse(page.replace("<p>--Field", projected + "<p>--Field"))[1], row)
        self.assertIn("30-8", parse(page.replace("a change.", "a change at 30-8."))[1]["text"])
        self.assertIsNone(parse(minute="01"))
        self.assertIsNone(parse(page.replace(str(tip - 7200), str(tip - 2400))))
        self.assertIsNone(parse(page.replace('ad-pos-div">', 'ad-pos-div">Sponsored content')))
        for term in (str(tip), "BOS@NY", "Dec 17", "FLM", "--Field Level Media",
                     "Copyright 2024", "Boston Celtics vs.", "preview-container", "</p><div class=\"ad-pos-div"):
            self.assertIsNone(parse(page.replace(term, "Wrong")), term)

    def test_yahoo_stats_checks_the_footer_clock_and_drops_the_postgame_gallery(self):
        url = "http://sports.yahoo.com/nba/preview?gid=2024121718"
        clock = "Dec 17, 3:32 pm EST"
        page = (f'<link rel="canonical" href="{url}" /><title>Celtics-Knicks Preview - NBA - Yahoo Sports</title>'
                '<div id="ysp-reg-gamenews-byline"> <div class="bd"> <cite>By A WRITER, STATS Editor</cite> '
                f'<span>{clock}</span> <span>Tipoff: 7:00 pm EST Tue Dec 17, 2024</span> </div> </div> '
                f'<div id="copy"> <div class="body_copy"> <p>{self.lead}</p> '
                '<div id="sidebar"> <div id="leadphoto">Photo taken after the final buzzer.</div> </div> '
                f'<p>Boston is healthy.</p> <div class="foot"> <div class="updated">Updated {clock}</div>')

        def parse(markup=page):
            return previews.yahoo_story(markup, previews.YAHOO_GAME.fullmatch(url), self.received, self.fixtures)

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertEqual(row["text"], self.lead + "\nBoston is healthy.")
        self.assertEqual(row["available_utc"], stamp("2024-12-17T20:32:59.999999Z"))
        self.assertEqual(parse(page.replace("final buzzer", "win by 30")), (match, row))
        for before, after in (("Updated Dec 17", "Updated Dec 18"), ("7:00 pm", "7:30 pm"),
                              ("EST", "EDT"), ("121718", "121702"), ("STATS", "Guest"),
                              ('id="sidebar"', 'id="unknown"'), ("Celtics-Knicks", "Knicks-Celtics"),
                              ("3:32 pm", "6:00 pm"), ("Dec 17, 3:32 pm EST", "Dec 17, 2024")):
            self.assertIsNone(parse(page.replace(before, after)), before)

    def test_yahoo_previous_day_edition_requires_both_records_and_intact_page(self):
        url = "http://sports.yahoo.com/nba/preview?gid=2024121718"
        story = "http://sports.yahoo.com/news/celtics-knicks-preview-223344555--nba.html"
        issued = "Monday, Dec 16, 2024"
        first = "Boston (16-8) visits the Knicks (12-12) on Tuesday."
        second = " ".join(["The Celtics will have to defend the perimeter in New York."] * 24)
        page = (f'<title>NBA - Yahoo Sports</title><link rel="canonical" href="{story}">'
                f'<meta property="og:url" content="{story}"><meta property="og:title" content="Celtics-Knicks Preview">'
                '<a href="http://sports.yahoo.com/nba/boston-celtics-new-york-knicks-2024121718/" >Box Score</a>'
                '<div id="ysp-reg-gamenews-byline"> <div class="bd"> <cite>A WRITER (STATS Writer)</cite> '
                f'<span>{issued}</span> <span>Tipoff: 7:00 pm EST Tue Dec 17, 2024</span> </div> </div> '
                f'<div id="copy"> <div class="body_copy"> <p>{first}</p> '
                '<div id="sidebar"> <div class="skinny"> </div> <div id="sky"> <!-- ESI ad insert: SKY-->'
                '<div>Ad</div><!-- ESI ad insert finished --></div> </div> '
                f'<p></p> <p>{second}</p> <div class="foot"> <div class="updated">Updated {issued}</div>'
                '</body></html><!-- sports:myservice-us:0:Success --> <!-- cache --> <!-- ad prefetch pagecsc setting -->')
        before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
        review = dict(update_day="2024-12-16", game_id="first", text_sha256=previews.digest(f"{first}\n{second}".encode()))

        def parse(markup=page, records=before, **changes):
            raw = markup.encode()
            meta = dict(url=url, review=review, retrieved_at_utc="2026-12-19T00:00:00Z", filename="crawl-data/item",
                        warc_url="https://data.commoncrawl.org/crawl-data/item", offset="1", warc_offset=1,
                        length="500", warc_length=500, warc_truncated="length",
                        warc_date="2025-01-05T12:00Z", timestamp="20250105120000",
                        digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            return previews.stats_preview(raw, meta | changes, self.fixtures, records)

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertIsNone(row["published_utc"])
        self.assertEqual(row["evidence"], "publisher_date_bound")
        self.assertEqual(row["available_utc"], stamp("2024-12-17T12:00Z"))
        self.assertEqual(row["text"], first + "\n" + second)
        self.assertEqual(parse(page.replace(">Ad<", ">Final: 112-97<")), (match, row))
        for old, new in (("121718/", "121717/"), ("Updated Monday", "Updated Tuesday"),
                         (issued, "Tuesday, Dec 17, 2024"), ("celtics-knicks-preview", "celtics-jazz-preview"),
                         ("perimeter", "paint"), ("ESI ad insert finished", "unknown")):
            self.assertIsNone(parse(page.replace(old, new)), old)
        self.assertIsNone(parse(records={("first", "home"): (12, 12)}))
        self.assertIsNone(parse(records=before | {("first", "away"): (17, 8)}))
        self.assertIsNone(parse(review=None))
        self.assertIsNone(parse(review=review | {"game_id": "second"}))
        with self.assertRaises(ValueError):
            parse(page.partition("</body>")[0])
        with self.assertRaises(ValueError):
            parse(digest="mismatched payload")

    def test_archived_stats_preview_checks_fixture_revision_and_excludes_the_news_rail(self):
        url = "http://scores.ottawasun.com/nba/preview.asp?g=2024121718&home=18&vis=2"
        page = ('<div id="shsPreview"><p class="shsHeadline">Celtics-Knicks Preview</p>'
                '<div class="shsBulletList"><h2>Boston Celtics at New York Knicks</h2>'
                '<li class="shsBullet shsBullet1">Boston matches up well on defense.</li></div>'
                '<div class="shsHeadlineList"><h2>NBA Headlines</h2><li>Other game recap</li></div>'
                f'<p class="shsParagraph1" style="">{self.lead}</p>'
                '<p id="shsStoryDate">Updated December 16, 2024</p>'
                '<p class="shsParagraph2">Unrelated scores</p></div>')

        def parse(markup=page, source=url, *, encoded=False, late=False, **changes):
            raw = markup if isinstance(markup, bytes) else markup.encode()
            if encoded:
                raw = gzip.compress(raw)
            timestamp = "230001" if late else "160000"
            clock = "23:00:01" if late else "16:00:00"
            meta = dict(url=source, replay_url=f"https://web.archive.org/web/20241217{timestamp}id_/" + source,
                        retrieved_at_utc=self.received.isoformat(), memento_datetime=f"Tue, 17 Dec 2024 {clock} GMT",
                        cdx_digest=base64.b32encode(hashlib.sha1(raw).digest()).decode())
            before = {("first", "away"): (16, 8), ("first", "home"): (12, 12)}
            return previews.stats_preview(raw, meta | changes, self.fixtures, before)

        match, row = parse()
        self.assertEqual(match, self.game)
        self.assertEqual(row["available_utc"], stamp("2024-12-17T16:00:00Z"))
        self.assertEqual(row["text"], "Boston matches up well on defense.\n" + self.lead)
        review = dict(game_id=self.game["game_id"], passage=self.lead)
        self.assertEqual(parse(review=review)[1]["text"], self.lead)
        for change in (dict(game_id="another game"), dict(passage=self.lead[:-1])):
            with self.assertRaisesRegex(ValueError, "reviewed opening"):
                parse(review=review | change)
        self.assertEqual(parse(encoded=True)[1], row)
        self.assertIsNone(parse(late=True))
        self.assertIsNone(parse(replay_url=None))
        self.assertIsNone(parse(page.replace("Boston Celtics at New York Knicks", "New York Knicks at Boston Celtics")))
        self.assertIsNone(parse(page.replace("December 16", "December 15")))
        self.assertIsNone(parse(page.replace("shsParagraph1", "shsRecap1")))
        edition = page.replace("<h2>Boston Celtics at New York Knicks</h2>", "")
        self.assertIsNone(parse(edition))
        edition = edition.replace("December 16, 2024</p>", "December 16, 2024</p><!--TITLE TEAMS: Celtics v Knicks-->")
        self.assertEqual(parse(edition)[1], row)
        for host in ("scores.calgarysun", "scores.edmontonsun", "scores.winnipegsun", "hosted.stats"):
            source = url.replace("scores.ottawasun", host)
            self.assertEqual(parse(edition, source=source)[1]["url"], source)
        self.assertIsNone(parse(edition, source=url.replace("ottawasun", "unknown")))
        self.assertIsNone(parse(edition, source=url.split("&")[0]))
        self.assertIsNone(parse(edition.replace("Celtics v Knicks", "Knicks v Celtics")))
        self.assertIsNone(parse(edition.replace("Celtics-Knicks", "Home team")))
        for source in (url + "&final=true", url.replace("vis=2", "vis=4"), url.replace("1718", "1818"),
                       url.replace("1718", "1702"), url.replace("home=18", "home=2")):
            self.assertIsNone(parse(source=source))
        with self.assertRaises(ValueError):
            parse(cdx_digest="unrelated capture")

        lead = "(AP) -- " + self.lead + " Boston (16-8) visits the Knicks (12-12)."
        details = " ".join(["Both clubs have rebounded well and forced more turnovers."] * 25)
        text = lead + "\n" + details
        story = edition.replace(self.lead, lead + '</p><p class="shsParagraph2">' + details)
        short_title = story.replace("Celtics-Knicks Preview", "Knicks seek another victory")
        no_comment = story.replace("<!--TITLE TEAMS: Celtics v Knicks-->", "")
        for variant in (short_title, no_comment):
            self.assertEqual(parse(variant)[1]["text"], text)
            for old, new in (("16-8", "15-9"), ("Tuesday", "Wednesday"),
                             ("shsParagraph2", "shsParagraph3"), ("shsHeadlineList", "shsBoxScore")):
                self.assertIsNone(parse(variant.replace(old, new)))
            self.assertIsNone(parse(variant, source=url.split("&")[0]))
            self.assertIsNone(parse(variant, late=True))
        self.assertIsNone(parse(no_comment.replace("Celtics-Knicks Preview", "Knicks seek another victory")))
        self.assertIsNone(parse(short_title.replace("Celtics v Knicks", "Knicks v Celtics")))
        proof = dict(game_id=self.game["game_id"], update_day="2024-12-16", text_sha256=previews.digest(text.encode()))
        link = url + "&final=true"
        _, bounded = parse(story, source=link, late=True, review=proof)
        self.assertEqual(bounded["text"], text)
        self.assertEqual(bounded["available_utc"], stamp("2024-12-17T12:00:00Z"))
        self.assertEqual(bounded["evidence"], "publisher_date_bound")
        self.assertIsNone(bounded["published_utc"])
        # The result widget is outside the article and may only be
        # discarded when the older story has its own bound and digest.
        panel = ('<!--FINAL--><div id="shsMastheadScoreboard"><div class="shsScoreBoard">'
                 'Knicks 118, Celtics 110</div><div class="shsLiveNav"><ul><li>'
                 '<a href="/nba/boxscore.asp?gamecode=2024121718&amp;home=18&amp;vis=2&amp;final=true">'
                 'Box</a></li></ul></div></div>')
        full = story.replace('<p class="shsHeadline">', panel + '\n<p class="shsHeadline">').replace(
            'shsParagraph2">', 'shsParagraph2" style="">')
        locked = proof | dict(story_only=True)
        self.assertEqual(parse(full, source=link, late=True, review=locked)[1], bounded)
        changed = full.replace("Knicks 118, Celtics 110", "Knicks 90, Celtics 91")
        self.assertEqual(parse(changed, source=link, late=True, review=locked)[1], bounded)
        short = link.partition("&home=")[0]
        short_row = dict(bounded, url=short, article_id=short)
        self.assertEqual(parse(changed, source=short, late=True, review=locked)[1], short_row)
        self.assertIsNone(parse(story, source=short, late=True, review=proof))
        for term in ("home=18", "vis=2", "gamecode=2024121718", "Celtics v Knicks"):
            self.assertIsNone(parse(full.replace(term, "Other"), source=short, late=True, review=locked), term)
        self.assertEqual(parse(full.encode() + b"\xa9", source=link, late=True, review=locked)[1], bounded)
        self.assertIsNone(parse(page.encode().replace(b"Boston", b"Bost\xa9n")))
        self.assertIsNone(parse(full, source=link, late=True, review=proof))
        self.assertIsNone(parse(full, review={"story_only": True}))
        self.assertIsNone(parse(story, source=link, late=True, review=locked))
        for bad in (full.replace("vis=2", "vis=4"), full.replace("December 16", "December 17"),
                    full.replace("<!--FINAL-->", ""), full.replace("shsLiveNav", "shsPreview"),
                    full.replace("Both clubs", "Knicks 118, Celtics 110", 1),
                    full.replace('<p class="shsParagraph2"', '<span>Scores</span><p class="shsParagraph2"'),
                    full.replace("shsHeadlineList", "shsScoreBoard")):
            self.assertIsNone(parse(bad, source=link, late=True, review=locked))
        for old, new in (("December 16", "December 17"), ("shsParagraph2", "shsParagraph3"),
                         ("shsBulletList", "shsMastheadScoreboard"), ("Boston (16-8)", "Boston (16-7)"),
                         ("TITLE TEAMS", "NO TEAMS"), ("shsHeadlineList", "shsRecap")):
            self.assertIsNone(parse(story.replace(old, new), source=link, late=True, review=proof))
        self.assertIsNone(parse(story, source=link, late=True, review=proof | dict(update_day="2024-12-17")))
        self.assertIsNone(parse(story, source=link, late=True))
        dateline = "NEW YORK (AP) - "
        news = story.replace("(AP) -- ", dateline)
        credit = proof | dict(text_sha256=previews.digest(text.replace("(AP) -- ", dateline).encode()))
        self.assertTrue(parse(news, source=link, late=True, review=credit))

        headline = "Knicks look for a third win against Celtics"
        column = story.replace("Celtics-Knicks Preview", headline).replace("(AP) -- ", "")
        feature = dict(proof, headline=headline, text_sha256=previews.digest(text.removeprefix("(AP) -- ").encode()))
        self.assertTrue(parse(column, source=link, late=True, review=feature))
        self.assertIsNone(parse(column, source=link, late=True, review=feature | dict(headline="Another title")))
        short = headline.removesuffix(" against Celtics")
        self.assertIsNone(parse(column.replace(headline, short), source=link, late=True,
                                review=feature | dict(headline=short)))
        opening = text.removeprefix("(AP) -- ").splitlines()[0]
        receipt = feature | dict(headline=short, passage=opening)
        self.assertTrue(parse(column.replace(headline, short), source=link, late=True, review=receipt))
        self.assertIsNone(parse(column.replace(headline, short), source=link, late=True,
                                review=receipt | dict(passage=self.lead)))
        lead = "The visiting Celtics hope to end the Knicks' streak Tuesday."
        signed = lead + "\n--Field Level Media"
        self.assertTrue(previews.stats_column(self.game, headline, signed, feature))
        self.assertFalse(previews.stats_column(self.game, headline, lead, feature))
        self.assertFalse(previews.stats_column(self.game, headline, signed.replace("Tuesday", "Friday"), feature))

    def test_archived_new_orleans_tricode_is_specific_to_hornets_season(self):
        fixture = dict(self.game, season=2012, game_date_et="2012-11-20", scheduled_start_utc="2012-11-21T01:00Z",
                       home_abbr="NOP", home_team="New Orleans Hornets")
        page = (b'<title>Celtics at Hornets - November 20, 2012 - Game Preview, Scores</title>'
                b'<div id="nbaGIPreview"><h3>Celtics-Hornets Preview</h3>'
                b'<p>New Orleans Hornets will host the Boston Celtics.</p></div>')
        url = "http://www.nba.com:80/games/20121120/BOSNOH/gameinfo.html"
        meta = dict(url=url, replay_url="https://web.archive.org/web/20121120160000id_/" + url,
                    retrieved_at_utc="2026-11-25T00:00Z", memento_datetime="Tue, 20 Nov 2012 16:00:00 GMT",
                    cdx_digest=base64.b32encode(hashlib.sha1(page).digest()).decode())

        def parse(**overrides):
            return previews.league_story(page, meta, {"20121120/BOSNOP": fixture | overrides})

        self.assertEqual(parse()[0], fixture)
        self.assertEqual(parse()[1]["url"], url)
        self.assertIsNone(parse(season=2013))
        self.assertIsNone(parse(home_team="Charlotte Hornets"))

    def test_archived_game_tabs_require_a_matching_dated_preview_and_original_bytes(self):
        code = "20241217/BOSNYK"
        url = f"http://www.nba.com:80/games/{code}/gameinfo.html"
        page = ('<title>Celtics at Knicks - December 17, 2024 - Game Preview, Scores</title>'
                '<div id="nbaGIPreview"><h3>Celtics-Knicks Preview</h3><h4>Posted December 16</h4>'
                f'<p>{self.lead}</p></div><div><p>Recap and unrelated scores</p></div>')
        meta = dict(url=url, replay_url="https://web.archive.org/web/20241217160000id_/" + url,
                    retrieved_at_utc="2026-11-25T00:00Z", memento_datetime="Tue, 17 Dec 2024 16:00:00 GMT")

        def parse(markup, **changes):
            raw = markup.encode()
            digest = base64.b32encode(hashlib.sha1(raw).digest()).decode()
            return previews.league_story(raw, dict(meta, cdx_digest=digest) | changes, {code: self.game})

        fixture, row = parse(page)
        self.assertEqual(fixture, self.game)
        self.assertEqual(row["text"], self.lead)
        self.assertEqual(row["available_utc"], stamp("2024-12-17T16:00Z"))
        for suffix in ("?", "?ls=iref:nbahpt6c", "?ls=iref%3Anbahpt6b&left=true", "?ls=slt&ls=iref:nbahpt13a"):
            _, tagged = parse(page, url=url + suffix, replay_url=meta["replay_url"] + suffix)
            self.assertEqual((tagged["text"], tagged["url"]), (row["text"], url + suffix))
        self.assertIsNone(parse(page, url=url + "?tab=recap"))
        with self.assertRaises(ValueError):
            parse(page, url=url + "?")
        self.assertIsNone(parse(page, replay_url=None))
        self.assertIsNone(parse(page.replace("December 17", "December 16")))
        self.assertIsNone(parse(page.replace("Celtics-Knicks", "Celtics-Bulls")))
        self.assertIsNone(parse(page + page))
        with self.assertRaises(ValueError):
            parse(page, cdx_digest="wrong")
        warc = dict(replay_url=None, filename="crawl-data/example.warc.gz",
                    warc_url="https://data.commoncrawl.org/crawl-data/example.warc.gz",
                    offset="12", length="400", warc_offset=12, warc_length=400, warc_truncated=None,
                    warc_date="2024-12-17T13:00Z", timestamp="20241217130000",
                    digest=base64.b32encode(hashlib.sha1(page.encode()).digest()).decode())
        _, row = parse(page, **warc)
        self.assertEqual(row["evidence"], "common_crawl")
        self.assertEqual(row["available_utc"], stamp(warc["warc_date"]))
        for changes in (dict(warc_offset=0), dict(warc_length=41), dict(filename="crawl-data/different.warc.gz"),
                        dict(warc_truncated="length"), dict(digest="wrong"), dict(timestamp="20241217140000")):
            with self.assertRaises(ValueError):
                parse(page, **(warc | changes))

    def test_cleveland_preview_matches_both_lineups_and_game_number(self):
        cavs = game("first", "2024-12-18T00:00:00Z", "CLE", "BOS", date="2024-12-17")
        fixtures = {date(2024, 12, 17): [(self.cutoff, cavs)]}
        records = {("first", "home"): (12, 3), ("first", "away"): (11, 4)}
        meta = dict(url=previews.FOX_OTHER + "cavaliers-12-3-vs-celtics-11-4-game-16",
                    retrieved_at_utc=self.received.isoformat())
        headline = "Cavaliers (12-3) vs. Celtics (11-4)"
        lineup = "C – One; PF – Two; SF – Three; SG – Four; PG – Five. Coach: Smith."
        notes_text = "Both teams will rely on scoring in the paint. " * 12
        body = ("OPENING TIPBoth teams will play tonight.VENUEQuicken Loans Arena"
                "TIP-OFF7 p.m. ESTTELEVISIONFOX Sports Ohio HD"
                f"PROJECTED STARTERSCavs{lineup}Celtics{lineup}NOTABLE{notes_text}Follow Sam Amico on Twitter")
        item = dict(headline=headline + " - Game #16", articleBody=body,
                    datePublished="2024-12-17T14:00:00Z", dateModified="2024-12-17T15:00:00Z")

        def parse(**changes):
            return previews.cleveland_preview(item | changes, meta, fixtures, records)

        match, row = parse()
        self.assertEqual(match, cavs)
        self.assertIn("Celtics\nC – One", row["text"])
        self.assertNotIn("Twitter", row["text"])
        self.assertTrue(previews.substantial_preview(match, row))
        self.assertIsNone(parse(headline=headline + " - Game #17"))
        self.assertIsNone(parse(headline=headline.replace("vs.", "at")))
        self.assertIsNone(parse(headline=headline.replace("11-4", "10-5")))
        self.assertIsNone(parse(articleBody=body.replace("EST", "EDT")))
        self.assertIsNone(parse(articleBody=body.replace("PG – Five", "PF – Five", 1)))
        self.assertIsNone(parse(dateModified="2024-12-17T23:00:01Z"))

        lineup = "C OnePF TwoSF ThreeSG FourPG Five"
        body = ("Venue: Cleveland TV/Radio: 7 p.m. EST, FOX Sports Ohio/WTAM"
                f"PROJECTED STARTERSBOSTON CELTICS (11-4){lineup}CLEVELAND CAVALIERS (12-3){lineup}"
                f"Pregame notes:{notes_text}Twitter: @writer")
        item.update(headline="Game #16 - " + headline, articleBody=body)
        self.assertIn("CLEVELAND CAVALIERS (12-3)\nC One\nPF Two", parse()[1]["text"])
        self.assertIsNone(parse(articleBody=body.replace("11-4", "10-5")))
        self.assertIsNone(parse(articleBody=body.replace("PG Five", "", 1)))
        home = body.replace("EST, ", "").replace("PROJECTED STARTERS", "STARTING LINEUPS")
        self.assertIn("STARTING LINEUPS\nBOSTON CELTICS", parse(articleBody=home)[1]["text"])
        self.assertIsNone(parse(articleBody=home.replace("7 p.m.", "6:30 p.m.")))

        # The road series printed the start of coverage as a separate listing.
        cavs.update(home_abbr="BOS", home_team="Boston Celtics", away_abbr="CLE", away_team="Cleveland Cavaliers")
        records.update({("first", "home"): (11, 4), ("first", "away"): (12, 3)})
        meta.update(url=previews.FOX_OTHER + "cavs-12-3-at-celtics-11-4-game-16")
        broadcast = body.replace("Cleveland TV", "TD Garden, Boston.TV").replace("7 p.m.", "6:30 p.m.")
        item.update(headline="Cavs (12-3) at Celtics (11-4) - Game #16", articleBody=broadcast)
        self.assertNotIn("6:30", parse()[1]["text"])
        for old, new in (("6:30", "6:00"), ("TV/Radio:", "TIP-OFF:"), ("Boston.", "Chicago."), ("11-4", "12-4")):
            self.assertIsNone(parse(articleBody=broadcast.replace(old, new)))
        self.assertIsNone(parse(headline=item["headline"].split(" - ")[0]))

    def test_ap_back_to_back_requires_previous_game_score_date_and_reviewed_text(self):
        prior = game("prior", "2024-12-17T02:00:00Z", "NYK", "BOS", date="2024-12-16", away_score=114)
        line = "In the last matchup on December 17 the Celtics won 114-110 led by 28 points from Brown."
        tail = "TOP PERFORMERS: Both teams are shooting well."
        row = dict(text=f"{self.lead} {line} {tail}", published_utc=stamp("2024-12-17T08:00:00Z"))
        review = dict(game_id="first", previous_game_id="prior", text_sha256=previews.digest(row["text"].encode()))

        def extract(previous=prior, article=row, receipt=review):
            return previews.rematch_excerpt((self.game, article), receipt, {"20241216/BOSNYK": previous})

        self.assertEqual(extract()[1]["text"], self.lead + " " + tail)
        self.assertIsNone(extract(dict(prior, away_score=115)))
        self.assertIsNone(extract(dict(prior, scheduled_start_utc="2024-12-16T23:00:00Z")))
        self.assertIsNone(extract(article=dict(row, published_utc=stamp("2024-12-17T01:59:00Z"))))
        self.assertIsNone(extract(article=dict(row, text=row["text"] + " Updated.")))
        self.assertIsNone(extract(receipt=dict(review, previous_game_id="other")))
        self.assertIsNone(extract(receipt=dict(review, game_id="second")))

    def fox_byline(self, revised, label=None):
        when = stamp(revised).astimezone(previews.ET)
        label = label or when.strftime("%b. %d, %Y %I:%M %p ET").replace("PM", "p.m.").replace("AM", "a.m.")
        return (f'<meta name="dcterms.modified" scheme="dcterms.ISO8601" content="{revised}">'
                f'<span>Updated</span> <span class="time">{label}</span>').encode()

    def test_fox_visible_update_and_both_structured_clocks_must_be_consistent(self):
        first = "2024-12-17T11:00:00-05:00"
        second = "2024-12-17T16:01:05Z"
        item = dict(datePublished=first, dateModified=first)
        raw = self.fox_byline(second)
        self.assertEqual(previews.fox_revision(raw, item), stamp(second))
        self.assertEqual(previews.fox_revision(self.fox_byline(first), dict(item, dateModified=second)), stamp(second))
        self.assertIsNone(previews.fox_revision(raw + raw, item))
        self.assertIsNone(previews.fox_revision(b"", item))
        self.assertIsNone(previews.fox_revision(self.fox_byline(second, "Dec. 17, 2024 1:01 p.m. ET"), item))
        self.assertIsNone(previews.fox_revision(raw, dict(item, datePublished="2024-12-17T17:00:00Z")))

    def test_fox_reviewed_column_requires_both_previous_games_and_the_original_text(self):
        url = previews.FOX + "celtics-seek-third-win-dec-17-2024"
        past = [game("a", "2024-12-15T19:00Z", "BOS", "PHI"),
                game("b", "2024-12-15T20:00Z", "NYK", "CLE", home_score=103, away_score=101)]
        fixtures = {date(2024, 12, 15): [(notes.cutoff_of(g, CONFIG), g) for g in past],
                    date(2024, 12, 16): [(self.cutoff, self.game)]}
        records = notes.records_before(past + [self.game])
        passage = "The Boston Celtics visit the New York Knicks seeking their third win."
        text = passage + " Boston beat Philadelphia 110-100. New York beat Cleveland 103-101."
        clock = "2024-12-16T23:00:00Z"

        def parse(body=text, **changes):
            common = dict(datePublished=clock, dateModified=clock)
            page = {"@type": "WebPage", "@id": url, "url": url}
            item = {"@type": "NewsArticle", "@id": url + "#article", "mainEntityOfPage": {"@id": url},
                    "articleSection": "fs/nba", "headline": "Celtics seek third win (Dec 17, 2024)",
                    "articleBody": body}
            graph = json.dumps({"@graph": [page | common, item | common]})
            raw = f'<script type="application/ld+json">{graph}</script>'.encode() + self.fox_byline(clock)
            review = dict(game_id="first", passage=passage, text_sha256=previews.digest(body.encode()))
            meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat(), review=review | changes)
            return previews.fox_story(raw, meta, fixtures, records)

        self.assertEqual(parse()[0], self.game)
        self.assertIsNone(parse(text.replace("110-100", "99-97")))
        self.assertIsNone(parse(text.replace("Cleveland", "Philadelphia")))
        self.assertIsNone(parse(text + " The Celtics (2-0) are confident."))
        self.assertIsNone(parse(text_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "review disagrees"):
            parse(game_id="second")

    def test_fox_uses_the_article_revision_and_the_actual_capsule_matchup(self):
        url = previews.FOX + "celtics-knicks-preview"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc="2026-01-01T00:00:00Z")
        times = dict(datePublished="2024-12-17T11:00:00-05:00", dateModified="2024-12-17T12:00:00-05:00")
        page = {"@type": "WebPage", "@id": url + "#webpage", "url": url}
        payload = {"@type": "NewsArticle", "@id": url + "#article", "mainEntityOfPage": {"@id": page["@id"]},
                   "articleSection": "fs/nba", "headline": "Boston heads to New York",
                   "articleBody": "Boston Celtics vs. New York Knicks. Tuesday. BOTTOM LINE: " + self.lead}

        def parse(article, timestamps=times, update=None, credit=b""):
            schema = {"@graph": [page | timestamps, article | timestamps]}
            raw = f'<script type="application/ld+json">{json.dumps(schema)}</script>Other story'.encode()
            raw += self.fox_byline(update or timestamps["dateModified"]) + credit
            return previews.fox_story(raw, meta, self.fixtures, notes.records_before([self.game]))

        fixture, row = parse(payload)
        self.assertEqual(fixture, self.game)
        self.assertEqual(row["text"], payload["articleBody"])
        self.assertEqual(row["available_utc"], stamp("2024-12-17T17:00:00Z"))
        self.assertEqual(parse(payload, update="2024-12-17T23:00:00Z")[1]["available_utc"], self.cutoff)
        self.assertIsNone(parse(payload, update="2024-12-17T23:00:01Z"))
        self.assertIsNone(parse(payload, update="2025-03-04T20:00:00Z"))
        self.assertIsNone(parse(dict(payload, headline="Celtics vs Knicks 11/17 Game Preview")))
        self.assertIsNone(parse(payload, dict(times, dateModified="2024-12-17T18:01:00-05:00")))
        self.assertIsNone(parse(dict(payload, articleBody="Bulls vs. Heat. Tuesday. BOTTOM LINE: " + self.lead)))
        self.assertIsNone(parse(dict(payload, articleBody="Boston beats New York. " + self.lead)))
        self.assertIsNone(parse(payload | {"@id": url + "-other#article"}))
        # A mention of the next opponent cannot turn a Hawks headline into a Knicks preview.
        self.assertIsNone(parse(dict(payload, headline="Hawks-Celtics Preview", articleBody=self.lead)))
        self.assertIsNone(parse(dict(payload, articleSection="fs/other")))

        url = previews.FOX + "knicks-host-celtics-dec-17-2024"
        meta.update(url=url, resolved_url=url)
        page.update(url=url, **{"@id": url + "#webpage"})
        dated = {**payload, "@id": url + "#article", "mainEntityOfPage": {"@id": page["@id"]},
                 "headline": "Knicks host Celtics (Dec 17, 2024)", "articleBody": self.lead}
        self.assertEqual(parse(dated)[0], self.game)
        self.assertIsNone(parse(dict(dated, headline="Knicks host Celtics (Dec 18, 2024)")))
        self.assertIsNone(parse(dict(dated, headline="Knicks beat Celtics 110-100 (Dec 17, 2024)")))
        self.assertIsNone(parse(dict(dated, articleBody="The Knicks will play the Hawks on Tuesday.")))
        self.assertIsNone(parse(dict(dated, headline="Knicks host Celtics")))

        url = previews.FOX + "knicks-host-celtics-in-new-york"
        meta.update(url=url, resolved_url=url)
        page.update(url=url, **{"@id": url + "#webpage"})
        feature = {**payload, "@id": url + "#article", "mainEntityOfPage": {"@id": page["@id"]},
                   "headline": "Knicks host Celtics in New York", "articleBody": self.lead}
        self.assertEqual(parse(feature)[0], self.game)
        self.assertIsNone(parse(feature, dict(times, datePublished="2024-12-17T01:00:00Z")))
        self.assertIsNone(parse(dict(feature, articleBody=self.lead.replace("Tuesday", "Wednesday"))))
        self.assertIsNone(parse(dict(feature, articleBody="The Knicks defeated the Celtics. " + self.lead)))
        self.assertIsNone(parse(dict(feature, headline="Knicks defeat Celtics")))
        self.assertIsNone(parse(dict(feature, headline="Knicks host Hawks in Brooklyn")))

        url = previews.FOX_OTHER + "celtics-knicks-preview"
        meta.update(url=url, resolved_url=url)
        page.update(url=url, **{"@id": url + "#webpage"})
        regional = {**payload, "@id": url + "#article", "mainEntityOfPage": {"@id": page["@id"]},
                    "headline": "Preview: Celtics at Knicks", "articleBody": "TV: Watch on FOX SPORTS GO" + self.lead}
        self.assertIsNone(parse(regional))
        self.assertEqual(parse(dict(regional, articleSection="fs/other"))[1]["text"], self.lead)

        url = previews.FOX_CAPSULE + "boston-faces-new-york"
        meta.update(url=url, resolved_url=url)
        page.update(url=url, **{"@id": url + "#webpage"})
        body = ("Boston Celtics (0-0) vs. New York Knicks (0-0) New York; Tuesday, 7 p.m. EST "
                "BETMGM SPORTSBOOK LINE: Knicks -3.5; over/under is 215 BOTTOM LINE: "
                + self.lead + " The Associated Press created this story using technology provided by Data Skrive.")
        capsule = {**payload, "@id": url + "#article", "mainEntityOfPage": {"@id": page["@id"]},
                   "articleBody": body, "articleSection": "NBA"}
        self.assertIn("7 p.m. EST BOTTOM LINE:", parse(capsule)[1]["text"])
        neutral = body.replace(" New York;", "")
        self.assertEqual(parse(dict(capsule, articleBody=neutral))[0], self.game)
        self.assertIsNone(parse(dict(capsule, articleBody=neutral.replace("Tuesday", "Monday"))))
        self.assertIsNone(parse(dict(capsule, articleBody=neutral.replace("7 p.m.", "8 p.m."))))
        self.assertIsNone(parse(dict(capsule, articleBody=neutral.replace("Knicks (0-0)", "Knicks (1-0)"))))
        self.assertIsNone(parse(dict(capsule, articleBody=body.replace("7 p.m.", "8 p.m."))))
        self.assertIsNone(parse(dict(capsule, articleBody=body.replace("Associated Press", "Panel"))))
        self.assertIsNone(parse(dict(capsule, articleSection="fs/nba")))
        untagged = dict(capsule, publisher={"@id": "https://www.foxsports.com/#organization"},
                        wordCount=len(capsule["articleBody"].split()))
        untagged.pop("articleSection")
        credit = b"<div>Associated Press</div>"
        self.assertEqual(parse(untagged, credit=credit)[0], self.game)
        self.assertIsNone(parse(untagged))
        self.assertIsNone(parse(dict(untagged, wordCount=1), credit=credit))
        self.assertIsNone(parse(dict(capsule, articleBody=body.replace("(0-0)", "(0-1)", 1))))
        self.assertEqual(previews.capsule_text("Boston\nLINE: Celtics -2\nBOTTOM LINE: details"),
                         "Boston\nBOTTOM LINE: details")
        summary = "Boston and New York rely on their defense and shooting. " * 9
        short = body.replace(self.lead, summary + "INJURIES: None. ___")
        fixture, row = parse(dict(capsule, articleBody=short))
        self.assertTrue(row["text"].endswith("INJURIES: None."))
        self.assertTrue(previews.substantial_preview(fixture, row))
        for fragment in (summary, "INJURIES:", "Boston"):
            shortened = dict(row, text=row["text"].replace(fragment, ""))
            self.assertFalse(previews.substantial_preview(fixture, shortened))
        self.assertFalse(previews.substantial_preview(fixture, dict(row, url=previews.FOX + "other-preview")))

    def test_ap_rejects_incomplete_prior_season_records(self):
        prior = dict(self.game, season=2023)
        games = [prior, dict(prior, game_id="espn:401607495"), self.rematch]
        text = "BOTTOM LINE: New York went 1-0 overall last season. Boston finished 0-1 overall."
        self.assertTrue(previews.prior_totals_match(self.game, text, games))
        for record in ("1-0", "0-1"):
            self.assertFalse(previews.prior_totals_match(self.game, text.replace(record, "0-0"), games))
        self.assertTrue(previews.prior_totals_match(self.game, text.replace("last season", "this year"), games))

    def test_compact_ap_comparison_requires_reviewed_splits_and_two_injury_lists(self):
        text = ("Boston vs. New York BOTTOM LINE: New York went 50-32 overall and 27-14 at home. "
                "The Knicks averaged 7.5 steals and 4.3 blocks last season. "
                "Boston finished 64-18 overall and 27-14 away. "
                "The Celtics averaged 6.8 steals and 6.6 blocks last season. "
                "INJURIES: Knicks: None listed. Celtics: Player: out (ankle).")
        row = dict(text=text, url=previews.FOX_CAPSULE + "boston-faces-new-york", publisher="FOX Sports")
        review = dict(game_id="first", text_sha256=previews.digest(text.encode()),
                      prior_records={"NYK": ["50-32", "27-14"], "BOS": ["64-18", "27-14"]})
        self.assertFalse(previews.substantial_preview(self.game, row))
        self.assertTrue(previews.reviewed_comparison(self.game, row, review))
        for bad in (None, {}, dict(review, game_id="rematch"), dict(review, text_sha256="other"),
                    dict(review, prior_records={"NYK": ["50-31", "27-14"], "BOS": ["64-18", "27-14"]})):
            self.assertFalse(previews.reviewed_comparison(self.game, row, bad))
        for phrase in ("27-14 at home", "7.5 steals", "Celtics: ", "None listed.", "Boston finished"):
            edited = text.replace(phrase, "")
            updated = dict(review, text_sha256=previews.digest(edited.encode()))
            self.assertFalse(previews.reviewed_comparison(self.game, dict(row, text=edited), updated))

    def test_fox_whole_hour_edition_excludes_the_clock_and_checks_the_earlier_cutoff(self):
        fixture = game("fixture", "2019-12-18T00:30:00Z", "NYK", "BOS", date="2019-12-17", season=2019)
        url = previews.FOX + "boston-visits-new-york"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc="2026-01-01T00:00Z")
        listing = ("Boston Celtics (0-0, East) vs. New York Knicks (0-0, East) New York; Tuesday, 7 p.m. EST ")
        text = (self.lead + " Last season the Knicks went 17-65 overall and 9-32 at home. "
                "The Celtics went 49-33 overall and 21-20 on the road. "
                + "The Knicks and Celtics rely on defense and shooting. " * 6
                + "Knicks Injuries: None listed. Celtics Injuries: None listed.")

        def parse(opening=listing, modified="2019-12-17T23:00:00Z", season=2019):
            times = dict(datePublished="2019-12-17T12:00:00Z", dateModified=modified)
            page = {"@type": "WebPage", "@id": url + "#webpage", "url": url}
            item = {"@type": "NewsArticle", "@id": url + "#article", "mainEntityOfPage": {"@id": page["@id"]},
                    "articleSection": "fs/nba", "headline": "Boston visits New York", "articleBody": opening + text}
            schema = {"@graph": [page | times, item | times]}
            body = f'<script type="application/ld+json">{json.dumps(schema)}</script>'.encode()
            body += self.fox_byline(modified)
            fixtures = {date(2019, 12, 17): [(notes.cutoff_of(fixture, CONFIG), dict(fixture, season=season))]}
            return previews.fox_story(body, meta, fixtures, notes.records_before([fixture]))

        _, row = parse()
        self.assertEqual(row["text"], listing.partition(";")[0] + "\n" + text)
        self.assertTrue(previews.substantial_preview(fixture, row))
        for phrase in ("Knicks Injuries:", "Celtics Injuries:", "49-33"):
            self.assertFalse(previews.substantial_preview(fixture, dict(row, text=row["text"].replace(phrase, ""))))
        self.assertIsNone(parse(modified="2019-12-17T23:00:01Z"))
        self.assertIsNone(parse(season=2020))
        for wrong in ("8 p.m.", "7:15 p.m.", "7 a.m."):
            self.assertIsNone(parse(listing.replace("7 p.m.", wrong)))
        self.assertIsNone(parse(listing.replace("(0-0,", "(1-0,", 1)))
        self.assertIsNone(parse(listing.replace("Tuesday", "Monday")))

    def test_score_wire_requires_matching_visible_copy_credit_revision_and_fixture(self):
        url = previews.THE_SCORE + "123/knicks-host-celtics"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc=self.received.isoformat())
        lines = [self.lead, "Boston (0-0) and New York (0-0) open the season.", "--Field Level Media"]
        before = notes.records_before([self.game])

        def parse(body=lines, credit="Field Level Media", visible=None, **changes):
            text = "\n".join(body)
            item = {"@type": "NewsArticle", "@id": url + "#article", "url": url, "mainEntityOfPage": {"@id": url},
                    "headline": "Knicks host Celtics", "author": {"@type": "Organization", "name": "Wire service"},
                    "publisher": {"@id": "https://www.thescore.com/#org"}, "articleSection": "NBA Basketball",
                    "datePublished": "2024-12-17T09:00Z", "dateModified": "2024-12-17T11:00Z",
                    "description": text, "isAccessibleForFree": True, "wordCount": len(text.split())}
            schema = json.dumps({"@graph": [item | changes]})
            paragraphs = "".join(f"<p>{p}</p>" for p in (visible or body))
            raw = (f'<link rel="canonical" href="{url}"/><script type="application/ld+json">{schema}</script>'
                   f'<h1>Knicks host Celtics</h1><span>{credit}</span><time dateTime="2024-12-17T09:00Z"></time>'
                   '<div id="article-content"><div class="the-score-article-ad-unit"></div>'
                   f'{paragraphs}</div><time dateTime="2026-10-11T19:00Z"></time><p>Final score</p>')
            return previews.score_wire_story(raw.encode(), meta, self.fixtures, before)

        fixture, row = parse()
        self.assertEqual(fixture, self.game)
        self.assertEqual(row["text"], "\n".join(lines))
        self.assertEqual(row["available_utc"], stamp("2024-12-17T11:00Z"))
        for changes in (dict(visible=lines[:-1]), dict(credit="The Associated Press"), dict(url=url + "-copy"),
                        dict(dateModified="2024-12-17T23:01Z"), dict(datePublished="2024-12-17T08:59Z"),
                        dict(isAccessibleForFree=False), dict(wordCount=88), dict(body=lines[:-1]),
                        dict(body=[self.lead, "Boston (1-0) defeated New York.", lines[-1]])):
            self.assertIsNone(parse(**changes))
        capsule = ["Boston Celtics (0-0) vs. New York Knicks (0-0)", "New York; Tuesday, 7 p.m. EST",
                   "FANDUEL SPORTSBOOK NBA LINE : Celtics -2", "BOTTOM LINE: " + self.lead,
                   "The Associated Press created this story using technology provided by Data Skrive."]
        _, ap = parse(capsule, credit="The Associated Press")
        self.assertEqual(ap["publisher"], "Associated Press")
        self.assertNotIn("SPORTSBOOK", ap["text"])
        joined = ["".join(capsule)]
        self.assertEqual(parse(joined, credit="The Associated Press", visible=capsule)[1], ap)
        self.assertIsNone(parse(joined, credit="The Associated Press", visible=capsule[:-1]))
        self.assertIsNone(parse(["".join(lines)], visible=lines))
        self.assertIsNone(parse([capsule[0], "New York; Tuesday, 8 p.m. EST", *capsule[2:]],
                                credit="The Associated Press"))

    def test_gazette_checks_identity_and_both_publisher_clocks(self):
        url = previews.GAZETTE + "187"
        meta = dict(url=url, resolved_url=url, retrieved_at_utc="2026-01-01T00:00:00Z")
        body = ("<p>Boston Celtics (0-0) vs. New York Knicks (0-0)</p><p>New York; Tuesday, 7 p.m. EST</p>"
                "<p>FANDUEL SPORTSBOOK NBA LINE : Celtics -2</p><p>BOTTOM LINE: " + self.lead
                + " The Associated Press created this story using technology provided by Data Skrive.</p>")
        date_string = "2024-12-17T01:00:00"
        item = dict(id=187, type="post", status="publish", class_list=["tag-ap", "category-sports"],
                    link="https://gazette.com/2024/12/17/knicks-celtics/", slug="knicks-celtics",
                    title={"rendered": "Boston visits New York"}, content={"rendered": body, "protected": False},
                    date=date_string, date_gmt=date_string, modified=date_string, modified_gmt=date_string)

        def parse(**updates):
            return previews.gazette_story(json.dumps(item | updates).encode(), meta, self.fixtures,
                                          notes.records_before([self.game]))

        fixture, row = parse()
        self.assertEqual(fixture, self.game)
        self.assertEqual(row["available_utc"], stamp("2024-12-17T08:00:00Z"))
        self.assertIn("7 p.m. EST BOTTOM LINE:", row["text"])
        for changes in (dict(id=188), dict(class_list=["category-sports"]), dict(slug="other"),
                        dict(modified="2024-12-17T16:01:00"), dict(modified_gmt="2024-12-17T23:01:00")):
            self.assertIsNone(parse(**changes))
        with tempfile.TemporaryDirectory(dir=previews.ROOT) as tmp, patch.object(previews, "RAW", Path(tmp)):
            analysis = "The Knicks and Celtics rely on shooting and defense. " * 30
            item["content"]["rendered"] = body.replace(self.lead, analysis)
            raw = json.dumps(item).encode()
            previews.store(raw, dict(meta, sha256=previews.digest(raw)))
            wire, = previews.preview_rows([self.game], CONFIG)
            self.assertEqual(wire["preview_kind"], "wire")


if __name__ == "__main__":
    unittest.main()
