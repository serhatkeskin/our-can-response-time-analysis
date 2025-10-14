import json
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from can_rta.analysis import analyze
from can_rta.cli import main, report
from can_rta.model import load_bus
from tests.test_analysis import EXAMPLES


class CliTests(TestCase):
    def test_json_and_exit_code_preserve_original_failure(self):
        with redirect_stdout(StringIO()) as out:
            code = main([str(EXAMPLES / "chassis.json"), "--json"])
        result = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(result["changes"]["TorqueLimit"], ["0x310", "0x110"])
        self.assertTrue(all(row["status"] == "PASS" for row in result["proposed"]))
        self.assertTrue(all(row["validation"] == "OK" for row in result["current"]))
        self.assertEqual(result["current"][4]["bound_us"], 1600)
        self.assertEqual(result["proposed"][1]["slack_us"], 20)

    def test_exit_code_on_injected_underestimate(self):
        bus = load_bus(EXAMPLES / "davis.json")
        a, b, c = analyze(bus)
        with patch(
            "can_rta.cli.analyze",
            return_value=(a, b, replace(c, response=3000 * bus.bitrate)),
        ):
            result = report(bus, 7000, 0, 42)
        self.assertEqual(result["exit_code"], 3)
        self.assertEqual(result["current"][2]["validation"], "BREACH")

    def test_cli_input_and_overload(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "bus.json"
            for bad in ("{}", '{"bitrate":1,"bitrate":2,"frames":[]}', "null", "{"):
                path.write_text(bad)
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                    main([str(path)])
                self.assertEqual(exc.exception.code, 2)

            row = {
                "name": "A",
                "can_id": 0,
                "dlc": 8,
                "period_us": 500,
                "deadline_us": 450,
            }
            for rate, code, text in [(333333, 0, "405"), (125000, 1, "UNCHECKED")]:
                path.write_text(json.dumps({"bitrate": rate, "frames": [row]}))
                with redirect_stdout(StringIO()) as out:
                    self.assertEqual(main([str(path), "--trials", "0"]), code)
                self.assertIn(text, out.getvalue())
