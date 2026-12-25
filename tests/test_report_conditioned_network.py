import copy
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import torch
from scipy.special import ndtr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from experiment_dashboard import GROUPS, pilot_panel, render_study, scorecard, threshold_panel
from run_experiment import (brier_by_threshold, brier_components, injury_difference, injury_features, net_rating_prior,
                            previous_season_adjustment, score, simultaneous_brier)
from run_gradient_boosting import FEATURE_NAMES
from train_report_conditioned_network import (Forecaster, combine_forecasts, fine_tune_reports,
                                              injury_coefficients, trust_gate)


class SearchIntervalsTest(unittest.TestCase):
    def setUp(self):
        self.days = np.repeat(np.arange(18), [1, 2, 3] * 6)
        self.y = (self.days % 2).astype(float)
        self.models = {"stats": np.full(len(self.y), .5), "text": np.full(len(self.y), .7),
                       "constant": np.full(len(self.y), .4)}
        self.groups = {"quoted": self.days >= 0, "scouts": self.days < 12}

    def estimate(self, forecasts=None, groups=None):
        return simultaneous_brier(self.y, self.days, forecasts or self.models,
                                  groups or self.groups, ["stats"], repeats=1000)

    def test_murphy_terms_preserve_continuous_brier_with_and_without_balancing(self):
        y = np.array([0, 0, 1, 1, 1, 1])
        p = np.array([0, .21, .29, .45, .88, 1])
        for bins in (1, 5, 10, 20):
            for balanced in (False, True):
                terms = brier_components(y, p, bins=bins, balanced=balanced)
                weights = np.where(y, 1, 2) if balanced else None
                score = np.average((p - y) ** 2, weights=weights)
                self.assertAlmostEqual(terms["uncertainty"] + terms["calibration"]
                                       - terms["resolution"] + terms["within_bin"], score)
                if balanced:
                    self.assertAlmostEqual(terms["uncertainty"], .25)
        self.assertLess(brier_components(y, p)["within_bin"], 0)
        # Duplicating every minority outcome implements equal class weighting.
        for k, value in brier_components(y, p, balanced=True).items():
            self.assertAlmostEqual(value, brier_components(np.r_[y, y[:2]], np.r_[p, p[:2]])[k])

    def test_murphy_terms_cover_bin_edges_constant_forecasts_and_bad_inputs(self):
        perfect = brier_components([0, 1], [0, 1])
        self.assertEqual(perfect, dict(uncertainty=.25, calibration=0, resolution=.25, within_bin=0))
        self.assertAlmostEqual(brier_components([0, 1], [.29, .3])["resolution"], .25)
        flat = brier_components([1, 1], [.5, .5])
        self.assertEqual(flat, dict(uncertainty=0, calibration=.25, resolution=0, within_bin=0))
        for y, p in [([], []), ([0], []), ([0], [np.nan]), ([2], [0]), ([1], [-.1])]:
            with self.assertRaises(ValueError):
                brier_components(y, p)
        with self.assertRaises(ValueError):
            brier_components([1], [.1], balanced=True)
        with self.assertRaises(ValueError):
            brier_components([1], [.1], bins=0)

    def test_threshold_contributions_sum_to_every_loss(self):
        probabilities = np.linspace(0, 1, len(self.y))
        steps = np.linspace(0, 1, 6)
        portions = brier_by_threshold(self.y, probabilities, steps)
        self.assertTrue((portions >= 0).all())
        np.testing.assert_allclose(portions.sum(axis=1), (self.y - probabilities)**2)
        reverse = brier_by_threshold(1 - self.y, 1 - probabilities, steps)
        np.testing.assert_allclose(portions, reverse[:, ::-1], atol=1e-14)
        tied = brier_by_threshold([0, 1], [.5, .5], [0, .5, 1])
        np.testing.assert_allclose(tied, [[.25, 0], [0, .25]])
        for cuts in ([.2, 1], [0, .9], [0, .5, .5, 1]):
            with self.assertRaises(ValueError):
                brier_by_threshold(self.y, probabilities, cuts)

    def test_overlapping_groups_share_draws_and_cover_each_mean(self):
        result = self.estimate()
        self.assertEqual(result["days"], 18)
        self.assertEqual(result["draws"], 1000)
        for group, mask in self.groups.items():
            mean, lo, hi = result["intervals"][group]["stats"]["text"]
            self.assertAlmostEqual(mean, np.mean((.7 - self.y[mask]) ** 2 - (.5 - self.y[mask]) ** 2))
            self.assertLess(lo, mean)
            self.assertGreater(hi, mean)
        single = self.estimate({"stats": self.models["stats"], "text": self.models["text"]},
                               {"quoted": self.groups["quoted"]})
        self.assertGreaterEqual(result["critical"] + 1e-12, single["critical"])

    def test_same_day_replication_and_duplicate_forecasts(self):
        result = self.estimate()
        other = simultaneous_brier(np.repeat(self.y, 2), np.repeat(self.days, 2),
                                   {k: np.repeat(a, 2) for k, a in self.models.items()},
                                   {k: np.repeat(a, 2) for k, a in self.groups.items()},
                                   ["stats"], repeats=1000)
        self.assertAlmostEqual(result["critical"], other["critical"])
        duplicate = self.estimate({**self.models, "same": self.models["stats"]})
        self.assertEqual(duplicate["intervals"]["scouts"]["stats"]["same"], [0.] * 3)
        self.assertAlmostEqual(duplicate["critical"], result["critical"])

    def test_roundoff_is_a_tie_only_where_the_forecasts_match(self):
        baseline = np.linspace(.1, .9, len(self.y))
        changed = np.nextafter(baseline, self.y)
        changed[~self.groups["scouts"]] += (2 * self.y[~self.groups["scouts"]] - 1) * 1e-7
        result = self.estimate({"stats": baseline, "text": changed})["intervals"]
        self.assertEqual(result["scouts"]["stats"]["text"], [0.] * 3)
        gap = result["quoted"]["stats"]["text"][0]
        self.assertLess(gap, 0.)
        self.assertAlmostEqual(gap, np.mean((changed - self.y)**2 - (baseline - self.y)**2), places=14)

    def test_both_references_use_one_cutoff(self):
        result = simultaneous_brier(self.y, self.days, self.models, self.groups, ["stats", "text"], repeats=1000)
        rows = result["intervals"]["quoted"]
        a, lo, hi = rows["stats"]["text"]
        np.testing.assert_allclose(rows["text"]["stats"], [-a, -hi, -lo])
        self.assertNotIn("text", rows["text"])

    def test_rejects_unmatched_prices_or_bad_groups(self):
        for v in (np.nan, -1e-6, 1.1):
            wrong = self.models["text"].copy()
            wrong[-1] = v
            with self.assertRaisesRegex(ValueError, "probability"):
                self.estimate({**self.models, "text": wrong})
        for mask in (self.days == 0, self.days, self.days[:-1] < 4):
            with self.assertRaisesRegex(ValueError, "mask"):
                self.estimate(groups={"bad": mask})


class LateFusionTest(unittest.TestCase):
    def test_gate_learns_reliability_and_respects_missing_text(self):
        # Same two models in both groups. The quality flag identifies which one works.
        s = np.tile([.2, .8, .2, .8], 40)
        y = np.tile([0, 1, 1, 0], 40)
        q = np.tile([[0], [0], [1], [1]], (40, 1))
        rng = torch.get_rng_state()
        result = trust_gate(s, 1 - s, y, [.2, .2, .7, .8], [.8, .8, np.nan, .2],
                            train_quality=q, eval_quality=[[0], [1], [1], [1]])
        self.assertTrue(torch.equal(rng, torch.get_rng_state()))
        self.assertAlmostEqual(result["constant_weight"], .5)
        np.testing.assert_allclose(result["fixed"], [.5, .5, .7, .5])
        self.assertLess(result["weight"][0], .1)
        self.assertGreater(result["weight"][1], .9)
        self.assertEqual(result["weight"][2], 0.)
        self.assertEqual(result["gated"][2], .7)
        self.assertAlmostEqual(result["gated"][1], 1 - result["gated"][3], places=6)
        single = trust_gate(s, 1 - s, y, [.2], [.8], train_quality=q, eval_quality=[[1]])
        self.assertAlmostEqual(single["gated"][0], result["gated"][1], places=6)

    def test_season_gate_limits_a_change_that_hurts_one_year(self):
        # A rare season reverses the advice of an otherwise strong specialist.
        outcomes = np.repeat([1, 0], [150, 30])
        seasons = np.repeat([2018, 2019], [150, 30])
        args = np.full(180, .5), np.full(180, .9), outcomes, [.5, .5], [.9, np.nan]
        ordinary = trust_gate(*args)
        guarded = trust_gate(*args, train_seasons=seasons)
        self.assertGreater(ordinary["weight"][0], .65)
        self.assertLess(guarded["weight"][0], .15)
        self.assertEqual(guarded["gated"][1], .5)
        np.testing.assert_array_equal(guarded["fixed"], ordinary["fixed"])
        single = trust_gate(*args, train_seasons=np.ones_like(seasons))
        np.testing.assert_array_equal(single["weight"], ordinary["weight"])
        for wrong in (seasons[:-1], seasons[:, None], seasons.astype(float)):
            with self.assertRaisesRegex(ValueError, "season"):
                trust_gate(*args, train_seasons=wrong)

    def test_gate_has_no_signal_when_frozen_forecasts_agree(self):
        out = trust_gate([.3, .8], [.3, np.nan], [0, 1], [.6, .4], [.2, np.nan])
        np.testing.assert_array_equal(out["gated"], [.6, .4])
        np.testing.assert_array_equal(out["weight"], [0., 0.])
        for t in ([.3], [.3, np.inf], [.8, 1.1]):
            with self.assertRaises(ValueError):
                trust_gate([.3, .8], t, [0, 1], [.6], [.4])
        with self.assertRaises(ValueError):
            trust_gate([.3, .8], [.1, .6], [0, 1], [.6], [.4], train_quality=[[1], [0]])

    def test_evaluation_is_row_local_and_stats_only_control_is_blind_to_text(self):
        inputs = np.array([.2, .4, .4, .8, .5, .7]), np.array([-1., 1., -2., 3., -4., 2.]), [0, 1, 0, 1, 0, 1]
        rng = torch.get_rng_state()
        full = combine_forecasts(*inputs, [.4, .4, .6], [-2., 2., 1.])
        single = combine_forecasts(*inputs, [.4], [-2.])
        self.assertTrue(torch.equal(rng, torch.get_rng_state()))
        for name, values in full.items():
            self.assertTrue(((0 < values) & (values < 1)).all())
            self.assertAlmostEqual(values[0], single[name][0], places=6)
        self.assertEqual(full["stats_only"][0], full["stats_only"][1])
        self.assertGreater(full["combined"][1], full["combined"][0])

    def test_refuses_missing_forecasts_and_misaligned_training_rows(self):
        for args in [([.5], [1], [0, 1]), ([.5, .5], [0, np.nan], [1, 0]), ([.2, 2], [1, 2], [1, 0])]:
            with self.assertRaises(ValueError):
                combine_forecasts(*args, [.5], [1])


class AvailabilityTest(unittest.TestCase):
    def setUp(self):
        tip = datetime(2024, 11, 12, 23, tzinfo=timezone.utc)
        cutoff = tip - timedelta(hours=1)
        self.game = dict(game_id="g", game_date_et=tip.date(), scheduled_start_utc=tip,
                         home_team="Home Team", away_team="Away Team", home_abbr="H", away_abbr="A")
        self.report = dict(game_id="g", game_date_et=tip.date(), matchup="A@H", cutoff_utc=cutoff,
                           available_utc=cutoff, report_time_utc=cutoff,
                           teams_with_rows=["Away Team", "Home Team"])

    def row(self, text):
        return dict(self.report, text=text, text_sha256=hashlib.sha256(text.encode()).hexdigest())

    def test_extracts_status_column_in_either_order(self):
        home = ("Home Team Smith, James Out Injury/Illness - Foot; Out "
                "Ramos Jr., Jose Available - Green, Moe Out G League - Two-Way")
        away = ("Away Team Allen, Sam Doubtful Injury/Illness - Not Available; Injury "
                "Taylor, Joe Questionable Injury/Illness - Ankle")
        for text in (home + " " + away, away + " " + home):
            np.testing.assert_array_equal(injury_difference(self.game, self.row(text)), [1, -1, -1])

    def test_one_side_or_no_parseable_row_is_not_zero_absences(self):
        row = self.row("Home Team Lee, Kim Out Rest")
        row["teams_with_rows"] = ["Home Team"]
        self.assertIsNone(injury_difference(self.game, row))
        incomplete = self.row("Away Team Missing Home Team Lee, Kim Out Rest")
        self.assertIsNone(injury_difference(self.game, incomplete))

    def test_checks_actual_tipoff_both_timestamps_matchup_and_hash(self):
        row = self.row("Home Team Lee, Kim Out Rest Away Team Gray, Sam Available -")
        late = row["cutoff_utc"] + timedelta(seconds=1)
        for change in [dict(report_time_utc=late), dict(available_utc=late), dict(available_utc=None),
                       dict(available_utc=late, cutoff_utc=late), dict(matchup="H@A"),
                       dict(game_id="another"), dict(text=row["text"] + " changed")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                injury_difference(self.game, dict(row, **change))

    def test_unselected_and_early_seasons_do_not_read_the_supplement(self):
        games = {"seasons": np.array([2019, 2024]), "ids": np.array(["old", "future"])}
        with patch("pyarrow.parquet.read_table") as read:
            np.testing.assert_array_equal(injury_features(games, np.array([True, False])), np.zeros((2, 3)))
            read.assert_not_called()

    def test_strength_handles_openers_missing_data_and_back_to_backs(self):
        x = np.full((4, len(FEATURE_NAMES)), np.nan)
        x[:, FEATURE_NAMES.index("home_previous_games")] = [0, 10, 30, 10]
        x[:, FEATURE_NAMES.index("home_season_estimated_net_rating")] = [99, 6, np.nan, 6]
        x[:, FEATURE_NAMES.index("away_previous_games")] = [0, 30, 30, 10]
        x[:, FEATURE_NAMES.index("away_season_estimated_net_rating")] = [99, 4, 4, 6]
        x[:, FEATURE_NAMES.index("difference_back_to_back")] = [np.nan, 0, 1, -1]
        np.testing.assert_allclose(net_rating_prior(x), ndtr(np.array([2.3, 2.3, -2.3, 3.9]) / 13.5))

    def test_previous_season_uses_only_last_earlier_pregame_values_by_franchise(self):
        x = np.zeros((5, len(FEATURE_NAMES)))
        x[:, FEATURE_NAMES.index("home_season_estimated_net_rating")] = [0, 6, 100, 2, 100]
        x[:, FEATURE_NAMES.index("away_season_estimated_net_rating")] = [0, -4, 100, 4, -100]
        x[3, FEATURE_NAMES.index("home_previous_games")] = 10
        x[3, FEATURE_NAMES.index("away_previous_games")] = 30
        days = ["2013-11-02", "2013-04-16", "2012-11-02", "2014-01-02", "2013-04-18"]
        games = dict(x=x, ids=np.array(list("abcde")), dates=np.array(days),
                     seasons=np.array([2013, 2012, 2012, 2013, 2012]))
        fixtures = {key: dict(game_id=key, game_date_et=datetime.fromisoformat(day).date(),
                              season=int(year), home_abbr=home, away_abbr=away)
                    for key, day, year, home, away in zip("abcd", days, games["seasons"], "BAAA", "ABBB")}
        eligible = np.array([True, True, True, True, False])
        with patch("run_experiment.fixtures_for", return_value=fixtures) as read:
            delta = previous_season_adjustment(games, eligible)
            np.testing.assert_array_equal(read.call_args.args[0], list("abcd"))
            # The two franchises switch venues for the opener. Ten and thirty games
            # into the next season, the prior contributes one half and one quarter.
            prior = ndtr(np.array([-7.7, 4.3]) / 13.5)
            baseline = ndtr(np.array([2.3, .3]) / 13.5)
            np.testing.assert_allclose(delta[[0, 3]], (prior - baseline) / 2)
            np.testing.assert_array_equal(delta[[1, 2, 4]], np.zeros(3))
            fixtures["a"]["away_abbr"] = "C"
            with self.assertRaisesRegex(ValueError, "Missing prior-season rating"):
                previous_season_adjustment(games, eligible)
            fixtures["a"]["season"] = 2014
            with self.assertRaisesRegex(ValueError, "Wrong season or date"):
                previous_season_adjustment(games, eligible)

    def test_inner_fit_never_uses_the_predicted_season(self):
        seasons = np.repeat([2020, 2021, 2022], 2)
        x = np.arange(6, dtype=float)[:, None]
        target = torch.arange(6, dtype=torch.float32)
        differences = np.tile([1, 0, 0], (6, 1))
        folds = []

        def fit(stats, targets):
            folds.append(targets.tolist())
            yield lambda values: torch.full((len(values),), .5)

        with patch("train_report_conditioned_network.statistics_models", side_effect=fit), \
             patch("train_report_conditioned_network.predict", side_effect=lambda m, z: m(z).numpy()):
            weights = injury_coefficients(x, np.ones(6), target, seasons, differences)
            blended = injury_coefficients(x, np.ones(6), target, seasons, differences, np.zeros(6))
        self.assertEqual(folds, [[2, 3, 4, 5], [0, 1, 4, 5], [0, 1, 2, 3]] * 2)
        np.testing.assert_allclose(weights, [3 / 106, 0, 0])
        np.testing.assert_allclose(blended, [4.5 / 106, 0, 0])

    def test_market_scores_use_identical_games(self):
        forecasts = {k: np.array([.2, .8]) for k in ("off", "on", "gb")}
        result = score(np.ones(2, dtype=bool), np.zeros(2), forecasts, np.array([.5, np.nan]))
        self.assertEqual((result["market_games"], result["off_market_games"], result["on_market_games"]),
                         (1, .04, .04))
        current = scorecard({"scores": {"DEV": result}})
        self.assertIn("<td>0.25000</td><td>0.04000</td><td>0.04000</td>", current)
        del result["off_market_games"]
        self.assertIn("<td>0.25000</td><td>–</td><td>0.04000</td>", scorecard({"scores": {"DEV": result}}))

    def test_study_selects_lineup_control_and_limits_results_to_dev(self):
        delta = {"n": 2, "delta": .02, "day_ci95": [-.01, .05]}
        panel = {"title": "Both PDFs", "note": "Pregame material",
                 "games": dict(zip(GROUPS, (40, 4, 24, 2))),
                 "labels": {"DEV with reports": "DEV · 2 PDFs"},
                 "models": {"Lineup network · no prices": {"DEV with reports": .18},
                            "Encoder": {"DEV with reports": .20, "TEST": .12345, "network_delta": delta}}}
        html = render_study({"highlights": {"A & B": .18}, "notes": [], "panels": [panel],
                             "summary": "Overview", "method": "TRAIN only"})
        self.assertIn("A &amp; B", html)
        self.assertIn("DEV · 2 PDFs (2)", html)
        self.assertIn('<option value="network_delta">Lineup network · no prices</option>', html)
        self.assertNotIn("0.12345", html)
        self.assertNotIn("Compute budget", html)
        self.assertNotIn('id="panel-search"', html)
        other = dict(panel, title="Claude & Qwen")
        html = render_study({"highlights": {}, "notes": [], "panels": [panel, other],
                             "summary": "", "method": ""})
        self.assertEqual(html.count('id="panel-search"'), 1)
        self.assertIn('for="panel-search" aria-live="polite"', html)
        self.assertIn("Claude &amp; Qwen", html)
        self.assertNotIn("0.12345", html)
        self.assertNotIn('id="show-archive"', html)
        html = render_study({"highlights": {}, "notes": [], "panels": [dict(other, archived=True), panel],
                             "summary": "", "method": ""})
        self.assertEqual(html.count('id="show-archive"'), 1)
        self.assertIn('<details class="pilot" open><summary>Both PDFs', html)
        self.assertIn('data-archived hidden><summary>Earlier run · Claude &amp; Qwen', html)
        self.assertLess(html.index("Both PDFs"), html.index("Earlier run"))
        self.assertNotIn("0.12345", html)

    def test_preview_comparison_uses_token_totals_and_matched_reference(self):
        coverage = {"total": 5, "shared": 4, "clipped_selections": 3,
                    "old_tokens": 720, "eligible_tokens": 1800, "median_tokens": 360, "windows": 12}
        panel = {"title": "Previews", "note": "Paired",
                 "games": dict(zip(GROUPS, (5, 4, 5, 4))),
                 "models": {"Ranked sentences · first 190 tokens": {"DEV with reports": .2},
                            "Full article": {"DEV with reports": .19, "preview_delta": {
                                "n": 4, "delta": -.01, "day_ci95": [-.02, .01]}}}}
        study = {"summary": "", "method": "", "notes": [], "highlights": {}, "panels": [panel],
                 "preview_validation": {"coverage": {"TRAIN": coverage, "DEV": coverage}}}
        html = render_study(study)
        self.assertIn("<td>4 / 5</td><td>360</td><td>3 / 4</td><td>40.0%</td>", html)
        self.assertIn('<option value="preview_delta">Ranked sentences · first 190 tokens</option>', html)
        panel["models"]["Full article"]["preview_delta"]["n"] = 3
        with self.assertRaisesRegex(ValueError, "different DEV games"):
            render_study(study)

    def test_experiment_controls_use_matched_games(self):
        for key, control in (("article_delta", "MPNet · pooled article"), ("fixed_delta", "Fixed blend"),
                             ("numeric_delta", "Fourteen pregame features · logistic")):
            delta = {"n": 2, "delta": -.01, "day_ci95": [-.02, .01]}
            panel = {"title": "Reading", "note": "Matched",
                     "controls": {key: control},
                     "games": dict(zip(GROUPS, (9, 5, 4, 2))),
                     "models": {control: {"DEV with reports": .2},
                                "New": {"DEV with reports": .19, key: delta}}}
            self.assertIn(f'<option value="{key}">{control}</option>', pilot_panel(panel))
            delta["n"] += 1
            with self.assertRaisesRegex(ValueError, "different DEV games"):
                pilot_panel(panel)

    def test_report_control_labels_are_escaped_and_complete(self):
        key = "blind_delta"
        label = "Blind <column>"
        panel = {"title": "Writer", "note": "", "games": dict.fromkeys(GROUPS, 3),
                 "controls": {key: label}, "models": {label: {}, "Guided": {}}}
        with self.assertRaisesRegex(ValueError, "Incomplete paired comparisons"):
            pilot_panel(panel)
        panel["models"]["Guided"][key] = {"n": 3, "delta": .01, "day_ci95": [-.02, .03]}
        self.assertIn('value="blind_delta">Blind &lt;column&gt;</option>', pilot_panel(panel))
        panel["controls"] = {"TRAIN": label}
        with self.assertRaisesRegex(ValueError, "Invalid comparison key"):
            pilot_panel(panel)

    def test_pilot_panel_limits_display_to_matched_train_dev_cohorts(self):
        comparison = {"n": 2, "delta": -.01, "day_ci95": [-.02, .01]}
        row = {"DEV with reports": .2, "TEST": .12345, "paired_delta": comparison}
        panel = {"title": "Sample", "note": "Matched games",
                 "models": {"Published stats": {"DEV with reports": .21}, "A & B": row},
                 "games": dict(zip(GROUPS, (12, 3, 8, 2)))}
        html = pilot_panel(panel)
        self.assertIn('<details class="pilot"><summary>Sample</summary>', html)
        panel["dates"] = {"DEV with reports": ["2023-11-01", "2025-01-15"]}
        expanded = pilot_panel(panel, expanded=True)
        self.assertIn('<details class="pilot" open>', expanded)
        self.assertIn("<span>2023-11-01 to 2025-01-15</span>", expanded)
        self.assertNotIn("0.12345", html)
        self.assertIn("A &amp; B", html)
        self.assertIn("<td>–</td><td>–</td><td>–</td><td>0.20000</td>", html)
        self.assertIn("-0.01000 [-0.02000, +0.01000]", html)
        self.assertNotIn("Cutoff moneyline", html)
        self.assertIn("95% interval", html)
        self.assertNotIn("simultaneous", html)
        self.assertIn("simultaneous 95% intervals", pilot_panel({**panel, "simultaneous": True}))
        comparison["n"] = 1
        with self.assertRaises(ValueError):
            pilot_panel(panel)

    def test_threshold_panel_matches_models_and_hides_other_partitions(self):
        self.assertEqual(threshold_panel({}), "")
        data = {g: {"n": 8, "results": {"Lineups": {}, "Moneyline": {}, "<Text>": {}}} for g in GROUPS}
        study = {"reasoning": {"thresholds": {**data, "TEST": "hidden"}}}
        html = threshold_panel(study)
        self.assertNotIn("TEST", html)
        self.assertNotIn("<Text>", html)
        self.assertIn("&lt;Text&gt;", html)
        self.assertEqual(html.count('class="cut-row"'), 5)
        self.assertNotIn('class="components"', html)
        data["DEV"]["results"]["Lineups"]["components"] = {}
        with self.assertRaisesRegex(ValueError, "Missing Brier components"):
            threshold_panel(study)
        for item in data.values():
            for row in item["results"].values():
                row["components"] = {}
        self.assertEqual(threshold_panel(study).count('data-term="'), 5)
        del data["TRAIN"]["results"]["Lineups"]
        with self.assertRaisesRegex(ValueError, "Missing models"):
            threshold_panel(study)

    def test_pilot_reference_requires_the_same_set_of_games(self):
        change = {"n": 2, "delta": .01, "day_ci95": [-.02, .03]}
        panel = {"title": "Sample", "note": "", "games": dict(zip(GROUPS, (12, 3, 8, 2))),
                 "models": {"Published stats": {"DEV with reports": .21, "market_delta": change},
                            "Cutoff moneyline": {"DEV with reports": .20,
                                                 "paired_delta": {**change, "delta": -.01}}}}
        html = pilot_panel(panel)
        self.assertIn('<option value="market_delta">Cutoff moneyline</option>', html)
        self.assertIn('<span data-ref="market_delta" hidden>+0.01000', html)
        panel["models"]["Blend + prior season"] = {"DEV with reports": .21, "market_delta": change,
                                                  "paired_delta": {**change, "delta": 0}}
        panel["models"]["Published stats"]["previous_delta"] = {**change, "delta": 0}
        panel["models"]["Cutoff moneyline"]["previous_delta"] = {**change, "delta": -.01}
        self.assertIn('<option value="previous_delta">Blend + prior season</option>', pilot_panel(panel))
        change["n"] = 1
        with self.assertRaisesRegex(ValueError, "different DEV games"):
            pilot_panel(panel)
        del panel["models"]["Cutoff moneyline"]
        with self.assertRaisesRegex(ValueError, "Incomplete paired"):
            pilot_panel(panel)


class FrozenStatisticsTest(unittest.TestCase):
    def test_report_tuning_only_changes_report_parameters(self):
        torch.manual_seed(230)
        model = Forecaster().eval()
        x = torch.randn(12, 252)
        reports = torch.randn_like(x)
        target = torch.linspace(0.1, 0.9, len(x))
        before = model(x).detach()
        self.assertTrue(torch.equal(before, model(x, reports)))
        initial = {k: v.clone() for k, v in model.state_dict().items()}
        updates = fine_tune_reports(model, x, reports, target, 0.001)
        for _ in range(5):
            tuned = next(updates)
            for key, tensor in tuned.state_dict().items():
                if not key.startswith("condition."):
                    self.assertTrue(torch.equal(initial[key], tensor), key)
            self.assertTrue(torch.equal(before, tuned(x)))
            self.assertFalse(torch.equal(before, tuned(x, reports)))

    def test_fractional_weight_matches_full_batch_repetition(self):
        torch.manual_seed(230)
        model = Forecaster().eval()
        repeated = copy.deepcopy(model)
        stats = torch.randn(4, 252)
        reports = torch.randn_like(stats)
        target = torch.rand(4)
        counts = torch.tensor([5, 4, 4, 4])
        indices = torch.arange(4).repeat_interleave(counts)
        weighted = fine_tune_reports(model, stats, reports, target, 0.001, weights=counts / 4)
        duplicated = fine_tune_reports(repeated, stats[indices], reports[indices], target[indices], 0.001)
        for _ in range(3):
            next(weighted)
            next(duplicated)
        torch.testing.assert_close(model(stats, reports), repeated(stats, reports))
