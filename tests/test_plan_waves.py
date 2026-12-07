import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "plan_waves.py"


class PlanWavesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.plan = Path(temporary.name) / "agent plan.json"

    def write(self, graph, encoding="utf-8"):
        text = graph if isinstance(graph, str) else json.dumps({"tasks": graph}, ensure_ascii=False)
        self.plan.write_text(text, encoding=encoding)

    def cli(self, *args, path=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path or self.plan), *args],
            capture_output=True,
            encoding="utf-8",
        )

    def report(self, *args, path=None):
        result = self.cli("--format", "json", *args, path=path)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_examples_report_ready_tasks_and_a_review_hold(self):
        path = ROOT / "examples" / "handoff.json"
        report = self.report("--done", "inventory", "--hold", "review", path=path)
        expected = ["draft-summary", "refresh-fixtures", "validate-results"]
        self.assertEqual(report, {
            "done": ["inventory"], "ready": expected, "waves": [expected],
            "blocked": {"publish": ["review"], "review": ["review"]},
        })

    def test_parallel_waves_are_deterministic(self):
        graph = {
            "release": ["compare", "draft"], "compare": ["gather"], "draft": ["gather"],
            "separate": [], "gather": [],
        }
        self.write(graph)
        report = self.report()
        self.write(dict(reversed(list(graph.items()))))
        self.assertEqual(self.report(), report)
        self.assertEqual(report["waves"], [
            ["gather", "separate"], ["compare", "draft"], ["release"],
        ])
        self.assertEqual(report["ready"], ["gather", "separate"])

    def test_completed_prerequisites_unlock_the_next_tasks(self):
        self.write({"first": [], "second": ["first"], "third": ["second"]})
        report = self.report("--done", "first", "--done", "second")
        self.assertEqual(report["waves"], [["third"]])
        self.assertEqual(report["done"], ["first", "second"])

    def test_multiple_holds_propagate_transitively(self):
        self.write({
            "approval": [], "data": [], "draft": ["approval"], "check": ["data"],
            "handoff": ["approval", "draft", "check"], "standalone": [], "cleanup": ["standalone"],
        })
        report = self.report("--hold", "approval", "--hold", "data")
        self.assertEqual(report["ready"], ["standalone"])
        self.assertEqual(report["waves"], [["standalone"], ["cleanup"]])
        self.assertEqual(report["blocked"], {
            "approval": ["approval"], "check": ["data"], "data": ["data"],
            "draft": ["approval"], "handoff": ["approval", "data"],
        })

    def test_empty_and_completed_plans_have_no_ready_tasks(self):
        self.write({})
        self.assertEqual(self.report(), {"done": [], "ready": [], "waves": [], "blocked": {}})
        self.write({"a": [], "b": ["a"]})
        report = self.report("--done", "b", "--done", "a")
        self.assertEqual(report, {"done": ["a", "b"], "ready": [], "waves": [], "blocked": {}})

    def test_invalid_completion_or_hold_flags_report_an_error(self):
        self.write({"a": [], "b": ["a"]})
        cases = [
            (("--done", "b"), "has unfinished dependencies 'a'"),
            (("--done", "a", "--hold", "a"), "both done and held"),
            (("--hold", "unknown"), "unknown task IDs 'unknown'"),
        ]
        for flags, message in cases:
            with self.subTest(message=message):
                result = self.cli(*flags)
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_cycles_are_detected_even_in_completed_parts_of_a_plan(self):
        self.write({"a": ["b"], "b": ["a"], "independent": []})
        result = self.cli("--done", "a", "--done", "b")
        self.assertEqual(result.returncode, 2)
        self.assertIn("dependency cycle 'a' -> 'b' -> 'a'", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_bad_graphs_report_invalid_dependencies(self):
        cases = [
            ({"a": ["missing"]}, "'a' depends on unknown tasks 'missing'"),
            ({"a": [], "b": ["a", "a"]}, "duplicate dependency"),
            ({"a": [1]}, "array of task IDs"),
            ({" ": []}, "non-empty strings"),
            ('{"tasks":{"a":[],"a":[]}}', "duplicate JSON key 'a'"),
            ("[]", "contain a tasks object"),
        ]
        for graph, message in cases:
            with self.subTest(message=message):
                self.write(graph)
                result = self.cli()
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_text_output_handles_unicode_ids_and_utf8_bom(self):
        self.write({"révision": [], "prêt": ["révision"]}, encoding="utf-8-sig")
        result = self.cli("--done", "révision")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ready now (1)\n- 'prêt'", result.stdout)
        self.assertIn("Completed 'révision'", result.stdout)
