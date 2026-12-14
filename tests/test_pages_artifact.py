"""Regression checks for the final Pages artifact binding. No private inputs."""
import tempfile
import unittest
from pathlib import Path

from scripts.pages_artifact import inventory, require_approval


class ArtifactBindingTests(unittest.TestCase):
    def test_hash_covers_bytes_and_relative_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_bytes(b"synthetic")
            item = root / "a.js"
            item.write_bytes(b"1")
            original = inventory(root)
            self.assertEqual(inventory(root), original)
            item.write_bytes(b"2")
            self.assertNotEqual(inventory(root)["pages_sha256"], original["pages_sha256"])
            item.write_bytes(b"1")
            item.rename(root / "b.js")
            self.assertNotEqual(inventory(root)["pages_sha256"], original["pages_sha256"])

    def test_readiness_and_evidence_must_both_match_verified_demo(self):
        # Synthetic unit-test dictionaries only, never persisted as evidence.
        identity = {"core_sha256": "unit-test-core", "pages_sha256": "unit-test-dist"}
        ready = identity | {"ready": True, "pdf_ready": True, "blockers": []}
        fields = ("python_full_suite", "docx_private_corpus", "docx_repeat", "docx_render",
                  "word_native", "safari_browser", "production_build", "browser_engine",
                  "synthetic_matrix", "pdf_full_acceptance", "pdf_demo_browser",
                  "visual_review", "android_chrome")
        evidence = identity | dict.fromkeys(fields, "PASS") | {
            "pdf_enabled": True, "unique_inputs": 30,
            "expected_unique_inputs": 30, "synthetic_operations": 500}
        require_approval(identity, evidence, ready)
        for key in fields:
            with self.subTest(key=key), self.assertRaises(ValueError):
                require_approval(identity, evidence | {key: "REVIEW"}, ready)
        for override in ({"pdf_enabled": False}, {"pages_sha256": "ordinary"},
                         {"core_sha256": "stale"}, {"synthetic_operations": 499},
                         {"unique_inputs": 1, "expected_unique_inputs": 1}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                require_approval(identity, evidence | override, ready)
        for override in ({"ready": False}, {"blockers": ["review"]}, {"pdf_ready": False},
                         {"core_sha256": "old"}, {"pages_sha256": "ordinary"}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                require_approval(identity, evidence, ready | override)
