"""Train the statistics forecaster, then fine-tune it to use optional report vectors."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import Ridge
from torch import nn


class Forecaster(nn.Module):
    def __init__(self, widths=(64, 16)):
        super().__init__()
        first, second = widths
        self.statistics = nn.Sequential(
            nn.Linear(252, first),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(first, second),
            nn.ReLU(),
        )
        self.output = nn.Linear(second, 1)
        self.condition = nn.Sequential(nn.Linear(252, 8), nn.Tanh(), nn.Linear(8, 2 * second))
        nn.init.zeros_(self.condition[-1].weight)
        nn.init.zeros_(self.condition[-1].bias)

    def forward(self, stats, reports=None):
        hidden = self.statistics(stats)
        if reports is not None:
            scale, shift = self.condition(reports).chunk(2, dim=1)
            hidden = hidden * (1 + scale) + shift
        return self.output(hidden).flatten().sigmoid()


def predict(model, stats, reports=None):
    model.eval()
    with torch.no_grad():
        return model(stats, reports).numpy()


def statistics_epochs(model, stats, outcomes, epochs=2):
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.001, weight_decay=0.01)
    for epoch in range(1, epochs + 1):
        model.train()
        for batch in torch.randperm(len(outcomes)).split(256):
            optimizer.zero_grad()
            (model(stats[batch]) - outcomes[batch]).square().mean().backward()
            optimizer.step()
        yield epoch


def statistics_models(stats, target):
    for seed in range(230, 235):
        torch.manual_seed(seed)
        model = Forecaster()
        for _ in statistics_epochs(model, stats, target):
            pass
        yield model


def standardized(scaler, values):
    return torch.tensor(np.nan_to_num(scaler.transform(values)), dtype=torch.float32)


def injury_coefficients(x, y, target, seasons, differences, prior=None):
    """Fit a correction to statistics errors on seasons held out inside TRAIN."""
    active = np.any(differences != 0, axis=1)
    if not active.any() or len(np.unique(seasons)) < 2:
        return np.zeros(differences.shape[1])
    residual = np.zeros(len(y))
    for season in np.unique(seasons[active]):
        fit = seasons != season
        evaluate = ~fit & active
        scaler = StandardScaler().fit(x[fit])
        models = statistics_models(standardized(scaler, x[fit]), target[fit])
        dev = standardized(scaler, x[evaluate])
        forecasts = np.mean([predict(model, dev) for model in models], axis=0, dtype=float)
        if prior is not None:
            forecasts = (forecasts + prior[evaluate]) / 2
        residual[evaluate] = y[evaluate] - forecasts
    # No intercept keeps the base probability for tied counts or missing reports.
    return Ridge(alpha=100, fit_intercept=False).fit(differences[active], residual[active]).coef_


def combine_forecasts(train_stats, train_gap, outcomes, eval_stats, eval_gap):
    """Late fusion of frozen forecasts. Pass out-of-fold TRAIN scores and no evaluation labels.

    The gap is Qwen's logit for Home minus its logit for Away. A small network learns
    an adjustment to the stats log odds. The one-input control measures recalibration alone.
    """
    from scipy.special import logit
    from sklearn.linear_model import LogisticRegression

    def scores(stats, gap):
        stats, gap = np.asarray(stats), np.asarray(gap)
        if stats.ndim != 1 or stats.shape != gap.shape or not len(stats) or not (
                np.all((stats >= 0) & (stats <= 1)) and np.isfinite(gap).all()):
            raise ValueError("Expected matched finite statistics probabilities and Qwen log odds")
        return np.column_stack((logit(np.clip(stats, 1e-5, 1 - 1e-5)), gap))

    x = scores(train_stats, train_gap)
    z = scores(eval_stats, eval_gap)
    y = np.asarray(outcomes)
    if y.shape != (len(x),) or set(np.unique(y)) != {0, 1}:
        raise ValueError("Expected binary TRAIN outcomes for both classes")
    scaler = StandardScaler().fit(x)
    train, evaluate = (torch.as_tensor(scaler.transform(v), dtype=torch.float32) for v in (x, z))
    labels = torch.tensor(y, dtype=torch.float32)

    def residual(width):
        forecasts = []
        with torch.random.fork_rng(devices=[]):
            for seed in range(230, 235):
                torch.manual_seed(seed)
                net = nn.Sequential(nn.Linear(width, 4), nn.Tanh(), nn.Linear(4, 1))
                nn.init.zeros_(net[-1].weight)
                nn.init.zeros_(net[-1].bias)
                optimizer = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=0.005)
                anchor = torch.tensor(x[:, 0], dtype=torch.float32)
                for _ in range(100):
                    optimizer.zero_grad()
                    p = (anchor + net(train[:, :width]).flatten()).sigmoid()
                    (p - labels).square().mean().backward()
                    optimizer.step()
                with torch.no_grad():
                    delta = net(evaluate[:, :width]).flatten()
                    forecasts.append((torch.from_numpy(z[:, 0]) + delta).sigmoid().numpy())
        return np.mean(forecasts, axis=0)

    qwen = LogisticRegression().fit(x[:, 1:], y).predict_proba(z[:, 1:])[:, 1]
    linear = LogisticRegression().fit(train.numpy(), y).predict_proba(evaluate.numpy())[:, 1]
    return {"qwen": qwen, "average": (eval_stats + qwen) / 2, "linear": linear,
            "stats_only": residual(1), "combined": residual(2)}


def trust_gate(train_stats, train_text, outcomes, eval_stats, eval_text, *,
               train_quality=None, eval_quality=None, train_seasons=None):
    """Learn the text weight on paired, earlier-season forecasts from two frozen models.

    Inputs are probabilities, with NaN for unavailable text. Optional quality columns describe
    the pregame sources. The gate sees confidence and disagreement without team identities.
    The least-squares constant blend is the control for learning a different weight per game.
    Supplying TRAIN season IDs emphasizes the largest seasonal increase in Brier relative
    to the statistical forecast. Seasons affect the loss only, never the gate's inputs.
    """
    def features(stats, text, quality):
        s, t = (np.asarray(v, dtype=float) for v in (stats, text))
        if s.ndim != 1 or not len(s) or t.shape != s.shape or not (
                ((0 <= s) & (s <= 1)).all() and (np.isnan(t) | ((0 <= t) & (t <= 1))).all()):
            raise ValueError("Expected aligned probabilities, with NaN only for missing text")
        seen = np.isfinite(t)
        delta = np.where(seen, t - s, 0.)
        x = np.column_stack((abs(s - .5), abs(s + delta - .5), abs(delta)))
        if quality is not None:
            q = np.asarray(quality, dtype=float)
            if q.ndim != 2 or len(q) != len(s) or not np.isfinite(q).all():
                raise ValueError("Expected a finite pregame quality matrix with one row per game")
            x = np.column_stack((x, q))
        return s, delta, seen, x

    s, d, seen, x = features(train_stats, train_text, train_quality)
    base, change, available, z = features(eval_stats, eval_text, eval_quality)
    y = np.asarray(outcomes, dtype=float)
    if x.shape[1] != z.shape[1] or y.shape != s.shape or not np.isin(y, (0., 1.)).all():
        raise ValueError("Check TRAIN outcomes and corresponding quality columns")

    group = None
    if train_seasons is not None:
        seasons = np.asarray(train_seasons)
        if seasons.shape != s.shape or not np.issubdtype(seasons.dtype, np.integer):
            raise ValueError("Expected an integer season ID per TRAIN game")
        _, index, counts = np.unique(seasons[seen], return_inverse=True, return_counts=True)
        if len(counts) > 1:
            group = torch.as_tensor(index, dtype=torch.long)
            sizes = torch.as_tensor(counts, dtype=torch.float32)

    # Minimize mean (s + w * d - y)^2 over a single weight in [0, 1].
    denom = d @ d
    constant = float(np.clip((d @ (y - s)) / denom, 0., 1.)) if denom else 0.
    weights = np.zeros_like(base)
    if denom and available.any():
        scaler = StandardScaler().fit(x[seen])
        train, evaluate = (torch.tensor(scaler.transform(v).clip(-4, 4), dtype=torch.float32)
                           for v in (x[seen], z[available]))
        error, shift = (torch.tensor(v[seen], dtype=torch.float32) for v in (s - y, d))
        start = np.clip(constant, .05, .95)
        offset = float(np.log(start / (1. - start)))
        with torch.random.fork_rng(devices=[]):
            for seed in range(230, 235):
                torch.manual_seed(seed)
                net = nn.Sequential(nn.Linear(x.shape[1], 4), nn.Tanh(), nn.Linear(4, 1))
                nn.init.zeros_(net[-1].weight)
                nn.init.zeros_(net[-1].bias)
                optimizer = torch.optim.Adam(net.parameters(), lr=.025, weight_decay=.0001)
                for _ in range(100):
                    optimizer.zero_grad()
                    weight = (net(train).flatten() + offset).sigmoid()
                    losses = (error + weight * shift).square()
                    loss = losses.mean()
                    if group is not None:
                        # Focus on harm from the blend, so inherently difficult
                        # seasons do not dominate. Smooth the maximum over years.
                        excess = losses - error.square()
                        risk = torch.zeros_like(sizes).index_add_(0, group, excess) / sizes
                        worst = .0005 * torch.logsumexp(risk / .0005, dim=0)
                        loss = .25 * excess.mean() + .75 * worst
                    loss.backward()
                    optimizer.step()
                with torch.no_grad():
                    weights[available] += (net(evaluate).flatten() + offset).sigmoid().numpy() / 5.
    return {"constant_weight": constant, "fixed": base + constant * change,
            "weight": weights, "gated": base + weights * change}


def fine_tune_reports(model, stats, reports, target, learning_rate, weights=None):
    model.statistics.requires_grad_(False)
    model.output.requires_grad_(False)
    model.eval()  # Keep dropout in the frozen statistics network disabled.
    optimizer = torch.optim.AdamW(
        model.condition.parameters(), lr=learning_rate, weight_decay=0.01
    )
    while True:
        optimizer.zero_grad()
        forecast = model(stats, reports)
        errors = (forecast - target).square()
        loss = errors.mean() if weights is None else (weights * errors).sum() / weights.sum()
        loss.backward()
        optimizer.step()
        yield model


def fit_forecasts(inputs, boosting_params):
    """Fit the published architecture on one split of the frozen worker bundle."""
    scaler = StandardScaler().fit(inputs["train_x"])
    train_vectors = inputs["train_v"].astype(float)
    # Preserve the component basis and input layout used by the published worker.
    pca = PCA(n_components=min(252, len(train_vectors) - 1), svd_solver="full").fit(train_vectors)
    report_scaler = StandardScaler().fit(pca.transform(train_vectors))
    stats, reports, masks = {}, {}, {}
    for split in ("train", "test"):
        stats[split] = standardized(scaler, inputs[split + "_x"])
        vectors = inputs[split + "_v"].astype(float)
        projected = (report_scaler.transform(pca.transform(vectors)) if len(vectors)
                     else np.zeros((0, pca.n_components_)))
        projected[:, 128:] = 0
        reports[split] = torch.tensor(np.pad(projected, ((0, 0), (0, 252 - projected.shape[1]))), dtype=torch.float32)
        masks[split] = inputs[split + "_mask"]

    target = torch.as_tensor(inputs["target"], dtype=torch.float32)
    weights = torch.as_tensor(inputs["weights"], dtype=torch.float32)
    paired = masks["train"]
    models = []
    for model in statistics_models(stats["train"], target):
        updates = fine_tune_reports(model, stats["train"][paired], reports["train"],
                                    target[paired], 0.001, weights=weights)
        for _ in range(33):
            next(updates)
        models.append(model)

    if "train_injuries" in inputs:
        coefficients = injury_coefficients(inputs["train_x"], inputs["train_y"], target,
                                           inputs["train_seasons"], inputs["train_injuries"],
                                           inputs.get("train_prior"))
    booster = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                            GradientBoostingClassifier(**boosting_params))
    booster.fit(inputs["train_x"], inputs["train_y"])
    predictions = {}
    for split, x in stats.items():
        off = np.mean([predict(model, x) for model in models], axis=0, dtype=float)
        on = off.copy()
        mask = masks[split]
        on[mask] = np.mean([predict(model, x[mask], reports[split]) for model in models],
                           axis=0, dtype=float)
        if split + "_prior" in inputs:
            prior = inputs[split + "_prior"]
            off = (off + prior) / 2
            on = (on + prior) / 2
        if "train_injuries" in inputs:
            adjustment = inputs[split + "_injuries"] @ coefficients
            off = np.clip(off + adjustment, 0, 1)
            on = np.clip(on + adjustment, 0, 1)
        predictions[split] = {"off": off, "on": on,
                              "gb": booster.predict_proba(inputs[split + "_x"])[:, 1]}
    return predictions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Directory containing initial.npz, final.npz and params.json")
    parser.add_argument("output", type=Path, help="Destination for the raw TRAIN, DEV and TEST probabilities (.npz)")
    args = parser.parse_args()
    boosting_params = json.loads((args.bundle / "params.json").read_text())
    probabilities = {}
    for archive, splits in [("initial", {"train": "train", "test": "dev"}), ("final", {"test": "test"})]:
        with np.load(args.bundle / (archive + ".npz")) as inputs:
            forecasts = fit_forecasts(inputs, boosting_params)
        for source, destination in splits.items():
            for model, values in forecasts[source].items():
                probabilities[destination + "_" + model] = values
    np.savez_compressed(args.output, **probabilities)


if __name__ == "__main__":
    main()
