"""Collect and replay league, wire and independent previews separately from team notes."""
import argparse
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
import gzip
import hashlib
import html
import json
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from capture_pregame_notes import fetch, preserve, slate_lock
from collect_notes_v2 import CONFIG_PATH, CUP_FINALS, cutoff_of, league_page, records_before, strip_html, utc
from collect_pilot import ET, ROOT, iso
from collect_recent_articles import (RESULT, SCOUTING, SLUGS, archive_time, article_has_result, crawl_time, fixture_records,
                                     fixture_sentence, mentions_opponent, premature_result, reports_final,
                                     title_date_matches)
from collect_rich_stats import NBA_ABBR
from index_pregame_notes import PREVIEWS as INDEX, articles, schedule
from nba_dataset import write_table
from notes_snapshot import digest, stamp
from postgame_screen import nickname

RAW = ROOT / "data/raw/matchup_previews"
WIRE = "https://fieldlevelmedia.com"
FEED = WIRE + "/wp-json/wp/v2/news?"
FOX = "https://www.foxsports.com/stories/nba/"
FOX_OTHER = "https://www.foxsports.com/stories/other/"
FOX_CAPSULE = "https://www.foxsports.com/articles/nba/"
FOX_SECTIONS = {FOX: "fs/nba", FOX_OTHER: "fs/other", FOX_CAPSULE: "NBA"}
FOX_ARCHIVE = re.compile(r"https?://(?:www|msn)\.foxsports\.com(?::80)?/nba/story/([a-z0-9-]+)-preview-(\d{6})"
                         r"(?:\?cmpid=feed:[\w-]+)?")
FOX_MSN = re.compile(r"https?://(?:msn|www)\.foxsports\.com(?::80)?/nba/story/([A-Za-z0-9-]+-Preview-\d+)"
                     r"(?:\?[^#]*)?")
GAZETTE = "https://gazette.com/wp-json/wp/v2/posts/"
NIGERIAN_VOICE = "https://www.thenigerianvoice.com/sports/"
CHRON = "https://www.chron.com/sports/rockets/article/"
SFGATE = "https://www.sfgate.com/warriors/article/"
NBC = "https://www.nbcsports.com/nba/news/"
DEVDISCOURSE = "https://www.devdiscourse.com/article/sports-games/"
THE_SCORE = "https://www.thescore.com/nba/news/"
ESPN_PREVIEW = re.compile(
    r"https?://(?:(?:(?:scores|sports)\.)?espn\.go|www\.espn)\.com(?::80)?/nba/preview"
    r"(?:(?:\?gameId=|/_/gameId/)(\d{9})|/_/id/(\d{9})/gameId/\2/([a-z0-9-]+-vs-[a-z0-9-]+))")
CBS_PREVIEW = re.compile(
    r"https?://www\.cbssports\.com(?::80)?/nba/gametracker/preview/"
    r"(NBA_(20\d{6})_([A-Z]{2,3})@([A-Z]{2,3}))(?:/[a-z0-9-]+-preview|/)?")
CBS_TEAMS = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "PHO": "PHX", "SA": "SAS"}
YAHOO_GAME = re.compile(r"http://sports\.yahoo\.com(?::80)?/nba/preview\?gid=(20\d{6})(\d{2})(?:&\.tsrc=samsungwn)?")
STATS_GAME = re.compile(
    r"https?://(?:scores\.(?:calgarysun|edmontonsun|ottawasun|torontosun|winnipegsun|nbcsports)"
    r"|stats\.(?:washingtonpost|nesn)|hosted\.stats)\.com"
    r"(?::80)?/nba/preview\.asp\?g=(20\d{6})(\d{2})(?:&home=(\d{1,2})&vis=(\d{1,2})(?:&final=true)?)?")
# In the syndicated STATS feed the two-digit suffix is the home team's ID.
STATS_TEAMS = {abbr: code for code, abbr in enumerate((
    "ATL BOS NOP CHI CLE DAL DEN DET GSW HOU IND LAC LAL MIA MIL MIN "
    "BKN NYK ORL PHI PHX POR SAC SAS OKC UTA WAS TOR MEM CHA").split(), 1)}
FUBO = "https://www.fubo.tv/news/"
IHEART = "https://sports.iheart.com/content/"
DENVER = "https://www.denverstiffs.com/"
HEAT = "https://heatnation.com/"
BROOKLYN = "https://thebrooklyngame.com/"
LAST_WORD = "https://lastwordonsports.com/basketball/"
HEAVY = "https://heavy.com/sports/nba/"
ON_SI = "https://www.si.com/nba/"
ESSENTIALLY = "https://www.essentiallysports.com/"
MAVS_BLOG = "https://mavsmadness.blogspot.com/"
GOTHAM = "https://gothamcitysportsnews.blogspot.com/"
DOCS = "https://www.docsports.com/"
GMS = "https://www.getmoresports.com/"
MADDUX = "https://www.madduxsports.com/blog/"
KINGS_HERALD = "https://kingsherald.com/"
BALLERS = "https://ballers.ph/"
ROCKETS_FUEL = "https://rocketsfuel.com/"
STRICKLAND = "https://www.thestrick.land/strick/"
OREGON = "https://oregonsportsnews.com/"
MEMPHIS = "https://www.allheartinhoopcity.com/"
CLE_SPORTS = "https://clesportstalk.com/"
CAVS_NATION = "https://cavaliersnation.com/"
KAT_COUNTRY = "https://katcountry989.com/"
BOURBON = "https://www.bourbonstreetshots.com/"
ARIZONA_SPORTS = "https://arizonasports.com/"
SACTOWN_SPORTS = "https://sactownsports.com/"
WORDPRESS_FEEDS = {
    ARIZONA_SPORTS + "wp-json/wp/v2/posts?": ("PHX", "Arizona Sports"),
    SACTOWN_SPORTS + "wp-json/wp/v2/posts?": ("SAC", "Sactown Sports"),
    BOURBON + "wp-json/wp/v2/posts?": ("NOP", "Bourbon Street Shots"),
    KAT_COUNTRY + "wp-json/wp/v2/posts?": (None, "Field Level Media"),
    CAVS_NATION + "wp-json/wp/v2/posts?": ("CLE", "Cavaliers Nation"),
    CLE_SPORTS + "wp-json/wp/v2/posts?": ("CLE", "CLE Sports Talk"),
    KINGS_HERALD + "wp-json/wp/v2/posts?": ("SAC", "Sactown Royalty"),
    BALLERS + "wp-json/wp/v2/posts?": (None, "Ballers PH"),
    MEMPHIS + "wp-json/wp/v2/posts?": ("MEM", "All Heart in Hoop City"),
    "https://www.forumblueandgold.com/wp-json/wp/v2/posts?": ("LAL", "Forum Blue & Gold"),
    "https://www.warriorsworld.net/wp-json/wp/v2/posts?": ("GSW", "Warriors World"),
    MADDUX + "wp-json/wp/v2/posts?": (None, "Maddux Sports"),
}
NBA = "https://www.nba.com"
GAME = re.compile(r"https://www\.nba\.com/game/(?:([a-z]{3})-vs-([a-z]{3})-)?(00[26]\d{7})(?:/preview)?/?")
LEGACY_GAME = re.compile(
    r"https?://www\.nba\.com(?::80)?/games/(20\d{6}/[A-Z]{6})/gameinfo\.html"
    r"(?:\?(?:(?:ls=slt&)?ls=[\w%:-]+(?:&left=true)?)?)?")
# Independent publications. A market is a fixture check, never a team credit.
MARKETS = {
    "soaringdownsouth": "ATL", "hardwoodhoudini": "BOS", "swarmandsting": "CHA",
    "pippenainteasy": "CHI", "kingjamesgospel": "CLE", "thesmokingcuban": "DAL",
    "nugglove": "DEN", "pistonpowered": "DET", "bluemanhoop": "GSW", "spacecityscoop": "HOU",
    "8points9seconds": "IND", "clipperholics": "LAC", "lakeshowlife": "LAL", "bealestreetbears": "MEM",
    "allucanheat": "MIA", "behindthebuckpass": "MIL", "dunkingwithwolves": "MIN",
    "pelicandebrief": "NOP", "dailyknicks": "NYK", "thunderousintentions": "OKC",
    "orlandomagicdaily": "ORL", "thesixersense": "PHI", "valleyofthesuns": "PHX",
    "ripcityproject": "POR", "aroyalpain": "SAC", "airalamo": "SAS", "raptorsrapture": "TOR",
    "thejnotes": "UTA", "wizofawes": "WAS", "raptorsrepublic": "TOR", "nothinbutnets": "BKN",
    "dailythunder": "OKC", "213hoops": "LAC", "cavaliersnation": "CLE",
    "bullsbythehorns": "CHI",
    "atlallday": "ATL", "houseofhouston": "HOU", "tipofthetower": "TOR", "oldnorthbanter": "CHA",
    "empirewritesback": "NYK", "lasportshub": "LAL", "sportdfw": "DAL", "detroitjockcity": "DET",
    "goldengatesports": "GSW", "milehighmaniac": "DEN",
    "heartland-sports": "OKC", "nowthatsthunderbasketball": "OKC", "fansided": "NBA", "hoopshabit": "NBA",
}
LOCAL = re.compile(r"https://(" + "|".join(re.escape("www.dailythunder" if site == "dailythunder" else site)
                                           for site in MARKETS) + r")\.com/(?:(20\d{2}/\d{2}/\d{2})/|posts/)?[\w-]+/?")
THUNDER_COLUMNS = {"heartland-sports": "Heartland Sports", "nowthatsthunderbasketball": "Now That's Thunder Basketball"}
PICKS = re.compile(r"\b(?:bets?|betting|sportsbook|odds\w*|fantasy|picks|predictions?|point spread|money[- ]?line|"
                   r"(?:beat|cover)(?:ing)? (?:the )?spread|line: [A-Z][\w .]{1,30} (?:by )?[+–-]?\d+|"
                   r"\d+(?:\.\d+)? (?:spread|favou?rites?|underdogs?)|"
                   r"favou?rites? by|favou?red by|point (?:favou?rites?|underdogs?)|against the spread|"
                   r"over[ /–—-]*under|gambling|draftkings|fanduel|vegas (?:line|says|has|favou?rs|predicted)|"
                   r"(?:take|and|need) the (?:over|under)|with the points|(?:I|we)(?:[’']ll| will) take the \w+|"
                   r"give me the \w+ \d{2,3}|(?:I |we )?(?:will )?predict \d{2,3}|"
                   r"expect .{1,65}final score of \d{2,3}|we will win)\b", re.I)
MARKET = re.compile(
    r"\b(?:ats|spreads?|underdogs?|favou?rites?|favou?red|oddsmakers?|bookmakers?|handicapp?\w*|"
    r"bettors?|wager\w*|pick|against the number|cash|laying|covers?|covered|covering|totals?|money[- ]?lines?|"
    r"O/U|free plays?|consensus|ML|vig|props?|dogs?|backers?|gambl\w*|casinos?|payout|fading|sports ?books?|"
    r"parlays?|units?|bovada|5dimes?|bodog|maddux|docsports|doc.s sports|vegas|premium|bankroll|affiliate|"
    r"click|purchase|guarantee|straight up|(?:I|we) (?:like|prefer|favor|expect|pick|take|think|predict)|"
    r"posted line|the (?:over|under)|lean(?:ing)? toward|play remains|easy \w+ win|take \w+ and the|"
    r"(?:will|should|likely) (?:win this|prevail|beat|defeat|win by)|value on the|"
    r"(?-i:OVER|UNDER|OU|WINNER|SU))\b|[+$]|(?<![\w-])-\d", re.I)
PROMO = re.compile(
    r"^(?:[#@—–]|next:|related:|more:)|https?://|\.com\b|\s@\w|\d{4}; [^;]+, [A-Z]{2}, (?:USA|Canada);|"
    r"\b(?:more from|read more|mandatory credit|photo(?:graph)? (?:credit|by|courtesy)|getty|USA today sports|"
    r"US ?PRESSWIRE|image credit|facebook|twitter|instagram|fansided|follow (?:us|me|along)|podcast|"
    r"stay tuned|social media|voice heard|write for|looking for writers|"
    r"add new talent|join (?:us|our)|(?:looking for|seeking|become a|recruiting) (?:new )?contributors?|"
    r"contributors? (?:wanted|needed|to (?:this|our) (?:blog|site))|comments?|newsletter|subscribe|game thread|"
    r"check out|check back|watch online|live ?stream|fubo(?:tv)?|let us know|click here|sign up|"
    r"read our recap here|how to watch|watch live|free trial)\b|"
    r"\b[a-z]{4,}\.[a-z]{3,}\b", re.I)
SIDES = ("away", "home")
TIP_TIME = re.compile(
    r"(?:When|Tip[ -]?off|Game time)\s*:\s*(?:(?P<day>\w+, \d\d \w+ 20\d\d) at )?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d\d))?\s*(?(day)(?:pm)?|(?P<half>[ap])\.?m\.?)\s*(?P<zone>[PMCE][DS]?T)", re.I)
TIP_ZONES = {"E": ET, "C": ZoneInfo("America/Chicago"),
             "M": ZoneInfo("America/Denver"), "P": ZoneInfo("America/Los_Angeles")}
FORWARD = re.compile(
    r"\b(?:will|when|look(?:s|ing)? (?:to|for)|hosts?|visits?|try|set to|aims?|faces?|meets?|travels?|"
    r"takes? on|welcomes?|seeks?|heads? to|plays?|chases?|attempts?|clash|hopes?|against|can|battle|"
    r"tip|square off|gets? (?:a|the)|awaits?|hoping|with a (?:win|victory)|oppose|match[ -]?up|opener|could|"
    r"out to|in search of|chance|must|season debut|rematch|continue|opponent|begins?|next up|up next|are meeting)\b", re.I)


def store(raw, meta):
    """Many articles can share one unmodified response and one receipt."""
    checksum = digest(raw)
    if meta["sha256"] != checksum:
        raise ValueError("Preview source checksum mismatch")
    path = RAW / (checksum + ".gz")
    if not path.exists():
        preserve(RAW, path.name, gzip.compress(raw, mtime=0))
    receipt = path.with_suffix(".json")
    if not receipt.exists():
        preserve(RAW, receipt.name, json.dumps(meta, sort_keys=True).encode())


def collect_wire(after, before):
    for page in range(1, 1000):
        params = {"news_cat[terms]": "14,4387", "news_cat[operator]": "AND",
                  "_fields": "id,date_gmt,modified_gmt,link,type,status,title,content,news_cat,class_list",
                  "before": iso(before), "after": iso(after), "order": "desc", "per_page": 100, "page": page}
        try:
            raw, meta = fetch(FEED + urlencode(params))
        except HTTPError as exc:
            # A full final page is followed by WordPress's out-of-range response.
            if page > 1 and exc.code == 400 and b"rest_post_invalid_page_number" in exc.read():
                return
            raise
        items = json.loads(raw)
        if not isinstance(items, list) or meta["resolved_url"] != meta["url"]:
            raise ValueError("Unexpected preview feed")
        if items:
            store(raw, meta)
        if len(items) < 100:
            return
        time.sleep(4)


def fetch_upcoming(url):
    """Retry transient NBA errors once, leaving unpublished games for the next capture."""
    for attempt in range(2):
        try:
            return fetch(url)
        except HTTPError as exc:
            if exc.code not in (404, 500, 502, 503, 504):
                raise
            exc.close()
            if exc.code == 404 or attempt:
                print(f"Skipped {url} (HTTP {exc.code})", file=sys.stderr)
                return None
            time.sleep(5)


def capture_upcoming(games, config):
    by_day = defaultdict(dict)
    now = datetime.now(UTC)
    # The live page also contains a changing scoreboard. Once the preview
    # passes validation, fetching another snapshot usually duplicates it.
    captured = {}
    if INDEX.exists():
        columns = ["game_id", "cutoff_utc", "publisher", "evidence"]
        captured = {r["game_id"]: r["cutoff_utc"] for r in pq.read_table(INDEX, columns=columns).to_pylist()
                    if r["publisher"] == "NBA.com" and r["evidence"] == "captured"}
    for game in games:
        cutoff = cutoff_of(game, config)
        if now < cutoff <= now + timedelta(hours=36) and captured.get(game["game_id"]) != cutoff:
            by_day[game["game_date_et"]][game["away_abbr"] + game["home_abbr"]] = cutoff
    for day, pairs in by_day.items():
        schedule_page = fetch_upcoming(NBA + "/games?date=" + day)
        if not schedule_page:
            continue
        raw, _ = schedule_page
        if league_page(raw).get("selectedDate") != day:
            raise ValueError(f"Unexpected NBA schedule for {day}")
        for path in sorted(set(re.findall(r'href="(/game/[a-z0-9-]+)"', raw.decode()))):
            match = GAME.fullmatch(NBA + path)
            if not match or not match[1]:
                continue
            cutoff = pairs.get((match[1] + match[2]).upper())
            if not cutoff or datetime.now(UTC) >= cutoff:
                continue
            time.sleep(2)
            preview = fetch_upcoming(NBA + path + "/preview")
            if not preview:
                continue
            raw, meta = preview
            story = league_page(raw).get("story") or {}
            if story.get("storyType") == "preview" and stamp(meta["retrieved_at_utc"]) <= cutoff:
                store(raw, meta)


def team_mentions(game, text):
    return sum(mentions_opponent(game, game[side + "_abbr"], text) for side in SIDES)


def wire_game(item, received, fixtures, review=None):
    """Use only published, public NBA stories from the original news feed."""
    if (item["type"] != "news" or item["status"] != "publish" or item["content"]["protected"]
            or not item["link"].startswith(WIRE + "/nba/")
            or "news_cat-nba" not in item["class_list"]):
        return
    if "news_cat-preview" not in item["class_list"] and not review:
        return
    published, modified = (stamp(item[k] + "Z") for k in ("date_gmt", "modified_gmt"))
    title = html.unescape(item["title"]["rendered"]).strip()
    text = "\n".join(p.strip() for p in strip_html(item["content"]["rendered"]).splitlines() if p.strip())
    return published_story(fixtures, received, published, modified, "Field Level Media",
                           item["link"], str(item["id"]), title, text, review)


def capsule_text(text):
    """Keep the matchup and AP analysis separate from an inserted sportsbook line."""
    if "BOTTOM LINE:" not in text[:350]:
        return text
    listing, label, analysis = text.partition("BOTTOM LINE:")
    listing = re.split(r"\b(?:[A-Z]+ SPORTSBOOK (?:NBA )?)?LINE\s*:", listing, maxsplit=1)[0]
    return listing + label + analysis


def ap_capsule(story, before):
    """AP can publish the day before the game. Check the explicit clock and both records."""
    if not story:
        return
    game, row = story
    listing, label, text = row["text"].partition("BOTTOM LINE:")
    if not label or len(listing) >= 350 or "The Associated Press created this story" not in text:
        return
    day = date.fromisoformat(game["game_date_et"])
    # Neutral-site listings can put the weekday directly after the second record.
    tip = re.search(rf"[;)] {day:%A}, (\d{{1,2}}(?::\d\d)? p\.m\. E[DS]T)\b", listing)
    if not tip or not printed_tip_matches(game, "When: " + tip[1]) or not fixture_records(game, listing, before):
        return
    # Some syndicators omit linked names from the automated production credit.
    body = row["text"].partition("The Associated Press created this story")[0].rstrip("_ \r\n")
    body = re.sub(r"\s+-{3,}$", "", body)
    return game, dict(row, text=body)


def substantial_preview(game, row):
    text = row["text"]
    words = len(text.split())
    if row["url"].startswith(MAVS_BLOG):
        # The entry parser checks ten projected starters and the separate notes section.
        return text.count("Projected Starters") == 1 and len(text.splitlines()) >= 16
    if row["url"].startswith(IHEART):
        # Each independently checked table has a heading and exactly five rows.
        return len(text.splitlines()) == 12
    if row["url"].startswith(FUBO):
        return text.count(" Leader:") == 10 or words >= 200
    if words >= 230:
        return True
    if row["url"].startswith((ARIZONA_SPORTS, SACTOWN_SPORTS, CAVS_NATION)):
        # Short reports need both a confirmed absence and context about the player's role,
        # or a list of player statuses for each club alongside the injury analysis.
        if words < 90 or team_mentions(game, text) != 2:
            return False
        if row["url"].startswith(SACTOWN_SPORTS):
            return (words >= 150 and all(re.search(
                rf"^{re.escape(game[s + '_team'])}\n[^()\n]+ \([^)\n]+\) – (?:OUT|QUESTIONABLE)$", text, re.M)
                for s in SIDES) and text.count(" – OUT") >= 4)
        return (bool(re.search(r"\bwill (?:sit out|not play)\b", text)) and "lineup" in text
                and bool(re.search(r"\baveraging \d+", text)) and "points" in text)
    if row["url"].startswith(BOURBON):
        return (words >= 200 and text.startswith("Keys to Victory\n")
                and re.findall(r"^(\d+)\. ", text, re.M) == ["1", "2", "3"]
                and len(SCOUTING.findall(text)) >= 4)
    if row["url"].startswith("https://bealestreetbears.com/"):
        # A short scouting column can end with a separate fixture card.
        analysis, sep, card = text.partition("\nWho : ")
        return bool(sep and card.startswith(f'{game["away_team"]} @ {game["home_team"]}\n')
                    and printed_tip_matches(game, card) and len(analysis.split()) >= 180
                    and date.fromisoformat(game["game_date_et"]).strftime("%A") in analysis
                    and team_mentions(game, analysis) == 2 and len(SCOUTING.findall(analysis)) >= 4)
    if row["url"].startswith(NBC) and row["publisher"] == "NBC Sports":
        # Short lineup reports must quantify the absent starter's role
        # or explicitly give availability for both sides.
        if words < 170 or team_mentions(game, text) != 2:
            return False
        if (re.search(r"\bis out\b", text) and re.search(r"\bwill start for\b", text)
                and re.search(r"\baveraging \d+(?:\.\d+)? points\b", text)
                and re.search(r"\b\d+(?:\.\d+)? (?:rebounds|assists)\b", text)):
            return True
        returning = re.search(r"^(.{1,130})\bwill return to the lineup\b", text, re.M)
        missing = re.search(r"^(.{1,90})\blisted both [^\n.]{1,90} as out\b", text, re.M)
        return bool(returning and missing and re.search(r"\b(?:injury|knee|ankle|soreness)\b", text)
                    and any(mentions_opponent(game, game[a + "_abbr"], returning[1])
                            and mentions_opponent(game, game[b + "_abbr"], missing[1])
                            for a, b in (SIDES, SIDES[::-1])))
    if row["url"].startswith(FOX_OTHER) and " STARTERS\n" in text:
        # Some FOX Sports Ohio editions open with the two starting lineups.
        return any(len(text.partition(label)[2].split()) >= 90 for label in ("\nNOTABLE\n", "\nPregame notes:\n"))
    if row["url"].startswith(FOX) and game["season"] == 2019:
        # Early editions have no BOTTOM LINE label. Both clubs get a
        # statistical comparison and a separately named injury list.
        analysis = text.partition("\n")[2]
        for side in ("away", "home"):
            nickname = game[side + "_team"].split()[-1]
            analysis, heading, status = analysis.rpartition(nickname + " Injuries:")
            if not heading or not status.strip():
                return False
        return (len(analysis.split()) >= 80 and team_mentions(game, analysis) == 2
                and len(re.findall(r"\b\d{1,2}-\d{1,2}\b", analysis)) >= 4 and bool(SCOUTING.search(analysis)))
    # Early-season AP capsules can have no last-ten section. Require analysis
    # of both teams before the injury list, independently of the fixture header.
    if row["url"].startswith(FOX_CAPSULE) or row["publisher"] == "Associated Press":
        analysis, _, injuries = text.partition("BOTTOM LINE:")[2].partition("INJURIES:")
        return (bool(injuries.strip()) and len(analysis.split()) >= 80 and team_mentions(game, analysis) == 2
                and bool(SCOUTING.search(analysis)))
    return False


def prior_totals_match(game, text, games):
    """Some AP season summaries omit the final game, despite correct current standings."""
    analysis = text.partition("BOTTOM LINE:")[2].partition("INJURIES:")[0]
    if not re.search(r"\b(?:last season|season ago)\b", analysis):
        return True
    for side in SIDES:
        team = game[side + "_abbr"]
        city = game[side + "_team"].rsplit(" ", 1)[0].removesuffix(" Trail")
        city = "Los Angeles" if city == "LA" else city
        match = re.search(rf"\b{re.escape(city)} (?:went|finished) (\d+)-(\d+) overall\b", analysis)
        if not match:
            continue
        played = [g for g in games if g["season"] == game["season"] - 1 and g["game_id"] not in CUP_FINALS
                  and "home_score" in g and team in (g["home_abbr"], g["away_abbr"])]
        wins = sum((g["home_abbr"] == team) == (g["home_score"] > g["away_score"]) for g in played)
        if (wins, len(played) - wins) != tuple(map(int, match.groups())):
            return False
    return True


def reviewed_comparison(game, row, review):
    """Keep short AP comparisons only after checking each prior-season split against game logs."""
    text = row["text"]
    if (not row["url"].startswith(FOX_CAPSULE) or not review or review.get("game_id") != game["game_id"]
            or review.get("text_sha256") != digest(text.encode())):
        return False
    analysis, _, injuries = text.partition("BOTTOM LINE:")[2].partition("INJURIES:")
    # The AP lists the host first in both sections, even when the headline starts with the visitor.
    for side in SIDES:
        city, nickname = game[side + "_team"].rsplit(" ", 1)
        parts = re.split(rf"\b{re.escape(city)} (?:went|finished) (?=\d+-\d+)", analysis)
        injuries, label, status = injuries.rpartition(nickname + ": ")
        if len(parts) != 2 or not label or not re.search(r": (?:day to day|out)\b|None listed\.", status):
            return False
        analysis, section = parts
        records = re.findall(r"\b\d{1,2}-\d{1,2}\b", section)
        if (len(records) < 2 or review.get("prior_records", {}).get(game[side + "_abbr"]) != records
                or nickname not in section or "last season" not in section
                or len(re.findall(r"\b\d+\.\d+\b", section)) < 2):
            return False
    return True


def gazette_story(raw, meta, fixtures, before):
    item = json.loads(raw)
    if (meta["url"] != meta["resolved_url"] or meta["url"] != GAZETTE + str(item["id"])
            or item["type"] != "post" or item["status"] != "publish" or item["content"]["protected"]
            or not {"tag-ap", "category-sports"}.issubset(item["class_list"])):
        return
    # The archive can display a Mountain wall clock identical to its GMT field.
    # Require both interpretations of each timestamp to clear the cutoff.
    def latest(field):
        local = datetime.fromisoformat(item[field]).replace(tzinfo=ZoneInfo("America/Denver"), fold=1)
        return max(stamp(item[field + "_gmt"] + "Z"), local.astimezone(UTC))

    day = date.fromisoformat(item["date"][:10])
    url = item["link"]
    if url != f"https://gazette.com/{day:%Y/%m/%d}/{item['slug']}/":
        return
    title = html.unescape(item["title"]["rendered"]).strip()
    text = capsule_text(" ".join(strip_html(item["content"]["rendered"]).split()))
    story = published_story(fixtures, stamp(meta["retrieved_at_utc"]), latest("date"), latest("modified"),
                            "Associated Press", url, url, title, text)
    return ap_capsule(story, before)


def cleveland_preview(item, meta, fixtures, before):
    """FOX Sports Ohio printed both records, lineups and a tip or broadcast listing."""
    url, title, text = meta["url"], item["headline"].strip(), item["articleBody"].strip()
    heading = re.fullmatch(r"(?:Game #(\d+) - )?(?:Cavaliers|Cavs) \(\d+-\d+\) (at|vs\.) [\w ]+ \(\d+-\d+\)"
                           r"(?: - Game #(\d+))?", title)
    clock = re.search(r"(?:TIP-OFF:?|TV/Radio:)\s*((?:1[0-2]|[1-9])(?::[0-5]\d)? p\.m\.)(?: (E[DS]?T))?"
                      r"(?:TV: |TELEVISION|,? )FOX Sports Ohio", text)
    lineup = re.search(r"((?:PROBABLE|PROJECTED) STARTERS|STARTING LINEUPS)(.+?)(NOTABLE|Pregame notes:)", text, re.S)
    if not heading or not clock or not lineup or not re.search("VENUE|Venue:", text[:clock.start()]):
        return
    published, modified = stamp(item["datePublished"]), stamp(item["dateModified"])
    if not published <= modified <= stamp(meta["retrieved_at_utc"]):
        return
    tip = "When: " + clock[1] + " " + (clock[2] or "ET")
    game = regional_game(fixtures, before, title, title, tip, published, modified, "CLE")
    side = "away" if heading[2] == "at" else "home"
    number = heading[1] or heading[3]
    # Some road columns give a TV/radio start half an hour before tip
    # and label Eastern wall time EST even in March. Require the host
    # city, game number and both lineup records. Never shift a labeled tip.
    if (not game and side == "away" and number and lineup[3] == "Pregame notes:"
            and clock[0].startswith("TV/Radio:")):
        start = datetime.strptime(clock[1].replace("p.m.", "PM"), "%I:%M %p" if ":" in clock[1] else "%I %p")
        if start.hour == 23 and start.minute >= 30:
            return
        tip = (start + timedelta(minutes=30)).strftime("When: %-I:%M p.m. ET")
        game = regional_game(fixtures, before, title, title, tip, published, modified, "CLE")
        if not game or not text[:clock.start()].rstrip(". ").endswith(", " + game["home_team"].rsplit(" ", 1)[0]):
            return
    if (not game or game[side + "_abbr"] != "CLE" or team_mentions(game, url.rsplit("/", 1)[1].replace("-", " ")) != 2
            or published.astimezone(ET).date().isoformat() != game["game_date_et"]
            or number and int(number) != sum(before[game["game_id"], side]) + 1):
        return
    # The migration joined headings and consecutive positions without spaces.
    starters = lineup[2]
    positions = ["C", "PF", "SF", "SG", "PG"] * 2
    if lineup[3] == "Pregame notes:":
        starters = re.sub(r"(?<=[a-z.])(?=[A-Z0-9 ]+ \(\d+-\d+\))", "\n", starters)
        if not fixture_records(game, starters, before):
            return
        starters = re.sub(r"(?<=\))(?=C )|(?<=[a-z.])(?=[PS][FG] )", "\n", starters)
        if re.findall(r"(?m)^(C|PF|SF|SG|PG) ", starters) != positions:
            return
    else:
        starters = re.sub(r"(?<=[a-z.])(?=[CFG] [–-] |COACHES:)", "\n", starters)
        starters = re.sub(r"(?<=[a-z]\.)(?=[A-Z0-9])", "\n", starters)
        slots = re.findall(r"(?:^|[;,] |\n)(C|PF|SF|SG|PG|F|G) [–-] ", starters)
        if not ((slots == ["C", "F", "F", "G", "G"] and starters.count(" vs. ") == 6)
                or (slots == positions and starters.count("Coach:") == 2)):
            return
    if team_mentions(game, starters) != 2:
        return
    lead = re.split("VENUE|Venue:", text, maxsplit=1)[0].removeprefix("OPENING TIP").strip()
    notes = re.split(r"Follow Sam Amico|Twitter: @", text[lineup.end():], maxsplit=1)[0].strip()
    if len(notes.split()) < 90:
        return
    body = f"{lead}\n{lineup[1]}\n{starters}\n{lineup[3]}\n{notes}".strip()
    body = re.sub(r"(?<=[a-z]\.)(?=[A-Z])", " ", body)
    return preview_entry(game, "FOX Sports", url, title, body, published, modified)


def rematch_excerpt(story, review, codes):
    """Omit the previous game's result when its UTC date is today's local game date."""
    if not story:
        return
    game, row = story
    day = date.fromisoformat(game["game_date_et"])
    code = (day - timedelta(days=1)).strftime("%Y%m%d/") + game["away_abbr"] + game["home_abbr"]
    prior = codes.get(code)
    if (not prior or "home_score" not in prior or prior["game_id"] != review.get("previous_game_id")
            or review.get("game_id") != game["game_id"] or digest(row["text"].encode()) != review.get("text_sha256")):
        return
    tip = stamp(prior["scheduled_start_utc"])
    if tip.date() != day or tip >= row["published_utc"]:
        return
    winner, loser = sorted(SIDES, key=lambda s: prior[s + "_score"], reverse=True)
    score = f"{prior[winner + '_score']}-{prior[loser + '_score']}"
    lead = f"In the last matchup on {day:%B} {day.day} the {nickname(prior[winner + '_team'])} won {score} "
    before, found, after = row["text"].partition(lead)
    if found and before.endswith(". ") and re.match(r"led by [^.]{1,160}\. TOP PERFORMERS: ", after):
        return game, dict(row, text=before + after.split(". ", 1)[1])


def fox_revision(raw, item):
    """Use the latest revision, including the update printed above the article."""
    # Some pages retain the original publication in both JSON-LD clocks
    # while the visible update and dcterms.modified are years later.
    clocks = re.findall(rb'<meta name="dcterms\.modified"[^>]*content="([^"]+)"', raw)
    rendered = re.findall(rb'>(?:Published|Updated)</span>\s*<span [^>]+>([^<]+)</span>', raw)
    if len(clocks) != 1 or len(rendered) != 1:
        return
    try:
        published, modified = stamp(item["datePublished"]), stamp(item["dateModified"])
        updated = stamp(clocks[0].decode())
        label = re.sub(r"^([A-Z][a-z]{2})[a-z]?\.? ", r"\1 ", rendered[0].decode())
        label = label.replace("a.m.", "AM").replace("p.m.", "PM")
        minute = datetime.strptime(label, "%b %d, %Y %I:%M %p ET")
    except ValueError:
        return
    if (any(t.tzinfo is None for t in (published, modified, updated)) or modified < published
            or not any(minute == t.astimezone(ET).replace(second=0, microsecond=0, tzinfo=None)
                       for t in (modified, updated))):
        return
    return max(modified, updated)


def both_previous_results(story, before, fixtures):
    """Corroborate a reviewed matchup against both clubs' last games."""
    game, row = story
    text = row["text"]
    for side in SIDES:
        record = (before or {}).get((game["game_id"], side))
        if (not record or record == (0, 0) or any(r != record for r in named_records(game, side, text))
                or not prior_game_evidence(game, game[side + "_abbr"], record, text, fixtures, row["available_utc"])):
            return False
    return True


def fox_story(raw, meta, fixtures, before, codes=None):
    """Preview slugs recur across seasons. Only use the story currently bound to that URL."""
    url = meta["url"]
    section = next((label for prefix, label in FOX_SECTIONS.items() if url.startswith(prefix)), None)
    if not section or meta["resolved_url"] != url:
        return
    schema = re.search(rb'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', raw, re.S)
    if not schema:
        return
    graph = json.loads(schema[1]).get("@graph", [])
    pages = [x for x in graph if x["@type"] == "WebPage"]
    articles = [x for x in graph if x["@type"] == "NewsArticle"]
    if len(pages) != 1 or len(articles) != 1:
        return
    page, item = pages[0], articles[0]
    # Some AP capsules omit articleSection. Confirm the NBA path, publisher,
    # visible AP credit and exact story length before checking the capsule.
    ap = (section == "NBA" and "articleSection" not in item
          and item.get("publisher", {}).get("@id") == "https://www.foxsports.com/#organization"
          and b">Associated Press</div>" in raw and item.get("wordCount") == len(item["articleBody"].split()))
    if (page["url"] != url or item["@id"] != url + "#article" or not (ap or item.get("articleSection") == section)
            or item["mainEntityOfPage"]["@id"] != page["@id"]
            or any(page[k] != item[k] for k in ("datePublished", "dateModified"))):
        return
    revision = fox_revision(raw, item)
    if not revision:
        return
    item = dict(item, dateModified=iso(revision))
    title, text = item["headline"].strip(), capsule_text(item["articleBody"].strip())
    dated = section == "fs/nba" and re.search(r" \([A-Z][a-z]{2} \d{2}, 20\d{2}\)$", title)
    labeled = (title.lower().endswith(" preview") or title.lower().startswith("preview:")
               or "BOTTOM LINE:" in text[:350])
    review = meta.get("review") or {}
    column = review if section != "NBA" and review.get("passage") else None
    if section == "NBA" and not labeled:
        return
    if section == "fs/other":
        if re.match(r"(?:Game #\d+ - )?(?:Cavaliers|Cavs) \(\d+-\d+\)", title):
            return cleveland_preview(item, meta, fixtures, before)
        # Regional editions sometimes prefix the wire text with a TV listing.
        text = re.sub(r"^(?:TV:|Streaming live).{0,150}?FOX SPORTS GO\s*", "", text, flags=re.I | re.S)
        text = re.sub(r"^Game time:.{0,65}?TV:\s*(?:FOX Sports Florida|Sun Sports)\s*", "", text, flags=re.I)
        if not labeled:
            if not column and (re.search(r"\b(?:played|scored|beat|earned|took|rallied|won|lost)\b.{0,72}\bon \w+day\b",
                          text[:260], re.I) or not re.search(
                    r"\b(?:pre[ -]?game|before \w+day|[Vv]isits?|looks?|seek(?:s|ing)?|hopes?|tries|"
                    r"welcomes?|aims?|faces?|hosts?|heads?|meets?|prepares?|takes? on|goes for|will)\b",
                    title + " " + text[:420], re.I)):
                return
            text = re.sub(r"Follow [^\n.]{2,60} on Twitter\.?\s*$", "", text).rstrip()
            text = re.sub(r"^By [A-Z .'-]+STATS Writer", "", text)
            text = re.sub(r"(?<=[a-z]\.)(?=[A-Z])", " ", text)
    story = published_story(fixtures, stamp(meta["retrieved_at_utc"]), stamp(item["datePublished"]),
                            stamp(item["dateModified"]), "FOX Sports", url, item["@id"], title, text, column)
    if story and not title_date_matches(title, story[0]["game_date_et"]):
        return
    if story and column:
        game = story[0]
        day = date.fromisoformat(game["game_date_et"])
        if (digest(text.encode()) != column.get("text_sha256") or team_mentions(game, column["passage"]) != 2
                or not both_previous_results(story, before, fixtures)
                or not dated and day.strftime("%A") not in text
                and not (day.month == 12 and day.day == 31 and "New Year's Eve" in column["passage"])):
            return
    if section == "NBA":
        capsule = ap_capsule(story, before)
        if "previous_game_id" in review:
            return rematch_excerpt(capsule, review, codes or {})
        return capsule
    if story and section == "fs/nba" and re.search(r"\(\d{1,2}-\d{1,2},", text[:80]):
        game, row = story
        day = date.fromisoformat(game["game_date_et"])
        clock = re.search(rf"; {day:%A}, (\d{{1,2}}(?::\d\d)? p\.m\. E[DS]T)", text[:350])
        if not clock or not fixture_records(game, text[:clock.start()], before):
            return
        if game["season"] == 2019 and ":" not in clock[1]:
            # The 2019–20 feed lists only the hour, including for :15 and :30 tips.
            # Require publication an hour before even that earlier time. Omit the
            # clock from extracted text and keep the unedited listing in the receipt.
            hour = stamp(game["scheduled_start_utc"]).replace(minute=0)
            if (not printed_tip_matches(dict(game, scheduled_start_utc=iso(hour)), "When: " + clock[1])
                    or row["available_utc"] > hour - timedelta(hours=1)):
                return
            row = dict(row, text=text[:clock.start()] + "\n" + text[clock.end():].lstrip())
            story = game, row
        elif not printed_tip_matches(game, "When: " + clock[1]):
            return
    if story and (dated or not labeled):
        # FOX used the same dated format for previews and recaps. Never
        # carry the result of the first game forward to a rematch.
        game, row = story
        day = date.fromisoformat(game["game_date_et"])
        if re.search(r"\b(?:beats?|defeats?|outlasts?|routs?|wins? over|final score|\d{2,3}[-–]\d{2,3})\b",
                     title, re.I):
            return
        if dated:
            if dated[0] != f" ({day:%b %d, %Y})" or not url.endswith(day.strftime("-%b-%d-%Y").lower()):
                return
        else:
            # Some full previews ran under ordinary headlines. Require both teams in
            # the URL as well as the headline and lead, and a same-day publication.
            slug = url.rsplit("/", 1)[-1]
            if (row["published_utc"].astimezone(ET).date() != day or team_mentions(game, slug.replace("-", " ")) != 2
                    or re.search(r"-[a-z]{3}-\d{2}-20\d{2}$", slug)
                    or not FORWARD.search(text[:1100])
                    or re.search(r"\b(?:beats?|defeats?|outlasts?|routs?|edged|defeated|topped|outlasted|"
                                 r"routed|fell to|won over|recap|highlights)\b", text[:100], re.I)):
                return
    return story


def wordpress_article(page, url, schemas, site):
    """Bind a signed pregame column to its page, author and publisher in the metadata graph."""
    nodes = [node for schema in schemas for node in schema.get("@graph", [])]
    graph = {node["@id"]: node for node in nodes if "@id" in node}
    if site in THUNDER_COLUMNS:
        # These WordPress themes link the Article directly to the canonical URL.
        posts = [node for node in nodes if node.get("@type") == "Article"]
        if len(posts) != 1 or posts[0]["mainEntityOfPage"]["@id"] != url:
            return
        item, label = posts[0], THUNDER_COLUMNS[site]
        titles = re.findall(r'<h1 class="entry-title">(.*?)</h1>', page, re.S)
        if len(titles) != 1 or strip_html(titles[0]).split() != item["headline"].split():
            return
        start = '<div class="entry-content">'
    else:
        if site == "cavaliersnation":
            suffix, kind, label = "#article", "NewsArticle", "Cavaliers Nation"
            start = '<div class="entry-content rbct clearfix">'
        elif site == "raptorsrepublic":
            suffix, kind, label = "#blogposting", "BlogPosting", "Raptors Republic"
            start = '<div class="entry-content" itemprop="text">'
        else:
            suffix, kind, label = "#article", "Article", "213 Hoops"
            start = '<div class="content-inner">'
        item = graph.get(url + suffix)
        web = graph.get(url if site == "cavaliersnation" else url + "#webpage")
        if (not item or not web or item["@type"] != kind or web["@type"] != "WebPage"
                or web["url"] != url or item["mainEntityOfPage"]["@id"] != web["@id"]
                or any(item[key] != web[key] for key in ("datePublished", "dateModified"))):
            return
        if site == "cavaliersnation":
            if "Game Reports" not in item["articleSection"] or "Game Preview" not in item["headline"]:
                return
        elif site == "raptorsrepublic":
            if "Pre-Game" not in item["articleSection"] or not re.search(r"\b(?:game[ -]?day|pre[ -]?game)\b", item["headline"], re.I):
                return
        elif (item["articleSection"] not in ("Game Coverage", "Editorials")
              or not re.search(r"\bpreview\b", item["headline"], re.I)):
            return
    publisher = graph.get(item["publisher"]["@id"], {})
    author = graph.get(item["author"]["@id"], {})
    if (publisher.get("name") != label or publisher.get("url") != f"https://{site}.com/"
            or author.get("@type") not in ("Person", ["Person"]) or not author.get("name")):
        return
    body, end, _ = page.partition(start)[2].partition("</article>")
    if end:
        if site == "cavaliersnation":
            body, separator, _ = body.partition('<div class="e-shared-sec entry-sec">')
            if not separator:
                return
        elif site in THUNDER_COLUMNS:
            # Stop before sharing links, the author biography and related stories.
            body = re.split(r'<(?:div [^>]*(?:sharedaddy|author-info|jp-relatedposts)|footer\b)', body, maxsplit=1)[0]
        return item, publisher["name"], body


def thunder_article(page, url, schemas):
    """Daily Thunder reuses primer slugs. Require the canonical article and its dated edition."""
    articles = [a for a in schemas if isinstance(a, dict) and a.get("@type") == "Article"]
    if len(articles) != 1:
        return
    item = articles[0]
    publisher, author = item["publisher"], item["author"]
    if (publisher.get("url") != "https://www.dailythunder.com/" or not url.startswith(publisher["url"])
            or item["url"] != url or item["mainEntityOfPage"] != url or author.get("@type") != "Person"
            or not author.get("name") or "Preview" not in item.get("keywords", "").split(", ")
            or not re.search(r"\b(?:pregame primer|preview)\b", item["headline"], re.I)):
        return
    body = page.partition('<div class="single-content gh-content gh-canvas">')[2]
    body, end, _ = body.partition('<div class="gh-canvas">')
    if end:
        return item, publisher["name"], body


def thunder_column_lines(body):
    """Keep scouting paragraphs and labeled lists with their team headings."""
    section = team = ""
    for tag, content in re.findall(r"<(p|h2|h4|ul|ol)\b[^>]*>(.*?)</\1>", body, re.S):
        label = " ".join(strip_html(content).split())
        if tag == "h2":
            section, team = label, ""
            if section == "Game Notes":  # Links to rolling PDFs, followed by social media.
                break
        elif tag == "h4":
            team = label
        elif tag == "ul":
            if label.startswith("When:"):
                yield tag, "", label.partition(" Where:")[0]
            elif section in ("Projected Starters", "Injuries", "Head-to-Head") and "<a " not in content:
                yield tag, "", f"{section} {team} {content}"
            elif team and re.match(r"PG [–-] ", label) and content.count("<li>") == 5:
                yield tag, "", f"Probable starters {team} {content}"
        elif tag == "ol":
            if "keys" in team.lower():
                for key in re.findall(r"<li>(.*?)</li>", content, re.S):
                    yield tag, "", key
        elif not re.match(r"^(?:Radio|Twitter|Television|Location|Game Notes)\s*:", label, re.I):
            team = label if len(label.split()) <= 6 else ""
            yield tag, "", content


def bulls_column(page, url):
    """This Chicago archive labels the same wall clock as UTC and with a local offset."""
    article = re.findall(r'<article [^>]*\bcategory-game-previews\b[^>]*>(.*?)</article>', page, re.S)
    pages = re.findall(r'<meta property="og:url" content="([^"]+)"', page)
    if (len(article) != 1 or '<meta property="article:section" content="Game Previews"' not in page
            or '<meta property="og:site_name" content="Bulls By The Horns"' not in page
            or {u.replace("http://", "https://", 1) for u in pages} != {url}):
        return
    header, start, content = article[0].partition('<section class="entry">')
    body, end, _ = content.partition("</section>")
    title = re.findall(r'<h1 class="title">([^<]*\bPreview\b[^<]*)</h1>', header)
    clock = re.findall(r'<abbr class="date time published" title="([^"]+)"', header)
    if (not start or not end or len(title) != 1 or len(clock) != 1
            or not re.search(r'rel="author">[^<\s][^<]*</a>', header)):
        return
    local = datetime.fromisoformat(clock[0])
    if local.utcoffset() not in (timedelta(hours=-5), timedelta(hours=-6)):
        return
    times = []
    for field in ("published", "modified"):
        values = re.findall(rf'<meta property="article:{field}_time" content="([^"]+)"', page)
        if len(values) != 1 or not values[0].endswith("+00:00"):
            return
        wall = datetime.fromisoformat(values[0])
        if field == "published" and wall.replace(tzinfo=local.tzinfo) != local:
            return
        # Require all interpretations to clear cutoff, including Chicago's own DST rules.
        times.append(max(wall, wall.replace(tzinfo=local.tzinfo),
                         wall.replace(tzinfo=ZoneInfo("America/Chicago"), fold=1)).astimezone(UTC))
    return html.unescape(title[0]).strip(), body, *times


def slate_section(lines, meta, fixtures, published, modified, title, before):
    """Keep one uninterrupted matchup section of a signed, multi-game preview."""
    review = meta["review"]
    day = published.astimezone(ET).date()
    link = f"https://hoopshabit.com/articles-sitemap.xml?quarter_year=q{(day.month + 2) // 3}y{day.year}"
    if (not meta.get("sitemap") or sitemap_revision(meta, re.escape(link)) != modified
            or not published <= modified <= stamp(meta["retrieved_at_utc"]) or "Preview" not in title):
        return
    items = {int(n): " ".join(strip_html(p).split()) for _, n, p in lines}
    if len(items) != len(lines) or list(items) != sorted(items) or 0 not in items or review.get("omit"):
        return
    for cutoff, game in fixtures.get(published.date(), ()):
        if (game["game_id"] != review["game_id"] or "home_score" not in game
                or modified > cutoff or cutoff - published > timedelta(hours=48)):
            continue
        tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
        (away, visitors), (home, hosts) = (game[side + "_team"].rsplit(" ", 1) for side in ("away", "home"))
        if tip.date() == day and items[0].startswith("Tonight") and team_mentions(game, items[0]) == 2:
            record = before.get((game["game_id"], "away"))
            if (not record or not items.get(1, "").startswith(f"{away} vs. {home}: ")
                    or not re.search(rf"\b{record[0]}-{record[1]} overall\b", items[1])):
                return
            # Keep the matchup and the five starting positions. Drop the forecast.
            section = [items[1].removesuffix(
                " Below is a breakdown of all the match-ups tonight, as well as my prediction.")]
            for i, position in enumerate(("PG", "SG", "SF", "PF", "C"), 2):
                if not items.get(i, "").startswith(position + ":"):
                    return
                section.append(items[i])
            if not items.get(7, "").startswith("The Benches:"):
                return
        elif (tip.date() == day + timedelta(days=1) and (tip.month, tip.day) == (12, 25)
              and "Christmas" in title and "Christmas" in items[0]):
            clock = tip.strftime("%I:%M %p").lstrip("0")
            heading = f"{away} at {home} – {clock}; ESPN"
            starts = [int(n) for tag, n, _ in lines if tag == "h2" and items[int(n)] == heading]
            if len(starts) != 1:
                return
            section = [items.get(i, "") for i in range(starts[0], starts[0] + 6)]
            if (section[2] != f"Why the {visitors} will win:" or section[4] != f"Why the {hosts} will win:"
                    or any(tag != "p" for tag, n, _ in lines if starts[0] < int(n) < starts[0] + 6)):
                return
        else:
            return
        if not all(section) or review.get("paragraphs") != len(section):
            return
        text = reviewed_paragraphs(section, review, title)
        if text and team_mentions(game, text) == 2 and len(SCOUTING.findall(text)) >= 4:
            return preview_entry(game, "Hoops Habit", meta["url"], title, text, published, modified)


def continued_column(page, item, meta, body):
    """Join consecutive pages of a signed preview up to the last reviewed section."""
    url = meta["url"]
    seen = {meta["sha256"]}
    received = stamp(meta["retrieved_at_utc"])
    for number, source in enumerate(meta["pages"], 2):
        link = f"{url}{number}/"
        checksum = source["sha256"]
        if (link != source["url"] or link != source["resolved_url"] or f'"{link}"' not in page
                or checksum in seen or not re.fullmatch(r"[0-9a-f]{64}", checksum)):
            raise ValueError("Invalid column page sequence")
        seen.add(checksum)
        raw = gzip.decompress((RAW / "pages" / (checksum + ".gz")).read_bytes())
        if digest(raw) != checksum:
            raise ValueError("Column page checksum mismatch")
        part = raw.decode()
        schemas = [json.loads(s) for s in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
                                                    part, re.S)]
        block, end, _ = part.partition('id="article-body"')[2].partition("</article>")
        fetched = stamp(source["retrieved_at_utc"])
        if (not end or not block or f'<link rel="canonical" href="{url}"' not in part
                or [s for s in schemas if isinstance(s, dict) and s.get("@type") == "NewsArticle"] != [item]
                or fetched < stamp(item["dateModified"])
                or any(re.findall(rf'<meta property="article:{tag}_time" content="([^"]+)"', part) != [item[key]]
                       for tag, key in (("published", "datePublished"), ("modified", "dateModified")))):
            raise ValueError("Column pages disagree on article or revision")
        body += "\n" + block
        received = max(received, fetched)
    return body, received


def remove_score_picks(text):
    """Strip closing forecast sentences without stripping previous results."""
    text = re.sub(r"(?<=[.!?]) (?:[^.!?\n]{0,40}\bwe call )?[A-Z]\w+(?: [A-Z]\w+)? \d{2,3} *[-–—] *"
                  r"[A-Z]\w+ \d{2,3}\.?$", "", text)
    # In the Toronto Q&A the author's score pick precedes the TV listing.
    text = re.sub(r"(?<=[.!?]) Raptors \d{2,3}, [A-Z]\w+ \d{2,3}\.(?=\nTV:)", "", text)
    text = re.sub(r"(?<=[.!?]) [^.!?\n]*\b(?:I expect the \w+ to win by a score of|I predict the [^\n.]+ winning by )"
                  r"[^\n]*$", "", text, flags=re.M)
    return re.sub(r"\n[A-Z]\w+ win [^\n.]+ \d{2,3}-\d{2,3}\.$", "", text)


def local_story(raw, meta, fixtures, before=None):
    """Select dated editorial text. Keep site navigation and dynamically inserted headlines out."""
    url = meta["url"]
    match = LOCAL.fullmatch(url)
    if not match or meta.get("resolved_url") != url:
        return
    site = match[1].removeprefix("www.")
    page = raw.decode()
    if f'<link rel="canonical" href="{url}"' not in page:
        return
    schemas = (json.loads(s) for s in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
                                                page, re.S))
    bulls = site == "bullsbythehorns"
    wordpress = site in ("raptorsrepublic", "213hoops", "cavaliersnation") or site in THUNDER_COLUMNS
    thunder = site == "dailythunder"
    fansided = not (wordpress or thunder or bulls)
    review = meta.get("review")
    pinned = bool(review and review.get("text_sha256") and match[2])
    if review and (wordpress or thunder) and not (pinned and site in ("raptorsrepublic", "cavaliersnation")):
        return
    reviewed_excerpt = bool(review and fansided and not match[2])
    advance = bool(review and review.get("next_day"))
    if advance and not (fansided and pinned):
        return
    if (reviewed_excerpt or advance) and not meta.get("sitemap"):
        return
    if wordpress and site != "213hoops" and not match[2]:
        return
    if bulls:
        column = bulls_column(page, url)
        if not column:
            return
        title, body, published, modified = column
        publisher = "Bulls By The Horns"
    elif wordpress or thunder:
        article = wordpress_article(page, url, schemas, site) if wordpress else thunder_article(page, url, schemas)
        if not article:
            return
        item, publisher, body = article
    else:
        news = [s for s in schemas if isinstance(s, dict) and s.get("@type") == "NewsArticle"]
        if len(news) != 1:
            return
        item = news[0]
        publisher = html.unescape(item["publisher"]["name"])
        body, end, _ = page.partition('id="article-body"')[2].partition("</article>")
        if not end or not item["author"].get("name") or item["mainEntityOfPage"]["@id"] != url:
            return
        if not review and not re.search(
                r"\b(?:preview(?:ing)?|game[ -]?day|pre[ -]?game|game outlook|keys (?:to|vs)|"
                r"(?:things|players|matchups|storylines|what) to watch|scouting report|"
                r"matchup breakdown|injury report|hosts?|faces?|takes? on|travels? to|"
                r"(?:looks?|hopes?|aims?|seeks?) (?:to|for))\b", item["headline"], re.I):
            return
    if not bulls:
        clocks = []
        for key, tag in (("datePublished", "published_time"), ("dateModified", "modified_time")):
            times = re.findall(rf'<meta property="article:{tag}" content="([^"]+)"', page)
            if len(times) != 1:
                return
            clocks.append((stamp(times[0]), stamp(item[key])))
        if any(a != b for a, b in clocks):
            # Older Toronto pages sometimes shift both fields by exactly one
            # hour. Require the sitemap to corroborate the Open Graph clocks.
            (pub, pub_schema), (edit, edit_schema) = clocks
            if (site != "raptorsrepublic" or not meta.get("sitemap")
                    or abs(pub - pub_schema) != timedelta(hours=1) or edit - edit_schema != pub - pub_schema
                    or pub.astimezone(ET).date() != pub_schema.astimezone(ET).date()
                    or sitemap_revision(meta, r"https://raptorsrepublic\.com/post-sitemap\d+\.xml") != max(pub, edit)):
                return
        published, modified = map(max, clocks)
        title = html.unescape(item["headline"]).strip()
        # Some imported columns label local wall time as UTC, even on recaps
        # with the final score. Keep the printed publication time and require
        # both interpretations of the last revision to precede cutoff.
        if match[2] and site in ("lakeshowlife", "airalamo", "spacecityscoop", "thesmokingcuban"):
            if modified < published:
                return
            zone = TIP_ZONES["P" if site == "lakeshowlife" else "C"]
            modified = max(modified, modified.replace(tzinfo=zone, fold=1).astimezone(UTC))
    if thunder:
        title = title.removesuffix(" - Daily Thunder")
    # In a reviewed Toronto Gameday headline "Highlights" can be a verb.
    # Check the printed host, visitor and both records before accepting it.
    featured = (site == "raptorsrepublic" and pinned and title.startswith("Gameday: ")
                and " Highlights Raptors @ " in title)
    screened = title.replace(" Highlights Raptors @ ", " Raptors @ ") if featured else title
    if (re.sub("[^a-z0-9]", "", publisher.lower()) != site.replace("-", "") or PICKS.search(title)
            or (match[2] and published.astimezone(ET).strftime("%Y/%m/%d") != match[2])
            or re.search(r"\b(?:draft|series|preseason|recap|postgame|playoffs?|stream|week|game thread|"
                         r"highlights|takeaways|grades|lessons)\b", screened, re.I)):
        return
    received = stamp(meta["retrieved_at_utc"])
    if "pages" in meta:
        if not (pinned and fansided and site != "hoopshabit" and meta["pages"] and modified <= received):
            return
        body, received = continued_column(page, item, meta, body)
    if site == "raptorsrepublic" and pinned and "<p>" not in body:
        # Early Q&A editions use flat divs and blockquoted answers.
        # Exclude comparison tables and the closing picks section.
        body = re.sub(r"<table\b.*?</table>", "", body.partition("<div>&#8212;</div>")[0], flags=re.S)
        body = body.replace("<blockquote>", "").replace("</blockquote>", "")
        body = body.replace("<div>", "<p>").replace("</div>", "</p>")
    body = re.sub(r"<(figure|blockquote)\b.*?</\1>", "", body, flags=re.S)
    if not fansided:
        # Scheduled posts can have a last edit before they were first made public.
        modified = max(published, modified)
        if thunder:
            # The lineup and keys to the game precede the reader poll and prior comment.
            body = re.split(r"<h[23][^>]*>\s*(?:Game poll|Poll|#?\s*COTN)\b", body, maxsplit=1, flags=re.I)[0]
            lines = [(tag, "", p) for tag, p in re.findall(r"<(h3|p|li)>(.*?)</\1>", body, re.S)]
        elif site in THUNDER_COLUMNS:
            lines = thunder_column_lines(body)
        else:
            if site == "213hoops":
                # Some editions put venue, tip time and broadcast information in one paragraph.
                body = re.sub(r"(?:<br\s*/?>\s*)+(?=(?:<strong>)?(?:When|How to (?:Tune in|Watch)):)",
                              "</p><p>", body, flags=re.I)
            lines = [("p", "", p) for p in re.findall(r"<p>(.*?)</p>", body, re.S)]
    else:
        lines = re.findall(r'<(p|h2) id="inline-text-(\d+)"[^>]*>(.*?)</\1>', body, re.S)
        if site == "hoopshabit":
            if pinned and before:
                return slate_section(lines, meta, fixtures, published, modified, title, before)
            return
        if reviewed_excerpt:
            # Stop at the last reviewed paragraph about this game, before
            # predictions, future schedules or unrelated player history.
            last = review.get("through_paragraph")
            end = [i for i, (tag, number, _) in enumerate(lines) if tag == "p" and int(number) == last]
            if type(last) is not int or len(end) != 1:
                raise ValueError("Missing or repeated final paragraph of reviewed preview")
            lines = lines[:end[0] + 1]
    paragraphs = []
    for index, (tag, number, markup) in enumerate(lines):
        line = " ".join(strip_html(markup).split())
        if bulls and (line == "Probable Starters" or (
                re.fullmatch(r"[A-Z][a-z]+(?: [A-Z][a-z]+){1,3}:?", line)
                and index + 1 < len(lines) and strip_html(lines[index + 1][2]).startswith("PG:"))):
            paragraphs.append(line)
            continue
        if thunder and re.match(r"^(?:View from the enemy|TV\b|Radio\b|Tip at|Sponsored by|\d[^@]{0,15}@)", line, re.I):
            continue
        # The old Toronto column ends with a separate betting section.
        if site == "raptorsrepublic" and re.match(
                r"^(?:(?:my|the) picks?|the lines?|averages say|vegas|blake says)\b", line, re.I):
            break
        if site == "213hoops":
            if re.match(r"^(?:213\s?Hoops|(?:Well, )?that.s it for|let us know|how to watch)", line, re.I):
                continue
            line = re.sub(r"(?<=\.) (?:Check out|Keep reading for) .{0,145}preview.{0,120}$", "", line, flags=re.I)
        if TIP_TIME.fullmatch(line):
            paragraphs.append(line)
            continue
        if tag == "h2" and (int(number) > 3 or len(line.split()) < 11):
            continue
        # Club column receipts number paragraphs after stripping all
        # contributor mentions, including ones about the rotation.
        if re.search(r"\bcontributors?\b", line, re.I):
            continue
        if (len(line.split()) < 7 or publisher.lower() in line.lower() or PROMO.search(line) or PICKS.search(line)
                or re.fullmatch(r"\s*(?:<[^>]+>\s*)*<a\s.*?</a>(?:\s*</[^>]+>)*\s*", markup, re.S)):
            continue
        paragraphs.append(line)
    if pinned and review.get("omit"):
        omit = review["omit"]
        if any(type(i) is not int or not 0 <= i < len(paragraphs) for i in omit):
            raise ValueError("Unknown paragraph in reviewed column")
        paragraphs = [line for i, line in enumerate(paragraphs) if i not in omit]
    text = "\n".join(paragraphs)
    if pinned and digest(text.encode()) != review["text_sha256"]:
        raise ValueError("Reviewed column text changed")
    text = remove_score_picks(text)
    signed_lead = bool(fansided and pinned and meta.get("sitemap") and MARKETS[site] != "NBA")
    if reviewed_excerpt or advance or signed_lead:
        # An undated link, early edition or single-club title needs the
        # corroborating entry in the publisher's quarterly sitemap.
        day = published.astimezone(ET).date()
        quarter = f"q{(day.month + 2) // 3}y{day.year}"
        source = f"https://{match[1]}.com/articles-sitemap.xml?quarter_year={quarter}"
        revision = sitemap_revision(meta, re.escape(source))
        if not revision or revision.astimezone(ET).date() != day or modified < published:
            return
        if (advance or signed_lead) and revision != clocks[1][0]:
            return
        modified = max(modified, revision)
        received = min(received, stamp(meta["sitemap"]["retrieved_at_utc"]))
    story = published_story(fixtures, received, published, modified, publisher, url, url, title, text,
                            review, market=MARKETS[site], before=before, signed_lead=signed_lead)
    if not story:
        return
    if featured:
        game = story[0]
        if not before or "home_score" not in game or game["away_abbr"] != "TOR":
            return
        clubs = []
        for side in SIDES:
            wins, losses = before[game["game_id"], side]
            clubs.append(f"{wins}-{losses} {game[side + '_team'].split()[-1]}")
        if f"{clubs[1]} hosting the {clubs[0]} at " not in review["passage"]:
            return
    if pinned and site == "cavaliersnation" and not both_previous_results(story, before, fixtures):
        return
    if pinned and len(re.findall(r"\(\d{1,2}[-–]\d{1,2}\)", title)) == 2:
        if not before or not fixture_records(story[0], title, before):
            return
    if bulls and (number := re.search(r"\bGame (?:Preview )?#(\d+)", title)):
        side = "home" if story[0]["home_abbr"] == "CHI" else "away"
        record = (before or {}).get((story[0]["game_id"], side))
        if not record or int(number[1]) != sum(record) + 1:
            return
    if fansided and (not match[2] or "injury report" in title.lower()):
        # Recent FanSided links omit the game date. Look for the actual date
        # of this fixture, or verify the printed tip and both records.
        game = story[0]
        lead = text[:520]
        tip = re.search(r"\bat (\d{1,2}(?::\d\d)? p\.m\. E[DS]?T)\b", lead)
        names = {side: re.escape(game[side + "_team"]) for side in SIDES}
        if tip or any(re.search(rf"\b\d{{1,2}}-\d{{1,2}} {name}\b", lead) for name in names.values()):
            if not tip or not printed_tip_matches(game, "When: " + tip[1]):
                return
            for side, name in names.items():
                record = (before or {}).get((game["game_id"], side))
                if not record or not re.search(rf"\b{record[0]}-{record[1]} {name}\b", lead):
                    return
        elif reviewed_excerpt:
            if not (fixture_sentence(game, MARKETS[site], review["passage"], same_day=True)
                    or re.search(rf"\b{day:%A}, (?:{day:%B}|{day:%b}\.?) {day.day}\b", lead)):
                return
        elif advance:
            # Advance injury lists include a separate date and time line.
            day = date.fromisoformat(game["game_date_et"])
            times = re.findall(rf"\bDate/Time: {day:%A}, (?:{day:%B}|{day:%b}\.?) {day.day} @ "
                               r"(\d{1,2}(?::\d\d)? [AP]M [PMCE][DS]?T)\b", text, re.I)
            if len(times) != 1 or not printed_tip_matches(game, "When: " + times[0]):
                return
        elif not explicit_fixture_date(game, title, lead):
            return
    labeled = re.search(r"\bpreview\b", title, re.I)
    signals = len(SCOUTING.findall(text))
    if (site not in THUNDER_COLUMNS or labeled) and signals >= 4:
        return story
    if pinned and signals:
        # In reviewed columns also count distinct personnel and schedule
        # details. Repeating the same term does not increase the count.
        details = re.findall(r"\b(?:injury|injuries|injured|bench|frontcourt|backcourt|guards?|centers?|forwards?|"
                             r"rookies?|starting|questionable|sidelined|doubtful|minutes|ankle|knee|wing|"
                             r"back-to-back|standings|road trip|homestand|match-ups?|seed|coach|"
                             r"healthy|pace|rest|defending|quarter|losing|winning|\d{1,2}-\d{1,2})\b", text.lower())
        if signals + len(set(details)) >= 4:
            return story
    if site != "heartland-sports":
        return
    game, _ = story
    if not labeled:
        # Some editions use just the regular-season game number and opponent.
        number = re.match(r"^(?:OKC|Oklahoma City) Thunder \| Game #(\d+): ", title)
        side = "home" if game["home_abbr"] == "OKC" else "away"
        record = (before or {}).get((game["game_id"], side))
        if not number or not record or int(number[1]) != sum(record) + 1:
            return
    # Two complete projected lineups are substantial scouting evidence even
    # when the players' names account for most of the words in the column.
    teams = re.findall(r"^Projected Starters (.+?) PG: .+ SG: .+ SF: .+ PF: .+ C: .+$", text, re.M)
    if len(teams) == 2 and team_mentions(game, " ".join(teams)) == 2 and printed_tip_matches(game, text):
        return story


def sitemap_revision(meta, pattern):
    """Read a single revision timestamp from the exact archived publisher listing."""
    source = meta["sitemap"]
    if (not re.fullmatch(pattern, source["url"])
            or source["resolved_url"] != source["url"] or not re.fullmatch("[0-9a-f]{64}", source["sha256"])):
        raise ValueError("Invalid preview sitemap")
    xml = gzip.decompress((RAW / "sitemaps" / (source["sha256"] + ".gz")).read_bytes())
    if digest(xml) != source["sha256"]:
        raise ValueError("Corrupt preview sitemap")
    listing = re.sub(r"<!\[CDATA\[([^<\]]+)\]\]>", r"\1", xml.decode())
    dates = re.findall(rf"<loc>{re.escape(meta['url'])}</loc>\s*"
                       r"(?:<image:image>\s*<image:loc>[^<]+</image:loc>\s*</image:image>\s*)*"
                       r"<lastmod>([^<]+)</lastmod>", listing)
    if len(dates) == 1 and stamp(dates[0]) <= stamp(source["retrieved_at_utc"]):
        return stamp(dates[0])


def wordpress_revision(raw, meta, site):
    """Require agreement between the archived sitemap, canonical page and article metadata."""
    url = meta["url"]
    page = raw.decode()
    if (not url.startswith(site) or meta["resolved_url"] != url
            or f'<link rel="canonical" href="{url}"' not in page):
        return
    index = r"sitemap-posttype-post\.20\d{2}\.xml" if site == HEAT else r"post-sitemap\d*\.xml"
    modified = sitemap_revision(meta, re.escape(site) + index)
    if not modified:
        return
    schemas = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    graph = {node["@id"]: node for schema in schemas
             for node in json.loads(schema).get("@graph", []) if "@id" in node}
    rich = site in (LAST_WORD, BROOKLYN)
    item = graph.get(url + ("#richSnippet" if rich else "#article"))
    web = graph.get(url + ("#webpage" if rich else ""))
    article_type = {HEAT: "Article", GMS: "Article", OREGON: "Article", BROOKLYN: "BlogPosting"}.get(site, "NewsArticle")
    if (not item or not web or item["@type"] != article_type or web["@type"] != "WebPage"
            or item["mainEntityOfPage"]["@id"] != web["@id"] or web["url"] != url):
        return
    if site == OREGON:
        # This theme identifies the publication through the parent WebSite.
        website = graph.get(site + "#website", {})
        author = item.get("author", {})
        person = graph.get(author.get("@id"), {})
        if (web.get("isPartOf", {}).get("@id") != site + "#website" or website.get("@type") != "WebSite"
                or website.get("name") != "Oregon Sports News" or website.get("url") != site
                or person.get("@type") != "Person" or not person.get("name") or person["name"] != author.get("name")
                or not person.get("url", "").startswith(site + "author/")
                or f'href="{person["url"]}">{person["name"]}</a>' not in page):
            return
    elif item["publisher"]["@id"] != site + "#organization":
        return
    published = stamp(item["datePublished"])
    if site == HEAT and not meta["sitemap"]["url"].endswith(f".{published.astimezone(ET).year}.xml"):
        return
    received = min(stamp(m["retrieved_at_utc"]) for m in (meta["sitemap"], meta))
    if (not published <= modified <= received
            or any(stamp(n["datePublished"]) != published
                   or stamp(n.get("dateModified", n["datePublished"])) != modified for n in (item, web))):
        return
    for key, value in (("published_time", published), ("modified_time", modified)):
        times = re.findall(rf'<meta property="article:{key}" content="([^"]+)"', page)
        if key == "modified_time" and not times and modified == published:
            continue
        if [stamp(t) for t in times] != [value]:
            return
    return page, item, published, modified, received


def regional_game(fixtures, before, title, listing, tip, published, available, team=None):
    """Both records and the tip distinguish the next game from a rematch or recap."""
    games = [g for cutoff, g in fixtures.get(published.date(), ())
             if "home_score" in g and available <= cutoff <= published + timedelta(hours=40)
             and (not team or team in (g["away_abbr"], g["home_abbr"])) and team_mentions(g, title) == 2
             and fixture_records(g, listing, before) and printed_tip_matches(g, tip)]
    if len(games) == 1:
        return games[0]


def preview_entry(game, publisher, url, title, text, published, available):
    return game, dict(publisher=publisher, evidence="publisher_revision", available_utc=available,
                      published_utc=published, url=url, article_id=url, title=title, text=text)


def blogger_post(raw, meta, site, blog_id):
    """Verify the individual entry, including the server's last modification time."""
    entry = json.loads(raw)["entry"]
    post = entry["id"]["$t"].removeprefix(f"tag:blogger.com,1999:blog-{blog_id}.post-")
    title = entry["title"]["$t"]
    published, modified = (stamp(entry[k]["$t"]) for k in ("published", "updated"))
    links = [link["href"] for link in entry["link"] if link["rel"] == "alternate"]
    if (not post.isdigit() or meta["url"] != site + f"feeds/posts/default/{post}?alt=json"
            or meta["url"] != meta["resolved_url"] or len(links) != 1 or not links[0].startswith(site)
            or not entry["author"][0]["name"]["$t"] or not published <= modified <= stamp(meta["retrieved_at_utc"])
            or modified.strftime("%a, %d %b %Y %H:%M:%S GMT") != meta["last_modified"]):
        return
    return links[0], title, entry["content"]["$t"], published, modified


def gotham_story(raw, meta, fixtures, before):
    """The Knicks and Nets columns print a signature, full date and visiting team first."""
    post = blogger_post(raw, meta, GOTHAM, "4060809367948636866")
    if not post:
        return
    url, title, body, published, modified = post
    day = published.astimezone(ET).date()
    if (not url.startswith(GOTHAM + f"{day:%Y/%m}/w2w4-") or not title.startswith("W2W4:")
            or not title_date_matches(title, day.isoformat())):
        return
    # Photos and credits live in tables. Office formatting splits ordinals and city names.
    body = re.sub(r"<(table|script|style|figure|iframe)\b.*?</\1>", " ", body, flags=re.S | re.I)
    body = re.sub(r"</?(?:st1:\w+|sup|span)\b[^>]*>", "", body)
    lines = [s for part in re.split(r"<br\s*/?>|</div>|</p>", body, flags=re.I)
             if (s := " ".join(strip_html(part).split()))]
    if (len(lines) < 5 or not re.fullmatch(r"(?:(?:Written )?By )?(?:Kenneth Teape \( *@teapester725 *\)"
                                          r"|Nick Ziegler \( *@Ziggy26x *\))", lines[0])
            or not re.fullmatch(rf"(?:{day:%A}, )?{day:%B} {day.day}(?: ?(?:st|nd|rd|th))?, {day.year}", lines[1])):
        return
    listing = next((s for s in lines[2:4] if " vs" in s), "")
    clubs = re.split(r" vs\.? ", listing)
    if len(clubs) != 2:
        return
    text = "\n".join(s for s in lines[1:] if not PROMO.search(s) and not PICKS.search(s))
    games = [g for cutoff, g in fixtures.get(published.date(), ())
             if "home_score" in g and modified <= cutoff and g["game_date_et"] == day.isoformat()
             and {g["home_abbr"], g["away_abbr"]} & {"BKN", "NYK"} and team_mentions(g, title) == 2
             and mentions_opponent(g, g["home_abbr"], clubs[0]) and mentions_opponent(g, g["away_abbr"], clubs[1])]
    if len(games) != 1 or not FORWARD.search(text[:1100]) or len(SCOUTING.findall(text)) < 4:
        return
    game = games[0]
    if any(re.search(r"\(\d{1,2}-\d{1,2}\)", name) for name in clubs) and not fixture_records(game, listing, before):
        return
    return preview_entry(game, "Gotham City Sports News", url, title, text, published, modified)


def dallas_lineups(raw, meta, fixtures, before):
    """Keep the signed lineup post, without the surrounding news or odds."""
    post = blogger_post(raw, meta, MAVS_BLOG, "2714957488288259130")
    if not post:
        return
    url, title, body, published, modified = post
    number = re.search(r"\bGame (\d+) Preview$", title)
    if not number:
        return
    lines = [s for part in re.split(r"<br\s*/?>", body) if (s := " ".join(strip_html(part).split()))]
    if len(lines) < 18 or "Projected Starters" not in lines or "Team Leaders" not in lines:
        return
    time_match = re.search(r"\b(\d{1,2}:\d\d)(?: (C[DS]?T))? at ", lines[1])
    if not time_match:
        return
    tip = f"When: {time_match[1]} PM {time_match[2] or 'CT'}"
    game = regional_game(fixtures, before, title, lines[0], tip, published, modified, "DAL")
    if not game:
        return
    day = date.fromisoformat(game["game_date_et"])
    side = "home" if game["home_abbr"] == "DAL" else "away"
    if (int(number[1]) != sum(before[game["game_id"], side]) + 1
            or not re.match(rf"(?:{day:%a}\w*\.+ )?{day:%b}\w*\.?\s*{day.day},", lines[1])
            or (side == "home" and " at " in lines[0])):
        return
    starters = lines[lines.index("Projected Starters"):lines.index("Team Leaders")]
    notes = next((lines[i:] for i, s in enumerate(lines) if s in ("Notes", "Of Note")), [])
    if (len(starters) != 13 or starters[1] != "Mavs" or not mentions_opponent(game, "DAL", starters[7])
            or len(" ".join(notes).split()) < 50):
        return
    for start in (2, 8):
        for i, position in enumerate(("PG", "SG", "SF", "PF", "C")):
            if not re.fullmatch(position + r": ?\S+ .+", starters[start + i]):
                return
    text = "\n".join(lines[:2] + starters + notes)
    if not PICKS.search(text) and not PROMO.search(text):
        return preview_entry(game, "Mavs Madness", url, title, text, published, modified)


def denver_story(raw, meta, fixtures, before):
    """Imported Denver Stiffs pages also carry the original editor's revision clock."""
    revision = wordpress_revision(raw, meta, DENVER)
    if not revision:
        return
    page, item, published, modified, received = revision
    title = html.unescape(item["headline"])
    sections = item.get("articleSection")
    labeled = "Game Previews" in sections if sections else meta["url"].startswith(DENVER + "preview-")
    if (not labeled or not item.get("author", {}).get("name")
            or not re.search(r"\bpreview\b", title, re.I)):
        return
    body = page.partition('class="post-content">')[2].partition("<aside")[0]
    edits = re.findall(r'<!--\s*ImportComments=(\{[^\n]+\})\s*-->', body)
    if len(edits) != 1:
        return
    history = json.loads(edits[0])
    updated = stamp(history["updatedAt"])
    if not stamp(history["createdAt"]) == published <= updated <= received:
        return
    available = max(modified, updated)
    body = re.sub(r"<(blockquote|iframe|script)\b.*?</\1>", "", body.partition("<!--")[0], flags=re.S)
    lines = []
    for p in re.findall(r"<p(?: [^>]*)?>(.*?)</p>", body, re.S):
        line = " ".join(strip_html(p).split())
        if line.startswith("Prediction:"):
            break
        if line.lower().startswith(("how to watch", "how to listen", "tv:", "radio:",
                                    "this content is no longer", "this page may be missing")):
            continue
        if line and not PICKS.search(line):
            lines.append(line)
    who = [line for line in lines if line.startswith("Who:")]
    text = "\n".join(lines)
    if (len(who) != 1 or not any(line.startswith("Where:") for line in lines)
            or len(SCOUTING.findall(text)) < 2):
        return
    game = regional_game(fixtures, before, title, who[0], text, published, available, "DEN")
    if game:
        return preview_entry(game, "Denver Stiffs", meta["url"], title, text, published, available)


def heat_story(raw, meta, fixtures, before):
    """Recover Heat Nation's signed previews with a matching annual sitemap entry."""
    revision = wordpress_revision(raw, meta, HEAT)
    if not revision:
        return
    page, item, published, modified, _ = revision
    title = html.unescape(item["headline"])
    if (not meta["url"].startswith(HEAT + "game-news/") or "Game News" not in item["articleSection"]
            or not item.get("author", {}).get("name") or not re.search(r"\bpreview\b", title, re.I)
            or PICKS.search(title)):
        return
    body, end, _ = page.partition('<div class="entry-content rbct clearfix">')[2].partition(
        '<div class="e-shared-sec entry-sec">')
    if not end:
        return
    lines, tips = [], []
    for p in re.findall(r'<p(?: class="p\d+")?>(.*?)</p>', body, re.S):
        line = " ".join(strip_html(p).partition("[xyz-ihs ")[0].split())
        clock = re.search(r"\b(\d{1,2}(?::\d\d)?)\s*(?:pm\s*)?(EST|E/T|ET)\b", line, re.I)
        if clock:
            tips.append(f"When: {clock[1]} pm {clock[2].replace('/', '')}")
            # The broadcast listing can be a separate sentence in the opening paragraph.
            line = " ".join(part for part in re.split(r"(?<=\.)\s+", line)
                            if not re.search(r"\b(?:broadcast|televised|Sun Sports)\b", part, re.I))
        if len(line.split()) >= 7 and not PICKS.search(line) and not PROMO.search(line):
            lines.append(line)
    text = "\n".join(lines)
    if len(tips) != 1 or not lines or not FORWARD.search(lines[0]) or len(SCOUTING.findall(text)) < 4:
        return
    game = regional_game(fixtures, before, title, lines[0], tips[0], published, modified, "MIA")
    if game:
        return preview_entry(game, "Heat Nation", meta["url"], title, text, published, modified)


def analysis_paragraphs(markup):
    return [" ".join(strip_html(p).split()) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", markup, re.S | re.I)]


def oregon_story(raw, meta, fixtures, before):
    """Keep only the named Portland matchup in a signed weekly column."""
    review = meta.get("review")
    if not review or review.get("omit") or not meta.get("sitemap"):
        return
    edition = wordpress_revision(raw, meta, OREGON)
    if not edition:
        return
    page, item, published, modified, _ = edition
    title = html.unescape(item["headline"])
    if (not title.startswith(("Portland Trail Blazers Week Preview", "Portland Trail Blazers Weekly Preview"))
            or item.get("articleSection") != ["Portland Trail Blazers"]
            or f'<h1 class="entry-title">{item["headline"]}</h1>' not in page):
        return
    bodies = re.findall(r'<div class="entry-content clearfix">(.*?)</article>', page, re.S)
    if len(bodies) != 1:
        return
    lines = analysis_paragraphs(bodies[0])
    for cutoff, game in fixtures.get(published.date(), ()):
        if (review["game_id"] != game["game_id"] or modified > cutoff
                or "POR" not in (game["away_abbr"], game["home_abbr"])):
            continue
        tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
        marker = "@ the " + game["home_team"] if game["away_abbr"] == "POR" else "vs. the " + game["away_team"]
        heading = f"{tip:%A, %b}. {tip.day}: {marker}"
        start = [i for i, line in enumerate(lines) if line.startswith(heading + ", ")]
        if len(start) != 1 or not 0 <= (tip.date() - published.astimezone(ET).date()).days <= 3:
            return
        # Strip listings, the author's pick and all subsequent games.
        section = [heading]
        for line in lines[start[0] + 1:]:
            if line.startswith("Prediction:"):
                break
            if not line or re.match(r"^\w+day, ", line):
                return
            section.append(line)
        else:
            return
        if (len(section) < 4 or len(section) != review["paragraphs"] or not section[1].startswith("The Skinny:")
                or not section[-1].startswith("Matchup to Watch:")):
            return
        text = reviewed_paragraphs(section, review, title)
        if (text and team_mentions(game, title + "\n" + text) == 2
                and len(text.split()) >= 160 and len(SCOUTING.findall(text)) >= 4):
            return preview_entry(game, "Oregon Sports News", meta["url"], title, text, published, modified)


def rockets_story(raw, meta, fixtures, before):
    """Rockets Fuel prints the full matchup, both records and the Central tip in its uniform listing."""
    url, page = meta["url"], raw.decode()
    if (meta["resolved_url"] != url or f'<link rel="canonical" href="{url}"' not in page
            or not re.fullmatch(re.escape(ROCKETS_FUEL) + r"rockets-vs-[a-z0-9-]+-pre-game-[0-9-]+/", url)):
        return
    modified = sitemap_revision(meta, re.escape(ROCKETS_FUEL) + r"sitemap-\d+\.xml")
    times = re.findall(r'<meta property="article:(published|modified)_time" content="([^"]+)"', page)
    if not modified or len(times) != 2 or set(dict(times)) != {"published", "modified"}:
        return
    published = stamp(dict(times)["published"])
    if stamp(dict(times)["modified"]) != modified or not published <= modified <= stamp(meta["retrieved_at_utc"]):
        return
    articles = re.findall(r'<article id="post-(\d+)" class="post-\1 post type-post status-publish [^"]*">(.*?)</article>',
                          page, re.S)
    if len(articles) != 1:
        return
    _, article = articles[0]
    dates = re.findall(r'<time class="entry-date published[^"]*" datetime="([^"]+)"', article)
    titles = re.findall(r'<h1 class="entry-title">([^<]+)</h1>', article)
    if (len(titles) != 1 or [stamp(t) for t in dates] != [published]
            or '<a class="url fn n" href="https://rocketsfuel.com/author/' not in article):
        return
    title = html.unescape(titles[0])
    body = article.partition('<div class="entry-content">')[2].partition("</div>")[0]
    lines = [p for p in analysis_paragraphs(body) if p]
    if lines.count("Jersey Colors:") != 1:
        return
    start = lines.index("Jersey Colors:")
    if start < 3 or len(lines) - start not in (4, 5) or not lines[-1].startswith("TV: "):
        return
    listing = "\n".join(lines[start + 1:start + 3])
    tip = re.match(r"(?:TV|Tip(?:-Off)?): (\d{1,2}(?::\d\d)? [AP]M CT)\b", lines[start + 3], re.I)
    if not tip or not re.fullmatch(r".+: [\w .'-]+, [\w .'-]+", lines[start - 1]):
        return
    game = regional_game(fixtures, before, title, listing, "When: " + tip[1], published, modified, "HOU")
    if not game:
        return
    day = date.fromisoformat(game["game_date_et"])
    fixture = f"{day.month}/{day.day}/{day:%y}"
    teams = [s.split(" (", 1)[0].rstrip(":").replace("Los Angeles Clippers", "LA Clippers")
             for s in lines[start + 1:start + 3]]
    if (teams != [game["away_team"], game["home_team"]] or not title.endswith(" Pre-Game " + fixture)
            or not url.endswith(fixture.replace("/", "-") + "/")):
        return
    # The arena, uniform colors and broadcast listing serve only as fixture evidence.
    text = "\n".join(lines[:start - 1])
    if team_mentions(game, text[:1200]) == 2 and FORWARD.search(text) and not PICKS.search(text) and not PROMO.search(text):
        return preview_entry(game, "Rockets Fuel", url, title, text, published, modified)


def strickland_story(raw, meta, fixtures, before):
    """Match the signed Game Day article to its structured copy and a dated, venue-specific title."""
    url, page = meta["url"], raw.decode()
    if (meta["resolved_url"] != url or f'<link rel="canonical" href="{url}"' not in page
            or not re.fullmatch(re.escape(STRICKLAND) + r"game-day-[a-z0-9-]+", url)):
        return
    schemas = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    stories = [item for item in map(json.loads, schemas) if isinstance(item, dict) and item.get("@type") == "Article"]
    if len(stories) != 1:
        return
    item = stories[0]
    if (item.get("url") != url or not str(item.get("publisher", {}).get("name", "")).startswith("The Strickland:")
            or not item.get("author")):
        return
    for key in ("author", "headline", "datePublished", "dateModified"):
        values = re.findall(rf'<meta itemprop="{key}" content="([^"]+)"', page)
        if [html.unescape(v) for v in values] != [item.get(key)]:
            return
    articles = re.findall(r'<article\s+id="article-[a-f0-9]+"[^>]*>(.*?)</article>', page, re.S)
    if len(articles) != 1:
        return
    article = articles[0]
    title = item["headline"]
    if ('>Game Previews</a>' not in article or f'>{html.escape(title, quote=False)}</h1>' not in article
            or f'class="blog-author-name">{item["author"]}</a>' not in article):
        return
    blocks = re.findall(r'<div class="sqs-html-content"[^>]*>(.*?)</div>', article, re.S)
    # Preserve the reviewed basketball paragraphs, excluding prediction,
    # comment and music sections that sometimes share the same text block.
    lines = [p for block in blocks for p in analysis_paragraphs(block) if p]
    review = meta.get("review")
    text = reviewed_paragraphs(lines, review, title) if review else None
    if not text or re.search(r"\bKnicks by [-+]?\d", text, re.I):
        return
    story = published_story(fixtures, stamp(meta["retrieved_at_utc"]), stamp(item["datePublished"]),
                            stamp(item["dateModified"]), "The Strickland", url, url, title, text,
                            market="NYK", before=before)
    if not story:
        return
    game, row = story
    day = date.fromisoformat(game["game_date_et"])
    home = game["home_abbr"] == "NYK"
    opponent = game["away_team" if home else "home_team"].split()[-1]
    labels = ([f"Knicks vs. {opponent}", f"{opponent} @ Knicks"] if home else [f"Knicks @ {opponent}"])
    fixture = f"{day.month}/{day.day}/{day:%y}"
    printed = title.replace(", ", ",").replace("Sixers", "76ers")
    if (review["game_id"] == game["game_id"] and url.endswith("-" + fixture.replace("/", "-"))
            and any(printed == f"Game Day: {match},{fixture}" for match in labels)):
        return game, row


def reviewed_paragraphs(lines, review, title, *, wire=False):
    """Replay a one-based selection, including any internal omissions."""
    count, omit = review["paragraphs"], review.get("omit", [])
    if (type(count) is not int or not 1 <= count <= len(lines) or not isinstance(omit, list)
            or any(type(i) is not int or not 1 <= i < count for i in omit) or omit != sorted(set(omit))):
        return
    text = "\n".join(line for i, line in enumerate(lines[:count], 1) if i not in omit)
    check = wire_screen_text(text) if wire else text
    if (digest(text.encode()) == review["text_sha256"] and not PICKS.search(title + "\n" + check)
            and not PROMO.search(text) and not re.search(r"\bSpread:", text, re.I)):
        return text


def chronicle_story(raw, meta, fixtures, before):
    """Verify the free Houston and Bay Area scouting columns and their game boxes."""
    url, review = meta["url"], meta.get("review")
    houston = url.startswith(CHRON)
    publisher = "Chron" if houston else "SFGATE"
    section = "Sports/Rockets" if houston else "Sports/Golden State Warriors"
    sitemap = r"https://www\.chron\.com/sitemap/web-20\d\d-\d\d\.xml" if houston else (
        r"https://www\.sfgate\.com/sitemap/\d+-\d+\.xml")
    page = raw.decode()
    if (not review or meta["resolved_url"] not in (url, url.lower()) or f'<link rel="canonical" href="{url}"' not in page
            or not re.search(r"-\d+\.php$", url)):
        return
    entries = [json.loads(s) for s in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
                                                page, re.S)]
    stories = [v for v in entries if isinstance(v, dict) and v.get("@type") == "NewsArticle"]
    if len(stories) != 1:
        return
    item = stories[0]
    author = item["author"]
    if isinstance(author, list) and len(author) == 1:
        author = author[0]
    if (item["publisher"]["name"] != publisher or item["articleSection"] != section
            or item["url"] != url or item["mainEntityOfPage"] != url or item["isAccessibleForFree"] is not True
            or not isinstance(author, dict) or author.get("@type") != "Person" or not author.get("name")):
        return
    title = html.unescape(item["headline"])
    published, modified = stamp(item["datePublished"]), stamp(item["dateModified"])
    if not published <= modified <= stamp(meta["retrieved_at_utc"]) or sitemap_revision(meta, sitemap) != modified:
        return
    for key, t in (("published_time", published), ("modified_time", modified)):
        dates = re.findall(rf'property="article:{key}" content="([^"]+)"', page)
        if len(dates) != 1 or stamp(dates[0]) != t:
            return
    page = page.partition("<article ")[2].partition("</article>")[0]
    # Galleries can include the final score. Keep visible paragraphs only
    # when they occur in order in the publisher's own article body.
    story = "".join(html.unescape(item["articleBody"]).split())
    lines = []
    for _, paragraph in re.findall(r"<(p|li)\b[^>]*>(.*?)</\1>", page, re.S):
        line = " ".join(html.unescape(strip_html(paragraph)).split())
        if len(line) < 4:
            continue
        _, found, rest = story.partition("".join(line.split()))
        if found:
            lines.append(line)
            story = rest
    text = reviewed_paragraphs(lines, review, title)
    if not text or re.search(r"(?i)newsletter|betting line|TV/radio|on air:|staff writer|@sfchronicle|podcast", text):
        return
    # The papers print Central and Pacific time respectively, including away games.
    team, zone = ("HOU", "C") if houston else ("GSW", "P")
    clocks = re.findall(r"(?m)^(?:When/where|When|Time) *: (\d\d?(?::\d\d)? p\.m\.)(?: (\w+))?", text)
    if len(clocks) != 1:
        return
    clock, weekday = clocks[0]
    if houston:
        if not re.fullmatch(r"(?:Scouting report|Preview): Rockets (?:at|vs\.) .+", title):
            return
        listing = title
    else:
        box = re.findall(r"^(?:Who|Records): (.+)$", text, re.M)
        if len(box) != 1:
            return
        listing = box[0]
    found = [g for cutoff, g in fixtures.get(published.date(), ())
             if g["game_id"] == review["game_id"] and "home_score" in g
             and team in (g["home_abbr"], g["away_abbr"]) and modified <= cutoff <= published + timedelta(hours=40)
             and team_mentions(g, listing) == 2 and team_mentions(g, text) == 2]
    if len(found) != 1:
        return
    game = found[0]
    tip = stamp(game["scheduled_start_utc"]).astimezone(TIP_ZONES[zone])
    if weekday and weekday not in (tip.strftime("%A"), zone + "T"):
        return
    if not printed_tip_matches(game, f"When: {clock} {zone}T"):
        return
    if houston:
        if ("Toyota Center" in text[:180]) != (game["home_abbr"] == "HOU"):
            return
        records = re.findall(r"(?m)^So far *: (.+)$", text)
        if records and (len(records) != 1 or not fixture_records(
                game, re.sub(r"(\d{1,2}-\d{1,2})", r"(\1)", records[0]), before)):
            return
    elif not fixture_records(game, listing, before):
        return
    return preview_entry(game, publisher, url, title, text, published, modified)


def brooklyn_story(raw, meta, fixtures, before):
    """Use The Brooklyn Game's signed matchup analysis without embedded tables or contests."""
    url, review = meta["url"], meta.get("review")
    revision = wordpress_revision(raw, meta, BROOKLYN)
    if not revision or not review or review.get("next_day") or "game-streak" in url:
        return
    page, item, published, modified, received = revision
    author = item["author"]
    title = html.unescape(item["headline"]).removesuffix(" – The Brooklyn Game")
    # The search title can differ from the displayed headline. Check the
    # latter against the separately signed Parse.ly edition of this post.
    editions = re.findall(r'<script[^>]*class="wp-parsely-metadata"[^>]*>(.*?)</script>', page, re.S)
    if len(editions) != 1:
        return
    edition = json.loads(editions[0])
    headings = re.findall(r'<h1 class="article-title">(.*?)</h1>', page, re.S)
    if (not author["name"] or not author["@id"].startswith(BROOKLYN + "author/")
            or f'href="{author["@id"]}" title="Posts by {author["name"]}"' not in page
            or edition["@type"] != "NewsArticle" or edition["url"].replace("http://", "https://", 1) != url
            or edition["creator"] != [author["name"]] or "Nets" not in item["articleSection"]
            or stamp(edition["datePublished"]) != published or stamp(edition["dateModified"]) != modified
            or [html.unescape(h) for h in headings] != [html.unescape(edition["headline"])]):
        return
    body, end, _ = page.partition('<div class="article-content">')[2].partition('</div><!-- .article-content -->')
    if not end:
        return
    body = re.sub(r"<(table|figure|script|blockquote)\b.*?</\1>", "", body, flags=re.I | re.S)
    body = re.sub(r"\[youtube https?://[^\]]+\]", "", body)
    lines = [line for line in analysis_paragraphs(body) if line]
    if author["name"] == "The Brooklyn Game":
        if not lines or not re.fullmatch(r"BY [A-Z.'-]+(?: [A-Z.'-]+)+", lines[0]):
            return
        lines = lines[1:]
    text = reviewed_paragraphs(lines, review, title)
    if text:
        return published_story(fixtures, received, published, modified, "The Brooklyn Game", url, url,
                               title, text, review, market="BKN", before=before)


def on_si_story(raw, meta, fixtures, before):
    """Replay the signed preview from the club's On SI quarterly sitemap."""
    url, page, review = meta["url"], raw.decode(), meta.get("review")
    path = re.fullmatch(re.escape(ON_SI) + r"([a-z0-9]+)/onsi/(?:[\w-]+/)?[\w-]+", url)
    if (not path or not review or meta["resolved_url"] != url
            or f'<link rel="canonical" href="{url}"' not in page):
        return
    slugs = SLUGS | {"CHA": "hornets"}
    team = next((t for t, slug in slugs.items() if slug == path[1]), None)
    site = ON_SI + path[1] + "/onsi/"
    schemas = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    # Sidebars also carry schemas for unrelated stories. Require a unique
    # canonical news article and a single visible article container.
    posts = [s for s in map(json.loads, schemas) if s.get("@type") == "NewsArticle"
             and s.get("mainEntityOfPage") == {"@type": "WebPage", "@id": url}]
    if not team or len(posts) != 1 or page.count('class="article-content"') != 1:
        return
    item = posts[0]
    author = item["author"]
    if (author["@type"] != "Person" or not author["name"].strip() or not author["url"].startswith(site + "author/")):
        return
    published, modified = stamp(item["datePublished"]), stamp(item["dateModified"])
    listed = sitemap_revision(meta, re.escape(site) + r"articles-sitemap\.xml\?quarter_year=q[1-4]y20\d\d")
    # Some sitemap entries trail both identical page clocks by one second.
    # Keep the later instant, even when that second crosses the cutoff.
    if (listed not in (modified, modified + timedelta(seconds=1))
            or f'<meta property="article:published_time" content="{item["datePublished"]}"' not in page
            or f'<meta property="article:modified_time" content="{item["dateModified"]}"' not in page):
        return
    # The markup repeats paragraphs inside comments. Keep the visible
    # headings that identify each team's injury list and omit betting lines.
    article = re.sub(r"<!--.*?-->", "", page, flags=re.S).partition('class="article-content"')[2]
    lines = []
    for _, block in re.findall(r"<(p|h[2-4])\b[^>]*>(.*?)</\1>", article.partition("</article>")[0], re.I | re.S):
        block = re.split(r"<br\s*/?>\s*(?:<strong>)?(?:Spread|Odds|Line):", block, maxsplit=1, flags=re.I)[0]
        if line := " ".join(strip_html(block).split()):
            lines.append(line)
    title = html.unescape(item["headline"])
    text = reviewed_paragraphs(lines, review, title)
    if not text:
        return
    received = min(stamp(m["retrieved_at_utc"]) for m in (meta["sitemap"], meta))
    return published_story(fixtures, received, published, listed, "On SI", url, url, title, text,
                           review, market=team, before=before)


def essentially_story(raw, meta, fixtures, before):
    """Match signed NBA coverage to the monthly sitemap and the original article text."""
    url, page, review = meta["url"], raw.decode(), meta.get("review")
    if (not review or review.get("next_day") or meta["resolved_url"] != url
            or not re.fullmatch(re.escape(ESSENTIALLY) + r"nba-[\w-]+/", url)
            or f'<link rel="canonical" href="{url}"' not in page or page.count("<article ") != 1):
        return
    schemas = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    graph = {v["@id"]: v for schema in schemas for v in json.loads(schema).get("@graph", []) if "@id" in v}
    item = graph.get(url + "#article")
    if (not item or item["@type"] != "NewsArticle" or "NBA" not in item["articleSection"]
            or item["mainEntityOfPage"]["@id"] != url or item["publisher"]["@id"] != ESSENTIALLY + "#organization"):
        return
    author = graph.get(item["author"]["@id"])
    published, modified = stamp(item["datePublished"]), stamp(item["dateModified"])
    sitemap = ESSENTIALLY + f"sitemap-pt-post-{published:%Y-%m}.xml"
    if (not author or author["@type"] != "Person" or not author["name"] or author["name"] != item["author"]["name"]
            or not author["url"].startswith(ESSENTIALLY + "author/")
            or f'<meta property="article:published_time" content="{item["datePublished"]}"' not in page
            or sitemap_revision(meta, re.escape(sitemap)) != modified):
        return
    title = " ".join(html.unescape(item["headline"]).split())
    # Ignore injected ads, polls and comments even if they are inside the article.
    original = " ".join(re.sub(r"\s*\[https?://[^\]]+\]", "", item["articleBody"]).split())
    body = page.partition("<article ")[2].partition("</article>")[0]
    lines = [s for s in analysis_paragraphs(body) if s and s in original]
    text = reviewed_paragraphs(lines, review, title)
    if not text or not re.search(r"\b(?:tonight|today)\b", text, re.I):
        return
    received = min(stamp(m["retrieved_at_utc"]) for m in (meta["sitemap"], meta))
    return published_story(fixtures, received, published, modified, "EssentiallySports", url, url, title, text,
                           review, market="NBA", before=before)


def last_word_story(raw, meta, fixtures, before):
    """Start with the reviewed matchup sentence, omitting any general league roundup."""
    evidence = wordpress_revision(raw, meta, LAST_WORD)
    review = meta.get("review")
    if not evidence or not review:
        return
    page, item, published, modified, received = evidence
    url, title, author = meta["url"], item["headline"], item["author"]
    day = published.astimezone(ET).date()
    if (not url.startswith(LAST_WORD + f"{day:%Y/%m/%d}/") or not author["name"].strip()
            or not author["@id"].startswith(LAST_WORD + "author/") or PICKS.search(title)):
        return
    body = page.partition('entry-content content-styled max-w-none">')[2].partition("</article>")[0]
    body = re.sub(r"<(blockquote|figure|script|aside)\b.*?</\1>", "", body, flags=re.S | re.I)
    lines = analysis_paragraphs(body)
    quote = review["passage"]
    if not lines or quote not in re.split(r"(?<=[.!?]) +", lines[0]):
        return
    lines[0] = quote
    text = "\n".join(s for s in lines if s and not PROMO.search(s) and not PICKS.search(s))
    clock = re.search(r"\b(noon|\d{1,2}(?::\d\d)? *[ap]\.?m\.?) ([ECMP][DS]?T)\b", quote, re.I)
    if not clock or day.strftime("%A") not in title + " " + text[:1100] or len(SCOUTING.findall(text)) < 4:
        return
    tip = "12 pm" if clock[1].lower() == "noon" else clock[1]
    story = published_story(fixtures, received, published, modified, "Last Word On Basketball", url, url,
                            title, text, review, market="NBA", before=before)
    if story and printed_tip_matches(story[0], f"When: {tip} {clock[2]}"):
        return story


def heavy_story(raw, meta, fixtures, before):
    """Verify a signed same-day availability column and its reviewed opening section."""
    url, page, review = meta["url"], raw.decode(), meta.get("review")
    path = re.fullmatch(re.escape(HEAVY) + r"([a-z-]+)/[\w-]+/", url)
    if (not path or not review or meta["resolved_url"] != url
            or f'<link rel="canonical" href="{url}"' not in page):
        return
    schemas = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    posts = [s for s in map(json.loads, schemas) if s.get("@type") == "NewsArticle"]
    if len(posts) != 1:
        return
    item = posts[0]
    author = item["author"]["name"].strip()
    if (item["url"] != url or item["mainEntityOfPage"] != url or item["publisher"]["name"] != "Heavy"
            or item["author"]["@type"] != "Person" or not author or f'<meta name="author" content="{author}"' not in page):
        return
    published = stamp(item["datePublished"])
    modified = stamp(item["dateModified"])
    listed = sitemap_revision(meta, rf"https://heavy\.com/post-{path[1]}-sitemap-\d+\.xml")
    # The team sitemap labels Eastern wall time as UTC. Require the same
    # clock on the page, then use the later, explicitly zoned article time.
    times = re.findall(r'<time [^>]*itemprop="dateModified" datetime="([^"]+)"', page)
    if (published != modified or listed != modified.astimezone(ET).replace(tzinfo=UTC)
            or [stamp(t) for t in times] != [modified]
            or f'<meta property="article:published_time" content="{item["datePublished"]}"' not in page):
        return
    lines = [html.unescape(s.strip()) for s in item["articleBody"].splitlines() if s.strip() and "http" not in s]
    count = review["paragraphs"]
    text = "\n".join(lines[:count])
    title = html.unescape(item["headline"])
    if (not 1 <= count <= len(lines) or digest(text.encode()) != review["text_sha256"]
            or lines[0] != review["passage"] or review.get("next_day") or "tonight" not in text[:1100].lower()
            or PICKS.search(title + "\n" + text) or PROMO.search(text)):
        return
    received = min(stamp(m["retrieved_at_utc"]) for m in (meta["sitemap"], meta))
    return published_story(fixtures, received, published, modified, "Heavy", url, url, title, text,
                           review, market="NBA", before=before)


def overall_records(text):
    return re.findall(r"\b(?:(?<!road )(?<!home )record of|record stands at|record to|(?:with a |at a )?mark of|"
                      r"to this game at|to this one at) (\d+-\d+)\b", text, re.I)


def commercial_excerpt(game, paragraphs, review, before):
    """Replay only reviewed, complete sentences. No market language or recommendations."""
    if not review or review["game_id"] != game["game_id"]:
        return
    lines = []
    previous = (-1, 0)
    for i, start, stop in review["passages"]:
        if not 0 <= i < len(paragraphs) or (i, start) < previous:
            return
        paragraph = paragraphs[i]
        if not 0 <= start < stop <= len(paragraph):
            return
        if start and not re.search(r'[.!?][”"]?\s+$', paragraph[:start]):
            return
        line = paragraph[start:stop]
        if (len(line.split()) < 17 or not re.search(r'[.!?][”"]?$', line) or "\ufffd" in line
                or (stop < len(paragraph) and not paragraph[stop].isspace())
                or any(pattern.search(line) for pattern in (PICKS, PROMO, MARKET))):
            return
        lines.append(line)
        previous = (i, stop)
    text = "\n".join(lines)
    if (len(lines) < 2 or len(text.split()) < 230 or team_mentions(game, text) != 2
            or not FORWARD.search(text) or digest(text.encode()) != review["text_sha256"]):
        return
    records = overall_records(text)
    expected = ["%d-%d" % before[game["game_id"], side] for side in SIDES]
    if records and not (records == expected or len(records) == 1 and records[0] in expected):
        return
    return text


def column_paragraphs(paragraphs, season):
    """Keep offsets in the original article while excluding picks and trend sections."""
    if 2017 <= season <= 2019:
        labels = {"Player Spotlight", "Useful Team Statistics", "Advanced Statistics"}
        openings = (6, 7) if season < 2019 else (6, 10)
        return [s if i in openings or (i and paragraphs[i - 1] in labels) else ""
                for i, s in enumerate(paragraphs)]
    for i, paragraph in enumerate(paragraphs[3:], 3):
        if (re.search(r"^(?:ATS Trends|Injuries to Watch|Read more articles|[^\n]{1,60}Pick:|"
                      r"Who will win|Free NBA Picks|Get \$)|\b(?:Betting Trends|Betting Predictions)\b",
                      paragraph, re.I)
                or season <= 2013 and len(paragraph.split()) < 18 and PICKS.search(paragraph)
                and "story" not in paragraph.lower() and "updated odds" not in paragraph.lower()):
            return paragraphs[:i]
    return paragraphs


def gms_preview(raw, meta, fixtures, before):
    """Isolate basketball passages in a dated Get More Sports matchup column."""
    evidence = wordpress_revision(raw, meta, GMS)
    if not evidence:
        return
    page, item, published, modified, received = evidence
    title = html.unescape(item["headline"])
    updates = re.findall(r'<time class="updated-date" datetime="([^"]+)"', page)
    if (item["author"]["name"] != "GMS Previews" or '<meta name="author" content="GMS Previews"' not in page
            or [html.unescape(s) for s in re.findall(r"<h1[^>]*>([^<]+)</h1>", page)] != [title]
            or len(updates) != 1):
        return
    # A scheduled post can show a last edit before the publication time.
    # Use the latest timestamp across the article, its listing and the visible edit.
    available = max(modified, stamp(updates[0]))
    if available > received:
        return
    body = page.partition('<div class="entry-content rbct clearfix is-highlight-shares">')[2]
    parts = re.split(r'<div class="(?:notes|entry-bottom)"', body, maxsplit=1)
    if len(parts) != 2:
        return
    markup, _ = parts
    paragraphs = analysis_paragraphs(markup)
    listings = [s for s in paragraphs[:4] if " ET on " in s]
    if len(listings) != 1:
        return
    listing, = listings
    matches = []
    for cutoff, game in fixtures.get(published.date(), ()):
        if not (available <= cutoff < published + timedelta(hours=48) and "home_score" in game
                and team_mentions(game, title) == team_mentions(game, listing) == 2):
            continue
        tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
        minutes = f":{tip.minute:02}" if tip.minute else r"(?::00)?"
        when = (rf"\b{tip.hour % 12 or 12}{minutes} {tip.strftime('%p')[0]}\.?M\.? ET on {tip:%A}, "
                + fixture_date_pattern(tip.date()) + rf"(?!, (?!{tip.year})\d{{4}})")
        if not re.search(when, listing, re.I):
            continue
        if re.search(r"\(\d+-\d+\)", listing) and not fixture_records(game, listing, before):
            continue
        matches.append(game)
    if len(matches) == 1:
        text = commercial_excerpt(matches[0], paragraphs, meta.get("review"), before)
        if text:
            game = matches[0]
            label = f'{game["away_team"]} at {game["home_team"]}'
            return preview_entry(game, "Get More Sports", meta["url"], label, text, published, available)


def docsports_article(raw, meta, fixtures, before):
    """Bind a signed column to its sitemap revision, fixture and reviewed basketball passages."""
    url = meta["url"]
    if not url.startswith(DOCS + "free-picks/nba/") or meta["resolved_url"] != url:
        return
    revision = sitemap_revision(meta, re.escape(DOCS) + r"sitemap-\d{4}\.xml")
    page = raw.decode()
    schemas = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    items = [json.loads(node) for node in schemas if '"datePublished"' in node]
    if not revision or len(items) != 1:
        return
    item = items[0]
    if (item["@type"] != "NewsArticle" or item["mainEntityOfPage"] != url
            or item["publisher"]["name"] != "Doc Sports"
            or item["author"]["@type"] != "Person" or not item["author"]["name"]
            or not all(re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\dCST", item[key])
                       for key in ("datePublished", "dateModified"))):
        return
    pub, mod = (datetime.fromisoformat(item[k][:-3]) for k in ("datePublished", "dateModified"))
    # Pages say CST year-round, while sitemap offsets observe daylight time.
    # Resolve availability to the end of the later possible minute.
    central = TIP_ZONES["C"]
    published = pub.replace(tzinfo=central).astimezone(UTC)
    available = mod.replace(tzinfo=timezone(timedelta(hours=-6))).astimezone(UTC) + timedelta(seconds=59)
    byline = f'{item["author"]["name"]} - {pub.month}/{pub.day}/{pub.year}'
    if (byline not in " ".join(strip_html(page).split()) or pub > mod
            or revision.astimezone(central).replace(tzinfo=None, second=0, microsecond=0) != mod
            or not published <= revision <= available <= stamp(meta["retrieved_at_utc"])):
        return
    paragraphs = analysis_paragraphs(page)
    title = html.unescape(item["headline"])
    matches = []
    for cutoff, g in fixtures.get(published.date(), ()):
        if ("home_score" not in g or available > cutoff or cutoff - published > timedelta(hours=55)
                or team_mentions(g, title) != 2 or not title_date_matches(title, g["game_date_et"])):
            continue
        day = date.fromisoformat(g["game_date_et"])
        pattern = rf"^(?:Date: )?{day:%A}, {day:%B} {day.day}(?:, {day.year})?(?!\d|, 20\d\d)"
        listing = next((s for s in paragraphs[:7] if re.match(pattern, s)), None)
        if not listing:
            # Early columns start with the dated byline and go directly into prose.
            lead = " ".join(paragraphs[3:7])
            if (g["season"] > 2013 or not paragraphs[2].endswith(byline) or title not in paragraphs[2]
                    or re.match(r"^\w+day, ", lead) or (day - pub.date()).days not in (0, 1)
                    or not (re.search(rf"\b{day:%A}\b", lead)
                            or day == pub.date() and re.search(r"\b(?:tonight|this evening)\b", lead, re.I))):
                continue
        elif ":" in listing.removeprefix("Date: "):
            clock = re.search(r"\b(\d{1,2}:\d\d *[AP]M)\b", listing, re.I)
            if not clock or not printed_tip_matches(g, "When: " + clock[1] + " ET"):
                continue
        tips = re.findall(r"\b(\d{1,2}(?::\d\d)? *[AP]M *[EC][DS]?T)\b", item["description"], re.I)
        if any(not printed_tip_matches(g, "When: " + t) for t in tips):
            continue
        # Check the original lead even when its lines are omitted from the extract.
        expected = ["%d-%d" % before[g["game_id"], side] for side in SIDES]
        lead = " ".join(paragraphs[3:9])
        if 2015 <= g["season"] <= 2018 and overall_records(lead)[:2] != expected:
            continue
        if g["season"] >= 2019 and not any(fixture_records(g, s, before) for s in paragraphs[3:11]):
            continue
        matches.append(g)
    if len(matches) == 1:
        game = matches[0]
        selected = column_paragraphs(paragraphs, game["season"])
        text = commercial_excerpt(game, selected, meta.get("review"), before)
        if text:
            label = f'{game["away_team"]} at {game["home_team"]}'
            return preview_entry(game, "Doc Sports", url, label, text, published, available)


def maddux_article(item, page, fixtures, before, review, published, modified):
    """Match the heading and tip inside the article to a same-day game."""
    dates = re.findall(rb'<time class="(?:entry-date published(?: updated)?|updated)" datetime="([^"]+)"', page)
    if (not dates or [stamp(d.decode()) for d in dates] != list(dict.fromkeys((published, modified)))
            or not re.search(rb'class="byline".{0,160}href="https://www\.madduxsports\.com/blog/author/[^"]+">[^<]+</a>', page)
            or 133 not in item["categories"]):
        return
    markup = item["content"]["rendered"]
    lead = re.sub(r"<(figure|aside|script|iframe|blockquote)\b.*?</\1>", "", markup, flags=re.S)
    fields = [s for part in re.split(r"<br\b[^>]*>|</(?:p|h[1-6])>", lead[:2300]) if (s := " ".join(strip_html(part).split()))]
    if len(fields) < 2:
        return
    title, listing = fields[:2]
    sides = re.split(r" (?:at|vs\.?) ", title, flags=re.I)
    listing = listing.replace("Eastern", "ET").replace("Central", "CT")
    tip = re.search(r"\b(\d{1,2}(?::\d\d)? *p\.?m\.? *[CMEP][DS]?T)\b", listing, re.I)
    day = published.astimezone(ET).date().isoformat()
    if len(sides) != 2 or not tip or PICKS.search(title) or MARKET.search(title) or not title_date_matches(listing, day):
        return
    games = [g for cutoff, g in fixtures.get(published.date(), ())
             if "home_score" in g and modified <= cutoff and g["game_date_et"] == day
             and mentions_opponent(g, g["home_abbr"], sides[0]) and mentions_opponent(g, g["away_abbr"], sides[1])
             and printed_tip_matches(g, "When: " + tip[1])]
    if len(games) == 1:
        text = commercial_excerpt(games[0], analysis_paragraphs(markup), review, before)
        if text:
            return preview_entry(games[0], "Maddux Sports", item["link"], title, text, published, modified)


def memphis_preview(page, item, review, game, published):
    """Match the local byline, official feed clocks and tip printed in Central time."""
    if not review or review["game_id"] != game["game_id"] or 22 not in item["categories"]:
        return
    markup = page.decode()
    if not re.search(r'class="author vcard"><a [^>]*href="https://www\.allheartinhoopcity\.com/author/'
                     r'[^"]+/" [^>]*rel="author">[^<]+</a>', markup):
        return
    title = html.unescape(item["title"]["rendered"])
    headings = re.findall(r'<h1 class="entry-title post-title">([^<]+)</h1>', markup)
    dates = re.findall(r'<time class="entry-date published updated" datetime="([^"]+)"', markup)
    if list(map(html.unescape, headings)) != [title] or len(dates) != 1 or stamp(dates[0]) != published:
        return
    # Keep the publisher's wording, but omit unrelated sentences, social
    # embeds and any player updates superseded in the same article.
    lines = [s for p in analysis_paragraphs(item["content"]["rendered"])
             for s in re.split(r"(?<=[a-z][a-z][.!?]) +(?=[A-Z])", p) if s]
    text = reviewed_paragraphs(lines, review, title)
    if not text or team_mentions(game, text[:1200]) != 2 or not FORWARD.search(text):
        return
    clocks = re.findall(r"\b(\d{1,2})(?::(\d\d))?\s*(p\.?m\.?|a\.?m\.?|o[’']clock)\b", text, re.I)
    tip = stamp(game["scheduled_start_utc"]).astimezone(TIP_ZONES["C"])
    if len(clocks) != 1:
        return
    hour, minute, period = clocks[0]
    if period.lower().startswith("o"):
        if "this evening" not in text.lower():
            return
        period = "pm"
    if (int(hour) == (tip.hour % 12 or 12) and int(minute or 0) == tip.minute
            and period[0].upper() == tip.strftime("%p")[0]):
        return text


def reviewed_feed_text(game, item, meta, before, modified, site):
    """Bind an archived column to the publisher's revision listing and the exact fixture."""
    url = item["link"]
    review = meta.get("reviews", {}).get(url)
    if not review or review["game_id"] != game["game_id"]:
        return
    pattern = r"post-sitemap\d*\.xml" if site in (KINGS_HERALD, CLE_SPORTS) else r"sitemap_index\.xml"
    if site == CAVS_NATION:
        pattern = rf"sitemap-posttype-post\.{game['game_date_et'][:4]}\.xml"
    if sitemap_revision(dict(meta, url=url), re.escape(site) + pattern) != modified:
        return
    title = " ".join(html.unescape(item["title"]["rendered"]).split())
    markup = item["content"]["rendered"]
    if site == CAVS_NATION:
        markup = markup.partition('<blockquote class="twitter-tweet"')[0]
    lines = analysis_paragraphs(markup)
    tip = stamp(game["scheduled_start_utc"])
    if site == CAVS_NATION:
        local = tip.astimezone(ET)
        clock = local.strftime("%-I:%M %p").lower() + " ET"
        if (lines and "Game Preview" in title and team_mentions(game, title) == 2
                and fixture_records(game, lines[0], before) and local.strftime("%A") in lines[0]
                and f"tip off shortly after {clock}" in lines[0] and not review.get("omit")):
            return reviewed_paragraphs(lines, review, title)
        return
    if site == CLE_SPORTS:
        # Keep the lineup and player analysis. Some injury footers still
        # name the preceding opponent, so stop before the whole footer.
        lines = [s for s in lines if s]
        if (not lines or "Preview" not in title or team_mentions(game, title) != 2
                or not fixture_records(game, lines[0], before)):
            return
        away, home = (game[s + "_team"].replace("LA Clippers", "Los Angeles Clippers") for s in SIDES)
        clock = tip.astimezone(ET).strftime("%-I:%M p.m.")
        starts = [j for j, line in enumerate(lines) if line.startswith(f"Game Start: {clock} TV ")]
        if len(starts) != 1 or not lines[starts[0] - 1].startswith(f"{away} at {home}"):
            return
        n = starts[0] + 1
        order = ["Cavaliers", "PG", "SG", "SF", "PF", "C",
                 (home if game["away_abbr"] == "CLE" else away).split()[-1], "PG", "SG", "SF", "PF", "C"]
        headers = [p.partition(":")[0] for p in lines[n + 1:n + 13]]
        if (len(lines) <= n + 13 or lines[n] != "Projected Starting Lineups" or headers != order
                or sum("PPG" in s for s in lines[n + 1:n + 13]) != 10
                or lines[n + 13].lower() != "players to watch for:"):
            return
        stop = [j for j, line in enumerate(lines) if line.rstrip(":") == "Injury Report"]
        if stop == [review["paragraphs"]] and stop[0] > n + 13 and all(1 < j < n for j in review.get("omit", [])):
            return reviewed_paragraphs(lines, review, title)
        return
    if site == KINGS_HERALD:
        # Sactown Royalty's archived introductions name the weekday and
        # both teams. The broadcast panel precedes the betting lines.
        if (item["_embedded"]["author"][0]["name"] != "Str Archive"
                or not title.startswith("Kings vs. ") or "Preview:" not in title
                or not lines or team_mentions(game, lines[0]) != 2
                or tip.astimezone(ET).strftime("%A") not in lines[0]):
            return
        end = [i for i, line in enumerate(lines) if line.startswith("How to Watch/Listen:")]
        if end == [review["paragraphs"]]:
            return reviewed_paragraphs(lines, review, title)
        return
    # Manila's calendar date can be a day later than the NBA schedule.
    local = tip.astimezone(ZoneInfo("Asia/Manila"))
    clock = local.strftime("%I:%M %p" if local.minute else "%I %p").lstrip("0")
    when = f"Catch this game live on {local:%A, %B} {local.day}, at {clock}, Manila time."
    if (when not in lines or not title.endswith(f"{local:%B} {local.day}, {local.year}")
            or team_mentions(game, title) != 2):
        return
    for side, label in (("home", "HOME"), ("away", "ROAD")):
        record = "%d-%d" % before[game["game_id"], side]
        header = f"{label} TEAM: {game[side + '_team']} ({record},"
        if sum(line.startswith(header) for line in lines) != 1:
            return
    return commercial_excerpt(game, lines, review, before)


def radio_wire_text(page, item, game, fixtures, before, published, modified):
    """Check the station's clocks and compare the signed story with its WordPress edition."""
    page = page.decode()
    for field, value in (("published", published), ("modified", modified)):
        if re.findall(rf'"timestamp_{field}":\s*"(\d+)"', page) != [str(int(value.timestamp()))]:
            return
    visible = re.findall(r"<article class='mainArticle'>(.*?)<div class=\"clear\">", page, re.S)
    titles = [html.unescape(s) for s in re.findall(r"<h1>([^<]+)</h1>", page)]
    clock = published.astimezone(TIP_ZONES["C"]).strftime("%b %-d, %Y | %-I:%M %p")
    if (len(visible) != 1 or titles != [html.unescape(item["title"]["rendered"])]
            or f"</svg>{clock}</span></span>" not in page
            or "<span class='sc-author'>By Syndicated Content</span>" not in page):
        return
    # WordPress converts punctuation and drops an empty paragraph before the credit.
    story = visible[0].strip()
    feed = item["content"]["rendered"].strip()
    if not story.endswith("<p>–Field Level Media</p>") or not feed.endswith("<p>--Field Level Media</p>"):
        return
    text = wire_paragraphs(story.removesuffix("<p>–Field Level Media</p>").strip())
    original = wire_paragraphs(feed.removesuffix("<p>--Field Level Media</p>").replace("<p></p>", "").strip())
    if (text.translate(str.maketrans("“”’‘–", "\"\"''-")) == original
            and team_mentions(game, text[:800]) == 2 and FORWARD.search(text[:800])
            and msn_fixture(game, "", text, before, fixtures, modified)
            and not PICKS.search(text) and not PROMO.search(text)):
        return text


def injury_update(item, page, game, meta, title, published, modified):
    """Verify a same-day lineup report against the signed story, including its status lists."""
    url = item["link"]
    review = meta.get("reviews", {}).get(url)
    if not review or review["game_id"] != game["game_id"] or team_mentions(game, title) != 2:
        return
    if url.startswith(CAVS_NATION):
        listing = re.escape(CAVS_NATION) + rf"sitemap-posttype-post\.{published.year}\.xml"
        if sitemap_revision(dict(meta, url=url), listing) != modified:
            return
    else:
        author = re.findall(r'<meta name="author" content="([^"]+)"', page)
        if len(author) != 1 or f'<span class="author">BY {author[0].upper()}</span>' not in page:
            return
    for field, expected in (("published", published), ("modified", modified)):
        clocks = re.findall(rf'<meta property="article:{field}_time" content="([^"]+)"', page)
        if field == "modified" and not clocks and published == modified:
            continue
        if len(clocks) != 1 or stamp(clocks[0]) != expected:
            return
    body = re.sub(r'<blockquote\b.*?</blockquote>', '', item["content"]["rendered"], flags=re.S)
    lines = [" ".join(strip_html(part).split()) for _, part in
             re.findall(r"<(p|li|h3)\b[^>]*>(.*?)</\1>", body, re.S)]
    lines = [line for line in lines if line]
    visible = " ".join(strip_html(page).split())
    if (lines and published.astimezone(ET).strftime("%A") in lines[0]
            and title in visible and all(line in visible for line in lines)):
        return reviewed_paragraphs(lines, review, title)


def wordpress_articles(raw, meta, fixtures, before):
    """Replay selected public WordPress posts without adjacent stories or comments."""
    feed = next(base for base in WORDPRESS_FEEDS if meta["url"].startswith(base))
    team, name = WORDPRESS_FEEDS[feed]
    site = feed.partition("wp-json/")[0]
    zone = TIP_ZONES["C" if team in ("MEM", "NOP") or site == KAT_COUNTRY else "P"]
    if site == BALLERS:
        zone = ZoneInfo("Asia/Manila")
    elif site == MADDUX:
        zone = timezone(timedelta(hours=-5))
    elif site == CLE_SPORTS:
        zone = ET
    elif site == ARIZONA_SPORTS:
        zone = ZoneInfo("America/Phoenix")
    elif site == CAVS_NATION:
        zone = UTC
    station = site in (ARIZONA_SPORTS, SACTOWN_SPORTS)
    items = json.loads(raw)
    ids = sorted({str(x["id"]) for x in items}, key=int)
    params = dict(include=",".join(ids), per_page=20, _embed="author")
    if (meta["url"] != meta["resolved_url"] or meta["url"] != feed + urlencode(params)
            or not 0 < len(ids) == len(items) <= 20):
        raise ValueError("Mismatched WordPress preview batch")
    for item in items:
        title = html.unescape(item["title"]["rendered"])
        scope = team == "GSW" and title.startswith("Inside the Scope: ")
        if (item["status"] != "publish" or item["type"] != "post" or item["content"]["protected"]
                or not item["author"] or (team and PICKS.search(title))
                or (team in ("GSW", "LAL") and not scope and not re.search(r"\bpreview\b", title, re.I))):
            continue
        # Use the API's local and GMT pairs. The old Warriors page template
        # labels UTC wall times as local time in its social metadata.
        published, modified = (stamp(item[k + "_gmt"] + "Z") for k in ("date", "modified"))
        cavs_update = site == CAVS_NATION and title.startswith("Report: ")
        local_zone = TIP_ZONES["C"] if cavs_update else zone
        if any(t.astimezone(local_zone).replace(tzinfo=None) != datetime.fromisoformat(item[k])
               for t, k in ((published, "date"), (modified, "modified"))):
            continue
        day = published.astimezone(ET).date()
        if (team == "NOP" or scope) and modified < published:
            # A scheduled post can be edited before it goes live. Require a
            # same-day edit and use the later of both corroborated clocks.
            if modified.astimezone(ET).date() != day:
                continue
            modified = published
        path = {KINGS_HERALD: "str-archive/", BALLERS: "nba-previews/"}.get(site, "")
        if team == "LAL" or site in (CAVS_NATION, KAT_COUNTRY, BOURBON):
            path_day = published.astimezone(zone).date() if site == KAT_COUNTRY else day
            path = f"{path_day:%Y/%m/%d}/"
        url = item["link"]
        suffix = f'-{item["id"]}' if site == MADDUX else ""
        if station:
            path = "nba/phoenix-suns/" if site == ARIZONA_SPORTS else "nba/"
        expected = f'{site}{path}{item["slug"]}{suffix}' + ("" if station else "/")
        if url != expected or not published <= modified <= stamp(meta["retrieved_at_utc"]):
            continue
        if team == "LAL" or site in (KINGS_HERALD, BALLERS, CLE_SPORTS):
            authors = item["_embedded"]["author"]
            if len(authors) != 1 or authors[0].get("id") != item["author"] or not authors[0].get("name"):
                continue
        else:
            # The older feed returns an author ID but no name. Recheck the
            # byline on the saved article with that exact permalink and ID.
            byline = meta["bylines"].get(str(item["id"]))
            if (not byline or byline["url"] != url or byline["resolved_url"] != url
                    or stamp(byline["retrieved_at_utc"]) < modified):
                continue
            checksum = byline["sha256"]
            if not re.fullmatch(r"[0-9a-f]{64}", checksum):
                raise ValueError("Invalid byline checksum")
            page = gzip.decompress((RAW / "bylines" / (checksum + ".gz")).read_bytes())
            if digest(page) != checksum:
                raise ValueError("Corrupt WordPress byline")
            post_id = (f'data-post-id="{item["id"]}"'.encode() if station else
                       rb"\bpostid-" + str(item["id"]).encode() + rb"\b")
            if f'<link rel="canonical" href="{url}"'.encode() not in page or not re.search(post_id, page):
                continue
            if site == MADDUX:
                yield maddux_article(item, page, fixtures, before, meta.get("reviews", {}).get(url), published, modified)
                continue
            if team == "GSW" and not re.search(
                    rb'class="cb-author cb-byline-element">[^<]*<i [^>]*></i>\s*'
                    rb'<a href="https://www\.warriorsworld\.net/author/[^"]+">[^<]+</a>', page):
                continue
            if site == CAVS_NATION:
                credit = item["yoast_head_json"]
                byline = re.search(rb'class="meta-author-url meta-author" href="https://cavaliersnation\.com/'
                                   rb'author/[\w-]+/">([^<]+)</a>', page)
                if (not byline or html.unescape(byline[1].decode()) != credit.get("author")
                        or credit["canonical"] != url or stamp(credit["article_published_time"]) != published):
                    continue
        if site == CLE_SPORTS:
            # Numbered columns can be posted the previous evening in Cleveland.
            day = published.date()
        games = [g for cutoff, g in fixtures.get(published.date(), ())
                 if modified <= cutoff and "home_score" in g and g["game_date_et"] == day.isoformat()
                 and (team in (g["away_abbr"], g["home_abbr"]) if team else team_mentions(g, title) == 2)
                 and (not team or team in ("MEM", "NOP") or mentions_opponent(g, team, title))]
        if len(games) != 1 or (site != BALLERS and not title_date_matches(title, day.isoformat())):
            continue
        game = games[0]
        if site == CLE_SPORTS:
            number = re.search(r"\(Game (\d+) of 82\)$", title)
            side = "home" if game["home_abbr"] == team else "away"
            if (number and int(number[1]) != sum(before[game["game_id"], side]) + 1
                    or not number and day != published.astimezone(ET).date()):
                continue
        if station or cavs_update:
            text = injury_update(item, page.decode(), game, meta, title, published, modified)
        elif scope or site == BOURBON:
            text = game_column(item, title, game, page.decode(), meta.get("reviews", {}).get(url), before, published)
        elif site == KAT_COUNTRY:
            text = radio_wire_text(page, item, game, fixtures, before, published, modified)
        elif site in (KINGS_HERALD, BALLERS, CLE_SPORTS, CAVS_NATION):
            text = reviewed_feed_text(game, item, meta, before, modified, site)
        elif team == "MEM":
            text = memphis_preview(page, item, meta.get("reviews", {}).get(url), game, published)
        else:
            text = pacific_text(item["content"]["rendered"], game, before)
        if text:
            yield preview_entry(game, name, url, title, text, published, modified)


def game_column(item, title, game, page, review, before, published):
    """Verify same-day New Orleans and Golden State columns against the fixture and signed page."""
    if not review or review.get("game_id") != game["game_id"]:
        return
    day = date.fromisoformat(game["game_date_et"])
    markup = item["content"]["rendered"]
    if hidden_or_altered(markup):
        return
    lines = [" ".join(s.split()) for s in strip_html(markup).splitlines() if s.strip()]
    if item["link"].startswith(BOURBON):
        authors = item.get("_embedded", {}).get("author", [])
        posted = published.astimezone(TIP_ZONES["C"]).isoformat()
        if (game["away_abbr"] != "NOP" or not lines or len(authors) != 1
                or authors[0].get("id") != item["author"] or not authors[0].get("name")
                or f'post-author__name">{authors[0]["name"]}</p>' not in page
                or f'<time datetime="{posted}">{day:%B} {day.day}, {day.year}</time>' not in page):
            return
        home = game["home_team"].replace("LA Clippers", "Los Angeles Clippers")
        if title.startswith("Game On: "):
            headings = ("Keys to the Game", "Keys to the game tonight:", "3 Things to Watch For", "Keys to Victory")
            if not any(s in lines for s in headings):
                return
            # A player matchup headline must also name both clubs in the lead.
            if not mentions_opponent(game, "NOP", title) and not (
                    team_mentions(game, lines[0]) == 2 and "tonight" in " ".join(lines).lower()):
                return
        elif title == f"New Orleans Pelicans @ {home}":
            if not fixture_records(game, lines[0], before):
                return
        else:
            return
    else:
        names = " x ".join(game[side + "_team"] for side in ("away", "home"))
        tip = stamp(game["scheduled_start_utc"]).astimezone(TIP_ZONES["P"])
        if (re.sub(r" \(\d+-\d+\)", "", title) != "Inside the Scope: " + names
                or f'<time class="updated" datetime="{day}">' not in page or len(lines) < 4
                or lines[0] not in ("Game Info", "Game Details")
                or re.sub(r"[.() ]", "", lines[1]).lower() != tip.strftime("tipoff:%-I:%Mpmpt")
                or not any(s.startswith("Preview: ") for s in lines)
                or any(named_records(game, side, title + "\n" + "\n".join(lines)) != [before[game["game_id"], side]]
                       for side in SIDES)):
            return
    text = reviewed_paragraphs(lines, review, title)
    if text and team_mentions(game, text) == 2 and FORWARD.search(text) and len(SCOUTING.findall(text)) >= 4:
        return text


def hidden_or_altered(markup):
    """Reject an entire post if its body contains hidden or injected advertising."""
    return re.search(r"position:\s*absolute|display:\s*none|visibility:\s*hidden|left:\s*-\d{4}|"
                     r"pharmac|prescription|\d+\s*mg\b|casino", markup, re.I)


def pacific_text(markup, game, before):
    """Keep the scouting text, using the original Pacific broadcast listing only for identity."""
    if hidden_or_altered(markup):
        return
    body = strip_html(markup)
    clocks = re.findall(r"\b(\d{1,2}(?::\d\d)?\s*[ap]\.?m\.?)\s*(P[SD]?T)?\b", body, re.I)
    if len(clocks) != 1 or not printed_tip_matches(game, "When: " + clocks[0][0] + " " + (clocks[0][1] or "PT")):
        return
    lines = []
    for line in body.splitlines():
        line = " ".join(line.split())
        if re.search(r"^(?:Where you can watch|Game Info|Prediction:|\d{1,2}:\d\d\s*[AP]M\b)", line, re.I):
            break
        listing = re.sub(r"\b(\d{1,2}-\d{1,2})\b", r"(\1)", line) if line.startswith("Records:") else line
        records = re.findall(r"\((\d{1,2})-(\d{1,2})\)", listing)
        if len(records) >= 2 and not fixture_records(game, listing, before):
            return
        if len(records) == 1 and tuple(map(int, records[0])) not in (before[game["game_id"], s] for s in SIDES):
            return
        if line and not (PICKS.search(line) or PROMO.search(line) or "Need Tickets" in line):
            lines.append(line)
    text = "\n".join(lines)
    if team_mentions(game, text[:1600]) == 2 and FORWARD.search(text[:1600]):
        return text


def radio_tables(body, game):
    """Retain only paired tables. Exclude schedules, ranks, prose and advertising."""
    blocks = re.findall(r"<h3>([^<>]+)' (Top Players \(Last 20 Games\)|20\d\d-\d\d Stats)</h3>"
                        r'(?:(?!<h3>).)*?<table class="table">(.*?)</table>', body, re.S)
    teams = {game[s + "_team"].split()[-1]: game[s + "_team"] for s in SIDES}
    if len(blocks) != 2 or {name for name, _, _ in blocks} != set(teams) or blocks[0][1] != blocks[1][1]:
        return
    lines = []
    for name, label, table in blocks:
        rows = [[html.unescape(cell.strip()) for cell in re.findall(r"<t[hd][^>]*>([^<>]*)</t[hd]>", row)]
                for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)]
        if label.startswith("Top Players"):
            if (len(rows) != 6 or rows[0] != ["Name", "PTS", "REB", "ASST", "STL", "BLK", "3PM"]
                    or len({row[0] for row in rows[1:] if row}) != 5):
                return
            # A player sitting out still contributes a game to the denominator.
            lines.append(f"{teams[name]} · Averages over 20 team games · " + " ".join(rows[0]))
            for row in rows[1:]:
                if (len(row) != 7 or not re.fullmatch(r"[^\d<>]+", row[0])
                        or any(not re.fullmatch(r"\d+(?:\.\d)?", v) for v in row[1:])):
                    return
                lines.append(" ".join(row))
        else:
            year = game["season"]
            if (label != f"{year}-{(year + 1) % 100:02d} Stats" or len(rows) != 7
                    or any(len(row) != 3 for row in rows) or rows[0] != ["", "Stat", "Rank"]):
                return
            # The opposing field-goal percentage can disagree with the box scores.
            stats = ("Field Goal %", "Rebounds Per Game", "Opp. Rebounds Per Game",
                     "Turnovers Per Game", "Opp. Turnovers Per Game")
            kept = [(k, v) for k, v, _ in rows[1:] if k in stats]
            if (tuple(k for k, _ in kept) != stats or not kept[0][1].endswith("%")
                    or any(not re.fullmatch(r"\d+(?:\.\d)?%?", v) for _, v in kept)):
                return
            lines.append(teams[name] + " " + label)
            lines.extend(f"{k} {v}" for k, v in kept)
    return "\n".join(lines)


def radio_story(raw, meta, fixtures, before):
    """Require the article schema, visible publication clock and millisecond revision to agree."""
    page = raw.decode()
    url = meta["url"]
    if (not url.startswith(IHEART) or meta["resolved_url"] != url or page.count('["script-newsarticle",') != 1
            or f'rel="canonical" type="" title="" href="{url}"' not in page):
        return
    schema, _ = json.JSONDecoder().raw_decode(page.partition('["script-newsarticle",')[2])
    item = schema["value"]
    title = item["headline"]
    if (item["@type"] != "NewsArticle" or item["mainEntityOfPage"]["@id"] != url
            or item["publisher"]["name"] != "iHeart Sports" or PICKS.search(title)):
        return
    published = stamp(item["datePublished"])
    start = int(published.timestamp() * 1000)
    revisions = set(re.findall(rf'"pub_start":{start},"pub_until":\d+,"pub_changed":(\d+)', page))
    if len(revisions) != 1 or f'<time class="card-date" dateTime="{start}"' not in page:
        return
    modified = datetime.fromtimestamp(int(revisions.pop()) / 1000, UTC)
    if (modified.replace(microsecond=0) != stamp(item["dateModified"])
            or not published <= modified <= stamp(meta["retrieved_at_utc"])):
        return
    body, end, _ = page.partition('<article class="content-detail-container">')[2].partition("</article>")
    lead = strip_html(body.partition("<p>")[2].partition("</p>")[0])
    when = re.findall(r"<li><strong>When:</strong> ([^<]+)</li>", body)
    if not when:
        dates = re.findall(r"<li><strong>Game day:</strong> ([^<]+)</li>", body)
        clocks = re.findall(r"<li><strong>Game time:</strong> ([^<]+)</li>", body)
        if len(dates) == len(clocks) == 1:
            when = [dates[0] + " at " + clocks[0]]
    if not end or len(when) != 1 or " at " not in when[0]:
        return
    printed, clock = when[0].split(" at ", 1)
    game = regional_game(fixtures, before, title, lead, "When: " + clock, published, modified)
    if not game:
        return
    day = date.fromisoformat(game["game_date_et"])
    if printed == f"{day:%A, %B} {day.day}, {day.year}" and title.endswith(f" – {day:%B} {day.day}"):
        text = radio_tables(body, game)
        if text and not PICKS.search(text) and not PROMO.search(text):
            return preview_entry(game, item["publisher"]["name"], url, title, text, published, modified)


def statistical_story(raw, meta, fixtures, before):
    """Use the static matchup tables, with the publisher's dated sitemap as revision evidence."""
    revision = wordpress_revision(raw, meta, FUBO)
    if not revision:
        return
    page, item, published, modified, _ = revision
    url = meta["url"]
    if not url.startswith(FUBO + "nba/") or "NBA" not in item["articleSection"]:
        return
    body = page.partition('class="entry-content single-post__content">')[2].partition("</article>")[0]
    title = html.unescape(item["headline"])
    day = published.astimezone(ET).date()
    clocks = re.findall(r"<strong>Game Time:</strong> ([^<]+)", body)
    dates = re.findall(r"<strong>Game (?:Day|Date):</strong> ([^<]+)", body)
    if (len(clocks) != 1 or not clocks[0].endswith(" ET") or len(dates) != 1
            or dates[0].removeprefix(f"{day:%A}, ").replace(" 0", " ") != f"{day:%B} {day.day}, {day.year}"):
        return
    eligible = [g for c, g in fixtures.get(published.date(), ()) if modified <= c and "home_score" in g
                and g["game_date_et"] == day.isoformat() and team_mentions(g, title) == 2
                and printed_tip_matches(g, "Game time: " + clocks[0])]
    if len(eligible) != 1:
        return
    game = eligible[0]
    author = item["author"]["name"]
    text = statistical_text(body, author, game, before)
    if not text or PICKS.search(text) or PROMO.search(text):
        return
    return preview_entry(game, author, url, title, text, published, modified)


def statistical_text(body, author, game, before):
    """Keep the dated comparison or both leader tables. Omit all live and promotional content."""
    if author == "fuboTV Staff":
        lead = re.findall(r"<p>([^<]{100,})</p>", body.partition("<h2>")[0])
        sections = re.findall(r"<h2>([^<]+ Stats and Trends)</h2>\s*<ul>(.*?)</ul>", body, re.S)
        if (len(lead) != 1 or not fixture_records(game, lead[0], before) or len(sections) != 2
                or team_mentions(game, " ".join(h for h, _ in sections)) != 2):
            return
        text = html.unescape(lead[0])
        for label, trends in sections:
            lines = re.findall(r"<li>([^<]+)</li>", trends)
            if len(lines) < 4 or not all(re.search(r"\d", line) for line in lines):
                return
            text += "\n" + label + "\n" + html.unescape("\n".join(lines))
        return text
    if author == "Fubo Sports Desk":
        # This byline discloses AI-assisted prose. Select only the two stat blocks.
        blocks = re.findall(r"<h4>([^<]+) (\(\d+-\d+, [^)]+\))</h4>\s*<p>(.*?)</p>", body, re.S)
        if (len(blocks) != 2 or {t for t, *_ in blocks} != {game[s + "_team"] for s in SIDES}
                or not fixture_records(game, " ".join(t + " " + r for t, r, _ in blocks), before)):
            return
        results = []
        for team, record, values in blocks:
            rows = [" ".join(line.split()) for line in strip_html(values).splitlines() if line.strip()]
            stats = ("Points", "Rebounds", "Assists", "Steals", "Blocks")
            if len(rows) != len(stats) or any(
                    not re.fullmatch(rf"{stat} Leader: [^\d<>]+, \d+(?:\.\d+)? {stat[0]}PG", line)
                    for stat, line in zip(stats, rows)):
                return
            results.extend([team + " " + record, *rows])
        return "\n".join(results)


def fixture_date_pattern(day):
    return rf"\b(?:{day:%B}|{day:%b}\.?) {day.day}(?:st|nd|rd|th)?\b"


def explicit_fixture_date(game, title, lead):
    """A date in a two-team headline or an explicit meeting date, never a past score."""
    printed = fixture_date_pattern(date.fromisoformat(game["game_date_et"]))
    if re.search(printed, title, re.I):
        return team_mentions(game, lead) == 2
    meeting = re.search(r"\bwill meet on " + printed + r"(?:,? 20\d\d)?", lead, re.I)
    return bool(meeting and title_date_matches(meeting[0], game["game_date_et"])
                and team_mentions(game, lead[:meeting.start()].rsplit(". ", 1)[-1]) == 2)


def printed_tip_matches(game, lead):
    """Return None for an absent clock, False for a conflicting labeled tip."""
    found = False
    for line in lead.splitlines():
        clock = TIP_TIME.fullmatch(line)
        if not clock:
            continue
        label = clock["zone"].upper()
        tip = stamp(game["scheduled_start_utc"]).astimezone(TIP_ZONES[label[0]])
        if (clock["day"] and clock["day"] != tip.strftime("%A, %d %B %Y")
                or len(label) == 3 and label != tip.tzname()
                or (clock["half"] or "P").upper() != tip.strftime("%p")[0]
                or int(clock["hour"]) != (tip.hour % 12 or 12) or int(clock["minute"] or 0) != tip.minute):
            return False
        found = True
    return True if found else None


def published_story(fixtures, received, published, modified, publisher, url, article_id, title, text,
                    review=None, *, market=None, before=None, signed_lead=False):
    """A later revision cannot move an article forward to a different game."""
    if not published <= modified <= received:
        return
    lead = text[:1700 if review and not market else 1100]
    if publisher == "FOX Sports" and review:
        lead = text[:2400]
    if market and review and review.get("text_sha256"):
        lead = text[:2200]
    # In syndicated capsule previews, the two teams and venue precede the analysis.
    listing = lead.partition("BOTTOM LINE:")[0] if "BOTTOM LINE:" in lead[:350] else ""
    if not listing and not FORWARD.search(lead if market else title + " " + lead):
        return
    options = []
    advance = bool(market and review and review.get("next_day"))
    market_day = published.astimezone(ET).date()
    if advance:
        market_day += timedelta(days=1)
    for cutoff, game in fixtures.get(published.date(), ()):
        if not timedelta() <= cutoff - published <= timedelta(hours=54):
            continue
        strength = team_mentions(game, listing or title)
        # A preview can mention the next game in passing. A two-team
        # headline or capsule must identify this exact matchup.
        if market and (market not in ("NBA", game["home_abbr"], game["away_abbr"])
                       or game["game_date_et"] != market_day.isoformat()):
            continue
        # A signed team column can name just one club in the headline.
        # Require both in the reviewed passage and a dated fixture, or a
        # same-day "Game Preview: <opponent>" on the team's own channel.
        if (signed_lead and review and strength == 1 and not listing and not advance
                and market == game["away_abbr"] and game["home_abbr"] == "WAS"
                and re.search(r"\bplay in D\.C\.$", title, re.I)
                and fixture_sentence(game, market, review["passage"], True)):
            strength = team_mentions(game, re.sub(r"D\.C\.$", "Washington", title, flags=re.I))
        if ((publisher == "On SI" or signed_lead) and review and strength == 1 and not listing
                and not re.search(r"\b(?:vs|versus|against|at|hosts?|visits?|faces?|plays?)\b| @ ", title, re.I)):
            passage = review["passage"]
            if signed_lead and (passage not in " ".join(lead[:1100].split())
                                or re.search(r"(?<=[.!?])\s+", passage)):
                continue
            hosted = (signed_lead and not advance and market == game["home_abbr"] and lead.startswith(passage)
                      and re.search(r"\bset to host\b", passage, re.I)
                      and re.search(rf"\b(?:tonight|{date.fromisoformat(game['game_date_et']):%A})\b", lead[:600], re.I))
            if team_mentions(game, passage) == 2 and (
                    hosted or fixture_sentence(game, market, passage, not advance)
                    or publisher == "On SI" and not advance and title.startswith("Game Preview: ")
                    and mentions_opponent(game, market, title)):
                strength = 2
        if (review and not market and not listing and (publisher != "FOX Sports" or strength)
                and team_mentions(game, review["passage"]) == 2):
            strength = 2
        if (listing or market or publisher == "FOX Sports") and strength != 2:
            continue
        if strength and team_mentions(game, lead) == 2:
            options.append((strength, cutoff, game))
    if not options:
        return
    best = max(n for n, _, _ in options)
    choices = [(c, g) for n, c, g in options if n == best]
    if len({frozenset((g["away_abbr"], g["home_abbr"])) for _, g in choices}) != 1:
        return
    cutoff, game = min(choices, key=lambda pair: pair[0])
    day = date.fromisoformat(game["game_date_et"])
    if modified > cutoff or ("home_score" not in game and received > cutoff):
        return
    # A reviewed passage can establish the fixture for an unlabeled column.
    # A local story still needs independent date evidence and an unambiguous fixture.
    if review:
        quote = review["passage"]
        if (game["game_id"] != review["game_id"] or len(quote.split()) < 8
                or (market and team_mentions(game, quote) != 2)
                or quote not in " ".join(lead.split()) or not FORWARD.search(quote)):
            raise ValueError(f"Preview review disagrees with article {article_id}")
    if market:
        if advance:
            # The target date must be independently identifiable. The
            # reviewed passage already names both teams and the matchup.
            if (not title_date_matches(quote, game["game_date_et"])
                    or re.search(r"\b(?:today|tonight|this evening)\b", quote, re.I)):
                return
            printed = re.search(fixture_date_pattern(day), quote, re.I)
            holiday = (day.month, day.day) == (12, 25) and "Christmas" in quote and "Christmas" in title
            if not (printed or holiday or fixture_sentence(game, market, quote, same_day=False)
                    or before and fixture_records(game, lead, before)):
                return
        dated = title
        if publisher == "Raptors Republic":
            # “Feb. 10/13” is a day and two-digit year after a named month.
            dated = re.sub(rf"\b({day:%b}\.? {day.day})/{day:%y}\b", r"\1", title)
        if not title_date_matches(dated, game["game_date_et"]):
            return
        reference = re.search(rf"\b(?:{day:%A}|{day:%B} {day.day}|tonight|today|this (?:evening|afternoon))\b",
                              text[:1600], re.I)
        clock = printed_tip_matches(game, lead)
        if clock is False:
            # The numbered Thunder columns print CST even during daylight time.
            # Require the entire local fixture and omit that mislabeled line.
            local = stamp(game["scheduled_start_utc"]).astimezone(TIP_ZONES["C"])
            side = "away" if game["away_abbr"] == "OKC" else "home"
            record = (before or {}).get((game["game_id"], side))
            listing, _, body = text.partition("\n")
            if (publisher != THUNDER_COLUMNS["nowthatsthunderbasketball"] or market != "OKC"
                    or not record or local.tzname() != "CDT" or not body
                    or listing != local.strftime("When: %A, %d %B %Y at %-I:%M %p CST")
                    or printed_tip_matches(game, body) is not None
                    or " ".join(title.split()) != f'{game["away_team"]} vs. {game["home_team"]} preview '
                                                 f'(Game {sum(record) + 1} of 82)'):
                return
            text = body
        if not (review or reference or clock or re.search(r"\bgame[ -]?day\b", title, re.I)
                or explicit_fixture_date(game, title, lead[:520])
                or before and fixture_records(game, title + "\n" + lead, before)):
            return
    elif not review and day.strftime("%A") not in (listing or lead) and not (
            day.month == 12 and day.day == 25 and "Christmas" in lead):
        return
    return game, dict(publisher=publisher, evidence="publisher_revision", available_utc=modified,
                      published_utc=published, url=url, article_id=article_id, title=title, text=text)


def preview_receipt(raw, meta):
    """Bind a preview to its original bytes and capture time."""
    if "warc_url" in meta:
        truncated = meta["warc_truncated"]
        if truncated:
            # Some MSN crawls stop in the comments. FOX and Yahoo crawls
            # can flag length even after the closing article and HTML tags.
            msn = FOX_MSN.fullmatch(meta["url"]) and b'<div class="fs-comments">' in raw.partition(
                b'<div class="story-share-bar-bottom">')[2]
            fox = (FOX_ARCHIVE.fullmatch(meta["url"]) and b'itemprop="dateModified"' in raw
                   and b'</article>' in raw.partition(b'<div itemprop="publisher"')[2]
                   and re.search(rb"</body>\s*</html>\s*$", raw))
            yahoo = (YAHOO_GAME.fullmatch(meta["url"]) and b'<div class="foot">' in raw.partition(
                b'<div id="copy">')[2] and re.search(
                rb"</body>\s*</html>\s*<!-- sports:myservice-us:0:Success -->\s*<!-- [^<>]+ -->"
                rb"\s*<!-- ad prefetch pagecsc setting -->\s*$", raw))
            if truncated != "length" or not (msn or fox or yahoo):
                raise ValueError("Incomplete archived preview")
        return crawl_time(raw, meta), "common_crawl"
    if meta.get("replay_url"):
        return archive_time(meta["url"], raw, meta), "archive"
    return stamp(meta["retrieved_at_utc"]), "captured"


def wire_screen_text(text):
    """Ignore common basketball phrases only while checking wire copy for ads."""
    return re.sub(r"\b(?:(?:draft|(?:first|second)[- ]round|other top) picks|look for (?:even )?more from|"
                  r"need more from him|what you sign up for|against all odds(?=[,.])|defied the odds by|"
                  r"odds seemingly were stacked against|increase their odds for a top draft pick|"
                  r"posted on Instagram at the time of the trade|recent work on social media|"
                  r"picks in the \d{4} draft|"
                  r"odds of catching [A-Z][\w ]{1,25} for the No\. \d spot|with the points coming from|"
                  r"apologized via Twitter|wrote on Twitter that|(?:told|said to) (?:NBA|ESPN|Cleveland)\.com)\b",
                  "", text, flags=re.I)


def score_wire_story(raw, meta, fixtures, before):
    """Match theScore's free wire story to its visible copy, credit and revision metadata."""
    url = meta["url"]
    if not re.fullmatch(re.escape(THE_SCORE) + r"\d+/[a-z0-9-]+", url) or meta.get("resolved_url") != url:
        return
    page = raw.decode()
    schemas = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    stories = [item for node in map(json.loads, schemas) if isinstance(node, dict)
               for item in node.get("@graph", []) if isinstance(item, dict) and item.get("@type") == "NewsArticle"]
    blocks = page.split('id="article-content">')
    if len(blocks) != 2:
        return
    header = blocks[0].partition("<h1")[2]
    titles = re.findall(r"<h1\b[^>]*>([^<]*)</h1>", blocks[0])
    credits = re.findall(r"<span>(Field Level Media|The Associated Press)</span>", header)
    if len(stories) != 1 or len(titles) != 1 or len(credits) != 1:
        return
    story, title = stories[0], html.unescape(titles[0])
    if (story.get("url") != url or story.get("@id") != url + "#article"
            or story.get("mainEntityOfPage") != {"@id": url} or story.get("headline") != title
            or story.get("publisher") != {"@id": "https://www.thescore.com/#org"}
            or story.get("author") != {"@type": "Organization", "name": "Wire service"}
            or story.get("articleSection") != "NBA Basketball" or story.get("isAccessibleForFree") is not True
            or not all(str(story.get(k)).endswith("Z") for k in ("datePublished", "dateModified"))
            or f'<link rel="canonical" href="{url}"' not in page
            or re.findall(r'<time dateTime="([^"]+)"', header) != [story.get("datePublished")]):
        return
    # An empty ad slot can interrupt the paragraphs. No content outside
    # the article or missing from the publisher's own copy is eligible.
    body = blocks[1].replace('<div class="the-score-article-ad-unit"></div>', '').removeprefix("<div>")
    body, end, _ = body.partition("</div>")
    paragraphs = re.findall(r"<p>(.*?)</p>", body, re.S)
    visible = [html.unescape(re.sub(r"<[^>]*>", "", p)).strip() for p in paragraphs]
    lines = [line.strip() for line in story.get("description", "").splitlines() if line.strip()]
    text = "\n".join(lines)
    # Older AP metadata joins consecutive paragraphs without whitespace.
    # Verify the publisher's exact text before restoring the visible breaks.
    ap = credits[0] == "The Associated Press"
    joined = ap and len(lines) == 1 and len(visible) > 1 and "".join(visible) == text
    if (not end or not lines or (lines != visible and not joined)
            or story.get("wordCount") != len(text.split())
            or re.sub(r"<p>.*?</p>", "", body, flags=re.S).strip()):
        return
    publisher = "Associated Press" if ap else "Field Level Media"
    if ap:
        text = capsule_text(" ".join(visible))
    match = published_story(fixtures, stamp(meta["retrieved_at_utc"]), stamp(story["datePublished"]),
                            stamp(story["dateModified"]), publisher, url, url, title, text)
    if ap:
        return ap_capsule(match, before)
    if not match or lines[-1] != "--Field Level Media":
        return
    game, row = match
    if (team_mentions(game, title) == team_mentions(game, text[:800]) == 2
            and fixture_sentence(game, game["home_abbr"], text[:800], False)
            and row["published_utc"].astimezone(ET).date().isoformat() == game["game_date_et"]
            and all(record == before.get((game["game_id"], side))
                    for side in SIDES for record in named_records(game, side, text))):
        return match


def reuters_story(raw, meta, fixtures, before):
    """Verify Reuters syndication, the article identity and both Indian Standard Time stamps."""
    url = meta["url"]
    if not re.fullmatch(re.escape(DEVDISCOURSE) + r"\d+-[a-z0-9-]+", url) or meta.get("resolved_url") != url:
        return
    page = raw.decode()
    schemas = re.findall(r'<script type="application/ld(?:&#x2B;|\+)json">(.*?)</script>', page, re.S)
    try:
        items = [item for item in map(json.loads, schemas) if isinstance(item, dict)
                 and item.get("@type") == "NewsArticle"]
    except json.JSONDecodeError:
        return
    headers = re.findall(r'<h1 class="title">([^<]+)</h1>', page)
    bodies = re.findall(r'<section class="article-cont">(.*?)</section>', page, re.S)
    if len(items) != 1 or len(headers) != 1 or len(bodies) != 1:
        return
    article, title = items[0], html.unescape(headers[0]).strip()
    if (not all(isinstance(article.get(k), dict) for k in ("mainEntityOfPage", "publisher", "author"))
            or article["mainEntityOfPage"].get("@id") != url or f'<link rel="canonical" href="{url}"' not in page
            or article["publisher"].get("name") != "Devdiscourse" or article["author"].get("name") != "Reuters"
            or html.unescape(article.get("headline", "")) != title + " | Sports-Games"
            or '<meta name="article:author" content="Reuters"' not in page
            or '<a href="/reuters-stories">Reuters</a>' not in page):
        return
    clocks = []
    for field in ("datePublished", "dateModified"):
        value = article.get(field)
        if re.findall(rf'<meta itemprop="{field}" content="([^"]+)"', page) != [value]:
            return
        try:
            clock = datetime.fromisoformat(html.unescape(value))
        except ValueError:
            return
        if clock.utcoffset() != timedelta(hours=5, minutes=30):
            return
        clocks.append(clock)
    published, revised = clocks
    visible = f"Updated: {revised:%d-%m-%Y %H:%M} IST | Created: {published:%d-%m-%Y %H:%M} IST"
    if re.findall(r"<span>(Updated: [^<]+)</span>", page) != [visible]:
        return
    body = bodies[0]
    if not re.fullmatch(r"\s*(?:<p>[^<>]+</p>\s*)+", body):
        return
    paragraphs = analysis_paragraphs(body)
    if len(paragraphs) < 4 or paragraphs.pop() != (
            "(This story has not been edited by Devdiscourse staff and is auto-generated from a syndicated feed.)"):
        return
    text = "\n".join(paragraphs)
    credit = "--Field Level Media"
    publisher = "Field Level Media" if text.endswith(credit) else "Reuters"
    text = text.removesuffix(credit).rstrip()
    # Quotes often credit reporters on social media. Exclude links and
    # promotional text without discarding a plain attribution.
    if PICKS.search(wire_screen_text(title + "\n" + text)) or re.search(
            r"https?://|\b(?:subscribe|click here|follow us|sign up|read more)\b", text, re.I):
        return
    review = meta.get("review")
    result = published_story(fixtures, stamp(meta["retrieved_at_utc"]), published.astimezone(UTC),
                             revised.astimezone(UTC), publisher, url, url, title, text, review)
    if not result:
        return
    game, row = result
    if team_mentions(game, title) != 2 or team_mentions(game, text[:800]) != 2:
        return
    if review and not (team_mentions(game, review["passage"]) == 2
                       and any(fixture_sentence(game, game[s + "_abbr"], text, False) for s in SIDES)):
        return
    for side in SIDES:
        if any(record != before.get((game["game_id"], side)) for record in named_records(game, side, text)):
            return
    return game, row


def news_article(page, meta, canonical, publisher):
    """Verify the identity of a single NewsArticle at its publisher."""
    schemas = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
    if meta["resolved_url"] != meta["url"] or len(schemas) != 1:
        return
    story = json.loads(schemas[0])
    if (story["@type"] == "NewsArticle" and story["publisher"]["name"] == publisher
            and story["url"] == canonical == story["mainEntityOfPage"]["@id"]
            and f'<link rel="canonical" href="{canonical}"' in page):
        return story


def nbf_story(raw, meta, fixtures):
    """Match an NBF News preview on The Nigerian Voice to the issue and fixture."""
    url, page = meta["url"], raw.decode()
    # The publisher uses /music/ in the canonical metadata even on its
    # Sports News pages. Both the article number and slug must be identical.
    canonical = url.replace("/sports/", "/music/")
    story = news_article(page, meta, canonical, "The Nigerian Voice")
    if (not story or not re.fullmatch(re.escape(NIGERIAN_VOICE) + r"\d+/[\w-]+\.html", url)
            or story["author"]["name"] != "NBF News"
            or '<span class="author"><b>By </b> NBF News</span>' not in page or "View all posts in Sports News" not in page):
        return
    published = datetime.fromisoformat(story["datePublished"])
    title = html.unescape(story["headline"])
    if (not published.tzinfo or f'<span class="date1">{published:%B} {published.day}, {published.year}</span>' not in page
            or [html.unescape(v) for v in re.findall(r"<h1>([^<]+)</h1>", page)] != [title]):
        return
    body, end, _ = page.partition('<div id="bodytext">')[2].partition("</div>")
    lines = [" ".join(s.split()) for s in strip_html(body).splitlines() if s.strip()]
    if not end or not lines or not " ".join(lines).startswith(story["description"]):
        return
    # A photo caption precedes the first paragraph.
    text = "\n".join(lines[1:] if len(lines[0].split()) <= 3 else lines)
    if PICKS.search(text) or PROMO.search(text):
        return
    match = published_story(fixtures, stamp(meta["retrieved_at_utc"]), published.astimezone(UTC),
                            stamp(story["dateModified"]), "NBF News", url, url, title, text)
    if (match and team_mentions(match[0], title) == 2
            and match[0]["game_date_et"] == published.astimezone(ET).date().isoformat()):
        return match


def nbc_story(raw, meta, fixtures, before):
    """Keep the signed, reviewed NBC Sports paragraphs about this game."""
    url, page, review = meta["url"], raw.decode(), meta.get("review")
    item = news_article(page, meta, url, "NBC Sports")
    if (not item or not review or not re.fullmatch(re.escape(NBC) + r"[\w-]+", url)
            or len(item["author"]) != 1):
        return
    author = item["author"][0]
    title = html.unescape(item["headline"])
    # The visible headline can use typographic quotes in place of the
    # straight quotes in NewsArticle. Keep every other character exact.
    quotes = str.maketrans("‘’“”", "''\"\"")
    headings = re.findall(r'<h1 class="Page-headline">([^<]+)</h1>', page)
    if (not author["name"] or not author["url"].startswith("https://www.nbcsports.com/author/")
            or f'href="{author["url"]}">{author["name"]}</a>' not in page
            or [html.unescape(s).translate(quotes) for s in headings] != [title.translate(quotes)]):
        return
    published, modified = stamp(item["datePublished"]), stamp(item["dateModified"])
    sitemap = f"https://www.nbcsports.com/sitemap-{published.astimezone(ET):%Y%m}.xml"
    if (published > modified or sitemap_revision(meta, re.escape(sitemap)) != modified
            or f'property="article:published_time" content="{published:%Y-%m-%dT%H:%M:%S}"' not in page
            or f'property="article:modified_time" content="{modified:%Y-%m-%dT%H:%M:%S}"' not in page):
        return
    # Some migrated posts use the Eastern wall clock as UTC, including
    # recaps stamped before tipoff. Use the later interpretation.
    available = modified.replace(tzinfo=ET, fold=1).astimezone(UTC)
    body, end, _ = page.partition('<div class="RichTextArticleBody RichTextBody">')[2].partition(
        '<div class="ArticlePage-branding">')
    paragraphs = [s for s in analysis_paragraphs(body) if s]
    publisher = "NBC Sports"
    # The attribution immediately before this official injury bulletin is
    # not a second team mention. Require both teams in the selected passage.
    paragraphs = [s.removesuffix(" From Lakers.com.") for s in paragraphs]
    if paragraphs and paragraphs[-1] == "--Field Level Media":
        publisher = "Field Level Media"
        paragraphs.pop()
    text = reviewed_paragraphs(paragraphs, review, title)
    if not end or not text:
        return
    match = published_story(fixtures, stamp(meta["retrieved_at_utc"]), published, available,
                            publisher, url, url, title, text, review)
    if match:
        game, _ = match
        day = date.fromisoformat(game["game_date_et"])
        passage = review["passage"]
        weekday = day.strftime("%A")
        # A Christmas Day feature can give the holiday instead of the
        # weekday. Verify the named team's record in the original opening
        # even when the broadcast information there was omitted.
        holiday = False
        if (day.month, day.day) == (12, 25) and "Christmas Day preview:" in title and "Christmas" in text[:450]:
            opening = " ".join(paragraphs)[:600]
            for side in SIDES:
                if record := before.get((game["game_id"], side)):
                    team = re.escape(game[side + "_team"])
                    if re.search(rf"\b{record[0]}-{record[1]} {team}\b", opening):
                        holiday = True
        # An injury headline may list just one team. Verify both
        # nicknames in the article as well as the dated matchup.
        names = team_mentions(game, title)
        if names == 1 and (holiday or weekday in title and passage in " ".join(text[:1100].split())) and all(
                re.search(rf"\b{re.escape(game[s + '_team'].split()[-1])}\b", text) for s in SIDES):
            names = 2
        if (names == team_mentions(game, passage) == 2 and (holiday or weekday in passage)
                and printed_tip_matches(game, text) is not False):
            return match


def stats_names(game):
    return ["Trail Blazers" if game[s + "_abbr"] == "POR" else game[s + "_team"].split()[-1]
            for s in ("away", "home")]


def prior_game_evidence(game, team, record, text, fixtures, revised):
    """Check a recent score against the team's immediately preceding game."""
    if not fixtures or not revised or record is None:
        return False
    day = date.fromisoformat(game["game_date_et"])
    recent = (g for i in range(8) for _, g in fixtures.get(day - timedelta(days=i), ())
              if g["season"] == game["season"] and g["game_date_et"] < game["game_date_et"]
              and team in (g["home_abbr"], g["away_abbr"]))
    previous = max(recent, key=lambda g: g["game_date_et"], default=None)
    if record == (0, 0):
        return previous is None and bool(re.search(r"\b(?:opener against|opens? (?:its|the) season)\b", text[:600], re.I))
    if not previous or "home_score" not in previous or stamp(previous["scheduled_start_utc"]) >= revised:
        return False
    high, low = sorted((previous["home_score"], previous["away_score"]), reverse=True)
    score = re.compile(rf"\b(?:{high}-{low}|{low}-{high})\b")
    return any(score.search(p) and mentions_opponent(previous, team, p) for p in text.splitlines())


def named_records(game, side, text):
    """Find records printed directly after the team's name, city or nickname."""
    city, nickname = game[side + "_team"].rsplit(" ", 1)
    labels = [nickname]
    if game[side + "_abbr"] not in ("LAC", "LAL"):
        labels.append(city.removesuffix(" Trail"))
    elif {game["home_abbr"], game["away_abbr"]} != {"LAC", "LAL"}:
        labels.extend(["Los Angeles", "LA"])
    pattern = r"\b(?:" + "|".join(map(re.escape, labels)) + r") \((\d{1,2})-(\d{1,2})\)"
    return [tuple(map(int, r)) for r in re.findall(pattern, text)]


def msn_fixture(game, header, text, before, fixtures=None, revised=None):
    """Check the GameTrax box or independently corroborate both clubs in the story."""
    refs = re.findall(r'/nba/headToHeadTeamResults\?statsId1=(\d+)&statsId2=(\d+)&gameId=(\d{10})"', header)
    tips = re.findall(r'<div id="gameStoryGameTraxHdrTime">\s*([^<]+?)\s*</div>', header)
    start = stamp(game["scheduled_start_utc"]).astimezone(ET)
    box = bool(refs or tips or "gameStoryGameTrax" in header or "/nba/headToHeadTeamResults" in header)
    if box:
        away, home = (str(STATS_TEAMS[game[s + "_abbr"]]) for s in ("away", "home"))
        game_id = game["game_date_et"].replace("-", "") + home.zfill(2)
        tip = f"{start:%a, %b} {start.day}, {start:%Y} - {start.hour % 12 or 12}:{start:%M %p} ET"
        if (refs != [(away, home, game_id)] or tips != [tip]
                or '<div id="gameStoryGameTraxHdrStatus">Game Preview</div>' not in header):
            return False
    elif start.strftime("%A") not in text[:800]:
        return False
    # The AP often describes one team at length before naming the
    # second record. Match each parenthesis to the team directly before it.
    for side in SIDES:
        records = named_records(game, side, text)
        expected = before.get((game["game_id"], side))
        if any(record != expected for record in records):
            return False
        if not records and not box:
            if team_mentions(game, text[:800]) != 2 or not prior_game_evidence(
                    game, game[side + "_abbr"], expected, text, fixtures, revised):
                return False
    return True


def ap_text(body):
    paragraphs = []
    for paragraph in analysis_paragraphs(body):
        check = wire_screen_text(paragraph)
        if paragraph and not PICKS.search(check) and not PROMO.search(check):
            paragraphs.append(paragraph)
    return "\n".join(paragraphs)


def msn_preview(page, url, filename, captured, evidence, fixtures, before):
    """Match the AP feed edition, visible revision and second-precision clock."""
    canonical = url.partition("?")[0].replace(":80/", "/")
    if re.findall(r'<meta property="og:url" content="([^"]+)"', page) != [canonical]:
        return
    clocks = re.findall(r'meta name="modDate" content="([^"]+)"', page)
    header, marker, story = page.partition('<div class="story-timestamp">')
    if not marker or len(clocks) != 1:
        return
    # This template numbers midnight as 24 on the displayed calendar day.
    # Even during daylight saving it sometimes prints EST. Use the later
    # interpretation, and check the visible Eastern date and minute.
    try:
        local = datetime.strptime(clocks[0].replace(" 24:", " 00:"), "%B %d, %Y %H:%M:%S EST")
    except ValueError:
        return
    visible = f"Updated {local:%b} {local.day}, {local:%Y} {local.hour % 12 or 12}:{local:%M %p} ET"
    if " ".join(html.unescape(story.partition("</div>")[0]).split()) != visible:
        return
    available = local.replace(tzinfo=timezone(timedelta(hours=-5))).astimezone(UTC)
    titles = re.findall(r"<h1>([^<]+)</h1>", header)
    if len(titles) != 1 or available > captured:
        return
    title = titles[0]
    games = [(c, g) for c, g in fixtures.get(available.date(), ())
             if timedelta() <= c - available <= timedelta(hours=54)
             and "-".join(stats_names(g)) + " Preview" == title]
    if len(games) != 1:
        return
    cutoff, game = games[0]
    credit = f"&filename={filename}&source=AP Feed&orig_source=&author=&publish_date="
    days = (local, local.replace(tzinfo=ET).astimezone(UTC))
    if (not any(f"{credit}{d:%m/%d/%Y}&story_title={title}&" in page for d in days)
            or not filename.startswith("".join(stats_names(game)).replace(" ", "-") + "-Preview-")):
        return
    body, end, _ = story.partition('<div class="story-share-bar-bottom">')
    if not end or not re.search(r"</p>\s*</div>\s*</div>\s*<!--\s*-->\s*$", body):
        return
    text = ap_text(body)
    if (team_mentions(game, text) != 2 or not FORWARD.search(text)
            or not msn_fixture(game, header, text, before, fixtures, available)):
        return
    # The feed gives only a publication date. A later archive capture
    # preserves the publisher revision but cannot itself prove availability.
    return game, dict(publisher="Associated Press", url=url, article_id=url, title=title, text=text,
                      published_utc=None, available_utc=captured if captured <= cutoff else available,
                      evidence=evidence if captured <= cutoff else "publisher_revision")


def fox_revision_times(page, canonical, title, day):
    """Verify the visible FOX byline against the original and revised timestamps."""
    credit = f'filename="{canonical}" story-title="{title}" source='
    if any(credit + value in page for value in ('" ap"', '"ap"')):
        publisher = "Associated Press"
    elif (credit + '"" author="foxsports"' in page
          and re.findall(r'<span itemprop="author">\s*([^<\s]+)\s*</span>', page) == ["foxsports"]
          and '<meta name="parsely-author" content="foxsports">' in page):
        publisher = "FOX Sports"
    else:
        return
    if (f'publish-date="{day:%B} {day.day}, {day.year}"' not in page
            or f'<time datetime="{day}" pubdate>' not in page):
        return
    times = re.findall(r'<time ((?:datetime="[^"]+" )?class="byline-timestamp" itemprop="dateModified"[^>]*)>'
                       r'(.*?)</time>', page, re.S)
    issued = re.findall(r'property="article:published_time" content="([^"]+)"', page)
    if len(issued) != 1 or len(times) != 1:
        return
    # Some winter pages preserve an Eastern wall time with the summer
    # offset. Require agreement with the UTC clock and use the later time.
    try:
        local = datetime.fromisoformat(issued[0])
    except ValueError:
        return
    if local.date() != day or local.utcoffset() not in (timedelta(hours=-4), timedelta(hours=-5)):
        return
    published = local.replace(tzinfo=ET, fold=1).astimezone(UTC)
    starts = re.findall(r'itemprop="datePublished" class="screen-reader-text" content="([^"]+)"', page)
    revisions = re.findall(r'content="([^"]+)"', times[0][0])
    repeated = re.findall(r'datetime="([^"]+)"', times[0][0])
    if repeated and repeated != revisions:
        return
    if starts or revisions:
        if len(starts) != 1 or len(revisions) != 1 or stamp(starts[0]) != published:
            return
        updated = stamp(revisions[0])
    else:
        # Earlier pages display a revision only to the minute.
        updated = published.replace(second=59, microsecond=999999)
    shown = updated.astimezone(ET)
    clock = f"{shown:%b} {shown.day}, {shown.year} at {shown.hour % 12 or 12}:{shown:%M}{shown:%p}"[:-1]
    if (updated < published or strip_html(times[0][1]).strip().lower() != clock.lower() + " et"
            or f'<span datetime="{shown.date()}" pubdate>' not in " ".join(times[0][1].split())):
        return
    published = max(published, stamp(issued[0]))
    return publisher, published, max(updated, published)


def archived_fox_revision(page, canonical, match, fixtures, before, captured, evidence):
    """Recover dated stories when the capture may postdate the fixture."""
    links = re.findall(r'<link rel="canonical" href="([^"]+)"', page)
    social = re.findall(r'<meta property="og:url" content="([^"]+)"', page)
    if (links and links != [canonical]) or social not in ([canonical], [canonical.replace("https:", "http:")]):
        return
    headings = re.findall(r'<h1(?: [^>]*)?>\s*([^<]+? Preview)\s*</h1>', page)
    if len(headings) != 1 or headings[0].lower().replace(" ", "-") != match[1] + "-preview":
        return
    title = headings[0]
    # Match the dated slug to the local publication date. A later edit
    # cannot turn an earlier story into a preview for another game.
    try:
        day = datetime.strptime(match[2], "%m%d%y").date()
    except ValueError:
        return
    if 'itemprop="dateModified"' in page:
        clocks = fox_revision_times(page, canonical, title, day)
        if not links or not clocks:
            return
        publisher, published, updated = clocks
        body, end, _ = page.partition('itemprop="articleBody">')[2].partition('<div itemprop="publisher"')
        if not re.search(r"</p>\s*</div>\s*$", body):
            return
    else:
        # The preceding template prints its update in the byline twice
        # and again over the story. Bound the time at the end of that minute.
        dates = re.findall(r'"publish_date":\s*"([^"]+)"', page)
        revised = re.findall(r'<div class="story-timestamp">\s*Updated ([^<]+?)\s*</div>', page)
        path = f"/content/fsdigital/fscom/nba/story/{day:%Y/%m/%d}/{match[1]}-preview.html"
        if (len(revised) != 1 or f"data-href='{path}'" not in page
                or '<h3 class="only_source">AP</h3>' not in page or '"source": "AP"' not in page
                or page.count(f"<p>{revised[0]} </p>") != 2):
            return
        try:
            when = datetime.strptime(revised[0].removesuffix(" ET") + "m", "%b %d, %Y %I:%M%p")
        except ValueError:
            return
        if not revised[0].endswith(" ET") or when.date() != day:
            return
        updated = when.replace(tzinfo=ET, fold=1, second=59, microsecond=999999).astimezone(UTC)
        # The analytics date uses the Pacific calendar on some
        # overnight posts. The story path and all three Eastern times must agree.
        pacific = updated.astimezone(ZoneInfo("America/Los_Angeles"))
        if dates not in ([day.strftime("%m/%d/%Y")], [pacific.strftime("%m/%d/%Y")]):
            return
        publisher, published = "Associated Press", None
        body, end, _ = page.partition('class="story-timestamp">')[2].partition('<div class="story-share-bar-top">')
        if not re.search(r"</p>\s*</p>\s*(?:</body>\s*)?</div>\s*$", body):
            return
    if not end or updated > captured:
        return
    text = ap_text(body)
    story = published_story(fixtures, captured, published or updated, updated,
                            publisher, match[0], match[0], title, text)
    if story:
        game, row = story
        # Without a wire credit, require both entering records explicitly.
        if publisher == "FOX Sports" and not all(named_records(game, side, text) for side in SIDES):
            return
        if (title != "-".join(stats_names(game)) + " Preview"
                or not msn_fixture(game, "", text, before, fixtures, updated)):
            return
        row["published_utc"] = published
        cutoff = next(c for c, g in fixtures[(published or updated).date()] if game == g)
        if captured <= cutoff:
            row.update(available_utc=captured, evidence=evidence)
        return game, row


def archived_fox_story(raw, meta, fixtures, before=None):
    """Read a credited wire story from the captured edition of an old FOX page."""
    url = meta["url"]
    if not (meta.get("replay_url") or meta.get("warc_url")):
        return
    captured, evidence = preview_receipt(raw, meta)
    if captured > stamp(meta["retrieved_at_utc"]):
        return
    page = raw.decode()
    if msn := FOX_MSN.fullmatch(url):
        return msn_preview(page, url, msn[1], captured, evidence, fixtures, before or {})
    match = FOX_ARCHIVE.fullmatch(url)
    if not match:
        return
    canonical = url.partition("?")[0].replace(":80/", "/")
    if 'itemprop="dateModified"' in page or 'class="story-timestamp">' in page:
        return archived_fox_revision(page, canonical, match, fixtures, before or {}, captured, evidence)
    titles = re.findall(r'<h1 class="story-headline[^"]*">([^<]+ Preview)</h1>', page)
    authors = re.findall(r'<span class="byline-name[^"]*">([^<]+)</span>', page)
    times = re.findall(r'<time class="byline-timestamp">(.*?)</time>', page, re.S)
    if (re.findall(r'<link rel="canonical" href="([^"]+)"', page) != [canonical] or len(titles) != 1
            or len(authors) != 1 or len(times) != 1):
        return
    credit = authors[0].strip()
    if credit in {"AP", "AP |"}:
        publisher = "Associated Press"
    elif re.fullmatch(r"[A-Z][A-Z .'-]+, STATS (?:Writer|(?:Senior )?Editor) Stats LLC", credit):
        publisher = "STATS"
    else:
        return
    title = html.unescape(titles[0])
    clock = re.fullmatch(r"([A-Z][a-z]{2} \d{1,2}, \d{4} at \d{1,2}:\d{2}[ap]) ET", strip_html(times[0]).strip())
    if not clock or title.lower().replace(" ", "-") != match[1] + "-preview":
        return
    posted = datetime.strptime(clock[1] + "m", "%b %d, %Y at %I:%M%p").replace(tzinfo=ET, fold=1)
    # For evening articles the page's analytics date can be in UTC.
    dates = re.findall(r'"publish_date":\s*"([^"]+)"', page)
    if (posted.strftime("%m%d%y") != match[2] or len(dates) != 1
            or dates[0] not in (posted.strftime("%m/%d/%Y"), posted.astimezone(UTC).strftime("%m/%d/%Y"))):
        return
    # The adjacent sidebar and ticker contain live scores for other games.
    body, end, _ = page.partition('class="flex-article-content content-body story-body">')[2].partition(
        '<div class="parsys parbase esi inlineParsys articleInline">')
    text = "\n".join(s for s in analysis_paragraphs(body) if s)
    check = wire_screen_text(text)
    if not end or PICKS.search(check) or PROMO.search(check):
        return
    result = published_story(fixtures, captured, posted.astimezone(UTC), captured,
                             publisher, url, url, title, text)
    if result and team_mentions(result[0], title) == 2:
        game, row = result
        return game, dict(row, evidence=evidence)


def wire_paragraphs(story):
    """Exclude everything except complete story paragraphs and their inline links."""
    if not story.startswith("<p>") or not story.endswith("</p>"):
        return ""
    parts = re.split(r"</p>\s*<p>", story[3:-4])
    if any(re.search(r"<(?!/?a(?:\s|>))", p) for p in parts):
        return ""
    return "\n".join(" ".join(strip_html(p).split()) for p in parts)


def espn_package(page, header, ident, tip, heading, captured, story):
    """Verify the date, byline and full visible story against the archived preview record."""
    fields = re.findall(r'espn\.gamepackage\.(gameId|type|timestamp|status) = "([^"]+)"', page)
    expected = [("gameId", ident), ("type", "preview"), ("timestamp", tip.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")),
                ("status", "pre")]
    marker = "espn.gamepackage.data = "
    if fields != expected or page.count(marker) != 1:
        return
    try:
        package, _ = json.JSONDecoder().raw_decode(page.partition(marker)[2])
        item = package["article"]
        published, revised = stamp(item["published"]), stamp(item["lastModified"])
    except (KeyError, ValueError, TypeError, AttributeError):
        return
    times = re.findall(r'<span class="timestamp" data-behavior="date_time" data-date="([^"]+)">', header)
    if not isinstance(item.get("story"), str):
        return
    # Some editions display the syndicator up top and credit the writer below.
    # Both copies must carry the same credit and match in full before trimming.
    source = item.get("source")
    publisher = {"STATS LLC": "STATS", "Field Level Media": "Field Level Media",
                 "Data Skrive": "Data Skrive"}.get(source)
    signed = story.endswith("<p>--Field Level Media</p>") and item["story"].endswith("\n\n--Field Level Media")
    plain = strip_html(item["story"])
    if source == "Associated Press" and signed:
        publisher = "Field Level Media"
    elif source == "HERO Sports" and re.search(
            r"The Associated Press created this story using technology provided by Data Skrive "
            r"and data from Sportradar ?\.$", " ".join(plain.split())):
        publisher = "Data Skrive"
    # The capsule template displays publication, as do some signed wire stories.
    # Gate availability on both clocks regardless of the displayed one.
    displayed = {published} if publisher == "Data Skrive" else {max(published, revised)}
    if source == "Field Level Media" and signed:
        displayed.add(published)
    byline = f'<li><div class="author"><span>{source} </span></div></li>'
    authors = re.findall(r'<ul class="authors">(.*?)</ul>', header)
    if (item.get("type") != "Preview" or item.get("gameId") != ident or item.get("headline") != heading
            or not publisher
            or authors != [byline] and not (publisher == "STATS" and authors == [""])
            or len(times) != 1 or stamp(times[0]) not in displayed
            or min(published, revised) < captured - timedelta(hours=48) or max(published, revised) > captured):
        return
    if plain and plain.split() == strip_html(story).split():
        return publisher, story.removesuffix("<p>--Field Level Media</p>"), (published, max(published, revised))


def espn_article(page, game, ident, title, captured, before=None):
    """The 2015 redesign moved the wire story inside an article alongside a score feed."""
    tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
    heading = "-".join(stats_names(game)) + " Preview"
    dated = f'{" vs. ".join(stats_names(game))} - Game Preview - {tip:%B} {tip.day}, {tip.year} - ESPN'
    if page.count('<article class="article"') != 1:
        return
    article, end, _ = page.partition('<article class="article"')[2].partition('<footer class="article-footer">')
    start = (rf' data-id="(?:nbaid{ident}|\d+)" data-behavior="story_scroll story_progress" '
             rf'data-src="/nba/preview\?gameId={ident}">')
    times = re.findall(r'<div class="dateWrapper" +data-behavior="date_time" data-date="([^"]+)">'
                       r'(?:<span class="date" data-dateFormat="date8">([^<]+)</span> - )?'
                       r'<span class="time" data-dateFormat="time1">([^<]+)</span></div>', article)
    headlines = re.findall(r'<header class="article-header"><h1>([^<]+)</h1>', article)
    if not end or not re.match(start, article) or len(headlines) != 1:
        return
    block = article.partition('<div class="article-body">')[2]
    header, sep, body = block.partition("<p>")
    authors = re.findall(r'<ul class="authors">(.*?)</ul>', header)
    if not sep or not header.rstrip().endswith("</li></ul>") or not re.search(r"</p>\s*</div>\s*$", body):
        return
    story = "<p>" + body.strip().removesuffix("</div>").rstrip()
    stats = ['<li><div class="author"><span>STATS LLC </span></div></li>']
    if title == dated and not times:
        # Only an empty ad slot is allowed between complete paragraphs.
        slot = (r'</p><(article|div) class="ad-300"><div class="ad-center"><div class="ad-slot ad-slot-incontent2 '
                r'ad-wrapper" data-slot-type="incontent2" data-slot-kvps="pos=incontent2" data-independent="true">'
                r'</div></div></\1><p>')
        story = re.sub(slot, "</p><p>", story)
        return espn_package(page, header, ident, tip, headlines[0], captured, story)
    if (headlines != [heading] or title not in (heading, f'{game["away_team"]} vs {game["home_team"]} - Preview')
            or len(times) != 1 or article.count('class="dateWrapper"') != 1):
        return
    utc_tip, day, label = times[0]
    if utc_tip != tip.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") or day and day != f"{tip.month}/{tip.day}":
        return
    if label != tip.strftime("%-I:%M %p ET"):
        # Some 2015 STATS boxes print the Pacific clock with a literal
        # "null" for the zone. Require the exact UTC tip above and both
        # teams' entering records in the credited story itself.
        if authors != stats or not before or label != tip.astimezone(TIP_ZONES["P"]).strftime("%-I:%M %p null"):
            return
        text = strip_html(story)
        if any(named_records(game, side, text) != [before.get((game["game_id"], side))] for side in SIDES):
            return
    if authors == stats:
        return "STATS", story, None
    if authors == [""] and story.startswith("<p>(AP) -- "):
        return "Associated Press", story, None


def espn_legacy_story(page, game, title):
    day = date.fromisoformat(game["game_date_et"])
    expected = f'{game["away_team"]} vs. {game["home_team"]} - Preview - {day:%B %d, %Y} - ESPN'
    heading = "-".join(stats_names(game)) + "&nbsp;Preview"
    # The sole double-wrapped paragraph block ends before the recommendations.
    if title != expected or page.count("<p><p>") != 1:
        return
    head, _, rest = page.partition("<p><p>")
    if re.findall(r"<h2>([^<]+)</h2>", head) != [heading]:
        return
    story, _, tail = rest.partition("</p></p>")
    if not tail.lstrip().startswith(('</div><div class="bg-opaque mod-outbrain ', '<!-- begin sp links -->')):
        return
    # Some January 2015 pages insert the video player between the byline and text.
    _, credit, media = head.rpartition('<cite class="source">STATS LLC</cite></div></div>')
    video = (media.startswith('<div class="mod-inline video-player ')
             and re.search(r"espn\.video\.embeded\.play\(\);\s*</script>\s*$", media))
    if credit and (not media or video):
        return "STATS", "<p>" + story + "</p>", None
    if re.match(r"^(?:[A-Z .,'-]+ )?\(AP\) -- ", story):
        return "Associated Press", "<p>" + story + "</p>", None
    if ('<cite' not in head and '<meta property="og:site_name" content="ESPN.com">' in head
            and '<div class="bg-opaque mod-outbrain ' in tail):
        return "ESPN", "<p>" + story + "</p>", None


def espn_wire_preview(raw, meta, fixtures, before=None):
    """Isolate the pregame article, never the scores or related stories on its page."""
    url = meta["url"]
    key = ESPN_PREVIEW.fullmatch(url)
    if not key or not (meta.get("replay_url") or meta.get("warc_url")):
        return
    ident = key[1] or key[2]
    captured, evidence = preview_receipt(raw, meta)
    # The fixture index includes the three days before cutoff. Use the
    # preceding hour for a pregame capture that crossed midnight UTC.
    day = (captured - timedelta(hours=1)).date()
    games = [(c, g) for c, g in fixtures.get(day, ()) if g["game_id"] == "espn:" + ident
             and captured < stamp(g["scheduled_start_utc"]) and c <= captured + timedelta(hours=48)]
    if len(games) != 1 or captured > stamp(meta["retrieved_at_utc"]):
        return
    (cutoff, game), = games
    body = gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw
    encoding = "utf-8" if b"charset=utf-8" in body.lower() else "cp1252"
    # A few legacy pages declare UTF-8 but use a Windows ellipsis as
    # their only non-ASCII byte. Do not reinterpret mixed multibyte text.
    if b"\x85" in body and body.replace(b"\x85", b"").isascii():
        encoding = "cp1252"
    page = body.decode(encoding, errors="replace")
    page = page.replace('<article class="article " ', '<article class="article" ')
    canonical = re.findall(r'<link rel="canonical" href="([^"]+)"', page)
    titles = re.findall(r"<title>([^<]+)</title>", page.replace("Los Angeles Clippers", "LA Clippers"))
    slug = "-vs-".join(game[s + "_team"].replace("LA Clippers", "Los Angeles Clippers").lower().replace(" ", "-")
                       for s in ("away", "home"))
    if (len(titles) != 1 or len(canonical) != 1 or not (link := ESPN_PREVIEW.fullmatch(canonical[0]))
            or (link[1] or link[2]) != ident or any(k[3] and k[3] != slug for k in (key, link))):
        return
    title, = titles
    section = (espn_article(page, game, ident, title, captured, before) if '<article class="article"' in page
               else espn_legacy_story(page, game, title))
    if not section:
        return
    publisher, story, clocks = section
    published, revised = clocks or (None, None)
    available = captured
    if captured > cutoff:
        # Only the separately timestamped, fully matched pregame article
        # can establish availability independently of the page capture.
        if revised is None or revised > cutoff:
            return
        available, evidence = revised, "publisher_revision"
    # Name links often end immediately before a possessive or punctuation.
    text = wire_paragraphs(re.sub(r"</?a\b[^>]*>", "", story))
    if publisher == "Data Skrive":
        text = capsule_text(" ".join(text.split()))
        if (not before or "The Associated Press created this story" not in text
                or "\ufffd" in text or PICKS.search(text) or PROMO.search(text)):
            return
        row = dict(publisher="Associated Press", evidence=evidence, available_utc=available, published_utc=published,
                   url=url, article_id=url, title=title, text=text)
        return ap_capsule((game, row), before)
    if publisher == "Associated Press":
        text = text.partition("\n---\nFollow ")[0]
    review = meta.get("review")
    if review or publisher == "ESPN":
        # Unsigned previews and edited selections require corroboration
        # from both teams' previous games and a pinned paragraph review.
        if not review or review["game_id"] != game["game_id"] or not before:
            return
        lines = text.splitlines()
        text = reviewed_paragraphs(lines, review, title, wire=True)
        if not text or review["paragraphs"] != len(lines):
            return
        for side in SIDES:
            record = before[game["game_id"], side]
            printed = named_records(game, side, text)
            if ((publisher == "ESPN" and not printed) or any(r != record for r in printed)
                    or not prior_game_evidence(game, game[side + "_abbr"], record, text, fixtures, available)):
                return
    check = wire_screen_text(text)
    # With a dated package, the bylined story is also verified in full against its game ID.
    if team_mentions(game, text if published else text[:1500]) != 2:
        # An AP feature can open with a long interview with the hosts.
        # Require the visit on the scheduled weekday and both entering records.
        weekday = date.fromisoformat(game["game_date_et"]).strftime("%A")
        if (publisher != "Associated Press" or not before or not re.search(rf"\bvisits {weekday}\b", text)
                or any(named_records(game, s, text) != [before[game["game_id"], s]] for s in SIDES)):
            return
    if "\ufffd" in text or PICKS.search(check) or PROMO.search(check) or not FORWARD.search(text):
        return
    return game, dict(publisher=publisher, evidence=evidence, available_utc=available, published_utc=published,
                      url=url, article_id=url, title=title, text=text)


def cbs_wire_preview(page, url, game, captured, evidence):
    """Replay a signed pregame wire story from a GameTracker page that also hosts live scores."""
    tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
    title = (f'{game["away_team"]} vs. {game["home_team"]} Live Score and Stats - '
             f'{tip:%B} {tip.day}, {tip.year} Gametracker - CBSSports.com')
    times = re.findall(r"""<div class="gametime" data-format-datetime='{"value": "(\d+)", "format": "h:mmA"}'>""", page)
    if (times != [str(int(tip.timestamp()))] or re.findall(r'<link rel="canonical" href="([^"]+)">', page) != [url]
            or re.findall(r"<title>([^<]+)</title>", page.replace("Los Angeles Clippers", "LA Clippers")) != [title]
            or page.count('id="preview-container"') != 1):
        return
    container = page.partition('id="preview-container"')[2].partition('id="recap-container"')[0]
    header, sep, story = container.partition("<p>")
    headlines = re.findall(r'<h1 class="article-headline">([^<]+)</h1>', header)
    dates = re.findall(r'<li class="date-published" data-timestamp="(\d{10})">([^<]+)</li>', header)
    credits = re.findall(r'<li class="author-name">\s*<span>\s*([^<]+?)\s*</span>', header)
    if (not sep or len(headlines) != 1 or len(dates) != 1 or "\ufffd" in container
            or credits not in (["FLM"], ["STATS TSX"])
            or not re.search(r'<div class="(?:article article-main-body|Article-bodyContent)">\s*$', header)):
        return
    published = datetime.fromtimestamp(int(dates[0][0]), UTC)
    if (not captured - timedelta(hours=48) <= published <= captured
            or published.astimezone(ET).strftime("%b %d, %Y") != dates[0][1]):
        return
    publisher = "Field Level Media" if credits == ["FLM"] else "STATS TSX"
    if publisher == "Field Level Media":
        ending = (r'<p>-{1,2}Field Level Media</p>\s*(?:<p><i>|<div class="shortcode marker">\s*'
                  r'<p class="StatsincCopyright">)' rf'\s*Copyright {tip.year} (?:by )?STATS LLC and Associated Press\.')
    else:
        ending = rf'<p><i>Copyright {tip.year} by STATS\.'
    sections = re.split(ending, "<p>" + story)
    if len(sections) != 2:
        return
    # Ignore only empty ad slots. Require intact paragraphs through the wire footer.
    body = re.sub(r'<div [^>]*class="(?:ad-pos-div|ad-pos-inline|ad-gambling-partner )"[^>]*>\s*</div>', "", sections[0])
    body = re.sub(r'<div class="GamblingPartnerAd"[^>]*>\s*</div>', "", body)
    text = wire_paragraphs(body.strip())
    # Omit hypothetical postgame records regardless of which team actually won.
    projected = r"\bA (?:win|loss) against [^.\n]+ would place [^.\n]+ at \d{1,2}-\d{1,2}\.$"
    text = "\n".join(p for p in text.splitlines() if not re.search(projected, p))
    if team_mentions(game, text[:1500]) != 2 or not FORWARD.search(text):
        return
    return game, dict(publisher=publisher, evidence=evidence, available_utc=captured, published_utc=published,
                      url=url, article_id=url, title=html.unescape(headlines[0]), text=text)


def cbs_preview(raw, meta, fixtures):
    """Keep the signed story from a pre-cutoff GameTracker capture, excluding the rest of the page."""
    url = meta["url"]
    key = CBS_PREVIEW.fullmatch(url)
    if not key or meta.get("review") or not (meta.get("replay_url") or meta.get("warc_url")):
        return
    captured, evidence = preview_receipt(raw, meta)
    if captured > stamp(meta["retrieved_at_utc"]):
        return
    teams = [CBS_TEAMS.get(code, code) for code in key.groups()[2:]]
    games = [g for cutoff, g in fixtures.get(captured.date(), ())
             if captured <= cutoff <= captured + timedelta(hours=48)
             and g["game_date_et"].replace("-", "") == key[2]
             and [g["away_abbr"], g["home_abbr"]] == teams]
    if len(games) != 1:
        return
    game, = games
    local = stamp(game["scheduled_start_utc"]).astimezone(ET)
    # The older site declares ISO-8859-1 and uses Windows punctuation.
    body = gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw
    if url.endswith("/"):
        return cbs_wire_preview(body.decode("utf-8", errors="replace"), url, game, captured, evidence)
    page = body.decode("cp1252")
    title = f'NBA Preview - {game["away_team"]} at {game["home_team"]} - {local:%b %d, %Y} - CBSSports.com'
    clock = local.strftime("%I:%M %p %Z").replace("PM", "P.M.").replace("AM", "A.M.")
    clocks = re.findall(r'<time class="gameTime"><b>Time:</b> ([^<]+)</time>', page)
    if (re.findall(r"<title>([^<]+?)\s*</title>", page.replace("Los Angeles Clippers", "LA Clippers")) != [title]
            or page.count('<div class="storyCopy"') != 1):
        return
    if clocks == [clock]:
        match = re.search(r'<div class="storyCopy"(?: itemprop="articleBody")?>\s*'
                          rf'<!-- T\d+ for {re.escape(key[1])} -->\s*(.*?)</div>\s*</div>\s*'
                          rf'<i>Copyright {local.year} by STATS LLC\.', page, re.S)
    elif clocks == [local.strftime("%I:%M %p %Z").lstrip("0")]:
        # This layout places the identifier in the page metadata and the
        # copyright in the last paragraph of the same story container.
        canonical = url.replace(":80/", "/")
        if (re.findall(r'<link rel="canonical" href="([^"]+)"', page) != [canonical]
                or re.findall(r'<meta property="og:url" content="([^"]+)"', page) != [canonical]
                or re.findall(r'<meta name="vr:content_id" content="([^"]+)"', page) != [key[1]]):
            return
        match = re.search(r'<div class="storyCopy" itemprop="articleBody">\s*(.*?)'
                          rf'<p><(i|em)>Copyright {local.year} by STATS LLC\.[^<]*</\2></p></div>', page, re.S)
    else:
        return
    if not match:
        return
    # Some names carry two nested player links. Keep only the visible
    # name, never the feed's IDs. Reject any other markup in the story.
    story = match[1].strip()
    for _ in range(2):
        story = re.sub(r'<(team|player) idref="\d+">([^<>]+)</\1>', r"\2", story)
    text = wire_paragraphs(story)
    if team_mentions(game, text) != 2:
        return
    return game, dict(publisher="STATS", evidence=evidence, available_utc=captured, published_utc=None,
                      url=url, article_id=url, title=title, text=text)


def stats_story(block, game):
    """Isolate a separately dated story when the archive also supplies a game status panel."""
    head, marker, story = block.partition('<p class="shsHeadline">')
    panel = head.strip()
    final = panel.startswith("<!--FINAL-->")
    # Some preview URLs have only a game code. The panel's box score link
    # must independently identify the scheduled visitors and hosts.
    day = game["game_date_et"].replace("-", "")
    home, away = STATS_TEAMS[game["home_abbr"]], STATS_TEAMS[game["away_abbr"]]
    link = f"{day}{home:02d}&home={home}&vis={away}" + ("&final=true" if final else "")
    if (not marker or not panel.removeprefix("<!--FINAL-->").startswith('<div id="shsMastheadScoreboard">')
            or not panel.endswith("</ul></div></div>") or panel.count('class="shsLiveNav"') != 1
            or re.findall(r'<a href="/nba/boxscore\.asp\?gamecode=([^"]+)">', html.unescape(panel)) != [link]
            or "shsParagraph" in head or "shsStoryDate" in head):
        return
    # The dated body is a contiguous sequence of plain, numbered paragraphs
    # terminating at shsStoryDate. No scoreboard elements may occur within it.
    start = story.find('<p class="shsParagraph1"')
    if start < 0 or "shsParagraph" in story[:start]:
        return
    if not re.fullmatch(r'(?:<p class="shsParagraph\d+" style="">[^<]+</p>\s*)+', story[start:]):
        return
    return marker + story


def stats_column(game, title, text, review):
    """Verify a descriptive headline using the dated lead, separate from the game widget."""
    if game["season"] < 2016 or review.get("headline") != title:
        return False
    named = team_mentions(game, title)
    opening = text[:800]
    lines = opening.splitlines()
    weekday = date.fromisoformat(game["game_date_et"]).strftime("%A")
    if named == 1:
        passage = review.get("passage")
        return bool(passage in lines and team_mentions(game, passage) == 2 and weekday in passage
                    and all(fixture_sentence(game, game[s + "_abbr"], passage, False) for s in SIDES))
    if named != 2:
        return False
    if any(fixture_sentence(game, game[s + "_abbr"], opening, False) for s in SIDES):
        return True
    for line in lines:
        if weekday not in line:
            continue
        if (team_mentions(game, lines[0]) == 2
                and re.search(r"\b(?:they square off|face each other) at the\b", line)):
            return True
        if text.endswith("\n--Field Level Media"):
            if team_mentions(game, line) == 2 and re.search(r"\b(?:will|visiting)\b", line):
                return True
            if (line == lines[0] and len(lines) > 1 and team_mentions(game, lines[1]) == 2
                    and re.search(r"\bwhen they host\b", lines[1])):
                return True
    return False


def yahoo_story(page, key, captured, fixtures, review=None, before=None):
    """Check the game's byline against the update printed below the STATS story."""
    page = " ".join(page.split())
    url = key[0]
    game_url = url.partition("&")[0].replace(":80/", "/")
    canonical = re.findall(r'<link rel="canonical" href="([^"]+)"', page)
    titles = re.findall(r"<title>([^<]+ Preview) - NBA - Yahoo!? Sports</title>", page)
    bylines = re.findall(
        r'id="ysp-reg-gamenews-byline"> <div class="bd"> <cite>'
        r'(?:By [A-Z .\'-]+, STATS (?:Writer|Editor)|[A-Z .\'-]+ \(STATS Writer\))</cite> '
        r'<span>([^<]+)</span> <span>Tipoff: ([^<]+)</span>', page)
    clocks = re.findall(r'<div class="foot"> <div class="updated">Updated ([^<]+)</div>', page)
    if (len(bylines) != 1 or clocks != [bylines[0][0]] or page.count('<div id="copy">') != 1
            or page.count('id="ysp-reg-gamenews-byline"') != 1 or len(canonical) != 1):
        return
    issued, listing = bylines[0]
    try:
        game_day = datetime.strptime(key[1], "%Y%m%d")
    except ValueError:
        return
    day = game_day.date()
    if review:
        prior = day - timedelta(days=1)
        # Even at UTC-12 the entire printed revision day has elapsed.
        start = available = game_day.replace(hour=12, tzinfo=UTC)
        if issued != f"{prior:%A, %b} {prior.day}, {prior.year}" or review.get("update_day") != prior.isoformat():
            return
        if re.findall(r'<meta property="og:url" content="([^"]+)"', page) != canonical:
            return
        labels = re.findall(r'<meta property="og:title" content="([^"]+)"', page)
        if not titles and "<title>NBA - Yahoo Sports</title>" in page and len(labels) == 1:
            slug = labels[0].lower().replace(" ", "-")
            if not re.fullmatch(r"http://sports\.yahoo\.com/news/" + re.escape(slug) + r"-\d{9}--nba\.html",
                                canonical[0]):
                return
        elif labels != titles or canonical != [game_url]:
            return
        titles = labels
    else:
        try:
            posted = datetime.strptime(issued[:-4] + f" {day.year}", "%b %d, %I:%M %p %Y").replace(tzinfo=ET, fold=1)
        except ValueError:
            return
        if issued[-3:] != posted.tzname() or canonical != [game_url]:
            return
        start = posted.astimezone(UTC)
        available = start.replace(second=59, microsecond=999999)
    if len(titles) != 1:
        return
    # A postgame photo carousel or an ad can sit between story paragraphs.
    body, end, _ = page.partition('<div id="copy"> <div class="body_copy"> ')[2].partition(' <div class="foot">')
    if not end or "\ufffd" in body:
        return
    body = re.sub(r'<div id="sidebar"> <div id="leadphoto">(?:(?!<p[ >]).)*?</div> </div> (?=<p>)', "", body)
    body = re.sub(r'<div id="sidebar"> <div class="skinny"> </div> <div id="sky"> <!-- ESI ad insert: SKY-->'
                  r'(?:(?!<p[ >]).)*?<!-- ESI ad insert finished --></div> </div> (?=<p>)', "", body)
    text = wire_paragraphs(body.replace("<p></p> ", ""))
    if not text:
        return
    row = published_story(fixtures, captured, start, available, "STATS", url, url, titles[0], text)
    if not row:
        return
    game, story = row
    tip = stamp(game["scheduled_start_utc"]).astimezone(ET)
    if (tip.date() != day or int(key[2]) != STATS_TEAMS[game["home_abbr"]]
            or listing.casefold() != tip.strftime("%-I:%M %p %Z %a %b %-d, %Y").casefold()
            or titles[0] != "-".join(stats_names(game)) + " Preview"):
        return
    if review:
        names = f'{game["away_team"]}-{game["home_team"]}'.lower().replace(" ", "-")
        boxes = re.findall(r'href="http://sports\.yahoo\.com/nba/([^"]+)/" >Box Score</a>', page)
        if (boxes != [f"{names}-{key[1]}{key[2]}"]
                or review.get("game_id") != game["game_id"] or review.get("text_sha256") != digest(text.encode())
                or len(text.split()) < 230 or not msn_fixture(game, "", text, before or {})):
            return
        return game, dict(story, evidence="publisher_date_bound", published_utc=None)
    return row


def stats_preview(raw, meta, fixtures, before=None):
    """Syndicated STATS matchup pages contain a dated story and a separate scouting list."""
    url = meta["url"]
    key, yahoo = STATS_GAME.fullmatch(url), YAHOO_GAME.fullmatch(url)
    if not (key or yahoo) or not (meta.get("replay_url") or meta.get("warc_url")):
        return
    captured, evidence = preview_receipt(raw, meta)
    if captured > stamp(meta["retrieved_at_utc"]):
        return
    # Some archived responses retain the original HTTP content encoding.
    # The NBC footer sometimes uses a Latin-1 copyright symbol. Require
    # intact UTF-8 inside the preview, irrespective of the footer encoding.
    page = (gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw).decode(errors="replace")
    if yahoo:
        return yahoo_story(page, yahoo, captured, fixtures, meta.get("review"), before)
    blocks = re.findall(r'<div id="shsPreview">(.*?)<p id="shsStoryDate">Updated ([^<]+)</p>', page, re.S)
    if len(blocks) != 1 or "\ufffd" in blocks[0][0]:
        return
    block, updated = blocks[0]
    title = re.findall(r'<p class="shsHeadline">([^<]+)</p>', block)
    scouting = block.partition('<div class="shsHeadlineList">')[0]
    matchup = re.findall(r"<h2>([^<]+)</h2>", scouting)
    if len(title) != 1:
        return
    review = meta.get("review") or {}
    available = captured
    if review.get("update_day"):
        # A prior-day revision has ended everywhere by noon UTC on game day
        # (UTC-12 is the last offset). This is an upper bound, never an issue time.
        available = datetime.strptime(key[1], "%Y%m%d").replace(hour=12, tzinfo=UTC)
        prior = available.date() - timedelta(days=1)
        if (available > captured or prior.isoformat() != review["update_day"]
                or not (key[3] or review.get("story_only"))
                or updated != f"{prior:%B} {prior.day}, {prior.year}"):
            return
        evidence = "publisher_date_bound"
    elif url.endswith("&final=true"):
        return
    games = [g for cutoff, g in fixtures.get(available.date(), ())
             if available <= cutoff <= available + timedelta(hours=48)
             and g["game_date_et"].replace("-", "") == key[1]
             and STATS_TEAMS[g["home_abbr"]] == int(key[2])]
    if len(games) != 1:
        return
    game = games[0]
    if key[3] and (int(key[3]) != int(key[2]) or int(key[4]) != STATS_TEAMS[game["away_abbr"]]):
        return
    if review.get("story_only"):
        if evidence != "publisher_date_bound" or review["story_only"] is not True:
            return
        block = stats_story(block, game)
        if not block:
            return
    # Editions without a scouting list omit its heading. Verify ordered
    # nicknames and the team IDs from the URL or the checked panel.
    labels = re.findall(r"<!--TITLE TEAMS: ([^<>]+)-->", page)
    if labels:
        if labels != [" v ".join(stats_names(game))]:
            return
    if matchup:
        if (len(matchup) != 1 or matchup[0].replace("Los Angeles Clippers", "LA Clippers")
                != f'{game["away_team"]} at {game["home_team"]}'):
            return
    elif not (key[3] or review.get("story_only")):
        return
    day = date.fromisoformat(game["game_date_et"])
    if updated not in {f"{d:%B} {d.day}, {d.year}" for d in (day, day - timedelta(days=1))}:
        return
    notes = re.findall(r'<li class="shsBullet shsBullet\d+">(.*?)</li>', scouting, re.S)
    paragraphs = re.findall(r'<p class="shsParagraph\d+"[^>]*>(.*?)</p>', block, re.S)
    # A few pre-tip editions omit the team comment or name only one
    # team in the headline. Verify the story independently in those cases.
    named = team_mentions(game, title[0])
    incomplete = not matchup and (not labels or named != 2)
    if evidence == "publisher_date_bound" or incomplete:
        numbers = re.findall(r'<p class="shsParagraph(\d+)"', block)
        text = "\n".join(" ".join(strip_html(p).split()) for p in paragraphs)
        if (re.search(r"<!--FINAL-->|shs(?:Masthead|Recap|Scoreboard|BoxScore)", block, re.I)
                or numbers != [str(i + 1) for i in range(len(paragraphs))]
                or len(text.split()) < 230 or not FORWARD.search(text)
                or not msn_fixture(game, "", text, before or {}, fixtures, available)):
            return
        notes = []
    if evidence == "publisher_date_bound":
        # A link ending in final=true requires a pinned prior-day edition.
        names = stats_names(game)
        # Early AP editions include a city dateline before the credit.
        ap = (title[0] == "-".join(names) + " Preview"
              and re.match(r"^(?:[A-Z][A-Z .'\-]+(?:, [A-Z][a-z]+\.)? )?\(AP\) --? ", text))
        if (review.get("game_id") != game["game_id"] or review.get("text_sha256") != digest(text.encode())
                or not labels or not (ap or stats_column(game, title[0], text, review))):
            return
    elif incomplete:
        # Require either the ordered team comment with one team in the
        # title or a two-team title plus a dated matchup in the lead.
        if review or not named:
            return
        if not labels and (named != 2 or not fixture_sentence(game, game["home_abbr"], text[:800], False)):
            return
    elif review:
        # The separate scouting list can quote records from other seasons.
        # A reviewed story-only selection starts at the complete opening paragraph.
        if (not paragraphs or review.get("game_id") != game["game_id"]
                or review.get("passage") != " ".join(strip_html(paragraphs[0]).split())
                or team_mentions(game, review["passage"]) != 2):
            raise ValueError("STATS article selection differs from its reviewed opening")
        notes = []
    text = "\n".join(" ".join(strip_html(p).split()) for p in notes + paragraphs)
    if not paragraphs or team_mentions(game, text[:1200]) != 2:
        return
    return game, dict(publisher="STATS", evidence=evidence, available_utc=available, published_utc=None,
                      url=url, article_id=url, title=html.unescape(title[0]), text=text)


def archived_preview(raw, meta, game):
    """The old game page held several tabs. Keep only the pre-tip preview paragraphs."""
    if not game or not (meta.get("replay_url") or meta.get("warc_url")):
        return
    url = meta["url"]
    captured, evidence = preview_receipt(raw, meta)
    if captured > stamp(meta["retrieved_at_utc"]) or captured >= stamp(game["scheduled_start_utc"]):
        return
    page = raw.decode()
    day = date.fromisoformat(game["game_date_et"])
    header = re.search(r"<title>([^<]+?) - ([A-Za-z]+ \d{1,2}, \d{4}) - Game Preview,", page)
    if (not header or team_mentions(game, header[1]) != 2
            or header[2] != f"{day:%B} {day.day}, {day.year}"):
        return
    tabs = re.findall(r'<div id="nbaGIPreview">(.*?)</div>', page, re.S)
    if len(tabs) != 1:
        return
    title = re.match(r"<h3>([^<]+ Preview)</h3>", tabs[0])
    if not title or team_mentions(game, title[1]) != 2:
        return
    paragraphs = re.findall(r"<p>(.*?)</p>", tabs[0], re.S)
    text = "\n".join(" ".join(strip_html(p).split()) for p in paragraphs)
    if team_mentions(game, text[:1200]) != 2:
        return
    return game, dict(publisher="NBA.com", evidence=evidence, available_utc=captured, published_utc=None,
                      url=url, article_id=url, title=title[1], text=text)


def league_story(raw, meta, codes):
    """Read only the story from the pre-tip state. Ignore scoreboards and other page content."""
    url = meta["url"]
    if legacy := LEGACY_GAME.fullmatch(url):
        code = legacy[1]
        # In 2012–13 the NBA used NOH. The schedule keeps the franchise code NOP.
        if "/NOH" in code or code.endswith("NOH"):
            game = codes.get(code.replace("NOH", NBA_ABBR["NOH"]))
            side = "away" if "/NOH" in code else "home"
            if not game or game["season"] != 2012 or game[side + "_team"] != "New Orleans Hornets":
                return
        else:
            game = codes.get(code)
        return archived_preview(raw, meta, game)
    match = GAME.fullmatch(url)
    if not match or meta.get("resolved_url", url) != url:
        return
    page = league_page(raw)
    state, story = page.get("game") or {}, page.get("story") or {}
    game = codes.get(state.get("gameCode"))
    if (not game or state["gameId"] != match[3] or state["gameStatus"] != 1 or story.get("storyType") != "preview"
            or stamp(state["gameTimeUTC"]) != stamp(game["scheduled_start_utc"])):
        return
    for i, side in enumerate(SIDES, 1):
        team = state[side + "Team"]
        if team["score"] != 0 or team["teamTricode"] != game[side + "_abbr"]:
            return
        if match[i] and match[i].upper() != team["teamTricode"]:
            return
    available, evidence = preview_receipt(raw, meta)
    text = "\n".join(s.strip() for s in story["content"] if s.strip())
    if available > stamp(meta["retrieved_at_utc"]) or team_mentions(game, text[:1200]) != 2:
        return
    return game, dict(publisher="NBA.com", evidence=evidence, available_utc=available, published_utc=None,
                      url=url, article_id=state["gameId"], title=story["header"]["headline"], text=text)


def availability_report(row):
    """A matchup injury report can discuss absences without using box-score terms."""
    if row["publisher"] == "Sactown Sports":
        headline = r"\binjury report\b"
        terms = r"\b(?:injury|soreness|ankle|tightness|fracture)\b"
    elif row["publisher"] == "On SI":
        headline = r"\b(?:rule out|injury report)\b"
        terms = r"\b(?:injury|injuries|sprain|strain)\b"
    elif row["publisher"] == "All Heart in Hoop City":
        return (bool(re.search(r"\bstarting in [A-Z][\w-]+[’']s place\b", row["text"]))
                and bool(re.search(r"\b(?:knee|ankle|foot|injury)\b", row["text"], re.I))
                and "missing" in row["text"].lower())
    elif row["publisher"] == "NBC Sports":
        headline = r"\b(?:plays?|suit up|starts?|returns?|probable|questionable)\b"
        terms = r"\b(?:injury|injuries|sprain|strain|sore|soreness|ankle|knee|foot)\b"
    else:
        return False
    return (bool(re.search(headline, row["title"], re.I))
            and bool(re.search(r"\b(?:questionable|doubtful|probable)\b", row["text"], re.I))
            and len(re.findall(terms, row["text"], re.I)) >= 3)


def preview_rows(games, config, syndicated=()):
    columns = {DENVER: denver_story, HEAT: heat_story, LAST_WORD: last_word_story, GOTHAM: gotham_story,
               HEAVY: heavy_story, ON_SI: on_si_story, ESSENTIALLY: essentially_story, BROOKLYN: brooklyn_story,
               ROCKETS_FUEL: rockets_story, STRICKLAND: strickland_story, OREGON: oregon_story,
               NBC: nbc_story, CHRON: chronicle_story, SFGATE: chronicle_story}
    fixtures, codes = defaultdict(list), {}
    before = records_before((g for g in games if "home_score" in g), standings=True)
    for g in games:
        cutoff = cutoff_of(g, config)
        for offset in range(4):
            fixtures[cutoff.date() - timedelta(days=offset)].append((cutoff, g))
        codes[g["game_date_et"].replace("-", "") + "/" + g["away_abbr"] + g["home_abbr"]] = g
    found, texts = {}, {}
    for receipt in sorted(RAW.glob("*.json")):
        meta = json.loads(receipt.read_bytes())
        path = receipt.with_suffix(".gz")
        raw = gzip.decompress(path.read_bytes())
        if digest(raw) != meta["sha256"] or path.stem != meta["sha256"]:
            raise ValueError(f"Corrupt preview source {path}")
        received = stamp(meta["retrieved_at_utc"])
        kind = "wire"
        if meta["url"].startswith(FEED):
            reviews = meta.get("reviews", {})
            matches = (wire_game(item, received, fixtures, reviews.get(str(item["id"]))) for item in json.loads(raw))
        elif meta["url"].startswith(tuple(FOX_SECTIONS)):
            matches = [fox_story(raw, meta, fixtures, before, codes)]
        elif FOX_ARCHIVE.fullmatch(meta["url"]) or FOX_MSN.fullmatch(meta["url"]):
            article = archived_fox_story(raw, meta, fixtures, before)
            if article and article[1]["publisher"] == "FOX Sports":
                kind = "independent"
            matches = [article]
        elif meta["url"].startswith(DEVDISCOURSE):
            matches = [reuters_story(raw, meta, fixtures, before)]
        elif meta["url"].startswith(THE_SCORE):
            matches = [score_wire_story(raw, meta, fixtures, before)]
        elif meta["url"].startswith(GAZETTE):
            matches = [gazette_story(raw, meta, fixtures, before)]
        elif meta["url"].startswith(NIGERIAN_VOICE):
            matches = [nbf_story(raw, meta, fixtures)]
        elif ESPN_PREVIEW.fullmatch(meta["url"]):
            article = espn_wire_preview(raw, meta, fixtures, before)
            if article and article[1]["publisher"] == "ESPN":
                kind = "independent"
            matches = [article]
        elif CBS_PREVIEW.fullmatch(meta["url"]):
            matches = [cbs_preview(raw, meta, fixtures)]
        elif STATS_GAME.fullmatch(meta["url"]) or YAHOO_GAME.fullmatch(meta["url"]):
            matches = [stats_preview(raw, meta, fixtures, before)]
        elif meta["url"].startswith((FUBO, IHEART)):
            kind = "statistical"
            extract = radio_story if meta["url"].startswith(IHEART) else statistical_story
            matches = [extract(raw, meta, fixtures, before)]
        elif meta["url"].startswith(MAVS_BLOG):
            kind = "statistical"
            matches = [dallas_lineups(raw, meta, fixtures, before)]
        elif meta["url"].startswith((DOCS, GMS)):
            kind = "commercial_excerpt"
            extract = gms_preview if meta["url"].startswith(GMS) else docsports_article
            matches = [extract(raw, meta, fixtures, before)]
        elif meta["url"].startswith(tuple(WORDPRESS_FEEDS)):
            if meta["url"].startswith((MADDUX, BALLERS)):
                kind = "commercial_excerpt"
            elif not meta["url"].startswith(KAT_COUNTRY):
                kind = "independent"
            matches = wordpress_articles(raw, meta, fixtures, before)
        elif extract := next((fn for site, fn in columns.items() if meta["url"].startswith(site)), None):
            article = extract(raw, meta, fixtures, before)
            kind = "wire" if article and article[1]["publisher"] == "Field Level Media" else "independent"
            matches = [article]
        elif LOCAL.fullmatch(meta["url"]):
            kind = "independent"
            matches = [local_story(raw, meta, fixtures, before)]
            if matches[0] and meta.get("pages"):
                received = max(received, *(stamp(page["retrieved_at_utc"]) for page in meta["pages"]))
        else:
            kind = "league"
            matches = [league_story(raw, meta, codes)]
        for match in matches:
            if not match:
                continue
            game, row = match
            gid, text = game["game_id"], row["text"]
            cutoff = cutoff_of(game, config)
            if row["available_utc"] > cutoff or RESULT.search(text):
                continue
            if not SCOUTING.search(text) and not availability_report(row):
                continue
            if not prior_totals_match(game, text, games):
                continue
            if received > cutoff and row["evidence"] == "publisher_revision":
                revision = row["available_utc"]
                # The fixture index is keyed by cutoff, not tipoff.
                day = (revision - timedelta(minutes=config["cutoff_minutes"] + 90)).date()
                if premature_result(game, (g for _, g in fixtures.get(day, ())), before, text, revision, cutoff):
                    continue
            if not substantial_preview(game, row):
                if not reviewed_comparison(game, row, meta.get("review")):
                    continue
                kind = "statistical"
            if "home_score" in game:
                scored = dict(game, home_record_before=before[gid, "home"], away_record_before=before[gid, "away"])
                captured = row["evidence"] in {"archive", "common_crawl"}
                if (article_has_result(text, scored, check_attribution=captured)
                        or any(reports_final(game, game[s + "_abbr"], text) for s in SIDES)):
                    continue
            key = digest(text.encode())
            if texts.setdefault(key, gid) != gid:
                raise ValueError(f"Same story matched different games at {gid}")
            # Keep editorial coverage ahead of fallback statistical tables.
            tier = {"independent": 1, "statistical": 2, "commercial_excerpt": 3}.get(kind, 0)
            rank = (tier, row["evidence"] == "publisher_date_bound",
                    received > cutoff and row["evidence"] == "publisher_revision", kind != "league",
                    -row["available_utc"].timestamp(), received)
            if gid not in found or rank < found[gid][0]:
                reviewed = bool(meta.get("review")) or row["article_id"] in meta.get("reviews", {})
                found[gid] = rank, dict(game_id=gid, season=game["season"], away_abbr=game["away_abbr"],
                                        preview_kind=kind, reviewed=reviewed,
                                        home_abbr=game["home_abbr"], game_date_et=date.fromisoformat(game["game_date_et"]),
                                        cutoff_utc=cutoff, **row, text_sha256=key, raw_path=str(path.relative_to(ROOT)),
                                        source_sha256=meta["sha256"], retrieved_at_utc=received)
    # Team-site journals also contain attributed wire copies. Their own
    # article replay checks the team page, dates and exact selected text.
    # Use these only to fill games missing a direct or league preview.
    selected = {gid: row for gid, (_, row) in found.items()}
    fixtures_by_id = {g["game_id"]: g for g in games}
    for item in sorted(syndicated, key=lambda r: (-len(r["text"].split()), r["url"])):
        gid = item["game_id"]
        game = fixtures_by_id[gid]
        cutoff = cutoff_of(game, config)
        if item["available_utc"] > cutoff or ("home_score" not in game and item["retrieved_at_utc"] > cutoff):
            raise ValueError(f"Late syndicated preview for {gid}")
        if gid in selected and selected[gid]["preview_kind"] in ("league", "wire"):
            continue
        fields = ("publisher", "url", "title", "source_sha256", "raw_path", "published_utc",
                  "available_utc", "retrieved_at_utc")
        text = capsule_text(item["text"])
        selected[gid] = dict(game_id=gid, season=game["season"], away_abbr=game["away_abbr"],
                             home_abbr=game["home_abbr"], game_date_et=date.fromisoformat(game["game_date_et"]),
                             cutoff_utc=cutoff, preview_kind="wire", reviewed=False, evidence=item["evidence"], article_id=item["url"],
                             text=text, text_sha256=digest(text.encode()), **{k: item[k] for k in fields})
    return [dict(selected[g["game_id"]], schedule_scope=g.get("schedule_scope", "release"))
            for g in games if g["game_id"] in selected]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate", action="store_true", help="Compare all rows with original saved responses")
    mode.add_argument("--upcoming", action="store_true", help="Capture NBA previews for upcoming scheduled games")
    mode.add_argument("--after", type=stamp, help="Fetch publisher previews after this UTC timestamp")
    parser.add_argument("--before", type=stamp, help="Upper timestamp for --after (default now)")
    args = parser.parse_args()
    if args.before and (not args.after or args.after >= args.before):
        parser.error("--before requires an earlier --after")
    config = json.loads(CONFIG_PATH.read_text())
    games = schedule(config)
    RAW.mkdir(exist_ok=True, parents=True)
    with slate_lock(RAW):
        if args.after:
            collect_wire(args.after, args.before or datetime.now(UTC))
        elif args.upcoming:
            capture_upcoming(games, config)
        rows = preview_rows(games, config, articles(syndicated=True))
        if not rows:
            raise ValueError("No eligible preview sources")
        if args.validate:
            if pq.read_table(INDEX).to_pylist() != rows:
                raise ValueError("Matchup preview table differs from raw sources")
        else:
            write_table(INDEX, rows)
    print(len(rows), "games", dict(Counter(r["evidence"] for r in rows)))


if __name__ == "__main__":
    main()
