"""Enforce the repository and Pages artifact allowlists before publication."""
from pathlib import Path
import argparse
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ALLOW = {
    ".gitignore", ".nvmrc", ".github/workflows/pages.yml", "README.md",
    "index.html", "package.json", "package-lock.json", "playwright.config.js",
    "requirements-pdf.txt", "tsconfig.json", "vite.config.js", "profiles/default.json",
}
FOLDERS = (
    r"engine_py/(?:spike\.py|fkgost/[a-z_]+\.py)",
    r"src/(?:main\.tsx|(?:engine|pdf)/[a-z_]+\.ts|ui/[a-zA-Z_]+\.(?:tsx?|css))",
    r"tests/(?:[a-z_]+\.py|browser(?:-bench|-pdf)?\.spec\.js)",
    r"scripts/(?:runtime\.mjs|test-wasm\.mjs|(?:test_r6_wasm|test_packaged_worker)\.mjs|(?:audit_release|layout_backend|lo_measure|normalize_input|optimizer|pdf_import|process|word_pages)\.py|word-pages\.applescript|licenses/[A-Z0-9.\-]+\.txt)",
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
        raise SystemExit("Distribution unexpectedly exceeds 20 MiB")
    print(f"Pages allowlist: {len(files)} files, {total / 1024 / 1024:.2f} MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", action="store_true")
    parser.add_argument("--dist", action="store_true")
    args = parser.parse_args()
    if not (args.source or args.dist):
        parser.error("Choose --source, --dist, or both")
    if args.source:
        audit_source()
    if args.dist:
        audit_dist()
