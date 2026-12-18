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
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from prepare_forecast_inputs import ROOT, bundle, forecast_games, published_split
from train_report_conditioned_network import fit_forecasts

LEDGER = ROOT / "results/experiments.jsonl"
CACHE = ROOT / "runs/experiments"
WRITER = ROOT / "runs/writer"
ODDS = ROOT / "data/supplements/historical_moneylines/game_odds.csv.gz"
SEASONS = tuple(range(2012, 2024))  # complete seasons that never overlap the TEST period
CACHE_INPUTS = ("config/gradient_boosting.json", "scripts/prepare_forecast_inputs.py",
                "scripts/run_gradient_boosting.py", "scripts/box_score_features.py")
RUN_CODE = CACHE_INPUTS + ("scripts/run_experiment.py", "scripts/train_report_conditioned_network.py",
                           "scripts/nba_dataset.py")  # files whose edits change a run's result
MODELS = ("off", "on", "gb")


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


def score(group, y, forecasts, market):
    """Brier of every model on one group, plus the moneyline and `on` on its quoted games."""
    result = {"games": int(group.sum())}
    result.update({model: brier(forecasts[model][group], y[group]) for model in MODELS})
    quoted = group & np.isfinite(market)
    result.update(market_games=int(quoted.sum()), market=brier(market[quoted], y[quoted]),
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
    for name, fit, evaluate in partitions(games, args):
        predictions = fit_forecasts(bundle(games, fit, evaluate, visible), boosting)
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
    parser.add_argument("--no-record", action="store_true", help="Print the result without appending to the ledger")
    args = parser.parse_args()
    started = time.monotonic()
    commit, uncommitted = git("rev-parse", "--short", "HEAD"), bool(git("status", "--porcelain", *RUN_CODE))
    games, boosting = load_games()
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
    print(json.dumps({k: row[k] for k in ("split", "scores", "dev_reports_hidden_writer_seen", "seconds")}, indent=1))
    if not args.no_record:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a") as stream:
            stream.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
