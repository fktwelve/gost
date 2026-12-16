"""Fresh DOCX-only browser → actual Writer/UNO → PDF geometry evidence.

Called by the Pages publisher only after other required gates pass. This does
not accept external receipts, edit evidence/readiness, or deploy anything.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile

POLICY = "libreoffice-writer-uno-render-v1"
VERSION = re.compile(r"LibreOffice(?:Dev)? [0-9]+\.[0-9]+\.[0-9]+(?:[.A-Za-z0-9_-]*)(?:[ \t][ -~]+)?")
HEX = re.compile(r"[a-f0-9]{64}")


def valid_proof(proof, actual):
    if not isinstance(proof, dict):
        return False
    if not all(
        isinstance(actual.get(key), str) and HEX.fullmatch(actual[key])
        and proof.get(key) == actual[key]
        for key in ("core_sha256", "pages_sha256")
    ):
        return False
    checks = {
        "policy": POLICY, "status": "PASS", "word_native": "NOT RUN", "mocked": False,
        "backend": "LibreOffice Writer via UNO", "renderer": "Writer PDF export",
        "browser": "Chromium", "uno_page_counts": [4, 3], "rendered_page_counts": [4, 3],
        "toc_exact_targets": 2, "verified_title_pages": 2,
    }
    if any(type(proof.get(key)) is not type(value) or proof[key] != value for key, value in checks.items()):
        return False
    version = proof.get("writer_version")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        return False
    digests = proof.get("digests")
    operands = {"input_docx", "input_without_toc_docx", "with_toc_docx", "without_toc_docx", "with_toc_pdf", "without_toc_pdf"}
    return (isinstance(digests, dict) and set(digests) == operands
            and all(isinstance(value, str) and HEX.fullmatch(value) for value in digests.values())
            and len(set(digests.values())) == len(operands))


def collect(actual, root):
    """Run the exact browser test then open and render its actual downloads."""
    if not __debug__:
        raise ValueError("Writer proof requires independent rendering checks enabled")
    import fitz
    from engine_py.fkgost.opc import Package
    from scripts.check_rendered_title import check as check_title
    from scripts.check_rendered_toc_targets import check_targets
    from scripts.layout_backend import LibreOffice
    from scripts.pages_artifact import core_hash, inventory

    def prove(value, reason):
        if not value:
            raise ValueError("Writer proof: " + reason)

    def verify_artifact():
        prove((inventory(root / "dist") | {"core_sha256": core_hash()}) == actual,
              "artifact changed during browser/Writer verification")

    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    with tempfile.TemporaryDirectory(prefix="fkgost-release-writer-") as work:
        tmp = Path(work)
        verify_artifact()
        env = os.environ | {"CI": "true", "VITE_ENABLE_PDF_DEMO": "0", "VITE_ENABLE_PDF_PREVIEW": "0"}
        subprocess.run(["node", str(root/"node_modules/@playwright/test/cli.js"), "test",
                        "tests/browser-options.spec.js", "--project=chromium", "--workers=1",
                        "--grep=replacing a file revokes the stale download and recalculates automatic contents$",
                        "--reporter=line", "--output", str(tmp/"browser")],
                       cwd=root, env=env, check=True, timeout=160)
        verify_artifact()
        candidates = sorted((tmp/"browser").glob("*/with-toc.docx"))
        prove(len(candidates) == 1, "expected exactly one fresh browser result")
        paths = {name: candidates[0].with_name(file) for name, file in
                 (("input_docx", "options.docx"), ("input_without_toc_docx", "regular-notes.docx"),
                  ("with_toc_docx", "with-toc.docx"),
                  ("without_toc_docx", "without-toc.docx"))}
        for path in paths.values():
            prove(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(tmp),
                  "missing or linked browser evidence")
            with ZipFile(path) as archive:
                prove("word/document.xml" in archive.namelist() and archive.testzip() is None,
                      "invalid browser DOCX")
        originals = {name: digest(path) for name, path in paths.items()}

        office = LibreOffice()
        binary = office.office
        version = subprocess.check_output([binary, "--version"], text=True, timeout=20).strip()
        prove(VERSION.fullmatch(version), "real LibreOffice Writer version not identified")
        version_family = version.split()[1].split(".")[:2]
        uno_totals, pdf_totals = [], []
        with office as session:
            for file in ("with_toc_docx", "without_toc_docx"):
                actual_pages = session.measure(Package(paths[file].read_bytes()))
                uno_totals.append(actual_pages.total)
                expected_marks = {"fk_toc_0": "3", "fk_toc_1": "4"} if file == "with_toc_docx" else {}
                prove(dict(actual_pages) == expected_marks, "unexpected physical bookmark pages from UNO")
        prove(uno_totals == [4, 3], "unexpected UNO pagination")

        rendered = tmp / "render"
        rendered.mkdir()
        profile = (tmp / "render-profile").as_uri()
        subprocess.run([binary, f"-env:UserInstallation={profile}", "--headless", "--convert-to",
                        "pdf:writer_pdf_Export", "--outdir", str(rendered),
                        str(paths["with_toc_docx"]), str(paths["without_toc_docx"])],
                       cwd=root, check=True, timeout=100)
        outputs = dict(with_toc_pdf=rendered/"with-toc.pdf", without_toc_pdf=rendered/"without-toc.pdf")
        for path in outputs.values():
            prove(path.is_file() and not path.is_symlink(), "Writer renderer did not create an actual PDF")
            check_title(path)
            with fitz.open(path) as document:
                meta = document.metadata
                producer = meta.get("producer", "").split()
                prove(meta.get("creator") == "Writer" and len(producer) >= 2
                      and producer[0] == version.split()[0] and producer[1].split(".")[:2] == version_family,
                      "PDF producer differs from measured Writer executable")
                pdf_totals.append(len(document))
                if path == outputs["without_toc_pdf"]:
                    prove(not any("Содержание" in page.get_text() for page in document),
                          "a prior TOC leaked into the no-TOC report")
        prove(pdf_totals == [4, 3], "unexpected PDF pagination")
        targets = check_targets(outputs["with_toc_pdf"], 2, 2,
                                [["1. Измерения", 3], ["Список литературы", 4]])
        prove(targets["status"] == "PASS", "rendered TOC text/link did not reach the exact heading")
        prove(originals == {name: digest(path) for name, path in paths.items()},
              "browser documents changed during UNO/render audit")
        verify_artifact()
        proof = {
            "policy": POLICY, "status": "PASS", "word_native": "NOT RUN", "mocked": False,
            "backend": "LibreOffice Writer via UNO", "renderer": "Writer PDF export",
            "browser": "Chromium", "uno_page_counts": uno_totals, "rendered_page_counts": pdf_totals,
            "toc_exact_targets": targets["observed"], "verified_title_pages": len(outputs),
            "writer_version": version, "core_sha256": actual["core_sha256"], "pages_sha256": actual["pages_sha256"],
            "digests": originals | {name: digest(path) for name, path in outputs.items()},
        }
        prove(valid_proof(proof, actual), "malformed generated proof")
        return proof


def check_handoff(proof_path, expected_sha, evidence, readiness):
    """Return the exact checked validate-job receipt; never launch a renderer."""
    policies = (evidence.get("docx_compatibility"), readiness.get("docx_compatibility"))
    if policies == (None, None) and not any("docx_compatibility" in data for data in (evidence, readiness)):
        if expected_sha or proof_path.exists() or proof_path.is_symlink():
            raise ValueError("Unexpected Writer proof in native Word mode")
        return
    if (policies != (POLICY, POLICY) or evidence.get("word_native") != "NOT RUN"
            or evidence.get("release_mode") != "docx-only" or readiness.get("release_mode") != "docx-only"
            or evidence.get("pdf_enabled") is not False or readiness.get("pdf_ready") is not False
            or readiness.get("ready") is not True or readiness.get("blockers") != []):
        raise ValueError("Writer handoff is not approved for this deployment")
    if not HEX.fullmatch(expected_sha) or not proof_path.is_file() or proof_path.is_symlink():
        raise ValueError("Missing immutable Writer proof from validation")
    data = proof_path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError("Writer proof changed after validation")
    hashes = ("pages_sha256", "core_sha256")
    identity = {key: evidence.get(key) for key in hashes}
    proof = json.loads(data)
    if any(readiness.get(key) != identity[key] for key in hashes) or not valid_proof(proof, identity):
        raise ValueError("Writer handoff does not prove this candidate")
    return proof


def main():
    parser = argparse.ArgumentParser(description="Check immutable Writer evidence from the same validation job")
    parser.add_argument("--verify-handoff", type=Path, required=True)
    args = parser.parse_args()
    from scripts.audit_release import RELEASE_FILES, ROOT
    def load(name):
        return json.loads((ROOT / "gates" / name).read_text(encoding="utf-8"))
    try:
        check_handoff(args.verify_handoff, os.getenv("FKGOST_WRITER_PROOF_SHA", ""),
                      *map(load, RELEASE_FILES["docx-only"]))
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
