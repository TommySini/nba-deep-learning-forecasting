"""Score one forecasting experiment on TRAIN and DEV and append it to the experiment ledger.

This harness stays fixed while experiments change the model. It builds the partition, hides
reports for evaluated games the writer trained on, fits `fit_forecasts` and scores TRAIN,
TRAIN with reports, DEV and DEV with reports for the statistics network (`off`), the
report-conditioned network (`on`), gradient boosting (`gb`) and the cutoff moneyline. It
never fits on or scores the frozen TEST period.

Partitions:
  default                  published split: fit through 2022–23, DEV through 2025-01-15
  --dev-seasons 2022 2023  DEV is the named complete seasons; TRAIN is the other 2012–2023 seasons
  --season-folds 6         shuffle the twelve complete 2012–2023 seasons into folds; each fold is
                           DEV once and the pooled out-of-fold forecasts are scored
"""

import argparse
import hashlib
import json
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from scipy.special import ndtr

from prepare_forecast_inputs import ROOT, bundle, forecast_games, published_split
from run_gradient_boosting import FEATURE_NAMES
from train_report_conditioned_network import fit_forecasts

LEDGER = ROOT / "results/experiments.jsonl"
CACHE = ROOT / "runs/experiments"
WRITER = ROOT / "runs/writer"
ODDS = ROOT / "data/supplements/historical_moneylines/game_odds.csv.gz"
INJURIES = ROOT / "data/supplements/injury_reports.parquet"
SCHEDULE = ROOT / "data/processed/games.parquet"
SEASONS = tuple(range(2012, 2024))  # complete seasons that never overlap the TEST period
CACHE_INPUTS = ("config/gradient_boosting.json", "scripts/prepare_forecast_inputs.py",
                "scripts/run_gradient_boosting.py", "scripts/box_score_features.py")
RUN_CODE = CACHE_INPUTS + ("scripts/run_experiment.py", "scripts/train_report_conditioned_network.py",
                           "scripts/nba_dataset.py")  # files whose edits change a run's result
MODELS = ("off", "on", "gb")
STATUS = re.compile(r",\s*[^,;]{1,50}?\s+(Out|Doubtful|Questionable|Probable|Available)\b(?!;)")


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_games():
    """Forecast games and boosting settings, cached by the hashes of every input."""
    sources = [ROOT / name for name in CACHE_INPUTS] + [
        WRITER / "reports/report_vectors.npz", WRITER / "report_cohort.json", ODDS]
    key = hashlib.sha256("".join(sha256(path) for path in sources).encode()).hexdigest()[:16]
    path = CACHE / f"games-{key}.npz"
    if not path.exists():
        games, boosting = forecast_games(WRITER, ODDS)
        CACHE.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, boosting=json.dumps(boosting), **games)
    with np.load(path) as archive:
        games = {name: archive[name] for name in archive.files if name != "boosting"}
        return games, json.loads(str(archive["boosting"]))


def net_rating_prior(x, previous=None):
    """Approximate a margin distribution from pregame season strength and rest."""
    def feature(name):
        values = x[:, FEATURE_NAMES.index(name)].astype(float)
        return np.where(np.isfinite(values), values, 0)

    def strength(side):
        n = feature(side + "_previous_games")
        start = 0 if previous is None else previous[side]
        return (feature(side + "_season_estimated_net_rating") * n + 10 * start) / (n + 10)

    margin = strength("home") - strength("away") + 2.3 - 1.6 * feature("difference_back_to_back")
    return ndtr(margin / 13.5)


def fixtures_for(ids):
    import pyarrow.parquet as pq

    columns = ["game_id", "game_date_et", "season", "scheduled_start_utc", "home_team", "away_team",
               "home_abbr", "away_abbr"]
    rows = pq.read_table(SCHEDULE, columns=columns, filters=[("game_id", "in", list(ids))])
    fixtures = {r["game_id"]: r for r in rows.to_pylist()}
    if len(fixtures) != len(rows) or set(fixtures) != set(ids):
        raise ValueError("Schedule and selected games do not match")
    return fixtures


def previous_season_adjustment(games, eligible):
    """Adjust the fixed half-weighted prior using each team's last pregame rating a season ago."""
    selected = np.flatnonzero(eligible)
    fixtures = fixtures_for(games["ids"][selected])
    previous = {side: np.zeros(len(selected)) for side in ("home", "away")}
    last = {}
    for j in np.argsort(games["dates"][selected]):
        i = selected[j]
        game = fixtures[games["ids"][i]]
        year, day = game["season"], game["game_date_et"].isoformat()
        if year != games["seasons"][i] or day != games["dates"][i]:
            raise ValueError(f"Wrong season or date for {game['game_id']}")
        for side in previous:
            team = game[side + "_abbr"]
            if year > SEASONS[0]:
                source = last.get((year - 1, team))
                if source is None or source[0] >= day or not np.isfinite(source[1]):
                    raise ValueError(f"Missing prior-season rating for {team} before {day}")
                previous[side][j] = source[1]
            last[year, team] = day, games["x"][i, FEATURE_NAMES.index(side + "_season_estimated_net_rating")]
    adjustment = np.zeros(len(eligible))
    x = games["x"][selected]
    adjustment[selected] = (net_rating_prior(x, previous) - net_rating_prior(x)) / 2
    return adjustment


def injury_difference(game, report):
    """Count status rows on each side, ignoring G League assignments and two-way listings."""
    cutoff = game["scheduled_start_utc"] - timedelta(hours=1)
    text = report["text"]
    if (report["game_id"] != game["game_id"] or report["game_date_et"] != game["game_date_et"]
            or report["matchup"] != game["away_abbr"] + "@" + game["home_abbr"]
            or report["cutoff_utc"] != cutoff
            or not report["report_time_utc"] or not report["available_utc"]
            or not report["report_time_utc"] <= report["available_utc"] <= cutoff
            or cutoff - report["report_time_utc"] > timedelta(hours=6)
            or not text
            or hashlib.sha256(text.encode()).hexdigest() != report["text_sha256"]):
        raise ValueError(f"Invalid pregame injury report for {game['game_id']}")
    home, away = game["home_team"], game["away_team"]
    if set(report["teams_with_rows"]) != {home, away} or "NOT YET SUBMITTED" in text.upper():
        return None
    # The order of the team blocks in the PDF varies independently of home court.
    first, second = sorted((home, away), key=text.find)
    if not text.startswith(first) or text.count(first) != 1 or text.count(second) != 1:
        raise ValueError(f"Ambiguous injury report teams for {game['game_id']}")
    counts = {}
    for team, block in zip((first, second), text.removeprefix(first).split(second), strict=True):
        rows = list(STATUS.finditer(block))
        if not rows:
            return None
        statuses = [row[1] for row in rows if not re.match(
            r"\s*(?:G[ -]League|Two[ -]Way|On Assignment)", block[row.end():], re.I)]
        counts[team] = np.array([statuses.count(s) for s in ("Out", "Doubtful", "Questionable")])
    return counts[home] - counts[away]


def injury_features(games, eligible):
    """Read the single-status layout only. Earlier PDFs can list two statuses per player."""
    import pyarrow.parquet as pq

    indices = {games["ids"][i]: i for i in np.flatnonzero(eligible & (games["seasons"] >= 2020))}
    differences = np.zeros((len(eligible), 3))
    if not indices:
        return differences
    filters = [("game_id", "in", list(indices))]
    fixtures = fixtures_for(indices)
    seen = set()
    for row in pq.read_table(INJURIES, filters=filters).to_pylist():
        key = row["game_id"]
        if key in seen:
            raise ValueError(f"Duplicate injury report for {key}")
        seen.add(key)
        delta = injury_difference(fixtures[key], row)
        if delta is not None:
            differences[indices[key]] = delta
    return differences


def partitions(games, args):
    """(name, fit mask, DEV mask) for each fit the experiment needs."""
    seasons = games["seasons"]
    if args.dev_seasons:
        unknown = set(args.dev_seasons) - set(SEASONS)
        if unknown:
            raise SystemExit(f"DEV seasons must be complete seasons in {SEASONS[0]}–{SEASONS[-1]}: {unknown}")
        folds = [sorted(args.dev_seasons)]
    elif args.season_folds:
        order = np.random.default_rng(args.seed).permutation(SEASONS)
        folds = [sorted(int(s) for s in fold) for fold in np.array_split(order, args.season_folds)]
    else:
        fit, dev, _ = published_split(games)
        return [("published", fit, dev)]
    eligible = np.isin(seasons, SEASONS)
    return [("dev " + ",".join(map(str, fold)), eligible & ~np.isin(seasons, fold), np.isin(seasons, fold))
            for fold in folds]


def brier(p, y):
    return round(float(np.mean((p - y) ** 2)), 5) if len(y) else None


def brier_components(y, probabilities, *, bins=10, balanced=False):
    """Murphy terms for fixed probability bins, plus the exact within-bin correction.

    Score = uncertainty + calibration - resolution + within_bin. Balancing
    gives home wins and losses half the total weight each. This describes
    existing forecasts and never fits a calibration map for later games.
    """
    y = np.asarray(y)
    p = np.asarray(probabilities, dtype=float)
    if (y.ndim != 1 or not y.size or y.shape != p.shape or not np.isin(y, [0, 1]).all()
            or not np.all((0 <= p) & (p <= 1))):
        raise ValueError("Expected one probability per binary outcome")
    if not isinstance(bins, (int, np.integer)) or bins < 1:
        raise ValueError("Expected a positive integer bin count")
    weights = np.full(len(y), 1 / len(y))
    if balanced:
        counts = np.bincount(y.astype(int), minlength=2)
        if not counts.all():
            raise ValueError("Balancing requires both classes")
        weights = 0.5 / counts[y.astype(int)]

    # [0, 0.1), [0.1, 0.2), ... with 1.0 included in the last bin.
    bucket = np.searchsorted(np.arange(1, bins) / bins, p, side="right")
    mass = np.bincount(bucket, weights)[bucket]
    mean_p = np.bincount(bucket, weights * p)[bucket] / mass
    rate = np.bincount(bucket, weights * y)[bucket] / mass
    base = float(weights @ y)
    # Grouping continuous probabilities changes squared error even if all
    # bin averages are correct. Keep the variance and covariance terms.
    within = (p - mean_p) ** 2 - 2 * (p - mean_p) * (y - rate)
    return dict(uncertainty=base * (1 - base), calibration=float(weights @ (mean_p - rate) ** 2),
                resolution=float(weights @ (rate - base) ** 2), within_bin=float(weights @ within))


def brier_by_threshold(y, probabilities, edges):
    """Exact portions of squared error from adjacent decision-threshold intervals."""
    y = np.asarray(y)
    p = np.asarray(probabilities, dtype=float)
    cuts = np.asarray(edges, dtype=float)
    if y.ndim != 1 or y.shape != p.shape or not np.isin(y, [0, 1]).all() or not np.all((0 <= p) & (p <= 1)):
        raise ValueError("Expected one probability per binary outcome")
    if cuts.ndim != 1 or len(cuts) < 2 or cuts[0] != 0 or cuts[-1] != 1 or not np.all(np.diff(cuts) > 0):
        raise ValueError("Thresholds must increase from zero to one")
    # A false positive costs 2t, a false negative 2(1-t). Integrate up to
    # the forecast for a loss and from the forecast onward for a win.
    left, right = cuts[:-1], cuts[1:]
    boundary = np.clip(p[:, None], left, right)
    return np.where(y[:, None] == 0, boundary**2 - left**2, (1 - boundary)**2 - (1 - right)**2)


def simultaneous_brier(y, dates, forecasts, groups, references, *, repeats=10_000, seed=230):
    """Compare a fixed collection of forecasts on overlapping groups of the same games.

    Resample whole dates once per draw, including every group and model. Use
    the 95th percentile of the largest absolute standardized error to cover
    all reported differences together, conditional on the fitted forecasts.
    """
    y = np.asarray(y)
    dates = np.asarray(dates)
    if y.ndim != 1 or dates.shape != y.shape or not np.isin(y, [0, 1]).all():
        raise ValueError("Expected aligned binary outcomes and dates")
    if not groups or not references or len(forecasts) < 2 or repeats < 2:
        raise ValueError("Missing groups, comparisons or resamples")
    names = list(forecasts)
    if not set(references) <= set(names) or len(set(references)) != len(references):
        raise ValueError("Each reference must name a distinct forecast")
    probabilities = np.stack(list(forecasts.values()), axis=1).astype(float)
    if probabilities.shape != (len(y), len(names)) or not np.all((probabilities >= 0) & (probabilities <= 1)):
        raise ValueError("Every forecast must be a probability on every game")
    days, day = np.unique(dates, return_inverse=True)
    counts = {}
    for group, mask in groups.items():
        mask = np.asarray(mask)
        if mask.shape != y.shape or mask.dtype != bool or len(np.unique(day[mask])) < 2:
            raise ValueError("Each group needs a Boolean mask covering at least two dates")
        counts[group] = np.bincount(day[mask], minlength=len(days))

    # A draw with no observations for one group cannot compare the same family.
    rng = np.random.default_rng(seed)
    draws = rng.multinomial(len(days), np.full(len(days), 1 / len(days)), size=repeats)
    sizes = draws @ np.stack(list(counts.values()), axis=1)
    keep = (sizes > 0).all(axis=1)
    if keep.sum() < .99 * repeats:
        raise ValueError("Too few shared bootstrap draws for these groups")
    draws = draws[keep].astype(float)
    largest = np.zeros(len(draws))
    estimates = {}
    for j, (group, mask) in enumerate(groups.items()):
        estimates[group] = {}
        prediction = probabilities[mask]
        for ref in references:
            r = names.index(ref)
            estimates[group][ref] = {}
            # Subtract per game before summing by date. A logit round trip
            # can move an unchanged baseline by a few floating-point bits.
            baseline = prediction[:, r, None]
            gap = prediction - baseline
            gap[np.abs(gap) <= 4 * np.finfo(float).eps] = 0.
            differences = gap * (prediction + baseline - 2 * y[mask, None])
            totals = np.zeros((len(days), len(names)))
            np.add.at(totals, day[mask], differences)
            # Bound working memory for large searches.
            for start in range(0, len(names), 64):
                columns = slice(start, start + 64)
                sums = totals[:, columns]
                means = sums.sum(axis=0) / counts[group].sum()
                errors = (draws @ sums) / sizes[keep, j, None] - means
                scale = errors.std(axis=0)
                standardized = errors / np.where(scale > 1e-14, scale, 1.)
                largest = np.maximum(largest, np.abs(standardized).max(axis=1))
                for name, mean, se in zip(names[columns], means, scale):
                    if name != ref:
                        estimates[group][ref][name] = (float(mean), float(se))
    critical = float(np.quantile(largest, .95))
    for rows in estimates.values():
        for comparisons in rows.values():
            for name, (mean, scale) in comparisons.items():
                comparisons[name] = [mean, mean - critical * scale, mean + critical * scale]
    return {"days": len(days), "draws": len(draws), "critical": critical, "intervals": estimates}


def score(group, y, forecasts, market):
    """Score the full group and match neural forecasts to the quoted games."""
    result = {"games": int(group.sum())}
    result.update({model: brier(forecasts[model][group], y[group]) for model in MODELS})
    quoted = group & np.isfinite(market)
    result.update(market_games=int(quoted.sum()), market=brier(market[quoted], y[quoted]),
                  off_market_games=brier(forecasts["off"][quoted], y[quoted]),
                  on_market_games=brier(forecasts["on"][quoted], y[quoted]))
    return result


def run(games, boosting, args):
    seen = {json.loads(line)["game_id"] for line in (WRITER / "research_examples.jsonl").open()}
    visible = ~np.isin(games["ids"], list(seen))  # evaluated games whose reports the writer never trained on
    y, paired, n = games["y"], games["paired"], len(games["y"])
    train_forecasts = []  # in-sample TRAIN scores from each fit, averaged across fits
    dev = np.zeros(n, bool)
    forecasts = {model: np.full(n, np.nan) for model in MODELS}
    folds = []
    splits = partitions(games, args)
    eligible = np.logical_or.reduce([fit | evaluate for _, fit, evaluate in splits])
    if args.previous_season:
        adjustment = previous_season_adjustment(games, eligible)
    if args.injuries:
        injuries = injury_features(games, eligible)
    for name, fit, evaluate in splits:
        inputs = bundle(games, fit, evaluate, visible)
        if args.net_rating:
            for split in ("train", "test"):
                inputs[split + "_prior"] = net_rating_prior(inputs[split + "_x"])
        if args.injuries:
            inputs.update(train_seasons=games["seasons"][fit], train_injuries=injuries[fit],
                          test_injuries=injuries[evaluate])
        predictions = fit_forecasts(inputs, boosting)
        if args.previous_season:
            # Never pass previous-season information into the fit. In shuffled folds a
            # later training season could otherwise depend on the held-out season.
            for split, group in (("train", fit), ("test", evaluate)):
                for arm in ("off", "on"):
                    predictions[split][arm] = np.clip(predictions[split][arm] + adjustment[group], 0, 1)
        for model in MODELS:
            forecasts[model][evaluate] = predictions["test"][model]
        dev |= evaluate
        fitted = {model: np.full(n, np.nan) for model in MODELS}
        for model in MODELS:
            fitted[model][fit] = predictions["train"][model]
        train_forecasts.append({"TRAIN": score(fit, y, fitted, games["market"]),
                                "TRAIN with reports": score(fit & paired, y, fitted, games["market"])})
        folds.append({"name": name, "fit_games": int(fit.sum()),
                      "DEV": score(evaluate, y, forecasts, games["market"])})
    scores = {label: {key: (round(float(np.mean([f[label][key] for f in train_forecasts])))
                            if key in ("games", "market_games")
                            else round(float(np.mean([f[label][key] for f in train_forecasts])), 5))
                      for key in train_forecasts[0][label]}
              for label in ("TRAIN", "TRAIN with reports")}  # per-fit averages when there are several fits
    scores["DEV"] = score(dev, y, forecasts, games["market"])
    scores["DEV with reports"] = score(dev & paired & visible, y, forecasts, games["market"])
    by_season = {str(s): score(dev & (games["seasons"] == s), y, forecasts, games["market"])
                 for s in sorted(set(games["seasons"][dev].tolist()))}
    hidden = int((dev & paired & ~visible).sum())
    return scores, folds, by_season, hidden


def git(*command):
    return subprocess.run(["git", *command], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("description", help="One line: what changed and why")
    split = parser.add_mutually_exclusive_group()
    split.add_argument("--dev-seasons", type=int, nargs="+", metavar="SEASON")
    split.add_argument("--season-folds", type=int, metavar="K")
    parser.add_argument("--seed", type=int, default=230, help="Season shuffle seed for --season-folds")
    parser.add_argument("--injuries", action="store_true", help="Adjust both neural arms using pregame NBA status counts")
    parser.add_argument("--net-rating", action="store_true", help="Average both neural arms with pregame net rating and rest")
    parser.add_argument("--previous-season", action="store_true",
                        help="Start the net rating prior from the prior season's last pregame rating (implies --net-rating)")
    parser.add_argument("--no-record", action="store_true", help="Print the result without appending to the ledger")
    args = parser.parse_args()
    if args.previous_season:
        args.net_rating = True
    started = time.monotonic()
    commit, uncommitted = git("rev-parse", "--short", "HEAD"), bool(git("status", "--porcelain", *RUN_CODE))
    games, boosting = load_games()
    injury_hash = sha256(INJURIES) if args.injuries else None
    schedule_hash = sha256(SCHEDULE) if args.previous_season or args.injuries else None
    scores, folds, by_season, hidden = run(games, boosting, args)
    row = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": commit,
        "uncommitted": uncommitted,
        "description": args.description,
        "split": ("published" if not (args.dev_seasons or args.season_folds)
                  else f"dev seasons {sorted(args.dev_seasons)}" if args.dev_seasons
                  else f"{args.season_folds} season folds, seed {args.seed}"),
        "scores": scores,
        "dev_by_season": by_season,
        "folds": folds,
        "dev_reports_hidden_writer_seen": hidden,
        "seconds": round(time.monotonic() - started),
    }
    if args.net_rating:
        row["net_rating"] = True
    if args.previous_season:
        row["previous_season"] = True
    if schedule_hash:
        if sha256(SCHEDULE) != schedule_hash:
            raise ValueError("Schedule changed during the experiment")
        row["schedule_sha256"] = schedule_hash
    if args.injuries:
        if sha256(INJURIES) != injury_hash:
            raise ValueError("Injury supplement changed during the experiment")
        row["injury_reports_sha256"] = injury_hash
    print(json.dumps({k: row[k] for k in ("split", "scores", "dev_reports_hidden_writer_seen", "seconds")}, indent=1))
    if not args.no_record:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a") as stream:
            stream.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
