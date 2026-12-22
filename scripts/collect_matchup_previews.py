"""Collect and replay neutral pregame stories, once per game, separately from team notes."""
import argparse
import base64
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
import gzip
import hashlib
import html
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode

import pyarrow.parquet as pq

from capture_pregame_notes import DEST, fetch, preserve, slate_lock
from collect_notes_v2 import CONFIG_PATH, cutoff_of, records_before, strip_html, utc
from collect_pilot import ROOT, iso
from collect_recent_articles import RESULT, SCOUTING, archive_time, mentions_opponent, reports_final
from index_pregame_notes import articles, schedule
from nba_dataset import write_table
from notes_snapshot import digest, stamp
from postgame_screen import postgame_flags

RAW = ROOT / "data/raw/matchup_previews"
INDEX = DEST.parent / "matchup_previews.parquet"
WIRE = "https://fieldlevelmedia.com"
FEED = WIRE + "/wp-json/wp/v2/news?"
FOX = "https://www.foxsports.com/stories/nba/"
NBA = "https://www.nba.com"
GAME = re.compile(r"https://www\.nba\.com/game/(?:([a-z]{3})-vs-([a-z]{3})-)?(00[26]\d{7})(?:/preview)?/?")
LEGACY_GAME = re.compile(r"https?://www\.nba\.com(?::80)?/games/(20\d{6}/[A-Z]{6})/gameinfo\.html")
SIDES = ("away", "home")
FORWARD = re.compile(
    r"\b(?:will|when|look(?:s|ing)? (?:to|for)|hosts?|visits?|try|set to|aims?|faces?|meets?|travels?|"
    r"takes? on|welcomes?|seeks?|heads? to|plays?|chases?|attempts?|clash|hopes?|against|can|battle|"
    r"tip|square off|gets? (?:a|the)|awaits?|hoping|with a (?:win|victory)|oppose|matchup|opener|could|"
    r"out to|in search of|chance|must|season debut|rematch|continue|opponent|begin|are meeting)\b", re.I)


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


def league_page(raw):
    state = re.search(rb'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', raw, re.S)
    return json.loads(state[1])["props"]["pageProps"] if state else {}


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
        raw, _ = fetch(NBA + "/games?date=" + day)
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
            raw, meta = fetch(NBA + path + "/preview")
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


def fox_story(raw, meta, fixtures):
    """Preview slugs recur across seasons. Only use the story currently bound to that URL."""
    url = meta["url"]
    if not url.startswith(FOX) or meta["resolved_url"] != url:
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
    if (page["url"] != url or item["@id"] != url + "#article" or item["articleSection"] != "fs/nba"
            or item["mainEntityOfPage"]["@id"] != page["@id"]
            or any(page[k] != item[k] for k in ("datePublished", "dateModified"))):
        return
    title, text = item["headline"].strip(), item["articleBody"].strip()
    if not (title.lower().endswith(" preview") or "BOTTOM LINE:" in text[:350]):
        return
    return published_story(fixtures, stamp(meta["retrieved_at_utc"]), stamp(item["datePublished"]),
                           stamp(item["dateModified"]), "FOX Sports", url, item["@id"], title, text)


def published_story(fixtures, received, published, modified, publisher, url, article_id, title, text, review=None):
    """A later revision cannot move an article forward to a different game."""
    if not published <= modified <= received:
        return
    lead = text[:1700 if review else 1100]
    # In syndicated capsule previews, the two teams and venue precede the analysis.
    listing = lead.partition("BOTTOM LINE:")[0] if "BOTTOM LINE:" in lead[:350] else ""
    if not listing and not FORWARD.search(title + " " + lead):
        return
    options = []
    for cutoff, game in fixtures.get(published.date(), ()):
        if not timedelta() <= cutoff - published <= timedelta(hours=54):
            continue
        strength = team_mentions(game, listing or title)
        # A preview can mention the next game in passing. A two-team
        # headline or capsule must identify this exact matchup.
        if (listing or publisher == "FOX Sports") and strength != 2:
            continue
        if review and team_mentions(game, review["passage"]) == 2:
            strength = 2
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
    # Misclassified wire items need a reviewed, verbatim fixture passage in the lead.
    if review:
        quote = review["passage"]
        if (game["game_id"] != review["game_id"] or len(quote.split()) < 8
                or quote not in " ".join(lead.split()) or not FORWARD.search(quote)):
            raise ValueError(f"Preview review disagrees with article {article_id}")
    elif day.strftime("%A") not in (listing or lead) and not (day.month == 12 and day.day == 25 and "Christmas" in lead):
        return
    return game, dict(publisher=publisher, evidence="publisher_revision", available_utc=modified,
                      published_utc=published, url=url, article_id=article_id, title=title, text=text)


def archived_preview(raw, meta, game):
    """The old game page held several tabs. Keep only the pre-tip preview paragraphs."""
    if not game or not meta.get("replay_url"):
        return
    url = meta["url"]
    captured = archive_time(url, raw, meta)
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
    return game, dict(publisher="NBA.com", evidence="archive", available_utc=captured, published_utc=None,
                      url=url, article_id=url, title=title[1], text=text)


def league_story(raw, meta, codes):
    """Read only the story from the pre-tip state. Ignore scoreboards and other page content."""
    url = meta["url"]
    if legacy := LEGACY_GAME.fullmatch(url):
        return archived_preview(raw, meta, codes.get(legacy[1]))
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
    received = stamp(meta["retrieved_at_utc"])
    if "warc_url" in meta:
        available = stamp(meta["warc_date"])
        if (available != utc(meta["timestamp"]) or not meta["warc_url"].startswith("https://data.commoncrawl.org/crawl-data/")
                or base64.b32encode(hashlib.sha1(raw).digest()).decode() != meta["digest"] or meta["warc_truncated"]):
            raise ValueError("Invalid Common Crawl preview receipt")
        evidence = "common_crawl"
    elif "replay_url" in meta:
        available = archive_time(url, raw, meta)
        evidence = "archive"
    else:
        available, evidence = received, "captured"
    text = "\n".join(s.strip() for s in story["content"] if s.strip())
    if available > received or team_mentions(game, text[:1200]) != 2:
        return
    return game, dict(publisher="NBA.com", evidence=evidence, available_utc=available, published_utc=None,
                      url=url, article_id=state["gameId"], title=story["header"]["headline"], text=text)


def preview_rows(games, config, syndicated=()):
    fixtures, codes = defaultdict(list), {}
    before = records_before(g for g in games if "home_score" in g)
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
        if meta["url"].startswith(FEED):
            reviews = meta.get("reviews", {})
            matches = (wire_game(item, received, fixtures, reviews.get(str(item["id"]))) for item in json.loads(raw))
        elif meta["url"].startswith(FOX):
            matches = [fox_story(raw, meta, fixtures)]
        else:
            matches = [league_story(raw, meta, codes)]
        for match in matches:
            if not match:
                continue
            game, row = match
            gid, text = game["game_id"], row["text"]
            cutoff = cutoff_of(game, config)
            if (row["available_utc"] > cutoff or len(text.split()) < 230 or not SCOUTING.search(text)
                    or RESULT.search(text)):
                continue
            if "home_score" in game:
                scored = dict(game, home_record_before=before[gid, "home"], away_record_before=before[gid, "away"])
                if postgame_flags(text, scored) or any(reports_final(game, game[s + "_abbr"], text) for s in SIDES):
                    continue
            key = digest(text.encode())
            if texts.setdefault(key, gid) != gid:
                raise ValueError(f"Same story matched different games at {gid}")
            # Prefer a copy actually captured before tipoff over retrospective site metadata.
            rank = (received > cutoff and row["evidence"] == "publisher_revision", row["publisher"] != "NBA.com",
                    -row["available_utc"].timestamp(), received)
            if gid not in found or rank < found[gid][0]:
                found[gid] = rank, dict(game_id=gid, season=game["season"], away_abbr=game["away_abbr"],
                                        reviewed=row["article_id"] in meta.get("reviews", {}),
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
        if gid in selected:
            continue
        fields = ("publisher", "url", "title", "text", "text_sha256", "source_sha256", "raw_path",
                  "published_utc", "available_utc", "retrieved_at_utc")
        selected[gid] = dict(game_id=gid, season=game["season"], away_abbr=game["away_abbr"],
                             home_abbr=game["home_abbr"], game_date_et=date.fromisoformat(game["game_date_et"]),
                             cutoff_utc=cutoff, reviewed=False, evidence=item["evidence"], article_id=item["url"],
                             **{k: item[k] for k in fields})
    return [selected[g["game_id"]] for g in games if g["game_id"] in selected]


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
