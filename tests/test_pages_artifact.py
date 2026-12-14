"""Regression checks for the final Pages artifact binding. No private inputs."""
import tempfile
import unittest
from pathlib import Path

from scripts.pages_artifact import assert_docx_only_artifact, inventory, require_approval, require_docx_only_approval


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

    def test_docx_only_pinned_receipt_does_not_unlock_demo_or_ignore_review(self):
        identity = {"core_sha256": "synthetic-core", "pages_sha256": "synthetic-dist"}
        common = ("python_full_suite", "docx_private_corpus", "docx_repeat", "docx_render",
                  "word_native", "safari_browser", "production_build", "browser_engine",
                  "synthetic_matrix", "visual_review", "android_chrome", "docx_only_browser")
        # Handwritten positive receipts are test fixtures only; checked-in receipts are not ready.
        evidence = identity | dict.fromkeys(common, "PASS") | {
            "release_mode": "docx-only", "pdf_enabled": False, "pdf_full_acceptance": "FAIL",
            "unique_inputs": 30, "expected_unique_inputs": 30, "synthetic_operations": 1000}
        readiness = identity | {"release_mode": "docx-only", "ready": True, "pdf_ready": False, "blockers": []}
        require_docx_only_approval(identity, evidence, readiness)
        with self.assertRaises(ValueError):
            require_approval(identity, evidence, readiness)
        for field in common:
            for value in ("REVIEW", "NOT RUN", "BLOCKED"):
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                    require_docx_only_approval(identity, evidence | {field: value}, readiness)
        for override in ({"release_mode": "pdf-demo"}, {"pdf_enabled": True}, {"pdf_enabled": None},
                         {"unique_inputs": 29}, {"expected_unique_inputs": 29, "unique_inputs": 29},
                         {"synthetic_operations": 999}, {"synthetic_operations": True},
                         {"core_sha256": "old"}, {"pages_sha256": "demo"}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                require_docx_only_approval(identity, evidence | override, readiness)
        for override in ({"release_mode": "pdf-demo"}, {"ready": False}, {"blockers": None},
                         {"blockers": ["review"]}, {"pdf_ready": True}, {"core_sha256": "old"},
                         {"pages_sha256": "demo"}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                require_docx_only_approval(identity, evidence, readiness | override)

    def test_docx_only_artifact_rejects_demo_preview_and_unproven_entrypoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").mkdir()
            app = root / "assets/index-fixture.js"
            index = root / "index.html"
            html = '<script type="module" src="/gost/assets/index-fixture.js"></script>'
            only = "В этой версии поддерживается только DOCX."
            index.write_text(html, encoding="utf-8")
            app.write_text(only, encoding="utf-8")
            assert_docx_only_artifact(root)
            for marker in ("Попробовать PDF", "Демо-версия импорта PDF", "Пробный импорт PDF на этом устройстве"):
                app.write_text(only + marker, encoding="utf-8")
                with self.subTest(marker=marker), self.assertRaises(ValueError):
                    assert_docx_only_artifact(root)
            app.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                assert_docx_only_artifact(root)
            app.write_text(only, encoding="utf-8")
            for unexpected in ("", html + html, html.replace("/gost/", "/"), html.replace("index-fixture.js", "../x.js")):
                index.write_text(unexpected, encoding="utf-8")
                with self.subTest(index=unexpected), self.assertRaises(ValueError):
                    assert_docx_only_artifact(root)
