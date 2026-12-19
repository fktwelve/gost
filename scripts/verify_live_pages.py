"""Verify every public Pages file against the approved manifest, then exercise the live UI."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from scripts.audit_release import DISTRIBUTION, RELEASE_FILES
from scripts.pages_artifact import require_approval, require_docx_only_approval
from scripts.writer_release_proof import check_handoff

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://fktwelve.github.io/gost/"
PUBLIC_FILE_LIMIT = 35 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify_file(item: tuple[str, str]) -> tuple[str, int]:
    name, expected = item
    url = BASE + quote(name, safe="/")
    request = Request(url, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError(f"{name}: unexpected HTTP response")
        raw = response.read(PUBLIC_FILE_LIMIT + 1)
    if len(raw) > PUBLIC_FILE_LIMIT:
        raise ValueError(f"{name}: exceeds build size limit")
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"{name}: live bytes are not the approved artifact")
    return name, len(raw)


def checked_inventory(pin, mode, *, writer_proof_path=None, writer_proof_sha=''):
    files = pin["files"]
    required = {"index.html", "runtime-0.27.0/pyodide.mjs", "runtime-0.27.0/pyodide.asm.wasm",
                "runtime-0.27.0/pyodide-lock.json", "runtime-0.27.0/python_stdlib.zip"}
    if not required <= files.keys() or not all(
        DISTRIBUTION.fullmatch(name) and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
        for name, digest in files.items()
    ):
        raise ValueError("manifest is missing required Pages files or has invalid digests")
    inventory = sha256()
    for name in sorted(files, key=lambda x: x.split("/")):
        inventory.update(name.encode("utf-8") + b"\0" + bytes.fromhex(files[name]))
    if (pin.get("pages_sha256") != inventory.hexdigest()
            or type(pin.get("bytes")) is not int or not 1 <= pin["bytes"] <= PUBLIC_FILE_LIMIT):
        raise ValueError("manifest checksum or size does not match the Pages inventory")
    evidence, readiness = [json.loads((ROOT / "gates" / name).read_text(encoding="utf-8"))
                           for name in RELEASE_FILES[mode]]
    if mode == "docx-only":
        if writer_proof_sha and writer_proof_path is None:
            raise ValueError("Missing immutable Writer proof path from validation")
        proof = (check_handoff(writer_proof_path, writer_proof_sha, evidence, readiness)
                 if writer_proof_path is not None else None)
        require_docx_only_approval(pin, evidence, readiness, fresh_writer=(lambda: proof) if proof else None)
    else:
        if writer_proof_path is not None or writer_proof_sha:
            raise ValueError("Unexpected Writer proof for PDF publication")
        require_approval(pin, evidence, readiness)
    return files


def verify_all(files, total):
    entry = ("index.html", files["index.html"])
    verify_file(("", files["index.html"]))
    index, index_size = verify_file(entry)
    with ThreadPoolExecutor(max_workers=4) as pool:
        checked = dict(pool.map(verify_file, ((k, v) for k, v in files.items() if k != index)))
    checked[index] = index_size
    if sum(checked.values()) != total:
        raise ValueError("public build size does not match the approved manifest")
    return sorted(checked)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("--mode", choices=("docx-only", "pdf-demo"), required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--writer-proof", type=Path,
                   help="Immutable receipt from this run's validation job, checked against FKGOST_WRITER_PROOF_SHA")
    a = p.parse_args()
    output = a.output.resolve()
    if output.is_relative_to(ROOT):
        p.error("keep receipts and downloaded test files outside the checkout")
    output.mkdir(parents=True, exist_ok=False)
    try:
        pin = json.loads(a.manifest.read_text(encoding="utf-8"))
        files = checked_inventory(pin, a.mode, writer_proof_path=a.writer_proof,
                                  writer_proof_sha=os.getenv("FKGOST_WRITER_PROOF_SHA", ""))
        # Fail before any synthetic upload when the live site is not this candidate.
        checked = verify_all(files, pin["bytes"])
    except (OSError, ValueError, KeyError) as exc:
        (output / "live-error.txt").write_text(str(exc) + "\n", encoding="utf-8")
        print(f"LIVE CHECK FAILED: {exc}")
        return 1
    (output / "verified-files.json").write_text(json.dumps(checked, indent=2) + "\n", encoding="utf-8")
    pw = ["npm", "run", "test:browser", "--", "--config", "scripts/live_smoke.config.mjs"]
    cases = [
        ["tests/browser.spec.js", "-g", "format and download locally with CPython parity"],
        ["tests/browser-demo.spec.js", "tests/browser-demo-guards.spec.js"] if a.mode == "pdf-demo"
        else ["tests/browser-pdf.spec.js", "tests/browser-demo.spec.js"],
    ]
    env = os.environ | {"VITE_ENABLE_PDF_DEMO": "1" if a.mode == "pdf-demo" else "0",
                        "VITE_ENABLE_PDF_PREVIEW": "0"}
    for index, selection in enumerate(cases, 1):
        with (output / f"smoke-{index}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run([*pw, *selection, "--output", str(output / f"download-{index}")],
                                    cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
        if result.returncode:
            print(f"LIVE CHECK FAILED: browser case {index}")
            return result.returncode
    try:
        verify_all(files, pin["bytes"])
    except (OSError, ValueError) as exc:
        (output / "live-error.txt").write_text(str(exc) + "\n", encoding="utf-8")
        print(f"LIVE CHECK FAILED: {exc}")
        return 1
    print(f"PASS: {len(checked)} live files match and browser checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
