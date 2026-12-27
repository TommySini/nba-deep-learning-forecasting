"""Index validated pregame sources across seasons without changing the published dataset."""
import argparse
from collections import Counter, defaultdict
from datetime import date
import gzip
import html
from itertools import chain
import json
import re

import pyarrow.parquet as pq
from pypdf import PdfReader

from capture_pregame_notes import DEST, slate_lock, verified_pdfs
from collect_notes_v2 import CONFIG_PATH, DATA, cutoff_of, note_text, note_texts, read_rows, working_history
from collect_pilot import ROOT, stamp
from collect_recent_articles import DIRECTORY, HISTORICAL, report_rank, season_games, weekly_url, wire_credit
from nba_dataset import resolve_source_path, write_table
from notes_snapshot import availability_time, digest, source_bytes

OPPONENT = DEST.parent / "opponent_notes"
INDEX = DEST.parent / "pregame_notes.parquet"
PREVIEWS = INDEX.with_name("matchup_previews.parquet")


def schedule(config):
    """Keep a row for each side even if neither team has an eligible source."""
    games = working_history(config, HISTORICAL)
    games.extend(dict(g, schedule_scope="current") for g in season_games(DIRECTORY, include_scheduled=True))
    return sorted(games, key=lambda g: (g["scheduled_start_utc"], g["game_id"]))


def source(gid, team, kind, collection, evidence, available, url, path, checksum, text, archive=None,
           *, payload=None, lines=None):
    if not text.strip() or not url or not available or available.tzinfo is None:
        raise ValueError(f"Incomplete source for {gid} {team}")
    if payload is None:
        payload = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    if digest(payload) != checksum:
        raise ValueError(f"Source checksum mismatch for {gid} {team}")
    return dict(game_id=gid, publisher=team, kind=kind, collection=collection, evidence=evidence,
                available_utc=available, url=url, archive_url=archive if archive != url else None,
                raw_path=str(path.relative_to(ROOT)), source_lines=lines,
                source_sha256=checksum, text_sha256=digest(text.encode()), text=text)


def page_text(pages, bounds=None):
    """Retain original page numbers when two publishers share a PDF."""
    first, last = bounds or (1, len(pages))
    if not 1 <= first <= last <= len(pages):
        raise ValueError("Invalid PDF page range")
    return "\n\n".join(f"=== PDF PAGE {i} ===\n{pages[i]}" for i in range(first, last + 1))


def pdf_selection(raw, text):
    """Game programs can contain advertising and previews of other fixtures."""
    if raw.get("scope") == "weekly_calendar":
        return "matchup_preview", text
    if raw.get("scope") == "matchup_pages":
        number = raw["source_page"]
        if (raw.get("raw_format") != "pdf_prefix" or raw.get("extraction") != "matchup_trace"
                or type(number) is not int or number <= 1
                or re.findall(r"^=== PDF PAGE (\d+) ===$", text, re.M) != ["1", str(number)]):
            raise ValueError("Missing cover or opponent section")
        return "notes_section", text
    if raw.get("scope") == "opening_pages":
        # A complete lineup, roster and opponent section can survive
        # without the rest of the packet. Keep the original page numbers.
        if (raw.get("raw_format") != "pdf_prefix" or raw.get("extraction") != "utf16be_forms"
                or re.findall(r"^=== PDF PAGE (\d+) ===$", text, re.M) != ["1", "2", "3"]):
            raise ValueError("Incomplete opening notes section")
        return "notes_section", text
    if raw.get("scope") == "packet_excerpt":
        number = raw["source_page"]
        if (type(number) is not int or number < 1
                or re.findall(r"^=== PDF PAGE (\d+) ===$", text, re.M) != [str(number)]):
            raise ValueError("Packet excerpt differs from reviewed page")
        checks = raw.get("header_checks", {})
        excerpt = (number == 1 and "section" not in checks) or checks.get("statistics_through")
        return ("pdf_excerpt" if excerpt else "scouting_section"), text
    if raw.get("scope") == "program_notes":
        selected = raw.get("program_pages")
        pages = {int(m[1]): m[0].rstrip() for m in re.finditer(
            r"^=== PDF PAGE (\d+) ===\n(.*?)(?=^=== PDF PAGE |\Z)", text, re.M | re.S) if m[2].strip()}
        if not selected or selected != sorted(set(selected)) or any(not pages.get(i) for i in selected):
            raise ValueError("Invalid game program page selection")
        return "notes_section", "\n\n".join(pages[i] for i in selected)
    kind = {"png": "image_excerpt", "pdf_prefix": "pdf_excerpt"}.get(raw.get("raw_format"), "pdf")
    return kind, text


def historical_sources():
    hosts = {}
    # Frozen links are immutable. A reviewed correction only suppresses the
    # exact stale association, never a replacement or the packet's real game.
    audit = HISTORICAL / "exclusions.jsonl"
    stale = {(r["game_id"], r["publisher"], r["sha256"]) for r in read_rows(audit)} if audit.exists() else set()
    for directory in (OPPONENT, HISTORICAL):
        if not (directory / "approved.jsonl").exists():
            continue
        texts = note_texts(directory) if (directory / "note_texts.parquet").exists() else None
        for doc in read_rows(directory / "approved.jsonl"):
            raw, gid = doc["source"], doc["game_id"]
            text = note_text(doc, directory, texts=texts)
            if doc["reasons"] or digest(text.encode()) != doc["text_sha256"]:
                raise ValueError(f"Unverified supplement text for {gid}")
            if "host_page_range" in raw:
                hosts[gid, raw["host_team"], raw["sha256"]] = raw["host_page_range"]
            if doc["kind"] == "html_post":
                kind = "game_notes" if "game notes" in doc["title"].lower() else "notes_section"
            else:
                kind, text = pdf_selection(raw, text)
            yield source(gid, doc["team"], kind, directory.name, doc["tier"], availability_time(doc), raw["url"],
                         resolve_source_path(ROOT, raw["raw_path"]), raw["sha256"], text, raw.get("replay_url"),
                         lines=raw.get("source_lines"))

    pages = defaultdict(dict)
    for batch in pq.ParquetFile(DATA / "note_pages.parquet").iter_batches(columns=["source_sha256", "page", "text"]):
        for row in batch.to_pylist():
            pages[row["source_sha256"]][row["page"]] = row["text"]
    # The older review journal includes revisions withdrawn from research.
    # Only use it to recover a specific article object within a saved API page.
    posts = {(d["game_id"], d["team"]): d for d in read_rows(DATA / "approved.jsonl") if d["kind"] == "html_post"}
    for row in pq.read_table(DATA / "notes.parquet").to_pylist():
        if not row["active_for_research"]:
            continue
        gid, team, sha = row["game_id"], row["publisher"], row["sha256"]
        if (gid, team, sha) in stale:
            stale.remove((gid, team, sha))
            continue
        payload = None
        if row["source_kind"] == "pdf":
            kind = "pdf"
            text = page_text(pages[sha], hosts.pop((gid, team, sha), None))
        else:
            kind = "game_notes"
            payload = source_bytes(posts[gid, team])
            text = "\n\n".join(pages[sha][i] for i in sorted(pages[sha]))
        yield source(gid, team, kind, "processed", row["evidence_tier"], row["archive_time"], row["url"],
                     resolve_source_path(ROOT, row["raw_path"]), sha, text, row["archive_url"], payload=payload)
    if hosts:
        raise ValueError(f"Missing hosts for embedded opponent sections: {list(hosts)}")
    if stale:
        raise ValueError(f"Exclusions did not match the frozen sources: {stale}")


def current_pdfs():
    cache = DIRECTORY / "note_texts.parquet"
    texts = {r["text_path"]: r for r in pq.read_table(cache).to_pylist()} if cache.exists() else {}
    for (gid, team), (path, raw, game) in verified_pdfs(DIRECTORY, DEST).items():
        sha = raw["sha256"]
        saved = texts.get("sha256:" + sha)
        if saved:
            text = saved["text"]
            if saved["text_sha256"] != digest(text.encode()) or saved["pages"] != raw["pages"]:
                raise ValueError(f"Cached page mismatch for {gid} {team}")
        else:
            pages = {i: p.extract_text() or "" for i, p in enumerate(PdfReader(path).pages, 1)}
            if len(pages) != raw["pages"] or not any(t.strip() for t in pages.values()):
                raise ValueError(f"{path} needs a reviewed text extraction")
            text = page_text(pages)
        captured = "header_status" in raw
        available = stamp(raw["retrieved_at_utc"] if captured else raw["source_time_utc"])
        if available > stamp(game["cutoff_utc"]):
            raise ValueError(f"Late PDF for {gid} {team}")
        kind, text = pdf_selection(raw, text)
        yield source(gid, team, kind, DEST.name if captured else DIRECTORY.name,
                     "pregame_capture" if captured else raw["evidence"], available, raw.get("url") or raw["source_url"],
                     path, sha, text, raw.get("replay_url"))


def preview_credits(rows, neutral=None):
    """Catch uncredited wire copies under different headlines or staff bylines."""
    credits = [wire_credit(row) for row in rows]
    texts = [(i, row["publisher"], row["text"]) for i, row in enumerate(rows) if row["kind"] == "matchup_preview"]
    if len(texts) + bool(neutral) < 2:
        return credits
    if neutral:
        texts.append((None, None, neutral))
    phrases = []
    for i, team, text in texts:
        words = re.findall(r"\w+", html.unescape(text).casefold())
        current = {tuple(words[j:j + 7]) for j in range(len(words) - 6)}
        for j, publisher, other in phrases:
            if team == publisher:
                continue
            size = min(len(current), len(other))
            if size >= 50 and len(current & other) >= .85 * size:
                credits[j] = credits[j] or "Syndicated preview"
                if i is not None:
                    credits[i] = credits[i] or "Syndicated preview"
        phrases.append((i, team, current))
    return credits


def journal_articles(directory, *, syndicated=False):
    journal = directory / "articles.jsonl"
    if not journal.exists():
        return
    games = defaultdict(list)
    for row in read_rows(journal):
        games[row["game_id"]].append(row)
    # Building the neutral table must never depend on its previous contents.
    previews = directory.parent / PREVIEWS.name
    neutral = {}
    if not syndicated and previews.exists():
        for batch in pq.ParquetFile(previews).iter_batches(columns=["game_id", "text"], batch_size=512):
            neutral.update((r["game_id"], r["text"]) for r in batch.to_pylist() if r["game_id"] in games)
    for gid, rows in games.items():
        for row, credit in zip(rows, preview_credits(rows, neutral.get(gid))):
            if bool(credit) == syndicated:
                # Keep whole scouting articles in the preview comparison until
                # we have ruled out wire copies under a team-specific headline.
                if (not credit and row["kind"] == "matchup_preview" and not row.get("lines")
                        and re.match(r"^Scouting Report\s*[:|]\s*\S", row.get("title", ""), re.I)):
                    row = dict(row, kind="scouting_report")
                yield row, credit


def article_passage(text):
    """Remove contact lines and empty embeds after verifying the original journal and line numbers."""
    boilerplate = re.compile(
        r"^(?:Your browser does not support iframes\.|(?:Note: )?The contents of this page have not been reviewed|"
        r"Follow John Denton on Twitter|Christopher Dempsey:\s*christopher\.dempsey@|"
        r"(?:Twitter|X): @\w+$|Twitter$|Follow @charliewiddoes$|Email me at |Thanks for reading CCI\. Reach out:|"
        r"Got a question for Sam\?|[\w.-]+\.(?:jpg|png|jpeg)$|\[block:boxes=\w+\]$|"
        r'var (?:opponent|dateCode|page(?:Selector|Title)(?:Tag|Class))\s*=\s*"[^"]+"|'
        r"Follow along with @cavs|— [^\n]{1,43} \(@\w+\)\s+[A-Za-z]+ \d+, \d{4}|"
        r"View this post on Instagram|A post shared by |For more information, please contact |"
        r"CLICK HERE (?:TO (?:PURCHASE TICKETS|WATCH$|VIEW GAME NOTES FOR THIS CONTEST\.)|FOR MORE (?:INFORMATION|GAMEDAY)|FOR NEXT PAGE\s*>*$)|"
        r"(?:The first [\d,]+ fans|All fans) (?:in attendance|through the doors|through to doors)[^.!?]{0,110}will receive |"
        r"(?:Promotional |Game Day )?Giveaway(?:\s*:|\s{2,})|FAN ACTIVATIONS:|(?:\S+ ){1,4}Giveaway!?$|"
        r"All Portland Trail Blazers regular season games will be broadcast on |"
        r"(?:\w+day(?: night)?[’']s game (?:can be seen|will be broadcast)|"
        r"(?:Travis Demers|Brian Wheeler|Kevin Calabro)[^.!?]*will have the call on )"
        r"[^\n]{0,390}(?:Rip City Radio|Trail Blazers Radio Network|blackouts based on location apply)|"
        r"BUY TICKETS$|TICKETS:(?:\s|&nbsp;)*Mavs\.com|"
        r"(?:For )?Ball Arena entry requirements|&lt;(?:img src|a href)=|\[swf file=|https?://|"
        r"To break down [^\n]+Roundtable discussion:|The next time Thunder fans[^\n]+nbathundershop\.com)", re.I)
    original = text.splitlines()
    lines = []
    for line in original:
        # Some early Minnesota bylines run into the first matchup line.
        line = re.sub(r"^\s*(?:[A-Z][a-z]+ [A-Z][a-z]+(?: \| )?)?Web Editorial (?:Associate|Assistant)"
                      r"(?:Email)?(?:\s*/\s*)?(?:Twitter)?\s*", "", line)
        line = re.sub(r"(?:View Timberwolves Game Notes\s+)?Got questions during tonight[’']s game\? "
                      r"Send them to Wolves Radio via Twitter using the hash tag #WolvesRadio!\s*", "", line)
        if boilerplate.match(line.strip()):
            continue
        line = re.sub(r"(?:If you have a daily fantasy league,|Daily fantasy players,)[^.!\n]+[.!]", "", line)
        line = re.sub(r"\s*(?:pic\.twitter\.com/|https?://t\.co/)[\w-]+\s*$", "", line)
        line = re.sub(r"\s+Email me at\s+\S+@\S+.*$", "", line)
        line = re.sub(r" \(for more on that, click here: https?://\S+ \)", "", line)
        line = re.sub(r" For more information on how to [^.]+?, go to https?://\S+", "", line)
        lines.append(line)
    passage = text if lines == original else "\n".join(lines).strip()
    if not passage:
        raise ValueError("Team article contains no usable text")
    return passage


def articles(*, syndicated=False):
    for directory in (HISTORICAL, DIRECTORY):
        for row, credit in journal_articles(directory, syndicated=syndicated):
            archive = row.get("archive")
            available = max(stamp(row[k]) for k in ("published_utc", "modified_utc", "captured_utc") if row.get(k))
            proven = archive and not archive.get("publisher_revision")
            evidence = "archive_proven" if proven else "site_timestamped"
            received = stamp(row["retrieved_at_utc"])
            if not archive and available <= received <= stamp(row["cutoff_utc"]):
                evidence, available = "pregame_capture", received
            result = source(row["game_id"], row["publisher"], row["kind"], directory.name, evidence, available,
                            row["url"], directory / row["path"], row["sha256"], article_passage(row["text"]),
                            archive and (archive.get("warc_url") or archive["replay_url"]), lines=row.get("lines"))
            if row.get("api_url") and row["kind"] != "reprinted_notes":
                result["feed_url"] = row["api_url"]
            if credit:
                result.update(publisher=credit, title=row["title"], retrieved_at_utc=received,
                              published_utc=stamp(row["published_utc"]) if row.get("published_utc") else None)
            yield result


def check_shared(first, second):
    """A shared packet or weekly calendar must have disjoint selections."""
    weekly = first["publisher"] == second["publisher"] and all(
        (row["kind"] == "matchup_preview" or row["publisher"] == "CHA" and row["kind"] == "scouting_section")
        and row.get("source_lines") and (
            row["publisher"] == "ATL" and row["raw_path"].endswith(".pdf")
            or weekly_url(row["publisher"], row["url"]))
        for row in (first, second))
    if not weekly and (first["kind"] != second["kind"] or first["game_id"] != second["game_id"]):
        raise ValueError("One source linked to different games or formats")
    if first["publisher"] == second["publisher"] and not weekly:
        return
    if first["kind"] == "pdf":
        spans = [set(re.findall(r"^=== PDF PAGE (\d+) ===$", row["text"], re.M)) for row in (first, second)]
    elif first["kind"] == "reprinted_notes" or weekly:
        spans = [range(row["source_lines"][0], row["source_lines"][1] + 1) for row in (first, second)]
    else:
        raise ValueError("One source assigned to both teams")
    if not all(spans) or not set(spans[0]).isdisjoint(spans[1]):
        raise ValueError("Overlapping team sections")


def indexed_rows(games, candidates, config):
    sides = {}
    for game in games:
        for side, other in (("away", "home"), ("home", "away")):
            gid, team = game["game_id"], game[side + "_abbr"]
            if (gid, team) in sides:
                raise ValueError(f"Duplicate scheduled team {gid} {team}")
            sides[gid, team] = dict(season=game["season"], game_id=gid, game_date_et=date.fromisoformat(game["game_date_et"]),
                                    schedule_scope=game.get("schedule_scope", "release"),
                                    side=side, publisher=team, opponent=game[other + "_abbr"], cutoff_utc=cutoff_of(game, config))
    found, packets = {}, defaultdict(list)
    for row in candidates:
        key = row["game_id"], row["publisher"]
        if key not in sides or row["available_utc"] > sides[key]["cutoff_utc"]:
            raise ValueError(f"Wrong team or late source for {key}")
        # A feed response holds separately validated articles for several games.
        # Its checksum identifies the raw page, the permalink identifies the article.
        document = ("feed", row["url"]) if row.get("feed_url") else row["source_sha256"]
        for prior in packets[document]:
            check_shared(prior, row)
        packets[document].append(row)
        if key not in found or report_rank(row) < report_rank(found[key]):
            found[key] = row
    return [side | found.get(key, {}) for key, side in sides.items()]


def game_coverage(rows, previews):
    """Join the two validated indexes, counting each scheduled game exactly once."""
    sides = defaultdict(dict)
    for row in rows:
        gid, side = row["game_id"], row["side"]
        if side in sides[gid]:
            raise ValueError(f"Duplicate {side} row for {gid}")
        sides[gid][side] = row
    shared = {}
    for row in previews:
        gid = row["game_id"]
        if gid in shared or gid not in sides:
            raise ValueError(f"Duplicate or unscheduled preview for {gid}")
        if row["preview_kind"] not in {"league", "wire", "independent", "statistical", "commercial_excerpt"}:
            raise ValueError(f"Unknown preview kind for {gid}")
        if not row.get("available_utc") or row["available_utc"] > row["cutoff_utc"]:
            raise ValueError(f"Missing or late preview timestamp for {gid}")
        shared[gid] = row
    for gid, teams in sides.items():
        if set(teams) != {"home", "away"}:
            raise ValueError(f"Incomplete schedule for {gid}")
        away, home = teams["away"], teams["home"]
        preview = shared.get(gid)
        if (away["opponent"] != home["publisher"] or home["opponent"] != away["publisher"]
                or preview and (preview["away_abbr"], preview["home_abbr"]) != (away["publisher"], home["publisher"])):
            raise ValueError(f"Different teams for {gid}")
        for field in ("season", "schedule_scope", "game_date_et", "cutoff_utc"):
            if away[field] != home[field] or preview and preview[field] != home[field]:
                raise ValueError(f"Different {field} for {gid}")
        count = sum(bool(r.get("kind")) for r in teams.values())
        if count:
            category = "pair" if count == 2 else "one_team"
        else:
            category = preview["preview_kind"] if preview else "missing"
        yield gid, home["schedule_scope"], category


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true", help="Rebuild in memory and compare all rows")
    args = parser.parse_args()
    config = json.loads(CONFIG_PATH.read_text())
    with slate_lock(INDEX.parent):
        fixtures = schedule(config)
        rows = indexed_rows(fixtures, chain(historical_sources(), current_pdfs(), articles()), config)
        if args.validate:
            table = pq.ParquetFile(INDEX)
            if table.metadata.num_rows != len(rows) or set(table.schema_arrow.names) != set().union(*rows):
                raise ValueError("Pregame index shape changed")
            pos = 0
            for batch in table.iter_batches(batch_size=512):
                for stored in batch.to_pylist():
                    if any(stored[k] != rows[pos].get(k) for k in stored):
                        raise ValueError(f"Pregame index disagrees with inputs at row {pos}")
                    pos += 1
            if PREVIEWS.exists():
                columns = ["game_id", "season", "schedule_scope", "game_date_et", "away_abbr", "home_abbr",
                           "preview_kind", "available_utc", "cutoff_utc"]
                previews = pq.read_table(PREVIEWS, columns=columns).to_pylist()
                coverage = defaultdict(Counter)
                upcoming = {g["game_id"] for g in fixtures if "home_score" not in g}
                for gid, scope, category in game_coverage(rows, previews):
                    coverage["upcoming" if gid in upcoming else scope][category] += 1
                for scope, counts in coverage.items():
                    gaps = sum(counts[k] for k in ("statistical", "commercial_excerpt", "missing"))
                    print(f"{scope}: {counts.total()} games, {gaps} without editorial coverage", dict(counts))
        else:
            write_table(INDEX, rows)
    counts = Counter(row["kind"] for row in rows if row.get("kind"))
    games = {row["game_id"] for row in rows if row.get("kind")}
    print(f"{sum(counts.values())} sources, {len(games)} games, {sum(counts.values()) - len(games)} pairs", dict(counts))


if __name__ == "__main__":
    main()
