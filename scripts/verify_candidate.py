"""Build and verify a release candidate locally; never publishes or rewrites evidence."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
BROWSER_CASES = [
    "tests/browser.spec.js", "tests/browser-pdf.spec.js", "tests/browser-options.spec.js",
    "tests/browser-captions.spec.js", "tests/browser-toc-first-pass.spec.js",
    "tests/browser-demo.spec.js",
]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("docx-only", "pdf-demo"), required=True)
    p.add_argument("--output", type=Path, required=True, help="New directory outside the checkout")
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    a = p.parse_args()
    output = a.output.resolve()
    if output.is_relative_to(ROOT):
        p.error("keep receipts and downloaded test files outside the checkout")
    output.mkdir(parents=True, exist_ok=False)
    env = os.environ | {"VITE_ENABLE_PDF_PREVIEW": "0", "VITE_ENABLE_PDF_DEMO": "0"}
    # Prevent accepting a different running site's build through reuseExistingServer.
    env["CI"] = "true"
    evidence = {"mode": a.mode, "state": "IN_PROGRESS", "stages": []}

    def save() -> None:
        tmp = output / "receipt.json.tmp"
        tmp.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(output / "receipt.json")

    def run(name: str, *cmd: str) -> bool:
        start = time.monotonic()
        result = {"stage": name, "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                  "status": "RUNNING"}
        evidence["stages"].append(result)
        save()
        print(name, flush=True)
        with (output / (name + ".log")).open("w", encoding="utf-8") as log:
            try:
                code = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log,
                                      stderr=subprocess.STDOUT, check=False).returncode
            except OSError as exc:
                log.write(str(exc) + "\n")
                code = 127
        result.update(status="PASS" if code == 0 else "FAIL", exit_code=code,
                      seconds=round(time.monotonic() - start, 2))
        if name == "python" and (counts_path := output / "python-tests.json").is_file():
            groups = json.loads(counts_path.read_text(encoding="utf-8"))
            result["counts"] = {
                "total": sum(group["total"] for group in groups),
                "skipped": sum(group["skipped"] for group in groups),
                "failed_groups": sum(bool(group.get("failed")) for group in groups),
            }
            if code == 0 and result["counts"]["skipped"]:
                result["status"] = "PASS_WITH_SKIPS"
        save()
        return code == 0

    py = sys.executable
    artifact = (py, "-m", "scripts.pages_artifact")
    pw = ("npm", "run", "test:browser", "--")
    gate_args = ("--release-mode", a.mode)
    manifest = str(output / "pages-manifest.json")
    stages = [
        ("requirements", (py, "-c",
          "import subprocess,sys,shutil; "
          "assert sys.version_info[:2] == (3,12), sys.version; "
          "assert subprocess.check_output(['node','--version'],text=True).startswith('v24.'), 'Need Node 24'; "
          "office=shutil.which('soffice') or shutil.which('libreoffice'); "
          "assert office, 'Need LibreOffice Writer'; "
          "print(sys.version, flush=True); subprocess.run([office,'--version'],check=True)")),
        ("source-audit", (py, "scripts/audit_release.py", "--source")),
        ("python", (py, "scripts/preflight.py", "--jobs", str(a.jobs),
                    "--json", str(output / "python-tests.json"))),
        ("pdf-grid", ("node", "--experimental-strip-types", "scripts/test_pdf_grid.mjs")),
        ("typecheck", ("npm", "run", "typecheck")),
        ("preview-build", ("npm", "run", "build")),
        ("preview-test", (*pw, "tests/browser-pdf.spec.js", "--output", str(output / "preview"))),
        ("build", ("npm", "run", "build")),
        ("dist-audit", (py, "scripts/audit_release.py", "--dist")),
        ("artifact-record", (*artifact, "record", manifest, *gate_args)),
        ("embedded-core", ("node", "--input-type=module", "-e",
                           "import { embeddedCore } from './scripts/embedded_core.mjs'; embeddedCore()")),
        ("browser", (*pw, *BROWSER_CASES, *(
            ["tests/browser-demo-guards.spec.js"] if a.mode == "pdf-demo" else []
        ), "--output", str(output / "browser"))),
        ("benchmark", (*pw, "tests/browser-bench.spec.js", "--project=chromium",
                       "--output", str(output / "benchmark"))),
        ("artifact-recheck", (*artifact, "check", manifest, *gate_args)),
        ("release-gate", (*artifact, "publish", manifest, *gate_args)),
        ("release-readiness", (py, "scripts/audit_release.py", "--publish", *gate_args)),
    ]
    for name, cmd in stages:
        env["PLAYWRIGHT_HTML_OUTPUT_DIR"] = str(output / (name + "-html"))
        env["VITE_ENABLE_PDF_PREVIEW"] = "1" if name.startswith("preview-") else "0"
        env["VITE_ENABLE_PDF_DEMO"] = "1" if a.mode == "pdf-demo" and not name.startswith("preview-") else "0"
        if not run(name, *cmd):
            evidence["state"] = "HOLD"
            save()
            print(f"HOLD: {name}. See {output}", file=sys.stderr)
            return 1
        if name == "artifact-record":
            evidence["artifact"] = json.loads(Path(manifest).read_text(encoding="utf-8"))
            save()
    evidence["state"] = "GATE_PASSED_NOT_PUBLISHED"
    save()
    print("Release gate passed. No deployment was performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
