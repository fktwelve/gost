"""Verify workflow sequencing without deploying or opening live user data."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import verify_candidate, verify_live_pages


class ReleaseAutomationTest(unittest.TestCase):
    def exercise(self, *, reject_gate):
        calls = []

        def run(args, **kw):
            env = dict(kw["env"])
            calls.append((args, env))
            if args[1:4] == ("-m", "scripts.pages_artifact", "record"):
                Path(args[4]).write_text('{"files":{"index.html":"test-hash"}}', encoding="utf-8")
            gate = args[1:4] == ("-m", "scripts.pages_artifact", "publish")
            return subprocess.CompletedProcess(args, int(gate and reject_gate))

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "receipt"
            argv = ["verify_candidate", "--mode", "docx-only", "--output", str(out)]
            # Keep simulated release messages inside the test, not after
            # unittest's verdict in a combined private-suite log.
            stdout, stderr = StringIO(), StringIO()
            with patch.object(sys, "argv", argv), patch.object(subprocess, "run", run), \
                 redirect_stdout(stdout), redirect_stderr(stderr):
                code = verify_candidate.main()
            receipt = json.loads((out / "receipt.json").read_text())
            expected = [stage["stage"] for stage in receipt["stages"]]
            if reject_gate:
                self.assertEqual(stderr.getvalue(), f"HOLD: release-gate. See {out.resolve()}\n")
            else:
                self.assertEqual(stderr.getvalue(), "")
                expected.append("Release gate passed. No deployment was performed.")
            self.assertEqual(stdout.getvalue().splitlines(), expected)
        self.assertEqual(code, int(reject_gate))
        self.assertEqual(receipt["state"], "HOLD" if reject_gate else "GATE_PASSED_NOT_PUBLISHED")
        preview = next(i for i, stage in enumerate(receipt["stages"]) if stage["stage"] == "preview-build")
        default = next(i for i, stage in enumerate(receipt["stages"]) if stage["stage"] == "build")
        self.assertEqual(calls[preview][1]["VITE_ENABLE_PDF_PREVIEW"], "1")
        self.assertEqual(calls[default][1]["VITE_ENABLE_PDF_PREVIEW"], "0")
        self.assertEqual(calls[default][1]["VITE_ENABLE_PDF_DEMO"], "0")
        self.assertTrue(all(c[0][0] not in {"git", "gh"} for c in calls))
        return receipt

    def test_existing_gate_failure_is_terminal(self):
        receipt = self.exercise(reject_gate=True)
        self.assertEqual(receipt["stages"][-1]["stage"], "release-gate")
        self.assertEqual(receipt["stages"][-1]["status"], "FAIL")

    def test_workflow_built_but_never_publishes(self):
        receipt = self.exercise(reject_gate=False)
        self.assertEqual(receipt["stages"][-1]["stage"], "release-readiness")

    def test_truncated_manifest_cannot_pass(self):
        with self.assertRaisesRegex(ValueError, "missing required"):
            verify_live_pages.checked_inventory({"files": {"index.html": "0"*64}}, "docx-only")

    def test_wrong_live_entrypoint_never_starts_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            manifest = folder / "manifest.json"
            manifest.write_text(json.dumps({"bytes": 1}), encoding="utf-8")
            out = folder / "receipt"
            argv = ["verify_live_pages", str(manifest), "--mode", "docx-only", "--output", str(out)]
            with patch.object(sys, "argv", argv), \
                 patch.object(verify_live_pages, "checked_inventory",
                              return_value={"index.html": "exact"}), \
                 patch.object(verify_live_pages, "verify_file", side_effect=ValueError("old index")), \
                 patch.object(subprocess, "run") as browser, \
                 redirect_stdout(StringIO()) as stdout:
                self.assertEqual(verify_live_pages.main(), 1)
            self.assertEqual(stdout.getvalue(), "LIVE CHECK FAILED: old index\n")
            browser.assert_not_called()
            self.assertEqual((out / "live-error.txt").read_text(), "old index\n")
