"""End-to-end pilot orchestration on synthetic games: research rounds, rows, Bedrock teacher stages, bundle."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import teacher_transport as bedrock
import scouting as pilot
import scouting_prompts as research
import pregame_contract as contract
import local_research
import test_scouting_prompts as research_fixture
import test_pregame_contract as contract_fixture




def role(provider, model, bedrock_id):
    return {"api": {"provider": provider, "model": model, "context_window_tokens": 128000, "max_output_tokens": 16000},
            "bedrock_model_id": bedrock_id, "region": "us-west-2",
            "price_per_million_input_usd": 0.15, "price_per_million_output_usd": 0.6}


def ready_config():
    config = pilot.load_config()
    config.update(candidate_games=24, pilot_games=16)
    config["teacher"] = role("openai", "gpt-oss-120b", "openai.gpt-oss-120b-1:0")
    config["reviewer"] = role("deepseek", "deepseek-v3.2", "deepseek.v3-2")
    return config


class FakeBedrock:
    def __init__(self, fail_stage=None):
        self.calls, self.fail_stage = [], fail_stage

    def converse(self, **params):
        payload = json.loads(params["messages"][0]["content"][0]["text"])
        self.calls.append(params["modelId"])
        if "normalized_postgame_sources" in payload:
            text = {"general": [{"observation": "Brown did not play.", "foreseeable_signal": "Pregame rotation uncertainty.",
                                 "unforeseeable": "The outcome was uncertain.", "citations": [{"source_id": "p1", "page": 1, "lines": [1]}]}],
                    "timeline": ["Observed after tipoff."], "market_view": "Unavailable."}
        elif "candidate" in payload:
            text = {"decisions": [research_fixture.review_decision(f) for f in research.all_findings(payload["candidate"])],
                    "report_verdict": "supported", "report_reason": "Supported and qualified."}
        else:
            text = {"modules": [research_fixture.module_output(m) for m in research.MODULES]}
        return {"output": {"message": {"content": [{"text": json.dumps(text)}]}}, "stopReason": "end_turn",
                "usage": {"inputTokens": 1000, "outputTokens": 200}}


class FakeNumeric:
    def __init__(self, games):
        self.games = games
        self.booster_seasons = []

    def features(self, game_id):
        features = {name: 0.0 for name in contract.FEATURE_NAMES}
        return features, {"history_max_date": "2024-01-01", "history_game_ids": ["prior-feature-game"],
                          "normalized_history_sha256": "d" * 64, "features_sha256": research.value_hash(features)}

    def booster(self, season):
        self.booster_seasons.append(season)
        return {"training_max_date": "2023-12-01", "imputer_fit_max_date": "2023-12-01", "training_game_ids": ["earlier-game"],
                "training_inputs_sha256": "b" * 64, "feature_schema_sha256": research.value_hash(list(contract.FEATURE_NAMES)),
                "model_sha256": "c" * 64}


def run_scouting(run, config, games):
    prepared = pilot.stage_research(run, config, games)
    directory = Path(prepared["round"])
    def generate(batch, limit):
        # Deliberately short, uncited text checks that raw responses are retained.
        return [{"text": "  Original writer output.  ", "finish_reason": "length"} for messages in batch]
    pilot.generate_scouting(directory, pilot.read_json(directory / "request.json"), str.split, generate)
    return pilot.stage_ingest(run, directory, games)


class PilotEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.games = {f"g{i}": contract_fixture.fixture_game(f"g{i}") for i in range(16)}
        for game in cls.games.values():
            home = game["sources"][0]
            home["source_kind"] = "pdf"
            home["pages"][1]["lines"] = [{"line": 1, "text": "Second page of the original notes about the home team."}]
            away = copy.deepcopy(home)
            away.update(source_id="s2", publisher="MIA", sha256="b"*64)
            game["sources"].append(away)
        cls.config = ready_config()

    def test_teacher_first_inference_reuses_exact_pregame_messages(self):
        games = {"g0": self.games["g0"]}
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(pilot.stage_research(temp, self.config, games)["round"])
            spec = pilot.read_json(directory / "request.json")
            spec["config"]["teacher_first"] = True
            game = spec["games"][0]
            expected = [pilot.direct_scout_messages(game, game["packets"], role)[0]
                        for role in research.SCOUT_ROLES]
            def final(batch, limit):
                self.assertEqual(batch, expected)
                return [{"text": "scout report", "finish_reason": "stop"} for _ in batch]
            pilot.generate_scouting(directory, spec, str.split, self.fail, generate_final=final)

    def test_production_writer_keeps_base_reads_and_adapts_all_three_final_sections(self):
        games = {"g0": self.games["g0"]}
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(pilot.stage_research(temp, self.config, games)["round"])
            spec = pilot.read_json(directory / "request.json")
            def response(text):
                return lambda batch, limit: [{"text": text, "finish_reason": "stop"} for _ in batch]
            pilot.generate_scouting(directory, spec, str.split, response("source reading"),
                                    generate_final=response("adapted report"))
            trace = pilot.read_json(directory / "output/g0/trace.json")
            self.assertTrue(all(c["text"] == "source reading" for c in trace["calls"] if "publisher" in c))
            final = [c["text"] for c in trace["calls"] if "publisher" not in c]
            self.assertEqual(final, ["adapted report"] * 3)

    def postgame(self):
        records = {}
        for game_id in self.games:
            record = json.loads(json.dumps(research_fixture.postgame()).replace("2025", "2024"))
            record["game_id"] = game_id
            records[game_id] = record
        return records

    def test_deferred_controller_uses_only_packed_inputs_and_scout_files(self):
        games = dict(list(self.games.items())[:2])
        numeric = FakeNumeric({gid: {"season": 2023} for gid in games})
        with tempfile.TemporaryDirectory() as directory:
            run, remote = Path(directory) / "local", Path(directory) / "controller"
            run_scouting(run, self.config, games)
            pilot.write_json(run / "games.json", {"game_ids": list(games)})
            (run / "postgame").mkdir()
            (run / "postgame/records.jsonl").write_bytes(pilot.encode(self.postgame()[gid] for gid in games))
            with patch.object(pilot, "load_games", return_value=games), patch.object(pilot, "Numeric", return_value=numeric):
                bundle = pilot.stage_teacher_pack(run, after_scouting=True)
            with tarfile.open(bundle["input"]) as archive:
                archive.extractall(remote, filter="data")
            outputs = Path("research/rounds/000-researcher/output")
            (remote / outputs).symlink_to(run / outputs, target_is_directory=True)
            with (patch.dict(sys.modules, {"nba_dataset": None, "pyarrow": None}),
                  patch.object(pilot, "Numeric", side_effect=AssertionError("unavailable on controller"))):
                self.assertEqual(pilot.stage_rows(remote, self.config), {"rows": 2})
            self.assertEqual(list(sorted(pilot.load_rows(remote))), sorted(games))

    def test_pilot_uses_four_teacher_calls_per_game_at_learning_run_size(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            progress = run_scouting(run, self.config, self.games)
            self.assertEqual(len(progress["reports"]), 16)
            seasons = [2022, 2023] * 8
            numeric = FakeNumeric({gid: {"season": season} for gid, season in zip(self.games, seasons)})
            self.assertEqual(pilot.stage_rows(run, self.config, self.games, numeric=numeric)["rows"], 16)
            self.assertEqual(numeric.booster_seasons, seasons)
            rows, postgame = pilot.load_rows(run), self.postgame()
            dry = pilot.stage_teacher(run, self.config, dry_run=True, rows=rows, postgame=postgame)
            self.assertTrue(dry["dry_run"]); self.assertEqual(dry["requests"], 16); self.assertGreater(dry["worst_case_cents"], 0)
            client = FakeBedrock()
            result = pilot.stage_teacher(run, self.config, client=client, rows=rows, postgame=postgame)
            self.assertEqual(result["games"], {"ready_for_manual_review": 16})
            self.assertEqual(client.calls, [self.config["teacher"]["bedrock_model_id"]] * 64)
            again = FakeBedrock()
            self.assertEqual(pilot.stage_teacher(run, self.config, client=again, rows=rows, postgame=postgame), result)
            self.assertEqual(again.calls, [])

    def test_scouting_completes_once_and_retains_raw_uncited_sections(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            result = run_scouting(run, self.config, {"g0": self.games["g0"]})
            report = Path(result["reports"][0])
            self.assertEqual(report.read_text().count("  Original writer output.  "), 3)
            trace = pilot.read_json(report.with_name("trace.json"))
            self.assertEqual([r["role"] for r in trace["calls"] if "publisher" not in r],
                             list(research.SCOUT_ROLES))
            self.assertEqual(len(trace["calls"]), 7)
            self.assertFalse((run / "teacher").exists())

    def test_single_selected_game_continues_truncated_output_and_pairs_role_scoped_examples(self):
        selected = dict(list(self.games.items())[:2])

        class Teacher(FakeBedrock):
            def converse(self, **params):
                self.calls.append(params)
                continuation = len(params["messages"][0]["content"]) > 1
                return {"output": {"message": {"content": [{"text": "complete." if continuation else "Original <draft> "}] }},
                        "stopReason": "end_turn" if continuation else "max_tokens",
                        "usage": {"inputTokens": 100, "outputTokens": 30}}

        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            run_scouting(run, self.config, selected)
            pilot.stage_rows(run, self.config, games=selected, numeric=FakeNumeric(selected),
                             seasons={gid: 2023 for gid in selected})
            client = Teacher()
            result = pilot.stage_teacher(run, self.config, client=client, postgame=self.postgame(), game_id="g1")
            self.assertEqual(result["games"], {"ready_for_manual_review": 1})
            self.assertEqual(len(client.calls), 8)
            roots = [json.loads(call["messages"][0]["content"][0]["text"]) for call in client.calls[::2]]
            self.assertTrue(all(p["game"]["game_id"] == "g1" and p["output_schema"] == "prose" for p in roots))
            self.assertEqual([p["role"] for p in roots[1:]], list(research.SCOUT_ROLES))
            for payload in roots[1:]:
                self.assertEqual(payload["training_only_postmortem"], "Original <draft> complete.")
                evidence = payload["pregame_evidence"]
                for team in (payload["game"]["home_abbr"], payload["game"]["away_abbr"]):
                    self.assertEqual(f"[{team} packet p." in evidence, team in payload["publishers"])
            review = Path(pilot.stage_inspect(run)["review"]).read_text()
            self.assertEqual(review.count("Original &lt;draft&gt; complete."), 4)
            self.assertEqual(review.count("Teacher rewrite"), 3)
            self.assertNotIn("Concept labels", review)
            self.assertFalse((run / "teacher/reviews/g0.json").exists())
            self.assertFalse((run / "bundle").exists())

    def test_unready_config_blocks_paid_teacher_work(self):
        config = pilot.load_config()
        config["teacher"]["price_per_million_input_usd"] = None
        blockers = pilot.readiness(config)
        self.assertTrue(any(b.startswith("teacher") for b in blockers))
        with tempfile.TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, "not ready"):
            pilot.stage_teacher(directory, config, rows={}, postgame={})
        self.assertEqual(pilot.readiness(ready_config()), [])

    def test_candidate_selection_is_deterministic_and_spread(self):
        rows = [{"game_id": f"x{i}", "split": "train", "season": 2022 + i % 2, "p_boost": (i % 10) / 10 + .05, "forecast_eligible": True,
                 "game_date_et": f"{2023 + i % 2}-01-{i % 28 + 1:02d}",
                 "home_abbr": ["CLE", "DET", "MEM"][i % 3], "away_abbr": "PHI",
                 "sources": [{"publisher": ["CLE", "DET", "MEM"][i % 3], "source_kind": "pdf"}]} for i in range(60)]
        pairs = {r["game_id"]: {"home": r["home_abbr"], "away": "PHI", "home_format": "pdf", "away_format": "pdf"}
                 for r in rows[1:]}
        pairs["x1"]["away_format"] = "pdf_excerpt"
        pairs["x2"]["away_format"] = "html_notes"
        for split, season in (("dev", 2024), ("test", 2025)):
            rows.append(dict(rows[3], game_id=split, split=split, season=season))
            pairs[split] = pairs["x3"]
        config = dict(self.config, candidate_games=12)
        first, second = pilot.choose_candidates(rows, config, pairs), pilot.choose_candidates(rows, config, pairs)
        self.assertEqual([r["game_id"] for r in first], [r["game_id"] for r in second])
        self.assertEqual(len({r["sources"][0]["publisher"] for r in first}), 3)
        self.assertLess(min(r["p_boost"] for r in first), .2); self.assertGreater(max(r["p_boost"] for r in first), .8)
        all_pdf = pilot.choose_candidates(rows, dict(config, candidate_games=57), pairs)
        self.assertEqual({r["game_id"] for r in all_pdf}, set(pairs) - {"x1", "x2", "dev", "test"})
        self.assertEqual({r["season"] for r in all_pdf}, {2022, 2023})
        all_formats = pilot.choose_candidates(rows, dict(config, candidate_games=59, pdf_only=False), pairs)
        self.assertEqual({r["game_id"] for r in all_formats}, set(pairs) - {"dev", "test"})

    def test_one_publisher_cannot_be_used_for_both_teams(self):
        game = self.games["g0"]
        source = game["sources"][0]
        with self.assertRaisesRegex(ValueError, "requires both teams"):
            pilot.with_team_notes(dict(game, sources=[source, dict(source, source_id="second")]))

    def test_local_research_keeps_role_evidence_separate(self):
        calls = []
        def answer(requests, limit, **context):
            calls.append(requests)
            if "publisher" not in context:
                return {role: "supported " * 155 + "[CLE p.1] [PHI p.1]" for role in requests}
            return {role: f"observation by {role} from {context.get('publisher', 'final')}" for role in requests}
        local_research.research({"home_abbr": "CLE", "away_abbr": "PHI", "game_date_et": "2024-02-12"},
                                {"CLE": ["home source"], "PHI": ["away source"]}, str.split, answer)
        self.assertEqual([list(c) for c in calls], [["Home team", "Matchup"], ["Away team", "Matchup"],
                                                   ["Home team", "Away team", "Matchup"]])
        for call in calls[:2]:
            a, b = call.values()
            self.assertEqual(a.split("End of source.")[0], b.split("End of source.")[0])
        self.assertNotIn("away source", calls[2]["Home team"])
        self.assertNotIn("home source", calls[2]["Away team"])
        self.assertIn("Passage: home source", calls[2]["Matchup"])
        self.assertIn("Passage: away source", calls[2]["Matchup"])
        self.assertNotIn("observation by", calls[2]["Matchup"])

    def test_mostly_unreadable_pdf_stops_local_scouting(self):
        pages = [{"lines": [{"text": line}]} for line in
                 ("➢", "%26\x02\x07\x01" * 250, "Boston 11–5 at Golden State 8–8 " * 5)]
        source = {"publisher": "PHI", "source_kind": "pdf", "pages": pages}
        with patch.object(local_research, "with_team_notes", return_value={"sources": [source]}):
            with self.assertRaisesRegex(ValueError, "2/3 PDF pages"):
                local_research.packets_for({})


class BedrockTransportTests(unittest.TestCase):
    def setUp(self):
        self.row, _, self.gold = contract_fixture.fixture_case()
        self.spec = role("openai", "gpt-oss-120b", "openai.gpt-oss-120b-1:0")
        self.request = self.gold["teacher_request"]
        self.registry = pilot.registry_for({self.row["game_id"]: self.row}, [self.request], "f" * 64)

    def test_cached_answer_cap_and_stop_reasons(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeBedrock()
            record = bedrock.submit(self.request, self.spec, self.registry, directory, cap_cents=100, client=client)
            self.assertEqual((record["status"], record["finish_reason"]), ("complete", "end_turn"))
            self.assertEqual(record["cost_cents"], 1)  # ceil(1000*0.15 + 200*0.6 per million -> 0.027 cents)
            self.assertEqual(bedrock.submit(self.request, self.spec, self.registry, directory, cap_cents=100, client=client), record)
            self.assertEqual(len(client.calls), 1)
        with tempfile.TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, "Spend cap"):
            bedrock.submit(self.request, self.spec, self.registry, directory, cap_cents=0, client=FakeBedrock())
        self.assertEqual(bedrock.STOP_REASONS["max_tokens"], "length")

    def test_provider_errors_are_retried_then_recorded_without_cost(self):
        class Throttled(Exception):
            response = {"Error": {"Code": "ThrottlingException"}}
        class Failing:
            calls = 0
            def converse(self, **params):
                Failing.calls += 1
                raise Throttled("slow down")
        with tempfile.TemporaryDirectory() as directory:
            record = bedrock.submit(self.request, self.spec, self.registry, directory, cap_cents=100, client=Failing(),
                                    sleep=lambda seconds: None)
            self.assertEqual((record["status"], record["cost_cents"], Failing.calls), ("error", 0, 4))
            self.assertIn("ThrottlingException", record["error"])
            recovered = bedrock.submit(self.request, self.spec, self.registry, directory, cap_cents=100,
                                       client=FakeBedrock(), retry_throttled=True)
            self.assertEqual(recovered["status"], "complete")
            self.assertEqual(recovered["prior_errors"][0]["error"], record["error"])

    def test_unauthorized_requests_never_reach_bedrock(self):
        client = FakeBedrock()
        registry = dict(self.registry, authorized_training_requests={})
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            bedrock.submit(self.request, self.spec, registry, directory, cap_cents=100, client=client)
        self.assertEqual(client.calls, [])

    def test_converse_params_merge_user_turns(self):
        envelope = {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "A"}, {"role": "user", "content": "B"}],
                    "max_output_tokens": 50}
        params = bedrock.converse_params(envelope, self.spec)
        self.assertEqual(params["messages"], [{"role": "user", "content": [{"text": "A"}, {"text": "B"}]}])
        self.assertEqual(params["inferenceConfig"], {"maxTokens": 50, "temperature": 0})


class SpecialistTest(unittest.TestCase):
    def setUp(self):
        # These fixtures describe invented games. Never join them to local
        # injury reports that happen to be installed on the developer's Mac.
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(pilot, "ROOT", root))
        stamp = "2022-12-10T21:00:00Z"
        self.packet = dict(split="train", game_date="2022-12-10", cutoff=stamp, tipoff="2022-12-10T22:00:00Z",
                           source={s: [stamp] for s in ("home", "away", "injury")},
                           evidence={"H1": "Home signal", "A1": "Away signal"})
        self.dev = dict(self.packet, split="dev", game_date="2024-01-20", cutoff="2024-01-20T21:00:00Z",
                        tipoff="2024-01-20T22:00:00Z")
        self.calls = []

    def ask(self, role, system, prompt):
        self.calls.append(role)
        if role == "postmortem":
            self.assertEqual(json.loads(prompt)["postgame"], {"home": 99})
            return "M1 H2 A9 H2 The result was 99"
        self.assertNotIn("postgame", prompt)
        self.assertNotIn("99", prompt)
        if role in ("teacher", "control"):
            self.assertNotRegex(prompt, r"\b[HAM][0-9]+\b")
            self.assertIn("away could spread the floor", prompt)
            if role == "teacher":
                self.assertEqual(prompt.count("[Read closely]"), 2)
                self.assertIn("[Read closely] home could spread the floor", prompt)
                self.assertIn("[Read closely] matchup gets a second chance", prompt)
            else:
                self.assertNotIn("[Read closely]", prompt)
            return "The weak side could decide this one."
        if role != "matchup":
            self.assertNotIn("Home signal" if role == "away" else "Away signal", prompt)
        return f"{role} gets a second chance.\n\n{role} could spread the floor and attack."

    def test_shared_card_and_final_probability(self):
        values = dict.fromkeys(research.DIRECTIONS, 0.)
        values.update(rest=.18, stars=-.94, glass=2.15, finishing=.20)
        reports = {s: f"{s} could improve its 40% shooting." for s in research.SPECIALIST_TASKS}
        card = research.direction_card(values)
        self.assertIn("rest even", card)
        self.assertIn("stars AA", card)
        self.assertIn("glass HHHHH", card)
        self.assertIn("finishing H", card)
        _, _, local = research.column_context(reports, card)
        system, prompt = research.forecast_request(reports, values)
        self.assertEqual(local[0]["content"], system)
        self.assertTrue(prompt.startswith(local[1]["content"] + "\n\n"))
        self.assertEqual(prompt.count("40% shooting"), 3)
        self.assertNotIn("2.15", prompt)
        prose = "Home is hitting 46% of its corner threes.\n"
        self.assertEqual(research.column_probability(prose + "**Home win probability: 62.5%**"), .625)
        for answer in (prose, "Home win probability = 20%", prose + "Home win probability = 101%",
                       prose + "Away win probability = 60%", prose + "Home win probability = 44%\nAn extra note.",
                       "The final score was tied.\nHome win probability = 42%"):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                research.column_probability(answer)
        for bad in (dict(values, winner=1), dict(values, rest=True), dict(values, stars=float("nan")), {}):
            with self.assertRaises(ValueError):
                research.forecast_request(reports, bad)
        with self.assertRaises(ValueError):
            research.forecast_request(dict(reports, home="[Read closely] Watch this action."), values)

    def test_adjustments_share_the_card_and_exclude_the_final_probability(self):
        report = {role: "Could a deep drop invite pull-ups?" for role in research.SPECIALIST_TASKS}
        signals = dict.fromkeys(research.DIRECTIONS, .24)
        system, prompt = research.forecast_request(report, signals, adjustments=True)
        standard, base = research.forecast_request(report, signals)
        self.assertEqual(system, standard)
        self.assertTrue(prompt.startswith(base.split(research.FINAL_REPORT_TASK)[0]))
        self.assertIn(research.MATCHUP_ADJUSTMENTS, prompt)
        self.assertNotIn(research.FINAL_REPORT_TASK, prompt)
        column = "Home can force the switch on the second screen.\n"
        end = "\n\nHome win probability = 53%"
        good = column + "**New evidence = H, AA, 0, HHH**" + end
        self.assertEqual(research.column_probability(good), .53)
        self.assertEqual(research.adjustment_codes(good), (1, -2, 0, 3))
        bad = (column + end, "New evidence = H, AA, 0, 0" + end, good.replace("HHH", "HA"),
               good.replace("HHH", "AAAA"), good.replace("AA,", ""), good.replace("Home can", "Final score"))
        for text in bad:
            with self.subTest(text=text), self.assertRaises(ValueError):
                research.adjustment_codes(text)

    def test_forecast_replays_scout_receipts_and_keeps_teacher_out(self):
        run = pilot.ROOT / "study"
        packets = {"game1": self.packet, "game2": self.dev}
        signals = {g: dict.fromkeys(research.DIRECTIONS, .19) for g in packets}
        pilot.write_json(run / "pregame.json", packets)
        pilot.write_json(run / "postgame.json", {"game1": {"home": 99}})

        def make_reports(model, system, prompt, effort):
            text = "H1" if "postmortem" in system else "Watch the weak side."
            return dict(result=text, usage={}, stop_reason="end_turn")

        with patch.object(pilot, "stanford_completion", side_effect=make_reports):
            pilot.specialist_run(run, stanford=True, include_dev=True)
        (run / "postgame.json").unlink()
        pilot.write_json(run / "targets.json", {"game1": "Do not show the teacher"})
        with patch.object(pilot, "stanford_completion") as api:
            with self.assertRaises(ValueError):
                pilot.forecast_reports(run, signals)
            check = pilot.forecast_reports(run, signals, dry_run=True, include_dev=True)
            self.assertEqual((check["games"], check["cached"]), (2, 0))
            self.assertFalse((run / "forecasts.jsonl").exists())
            api.assert_not_called()
            api.side_effect = [
                dict(result="Watch the weak side.", usage={}, stop_reason="end_turn"),
                dict(result="Coach the help.\nHome win probability = 55%", usage={}, stop_reason="end_turn"),
                dict(result="Protect the paint.\nHome win probability = 45%", usage={}, stop_reason="end_turn"),
            ]
            for _ in range(2):
                pilot.forecast_reports(run, signals, stanford=True)
            self.assertEqual(api.call_count, 2)
            for _ in range(2):
                result = pilot.forecast_reports(run, signals, stanford=True, include_dev=True, workers=2)
                self.assertEqual(result["inputs"], check["inputs"])
                self.assertEqual((result["forecasts"], result["invalid"]), (2, 0))
            self.assertEqual(api.call_count, 3)
            for call in api.call_args_list:
                text = call.args[2]
                self.assertEqual(text.count("Watch the weak side."), 3)
                self.assertNotRegex(text, r"99|teacher|game1|game2|Read closely")
                self.assertIn("Overall advantage?", text)
            api.side_effect = [
                dict(result="Plain.\nHome win probability = 43%", usage={}, stop_reason="end_turn"),
                dict(result="Drop.\nNew evidence = 0, H, 0, A\nHome win probability = 51%", usage={}, stop_reason="end_turn"),
            ]
            for _ in range(2):
                adjusted = pilot.forecast_reports(run, signals, stanford=True, adjustments=True)
                self.assertEqual(adjusted["forecasts"], 1)
                self.assertNotEqual(adjusted["inputs"], check["inputs"])
            self.assertEqual(api.call_count, 5)
            self.assertEqual(pilot.forecast_reports(run, signals, include_dev=True, dry_run=True)["cached"], 2)
            self.assertEqual(pilot.forecast_reports(run, signals, include_dev=True, dry_run=True, adjustments=True)["cached"], 1)
            changed = copy.deepcopy(signals)
            changed["game1"]["rest"] = 2.
            with self.assertRaisesRegex(ValueError, "context changed"):
                pilot.forecast_reports(run, changed, stanford=True)
            stale = pilot.read_json(run / "reports.json")
            stale["game2"]["home"] = "Changed report."
            pilot.write_json(run / "reports.json", stale)
            with self.assertRaisesRegex(ValueError, "report changed"):
                pilot.forecast_reports(run, signals, include_dev=True, stanford=True)
            self.assertEqual(api.call_count, 5)

    def test_invalid_column_does_not_retry_provider_errors_or_pick_a_winner(self):
        calls = []

        def invalid(game, role, system, prompt):
            calls.append(role)
            return "Home dominates.\nHome win probability = 108%"

        self.assertIsNone(pilot.forecast_column(invalid, "game1", "sys", "input"))
        self.assertEqual(calls, ["forecast", "forecast_retry"])

        def broken(*args):
            raise ValueError("Changed receipt")

        with self.assertRaisesRegex(ValueError, "Changed receipt"):
            pilot.forecast_column(broken, "game1", "sys", "input")

    def test_only_paragraph_ids_cross_from_postmortem_to_teacher(self):
        reports = research.specialist_reports(self.packet, self.ask)
        summary = research.hindsight_target(self.packet, reports, {"home": 99}, self.ask)
        self.assertEqual(self.calls, ["home", "away", "matchup", "postmortem", "teacher"])
        self.assertEqual(summary, "The weak side could decide this one.")
        with self.assertRaisesRegex(ValueError, "No pregame paragraphs"):
            research.hindsight_target(self.packet, reports, {}, lambda *_: "A9 H42")
        dev = self.dev
        with self.assertRaisesRegex(ValueError, "Postmortems require"):
            research.hindsight_target(dev, reports, {}, self.ask)

    def test_keeps_long_prose_numbers_rest_and_rotations(self):
        self.packet["skipped"] = {"home": "no excerpts"}
        self.packet["evidence"].update(H2="calendar days since playing 1", H9="Pace 99", H10="Home B 34 min",
                                       A2="calendar days since playing 2")
        prose = "On the back-to-back, can B keep closing out to the corner?\n\n" + "Attack the gap. " * 150

        def generate(role, system, prompt):
            self.assertIn("December", prompt)
            self.assertEqual("1 night off" in prompt, role != "home")
            for phrase in ("back-to-back", "Pace 99", "Home B 34 min"):
                self.assertEqual(phrase in prompt, role != "away")
            self.assertIn(research.SPECIALIST_TASKS[role], prompt)
            return prose

        results = research.specialist_reports(self.packet, generate)
        self.assertEqual(results, dict.fromkeys(["home", "away", "matchup"], prose.strip()))
        self.packet["evidence"]["H4"] = "Screened out"
        with self.assertRaisesRegex(ValueError, "Blocked excerpt"):
            research.specialist_reports(self.packet, generate)

    def single_team_notes(self, side):
        text = "Home attacks the offensive glass."
        doc = dict(available_utc=self.packet["cutoff"], kind="pdf", source_sha256="a" * 64,
                   text_sha256="b" * 64, text=text, sha256=hashlib.sha256(text.encode()).hexdigest())
        self.packet["reading"] = {side: doc}
        self.packet["source"][side] = [doc[k] for k in ("source_sha256", "text_sha256", "kind", "available_utc")]
        return text

    def test_one_team_document_needs_no_invented_second_source(self):
        text = self.single_team_notes("home")
        self.packet["source"]["away"] = None
        with self.assertRaisesRegex(ValueError, "Unmarked missing"):
            research.specialist_reports(self.packet, self.ask)
        self.packet["skipped"] = {"away": "unavailable"}
        research.validate_specialist_packet(self.packet)
        self.assertIn(text, research.specialist_prompt(self.packet, "matchup"))
        self.assertNotIn(text, research.specialist_prompt(self.packet, "away"))
        with self.assertRaisesRegex(ValueError, "Missing team notes"):
            research.validate_specialist_packet(dict(self.packet, reading={}))
        self.packet["evidence"]["A4"] = "No source"
        with self.assertRaisesRegex(ValueError, "Blocked excerpt"):
            research.specialist_reports(self.packet, self.ask)
        self.assertFalse(self.calls)

    def test_shared_preview_only_keeps_document_and_cutoff_checks(self):
        text = "Away can attack the weak side."
        preview = dict(available_utc=self.packet["cutoff"], kind="preview", source_sha256="a" * 64,
                       text_sha256="b" * 64, text=text, sha256=hashlib.sha256(text.encode()).hexdigest())
        packet = dict(self.packet, source=dict.fromkeys(self.packet["source"]),
                      skipped=dict.fromkeys(self.packet["source"], "unavailable"), reading={"matchup": preview})
        research.validate_specialist_packet(packet)
        for role in research.SPECIALIST_TASKS:
            prompt = research.specialist_prompt(packet, role)
            self.assertEqual(prompt.count(text), 1)
            self.assertNotIn("Home notes", prompt)
            self.assertNotIn("Away notes", prompt)
        for field, value, reason in (("available_utc", self.packet["tipoff"], "Late document"),
                                     ("text", "Different article", "changed reading text"),
                                     ("source_sha256", "", "Missing document provenance")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, reason):
                research.validate_specialist_packet(dict(packet, reading={"matchup": dict(preview, **{field: value})}))
        with self.assertRaisesRegex(ValueError, "Blocked excerpt"):
            research.validate_specialist_packet(dict(packet, evidence=dict(packet["evidence"], H4=text)))

    def test_absent_injury_feed_cannot_supply_status_claims(self):
        self.single_team_notes("away")
        self.packet["source"]["injury"] = None
        self.packet["skipped"] = {"injury": "unavailable"}
        research.validate_specialist_packet(self.packet)
        for key in ("H3", "A3"):
            row = dict(self.packet, evidence={**self.packet["evidence"], key: "Unavailable"})
            with self.assertRaisesRegex(ValueError, "Missing injury source"):
                research.specialist_reports(row, self.ask)
        self.assertFalse(self.calls)

    def test_blocks_late_sources_and_price_or_result_language(self):
        with self.assertRaises(ValueError):
            research.specialist_reports(dict(self.packet, game_date="2022-12-11"), self.ask)
        with self.assertRaises(ValueError):
            research.specialist_reports(dict(self.packet, evidence={"H1": "moneyline", "A1": "safe"}), self.ask)
        figure = "Put 13 turnovers per hundred on the betting slip. Away is gambling for steals."
        self.assertEqual(research.pregame_prose(figure), figure)
        for bad in ("", "The final score was 98–97", "Check the moneyline", "Betting line", "Odds of +125",
                    "Gambling odds"):
            with self.assertRaises(ValueError):
                research.specialist_reports(self.packet, lambda *_: bad)
        self.packet["source"]["home"] = [self.packet["tipoff"]]
        with self.assertRaises(ValueError):
            research.specialist_reports(self.packet, self.ask)
        self.assertFalse(self.calls)

    def test_whole_articles_are_shared_and_notes_are_routed(self):
        docs = {}
        for i, role in enumerate(("home", "away", "matchup")):
            text = f"{role} opening\n" + "Ball movement. " * 1500 + f"{role} ending"
            doc = dict(available_utc=self.packet["cutoff"], kind="preview", source_sha256=str(i) * 64,
                       text_sha256="a" * 64, text=text, sha256=hashlib.sha256(text.encode()).hexdigest())
            docs[role] = doc
            if role != "matchup":
                self.packet["source"][role] = [doc[k] for k in ("source_sha256", "text_sha256", "kind", "available_utc")]
        self.packet["reading"] = docs

        def inspect(role, system, prompt):
            for name, doc in docs.items():
                self.assertEqual(doc["text"] in prompt, name == "matchup" or role == "matchup" or name == role)
                self.assertNotIn(doc["source_sha256"], prompt)
            return "Away may have an edge."

        research.specialist_reports(self.packet, inspect)
        with self.assertRaisesRegex(ValueError, "Blocked document"):
            research.specialist_reports(dict(self.packet, skipped={"away": "screened"}), self.ask)
        for updates, reason in (({"available_utc": self.packet["tipoff"]}, "Late document"),
                                ({"text": "changed"}, "changed reading"),
                                ({"text": "moneyline", "sha256": hashlib.sha256(b"moneyline").hexdigest()}, "Market")):
            packet = copy.deepcopy(self.packet)
            packet["reading"]["matchup"].update(updates)
            with self.assertRaisesRegex(ValueError, reason):
                research.specialist_reports(packet, self.ask)
        docs["home"]["source_sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "Changed team document"):
            research.specialist_reports(self.packet, self.ask)
        self.assertFalse(self.calls)

    def test_earlier_supplement_cutoff_blocks_generation_before_any_calls(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            pilot.write_json(run / "pregame.json", {"alpha": self.packet})
            pilot.write_json(run / "postgame.json", {"alpha": {"home": 99}})
            schedule = run / "data/supplements/injury_reports.parquet"
            schedule.parent.mkdir(parents=True)
            pq.write_table(pa.table({
                "game_id": ["alpha"],
                "cutoff_utc": [research.timestamp("2022-12-10T20:59:55Z")],
            }), schedule)
            with patch.object(pilot, "ROOT", run), patch.object(pilot, "stanford_completion") as api:
                with self.assertRaisesRegex(ValueError, "injury report cutoff for alpha"):
                    pilot.specialist_run(run, stanford=True)
                api.assert_not_called()
            self.assertFalse((run / "responses.jsonl").exists())

    def test_frozen_calendar_requires_exact_coverage_before_generating(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        run = pilot.ROOT
        packets = {"alpha": self.packet, "beta": self.packet}
        pilot.write_json(run / "pregame.json", packets)
        pilot.write_json(run / "postgame.json", {k: {"home": 99} for k in packets})
        path = run / "calendar.parquet"
        a, b = [dict(game_id=g, game_date_et=p["game_date"], split=p["split"],
                     cutoff_utc=research.timestamp(p["cutoff"])) for g, p in packets.items()]
        pq.write_table(pa.Table.from_pylist([a, b]), path)
        pilot.check_scout_calendar(packets, path)
        early = research.timestamp("2022-12-10T20:59:55Z")
        for rows in ([a], [a, a], [a, b, b], [a, dict(b, split="dev")],
                     [a, dict(b, game_date_et="2022-12-11")], [a, dict(b, cutoff_utc=early)]):
            with self.subTest(rows=rows), patch.object(pilot, "stanford_completion") as api:
                pq.write_table(pa.Table.from_pylist(rows), path)
                with self.assertRaisesRegex(ValueError, "(?i)frozen calendar"):
                    pilot.specialist_run(run, stanford=True, limit=1, frozen_calendar=path)
                api.assert_not_called()

    def test_frozen_calendar_keeps_stricter_cutoffs_and_requires_explicit_replay(self):
        import pyarrow as pa
        import pyarrow.parquet as pq

        same = research.timestamp(self.packet["cutoff"])
        early = research.timestamp("2022-12-10T20:59:55Z")
        packets = {"alpha": self.packet}
        frozen = pilot.ROOT / "snapshot.parquet"
        current = pilot.ROOT / "data/supplements/injury_reports.parquet"
        current.parent.mkdir(parents=True)
        pq.write_table(pa.table({"game_id": ["alpha"], "cutoff_utc": [early]}), current)
        pq.write_table(pa.table({"game_id": ["alpha"], "cutoff_utc": [same], "split": ["train"],
                                 "game_date_et": [self.packet["game_date"]]}), frozen)
        with self.assertRaisesRegex(ValueError, "injury report cutoff"):
            pilot.check_scout_calendar(packets, frozen)

        read = pq.read_table

        def local(path, **kwargs):
            if path == current:
                raise PermissionError("Injury supplement inaccessible")
            return read(path, **kwargs)

        with patch.object(pq, "read_table", side_effect=local):
            with self.assertRaises(PermissionError):
                pilot.check_scout_calendar(packets)
            with patch("sys.stderr") as warning:
                pilot.check_scout_calendar(packets, frozen)
                self.assertTrue(warning.write.called)

    def test_concurrent_games_keep_separate_prompts_and_receipts(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            names = ("alpha", "beta", "gamma")
            pilot.write_json(run / "pregame.json", {
                g: dict(self.packet, evidence={"H1": g, "A1": g}) for g in names})
            pilot.write_json(run / "postgame.json", {g: {"tag": g} for g in names})

            def generate(model, system, prompt, effort):
                game, = [g for g in names if g in prompt]
                if "postmortem" in system:
                    self.assertEqual(json.loads(prompt)["postgame"]["tag"], game)
                    answer = "H1"
                else:
                    answer = "Watch " + game
                return dict(result=answer, usage={}, stop_reason="end_turn")

            with patch.object(pilot, "stanford_completion", side_effect=generate) as api:
                for _ in range(2):
                    pilot.specialist_run(run, stanford=True, workers=3)
                self.assertEqual(api.call_count, 15)
            receipts = [json.loads(line) for line in (run / "responses.jsonl").read_text().splitlines()]
            self.assertEqual(len({r["request"] for r in receipts}), 15)
            self.assertEqual(pilot.read_json(run / "targets.json"), {g: "Watch " + g for g in names})

    def test_flagged_report_gets_a_clean_retry_per_role(self):
        seen = []

        def generate(role, system, prompt):
            seen.append((role, system, prompt))
            if role in ("matchup", "teacher", "control") and "fresh preview" not in system:
                return "The coach's postgame quote said NEVER FORWARD THIS."
            return "Earlier in the week, Home sent help from the corner."

        reports = research.specialist_reports(self.packet, generate)
        for marks in (["H1"], []):
            research.final_column(reports, generate, marks)
        self.assertEqual([role for role, _, _ in seen],
                         ["home", "away", "matchup", "matchup", "teacher", "teacher", "control", "control"])
        for i in (2, 4, 6):
            self.assertNotEqual(seen[i][1], seen[i + 1][1])
            self.assertEqual(seen[i][2], seen[i + 1][2])
        self.assertNotIn("NEVER FORWARD THIS", str(seen))
        bad = unittest.mock.Mock(return_value="Moneyline")
        with self.assertRaisesRegex(ValueError, "market or postgame"):
            research.specialist_reports(self.packet, bad)
        self.assertEqual(bad.call_count, 2)

    def test_repeated_editorial_labels_allow_one_more_independent_read(self):
        safe = "Away could send a second defender to the elbow."
        for last in (safe, "Postgame comments", "Recap and betting odds"):
            with self.subTest(last=last):
                ask = unittest.mock.Mock(side_effect=["Postgame SECRET", "RECAP SECRET", last])
                if last == safe:
                    self.assertEqual(research._screened_prose(ask, "away", "Scout", "Packet"), safe)
                else:
                    with self.assertRaisesRegex(ValueError, "market or postgame"):
                        research._screened_prose(ask, "away", "Scout", "Packet")
                self.assertEqual(len({call.args[1] for call in ask.call_args_list}), 3)
                self.assertTrue(all(call.args[2] == "Packet" for call in ask.call_args_list))
                self.assertNotIn("SECRET", str(ask.call_args_list))
        ask = unittest.mock.Mock(side_effect=["postgame", "recap and moneyline"])
        with self.assertRaisesRegex(ValueError, "market or postgame"):
            research._screened_prose(ask, "away", "Scout", "Packet")
        self.assertEqual(ask.call_count, 2)

    def test_order_check_changes_positions_but_returns_original_paragraphs(self):
        reports = {role: "\n\n".join(f"{role} {i}" for i in range(1, 5)) for role in research.SPECIALIST_TASKS}
        shown = []

        def ask(role, system, prompt):
            shown.append((role, system, json.loads(prompt)))
            return "H1 A1 M1 H1 H55"

        box = {"home": 106}
        initial = research.postmortem_picks(self.packet, reports, box, ask)
        rotated = research.postmortem_picks(self.packet, reports, box, ask, rotate_for="game")
        self.assertEqual(initial, ["H1", "A1", "M1"])
        self.assertEqual([call[0] for call in shown], ["postmortem", "order_check"])
        self.assertEqual(shown[0][1], shown[1][1])
        self.assertEqual(shown[0][2]["postgame"], shown[1][2]["postgame"])
        original, shifted = [row[2]["pregame"] for row in shown]
        self.assertEqual(list(original), list(shifted))
        self.assertCountEqual(original.values(), shifted.values())
        self.assertEqual([original[k] for k in rotated], [shifted[k] for k in initial])
        self.assertIn(sum(a != b for a, b in zip(initial, rotated)), (1, 2))
        self.assertEqual(research.paragraph_order(["H1", "A1"], "game"), {"H1": "H1", "A1": "A1"})
        dev = self.dev
        with self.assertRaisesRegex(ValueError, "Postmortems require"):
            research.postmortem_picks(dev, reports, box, ask, rotate_for="game")
        self.assertEqual(len(shown), 2)

    def test_order_audit_replays_original_receipts_without_changing_the_corpus(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            pilot.write_json(run / "pregame.json", {"train": self.packet})
            pilot.write_json(run / "postgame.json", {"train": {"home": 99}})
            roles = iter(["home", "away", "matchup", "postmortem", "teacher", "postmortem"])

            def generate(model, system, prompt, effort):
                return dict(result=self.ask(next(roles), system, prompt), usage={}, stop_reason="end_turn")

            with patch.object(pilot, "stanford_completion", side_effect=generate) as api:
                pilot.specialist_run(run, stanford=True)
                frozen = {p: p.read_bytes() for p in run.iterdir()}
                with self.assertRaisesRegex(ValueError, "TRAIN reports only"):
                    pilot.specialist_run(run, stanford=True, audit_order=True, include_dev=True)
                self.assertEqual(api.call_count, 5)
                for _ in range(2):
                    self.assertEqual(pilot.specialist_run(run, stanford=True, audit_order=True), {"checked": 1})
                self.assertEqual(api.call_count, 6)
                self.assertEqual({p: p.read_bytes() for p in frozen}, frozen)
                self.assertEqual(json.loads((run / "order_audit.jsonl").read_text())["role"], "order_check")
                pilot.write_json(run / "postgame.json", {"train": {"home": 113}})
                with self.assertRaisesRegex(ValueError, "Missing original scouting receipt"):
                    pilot.specialist_run(run, stanford=True, audit_order=True)
                self.assertEqual(api.call_count, 6)

    def test_reports_first_resumes_each_pass_without_losing_prior_targets(self):
        dev = self.dev
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            pilot.write_json(run / "pregame.json", {"a": self.packet, "b": self.packet, "c": dev})
            pilot.write_json(run / "postgame.json", {g: {"home": 99} for g in ("a", "b")})
            options = dict(stanford=True, include_dev=True, blind_control=True, reports_first=True)
            roles = iter(["home", "away", "matchup"] * 3 + ["pause"] +
                         ["postmortem", "teacher", "control"] * 2)

            def generate(model, system, prompt, effort):
                role = next(roles)
                if role == "pause":
                    raise RuntimeError("subscription paused")
                return dict(result=self.ask(role, system, prompt), usage={}, stop_reason="end_turn")

            with patch.object(pilot, "stanford_completion", side_effect=generate) as api:
                with self.assertRaisesRegex(ValueError, "TRAIN reports only"):
                    pilot.specialist_run(run, stanford=True, reports_first=True, audit_order=True)
                with self.assertRaisesRegex(RuntimeError, "subscription paused"):
                    pilot.specialist_run(run, **options)
                self.assertEqual(set(pilot.read_json(run / "reports.json")), {"a", "b", "c"})
                self.assertEqual(pilot.read_json(run / "screen.json")["pending_teachers"], ["a", "b"])
                self.assertEqual(pilot.read_json(run / "targets.json"), {})
                self.assertEqual(pilot.read_json(run / "controls.json"), {})
                for _ in range(2):
                    self.assertEqual(pilot.specialist_run(run, **options),
                                     {"reports": 3, "targets": 2, "rejected": 0})
                    self.assertEqual(pilot.read_json(run / "screen.json")["pending_teachers"], [])
                    for key in ("targets", "controls"):
                        self.assertEqual(set(pilot.read_json(run / (key + ".json"))), {"a", "b"})
                self.assertEqual(api.call_count, 16)
                frozen = {p: p.read_bytes() for p in run.iterdir()}
                with patch.object(research, "hindsight_target", side_effect=RuntimeError("replay paused")):
                    with self.assertRaisesRegex(RuntimeError, "replay paused"):
                        pilot.specialist_run(run, **options)
                self.assertEqual({p: p.read_bytes() for p in run.iterdir()}, frozen)
                self.assertEqual(api.call_count, 16)

    def test_cached_run_separates_dev_and_train(self):
        dev = self.dev
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            pilot.write_json(run / "pregame.json", {"a": self.packet, "b": dev})
            pilot.write_json(run / "postgame.json", {"a": {"home": 99}})
            roles = iter(["home", "away", "matchup", "postmortem", "teacher", "control", "home", "away", "matchup"])

            def generate(model, system, prompt, effort):
                return dict(result=self.ask(next(roles), system, prompt), usage={}, stop_reason="end_turn")

            with patch.object(pilot, "stanford_completion", side_effect=generate) as api:
                for _ in range(2):
                    result = pilot.specialist_run(run, stanford=True, include_dev=True, blind_control=True)
                    self.assertEqual(result["reports"], 2)
                    self.assertEqual(set(pilot.read_json(run / "targets.json")), {"a"})
                    self.assertEqual(set(pilot.read_json(run / "controls.json")), {"a"})
                self.assertEqual(api.call_count, 9)
                pilot.write_json(run / "postgame.json", {"a": {}, "b": {}})
                with self.assertRaises(ValueError):
                    pilot.specialist_run(run, stanford=True)


class ForecastRowsTest(unittest.TestCase):
    def row(self, module, game_id="espn:1"):
        return {"game_id": game_id, "game_date_et": "2022-11-02", "module": module, "split": "train",
                "messages": [{"role": "system", "content": "Scout."},
                             {"role": "user", "content": "Pregame: BOS at CLE on 2022-11-02. Analyze."},
                             {"role": "assistant", "content": "Cleveland's frontcourt decides it.\n"}]}

    def test_matchup_target_ends_with_smoothed_probability(self):
        rows = [self.row("Home team"), self.row("Matchup"), self.row("Matchup", "espn:2")]
        result = pilot.forecast_rows(rows, {"espn:1": 1.0, "espn:2": 0.0}, {"espn:1": 0.4})
        self.assertEqual(result[0], rows[0])
        self.assertEqual(result[1]["module"], "Matchup forecast")
        self.assertTrue(result[1]["messages"][1]["content"].endswith("probability that CLE wins."))
        self.assertEqual(result[1]["messages"][2]["content"],
                         "Cleveland's frontcourt decides it.\n\nHome win probability: 0.82")
        self.assertTrue(result[2]["messages"][2]["content"].endswith("Home win probability: 0.00"))
        self.assertEqual(rows[1]["module"], "Matchup")  # inputs are not modified


if __name__ == "__main__":
    unittest.main()
