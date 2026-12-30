"""Negative controls for the legacy-finding checks."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import quality


class QualityTests(unittest.TestCase):
    def test_only_identical_source_and_diagnostics_are_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "example.py"
            path.write_bytes(b"import os\r\n")
            messages = ["1 F401 unused import"]
            baseline = {path.name: quality.fingerprint(path, messages)}
            path.write_bytes(b"import os\n")
            with (
                patch.object(quality, "ROOT", path.parent),
                patch.object(quality, "collect", return_value={path.name: messages}),
                patch("builtins.print"),
            ):
                self.assertTrue(quality.check_project("lint", baseline))
                self.assertFalse(quality.check_project("lint", {}))
                path.write_bytes(b"import os\nx = 1\n")
                self.assertFalse(quality.check_project("lint", baseline))
                path.write_bytes(b"import os\n")
                messages.append("2 F821 undefined name")
                self.assertFalse(quality.check_project("lint", baseline))

    def test_resolved_findings_must_be_retired(self) -> None:
        with patch.object(quality, "collect", return_value={}), patch("builtins.print"):
            self.assertFalse(quality.check_project("types", {"old.py": "old fingerprint"}))
            self.assertTrue(quality.check_project("types", {}))

    def test_invalid_tool_exit_or_empty_error_report_fails(self) -> None:
        for status in (1, 2):
            with self.subTest(status=status), patch.object(subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess(["ruff"], status, "[]")
                with self.assertRaises(RuntimeError):
                    quality.collect("lint")

    def test_mypy_empty_success_report_but_not_empty_error_report(self) -> None:
        with patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess(["mypy"], 0, "\n")
            self.assertEqual(quality.collect("types"), {})
            run.return_value = subprocess.CompletedProcess(["mypy"], 1, "\n")
            with self.assertRaises(RuntimeError):
                quality.collect("types")
            run.return_value = subprocess.CompletedProcess(["mypy"], 0, "unexpected")
            with self.assertRaises(ValueError):
                quality.collect("types")

    def test_error_parsers(self) -> None:
        self.assertIn("a.py", quality.parse_report("format", "Would reformat: a.py\n"))
        self.assertIn(
            "b.py",
            quality.parse_report(
                "types",
                '{"file":"b.py","severity":"error","code":"arg-type","line":3,"message":"bad"}',
            ),
        )
        self.assertIn(
            "c.py",
            quality.parse_report(
                "lint",
                '[{"filename":"c.py","location":{"row":4},"code":"F821","message":"bad"}]',
            ),
        )
