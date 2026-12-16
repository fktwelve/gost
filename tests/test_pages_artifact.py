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


class WriterSubstitutionTests(unittest.TestCase):
    def setUp(self):
        from scripts.writer_release_proof import POLICY
        self.identity = {"core_sha256": "a"*64, "pages_sha256": "b"*64}
        self.fields = ("python_full_suite", "docx_private_corpus", "docx_repeat", "docx_render",
                       "safari_browser", "production_build", "browser_engine", "synthetic_matrix",
                       "visual_review", "android_chrome", "docx_only_browser")
        self.evidence = self.identity | dict.fromkeys(self.fields, "PASS") | {
            "release_mode": "docx-only", "pdf_enabled": False, "pdf_full_acceptance": "NOT RUN",
            "unique_inputs": 30, "expected_unique_inputs": 30, "synthetic_operations": 1000,
            "docx_compatibility": POLICY, "word_native": "NOT RUN"}
        self.ready = self.identity | {
            "release_mode": "docx-only", "ready": True, "pdf_ready": False,
            "blockers": [], "docx_compatibility": POLICY}
        self.proof = self.identity | {
            "policy": POLICY, "status": "PASS", "word_native": "NOT RUN", "mocked": False,
            "backend": "LibreOffice Writer via UNO", "renderer": "Writer PDF export",
            "browser": "Chromium", "uno_page_counts": [4, 3], "rendered_page_counts": [4, 3],
            "toc_exact_targets": 2, "verified_title_pages": 2, "writer_version": "LibreOffice 26.8.0.3",
            "digests": dict(zip(("input_docx", "input_without_toc_docx", "with_toc_docx", "without_toc_docx",
                                 "with_toc_pdf", "without_toc_pdf"), (x*64 for x in "cdef01")))}

    def test_exact_fresh_writer_without_mutating_word_status(self):
        from contextlib import redirect_stdout
        from io import StringIO
        stdout = StringIO()
        count = []
        def verify():
            count.append(True)
            return self.proof
        with redirect_stdout(stdout):
            require_docx_only_approval(self.identity, self.evidence, self.ready, fresh_writer=verify)
        self.assertEqual(self.evidence["word_native"], "NOT RUN")
        self.assertIn('"word_native": "NOT RUN"', stdout.getvalue())
        self.assertEqual(count, [True])

    def test_old_external_or_missing_receipt_not_accepted(self):
        evidence = self.evidence | {"writer_receipt": self.proof}
        with self.assertRaisesRegex(ValueError, "fresh_writer_proof_required"):
            require_docx_only_approval(self.identity, evidence, self.ready)

    def test_wrong_version_mocked_proof_and_partial_identity_are_blocked(self):
        for bad in (None, {}, self.proof | {"writer_version": ""},
                    self.proof | {"writer_version": "Mock Writer"},
                    self.proof | {"writer_version": "LibreOffice 26"},
                    self.proof | {"mocked": True},
                    self.proof | {"backend": "Fake UNO"},
                    self.proof | {"renderer": "Web preview"},
                    self.proof | {"core_sha256": None},
                    self.proof | {"core_sha256": "c" * 64},
                    self.proof | {"pages_sha256": "d" * 64},
                    self.proof | {"word_native": "PASS"},
                    self.proof | {"uno_page_counts": [4,2]},
                    self.proof | {"rendered_page_counts": [4,2]},
                    self.proof | {"toc_exact_targets": 1},
                    self.proof | {"digests": {"with_toc_pdf": "d"*64}},
                    self.proof | {"digests": self.proof["digests"] | {"with_toc_pdf": "unknown"}}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid_writer_proof"):
                require_docx_only_approval(self.identity, self.evidence, self.ready, fresh_writer=lambda: bad)

    def test_fresh_writer_never_overrides_other_checks_or_missing_authorization(self):
        def forbidden():
            self.fail("Writer ran despite an unapproved mode or independent blocker")
        for field in self.fields:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                require_docx_only_approval(self.identity, self.evidence | {field: "REVIEW"},
                                           self.ready, fresh_writer=forbidden)
        for override in ({"pdf_enabled": True}, {"synthetic_operations": 999}, {"unique_inputs": 29},
                         {"pages_sha256": "stale"}, {"docx_compatibility": "old"},
                         {"word_native": "PASS"}, {"word_native": "FAILED"}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                require_docx_only_approval(self.identity, self.evidence | override,
                                           self.ready, fresh_writer=forbidden)
        for change in ({"ready": False}, {"pdf_ready": True}, {"blockers": ["corpus"]},
                       {"release_mode": "pdf-demo"}, {"docx_compatibility": None},
                       {"core_sha256": "stale"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                require_docx_only_approval(self.identity, self.evidence, self.ready | change,
                                           fresh_writer=forbidden)
        unapproved = {k:v for k,v in self.ready.items() if k != "docx_compatibility"}
        with self.assertRaisesRegex(ValueError,"writer_policy_not_approved"):
            require_docx_only_approval(self.identity, self.evidence, unapproved, fresh_writer=forbidden)

    def test_pdf_gate_still_requires_native_word_and_existing_word_path_is_unchanged(self):
        pdf = self.evidence | {"pdf_enabled": True, "pdf_demo_browser": "PASS",
                               "pdf_full_acceptance": "PASS", "writer_receipt": self.proof}
        with self.assertRaisesRegex(ValueError, "word_native"):
            require_approval(self.identity, pdf, self.ready | {"pdf_ready": True})
        word = {k:v for k,v in self.evidence.items() if k != "docx_compatibility"}
        ready = {k:v for k,v in self.ready.items() if k != "docx_compatibility"}
        require_docx_only_approval(self.identity, word | {"word_native": "PASS"}, ready)

    def test_public_manifest_only_accepts_same_run_verified_writer_receipt(self):
        import hashlib
        import json
        from unittest.mock import patch
        from scripts.verify_live_pages import checked_inventory
        names = ("index.html", "runtime-0.27.0/pyodide.mjs", "runtime-0.27.0/pyodide.asm.wasm",
                 "runtime-0.27.0/pyodide-lock.json", "runtime-0.27.0/python_stdlib.zip")
        files = {name: hashlib.sha256(name.encode()).hexdigest() for name in names}
        inventory = hashlib.sha256()
        for name in sorted(files, key=lambda x: x.split("/")):
            inventory.update(name.encode() + b"\0" + bytes.fromhex(files[name]))
        admit = {"pages_sha256": inventory.hexdigest()}
        manifest = self.identity | admit | {"files": files, "bytes": 1040}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"gates").mkdir()
            (root/"gates"/"release-docx-only-evidence.json").write_text(json.dumps(self.evidence | admit))
            (root/"gates"/"release-docx-only-readiness.json").write_text(json.dumps(self.ready | admit))
            receipt = root/"receipt.json"
            data = json.dumps(self.proof | admit).encode()
            receipt.write_bytes(data)
            verified = hashlib.sha256(data).hexdigest()
            with patch("scripts.verify_live_pages.ROOT", root):
                with self.assertRaisesRegex(ValueError, "fresh_writer_proof_required"):
                    checked_inventory(manifest, "docx-only")
                with self.assertRaisesRegex(ValueError, "Missing immutable"):
                    checked_inventory(manifest, "docx-only", writer_proof_sha=verified)
                self.assertEqual(checked_inventory(manifest, "docx-only", writer_proof_path=receipt,
                                                   writer_proof_sha=verified), files)
                changed_core = manifest | {"core_sha256": "f"*64}
                with self.assertRaisesRegex(ValueError, "core_sha256"):
                    checked_inventory(changed_core, "docx-only", writer_proof_path=receipt,
                                      writer_proof_sha=verified)
                receipt.write_bytes(data + b" ")
                with self.assertRaisesRegex(ValueError, "changed after validation"):
                    checked_inventory(manifest, "docx-only", writer_proof_path=receipt,
                                      writer_proof_sha=verified)

    def test_deploy_handoff_rejects_replaced_or_missing_receipt_and_does_not_run_writer(self):
        import hashlib
        import json
        from scripts.writer_release_proof import check_handoff
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp)/"writer.json"
            data = json.dumps(self.proof).encode()
            sha = hashlib.sha256(data).hexdigest()
            with self.assertRaisesRegex(ValueError, "Missing immutable"):
                check_handoff(receipt, sha, self.evidence, self.ready)
            receipt.write_bytes(data)
            check_handoff(receipt, sha, self.evidence, self.ready)
            with self.assertRaisesRegex(ValueError, "does not prove"):
                check_handoff(receipt, sha, self.evidence | {"pages_sha256": "e"*64}, self.ready)
            with self.assertRaisesRegex(ValueError, "not approved"):
                check_handoff(receipt, sha, self.evidence, self.ready | {"pdf_ready": True})
            receipt.write_bytes(data+b" ")
            with self.assertRaisesRegex(ValueError, "changed after validation"):
                check_handoff(receipt, sha, self.evidence, self.ready)
            word = {k:v for k,v in self.evidence.items() if k != "docx_compatibility"}
            ready = {k:v for k,v in self.ready.items() if k != "docx_compatibility"}
            with self.assertRaisesRegex(ValueError,"Unexpected Writer proof"):
                check_handoff(receipt, "", word | {"word_native": "PASS"}, ready)
            check_handoff(Path(tmp)/"no-receipt.json", "", word | {"word_native": "PASS"}, ready)
