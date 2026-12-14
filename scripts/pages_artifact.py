"""Pin Pages to one audited directory; never infer or grant release approval."""
import argparse
import hashlib
import json
from pathlib import Path

from .audit_release import ROOT, audit_dist
from .release_gate import core_hash, evaluate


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "check", "publish"))
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    audit_dist()
    actual = inventory(ROOT / "dist") | {"core_sha256": core_hash()}
    if args.action == "record":
        args.manifest.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
    elif actual != json.loads(args.manifest.read_text(encoding="utf-8")):
        raise SystemExit("Pages artifact changed after build")
    print("Final Pages SHA256", actual["pages_sha256"], "core", actual["core_sha256"])
    if args.action == "publish":
        def load(name):
            return json.loads((ROOT / "gates" / name).read_text(encoding="utf-8"))
        try:
            require_approval(actual, load("release-evidence.json"), load("release-readiness.json"))
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
