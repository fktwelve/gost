"""Pin Pages to one audited directory; never infer or grant release approval."""
import argparse
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from .audit_release import RELEASE_FILES, ROOT, audit_dist
from .release_gate import core_hash, evaluate
from .writer_release_proof import POLICY as WRITER_POLICY, valid_proof


def inventory(folder: Path) -> dict:
    entries, digest, size = {}, hashlib.sha256(), 0
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Missing or linked build directory")
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Linked build entry")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("Non-file build entry")
        key = path.relative_to(folder).as_posix()
        data = path.read_bytes()
        sha = hashlib.sha256(data).digest()
        digest.update(key.encode("utf-8") + b"\0" + sha)
        entries[key] = sha.hex()
        size += len(data)
    if "index.html" not in entries:
        raise ValueError("Missing index.html")
    return {"pages_sha256": digest.hexdigest(), "files": entries, "bytes": size}


def require_approval(actual: dict, evidence: dict, readiness: dict) -> None:
    result = evaluate(evidence, actual["core_sha256"])
    blockers = list(result["blockers"])
    if readiness.get("ready") is not True or readiness.get("blockers") != []:
        blockers.append("readiness")
    if readiness.get("pdf_ready") is not True:
        blockers.append("pdf_ready")
    # This workflow ships the separate PDF demo, not the DOCX-only control.
    # An admission for a PDF-disabled build must never unlock this one.
    if evidence.get("pdf_enabled") is not True or not result["pdf_ready"]:
        blockers.append("pdf_demo_approval")
    if evidence.get("expected_unique_inputs") != 30 or type(evidence.get("unique_inputs")) is not int:
        blockers.append("locked_corpus")
    for check in ("pdf_demo_browser", "visual_review", "android_chrome"):
        if evidence.get(check) != "PASS":
            blockers.append(check)
    for key in ("core_sha256", "pages_sha256"):
        if evidence.get(key) != actual[key] or readiness.get(key) != actual[key]:
            blockers.append(key)
    if blockers:
        raise ValueError("Release blocked: " + ", ".join(blockers))


def assert_docx_only_artifact(folder: Path) -> None:
    """Supplement the default browser checks; reject a wrongly enabled Vite bundle."""
    class Scripts(HTMLParser):
        def __init__(self):
            super().__init__()
            self.scripts = []

        def handle_starttag(self, tag, attrs):
            if tag == "script":
                self.scripts.append(dict(attrs).get("src"))

    parser = Scripts()
    parser.feed((folder / "index.html").read_text(encoding="utf-8"))
    if len(parser.scripts) != 1 or not re.fullmatch(r"/gost/assets/index-[\w-]+\.js", parser.scripts[0] or ""):
        raise ValueError("Expected the pinned Pages app entrypoint")
    bundle = (folder / parser.scripts[0].removeprefix("/gost/")).read_text(encoding="utf-8")
    if "В этой версии поддерживается только DOCX." not in bundle or any(
        marker in bundle for marker in (
            "Попробовать PDF", "Демо-версия импорта PDF", "Пробный импорт PDF на этом устройстве",
        )
    ):
        raise ValueError("PDF demo or preview is enabled or the DOCX-only build cannot be identified")


def require_docx_only_approval(actual: dict, evidence: dict, readiness: dict, *, fresh_writer=None) -> dict | None:
    """Separate consent and evidence for a PDF-disabled artifact, not a demo bypass."""
    result = evaluate(evidence, actual["core_sha256"])
    blockers = list(result["blockers"])
    if evidence.get("release_mode") != "docx-only" or readiness.get("release_mode") != "docx-only":
        blockers.append("release_mode")
    if evidence.get("pdf_enabled") is not False or readiness.get("pdf_ready") is not False:
        blockers.append("docx_only_approval")
    if readiness.get("ready") is not True or readiness.get("blockers") != []:
        blockers.append("readiness")
    if evidence.get("expected_unique_inputs") != 30 or type(evidence.get("unique_inputs")) is not int:
        blockers.append("locked_corpus")
    operations = evidence.get("synthetic_operations")
    if type(operations) is not int or operations < 1000:
        blockers.append("locked_synthetic_operations")
    for check in ("docx_only_browser", "visual_review", "android_chrome"):
        if evidence.get(check) != "PASS":
            blockers.append(check)
    for key in ("core_sha256", "pages_sha256"):
        if evidence.get(key) != actual[key] or readiness.get(key) != actual[key]:
            blockers.append(key)
    # Only the expressly approved DOCX-only choice can replace the native
    # Word blocker. The generic/PDF gate never uses this alternative.
    proof = None
    policies = (evidence.get("docx_compatibility"), readiness.get("docx_compatibility"))
    writer_allowed = (policies == (WRITER_POLICY, WRITER_POLICY)
                      and evidence.get("word_native") == "NOT RUN")
    if any("docx_compatibility" in data for data in (evidence, readiness)) and not writer_allowed:
        blockers.append("writer_policy_not_approved")
    if writer_allowed:
        blockers.remove("word_native")
        if not blockers:
            if fresh_writer is None:
                blockers.append("fresh_writer_proof_required")
            else:
                proof = fresh_writer()
                if not valid_proof(proof, actual):
                    blockers.append("invalid_writer_proof")
                else:
                    print("Writer compatibility proof " + json.dumps(proof, sort_keys=True))
    if blockers:
        raise ValueError("Release blocked (DOCX-only): " + ", ".join(blockers))
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "check", "publish"))
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--release-mode", choices=RELEASE_FILES, default="pdf-demo")
    parser.add_argument("--writer-proof-out", type=Path, help="Record a fresh validate-job receipt; never an input")
    args = parser.parse_args()
    if args.writer_proof_out and (args.action != "publish" or args.release_mode != "docx-only"):
        parser.error("--writer-proof-out is for DOCX-only publication validation")
    if args.writer_proof_out and (args.writer_proof_out.exists() or args.writer_proof_out.is_symlink()):
        parser.error("Use a new Writer proof path")
    audit_dist()
    actual = inventory(ROOT / "dist") | {"core_sha256": core_hash()}
    if args.release_mode == "docx-only":
        try:
            assert_docx_only_artifact(ROOT / "dist")
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    if args.action == "record":
        args.manifest.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
    elif actual != json.loads(args.manifest.read_text(encoding="utf-8")):
        raise SystemExit("Pages artifact changed after build")
    print("Final Pages SHA256", actual["pages_sha256"], "core", actual["core_sha256"])
    if args.action == "publish":
        def load(name):
            return json.loads((ROOT / "gates" / name).read_text(encoding="utf-8"))
        try:
            evidence, readiness = map(load, RELEASE_FILES[args.release_mode])
            if args.release_mode == "docx-only":
                from .writer_release_proof import collect
                proof = require_docx_only_approval(actual, evidence, readiness, fresh_writer=lambda: collect(actual, ROOT))
                if proof and args.writer_proof_out:
                    with args.writer_proof_out.open("x", encoding="utf-8") as file:
                        file.write(json.dumps(proof, sort_keys=True) + "\n")
            else:
                require_approval(actual, evidence, readiness)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
