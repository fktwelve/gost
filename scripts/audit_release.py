"""Enforce the repository and Pages artifact allowlists before publication."""
from pathlib import Path
import argparse
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
RELEASE_FILES = {
    "pdf-demo": ("release-evidence.json", "release-readiness.json"),
    "docx-only": ("release-docx-only-evidence.json", "release-docx-only-readiness.json"),
}
ALLOW = {
    "tests/browser-demo.spec.js", "tests/browser-demo-guards.spec.js",
    "tests/browser-writer-multipage.spec.js", "tests/browser-pdf-zip-repeat.spec.js",
    "src/pdf/long-writer-table.ts", "src/pdf/writer-classic.ts", "src/pdf/writer-table-identity.ts",
    "tests/browser-toc-first-pass.spec.js",
    "tests/browser-options.spec.js", "tests/browser-captions.spec.js",
    ".gitignore", ".nvmrc", ".github/workflows/pages.yml", "README.md",
    "index.html", "package.json", "package-lock.json", "playwright.config.js",
    "tsconfig.json", "vite.config.js", "profiles/default.json", "requirements-pdf.txt",
    "AGENTS.md", "MASTER-PROMPT.md", "PROGRESS.md", "START.md", "ПРОДОЛЖЕНИЕ.md",
    "Запустить fkgost full-16.command", "Включить импорт PDF.command",
}
FOLDERS = (
    r"engine_py/(?:spike\.py|fkgost/[a-z_]+\.py)",
    r"src/(?:main\.tsx|(?:engine|pdf)/[a-z_]+\.ts|ui/[a-zA-Z_]+\.(?:tsx?|css))",
    r"tests/(?:[a-z0-9_]+\.py|browser(?:-bench|-pdf)?\.spec\.js)",
    r"scripts/(?:[a-zA-Z0-9_.-]+\.(?:py|mjs|html|applescript)|licenses/[A-Z0-9.\-]+\.txt)",
    r"(?:docs|agents|audits|gates)/[a-zA-Z0-9_.-]+\.(?:md|json|txt)",
    r"orchestration/(?:[a-zA-Z0-9_.-]+\.(?:py|json)|tests/[a-zA-Z0-9_.-]+\.py)",
    r"(?:UPDATE-[a-zA-Z0-9_.-]+|RELEASE-[a-zA-Z0-9_.-]+|SNAPSHOT-[a-zA-Z0-9_.-]+|PATCH_README)\.md",
)
DISTRIBUTION = re.compile(
    r"(?:index\.html|assets/[\w.-]+\.(?:mjs|js|css)|"
    r"runtime-0\.27\.0/(?:pyodide\.mjs|pyodide\.asm\.js|pyodide\.asm\.wasm|"
    r"python_stdlib\.zip|pyodide-lock\.json|package\.json)|"
    r"licenses/(?:PYODIDE-MPL-2\.0|CPYTHON-LICENSE|REACT-LICENSE|REACT-DOM-LICENSE|PDFJS-LICENSE|DOCX-PREVIEW-LICENSE|PDF-LIB-LICENSE|HTML-TO-IMAGE-LICENSE|JSZIP-LICENSE|NOTICE)\.txt)"
)
PRIVATE = re.compile(
    rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
    rb"sk-(?:proj-)?[A-Za-z0-9_\-]{36,}|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|"
    rb"/" rb"Users/[^/\s]+/|codex_auth_token\s*[:=])"
)


def allowed(path):
    return path in ALLOW or any(re.fullmatch(pattern, path) for pattern in FOLDERS)


def verify_contents(path, data):
    if PRIVATE.search(data):
        raise SystemExit(f"Unexpected private content in {path}")


def audit_source():
    git = ["git", "-C", str(ROOT)]
    names = subprocess.check_output(git + ["ls-files", "-z"]).decode().split("\0")
    files = [path for path in names if path]
    if not files or "README.md" not in files:
        raise SystemExit("Audit a clean public checkout with the public README")
    for path in files:
        if not allowed(path):
            raise SystemExit(f"Unexpected public source file: {path}")
        file = ROOT / path
        if not file.is_file() or file.is_symlink():
            raise SystemExit(f"Invalid source file: {path}")
        verify_contents(path, subprocess.check_output(git + ["show", ":" + path]))
    print(f"Public source allowlist: {len(files)} tracked files")


def audit_dist():
    dist = ROOT / "dist"
    if not (dist / "runtime-0.27.0/pyodide.asm.wasm").is_file() or not (dist / "index.html").is_file():
        raise SystemExit("Build dist before auditing")
    files = [path for path in dist.rglob("*") if path.is_file() or path.is_symlink()]
    for path in files:
        key = path.relative_to(dist).as_posix()
        if path.is_symlink() or not DISTRIBUTION.fullmatch(key):
            raise SystemExit(f"Unexpected Pages file: {key}")
        if path.suffix not in {".wasm", ".zip"}:
            verify_contents(key, path.read_bytes())
    html = (dist / "index.html").read_bytes()
    if not re.search(rb'<script[^>]+src="(?:/gost/|\./)assets/', html):
        raise SystemExit("Entry point must use the GitHub Pages base /gost/")
    if b"connect-src 'self'" not in html:
        raise SystemExit("Missing same-origin document policy")
    total = sum(path.stat().st_size for path in files)
    if total > 35 * 1024 * 1024:
        raise SystemExit("Distribution unexpectedly exceeds 35 MiB")
    print(f"Pages allowlist: {len(files)} files, {total / 1024 / 1024:.2f} MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", action="store_true")
    parser.add_argument("--dist", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--release-mode", choices=RELEASE_FILES, default="pdf-demo")
    args = parser.parse_args()
    if not (args.source or args.dist or args.publish):
        parser.error("Choose --source, --dist or --publish")
    if args.source:
        audit_source()
    if args.dist:
        audit_dist()

    if args.publish:
        gate = json.loads((ROOT / "gates" / RELEASE_FILES[args.release_mode][1]).read_text(encoding="utf-8"))
        if gate.get('ready') is not True or gate.get('blockers'):
            raise SystemExit('Release blocked: ' + '; '.join(gate.get('blockers', [])))
        if args.release_mode == "docx-only":
            if gate.get("release_mode") != "docx-only" or gate.get("pdf_ready") is not False or gate.get("blockers") != []:
                raise SystemExit("Release blocked: mismatched DOCX-only readiness")
        print('Manual release readiness gate: approved')
