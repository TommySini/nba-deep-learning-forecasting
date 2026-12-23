"""Recover game notes and matchup previews published on official NBA team websites."""
import argparse
import base64
import calendar
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import html
import json
import re
import time
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from capture_pregame_notes import DEST, atomic_save, fetch, preserve, slate_lock
from collect_notes_v2 import (CONFIG_PATH, MONTHS, REPLAY, blocks_text, earlier_tipoffs, records_before,
                              strip_html, utc, working_history)
from collect_pilot import ET, iso, normalize_game, stamp
from postgame_screen import DASH, nickname, postgame_flags
from validate_notes_v2 import article_state, inline_text

DIRECTORY = DEST.parent / "recent_notes"
HISTORICAL = DEST.parent / "historical_notes"
MONTH_NAMES = {*calendar.month_name, *calendar.month_abbr, "Sept"}
PREVIEW = re.compile(
    r"\b(?:preview(?:ing)?|game notes|pre[- ]?game|game ?day|game ?time|scouting report|behind the numbers|"
    r"things (?:you (?:should |need to ))?know|things to know|(?:three|five) keys|keys to (?:the game|victory|beat)|"
    r"before the tip|inside the matchup|everything you need to know|game at a glance|shootaround (?:report|notes)|"
    r"series notes|rival report|"
    r"what to (?:watch|know)|how to watch|what \d watch|key matchup|game (?:guide|capsule|primer)|sneak peek)\b", re.I)
BULLS_COLUMN = re.compile(r"^Chuck(?:['’]s Daily Check In| Checks In)\b", re.I)
PELICANS_COLUMN = re.compile(r"^Pelicans shootaround\b", re.I)
SPURS_WIRE = re.compile(r"Spurs (?:at|vs\.?|@) [\w .-]+:? \d{1,2}/\d{1,2}/\d{2}(?: pg2)?")
FIXTURE = re.compile(
    r"\b(?:vs\.?|versus|at|play|takes? on|hosts?|visits?|faces?|look to|head to|welcome|battle|"
    r"return home|squares? off|run it back|match[- ]?up|rematch with|clash|meet|travel to|set for|"
    r"on the road|against)\b| @ ", re.I)
EXCLUDE = re.compile(
    r"\b(?:post[- ]?game|rewind|highlights?|photos?|takeaways|quotes|diary|postponed|rescheduled|"
    r"four-point play: follow-up|helped fuel .{1,30} win|in (?:a |an )?(?:NBA Cup )?(?:win|loss) (?:versus|over|to)|"
    r"wrap[- ]?up(?! (?:the )?season series)|observations|summer league|pre[- ]?season|playoffs?|play-in|season preview|draft|"
    r"tickets?|promotions?|betting|odds|fantasy|all[- ]?star|final score|box score|podcast|popcorn machine|"
    r"top (?:\w+ )?performers|turning back the clock|Indiana Hoosiers|the fast break|watch part(?:y|ies)|celebrat(?:e|ion)|"
    r"jerseys? to be|fan appreciation|broadcast team|"
    r"to honor|to unveil|giveaway|bobblehead night|broadcast of|donat(?:e|ion)|benefit|announces?|press release|"
    r"comes? up short|comes? through in the fourth|post[- ]?mortem|media availability|fan guide|ticket offer|game[ -]?day changes?|"
    r"game time (?:change|against)|what.s happening at|theme night|arena policies|road closures?|"
    r"lose(?:s)? (?:first|second) of (?:a )?back-to-back)\b|"
    r"\b[1-9]\d{1,2}, (?:[A-Za-z0-9]+ ){1,3}\d{2,3}\b|(?<![\d-])\d{2,3}[-–]\d{2,3}\b(?![-–]\d)", re.I)
STATUS_ONLY = re.compile(
    r"\b(?:injury (?:report|update)|questionable|sidelined|will miss|ruled out|day.to.day|"
    r"doubtful|probable|game[- ]?time decision|status uncertain|out (?:for|vs|against))\b", re.I)
RESULT = re.compile(r"(?:^|\n)\s*(?:final(?: score)?\s*:|behind the box score|post[- ]?game\b|game recap\b|"
                    r"(?:end (?:of )?)?Q[1-4]\s*:|\[block:boxes=game_night_)|"
                    r"\bbox score\s*\|?\s*highlights\b|\b(?:tonight|today)['’]s (?:win|loss|victory|defeat)\b", re.I)
RESULT_PATH = re.compile(r"[/_-](?:post-?game|box-?score|game-?recap|recap|rewind|highlights|press-release)(?:[/_-]|$)", re.I)
SCOUTING = re.compile(
    r"\b(?:points?|scor(?:e[ds]?|ing)|assists?|rebounds?|turnovers?|defen[cs]\w*|defenders?|offen[cs]\w*|"
    r"shot[s]?|shooting|rotation|lineup|starters?|matchup|three[- ]point\w*|percent|streak|possession[s]?|"
    r"last (?:game|meeting)|per game|record|field goals?|averag(?:e[sd]?|ing)|ppg|rpg|apg)\b", re.I)
LOOKAHEAD = re.compile(
    r"\b(?:tonight|tomorrow|this (?:evening|afternoon)|will (?:take|face|play|look|meet|be|host|visit|travel)|"
    r"tip[- ]?off|tips? (?:at|off)|beginning today at \d{1,2}|set to|look(?:s|ing)? to|ahead of|when (?:the|they)|to watch for|"
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) (?:night|evening|afternoon) at \d{1,2})\b", re.I)
NICKNAMES = {"CLE": ["Cavs"], "DEN": ["Nugs"], "DAL": ["Mavs"], "PHI": ["Sixers", "Philly"], "IND": ["Indy"],
             "MIN": ["Wolves"], "POR": ["Trailblazers"], "GSW": ["Dubs"], "LAC": ["Clips"],
             "MEM": ["Grizz"], "WAS": ["Wiz"], "TOR": ["Raps"], "NOP": ["Pels"], "BOS": ["C’s", "C's"]}
SITE = {"DAL": "mavs", "PHI": "sixers", "CHA": "hornets", "POR": "blazers"}
SLUGS = {team: slug for slug, team in json.loads(CONFIG_PATH.read_text())["slugs"].items()}
EXTRA_FEEDS = {"NYK": "category/game-notes", "POR": "tag/preview", "DEN": "category/game-preview",
               "DAL": "category/inside-report", "GSW": "category/gameday", "BOS": "tag/game-preview"}
REPORT_KINDS = ("pdf", "game_notes", "notes_section", "scouting_report", "scouting_section", "reprinted_notes",
                "pdf_excerpt", "image_excerpt", "matchup_preview")


def report_rank(row):
    """Prefer a dedicated report, then the most substantial item of the same kind."""
    return REPORT_KINDS.index(row["kind"]), -len(row["text"].split()), row["url"]


def wire_credit(row):
    """A team can host a syndicated preview without contributing its own notes."""
    if row["kind"] != "matchup_preview":
        return
    author = row.get("byline")
    text = " ".join(row["text"].split())
    if ((author or "").lower() == "field level media"
            or "by STATS/Field Level Media" in text
            or "by Field Level Media" in text[:200] or text.endswith("Field Level Media")):
        return "Field Level Media"
    if "Data Skrive" in text[-80:]:
        return "Data Skrive"
    if re.search(r"(?:^(?:By )?|Copyright \d{4} by )STATS LLC and Associated Press", text, re.I):
        return "STATS / Associated Press"
    if re.search(r"(?:^STATS?/TSX\s*[-–—]|Copyright \d{4} by STATS/TSX\b)", text, re.I):
        return "STATS / The Sports Xchange"
    if author == "STATS LLC" or text.startswith("STATS LLC"):
        return "STATS"
    if (author in ("AP", "Associated Press") or re.search(r"\bAssociated Press\b|\(AP\)", text[:200])
            or re.search(r"(?im)^\s*by\s+(?:the\s+)?associated press\.?\s*\Z", row["text"])):
        return "Associated Press"
    # The dated Spurs series names the posting editor in the CMS. Some
    # installments omit the syndicated writer or the original credit line.
    if row.get("publisher") == "SAS" and SPURS_WIRE.fullmatch(row.get("title", "")):
        return "Syndicated preview"
    # Denver's 2015–16 series reposted league and wire columns. Some
    # copies lost the first-line credit and list only the CMS editor.
    if (row.get("publisher") == "DEN" and "2015-10" <= row.get("published_utc", "") < "2016-05"
            and (re.fullmatch(r"Nuggets (?:at|vs\.?) [\w .-]+ Preview", row.get("title", ""))
                 or row["text"].partition("\n")[0].strip().endswith("NBA.com"))):
        return "Syndicated preview"


def story_blocks(item):
    # The first Next.js templates only used contentStructured.
    blocks = item.get("contentExpanded") or item.get("contentStructured") or []
    return [b for b in blocks if b["type"] in {"heading", "paragraph", "list", "table"}]


def story_text(blocks):
    """Strip migrated page scripts and standalone promotions before counting scouting words."""
    text = blocks_text(blocks)
    text = re.sub(r"(?im)^[ \t]*(?:Not in Betway|Find season-long[^\n]*?Betway|In the US\?[^\n]*?Betway|"
                  r"Check out the Betway Insider|Come join us at the game!|Great Games coming up in |"
                  r"LINE: [\w ]{1,30}[+-]\d|The Halftime FanCash Drop|VegasINSIDER\.com|"
                  r"[^\n]{0,160}(?:are favored by [^\n]{0,36}points|are favored according to ESPN\s?BET\b|"
                  r"[- ]point favorites|Vegas oddsmakers))[^\n]*\n?",
                  "", text)
    # Dallas sometimes appends the line to the last scouting bullet.
    text = re.sub(r"(?im) \. \. \. [^.\n]{1,40} are favored [^\n]*?vegasinsider\.com\.[ \t]*$", "", text)
    text = re.sub(r" Even Vegas recognizes it\. [^.]+according to PointsBet\.", "", text)
    # Keep the injury list below the Wolves' season betting comparison.
    text = re.sub(r"(?im)^Overcoming the Odds\s*\n[^\n]*\n[^\n]*\bover/under\b[^\n]*\n(?=Injury Report:)", "", text)
    text = re.sub(r"(?im)^(?:[^\n]{0,100} (?:night|uniforms)\. )?(?:all fans in attendance|"
                  r"(?:only )?the first [\d,]+ fans(?: in attendance)?) will receive [^.\n]+[.!] *(?:\n|$)", "", text)
    text = re.split(r"(?m)^VOTE THE NORTH\s*\n(?=The \d{4} NBA All-Star Game)", text, maxsplit=1)[0]
    text = re.sub(r"\bPREDICTION: [^\n]*\d{2,3}, [^\n]*\d{2,3}\s*$", "", text)
    text = re.sub(r'(?m)^\s*add(?:Byline|Photo)\([^\n]*?\);[ \t]*', '', text)
    text = re.sub(r"(?m)^var switchTo5x=true;stLight\.options\([^\n]*\);\s*", "", text)
    text = re.split(r'(?m)^jQuery\(document\)\.ready\([^\n]+\n\s*jQuery\("#buybtn"\)', text, maxsplit=1)[0]
    text = re.sub(r'\[\[\{"fid":.*?\}\]\]', '', text, flags=re.S)
    text = re.sub(r'(?m)^[ \t]*\[swf file="[^"\n]+" player="onepixelout"\]\s*', '', text)
    text = re.sub(r'\(function\(d, s, id\).*?"twitter-wjs"\);', '', text, flags=re.S)
    text = re.sub(r'\(function \(\$\) \{.*?\}\)\(jQuery\);', '', text, flags=re.S)
    return re.sub(r'try\{Typekit\.load\(\);\}catch\(e\).*?\{\}', '', text).strip()


def weekly_url(team, url):
    if team == "ATL":
        return bool(re.fullmatch(r"https://www\.nba\.com/hawks/features/(?:hawks-face-tall-task-season-opener|"
                                 r"tough-week-looms-hawks|hawks-see-lebron-first-time-week|hawks-get-some-home-cookin)", url))
    if team == "CHA":
        return bool(re.fullmatch(r"https://www\.nba\.com/hornets/(?:news/)?(?:preview-)?"
                                 r"(?:keys?-(?:beat\w*|win|taking|three)-[\w-]+(?:/\d\d/\d\d)?"
                                 r"|youngsters-key-weekend-set)", url))
    if team == "WAS":
        return bool(re.fullmatch(r"https://www\.nba\.com/wizards/(?:(?:wizards-)?road-trip-report-[\d/-]+"
                                 r"|wizards-embark-pivotal-12-day-road-trip)", url))
    if team == "BKN":
        return bool(re.fullmatch(r"https://www\.nba\.com/nets/news/feature/\d{4}/\d\d/\d\d/"
                                 r"(?:preview-)?brooklyn-nets-(?:road-trip-\w+-games-at-a-glance|"
                                 r"[\w-]*tip-off-homestand[\w-]*|[\w-]+-game-(?:road-trip[\w-]*|swing)|"
                                 r"bring-it-back-hom[\w-]+)", url))
    return ((team == "ORL" and url.startswith("https://www.nba.com/magic/magic-weekly-preview-"))
            or (team == "MIN" and url.startswith("https://www.nba.com/timberwolves/week-ahead-")))


def weekly_sections(team, item):
    """Keep line numbers in the normalized column, including headings and broadcast lines."""
    text = story_text(story_blocks(item))
    if team == "ORL":
        # The first edition packs several games into a single paragraph.
        text = re.sub(r"(?=MAGIC (?:VS\. |AT )[A-Z0-9])", "\n", text)
        text = re.sub(r"\s*Game Time Info:\s*", "\nGame Time Info: ", text)
        heading = r"^MAGIC (?:VS\. |AT )"
    elif team == "BKN":
        heading = (r"^(?:(?:\w+day, )?[A-Z][a-z]+ \d+ (?:vs\.|at) |"
                   r"[A-Z0-9 ]+[A-Z][a-z]+day, [A-Z][a-z]+\.? \d+$)")
        if item["title"].endswith("-Game Swing"):
            heading = r"^[A-Z0-9]+(?: [A-Z0-9]+)+$"
    elif team == "ATL":
        heading = r"^\w+day: "
    elif team == "WAS":
        heading = r"^(?:[A-Za-z ]+ \(\d+-\d+;|(?:\w+ \d+ - )?Wizards at )"
    else:
        text = re.sub(r"day(?=Wolves)", "day ", text)
        heading = r"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)(?:,| |$)"
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    starts = [n for n, line in enumerate(lines) if re.match(heading, line)]
    if len(starts) < 2:
        return
    if team == "ATL":
        if (not starts[0] or lines[starts[0] - 1] != "OPPONENTS" or "MATCHUP TO WATCH" not in lines
                or starts != list(range(starts[0], lines.index("MATCHUP TO WATCH"), 3))):
            return
        lines = lines[:lines.index("MATCHUP TO WATCH")]
    if team == "WAS" and "THE MATCHUPS" in lines:
        if "RETURNING HOME" not in lines or starts[0] != lines.index("THE MATCHUPS") + 1:
            return
        lines = lines[:lines.index("RETURNING HOME")]
    if team == "BKN" and re.fullmatch(r"Brooklyn Nets Host .+ to Tip Off Homestand", item["title"]):
        # The opening matchup gets the headline, the remaining games get dated subheads.
        starts.insert(0, 0)
    for start, end in zip(starts, starts[1:] + [len(lines)]):
        section = "\n".join(lines[start:end])
        if team == "ORL":
            if section.count("Game Time Info:") != 1 or "Key Matchup:" not in section or "Instant Analysis:" not in section:
                continue
        elif team == "MIN" and (section.count("Why you should") != 1 or "Opposing player" not in section):
            continue
        yield [start + 1, end], section


def charlotte_sections(lines, keys, scouting, games, published, title, index, before):
    """The Bobcats and Hornets printed player matchups, then a second list of scouting reports."""
    fixtures = [g for g in games if stamp(g["scheduled_start_utc"]) >= published]
    if (not keys or not scouting or keys[-1] >= scouting[0]
            or not re.match(r"Scouting the (?:Bobcats|Hornets)\b", lines[scouting[0]], re.I)):
        return
    # Some editions introduce both opponents with one player comparison.
    shared = len(keys) == 1 and re.match(r"Key Matchup(?:s\b|:)", lines[keys[0]], re.I)
    count = len(scouting) - 1 if shared else len(keys)
    if not 1 <= count <= min(4, len(fixtures)):
        return
    opening = " ".join(lines[:keys[0]])
    if not re.search(r"\bBy .+?(?:bobcats|hornets)\.com\b", opening, re.I):
        return
    day = published.astimezone(ET).date()
    if (stamp_day := re.search(r"\d\d/\d\d/\d\d$", title)) and stamp_day[0] != day.strftime("%m/%d/%y"):
        return
    dated = re.search(r"[A-Z][a-z]+ \d{1,2}, 20\d\d", opening.replace(" ,", ","))
    if dated:
        byline_days = (day, day - timedelta(days=1))
        if dated[0] not in {f"{d:%B} {d.day}, {d.year}" for d in byline_days}:
            return
    end = next((i for i in range(scouting[-1] + 1, len(lines)) if lines[i].lower().startswith("tune in")), len(lines))
    selected = []
    for n, game in enumerate(fixtures[:count]):
        side = "away" if game["home_abbr"] == "CHA" else "home"
        opponent = game[side + "_abbr"]
        names = [game[side + "_team"].split()[-1], *NICKNAMES.get(opponent, [])]
        if opponent == "NOP" and game["season"] == 2012:
            names = ["Hornets"]
        name = "(?:" + "|".join(map(re.escape, names)) + ")"
        named = re.search(rf"\b{name}\b", title, re.I)
        if shared:
            if not named:
                continue
            start = stop = 0
        else:
            start = keys[n]
            # 'vs' appears on both home and road games. 'at' is specific to a road game.
            header = re.match(rf"(?i:Key Matchup (vs\.?|at) (?:the )?(?:Trail )?{name})(?=\b|[A-Z][a-z])", lines[start])
            if not header or header[1].lower() == "at" and side != "home":
                continue
            stop = keys[n + 1] if n + 1 < len(keys) else scouting[0]
        if n + 1 < len(scouting):
            first = scouting[n + 1]
            last = scouting[n + 2] if n + 2 < len(scouting) else end
            if not re.match(rf"Scouting the (?:Trail )?{name}\b", lines[first], re.I):
                continue
            # A published record must not include an intervening game's outcome.
            # An older record can be stale. Use only the player matchup in that case.
            record = re.match(r"Scouting the [\w ]+ \((\d+)-(\d+)", lines[first], re.I)
            if record:
                upcoming = next((g for g in index.get((opponent, published.date()), ())
                                 if stamp(g["scheduled_start_utc"]) >= published), None)
                if not upcoming:
                    continue
                prior = before[upcoming["game_id"], "home" if upcoming["home_abbr"] == opponent else "away"]
                printed = tuple(map(int, record.groups()))
                if any(a > b for a, b in zip(printed, prior)):
                    return
            report = " ".join(lines[first:last])
            if ((not record or printed == prior) and len(report.split()) >= 100
                    and len(SCOUTING.findall(report)) >= 2):
                start, stop = first, last
        elif not named:
            continue
        if start < stop:
            # Migrated headings sometimes run straight into the first player's name.
            passage = "\n".join(lines[start:stop])
            passage = re.sub(r"^(KEY MATCHUP (?:vs\.?|at) [A-Z ]{3,})(?=[A-Z][a-z])", r"\1 ", passage)
            passage = re.sub(r"^(Scouting the [\w ]+ \(\d+-\d+\))(?=[A-Z])", r"\1 ", passage)
            selected.append((game["game_id"], [start + 1, stop], passage))
    yield from selected


def weekly_clock_text(column, team, index, published):
    """Distinguish an explicitly dated previous result from an identical intervening score."""
    text = "\n".join(column)
    for game in index.get((team, published.date() - timedelta(days=7)), ()):
        tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
        if "home_score" not in game or tip.date() >= published.astimezone(ET).date():
            continue
        winner, loser = sorted(("home", "away"), key=lambda s: game[s + "_score"], reverse=True)
        score = f"{game[winner + '_score']}-{game[loser + '_score']}"
        city = game["home_team"].rsplit(" ", 1)[0]
        result = (rf"(?m)^The {re.escape(nickname(game[loser + '_team']))}\b[^.\n]{{0,80}}"
                  rf"\b{re.escape(nickname(game[winner + '_team']))}\b[^.\n]{{0,80}}\bfell, ({score}), "
                  rf"on {tip:%A}, {tip:%b}\. {tip.day} in {re.escape(city)}\b")
        if match := re.search(result, text):
            # This local copy is only used to screen metadata. Preserve the original article.
            text = text[:match.start(1)] + text[match.end(1):]
    return text


def printed_clock(tip):
    minutes = f":{tip.minute:02}" if tip.minute else r"(?::00)?"
    return rf"{tip.hour % 12 or 12}{minutes} {tip.strftime('%p')[0]}\.m\."


def weekly_matchup(team, game, section, *, title="", url=""):
    """Verify the opponent, home court, date and any printed start time together."""
    zone = ZoneInfo("America/Chicago") if team == "MIN" else ET
    # The six-game Brooklyn road swing lists arena times, including the three Central stops.
    if team == "BKN" and "Six-Game Road Trip" in title and game["home_abbr"] in {"CHI", "NOP", "OKC"}:
        zone = ZoneInfo("America/Chicago")
    tip = stamp(game["scheduled_start_utc"]).astimezone(zone)
    home = game["home_abbr"] == team
    venue = r"vs\." if home else "at"
    opponent = game["away_team" if home else "home_team"].rsplit(" ", 1)[-1]
    name = r"(?:Trail )?Blazers" if opponent == "Blazers" else re.escape(opponent)
    clock = printed_clock(tip)
    if team == "ATL":
        header, _, rest = section.partition("\n")
        details, _, report = rest.partition("\n")
        arena = {"ATL": "Philips Arena", "TOR": "Air Canada Centre", "SAS": "AT&T Center",
                 "CHA": "Time Warner Cable Arena", "NYK": "Madison Square Garden",
                 "CLE": "Quicken Loans Arena"}.get(game["home_abbr"])
        team_name = game["away_team" if home else "home_team"]
        if (arena and header == f"{tip:%A}: {team_name}" and "\n" not in report
                and re.match(rf"Details: {clock} \(ET\) \| {re.escape(arena)} \| ", html.unescape(details), re.I)
                and mentions_opponent(game, team, report)):
            return header + "\n" + details.split(" | ", 1)[0] + "\n" + report
        return
    if team == "WAS":
        if home:
            return
        header, _, body = section.partition("\n")
        date = rf"(?:{tip:%A}, )?{tip:%B} {tip.day}"
        if re.fullmatch(rf"{date} - Wizards at {name} [–-] {tip.hour % 12 or 12}:{tip:%M%p} \(.+\)", header, re.I):
            return header.split(" (")[0] + "\n" + body
        when, _, report = body.partition("\n")
        if (re.fullmatch(re.escape(game["home_team"]) + r" \(\d+-\d+; [^)]+\)", header, re.I)
                and re.fullmatch(rf"{date} // {clock} ET // .+ // .+", when, re.I)
                and report.startswith("SERIES HISTORY\n") and report.count(" LEADERS\n") == 1):
            return header + "\n" + when.rsplit(" // ", 1)[0] + "\n" + report
        return
    if team == "BKN":
        header, _, body = section.partition("\n")
        if (home and dated_path(url, game["game_date_et"]) and title.startswith("Brooklyn Nets Host ")
                and mentions_opponent(game, team, title) and mentions_opponent(game, team, section[:600])
                and f"{tip:%A}’s game" in section and not re.match(r"^\w+ \d+ vs\.", header)):
            return section
        if not home and "Road Trip" in title and header == f'{game["home_team"].upper()}{tip:%A}, {tip:%b}. {tip.day}':
            return header.replace(f"{tip:%A},", f" {tip:%A},") + "\n" + body
        if not home and title.endswith("-Game Swing") and header == game["home_team"].upper():
            if re.match(rf"{tip:%A}, (?:{tip:%B}|{tip:%b}\.) {tip.day}; {clock}\n", body, re.I):
                return section
        if re.fullmatch(rf"(?:{tip:%A}, )?{tip:%B} {tip.day} {venue} {name}, {tip.hour % 12 or 12}:{tip:%M}"
                        rf"\s*{tip.strftime('%p')[0]}\.?M\.?", header, re.I):
            return section
        return
    if team == "ORL":
        date = rf"{tip:%A}, (?:{tip:%B}|{tip:%b}\.?) {tip.day}"
        if re.match(rf"MAGIC {venue} {name} Game Time Info: Date: {date} Time: {clock} Location:",
                    " ".join(section.split()), re.I):
            return section
    else:
        # The Wolves print ticket links and broadcasters between the fixture and analysis.
        top, label, body = section.partition("Why you should")
        teams = rf"Wolves {venue} {name}"
        header = re.match(rf"{tip:%A}(?: {teams}, {clock}|, {clock} {teams}\b)", " ".join(top.split()), re.I)
        if header and label:
            return header[0] + "\n" + label + body


def story_lines(blocks):
    return [line for block in blocks if (line := html.unescape(blocks_text([block])).strip())]


def printed_notes(team, blocks):
    """Older team pages use bold paragraphs or line breaks in place of headings."""
    labels = {"MIA": {"game notes", "series notes"}, "NYK": {"game notes", "news and notes"},
              "OKC": {"in the notes"}, "DEN": {"series notes"}, "IND": {"noteworthy"}, "WAS": {"other notes"}}
    if team in {"NOP", "CHA", "LAC", "MEM", "BKN", "DAL"}:
        lines = story_lines(blocks)
        if team == "NOP":
            # Each side has a record, previous game, projected lineup and notes.
            # Both sections are written by New Orleans, regardless of order.
            ends = [i for i, line in enumerate(lines) if line.startswith("Notes:")]
            if len(ends) == 2:
                # Older layouts put starters and the previous result on one line.
                width = ends[1] - ends[0]
                start = ends[0] + 1 - width
                if (2 <= width <= 4 and start >= 0
                        and all(re.search(r"\(\d{1,2}[-–]\d{1,2}", lines[i]) for i in (start, ends[0] + 1))):
                    return "\n".join(lines[start:ends[1] + 1])
        elif team == "MEM":
            first = next((i for i, s in enumerate(lines) if s.rstrip(":").lower() == "misc. notes"), None)
            last = next((i for i, s in enumerate(lines) if s.lower() == "one obscure stat"), None)
            if first is not None and last is not None and first < last < len(lines) - 1:
                return "\n".join(lines[first:last + 2])
        else:
            return "\n".join(s for s in lines if re.match(r"^(?:Game Notes|Notes):\s+", s, re.I))
    if team not in labels:
        return ""
    if team == "OKC":
        lines = story_lines(blocks)
        for i, line in enumerate(lines):
            if line.upper() in {"NEWS & NOTES", "SHOOTAROUND NOTES"} and i + 1 < len(lines):
                if lines[i + 1].startswith(("-", "•", "–")):
                    return "\n".join(lines[i:])
    if team == "IND":
        # Archived Drupal stories can be one block, including ticket offers.
        match = re.search(r"(?im)^[ \t]*Noteworthy:?[ \t]*\n(.+?)(?=^[ \t]*(?:Tickets|Last Meeting|"
                          r"Broadcast Information|Injury Report|Promotions|Game Night Special|Quotable)\b)",
                          blocks_text(blocks), re.S)
        return "Noteworthy\n" + match[1].strip() if match else ""
    if team == "MIA":
        # A legacy rundown can be one paragraph, including the broadcast
        # guide, ticket links and a table below the three series bullets.
        series = re.search(r"(?im)^[ \t]*Series Notes:[ \t]*(.+?)^[ \t]*What to watch for:", blocks_text(blocks), re.S)
        if series:
            bullets = [line.strip() for line in series[1].splitlines() if line.strip()]
            if len(bullets) == 3 and all(line.startswith("-") for line in bullets):
                return "Series Notes:\n" + "\n".join(bullets)
    for i, block in enumerate(blocks):
        lines = blocks_text([block]).splitlines()
        if not lines or lines[0].strip().rstrip(":").lower() not in labels[team]:
            continue
        if len(lines) > 1:
            return blocks_text([block])
        parts = [block]
        for part in blocks[i + 1:]:
            line = blocks_text([part])
            if part["type"] == "list" or (team == "NYK" and part["type"] == "paragraph"):
                parts.append(part)
                break
            if not line.startswith(("-", "•", "–")):
                break
            parts.append(part)
        return blocks_text(parts)
    return ""


def nets_opponent_section(lines):
    """The Nets close their previews with a single capsule on the visiting or host team."""
    starts = [i for i, s in enumerate(lines) if re.fullmatch(r"ABOUT THE [A-Z0-9 .\-]{2,28}", s)]
    if len(starts) == 1 and 1 <= len(lines) - starts[0] - 1 <= 6:
        return lines[starts[0]:]
    return []


def scouting_section(team, blocks):
    """Keep the explicitly labeled scouting report, excluding promotions and live game widgets."""
    if team not in {"GSW", "CHA", "OKC", "BKN", "PHI", "LAC", "DAL"}:
        return ""
    lines = story_lines(blocks)
    if team == "GSW" and len(lines) == 1:
        # On the archived game hub a single field holds both the page and the report.
        lines = [s.strip() for s in lines[0].splitlines() if s.strip()]
    if team == "BKN":
        # The archived format has the whole story in a single HTML field.
        # Check modern capsules that print a record once we know the fixture.
        lines = [s.strip() for s in "\n".join(lines).splitlines() if s.strip()]
        section = "\n".join(nets_opponent_section(lines))
        if len(blocks) == 1 or not re.search(r"\b\d{1,2}[-–]\d{1,2}\b", section):
            return section
    if team == "DAL":
        # Two team capsules from one publisher. Omit the betting lines
        # that sometimes appear between the other scouting observations.
        parts = []
        for line in lines:
            if re.match(r"About the [\w .’\-]{2,29}(?: \(\d{1,2}[-–]\d{1,2}\))?:", line, re.I):
                # Drop a provisional standings sentence that the editor marked for a later score check.
                line = re.sub(r"(?<=\.)[^.!?]*\bCHECK TONIGHT[’']S [A-Z -]+ RESULTS\b[^.!?]*\.", "", line)
                snippets = re.split(r"\s+(?:\.\s*\.\s*\.|…)\s+", line)
                parts.append(" . . . ".join(s for s in snippets if not re.search(
                    r"\b(?:bovada|odds(?:makers?)?|las vegas|vegasinsider\.com|sportsbook|over/under|favored by|"
                    r"point (?:underdogs?|favorites?|spread))\b", s, re.I)))
        if (len(parts) == 2 and all(len(s.split()) >= 40 and s.lower().startswith("about the ") for s in parts)
                and sum(bool(re.match(r"About the (?:Mavs|Mavericks)\b", s, re.I)) for s in parts) == 1):
            return "\n".join(parts)
    if team in {"PHI", "LAC"}:
        for i, line in enumerate(lines):
            if team == "PHI" and line.startswith("Opponent Outlook:") and line != "Opponent Outlook:":
                # The bold label can run into the first paragraph.
                lines[i:i + 1] = ["Opponent Outlook:", line.partition(":")[2].strip()]
                line = lines[i]
            if line.upper().rstrip(":") != "OPPONENT OUTLOOK":
                continue
            for j in range(i + 1, len(lines)):
                following = lines[j].lstrip("\u200b").strip()
                if re.match(r"Follow Along\b|@Sixers Social\b|^.{0,35}(?:Injury Report|(?:Key|Top) Performances)\b",
                            following, re.I):
                    opening = lines[:1] if i and len(re.findall(r"\(\d{1,2}[-–]\d{1,2}\)", lines[0])) == 2 else []
                    return "\n".join(opening + lines[i:j])
            break
    if team == "CHA":
        # Multi-game previews can have several opponents. Only take a single matchup.
        starts = [i for i, s in enumerate(lines) if s.upper().startswith("SCOUTING THE ")]
        if len(starts) == 2 and re.match(r"SCOUTING THE (?:BOBCATS|HORNETS)", lines[starts[0]], re.I):
            sections = []
            for i in starts:
                sections.append(lines[i])
                if len(lines[i].split()) < 12 and i + 1 < len(lines) and i + 1 not in starts:
                    sections.append(lines[i + 1])
            return "\n".join(sections)
    for i, line in enumerate(lines):
        if team == "OKC" and line.upper() == "SCOUTING REPORT" and len(lines) - i <= 4:
            return "\n".join(lines[i:])
        if team == "GSW" and re.match(r"^[A-Z .’\-]{2,27} SCOUTING REPORT", line):
            # The old template printed both records under the introduction.
            # The scouting text can also mention a potential record with a win.
            opening = []
            if i >= 3 and all(re.fullmatch(r"\(\d{1,2}[-–]\d{1,2}\)", s) for s in lines[1:3]):
                opening = lines[:3]
            if line.endswith("SCOUTING REPORT") and i + 1 < len(lines):
                line += "\n" + lines[i + 1]
            elif len(lines) - i <= 5:
                # The inline heading can introduce several short paragraphs.
                for paragraph in lines[i + 1:]:
                    if (len(paragraph.split()) < 15 or not SCOUTING.search(paragraph)
                            or re.search(r"\b(?:tickets?|promotion|sponsor|watch live)\b|https?://", paragraph, re.I)):
                        break
                    line += "\n" + paragraph
            # The city in the heading sometimes belongs to a prior opponent.
            # Keep the scouting prose and require it to name the actual opponent.
            return "\n".join(opening + ["SCOUTING REPORT", line.partition("SCOUTING REPORT")[2].strip()])
    return ""


def article_body(team, item):
    """Prefer the team's labeled scouting notes. Keep other previews identifiable by genre."""
    blocks = story_blocks(item)
    if "game notes" in item["title"].lower():
        return "game_notes", story_text(blocks)
    if team == "CHI" and BULLS_COLUMN.search(item["title"]):
        # This same column also runs after games. The game-night editions
        # end with an unrelated league roundup that can include final scores.
        text = re.split(r"(?im)^\s*(?:(?:CCI|NBA)?\s*24 SECONDS|Thanks for (?:reading|following) CCI)\b",
                        story_text(blocks), maxsplit=1)[0]
        return "matchup_preview", text.strip()
    labels = {"PHX": {"Series Notes", "Notes"}, "LAC": {"Five Things To Know", "Notes"},
              "IND": {"Noteworthy"}, "CHA": {"Additional Notes"}, "MIA": {"Game Notes"}, "MIN": set(), "SAC": set(),
              "POR": {"Series Notes", "News And Notes", "Trail Blazers Notes", "Injury Notes"}}
    parts = []
    if team in labels:
        inside = False
        for block in blocks:
            if block["type"] == "heading":
                heading = blocks_text([block]).strip().rstrip(":").title()
                inside = heading in labels[team] or heading in {"Game Notes", "Games Notes"}
                if team == "PHX" and heading.endswith(" Series Notes"):
                    inside = True
                if team == "MIN" and heading.startswith("What To Know About The "):
                    inside = True
                if team == "SAC" and heading.startswith("Kings Notes | "):
                    inside = True
            if inside:
                parts.append(block)
    elif team == "ORL":
        parts = [b for b in blocks if b["type"] == "paragraph"
                 and re.match(r"^(?:IN AND OUT|KEY STATS?):", inline_text(b.get("html") or ""), re.I)]
    elif team == "PHI":
        inside = False
        for block in blocks:
            line = blocks_text([block]).strip()
            if re.match(r"By The Numbers$|Here are the RAV4 Things to Know|Below are Six Stats to Know", line, re.I):
                inside = True
            if inside and re.search(r"^(Tonight.s Uniforms|Injury Report|[\w -]{1,30} Injury Report$|How to Watch|"
                                    r"Where to Watch|Quote(?:\(s\)|s)? to Note)", line, re.I):
                break
            if inside:
                parts.append(block)
    elif team == "GSW":
        for i, block in enumerate(blocks):
            if re.match(r"^COMPELLING NOTE:", blocks_text([block]), re.I):
                parts.append(block)
                if i + 1 < len(blocks) and re.match(r"^[\w ]{2,24}:", blocks_text([blocks[i + 1]])):
                    parts.append(blocks[i + 1])
    if parts:
        section = html.unescape(blocks_text(parts))
        if len(section.split()) >= 20:
            return "notes_section", section
    section = printed_notes(team, blocks)
    if len(section.split()) >= 20:
        return "notes_section", html.unescape(section)
    section = scouting_section(team, blocks)
    if len(section.split()) >= 60:
        return "scouting_section", section
    if team == "UTA" and any((b.get("text") or "").startswith("STATSUtah (") for b in blocks):
        # The CMS drops spaces between adjacent cells. Only restore whitespace
        # that the corresponding markup supports, preserving source line numbers.
        for i, block in enumerate(blocks):
            text = html.unescape(block.get("text") or "")
            if "\n" in text or not block.get("html"):
                continue
            spaced = " ".join(strip_html(block["html"]).split())
            if "".join(spaced.split()) == "".join(text.split()):
                blocks[i] = dict(block, text=spaced)
    return "matchup_preview", story_text(blocks)


def season_games(directory, *, include_scheduled=False):
    # A final scoreboard can report a delayed start. Do not extend the
    # collection window beyond a tipoff recorded before the game.
    slates = directory.parent / "prospective_notes"
    scheduled = {gid: game for path in sorted(slates.glob("????-??-??/manifest.json"))
                 for gid, game in json.loads(path.read_bytes())["games"].items()}
    games = []
    for path in sorted((directory / "raw").glob("????-??-??.json")):
        for event in json.loads(path.read_bytes())["events"]:
            game = normalize_game(event, path.name)
            if game:
                prior = scheduled.pop(game["game_id"], None)
                if prior:
                    if any(prior[k] != game[k] for k in ("away_abbr", "home_abbr", "game_date_et")):
                        raise ValueError(f"Pregame and final schedules disagree for {game['game_id']}")
                    game["scheduled_start_utc"] = iso(min(stamp(prior["tipoff_utc"]), stamp(game["scheduled_start_utc"])))
                games.append(game)
    if include_scheduled:
        for game in scheduled.values():
            day = datetime.fromisoformat(game["game_date_et"])
            games.append(dict(game, scheduled_start_utc=game["tipoff_utc"], season=day.year - (day.month < 7)))
    return earlier_tipoffs(games, directory)


def game_index(games):
    """Bound each search to one publisher and a week of possible tipoffs in UTC."""
    index = defaultdict(list)
    for game in sorted(games, key=lambda g: g["scheduled_start_utc"]):
        tip = stamp(game["scheduled_start_utc"]).astimezone(UTC)
        for team in (game["home_abbr"], game["away_abbr"]):
            for offset in range(8):
                index[team, tip.date() - timedelta(days=offset)].append(game)
    return index


def tagged_game(game, team, tags):
    """The old '@ TEAM' taxonomy names the opponent even for a home game."""
    day = datetime.fromisoformat(game["game_date_et"])
    away, home = game["away_abbr"], game["home_abbr"]
    opponent = away if team == home else home
    for ident, label in tags.items():
        label = " ".join(label.split())
        if label == f"{day:%Y%m%d}/{away}{home}":
            return True
        match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}) (.+)", label)
        if match and tuple(map(int, match.groups()[:3])) == (day.month, day.day, day.year):
            if match[4] in {f"{away}@{home} {ident}", f"@ {opponent} ({ident})"}:
                return True
    return False


def title_date_matches(title, day):
    """Titles may use slashes, dots, hyphens, or a month name. Avoid treating records as dates."""
    day = datetime.fromisoformat(day)
    # A site may reuse an earlier meeting's URL and both timestamps for a rematch.
    for weekday in re.findall(r"\b(" + "|".join(calendar.day_name) + r") (?:matin[eé]e|afternoon|night|evening)\b",
                              title, re.I):
        if weekday.lower() != day.strftime("%A").lower():
            return False
    for value in re.finditer(r"\b(\d{1,2})([/.-])(\d{1,2})(?:\2(20\d{2}|\d{2}))?\b", title):
        # The 76ers often put the season game number, e.g. 31/82, in the headline.
        if not value[4] and (value[2] != "/" or value[3] == "82"):
            continue
        if (int(value[1]), int(value[3])) != (day.month, day.day):
            return False
        if value[4] and value[4] not in {day.strftime("%Y"), day.strftime("%y")}:
            return False
    for month, dom, year in re.findall(
            r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(20\d{2}))?", title, re.I):
        if month.title() not in MONTH_NAMES:
            continue
        if (MONTHS[month[:3].lower()], int(dom)) != (day.month, day.day) or year and int(year) != day.year:
            return False
    return True


def dated_path(path, day):
    day = datetime.fromisoformat(day)
    month = rf"(?:0?{day.month}|{day:%b}|{day:%B})"
    return bool(re.search(rf"(?<!\d)(?:{day:%Y%m%d}|{day:%y%m%d}|{day:%m%d%y}|{day:%Y/%m/%d}|"
                          rf"{month}-0?{day.day}-{day.year}|{day.year}-0?{day.month}-0?{day.day})(?!\d)", path, re.I))


def dated_header(opening, day):
    """The Blazers printed the fixture and local tip time above the series notes."""
    day = datetime.fromisoformat(day)
    return bool(re.search(rf"{day:%A, %B} 0?{day.day}, {day.year}\s*•\s*\d{{1,2}}:\d\d\s*[ap]m\b",
                          opening[:180], re.I))


def mentions_opponent(game, team, text):
    other = "home" if team == game["away_abbr"] else "away"
    code = game[other + "_abbr"]
    city, nickname = game[other + "_team"].rsplit(" ", 1)
    aliases = [nickname, *NICKNAMES.get(code, [])]
    # The city alone cannot distinguish the two LA franchises.
    if code not in {"LAL", "LAC"}:
        aliases.append(city.removesuffix(" Trail"))
    return (any(re.search(r"\b" + re.escape(name) + r"\b", text, re.I) for name in aliases)
            or bool(re.search(r"\b" + code + r"\b", text)))


def candidate_title(title, *, notes_column=False, fixture_hint=False):
    # Keep dated titles and team records distinct from headlines with final scores.
    title = re.sub(r"\(\d{1,2}[-–]\d{1,2}(?:, \d{1,2}[-–]\d{1,2} (?:away|home))?\)", "", title, flags=re.I)
    # Regular-season previews can discuss the playoff race or the All-Star break.
    preview = PREVIEW.search(title) or notes_column
    if preview or fixture_hint or FIXTURE.search(title):
        title = re.sub(r"\b(?:(?:playoff|play-in)[- ](?:race|push|picture|position(?:ing)?|spots?|hopes|berth|"
                       r"implications|hunt|seed(?:ing)?|chase|fortunes|business|contender|re-?match|bound|"
                       r"chatter|goal|feel|type|altering)|(?:close[sd]? in on|secure|miss|rhythm for) (?:the )?playoffs|"
                       r"playoffs or play-in|like (?:a )?playoff series|last season['’]s playoff loss|"
                       r"playoff, lottery implications|sprint to the playoffs|playoffs approaching|potential playoff preview)\b",
                       "", title, flags=re.I)
    if preview:
        title = re.sub(r"\b(?:all[- ]star break|wrap up (?:lengthy )?(?:home ?stand|road trip|seeding games)|"
                       r"on fan appreciation night)\b",
                       "", title, flags=re.I)
    if "game preview" in title.lower():
        title = re.sub("^Get tickets to Timberwolves", "Timberwolves", title, flags=re.I)
    if "recap" in title.lower() and not re.search(r"recap.*\bpreview\b", title, re.I):
        return False
    if notes_column:
        # A player-status headline can lead into a separate, verified matchup section.
        return not EXCLUDE.search(title)
    if STATUS_ONLY.search(title) and not re.search(r"\bpreview\b|how to watch|game notes", title, re.I):
        return False
    return not EXCLUDE.search(title) and bool(fixture_hint or PREVIEW.search(title) or FIXTURE.search(title)
                                             or BULLS_COLUMN.search(title))


def preview_content(team, title, text):
    """Drop broadcast guides, event promotions and daily link roundups with no scouting."""
    # A recap published after the first meeting can precede the next one by a day.
    if re.search(r"\bKEY MOMENT\b", text) and re.match(
            r"^\w+ \d{1,2}, 20\d\d .{3,36} \d{2,3} .{3,36} \d{2,3}\b", " ".join(text[:160].split())):
        return False
    # Rematch recaps may use "tonight" in a player quote and mention the
    # next game in the closing paragraph. Check the opening for a result.
    if (re.search(r"\b(?:vs|versus)\b", title, re.I) and not PREVIEW.search(title)
            and re.search(r"\bwhen (?:they|the \w+) (?:downed|defeated|beat|lost to|fell to|outlasted|edged) "
                          r".{1,50}\b\d{2,3}[-–]\d{2,3}\b|\b\d{2,3}[-–]\d{2,3}\b.{0,64} in front of "
                          r"(?:a )?(?:\w+ )?crowd\b", " ".join(text[:650].split()), re.I)):
        return False
    if team == "NOP" and re.search(r"^How to Watch|things to know about the Pelicans on", title, re.I):
        # These TV listings and daily digests include old box scores.
        return False
    if team == "MIN" and title.lower().startswith("get tickets"):
        return False
    if re.search(r"\bgame[ -]?day blog\b", title, re.I) and not text.startswith("Pregame "):
        return False
    if re.search(r"Pregame Post-Ups|Everything You Need to Know|Injury Report", title, re.I):
        return len(SCOUTING.findall(text)) >= 3
    return True


def reports_final(game, team, text):
    """A recap can put the publisher and the result in separate paragraphs."""
    home, away = game["home_score"], game["away_score"]
    score = rf"(?<!\d)(?:{home}{DASH}{away}|{away}{DASH}{home})(?!\d)"
    if not re.search(score, text):
        return False
    result = (r"\s+(?:\w+ ){0,3}(?:(?:win|victory) (?:over|against)|loss to|defeat (?:of|at|against|by)|"
              r"(?:trouncing|rout) of)\s+([^\n.,;]{1,45})")
    weekday = datetime.fromisoformat(game["game_date_et"]).strftime("%A")
    reverse = (r"\b(?:losing to|lost to|defeat(?:ed|ing)|beat(?:ing)?|fell to|falling to) ([^\n.,;]{1,45}),? "
               rf"{score},? (?:on )?{weekday}\b")
    return any(mentions_opponent(game, team, m[1]) for pattern in (score + result, reverse)
               for m in re.finditer(pattern, text, re.I))


def section_names_opponent(game, team, kind, body):
    """An explicit matchup heading can follow a long column about the posting team."""
    if team == "BKN" and kind == "matchup_preview":
        headings = re.findall(r"^ABOUT THE [A-Z0-9 .\-]{2,28}$", body, re.M)
        return len(headings) == 1 and mentions_opponent(game, team, headings[0])
    if kind == "scouting_section":
        # A matchup line with both records can precede this heading.
        if outlook := re.search(r"(?im)^Opponent Outlook\b", body):
            return mentions_opponent(game, team, body[outlook.end():outlook.end() + 240])
        headings = re.findall(r"^About the ([^:\n]{1,40})(?::|$)", body, re.I | re.M)
        return any(mentions_opponent(game, team, heading) for heading in headings)
    if kind != "notes_section":
        return False
    if team == "NOP":
        teams = re.findall(r"^([A-Z .]+) \(\d{1,2}[-–]\d{1,2}", body, re.M)
        return (len(teams) == 2 and "NEW ORLEANS" in teams
                and any(mentions_opponent(game, team, name) for name in teams if name != "NEW ORLEANS"))
    return body.upper().startswith("SERIES NOTES") and mentions_opponent(game, team, body[:240])


def legacy_article(markup, url, captured, *, revision=False):
    """Read only the story field or the dated preview tab of an archived team page."""
    title, = re.findall(r"<title\b[^>]*>(.*?)</title>", markup, re.I | re.S)
    path = urlsplit(url).path.rstrip("/")
    field_pattern = r'<div class="[^"]*\bfield-name-body\b[^"]*">'
    tab = re.fullmatch(r"/warriors/gameday/(20\d{6})", path) if 'id="previewText"' in markup else None
    bucks = not revision and re.fullmatch(r"/bucks/gameday/(20\d{6})", path)
    boston = re.fullmatch(r"/celtics/game_preview/preview-(20\d{6})-([A-Z]{6})\.html", path)
    # Migrated editions use the same slugs but place the article in a
    # single story field. The original layout also wrapped unrelated panels.
    cavs = not revision and re.fullmatch(r"/cavaliers/news/gameday-preview-[\w-]+-\d{6}", path)
    cavs_table = re.fullmatch(r"/cavaliers/preview/[a-z]{6}-(\d{6})", path)
    pacers = (not revision and re.fullmatch(r"/pacers/preview-pacers-[\w-]+-\d{6}", path)
              and 'id="left_side"' in markup)
    original = not revision and "field-name-body" not in markup
    houston = original and path.startswith("/rockets/news/game-day-rockets-")
    wolves = original and path.startswith("/timberwolves/news/scouting-report-wolves-")
    node = r'<div id="node-\d+" class="node odd full-node node-type-story">\s*<div class="inner">\s*'
    content = r'<div class="content clearfix">'
    posted_day = hub_day = alternate_headline = None
    if tab:
        if (f'id="pid-gameday-{tab[1]}"' not in markup or f'id="pagecontainer" name="{tab[1]}"' not in markup
                or not title.startswith("Gameday: Warriors ")):
            raise ValueError("Mismatched archived game page")
        field_pattern = r'<div id="previewText"[^>]*>'
    elif not revision and re.fullmatch(r"/sixers/games/\d{6}-(?:vs|at)-[a-z-]+-preview", path):
        if (f'id="pid-games-{path.split("/")[-1]}"' not in markup or not title.startswith("Game Night: ")):
            raise ValueError("Mismatched Sixers game page")
        field_pattern = node + content
    elif houston or wolves:
        # Rockets Game Day later contains live and postgame updates under
        # the same URL. Only accept an archived, same-day pregame copy.
        link, = re.findall(r'<meta property="og:url" content="([^"]+)"', markup)
        posted_day = captured.astimezone(ET).date()
        if (link != url or f'id="pid-news-{path.split("/")[-1]}"' not in markup
                or not title.startswith("Game Day: Rockets " if houston else "Scouting Report: Wolves ")):
            raise ValueError("Mismatched team story")
        if houston:
            if f"/{posted_day:%Y/%m/con%m%d%Y}.jpg" not in markup:
                raise ValueError("Game Day image date disagrees with the capture")
            field_pattern = node + content
        else:
            submitted = (r'<div class="meta">\s*<span class="submitted">Submitted by \w+ on '
                         rf'{posted_day:%a, %Y-%m-%d} \d\d:\d\d</span>\s*</div>\s*')
            field_pattern = node + submitted + content
    elif boston:
        # The old Drupal pages have many content panels but only one credited story.
        posted_day = datetime.strptime(boston[1], "%Y%m%d").date()
        identifier = f"pid-game-preview-preview-{boston[1]}-{boston[2].lower()}html"
        if (f'id="{identifier}"' not in markup
                or not re.match(r"Game Preview: (?:Celtics |[A-Za-z ]+ at Celtics \|)", title)
                or f'<h1 class="title">{title.split(" | ")[0]}</h1>' not in markup):
            raise ValueError("Mismatched archived game preview")
        field_pattern = (r'<div class="content clearfix">(?=\s*<p class="byline">\s*'
                         r'By STATS LLC and Associated Press<br />\s*'
                         rf'{posted_day:%B} {posted_day.day}, {posted_day.year}<br />)')
    elif cavs or pacers:
        canonical, = re.findall(r'<meta property="og:url" content="([^"]+)"', markup, re.I)
        target = urlsplit(html.unescape(canonical))
        identifier = ("pid-news-" if cavs else "pid-") + path.split("/")[-1]
        prefix = "GameDay Preview: Cavs " if cavs else "Game Preview: Pacers "
        if (target.hostname != "www.nba.com" or target.path.rstrip("/") != path
                or f'id="{identifier}"' not in markup or not title.startswith(prefix)):
            raise ValueError("Mismatched archived team preview")
        field_pattern = r'<div id="left_side">'
    else:
        canonical, = re.findall(r'<link\b[^>]*rel="canonical"\s+href="([^"]+)"', markup, re.I)
        target = urlsplit(html.unescape(canonical))
        if target.hostname != "www.nba.com" or target.path.rstrip("/") != path:
            raise ValueError("Archived article has a different canonical URL")
        # Two layouts display the fixture date instead of a byline date.
        # Require same-day publication and the full NewsArticle metadata.
        if "__post-date" not in markup and (hub := re.fullmatch(r"/warriors/gameday/(20\d{6})/preview", path)):
            # Early captures use the receipt. Later copies need the original
            # revision clocks and the same fixture in both page headings.
            hub_day = datetime.strptime(hub[1], "%Y%m%d").date()
            if (f'ng-init="thisGameID={hub[1]}"' not in markup
                    or not title.startswith("Game Preview: Warriors ")
                    or not title.split(" | ")[0].endswith(f" - {hub_day.month}/{hub_day.day}/{hub_day:%y}")
                    or revision and f'<h1>{title.split(" | ")[0]}</h1>' not in markup):
                raise ValueError("Mismatched Warriors preview")
        elif cavs_table:
            hub_day = datetime.strptime(cavs_table[1], "%y%m%d").date()
            if not title.endswith("Rocket Mortgage Game Preview | Cleveland Cavaliers"):
                raise ValueError("Unexpected Cavaliers game page")
        elif bucks:
            # Adjacent games can share a stale pregame panel. Use only a
            # same-day capture and verify the game's own tag and local clock.
            local = captured.astimezone(ET)
            if (bucks[1] != local.strftime("%Y%m%d") or title != f"Gameday: {local:%m/%d/%y} | Milwaukee Bucks"
                    or f'gamedayGameCode: "{bucks[1]}"' not in markup):
                raise ValueError("Mismatched Bucks game page")
            opponent, = re.findall(rf'tags: "MILv([A-Z]{{3}}) - {local:%m/%d/%y}"', markup)
            start, = re.findall(r'id="detailStatus">(\d{1,2}:\d\d[AP]M)</div>', markup)
            city, = re.findall(r'id="detailLocation">\s*<p>([A-Za-z .]+), [A-Z]{2}:', markup)
        elif revision and re.fullmatch(r"/blazers/gamedayhub/[\w-]+/\d{6}", path):
            day, = re.findall(r'data-gameurl="(\d{8})/[A-Z]{3}POR"', markup)
            posted_day = datetime.strptime(day, "%Y%m%d").date()
        elif revision and re.fullmatch(r"/wizards/game-preview-[\w-]+-\d{6}", path):
            day, = re.findall(r'<li>([A-Z][a-z]+ \d{1,2}, 20\d\d) - \d{1,2}:\d\d [ap]m</li>', markup)
            posted_day = datetime.strptime(day, "%B %d, %Y").date()
        else:
            if '<div class="node-body">' in markup and "field-name-body" not in markup:
                field_pattern = r'<div class="node-body">'
                posted, = re.findall(r"Posted:\s*([A-Za-z]{3}\.? \d{1,2}, 20\d\d)\s*<", markup)
            else:
                posted, = re.findall(r'__post-date">Posted:\s*([A-Za-z]+ \d{1,2}, 20\d\d)<', markup)
            posted_day = datetime.strptime(posted.replace(".", ""), "%b %d, %Y").date()
        if (revision and path.startswith(("/blazers/gamedayhub/", "/wizards/game-preview-"))
                and not path.endswith(posted_day.strftime("%m%d%y"))):
            raise ValueError("Archived fixture date disagrees with the permalink")
        if not revision and posted_day and not 0 <= (captured.date() - posted_day).days <= 7:
            raise ValueError("Stale article in archive")
    metadata = {}
    for script in re.findall(r'<script\b[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', markup, re.I | re.S):
        item = json.loads(script)
        if isinstance(item, dict) and item.get("@type") in {"Article", "NewsArticle"}:
            if metadata:
                raise ValueError("Ambiguous story metadata")
            metadata = item
    author = {}
    if revision or cavs_table:
        publisher = "NBA.com/" + path.split("/")[1]
        pacific = ZoneInfo("America/Los_Angeles")
        zone = {"NBA.com/lakers": pacific, "NBA.com/warriors": pacific,
                "NBA.com/blazers": pacific, "NBA.com/clippers": pacific,
                "NBA.com/nuggets": ZoneInfo("America/Denver"),
                "NBA.com/bulls": ZoneInfo("America/Chicago")}.get(publisher, ET)
        # Older HTTP captures can already cite the HTTPS edition. Both
        # metadata links must agree, with no other change to the URL.
        article_url = metadata.get("url")
        original = re.sub(r"^http://www\.nba\.com:80/", "http://www.nba.com/", url)
        if cavs_table:
            # Some original links carry referral parameters. The canonical
            # URL and both article URLs must still identify the dated fixture.
            original = original.partition("?")[0]
            if canonical != article_url or metadata.get("author") != ["mgold"]:
                raise ValueError("Inconsistent Cavaliers game page credit")
            author["name"] = metadata["author"][0]
        headline = html.unescape(metadata.get("headline", "")).split()
        if headline != html.unescape(title.rsplit(" | ", 1)[0]).split():
            # Philadelphia sometimes uses a dated fixture for the tab title
            # and a separate headline for the same story. Verify both below.
            heading = " ".join(headline)
            if (not re.fullmatch(r"/sixers/20\d\d/\d\d/\d\d/76ers-vs-[a-z-]+-preview", path)
                    or "Philadelphia 76ers" not in title or "Preview" not in title
                    or re.findall(r"<h1>([^<]+)</h1>", markup) != [heading]
                    or f'<meta property="og:title" content="{heading} | Philadelphia 76ers"' not in markup):
                raise ValueError("Inconsistent archived headline")
            alternate_headline = heading
        clocks = [metadata.get(key, "") for key in ("dateCreated", "datePublished", "dateModified")]
        if (metadata.get("@type") != "NewsArticle" or not metadata.get("author")
                or (metadata.get("publisher") or {}).get("name") != publisher
                or article_url not in (url, original, re.sub("^http://", "https://", original))
                or metadata.get("mainEntityOfPage") != article_url
                or not all(t and re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ", t) for t in clocks)
                or not clocks[0] == clocks[1] <= clocks[2]):
            raise ValueError("Inconsistent archived publisher revision")
        local_day = stamp(clocks[1]).astimezone(zone).date()
        if hub_day:
            if (not 0 <= (hub_day - local_day).days <= (2 if cavs_table else 1)
                    or stamp(clocks[2]).astimezone(zone).date() != hub_day):
                raise ValueError("Archived revision disagrees with the game day")
        elif local_day != posted_day:
            raise ValueError("Inconsistent archived publisher revision")
        # The byline script names the wire even when the CMS lists a posting editor.
        credit = re.search(r'addByline\((?:[^()\n]*?,\s*)?"(STATS LLC|FIELD LEVEL MEDIA)"', markup, re.I)
        if credit:
            author["name"] = credit[1].upper()
    # A pre-tip capture can include unpublished drafts and stale embeds in the HTML.
    markup = re.sub(r"<!--.*?-->|<blockquote\b[^>]*class=\"(?:instagram-media|twitter-(?:tweet|video))\".*?</blockquote>",
                    "", markup, flags=re.S | re.I)
    markup = re.sub(r"<(?:script|style)\b[^>]*/\s*>", " ", markup, flags=re.I)
    markup = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", markup, flags=re.I | re.S)
    if bucks:
        # Leave the series table, broadcast guide, live score and recap
        # outside the labeled list of opponent notes.
        panel, = re.findall(r'id="pregameStory">\s*<div class="story col-sm-8">(.*?)</div>', markup, re.S)
        header, = re.finditer(r"<h([23])>Bucks Shots</h\1>", panel)
        detail = panel[header.end():]
        bullets = re.findall(r"<li>([^<]+)</li>", detail)
        if ("ALL-TIME SERIES" not in detail or len(bullets) < 4
                or detail.count("<li>") != len(bullets) or detail.count("</li>") != len(bullets)):
            raise ValueError("Incomplete Bucks scouting notes")
        body = "Bucks Shots\n" + "\n".join(" ".join(html.unescape(s).split()) for s in bullets)
    elif cavs:
        # Stop before broadcast details, ticket offers and the next opponent.
        summary, = re.findall(r"<h3>Game Summary</h3>(.*?)<h3>Where to Catch the Action</h3>", markup, re.S)
        body = strip_html(summary)
    else:
        field, = re.finditer(field_pattern, markup, re.I)
        depth = 1
        for tag in re.compile(r"</?div\b[^>]*>", re.I).finditer(markup, field.end()):
            depth += -1 if tag[0].startswith("</") else 1
            if not depth:
                body = strip_html(markup[field.end():tag.start()])
                break
        else:
            raise ValueError("Incomplete archived article")
    if houston:
        header, marker, analysis = body.partition("Pre-game:")
        if not marker or "Jason Friedman" not in header or not analysis.strip().endswith(
                "All stats courtesy of NBA.com except where otherwise noted."):
            raise ValueError("Incomplete Rockets pregame analysis")
        author = {"name": "Jason Friedman"}
        body = marker + "\n" + analysis.strip()
    if wolves:
        # The broadcast header and introductory streak can predate an
        # opponent's back-to-back. Start at the tip listing in the story.
        report, = re.findall(r"(?ms)\b(Tipoff is set for .+?)^\s*For more news and notes on the team follow\b", body)
        if "Alex Conover" not in body or "Injury Report" not in report or "Probable Starters" not in report:
            raise ValueError("Incomplete scouting report")
        author = {"name": "Alex Conover"}
        body = report.strip()
    if path.startswith("/cavaliers/preview/"):
        body = re.sub(r"(?m)^\s*Predict & Win:\s+Guess the score and win tickets!\s*$", "", body)
    if revision or path.startswith("/cavaliers/preview/"):
        if path.startswith(("/cavaliers/preview/", "/cavaliers/news/preview-", "/cavaliers/news/gameday-preview-")):
            body = re.split(r"(?m)^\s*Where to Catch the Action", body, maxsplit=1)[0]
            body = re.sub(r"(?ms)^\s*(?:BROADCAST INFO|Game Info)\s*\n.*?"
                          r"(?=^\s*(?:Current|Probable) Starters/Status Update)", "", body)
            body = re.sub(r"(?ims)^\s*(?:Cavs|Cavaliers) [^\n]+\n\s*From where to catch.*?Game Notes:\s*\n[^\n]*"
                          r"(?:\nDiscuss Forum:\n[^\n]*)?", "", body)
            body = re.sub(r"(?m)^\s*Get Tickets:\s+Great seats are still available!\s*$", "", body)
        if path.startswith("/wizards/game-preview-"):
            body = re.split(r"(?m)^\s*The action kicks off at ", body, maxsplit=1)[0]
        if path.startswith("/blazers/gamedayhub/"):
            body = re.sub(r"(?m)^[^\n]{0,45}tip-off at [^\n]+Fans can also listen [^\n]*$", "", body)
        if path.startswith("/grizzlies/"):
            body = re.split(r"(?m)^\s*Grizzlies E-News\s*$", body, maxsplit=1)[0]
        if path.startswith("/clippers/"):
            body = re.sub(r"^\s*\d+:\d{2}pm PT\s*\|\s*Fox Sports Prime Ticket\s*\|\s*AM 570 LA Sports\s*", "", body)
        if path.startswith("/timberwolves/"):
            footer = (r"\s+(?:You can read our scouting report and get more information on how to watch "
                      r"|You can read more about the contest and find out how to buy tickets in our "
                      r"|For more news and notes on the team follow ).*$")
            body = re.sub(footer, "", body.rstrip())
            body = re.sub(r"(?im)^\s*Where to (?:Watch|Listen)(?::| )[^\n]*$", "", body)
        if path.startswith("/kings/blog/preview-"):
            body = re.split(r"(?m)^\s*Broadcast Information\s*$", body, maxsplit=1)[0]
        if path.startswith(("/raptors/game-day-", "/raptors/gameday", "/raptors/gamepreview-")):
            body = re.sub(r"(?m) Follow +@Raptors on Twitter +for updates [^\n]*$", "", body)
            body = re.sub(r"(?m)^[^\n]*pic\.twitter\.com/\w+\s*\n— Toronto Raptors \(@Raptors\)[^\n]*$", "", body)
            body = re.sub(r"(?m)^[ \t]*(?:#WeTheNorth|_{5,}|\u200e|Remember to get to [^\n]*pregame party[^\n]*"
                          r"|It’s a new day and a new game but let’s just watch[^\n]*)[ \t]*$", "", body)
            body = re.sub(r" (?:Watch more from|More from) [^.\n]+ \( mobile users click here \)\.", "", body)
            body = body.replace(" ( mobile users click here )", "")
        if path.startswith("/warriors/gameday/"):
            body = re.sub(r"(?m)^\s*(?:FIND TICKETS|RADIO:[^\n]*)\s*$", "", body)
            body = re.sub(r"(?ms)^\s*HOOPS FOR TROOPS\s*\n.*?(?=^\s*LAST TIME OUT\b)", "", body)
        if path.startswith("/heat/news/"):
            body = re.sub(r"(?m) +Get your tickets now to the Road Rally[^\n]*$", "", body)
            body = re.sub(r"(?m)^\s*For live in-game updates [^\n]*on Twitter\.\s*$", "", body)
        if path.startswith("/sixers/news/"):
            body = re.sub(r"^\s*[^\n]*\|\s*TV: [^\n]*\|\s*Radio: [^\n]*\|\s*TICKETS\s*\n", "", body)
        body = "\n".join(line.strip() for line in body.splitlines() if line.strip() and not re.match(
            r"(?:Watch:|Listen:|Broadcast info:|For the Grizzlies complete game notes,)", line.strip(), re.I)
                          and not (path.startswith("/timberwolves/") and line.strip().lower() == "tickets"))
    # Some Drupal captions consist solely of an image filename.
    body = re.sub(r"(?im)^[ \t]*[\w.-]+\.(?:jpe?g|gif|png)[ \t]*(?:\n|$)", "", body)
    paragraphs = [s.strip() for s in body.splitlines() if s.strip()] if tab else [body]
    article = dict(author=author, title=title.rsplit(" | ", 1)[0], permalink=url, status="publish", type="article",
                   date=metadata.get("datePublished"), modified=metadata.get("dateModified"),
                   posted_day=posted_day.isoformat() if posted_day else None, alternate_headline=alternate_headline,
                   contentExpanded=[dict(type="paragraph", text=s) for s in paragraphs])
    if bucks:
        article["bucks_fixture"] = (opponent, start, city)
    return article


def crawl_time(raw, meta):
    """Check Common Crawl capture time, byte range and CDX payload digest."""
    available = stamp(meta["warc_date"])
    if (available != utc(meta["timestamp"]) or not meta["filename"].startswith("crawl-data/")
            or meta["warc_url"] != "https://data.commoncrawl.org/" + meta["filename"]
            or meta["warc_offset"] != int(meta["offset"]) or meta["warc_length"] != int(meta["length"])
            or base64.b32encode(hashlib.sha1(raw).digest()).decode() != meta["digest"]):
        raise ValueError("Invalid Common Crawl receipt")
    return available


def archive_time(url, raw, archive):
    """Bind an archived revision to both the original URL and the CDX payload digest."""
    if archive.get("warc_url"):
        if archive["url"] != url or archive["warc_truncated"] or archive.get("replay_url"):
            raise ValueError("Wrong or incomplete Common Crawl article")
        return crawl_time(raw, archive)
    replay = REPLAY.fullmatch(archive["replay_url"])
    captured = parsedate_to_datetime(archive["memento_datetime"])
    if (not replay or replay[2] != url or utc(replay[1]) != captured
            or base64.b32encode(hashlib.sha1(raw).digest()).decode() != archive["cdx_digest"]):
        raise ValueError("Archive receipt does not match article")
    return captured


def fixture_records(game, opening, before):
    """Each record must follow its own team in the preview, in either home/away order."""
    if "home_score" not in game:
        return False
    records = list(re.finditer(r"\((\d{1,2})[-–](\d{1,2})(?:, [^)]+)?\)", opening[:510]))
    if len(records) != 2:
        return False
    parts = (opening[:records[0].start()], opening[records[0].end():records[1].start()])
    for order in (("home", "away"), ("away", "home")):
        if all(tuple(map(int, record.groups())) == before[game["game_id"], side]
               and mentions_opponent(game, game[other + "_abbr"], part)
               for record, part, side, other in zip(records, parts, order, reversed(order))):
            return True
    return False


def fixture_sentence(game, team, opening, same_day):
    """An opponent, game day and matchup reference must occur together."""
    weekday = datetime.fromisoformat(game["game_date_et"]).strftime("%A")
    relative = r"tonight|this (?:afternoon|evening)|today at \d{1,2}" if same_day else "tomorrow"
    # A printed start time or game number often separates the weekday from the opponent.
    opening = re.sub(r"\b([ap]\.m)\.(?=\s+(?:[a-z]|[ECMP][DS]?T\b))|\b(No)\.(?=\s+\d)", r"\1\2", opening)
    for line in re.split(r"(?<=[.!?])\s+|\n", opening):
        if (re.search(rf"\b(?:{weekday}|{relative})\b", line, re.I)
                and re.search(r"\b(?:faces?|hosts?|hosting|visits?|meet|against|play|playing|takes? on|"
                              r"showdown|battle|tilt|rematch|match[ -]?up|game|contest|invade|"
                              r"tip[ -]?off|collide|square off|match wits with)\b", line, re.I)
                and mentions_opponent(game, team, line)):
            return True
    return False


def match_article(games, team, reference, tags, path, title, opening, before):
    """Find a single fixture. A passing mention of another team is never a fixture tag."""
    if isinstance(games, dict):
        games = games.get((team, reference.astimezone(UTC).date()), [])
    upcoming = [g for g in games if team in (g["away_abbr"], g["home_abbr"])
                and reference < stamp(g["scheduled_start_utc"]) <= reference + timedelta(days=7)]
    tagged = [g for g in upcoming if tagged_game(g, team, tags)]
    if len(tagged) == 1:
        return tagged[0], None
    # Some sites reused old fixture tags. Corroborate the headline and
    # lead with an exact dated permalink, printed fixture or both teams' records.
    if tags:
        records = sorted(tuple(map(int, pair)) for pair in
                         re.findall(r"\((\d{1,2})[-–](\d{1,2})(?:, [^)]+)?\)", title))
        matches = []
        for game in upcoming:
            if not (PREVIEW.search(title) and mentions_opponent(game, team, title)
                    and mentions_opponent(game, team, opening)):
                continue
            if dated_path(path, game["game_date_et"]):
                matches.append((game, "dated_path"))
            elif "game notes" in title.lower() and dated_header(opening, game["game_date_et"]):
                matches.append((game, "dated_header"))
            elif ("game notes" in title.lower() and "home_score" in game
                  and records == sorted(before[game["game_id"], side] for side in ("home", "away"))):
                matches.append((game, "both_pregame_records"))
        if not matches:
            day = reference.astimezone(ET).date().isoformat()
            for game in upcoming:
                if game["game_date_et"] != day:
                    continue
                named = mentions_opponent(game, team, title)
                if (named or PREVIEW.search(title)) and fixture_records(game, opening, before):
                    matches.append((game, "printed_team_records"))
                elif named and fixture_sentence(game, team, opening[:500], same_day=True):
                    matches.append((game, "game_day_sentence"))
        return matches[0] if len(matches) == 1 else (None, None)
    # On back-to-backs a preview for the second game can appear before
    # the first game tips. Only a dated URL can bypass the nearer game.
    dated = [g for g in upcoming if dated_path(path, g["game_date_et"])]
    if len(dated) == 1 and mentions_opponent(dated[0], team, title):
        return dated[0], None
    nearest = min(upcoming, key=lambda g: stamp(g["scheduled_start_utc"]), default=None)
    if nearest:
        until_tip = stamp(nearest["scheduled_start_utc"]) - reference
        if until_tip <= timedelta(days=2):
            return nearest, None
        # Do not carry a preview for an earlier meeting forward to a rematch.
        weekday = datetime.fromisoformat(nearest["game_date_et"]).strftime("%A")
        if (until_tip <= timedelta(days=3) and mentions_opponent(nearest, team, title)
                and mentions_opponent(nearest, team, opening)
                and re.search(rf"\b{weekday}\b", title + " " + opening, re.I)):
            return nearest, "early_preview"
    return None, None


def feed_item(team, url, api_url, markup):
    """Recover a single published article when a legacy permalink has disappeared."""
    site = SITE.get(team, SLUGS[team])
    base = f"https://www.nba.com/{site}/api/content/"
    prefix, _, number = api_url.rpartition("?page=")
    feed = prefix.removeprefix(base)
    if (not prefix.startswith(base) or feed not in ("category/news", EXTRA_FEEDS.get(team))
            or not re.fullmatch(r"[1-9]\d*", number)):
        return None
    page = json.loads(markup)
    n = int(number)
    if (page["entity"]["slug"] != feed.split("/")[-1] or n > page["pages"]
            or page["pageNext"] != (n + 1 if n < page["pages"] else False)):
        return None
    matches = [i for i in page["items"] if i.get("permalink") == url]
    if len(matches) != 1:
        return None
    item = matches[0]
    if item.get("timestamp") and int(item["timestamp"]) != int(stamp(item["date"]).timestamp() * 1000):
        return None
    return item


def article_has_result(text, game, *, check_attribution=False):
    """Disambiguate one team's entering record from its opponent's eventual record."""
    flags = postgame_flags(text, game)
    if not flags:
        return False
    # Check the subject only in a pre-cutoff capture or reviewed team section.
    # A second occurrence or any other result flag still excludes the story.
    if check_attribution and len(flags) == 1:
        for side, other in (("home", "away"), ("away", "home")):
            w, l = game[side + "_record_before"]
            if flags[0] != f'post_game_record:{game[other + "_team"]}:{w}-{l}':
                continue
            label = re.escape(nickname(game[side + "_team"]))
            record = rf"(?<![\d-]){w}{DASH}{l}(?![\d-])"
            if len(re.findall(record, text)) != 1:
                continue
            city = game[side + "_team"].rsplit(" ", 1)[0].removesuffix(" Trail")
            if (re.search(rf"\b{label} (?:have (?:lost|won) \w+ in a row and )?are {record}|"
                          rf"\b{label} are riding a \w+-game (?:win|losing) streak and currently hold an? {record} record|"
                          rf"\boverall record \({record}\), the {label}\b", text)
                    or re.search(rf"\b{label} \({record}\)", text)
                    or city not in ("Los Angeles", "LA") and re.search(rf"\b{re.escape(city)} \({record}\)", text)):
                return False
    return True


def nearby_games(games, game, revision):
    if not isinstance(games, dict):
        return games
    day = (revision.astimezone(UTC) - timedelta(minutes=90)).date()
    return [g for team in (game["home_abbr"], game["away_abbr"]) for g in games.get((team, day), ())]


def premature_result(game, fixtures, before, text, revision, cutoff):
    """Screen retrospective editions for signs of an unrecorded later edit.

    Only check earlier fixtures. Use 90 minutes from scheduled tip as a
    conservative lower bound on a completed game, not its actual end time.
    """
    margin = timedelta(minutes=90)
    for previous in fixtures:
        if previous["game_id"] == game["game_id"] or "home_score" not in previous:
            continue
        tip = stamp(previous["scheduled_start_utc"])
        if not revision - margin <= tip < cutoff - margin:
            continue
        sides = {previous["home_abbr"], previous["away_abbr"]}
        common = sides & {game["home_abbr"], game["away_abbr"]}
        a, b = previous["home_score"], previous["away_score"]
        for score in re.finditer(rf"(?<!\d)(?:{a}{DASH}{b}|{b}{DASH}{a})(?!\d)", text):
            context = text[max(0, score.start() - 150):score.end() + 120]
            if common or all(mentions_opponent(previous, code, context) for code in sides):
                return True
        for side, other in (("home", "away"), ("away", "home")):
            code, opponent = game[side + "_abbr"], game[other + "_abbr"]
            record = before.get((game["game_id"], side))
            if code not in common or not record:
                continue
            w, l = record
            paired = before.get((game["game_id"], other))
            for match in re.finditer(rf"(?<![\d-]){w}{DASH}{l}(?![\d-])", text):
                left = text[max(0, match.start() - 110):match.start()]
                right = text[match.end():match.end() + 100]
                if re.search(r"\b(?:would|could|can|if)\b[^.!?]{0,85}$", left, re.I):
                    continue
                # A scouting heading attributes its record only to the named team.
                heading = re.search(r"(?i)(?:^|\n)Scouting the [\w ]+ \($", left)
                subject = heading[0] if heading else left[-32:]
                if left.endswith(("(", "are ", "is ", "at ")) and mentions_opponent(game, opponent, subject):
                    return True
                if paired == record or re.search(r"\bopen the week with an? $", left, re.I):
                    continue
                if left.endswith("NOH (") and code == "NOP" and game["season"] == 2012:
                    return True
                if (paired and (left.endswith(f"({paired[0]}-{paired[1]}) (")
                                or right.startswith(f") ({paired[0]}-{paired[1]})"))):
                    return True
                if (left.endswith(code + " ") or re.search(r"\b(?:record (?:of|to)|sits? at|at|are|is) $", left, re.I)
                        or re.match(r" (?:record|on the season|this season|start after)\b", right)
                        or left.endswith("SCOUTING REPORT The ")):
                    if mentions_opponent(game, opponent, left + " " + right):
                        return True
    return False


def pregame_text(game, team, body, before, observed, *, check_attribution=False):
    if "home_score" not in game:
        # Require the actual pregame bytes, then screen again once the final arrives.
        return observed
    gid = game["game_id"]
    scored = dict(game, home_record_before=before[gid, "home"], away_record_before=before[gid, "away"])
    return not reports_final(game, team, body) and not article_has_result(body, scored, check_attribution=check_attribution)


def article_edition(team, url, raw, archive, retrieved, api_url):
    """Check the canonical source, archive receipt and publication clocks before matching any games."""
    captured = archive_time(url, raw, archive) if archive else None
    markup = (gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw).decode()
    legacy = captured and "__NEXT_DATA__" not in markup
    revision = archive and archive.get("publisher_revision")
    if revision and (not legacy or not retrieved or captured > stamp(retrieved)):
        return None
    if api_url:
        item = feed_item(team, url, api_url, markup)
        if archive or not item:
            return None
    else:
        item = legacy_article(markup, url, captured, revision=revision) if legacy else article_state(markup)
    site = SITE.get(team, SLUGS[team])
    target = urlsplit(url)
    if (target.hostname != "www.nba.com" or not target.path.startswith(f"/{site}/")
            or target.scheme not in (("http", "https") if archive else ("https",))
            or item["permalink"].rstrip("/") != url.rstrip("/")
            or item["status"] != "publish" or item["type"] not in ("article", "post")):
        return None
    # A dated archive capture provides an upper bound when older templates
    # contain a day without a timestamp. Never assign midnight to that day.
    published = stamp(item["date"]) if item.get("date") else None
    modified = stamp(item["modified"]) if item.get("modified") else None
    if not legacy and not (published and modified):
        return None
    times = [t for t in (published, modified, captured) if t]
    if any(t.tzinfo is None for t in times) or captured and max(times) > captured:
        return None
    return item, published, modified, captured, legacy


def article_records(team, url, raw, index, before, cutoff_minutes, *, retrieved, archive=None, api_url=None,
                    reviewed_lines=None):
    """A weekly column can give several games separate previews in the same edition."""
    weekly = weekly_url(team, url)
    if weekly:
        edition = article_edition(team, url, raw, archive, retrieved, api_url)
        if not edition:
            return
        item, published, modified, captured, _ = edition
        if team == "CHA":
            # The same series includes single-game stories.
            text = story_text(story_blocks(item))
            column = [" ".join(html.unescape(s).split()) for s in text.splitlines() if s.strip()]
            keys = [i for i, s in enumerate(column) if re.match(r"Key Matchups?\b", s, re.I)]
            scouting = [i for i, s in enumerate(column) if re.match(r"Scouting the\b", s, re.I)]
    if not weekly or team == "CHA" and len(keys) <= 1 and len(scouting) <= 2:
        row = article_record(team, url, raw, index, before, cutoff_minutes,
                             archive=archive, retrieved=retrieved, api_url=api_url, reviewed_lines=reviewed_lines)
        if row:
            yield row
        if row or not weekly:
            return
    if api_url or reviewed_lines is not None:
        return
    title = html.unescape(item["title"]).strip()
    series = {"ATL": r"(?:Hawks .+|Tough Week Looms For Hawks)",
              "CHA": r"(?:Preview: )?(?:Keys to .+|Youngsters Key to Weekend Set)",
              "ORL": r"Magic Weekly Preview \(Week \d+\)", "MIN": r"(?:The )?Week Ahead \| .+",
              "WAS": r"Wizards (?:Road Trip Report: \d+/\d+ - \d+/\d+|embark on pivotal \d+-day road trip)",
              "BKN": r"(?:Preview: )?Brooklyn Nets .*(?:Road Trip|Homestand|Bring It Back Home|-Game Swing).*"}
    if not re.fullmatch(series[team], title) or item["type"] != "article":
        return
    if not published or not modified or not published <= modified <= stamp(retrieved):
        return
    digest = hashlib.sha256(raw).hexdigest()
    start = published.astimezone(UTC).date()

    def trip_games(code):
        # Dated road trips can run into the second week. Never extend weekday-only columns.
        fixtures = index.get((code, start), [])
        if team in {"WAS", "BKN"}:
            fixtures = fixtures + index.get((code, start + timedelta(days=8)), [])
        return fixtures

    games = trip_games(team)
    by_game = defaultdict(list)
    if team == "CHA":
        inspected = weekly_clock_text(column, team, index, published)
        for gid, lines, text in charlotte_sections(column, keys, scouting, games, published, title, index, before):
            by_game[gid].append((lines, text))
    else:
        for lines, section in weekly_sections(team, item):
            matches = [(g["game_id"], text) for g in games
                       if (text := weekly_matchup(team, g, section, title=title, url=url))]
            if len(matches) == 1:
                gid, text = matches[0]
                by_game[gid].append((lines, text))
    selected = []
    for game in games:
        cutoff = stamp(game["scheduled_start_utc"]) - timedelta(minutes=cutoff_minutes)
        matches = by_game[game["game_id"]]
        if modified > cutoff or len(matches) != 1:
            continue
        if captured and (captured > cutoff) != bool(archive.get("publisher_revision")):
            continue
        observed = (captured or stamp(retrieved)) <= cutoff
        lines, body = matches[0]
        if not observed and premature_result(
                game, nearby_games(index, game, modified), before, inspected if team == "CHA" else body, modified, cutoff):
            # The time applies to the whole edition, including its other sections.
            return
        if team == "WAS" and "SERIES HISTORY" in body:
            # On a multi-game trip the heading lists the record at publication.
            opponent = game["home_abbr"]
            upcoming = next((g for g in trip_games(opponent)
                             if stamp(g["scheduled_start_utc"]) >= published), None)
            if not upcoming:
                continue
            side = "home" if upcoming["home_abbr"] == opponent else "away"
            record = before.get((upcoming["game_id"], side))
            if not record or f"({record[0]}-{record[1]};" not in body.splitlines()[0]:
                continue
        words, signals = len(body.split()), len(SCOUTING.findall(body))
        if team in {"ATL", "BKN", "WAS"}:
            # The shorter trip capsules also cover personnel and recent form.
            signals += len(set(re.findall(r"\b(?:guards?|forwards?|injury|sidelined|surgery|bench|rookies?|"
                                          r"overtime|offseason|\d{1,3}-\d{1,3})\b", body.lower())))
        scouting_report = team == "CHA" and body.lower().startswith("scouting the ")
        if (not (words >= 100 and signals >= 2 or team == "BKN" and words >= 80 and signals >= 3)
                or RESULT.search(body) or not pregame_text(game, team, body, before, observed,
                                                           check_attribution=scouting_report)):
            continue
        kind = "scouting_section" if scouting_report else "matchup_preview"
        row = dict(game_id=game["game_id"], game_date_et=game["game_date_et"], publisher=team,
                   title=title, url=url, kind=kind, byline=(item.get("author") or {}).get("name"),
                   published_utc=iso(published), modified_utc=iso(modified), cutoff_utc=iso(cutoff),
                   sha256=digest, path=f"articles/{digest}.html.gz", text=body, lines=lines)
        if archive:
            row["archive"] = archive
            if observed:
                row["captured_utc"] = iso(captured)
        selected.append(row)
    yield from selected


def reviewed_signals(team, title, confirmed, same_day, text, *, pregame_notes=False):
    count = len(SCOUTING.findall(text))
    # Shootaround and pregame notes often focus on availability and minutes.
    if team == "NOP" and same_day and confirmed and (pregame_notes or PELICANS_COLUMN.search(title)):
        count += len(STATUS_ONLY.findall(text))
        count += len(re.findall(r"\b(?:minutes?|usage|will (?:not )?play|surgery|fracture|concussion|"
                                r"contusion|transition|pick[- ]and[- ]roll)\b", text, re.I))
    return count


def substantial_notes(game, team, detail, signals):
    return (len(detail.split()) >= 60 and signals >= 3 and mentions_opponent(game, team, detail)
            and not re.search(r"\btickets?\b|https?://", detail, re.I))


def preview_notes(game, row, before=None):
    """Keep a labeled section only after verifying the complete preview and its credit."""
    team = row["publisher"]
    if team not in {"TOR", "POR", "LAC", "CHA", "MIA", "OKC", "BKN", "NOP"} or wire_credit(row):
        return
    lines = [s.strip() for s in row["text"].splitlines() if s.strip()]
    if team == "NOP":
        # Verify the scouting block against the lineup records below it.
        # The rest of the shootaround story can include unrelated features.
        headings = [i for i, line in enumerate(lines) if line.upper().endswith(" SCOUTING REPORT")]
        if len(headings) != 1 or not before:
            return
        start = headings[0]
        # Early tables added net rating, then pace. Keep the remaining
        # fields and the two following lineup records mandatory.
        labels = ["Offensive efficiency rank", "Defensive efficiency rank"]
        if start + 3 < len(lines) and lines[start + 3].startswith("Net rating:"):
            labels.append("Net rating")
            if start + 4 < len(lines) and lines[start + 4].startswith("Pace:"):
                labels.append("Pace")
        labels.extend(("Streak", "Go-to guy", "On the rise"))
        stop = start + len(labels) + 1
        if (stop >= len(lines) or lines[stop].upper() != "PREVIOUS GAME STARTING LINEUPS"
                or not mentions_opponent(game, team, lines[start])
                or not all(lines[i].startswith(label + ":") for i, label in enumerate(labels, start + 1))):
            return
        side = "home" if game["away_abbr"] == team else "away"
        printed = re.findall(r"\((\d{1,2})[-–](\d{1,2})\)", lines[start])
        if any(tuple(map(int, pair)) != before.get((game["game_id"], side)) for pair in printed):
            return
        records = "\n".join(s for s in lines[stop + 1:stop + 10] if re.fullmatch(
            r"[A-Za-z .]+ \(\d{1,2}[-–]\d{1,2}(?:, [^)]+)?\)", s))
        if fixture_records(game, records, before) and all(len(s.split()) >= 30 for s in lines[stop - 2:stop]):
            return "scouting_section", "\n".join(lines[start:stop])
        return
    if team == "BKN":
        lines = nets_opponent_section(lines)
        if not lines or not before or not mentions_opponent(game, team, lines[0]):
            return
        # An isolated W-L pair is ambiguous. Only isolate the capsule when
        # every such pair matches the named opponent's entering record.
        side = "away" if game["home_abbr"] == team else "home"
        body = "\n".join(lines[1:])
        records = {tuple(map(int, m)) for m in re.findall(r"\b(\d{1,2})[-–](\d{1,2})\b", body)}
        if (records == {before.get((game["game_id"], side))} and not any(s.isupper() for s in lines[1:])
                and substantial_notes(game, team, body, len(SCOUTING.findall(body)))):
            return "scouting_section", "\n".join(lines)
        return
    for i, heading in enumerate(lines[:-1]):
        detail = lines[i + 1:]
        kind = "notes_section"
        if team == "POR" and heading in ("GAME NOTES", "SERIES NOTES"):
            # The older series table precedes the actual notes. Later
            # previews put the bullets directly under Series Notes.
            stop = "INJURY NOTES" if heading == "GAME NOTES" else "LAST THREE GAMES"
            if stop not in detail:
                continue
            detail = detail[:detail.index(stop)]
            if len(detail) < 3 or not all(s.startswith("•") for s in detail):
                continue
        elif team == "TOR" and row["title"].startswith("Game Day: Raptors") and heading.upper() == "GAME NOTES":
            if detail[0] in ("Raptors", "Toronto Raptors"):
                if not any(mentions_opponent(game, team, s) for s in detail if len(s.split()) <= 3):
                    continue
            elif heading != "GAME NOTES" or not 3 <= len(detail) <= 6:
                continue
        elif (team, heading) in (("LAC", "NOTES"), ("CHA", "Additional Notes")):
            if len(detail) > 1 and detail[1] not in ("FINAL THOUGHT", "RELATED CONTENT"):
                continue
            detail = detail[:1]
        elif team == "MIA" and heading == "Game Notes:" and "Efficiencies (Rank):" in detail:
            detail = detail[:detail.index("Efficiencies (Rank):")]
        elif team == "OKC" and heading == "Scouting Report" and len(detail) <= 3:
            kind = "scouting_section"
        elif (team == "OKC" and heading == "Opponent Breakdown" and lines.count(heading) == 1
              and detail.count("Matchup Focus") == 1):
            detail = detail[:detail.index("Matchup Focus")]
            if not 1 <= len(detail) <= 5 or any(len(s.split()) < 7 for s in detail):
                continue
            kind = "scouting_section"
        else:
            continue
        body = "\n".join(detail)
        if substantial_notes(game, team, body, len(SCOUTING.findall(body))):
            return kind, heading + "\n" + body


def reviewed_heading(game, team, title, selected, following, confirmed, same_day):
    """Check both ends of a labeled section printed as ordinary paragraphs."""
    heading, _, detail = selected.partition("\n")
    pregame = team == "NOP" and heading.startswith("Other notes from pregame")
    signals = reviewed_signals(team, title, confirmed, same_day, detail, pregame_notes=pregame)
    if not substantial_notes(game, team, detail, signals):
        return
    if team == "LAC" and heading == "NOTES" and "\n" not in detail:
        return "notes_section"
    if (team == "ORL" and same_day and heading == "Key Notes" and following == "Quick Game Analysis"
            and title.startswith("On the Fast Break: Magic ") and len(detail.splitlines()) == 3):
        return "notes_section"
    if (team == "POR" and heading == "SERIES NOTES" and following == "LAST THREE GAMES"
            and all(s.startswith("•") for s in detail.splitlines())):
        return "notes_section"
    if (team == "NOP" and same_day and confirmed and following in ("", "FanDuel Keys to the Game")
            and (pregame or PELICANS_COLUMN.search(title)) and "FanDuel Keys to the Game" not in detail):
        weekday = datetime.fromisoformat(game["game_date_et"]).strftime("%A")
        days = re.findall(r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b", heading.partition(" and ")[0])
        if any(word != weekday for word in days):
            return
        shootaround = (rf"(?:from|after) (?:(?:{weekday}(?:['’]s)?|the|this|Pelicans) )?"
                       r"(?:morning(?:['’]s)? )?shootaround")
        if re.match(rf"Other notes(?: and injury updates)? (?:prior to|{shootaround}|"
                    rf"entering {weekday}['’]s|from {weekday} morning in|from pregame|as the Pelicans)\b", heading, re.I):
            return "notes_section"
    if (team == "BKN" and re.fullmatch(r"[A-Za-z ]+ Notes:", heading, re.I)
            and mentions_opponent(game, team, heading) and following in ("", "Injury Report:")):
        return "notes_section"
    if (team == "WAS" and heading.upper().startswith("SCOUTING THE ")
            and mentions_opponent(game, team, heading) and following.upper() in ("", "TICKETS")):
        return "scouting_section"
    if (team == "PHI" and heading.upper().startswith("OPPONENT OUTLOOK")
            and (not following or re.search(r"FOLLOW ALONG|KEY PERFORMANCES", following, re.I))):
        return "scouting_section"


def reviewed_records(game, team, selected, before, same_day):
    """Verify paired records in a dated paragraph or the closing away-at-home listing."""
    lines = selected.splitlines()
    for line in lines:
        if not fixture_records(game, line, before):
            continue
        if fixture_sentence(game, team, line, same_day):
            return True
        if same_day and team == "ORL" and re.match(r"Orlando \(\d+-\d+\) faces\b[^.]+ tonight\b", line):
            return True
        if same_day and team == "NOP" and re.search(r"\b(?:against|vs\.) (?:the )?\w+ \(\d+-\d+\)", line):
            return True
        # Dallas prints this line after the analysis, just before the TV/radio guide.
        if team == "DAL" and line == lines[-1]:
            sides = re.fullmatch(r"(.+?) \(\d+-\d+\) at (.+?) \(\d+-\d+\)", line, re.I)
            if (sides and mentions_opponent(game, game["home_abbr"], sides[1])
                    and mentions_opponent(game, game["away_abbr"], sides[2])):
                return True
    return False


def pelicans_fixture(game, title, opening, selected, before, weekday):
    """Match early same-day Pelicans notes from before the site used dated game tags."""
    if not selected.startswith("Other notes") or not (
            PELICANS_COLUMN.search(title) or selected.startswith("Other notes from pregame")):
        return False
    if any(mentions_opponent(game, "NOP", m[1]) for m in re.finditer(
            rf"\b{weekday}(?:['’]s game)? vs\. ([^.,\n]+)", opening)):
        return True
    if game["away_abbr"] != "NOP" or "home_score" not in game:
        return False
    city = game["home_team"].rsplit(" ", 1)[0].removesuffix(" Trail")
    if not opening.startswith(city.upper() + " – "):
        return False
    if (selected.startswith(f"Other notes from {weekday} morning in ")
            and mentions_opponent(game, "NOP", title) and f"play against the {game['home_team']}" in opening):
        return True
    away = "%d-%d" % before[game["game_id"], "away"]
    home = "%d-%d" % before[game["game_id"], "home"]
    return (f"Pelicans ({away})" in opening and f"{city} is {home}." in selected
            and re.search(rf"\b{weekday}['’]s game\b", selected))


def reviewed_tip(game, team, selected, same_day):
    """Check the publisher's local date and time on short Jazz and advance Thunder previews."""
    tip = stamp(game["scheduled_start_utc"])
    if team == "UTA" and same_day:
        tip = tip.astimezone(ZoneInfo("America/Denver"))
        return (re.search(r"\bUtah Jazz will\b.{0,130}\btonight\b", selected[:350])
                and re.search(rf"\bTipoff is set for {printed_clock(tip)}(?: MT\.|,)", selected[:350], re.I))
    if team == "OKC":
        tip = tip.astimezone(ZoneInfo("America/Chicago"))
        return (re.match(rf"GAME PREVIEW\nDate: {tip:%b}\.? {tip.day}, {tip.year}\s*"
                         rf"Tip-Off Time: {printed_clock(tip)} CT", selected, re.I)
                and "\nOpponent Breakdown\n" in selected and "\nMatchup Focus\n" in selected)


def preview_notes_fixture(game, team, path, title, opening, selected, before, same_day):
    """Verify standalone notes below a dated Clippers preview or a Nuggets trip itinerary."""
    day = datetime.fromisoformat(game["game_date_et"])
    if team == "LAC" and selected.startswith("NOTES: ") and "\n" not in selected:
        tip = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Los_Angeles"))
        clock = tip.strftime("%I:%M%p PT").lstrip("0")
        return (path == f"/clippers/preview-{day:%y%m%d}" and "Clippers" in title
                and f"\nTipoff: {clock}\nLAST TIME OUT\n" in opening
                and (same_day or fixture_records(game, opening, before)))
    if (team == "DEN" and game["away_abbr"] == team and "home_score" in game
            and selected.startswith("SERIES NOTES\n") and selected.count("\n") == 1):
        city = game["home_team"].rsplit(" ", 1)[0].removesuffix(" Trail")
        record = "%d-%d" % before[game["game_id"], "away"]
        return (city in selected and (
            f"\n{day:%B} {day.day} at {city}\n" in opening and f"Nuggets ({record})" in opening
            or "back-to-back road games" in title and f"the first one in {city}." in opening
            and f"Nuggets are {record} " in opening))
    return False


def knicks_five(game, parts, same_day):
    """The series has five numbered items below a tip or a signed, same-day heading."""
    if len(parts) < 6 or not all(re.match(rf"{i}\.\s", line) for i, line in enumerate(parts[-5:], 1)):
        return False
    header = parts[:-5]
    clocks = [s for s in header if re.match(r"\d+:\d+", s)]
    if not clocks:
        return same_day and len(header) == 1 and header[0].startswith("5 Things to Know, by ")
    start = stamp(game["scheduled_start_utc"]).astimezone(ET)
    hour = start.strftime("%I:%M").lstrip("0")
    clock = rf"{hour}\s*{start.strftime('%p')[0]}M? (?:ET|{start.tzname()}) \| "
    return len(clocks) == 1 and bool(re.match(clock, clocks[0], re.I))


def jazz_matchup(game, selected, broadcast, before):
    """Verify the fixture below a Jazz feature with the team's own matchup table."""
    tip = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Denver"))
    if not re.match(rf"BROADCAST INFORMATION *Time: {printed_clock(tip)} (?:MT|{tip:%Z})\b", broadcast, re.I):
        return False
    heading = re.search(r"(?m)^STATS *(?=Utah \()", selected)
    if not heading or len(selected.split()) < 230:
        return False
    table = selected[heading.end():]
    if not re.search(r"(?m)^(?:KEY MATCHUP|MATCHUP TO WATCH)\b", table):
        return False
    records = re.findall(r"(?m)^([A-Za-z ]+) \((\d+)-(\d+), \d+-\d+ (home|away)\b", table)
    if len(records) != 2 or records[0][0] != "Utah" or records[0][3] == records[1][3]:
        return False
    for label, wins, losses, side in records:
        team = game[side + "_team"]
        city = team.rsplit(" ", 1)[0].removesuffix(" Trail")
        if (label.replace("Trailblazers", "Trail Blazers") not in (team, city)
                or (int(wins), int(losses)) != before.get((game["game_id"], side))):
            return False
    return True


def reviewed_selection(game, team, kind, title, opening, body, lines, tags, before, same_day, path=""):
    """Replay a manually selected passage when a feature headline omits the matchup."""
    parts = [s.strip() for s in body.splitlines() if s.strip()]
    first, last = lines
    if not 1 <= first <= last <= len(parts):
        return
    selected = html.unescape("\n".join(parts[first - 1:last])).replace("\xa0", " ")
    if team == "ORL" and "OTHER FEATURES:" in selected:
        # Some migrated Denton columns collapse the byline, article and footer into one block.
        day = datetime.fromisoformat(game["game_date_et"])
        byline = f"By John Denton {day:%B} {day.day}, {day.year} "
        if first != last or not same_day or not selected.startswith(byline):
            return
        selected = selected.removeprefix(byline).partition("OTHER FEATURES:")[0].rstrip()
    if not mentions_opponent(game, team, selected) or not mentions_opponent(game, team, opening):
        return
    tagged = tagged_game(game, team, tags)
    if tags and not tagged:
        return
    if re.search(r"\b(?:sportsbook|betting|buy tickets|enter to win|game recap|post[- ]?game updates|"
                 r"power rankings roundup|related content)\b", title + "\n" + selected, re.I):
        return
    if (kind == "notes_section" and not tags and first == 1 and last == len(parts)
            and preview_notes_fixture(game, team, path, title, opening, selected, before, same_day)
            and substantial_notes(game, team, selected, len(SCOUTING.findall(selected)))):
        if team == "DEN" or mentions_opponent(game, team, title.replace("Minn.", "Minnesota")):
            return kind, selected
    # A game tag includes the date and both teams. Without one, require a
    # dated matchup sentence, both entering records or a printed matchup.
    named = mentions_opponent(game, team, title)
    stated = fixture_sentence(game, team, opening, same_day)
    listing = re.match(r"^Game Info:\s*New York Knicks vs\.? (.+)", opening, re.I) if team == "NYK" else None
    paired = reviewed_records(game, team, selected, before, same_day)
    records = paired or fixture_records(game, opening, before)
    opponent = game["away_abbr"] if team == game["home_abbr"] else game["home_abbr"]
    timed = named and reviewed_tip(game, team, selected, same_day)
    # Orlando's named pregame notes sit below a dated injury report. Other
    # Fast Break columns include recaps and cannot be used as previews.
    day = datetime.fromisoformat(game["game_date_et"])
    if (team == "ORL" and named and same_day and title.startswith("On the Fast Break: Magic ")
            and re.match(rf"By [A-Za-z ]+{day:%b}\.? {day.day}, {day.year}\nInjury Report\n", opening)
            and selected.startswith("Key Notes\n") and last < len(parts) and parts[last] == "Quick Game Analysis"
            and "Quote of the Shootaround" in parts[last:]):
        stated = True
    both_named = named and mentions_opponent(game, opponent, title)
    tonight = (same_day and both_named and FIXTURE.search(title)
               and re.search(r"\btonight['’]s (?:game|contest)\b", selected[:2100], re.I))
    if team == "PHX" and same_day and both_named and re.search(r"\btonight\b", selected, re.I):
        headings = [s.lower() for s in selected.splitlines() if s.lower() in (
            "key matchup", "opponent x-factor", "final thought")]
        tonight = tonight or headings == ["key matchup", "opponent x-factor", "final thought"]
    # An advance story can name the matchup and then give its venue and day
    # in the next sentence. Require the same pair in the headline and passage.
    weekday = day.strftime("%A")
    adjacent = (both_named and any(
        m[0] in opening and mentions_opponent(game, team, m[1]) and mentions_opponent(game, opponent, m[1])
        for m in re.finditer(r"([^.!?\n]*\bmatchup against\b[^.!?\n]*\bwill be\b[^.!?\n]*\.) "
                             rf"[^.!?\n]*\bit will be\b[^.!?\n]*\bgame at\b[^.!?\n]*\bon {weekday}\b",
                             selected[:2100], re.I)))
    if team == "NOP" and same_day and not tagged:
        stated = stated or pelicans_fixture(game, title, opening, selected, before, weekday)
    if team == "POR" and named and selected.startswith("SERIES NOTES\n"):
        # In the two-game sets the lead can name both dates. Verify the first
        # bullet's own opponent and date before accepting this section.
        matchup = re.match(r"SERIES NOTES\n•\s*(?:Portland['’]s|The Trail Blazers) "
                           r"([A-Za-z]+ \d{1,2}) game against ([A-Za-z ]+) will be\b", selected)
        if matchup:
            if matchup[1] != f"{day:%B} {day.day}" or not mentions_opponent(game, team, matchup[2]):
                return
            stated = True
    stated = stated or adjacent or timed
    if not same_day and not (tagged or records or named and stated):
        return
    if not (tagged or stated or records or tonight or listing and mentions_opponent(game, team, listing[1])):
        return
    if not named and re.search(r"\b(?:vs|versus|against)\b| @ ", title, re.I):
        # Some headlines pair two individual players instead of naming the teams.
        duel = re.search(r"\b(\w+) vs\.? (\w+)\b.*\bmatchup\b", title, re.I)
        previous = (team == "NOP" and tagged and same_day and PELICANS_COLUMN.search(title)
                    and "coming off big game vs." in title and selected.startswith("Other notes from "))
        if not (previous or duel and all(re.search(rf"\b{p}\b", opening, re.I) for p in duel.groups())
                or re.search(r"\b(?:Rivals|(?:League|West)['’]s Best)$", title, re.I)):
            return
    if kind == "matchup_preview":
        following = parts[last] if last < len(parts) else ""
        heading = reviewed_heading(game, team, title, selected, following, tagged or stated or paired, same_day)
    else:
        heading = kind
    if not heading:
        # Reviews can omit bylines and unrelated roundups. The selected
        # analysis must independently identify the upcoming game.
        headline = re.sub(r"[‘’']50-50[’']", "", title)
        lead = selected[:2100]
        prospect = re.search(rf"\b{weekday}\b", lead) or (same_day and (
            LOOKAHEAD.search(lead) or named and FIXTURE.search(lead[:350])))
        # In the Dallas series, a regular-season game preview can discuss
        # the All-Star selections or playoff race before the matchup bullets.
        if (team == "DAL" and named and PREVIEW.search(title)
                and re.match(r"Here['’]s what else to look for\b", selected)
                and reviewed_records(game, team, parts[last - 1], before, same_day)):
            headline = re.sub(r"\b(?:All-Star (?:snub|nod)|beating the odds)\b|\bPlayoffs\?", "",
                              headline, flags=re.I)
        # The Knicks' five-point previews have a fixture tag and either
        # an exact Eastern tip or a same-day byline above all five items.
        numbered = False
        if team == "NYK" and tagged and named and first == 1 and last == len(parts) == 6:
            numbered = knicks_five(game, parts, same_day)
            if not numbered and re.match(r"\d+:\d+", parts[0]):
                return
        concise = numbered or team == "UTA" and timed or tagged and named and same_day and paired
        if (EXCLUDE.search(headline) or len(selected.split()) < (160 if concise else 230)
                or reviewed_signals(team, title, tagged, same_day, selected) < 4
                or not mentions_opponent(game, team, lead) or not (
                    fixture_sentence(game, team, lead, same_day) or fixture_records(game, lead, before)
                    or tonight or adjacent or paired or numbered or timed or tagged and prospect)):
            return
    elif team == "NOP" and kind == "notes_section" and PELICANS_COLUMN.search(title):
        # A shootaround headline can describe the preceding win. Keep
        # only both printed notes blocks for the tagged game.
        mid = len(parts) // 2
        if (not same_day or not tagged or first != 1 or last != len(parts) or mid not in (2, 3, 4)
                or len(parts) != 2 * mid or not all(parts[i].startswith("Notes:") for i in (mid - 1, last - 1))
                or not fixture_records(game, parts[0] + "\n" + parts[mid], before)):
            return
    elif kind != "matchup_preview" and (kind not in {"notes_section", "scouting_section"} or not re.match(
            r"^(?:What to know about the |(?:Series|Game|Trail Blazers|News and) Notes\b|"
            r"Opponent Outlook\b|[A-Z .]+ \(\d{1,2}-\d{1,2},)", selected, re.I)):
        return
    return heading or kind, selected


def bulls_year_misprint(game, title, path, opening, before):
    """The January 2019 Keys series carried 2018 in both headline and permalink."""
    day = datetime.fromisoformat(game["game_date_et"])
    if (day.year, day.month) != (2019, 1):
        return False
    home = game["home_abbr"] == "CHI"
    opponent = game["away_team" if home else "home_team"].split()[-1]
    label = ("vs " if home else "at ") + opponent
    slug = label.lower().removeprefix("at ").replace(" ", "-")
    first = opening.splitlines()[0] if opening else ""
    return (title == f"Keys to the Game: Bulls {label} ({day:%m.%d}.18)"
            and path == f"/bulls/gameday/keys-game-bulls-{slug}-{day:%m%d}18"
            and "Bulls" in first and opponent in first
            and (first.startswith("Tonight ") or "this evening" in first or fixture_records(game, first, before)))


def denver_preview(game, path, posted, title, body):
    """On the Nuggets news desk the suffix is the posting day, sometimes the day before tip."""
    local = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Denver"))
    written = datetime.fromisoformat(posted)
    clock = printed_clock(local)
    if (not re.fullmatch(rf"/nuggets/news/nuggets-[\w-]+-{written:%m%d%y}", path)
            or (local.date() - written.date()).days not in (0, 1)
            or not title.startswith("Preview: Denver Nuggets")
            or not all(mentions_opponent(game, "DEN", s) for s in (title, body[:1500]))
            or not re.search(rf"\b{local:%A}\b", body)
            or not re.search(rf"(?:TUNE[- ]IN:\s+|{local:%A}['’]s game will tip(?:-off)? at ){clock} MT\b", body, re.I)):
        return
    return "\n".join(line.strip() for line in body.splitlines() if line.strip() and not re.match(
        r"MORE:|TUNE[- ]IN:|Statistics as of|All numbers updated as of|\w+day['’]s game will tip.*will air", line.strip()))


def bulls_feature(game, body, published, modified, same):
    """Check the signed Central byline before using a Bulls game column."""
    byline = re.match(r"(?:The contents of this page [^\n]+accredited member of the media\.\n)?"
                      r"By +Sam Smith +\| (\d\d?\.\d\d?\.20\d\d \| \d\d?:\d\d [ap]\.m\.)"
                      r"(?: CT)?(?: \|[^\n]+)?\n", body.replace("\xa0", " "))
    if not byline or not published or not modified:
        return
    zone = ZoneInfo("America/Chicago")
    try:
        clock = byline[1].replace("a.m.", "AM").replace("p.m.", "PM")
        posted = datetime.strptime(clock, "%m.%d.%Y | %I:%M %p").replace(tzinfo=zone)
    except ValueError:
        return
    start = stamp(game["scheduled_start_utc"]).astimezone(zone)
    if (posted.date() != published.astimezone(zone).date() or posted > modified
            or (start.date() - posted.date()).days not in (0, 1)):
        return
    text = body[byline.end():].strip()
    if (len(text.split()) < 230 or len(SCOUTING.findall(text)) < 4
            or not mentions_opponent(game, "CHI", text[:1500])):
        return
    opener = f"scheduled for {start:%b}. {start.day}, Chicago’s home opener"
    if fixture_sentence(game, "CHI", text[:1500], same) or (
            same and game["home_abbr"] == "CHI" and opener in text[:500]):
        return "By Sam Smith\n" + text


def archived_edition(game, team, path, title, opening, kind, body, before, *, same, misprint=False,
                     published=None, modified=None):
    """Require independent fixture evidence for a preview preserved after tip."""
    day = game["game_date_et"]
    tip = datetime.fromisoformat(day)
    named = mentions_opponent(game, team, title)
    if (team == "CHI" and named and kind == "matchup_preview"
            and path.startswith(("/bulls/gameday/", "/bulls/news/"))):
        feature = bulls_feature(game, body, published, modified, same)
        if feature:
            return kind, feature, feature[:1500], True, False
    if (team == "MEM" and named and title.startswith("MikeCheck:") and path.startswith("/grizzlies/news/grind-city-media/")
            and fixture_sentence(game, team, title, same) and fixture_sentence(game, team, opening[:350], same)):
        story, _, credit = body.partition("\nThe contents of this page have not been reviewed")
        if ("All opinions expressed by Michael Wallace" in credit and len(story.split()) >= 230
                and len(SCOUTING.findall(story)) >= 4 and re.search(r"\b(?:plans|intends) to play\b", opening[:350])):
            return kind, story, opening, True, False
    if team == "NOP" and same and named and PELICANS_COLUMN.search(title) and game["away_abbr"] == team:
        # The away shootaround includes a separate set of notes. Match the
        # opponent's entering record in the lead and the day in the notes.
        record = before.get((game["game_id"], "home"))
        notes = re.search(r"(?ms)^Other notes from shootaround at [^:\n]+:\n.+\Z", body)
        if (record and f"({record[0]}-{record[1]})" in opening[:240]
                and mentions_opponent(game, team, opening[:240]) and notes and len(notes[0].split()) >= 100
                and re.search(rf"\bA victory {tip:%A} would\b", notes[0]) and mentions_opponent(game, team, notes[0])):
            return "notes_section", notes[0], opening, True, False
    if (team == "BKN" and same and named and title.startswith("Brooklyn Nets Notebook: Insights ahead of game")
            and path.startswith(f"/nets/news/{tip:%Y/%m/%d}/nets-notebook-preview-")):
        section = re.search(r"(?ms)^Nets [^\n]+ vs\. ([^\n]+)\n.+?^Projected Starters:[^\n]+\nInjuries:[^\n]+\Z", body)
        if section and mentions_opponent(game, team, section[1]) and len(section[0].split()) >= 100:
            return "scouting_section", section[0], section[0], True, False
    # The dated Brooklyn series can open with a long player profile. The
    # scouting block names the opponent twice and describes this meeting.
    if (team == "BKN" and kind == "scouting_section" and named and title.startswith("Nets vs. ")
            and path.startswith(f"/nets/news/preview/{tip:%Y/%m/%d}/nets-vs-")
            and section_names_opponent(game, team, kind, body)):
        meeting = re.match(r"ABOUT THE [^\n]+\nThis is the (?:first|second|third|fourth) meeting of the season "
                           r"between the (?:Brooklyn )?Nets and (?:the )?([^.\n]+)\.", body)
        if meeting and mentions_opponent(game, team, meeting[1]):
            return kind, body, opening, False, False
    if team == "NYK" and same and named and path.startswith("/knicks/5-things-know"):
        parts = body.splitlines()
        # Some of the five items cover the Knicks before introducing the
        # opponent. Preserve all five and discard the TV and radio listings.
        points = "\n".join(parts[-5:])
        if (knicks_five(game, parts, same) and len(points.split()) >= 160
                and len(SCOUTING.findall(points)) >= 4 and mentions_opponent(game, team, points)):
            return kind, points, points, True, False
    if (team == "MIN" and same and named and game["away_abbr"] == team
            and path.startswith("/timberwolves/scouting-report-wolves-")
            and title.startswith("Scouting Report | Wolves at ")):
        start = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Chicago"))
        report = body.partition("\nWeb Editorial Associate\nTwitter\n")[2]
        if (re.match(rf"^(?:Timberwolves at [^\n]+, )?{printed_clock(start)}(?:, |\n)", report, re.I)
                and mentions_opponent(game, team, report[:400])):
            return kind, report, report[:1500], False, False
    if team == "POR" and named and path.startswith("/blazers/") and kind == "matchup_preview":
        # The Portland game columns print the weekday, opponent and
        # Pacific start in the introduction, often before a series table.
        start = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Los_Angeles"))
        lead = opening[:800]
        records = {tuple(map(int, pair)) for pair in re.findall(r"\((\d{1,2})-(\d{1,2})[),]", lead)}
        entering = {before.get((game["game_id"], side)) for side in ("away", "home")}
        if (records <= entering and re.search(rf"\b{start:%A}\b", lead) and mentions_opponent(game, team, lead)
                and re.search(rf"\bTipoff is scheduled for {printed_clock(start)}", lead, re.I)
                and (fixture_sentence(game, team, lead, same) or fixture_records(game, lead, before))
                and len(SCOUTING.findall(body)) >= 4 and len(body.split()) >= 230):
            return kind, body, opening, True, False
    if (team == "CLE" and same and named and title.startswith("Five Keys: Cavaliers vs. ")
            and path.startswith("/cavaliers/features/five-keys-cavaliers-vs-")
            and len(re.findall("^Key: ", body, re.M)) == 5 and fixture_sentence(game, team, opening, same)):
        return kind, body, opening, False, False
    verified_column = team == "MEM" and title.lower().startswith("bear necessities: key notes")
    if (team == "MIN" and game["home_abbr"] == team and "Wolves Host" in title
            and mentions_opponent(game, team, title) and mentions_opponent(game, team, opening[:320])):
        # The home preview gives both records in prose instead of the usual header.
        start = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Chicago"))
        records = re.search(rf"Minnesota heads into {start:%A} with a (\d+)-(\d+) record, "
                            r"[^.\n]+, while (.+?) is (\d+)-(\d+),", opening)
        if (records and mentions_opponent(game, team, records[3])
                and tuple(map(int, records.group(1, 2))) == before.get((game["game_id"], "home"))
                and tuple(map(int, records.group(4, 5))) == before.get((game["game_id"], "away"))
                and re.search(rf"Tipoff is set for {printed_clock(start)} on ", body, re.I)):
            return kind, body, opening, False, False
    if (team == "WAS" and path.startswith("/wizards/wizards-") and path.endswith(f"-preview-{tip:%m%d%y}")
            and all(s in body for s in ("Game Info", "Probable Starters", "Injury Report", "Storylines"))
            and mentions_opponent(game, team, title) and fixture_sentence(game, team, opening[:400], same)):
        verified_column = True
    outlook = False
    # In earlier Sixers columns the named opponent follows a long profile.
    # Isolate the matchup section and leave out the broadcast footer.
    if team == "PHI" and same and title.startswith("Game Preview") and kind == "matchup_preview":
        section = re.search(r"(?ms)^(?:Opponent Outlook|(?:\w+ )?Keys to the Game):\n.+?(?=^Follow Along:)", body)
        if section and len(section[0].split()) >= 80:
            listed = "\n".join(line for line in body.splitlines() if re.search(r"\(\d+-\d+\)", line))
            other = "home" if team == game["away_abbr"] else "away"
            record = before.get((game["game_id"], other))
            named_record = (record and f"{game[other + '_team']} ({record[0]}-{record[1]})" in section[0][:240])
            if (fixture_sentence(game, team, section[0], same) or fixture_records(game, listed, before)
                    or named_record):
                kind, body = "scouting_section", section[0].strip()
                opening = body[:1500]
                outlook = True
    if team == "PHI" and title.startswith("Game Night:") and path.startswith("/sixers/games/"):
        # Older game pages print both records in the table after the injury update.
        _, heading, section = body.partition("\nProjected Starters\n")
        _, table, records = section.partition("\nTale of the Tape\n")
        if (not heading or not table or not dated_path(path, day) or not fixture_records(game, records, before)
                or not body.startswith(f"{tip:%A, %B} {tip.day}, {tip.year},")
                or not mentions_opponent(game, team, title) or len(section.split()) < 80):
            return None
        kind, body = "scouting_section", heading.strip() + "\n" + section
        opening, outlook, verified_column = body[:1500], True, True
    # An availability column must name tonight's matchup and both
    # entering records in a single paragraph before qualifying.
    availability = False
    if same and re.search(r"\bout\b.*\btonight\b", title, re.I) and len(body.split()) >= 230:
        availability = any(fixture_records(game, p, before) and fixture_sentence(game, team, p, same)
                           for p in opening.splitlines())
    cavs = (team == "CLE" and path == f"/cavaliers/preview/{tip:%y%m%d}"
            and re.search(rf" Game Preview(?: - {tip:%B} {tip.day}, {tip.year})?$", title))
    # Some columns put the full game date in the permalink and use
    # yesterday's date on the byline. Other editions use a reused slug.
    dated_title = title.endswith(tip.strftime("%m/%d/%y")) and path.endswith(tip.strftime("%m%d%Y"))
    if team in {"LAL", "MIN"}:
        dated_title = dated_title or re.search(rf"-0?{tip.month}(?P<sep>[/-])0?{tip.day}(?P=sep){tip:%y}$", path)
    if team == "CHI" and title.startswith("Keys to the Game"):
        dated_title = title.endswith(f"({tip:%m.%d.%Y})") and path.endswith(f"-{tip:%m%d%Y}")
    if team == "MIN" and title.startswith("Scouting Report") and path.startswith("/timberwolves/news/"):
        local = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Chicago"))
        time = local.strftime("%I:%M" if local.minute else "%I").lstrip("0")
        clock = f"{time} {'a' if local.hour < 12 else 'p'}.m."
        dated_title = dated_title or re.search(rf"(?m)^When:\s*{re.escape(clock)} CT\s*$", body)
    # A verified notes heading or matchup introduction can supply the
    # opponent when the headline focuses on a player.
    introduction = (same and (kind == "game_notes" or title.startswith("Shootaround Report |"))
                    and fixture_sentence(game, team, opening[:600], same))
    practice = (same and title.startswith("Shootaround") and tip.strftime("%A") in opening[:600]
                and (fixture_sentence(game, team, opening[:600], same)
                     or (f"held shootaround {tip:%A}" in opening[:160]
                         and "opener versus" in opening[:160] and mentions_opponent(game, team, opening[:200]))))
    if (not mentions_opponent(game, team, opening) or not (PREVIEW.search(title) or verified_column or availability)
            or not (cavs or practice or availability or outlook or introduction or misprint
                    or fixture_records(game, opening, before)
                    or mentions_opponent(game, team, title) and (
                        dated_title or dated_path(path, day) or dated_header(opening, day)
                        or fixture_sentence(game, team, opening[:600], same)))):
        return None
    return kind, body, opening, verified_column, availability


def cavaliers_matchup(game, path, title, text, before):
    """Replay the dated comparison, players and availability section from the Cavaliers' game hub."""
    key = (game["away_abbr"] + game["home_abbr"]).lower()
    day = datetime.fromisoformat(game["game_date_et"])
    home = game["home_abbr"] == "CLE"
    opponent = game["away_abbr" if home else "home_abbr"]
    if (path.rstrip("/") != f"/cavaliers/preview/{key}-{day:%y%m%d}"
            or not title.startswith("Cavs vs " if home else "Cavs at ")
            or not mentions_opponent(game, "CLE", title)):
        return
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    anchors = ("LAST TIME OUT", "HOW THE TEAMS STACK UP", "PLAYERS TO WATCH", "INJURY REPORT*", "Subject to change*")
    if any(lines.count(s) != 1 for s in anchors):
        return
    last, table, players, injury, end = map(lines.index, anchors)
    if (last < 2 or table != last + 3 or players != table + 24 or injury != players + 3 or end <= injury + 2
            or not re.fullmatch(r"Read .+ recap here\.", lines[last + 2])
            or not mentions_opponent(game, "CLE", lines[last - 1])
            or not lines[players + 1].startswith("Cavs:") or lines[injury + 1] != "Cavs:"):
        return
    label = lines[players + 2].partition(":")[0]
    if (not mentions_opponent(game, "CLE", label)
            or not any(s.rstrip(":") == label for s in lines[injury + 2:end])):
        return
    sides = ("home", "away") if home else ("away", "home")
    records = ["%d-%d" % before[game["game_id"], side] for side in sides]
    if (lines[table + 1:table + 3] != ["CLE", opponent] or lines[table + 3:table + 6:2] != records
            or lines[table + 4:players:3] != ["Record", "Standing", "PPG", "RPG", "APG", "BPG", "SPG"]):
        return
    # Omit the broadcast banner, link to the previous recap and future schedule.
    return "\n".join(lines[last - 2:last + 2] + lines[table:end + 1])


def sixers_report(game, path, title, text, before):
    """Identify the original Gameday Report before the Sixers update the page."""
    heading = re.fullmatch(r"(.+) \| Gameday Report (\d+)/(\d+)", title)
    side = "home" if game["home_abbr"] == "PHI" else "away"
    record = before.get((game["game_id"], side))
    tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
    opponent = game["away_team" if side == "home" else "home_team"]
    slug = opponent.lower().replace(" ", "-")
    if (not heading or not record or not title_date_matches(heading[1], game["game_date_et"])
            or path.rstrip("/") not in {f"/sixers/news/76ers-vs-{slug}-{tip:{fmt}}".lower()
                                       for fmt in ("%b-%d-%Y", "%m-%d-%Y")}
            or not mentions_opponent(game, "PHI", text[:1800])):
        return False
    headline = re.sub(r"\b(?:All-Star (?:Selection|Break)|Championship Celebration)\b", "", heading[1], flags=re.I)
    if not candidate_title(headline, notes_column=True):
        return False
    paired = fixture_records(game, text.split("\n", 1)[0], before)
    timed = (re.search(rf"\b{tip:%A}\b", text[:1800])
             and re.search(rf"\b{printed_clock(tip)} ET\b", text, re.I))
    if (int(heading[2]), int(heading[3])) == (sum(record) + 1, 82):
        return paired or bool(timed)
    # Two early editions misnumber the season in the headline. Require
    # independent agreement on both records, the weekday and the tip.
    return bool(paired and timed and int(heading[2]) in (sum(record), sum(record) + 1)
                and int(heading[3]) in (81, 83) and mentions_opponent(game, "PHI", heading[1]))


def article_record(team, url, raw, games, before, cutoff_minutes, *, archive=None, retrieved=None, api_url=None,
                   reviewed_lines=None):
    """Reproduce the game assignment, eligible revision and fixed article body from original bytes."""
    edition = article_edition(team, url, raw, archive, retrieved, api_url)
    if not edition:
        return None
    item, published, modified, captured, legacy = edition
    title = html.unescape(item["title"]).strip()
    target = urlsplit(url)
    preview_path = team == "OKC" and target.path.startswith("/thunder/preview/")
    revision = archive and archive.get("publisher_revision")
    times = [t for t in (published, modified, captured) if t]
    # A later archive can preserve a dated edition from before the site migration.
    # Only the verified publication and edit clocks attest to its availability.
    if revision:
        times = [published, modified]
    reference = published or captured
    tags = (item.get("taxonomy") or {}).get("games") or {}
    opening = blocks_text([b for b in story_blocks(item) if b["type"] != "table"])
    nets_preview = (team == "BKN" and captured and not revision and "/nets/news/preview/" in target.path
                    and FIXTURE.search(title))
    opening = opening[:2100 if reviewed_lines or nets_preview else 1500]
    game, basis = match_article(games, team, reference, tags, target.path, title, opening, before)
    if not game:
        return None
    cutoff = stamp(game["scheduled_start_utc"]) - timedelta(minutes=cutoff_minutes)
    day = game["game_date_et"]
    tip = datetime.fromisoformat(day)
    if max(times) > cutoff or (revision and captured <= cutoff):
        return None
    misprint = not title_date_matches(title, day)
    if legacy and (heading := item.get("alternate_headline")):
        if (not mentions_opponent(game, team, heading) or not mentions_opponent(game, team, title)
                or not re.search(rf"\b{tip:%b}\.? {tip.day}, {tip.year}\b", title)
                or not title_date_matches(heading, day) or RESULT.search(heading)):
            return None
    sixers = (team == "PHI" and captured and not legacy and published.astimezone(ET).date() == tip.date()
              and not tags and sixers_report(game, target.path, title, story_text(story_blocks(item)), before))
    if sixers:
        basis = "gameday_report"
    elif misprint:
        if not (revision and team == "CHI" and item["posted_day"] == day
                and published.astimezone(ET).date() == modified.astimezone(ET).date() == tip.date()
                and bulls_year_misprint(game, title, target.path, opening, before)):
            return None
        basis = "bulls_year_misprint"
    if team == "IND" and re.search(r"/preview-[^/]+-\d{6}/?$", target.path) and not dated_path(target.path, day):
        return None
    # Some migrated previews report the outcome of a game the team had
    # yet to play at both identical timestamps. Require independent
    # evidence for an unchanged timestamp spanning another fixture.
    observed = retrieved and max(times) <= stamp(retrieved) <= cutoff
    if (not captured or revision) and not observed and published == modified:
        fixtures = games.get((team, reference.astimezone(UTC).date()), []) if isinstance(games, dict) else games
        if any(team in (g["away_abbr"], g["home_abbr"]) and g["game_id"] != game["game_id"]
               and reference < stamp(g["scheduled_start_utc"]) <= cutoff for g in fixtures):
            return None
    kind, body = article_body(team, item)
    if legacy and item.get("bucks_fixture"):
        other = game["away_abbr"] if game["home_abbr"] == team else game["home_abbr"]
        central = stamp(game["scheduled_start_utc"]).astimezone(ZoneInfo("America/Chicago"))
        city = game["home_team"].rsplit(" ", 1)[0].removesuffix(" Trail")
        if (item["bucks_fixture"] != (other, central.strftime("%-I:%M%p"), city)
                or not body.startswith("Bucks Shots\n") or len(body.split()) < 100
                or not mentions_opponent(game, team, body)):
            return None
        kind = "notes_section"
    if legacy and team == "GSW" and not published and target.path.endswith("/preview"):
        # The masthead can still show yesterday's standings.
        if kind != "scouting_section" or not dated_path(target.path, day):
            return None
        body = "SCOUTING REPORT\n" + body.split("SCOUTING REPORT\n", 1)[-1]
    verified_column = availability = False
    if team == "PHI" and kind == "matchup_preview" and target.path.startswith("/sixers/news/76ers-vs-"):
        body = re.split(r"(?im)^(?:@Sixers Social\b|Follow Along\b|Quote to Note\b|Blue Coats Prevail\b|"
                        r"\w+day['’]s (?:Key|Top) Performances\b|When We Last Saw Them\b)", body, maxsplit=1)[0].strip()
    if sixers and kind == "matchup_preview":
        # Omit a player interview from the preceding game, including the
        # attribution that starts with the word "Postgame".
        interview = r"(?m)^Postgame, [^\n]{1,60} reflected on [^\n]+\n“[^\n]+”[ \t]*$"
        body = re.sub(interview, "", body)
        opening = re.sub(interview, "", opening)
    denver = legacy and team == "DEN" and re.search(r"-\d{6}$", target.path)
    if legacy and team == "CLE" and re.fullmatch(r"/cavaliers/preview/[a-z]{6}-\d{6}/?", target.path):
        body = cavaliers_matchup(game, target.path, title, body, before)
        if not body:
            return None
        opening = body[:1500]
    elif denver:
        body = denver_preview(game, target.path, item["posted_day"], title, body)
        if not body:
            return None
    elif revision:
        edition = archived_edition(game, team, target.path, title, opening, kind, body, before,
                                   same=reference.astimezone(ET).date().isoformat() == day, misprint=misprint,
                                   published=published, modified=modified)
        if not edition:
            return None
        kind, body, opening, verified_column, availability = edition
    if legacy and not revision and team == "PHI" and target.path.startswith("/sixers/games/"):
        # Use only the opponent section between the signed preview and the
        # stats table, or the prior-season comparison below that table.
        local = stamp(game["scheduled_start_utc"]).astimezone(ET)
        marker = "vs" if game["home_abbr"] == team else "at"
        date_label = f"{local:%A, %B} {local.day}"
        time_label = local.strftime("%I:%M%p").lstrip("0")
        text = "\n".join(line.strip() for line in body.splitlines() if line.strip())
        eastern = local.strftime("%I%p").lstrip("0").lower() + " eastern"
        time_matches = text.startswith(f"{date_label}, {time_label} ({local:%Z}) at ") or (
            local.minute == 0 and text.startswith(f"{date_label}, {local.year}, {time_label} at ")
            and f"({eastern})" in text and f"Posted: {local:%B} {local.day}, {local.year}" in text)
        if (not target.path.startswith(f"/sixers/games/{local:%y%m%d}-{marker}-")
                or not time_matches or not mentions_opponent(game, team, title)):
            return None
        section = re.search(r"(?ms)^(?:The Enemy|Scouting [Tt]he [^\n]+)\n.+?(?=^Tale of the Tape\b)", text)
        if not section:
            section = re.search(r"(?m)^When They Played Last Season\n(?:• [^\n]+\n){4}(?=Inside Practice$)", text)
        if not section or len(section[0].split()) < 80 or not mentions_opponent(game, team, section[0]):
            return None
        kind, body = "scouting_section", section[0].strip()
        opening = body[:1500]
    if legacy and not published and not dated_path(target.path, day):
        if not (item["posted_day"] == day and mentions_opponent(game, team, title)
                and mentions_opponent(game, team, opening) and re.search(r"\btonight\b", opening, re.I)):
            return None
    if legacy and not denver and not misprint and re.search(r"(?:^|[-/])\d{6}/?$", target.path):
        # Use the series' convention, never whichever interpretation happens to match.
        month_first = (
            team == "CHI" and (BULLS_COLUMN.search(title) or title.startswith("Keys to the Game")
                               or target.path.startswith(("/bulls/gameday/keys-game-", "/bulls/news/keys-game-")))
            or team == "TOR" and target.path.startswith(("/raptors/gameday-", "/raptors/game-day-", "/raptors/gamepreview-"))
            or team == "SAC" and target.path.startswith("/kings/blog/preview-")
            or team == "POR" and target.path.startswith("/blazers/gamedayhub/")
            or team == "WAS" and target.path.startswith("/wizards/game-preview-")
            or team == "WAS" and target.path.startswith("/wizards/wizards-") and "-preview-" in target.path
        )
        date_format = "%m%d%y" if month_first else "%y%m%d"
        # Grind City Media dates its signed columns by publication, including
        # features that preview the next day's game.
        slug_day = item["posted_day"] if revision and team == "MEM" and title.startswith("MikeCheck:") else day
        if not target.path.rstrip("/").endswith(datetime.fromisoformat(slug_day).strftime(date_format)):
            return None
    if revision and team == "MIN":
        # One home preview prints the right date, start and weekday twice
        # but gives a different weekday in a series-history paragraph.
        weekday = datetime.fromisoformat(day).strftime("%A")
        body = re.sub(rf"(?m)^(?!{weekday} )\w+day will be the final meeting between [^\n]*\n", "", body)
    if team == "POR" and kind == "notes_section":
        # Omit the series table when its splits contradict its overall record.
        record = re.search(r"Overall:\s*(\d+)-(\d+)\s*Home:\s*(\d+)-(\d+)\s*\|\s*Away:\s*(\d+)-(\d+)", body)
        if record:
            wins, losses, home_w, home_l, away_w, away_l = map(int, record.groups())
            if (wins, losses) != (home_w + away_w, home_l + away_l):
                body = body[:record.start()] + body[record.end():]
        # An apparent last win dated today or later is ambiguous, including
        # back-to-backs when yesterday's local game ended after midnight UTC.
        last = re.search(r"Last Portland win: (\d{1,2})/(\d{1,2})/(\d{4})$", body, re.M | re.I)
        if last and f"{last[3]}-{int(last[1]):02}-{int(last[2]):02}" >= day:
            body = (body[:last.start()].rstrip() + body[last.end():]).strip()
    rockets = team == "HOU" and title.lower().startswith("news and notes:")
    if rockets:
        # This column appends unrelated news and league ballots after the opening story.
        body = re.split(r"\*{5,}", body, maxsplit=1)[0].strip()
    # Some previews recycle a previous opponent's entire series history.
    # Only retain a separate, correctly matched part of such a page.
    if kind == "notes_section" and team in {"DEN", "PHX"} and body.upper().startswith("SERIES NOTES"):
        series, *other = re.split(r"(?im)(?=^Notes:?[ \t]*$)", body, maxsplit=1)
        if not mentions_opponent(game, team, series):
            if team == "DEN" and mentions_opponent(game, team, opening[:500]):
                kind = "matchup_preview"
                intro = re.split(r"(?im)^SERIES NOTES\b", story_text(story_blocks(item)), maxsplit=1)
                if len(intro) != 2:
                    return None
                body = intro[0].strip()
            elif other and len(other[0].split()) >= 20:
                body = other[0]
            else:
                return None
    if kind == "scouting_section":
        # A correct matchup line alone cannot vouch for a reused scouting paragraph.
        scouting = re.split(r"(?im)^(?:SCOUTING REPORT|Opponent Outlook)\b", body)[-1]
        if not mentions_opponent(game, team, scouting):
            return None
    weekday = datetime.fromisoformat(day).strftime("%A")
    if team == "MIN" and kind == "matchup_preview" and reviewed_lines is None:
        body = re.sub(r"\A[\w .’'-]{3,45}(?:\n| \| )?Web (?:Editorial )?(?:Associate|Assistant)\nTwitter\n", "", body)
    if kind == "matchup_preview":
        # Some editions retain the preceding game's broadcast listing. Drop
        # that paragraph only when the preview itself names the correct day.
        listing = re.search(r"(?im)^[ \t]*Tip[- ]?off for (\w+day)['’]s (?:game|matchup|contest) is "
                            r"(?:(?:set|scheduled) )?for\b.*$", body)
        if listing and listing[1].lower() != weekday.lower():
            if not re.search(rf"\b{weekday}\b", body[:listing.start()], re.I):
                return None
            body = (body[:listing.start()] + body[listing.end():].lstrip("\n")).strip()
        if not preview_content(team, title, body) or not mentions_opponent(game, team, body):
            return None
    # Some teams pre-create an article and fill it with a recap without
    # advancing either timestamp. Only an isolated preview section is safe
    # on a page that also recaps the previous game.
    if RESULT_PATH.search(urlsplit(url).path) and not (kind == "notes_section" and "recap" in title.lower()):
        return None
    if kind in {"game_notes", "matchup_preview"} and len(body.split()) < 80:
        return None
    if RESULT.search(body) or RESULT.search(opening):
        return None
    named = mentions_opponent(game, team, title)
    in_lead = mentions_opponent(game, team, opening)
    column = team == "CHI" and BULLS_COLUMN.search(title)
    if column:
        header = re.split(r"\b(?:RADIO|TV|CCI PREVIEW)\b", body[:230], maxsplit=1, flags=re.I)[0]
        if not (re.match(r"GAME (?:NIGHT|DAY)\b", header, re.I) and re.search(r"\bBulls\b", header, re.I)
                and mentions_opponent(game, team, header) and re.search(r"\bCCI PREVIEW\b", body, re.I)):
            return None
    # A theme headline alone cannot establish the fixture. Require the
    # same day's named opponent in a dedicated section or tagged opening.
    same_day = reference.astimezone(ET).date().isoformat() == day
    if reviewed_lines is not None:
        # A later edit can report the final below the selected lines without advancing either CMS clock.
        full = story_text(story_blocks(item))
        if "home_score" in game and reports_final(game, team, full):
            return None
        # Some game stories omit the score, but link the postgame gallery
        # or attribute a postgame quote to a result against this opponent.
        if re.search(r"More Coverage: Game Action Gallery|Postgame Cleanup:", full, re.I):
            return None
        results = re.findall(r"\bsaid after the (?:win|loss) (?:against|over|to) ([\w ]{2,38})\.", full, re.I)
        if any(mentions_opponent(game, team, subject) for subject in results):
            return None
        if (not published or not modified or not retrieved or basis
                or captured and captured > stamp(retrieved)
                or (datetime.fromisoformat(day).date() - reference.astimezone(ET).date()).days not in (0, 1)
                or not published <= modified <= stamp(retrieved)):
            return None
        selection = reviewed_selection(game, team, kind, title, opening, body, reviewed_lines, tags, before, same_day,
                                       target.path)
        if not selection:
            return None
        kind, body = selection
        if captured and kind == "matchup_preview":
            return None
        basis = "reviewed_selection"
    fixture_tag = tagged_game(game, team, tags)
    if (team == "UTA" and kind == "matchup_preview" and same_day and not revision and not basis
            and (fixture_tag or not tags and named and fixture_sentence(game, team, body, True))):
        # A player profile can precede the matchup. Use the clock in the
        # broadcast guide to verify the table, then omit the guide.
        selected, _, broadcast = body.rpartition("\n")
        if jazz_matchup(game, selected, broadcast, before):
            verified_column = True
            basis = "matchup_table"
            body = re.sub(r"^\** *(?:This )?Game Preview is brought to you by University of Utah Health[ *]*\n",
                          "", selected)
    section = section_names_opponent(game, team, kind, body)
    if (team == "NOP" and legacy and not revision and same_day and not tags
            and kind == "matchup_preview" and PELICANS_COLUMN.search(title)):
        # The player news above the scouting table need not name the opponent.
        # Require a pre-cutoff capture and check the full story before cutting.
        row = dict(publisher=team, kind=kind, title=title, text=body, byline=(item.get("author") or {}).get("name"))
        passage = preview_notes(game, row, before)
        if passage and pregame_text(game, team, body, before, observed):
            kind, body = passage
            section = True
    labeled = kind in {"notes_section", "scouting_section"}
    printed = ((same_day or fixture_tag or labeled and cutoff - reference <= timedelta(days=1))
               and fixture_records(game, opening, before))
    if basis == "game_day_sentence" and not (labeled and mentions_opponent(game, team, body)):
        return None
    # A generic headline can introduce an explicitly named opponent outlook or
    # series history. Require agreement with the opening, and isolate the section.
    stated_game = fixture_sentence(game, team, body[:1500] if rockets else opening, same_day)
    section_fixture = (labeled and in_lead and (
        section and (fixture_tag or printed or same_day and LOOKAHEAD.search(opening))
        or (printed or (section or named) and stated_game) and mentions_opponent(game, team, body)))
    notes_match = labeled and (section or (same_day or fixture_tag) and mentions_opponent(game, team, body))
    detailed = len(SCOUTING.findall(body)) >= 4
    stated = (detailed and stated_game and (rockets or named and (
        fixture_tag or same_day and LOOKAHEAD.search(opening) and len(body.split()) >= 230)))
    confirmed = section_fixture or (named and in_lead and (notes_match or printed and (labeled or detailed))) or stated
    if rockets and not stated:
        return None
    old_preview = (team == "OKC" and same_day and in_lead
                   and re.fullmatch(rf"/thunder/news/preview_[a-z0-9]+_{tip:%y%m%d}/?", target.path)
                   and mentions_opponent(game, team, target.path.replace("_", " ")))
    # Some Oklahoma City headlines are slogans. Use the printed matchup date above the broadcast block.
    thunder = old_preview or (
        preview_path and in_lead and (named or mentions_opponent(game, team, target.path.replace("-", " ")))
        and re.match(rf"Date:\s*(?:{tip:%A}, )?(?:{tip:%B}|{tip:%b}\.?) 0?{tip.day}, {tip.year}"
                     r"\s*(?:Tip[- ]Off )?Time:\s*\d", opening, re.I))
    # Earlier editions of the shootaround column put the matchup in prose.
    # Require a dated fixture tag and a corroborating lead for these articles.
    shootaround = (team == "NOP" and same_day and PELICANS_COLUMN.search(title)
                   and (section or (kind == "matchup_preview" and fixture_tag and detailed and len(body.split()) >= 230
                                    and (stated_game or printed))))
    if reviewed_lines is None and not sixers and not candidate_title(
            title, notes_column=shootaround or section_fixture or verified_column,
            fixture_hint=thunder or confirmed or availability):
        return None
    if team == "BKN" and kind == "matchup_preview" and section:
        section = fixture_tag
    if not (named or column or thunder or rockets or availability or sixers or basis == "matchup_table"
            or shootaround and fixture_tag or reviewed_lines):
        if re.search(r"\b(?:vs|versus|against)\b| @ ", title, re.I):
            return None
        outlook = (same_day and kind == "scouting_section" and body.startswith("Opponent Outlook")
                   and title.startswith("Game Preview"))
        scene = (team == "PHI" and same_day and title.startswith("Game Preview")
                 and "Scene Setter:" in opening[:170] and LOOKAHEAD.search(opening))
        tagged = (tags or legacy or outlook or scene) and in_lead
        if not (shootaround or section_fixture or PREVIEW.search(title) and (tagged or printed or same_day and section)):
            return None
    dated_shootaround = (team == "NOP" and same_day and named
                         and re.search(r"^Shootaround(?: update)?: .*\(\d{1,2}/\d{1,2}/\d{2,4}\)", title, re.I)
                         and mentions_opponent(game, team, opening) and SCOUTING.search(body))
    spurs_wire = (team == "SAS" and same_day and named and in_lead and detailed
                  and kind == "matchup_preview" and SPURS_WIRE.fullmatch(title))
    preview = PREVIEW.search(title) or verified_column or availability or column or shootaround or dated_shootaround or thunder or (
        confirmed or spurs_wire) or (named and (section or labeled and printed)) or (
        item.get("category") in ("Game Preview", "WU Game Preview")) or (
        captured and kind == "scouting_section" and named and dated_path(target.path, day))
    # Evaluate an unlabeled story using the complete article even if only a
    # short, separately headed notes section will be included in the index.
    forward = LOOKAHEAD.search(title + "\n" + opening) or re.search(
        rf"\bentering {weekday}['’]s (?:home |road |away )?game against\b", opening, re.I) or (
        fixture_tag and re.search(r"\b(?:shootaround update|NBA Cup group stage)\b", title, re.I)) or (
        team == "BKN" and "/nets/news/" in target.path and dated_path(target.path, day) and FIXTURE.search(title))
    if not (preview or sixers or reviewed_lines or named and forward and in_lead
            and len(SCOUTING.findall(story_text(story_blocks(item)))) >= 4):
        return None
    if "recap" in title.lower() and (kind != "notes_section" or
                                     not mentions_opponent(game, team, re.split("recap", title, flags=re.I)[-1])):
        return None
    gid = game["game_id"]
    check_attribution = bool(captured and not revision) or reviewed_lines is not None and kind == "notes_section"
    if not pregame_text(game, team, body, before, observed, check_attribution=check_attribution):
        return None
    if not observed and (not captured or revision):
        # A score outside the selected section can still invalidate the page's clock.
        edition = max(times)
        if premature_result(game, nearby_games(games, game, edition), before,
                            " ".join(story_text(story_blocks(item)).split()), edition, cutoff):
            return None
    digest = hashlib.sha256(raw).hexdigest()
    # Legacy templates credit the wire in the body and the posting editor in the CMS.
    credit = re.match(r'\s*addByline\((?:[^()\n]*?,\s*)?"(STATS LLC|FIELD LEVEL MEDIA)"', opening)
    row = dict(game_id=gid, game_date_et=day, publisher=team, title=title, url=url, kind=kind,
               byline=credit[1] if credit else (item.get("author") or {}).get("name"),
               published_utc=iso(published) if published else None,
               modified_utc=iso(modified) if modified else None, cutoff_utc=iso(cutoff), sha256=digest,
               path=f"articles/{digest}.html.gz", text=body)
    if kind == "matchup_preview" and not reviewed_lines:
        passage = preview_notes(game, row, before)
        if passage and pregame_text(game, team, passage[1], before, observed):
            row["kind"], row["text"] = passage
    if api_url:
        row.update(api_url=api_url, path=f"articles/{digest}.json.gz")
    if archive:
        row["archive"] = archive
        if not revision:
            row["captured_utc"] = iso(captured)
    if basis:
        row["match_basis"] = basis
    if reviewed_lines is not None:
        row["lines"] = reviewed_lines
    return row


def reprinted_notes(team, raw, index, before, cutoff_minutes, lines):
    """Reproduce a reviewed team's own section from a public Many Hats Press reprint."""
    post = json.loads(raw)
    title = html.unescape(post["title"])
    if (post["site_ID"] != 158151163 or post["status"] != "publish"
            or urlsplit(post["URL"]).hostname != "manyhats.press"
            or not re.search(r"\b(?:pre[- ]?)?game\s+notes\b", title, re.I)):
        raise ValueError("Unrecognized reprint")
    published, modified = stamp(post["date"]), stamp(post["modified"])
    if not published.tzinfo or not modified.tzinfo:
        raise ValueError("Reprint lacks a time zone")
    # A few packets were posted the previous evening. Require a unique
    # scheduled matchup in the next 24 hours, including on back-to-backs.
    upcoming = [g for g in index.get((team, published.astimezone(UTC).date()), [])
                if published < stamp(g["scheduled_start_utc"]) <= published + timedelta(days=1)
                and mentions_opponent(g, team, title)]
    if len(upcoming) != 1:
        raise ValueError(f"Ambiguous or missing game for {team} reprint")
    game, = upcoming
    day = game["game_date_et"]
    gid = game["game_id"]
    other = game["home_abbr"] if team == game["away_abbr"] else game["away_abbr"]
    cutoff = stamp(game["scheduled_start_utc"]) - timedelta(minutes=cutoff_minutes)
    if max(published, modified) > cutoff or not mentions_opponent(game, other, title):
        raise ValueError(f"Late or mismatched reprint for {team} on {day}")
    # Line bounds omit the other team's packet and any surrounding commentary.
    parts = [" ".join(s.split()) for s in strip_html(post["content"]).splitlines() if s.strip()]
    first, last = lines
    if not 1 <= first <= last <= len(parts):
        raise ValueError("Invalid reprint line range")
    text = "\n".join(parts[first - 1:last])
    if (len(text.split()) < 80 or not mentions_opponent(game, other, text)
            or RESULT.search(text) or postgame_flags(text, dict(game, home_record_before=before[gid, "home"],
                                                               away_record_before=before[gid, "away"]))):
        raise ValueError(f"Unsuitable reprint for {team} on {day}")
    checksum = hashlib.sha256(raw).hexdigest()
    endpoint = f"https://public-api.wordpress.com/rest/v1.1/sites/manyhatspress.wordpress.com/posts/{post['ID']}/"
    return dict(game_id=gid, game_date_et=day, publisher=team, title=title, url=post["URL"], kind="reprinted_notes",
                api_url=endpoint + "?fields=ID,site_ID,date,modified,title,URL,content,status", lines=lines,
                published_utc=iso(published), modified_utc=iso(modified), cutoff_utc=iso(cutoff), sha256=checksum,
                path=f"articles/{checksum}.json.gz", text=text)


def xml_locations(raw):
    tree = ElementTree.fromstring(raw)
    return [node.text for node in tree.findall(".//{*}loc")]


def discover(team, slug, start, end, index, *, upcoming=False):
    """Search the league's news sitemaps and paged team feeds, which can differ in coverage."""
    site = SITE.get(team, slug)
    sitemap = {"CHA": "hornets", "PHI": "76ers", "POR": "trail blazers"}.get(team, slug)
    urls, failures, editions = set(), {}, {}

    def wanted(day, title, permalink):
        if weekly_url(team, permalink):
            return start <= day[:10] <= end
        thunder = team == "OKC" and urlsplit(permalink).path.startswith(("/thunder/preview/", "/thunder/news/preview_"))
        column = (team == "NOP" and PELICANS_COLUMN.search(title)) or team in {"DAL", "LAC"}
        if not (start <= day[:10] <= end and candidate_title(title, notes_column=column, fixture_hint=True)):
            return False
        games = index.get((team, datetime.fromisoformat(day[:10]).date()), [])
        return any(thunder or PREVIEW.search(title) or (team == "CHI" and BULLS_COLUMN.search(title))
                   or (team == "HOU" and title.lower().startswith("news and notes:"))
                   or (team == "NOP" and PELICANS_COLUMN.search(title))
                   or mentions_opponent(g, team, title) for g in games)

    sitemap_url = f"https://www.nba.com/sitemap_team_{quote(sitemap)}_index.xml"
    try:
        # Use fresh team feeds for repeated pre-tip captures. The news
        # sitemaps span the team's entire publication history.
        maps = [] if upcoming else xml_locations(fetch(sitemap_url)[0])
        for url in maps:
            if "_news" not in url:
                continue
            for entry in ElementTree.fromstring(fetch(url.replace(" ", "%20"))[0]):
                day = entry.findtext(".//{*}publication_date") or ""
                permalink = entry.findtext("{*}loc")
                if wanted(day, entry.findtext(".//{*}title") or "", permalink):
                    urls.add(permalink)
    except (OSError, ElementTree.ParseError, ValueError) as error:
        failures[sitemap_url] = str(error)
    feeds = ["category/news"]
    if team in EXTRA_FEEDS:
        feeds.append(EXTRA_FEEDS[team])
    for feed in feeds:
        if upcoming:
            time.sleep(1)
        page = 1
        while True:
            url = f"https://www.nba.com/{site}/api/content/{feed}?page={page}"
            try:
                raw, meta = fetch(url)
                data = json.loads(raw)
            except (OSError, ValueError) as error:
                failures[url] = str(error)
                break
            items = data.get("items") or []
            for item in items:
                if item.get("type") not in {"article", "post"} or not item.get("permalink") or not item.get("date"):
                    continue
                link, day = item["permalink"], item["date"][:10]
                if not wanted(day, item["title"] or "", link):
                    # Feed pages already include the article. An unlabeled headline
                    # can hide a standalone notes section or opponent outlook.
                    if not (start <= day <= end and item.get("title") and index.get((team, datetime.fromisoformat(day).date()))
                            and article_body(team, item)[0] in {"notes_section", "scouting_section"}):
                        continue
                urls.add(link)
                if not upcoming and meta["resolved_url"] == url and not weekly_url(team, link):
                    editions[link] = (raw, meta)
            if not items or items[-1]["date"][:10] < start or data.get("pageNext") != page + 1:
                break
            page += 1
            time.sleep(1)
    urls = sorted(u for u in urls if urlsplit(u).netloc == "www.nba.com" and urlsplit(u).path.startswith(f"/{site}/"))
    return urls, failures, editions


def unverified_editions(audit):
    """A later download can change the page shell without fixing the article's revision clock."""
    return {(team, row["url"].rstrip("/"), row["modified_utc"])
            for team, info in audit.items() for row in info.get("unverified_editions", [])}


def rejected_revision(row, blocked):
    return (not row.get("captured_utc") and
            (row["publisher"], row["url"].rstrip("/"), row["modified_utc"]) in blocked)


def validate_articles(directory, games, config):
    before = records_before((g for g in games if "home_score" in g), standings=True)
    index = game_index(games)
    audit = directory / "article_search.json"
    blocked = unverified_editions(json.loads(audit.read_bytes())) if audit.exists() else set()
    seen = set()
    selected = defaultdict(set)
    with (directory / "articles.jsonl").open() as handle:
        for line in handle:
            row = json.loads(line)
            if rejected_revision(row, blocked):
                raise ValueError(f"Previously rejected article revision: {row['url']}")
            raw = gzip.decompress((directory / row["path"]).read_bytes())
            if row["kind"] == "reprinted_notes":
                checked = reprinted_notes(row["publisher"], raw, index, before, config["cutoff_minutes"], row["lines"])
            else:
                reviewed = row.get("lines") if row.get("match_basis") == "reviewed_selection" else None
                entries = article_records(row["publisher"], row["url"], raw, index, before, config["cutoff_minutes"],
                                          archive=row.get("archive"), retrieved=row["retrieved_at_utc"],
                                          api_url=row.get("api_url"), reviewed_lines=reviewed)
                checked = next((entry for entry in entries if entry["game_id"] == row["game_id"]), None)
            if "lines" in row:
                first, last = row["lines"]
                used = selected[row["url"]]
                if not used.isdisjoint(range(first, last + 1)):
                    raise ValueError("Overlapping team article sections")
                used.update(range(first, last + 1))
            key = row["publisher"], row["url"], row["game_id"] if weekly_url(row["publisher"], row["url"]) else None
            if checked != {k: v for k, v in row.items() if k != "retrieved_at_utc"} or key in seen:
                raise ValueError(f"Article no longer verifies: {key}")
            seen.add(key)
    return len(seen)


def collect(directory, games, config, *, upcoming=False):
    before = records_before((g for g in games if "home_score" in g), standings=True)
    index = game_index(games)
    targets = [g for g in games if not upcoming or "home_score" not in g]
    if not targets:
        print("No matching games in the saved schedules")
        return
    teams = {g[k] for g in targets for k in ("home_abbr", "away_abbr")}
    start = (stamp(targets[0]["scheduled_start_utc"]) - timedelta(days=7)).date().isoformat()
    end = targets[-1]["game_date_et"]
    path = directory / "articles.jsonl"
    records = []
    if path.exists():
        with path.open() as handle:
            records = list(map(json.loads, handle))
    known = {(r["publisher"], r["url"]) for r in records}
    (directory / "articles").mkdir(exist_ok=True)
    audit_path = directory / "article_search.json"
    audit = json.loads(audit_path.read_bytes()) if audit_path.exists() else {}
    blocked = unverified_editions(audit)

    def scan(pair):
        team, slug = pair
        urls, failures, editions = discover(team, slug, start, end, index, upcoming=upcoming)
        found = []
        for url in urls:
            if (team, url) in known:
                continue
            try:
                raw, meta = editions[url] if url in editions else fetch(url)
                entries = article_records(team, url, raw, index, before, config["cutoff_minutes"],
                                          retrieved=meta["retrieved_at_utc"], api_url=meta["url"] if url in editions else None)
                for row in entries:
                    if rejected_revision(row, blocked):
                        continue
                    if not upcoming or stamp(meta["retrieved_at_utc"]) <= stamp(row["cutoff_utc"]):
                        preserve(directory, row["path"], gzip.compress(raw, mtime=0))
                        found.append(dict(row, retrieved_at_utc=meta["retrieved_at_utc"]))
            except (OSError, ValueError, KeyError, AssertionError) as error:
                failures[url] = str(error)
            if url not in editions:
                time.sleep(1)
        print(f"{team}: {len(urls)} candidate URLs, {len(found)} new eligible articles", flush=True)
        return team, found, dict(candidate_urls=len(urls), failures=failures)
    with ThreadPoolExecutor(max_workers=5) as pool:
        for team, rows, diagnostics in pool.map(scan, [(t, SLUGS[t]) for t in sorted(teams)]):
            if upcoming:
                audit.setdefault(team, {})["upcoming"] = diagnostics
            else:
                audit.setdefault(team, {}).update(diagnostics)
            records.extend(rows)
    rows = sorted(records, key=lambda r: (r["game_date_et"], r["game_id"], r["publisher"], r["url"]))
    atomic_save(path, "".join(json.dumps(r) + "\n" for r in rows).encode())
    atomic_save(audit_path, json.dumps(audit, indent=2, sort_keys=True).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--historical", action="store_true", help="Use frozen game IDs and a separate historical supplement")
    scope.add_argument("--upcoming", action="store_true", help="Capture live stories for saved slates before cutoff")
    args = parser.parse_args()
    config = json.loads(CONFIG_PATH.read_text())
    directory = HISTORICAL if args.historical else DIRECTORY
    games = working_history(config, HISTORICAL) if args.historical else season_games(directory, include_scheduled=True)
    if args.validate:
        print(validate_articles(directory, games, config))
    else:
        directory.mkdir(parents=True, exist_ok=True)
        with slate_lock(directory):
            collect(directory, games, config, upcoming=args.upcoming)
