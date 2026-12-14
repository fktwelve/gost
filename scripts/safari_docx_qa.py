"""Safari-only read-only QA for the pinned DOCX-only build; not release approval."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
import zipfile

EXPECTED_PAGES = "8daf67e2b4522fbdb2767c91153ba295bd41d0d87ea67b2d02081b3687648bc4"
EXPECTED_CORE = "f2e515201a61fa5bb8f48f23fd3e189046761cc5236320a22f501b08099d1cae"
BASE = "http://127.0.0.1:4173/gost/"
HTTP = build_opener(ProxyHandler({}))


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def wait_for(predicate, seconds, stage):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except (URLError, ConnectionError):
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Timed out: {stage}")


def webdriver(base, method, route, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(base + route, data=data, method=method,
                      headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with HTTP.open(request, timeout=30) as response:
            result = json.load(response)["value"]
    except HTTPError as exc:
        error = json.loads(exc.read().decode("utf-8", "replace")).get("value", {})
        raise RuntimeError(f"Safari WebDriver {method} {route.split('/')[-1]}: "
                           f"{error.get('error', exc.code)}: {error.get('message', '')}") from None
    if isinstance(result, dict) and "error" in result:
        raise RuntimeError(f"Safari WebDriver: {result['error']}")
    return result


def native_driver():
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    return subprocess.Popen(["/usr/bin/safaridriver", "-p", str(port)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), f"http://127.0.0.1:{port}"


def complete(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size == 0:
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.testzip() is None and "word/document.xml" in archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    require(platform.system() == "Darwin" and os.environ.get("GITHUB_ACTIONS") == "true",
            "Run only on the review macOS Actions runner")
    manifest = json.loads(args.manifest.read_bytes())
    require(manifest["pages_sha256"] == EXPECTED_PAGES and manifest["core_sha256"] == EXPECTED_CORE,
            "Build did not match the pinned fc24359 DOCX-only bytes")
    sys.path.insert(0, str(Path.cwd()))
    import pymupdf
    from tests.test_references import report

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    source = out / "safari-control.docx"
    source.write_bytes(report())
    pdf_path = out / "safari-pdf-off.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Synthetic DOCX-only negative control 004217")
        pdf.save(pdf_path)
    downloads = Path.home() / "Downloads"
    downloads.mkdir(exist_ok=True)
    actual = downloads / "safari-control_fkgost-full16-next.docx"
    require(not actual.exists() and not actual.is_symlink(), "Stale synthetic output already in Downloads")
    server = subprocess.Popen(
        ["node", "node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1",
         "--port", "4173", "--strictPort"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    driver = None
    session = None
    try:
        def http_ready():
            if server.poll() is not None:
                raise RuntimeError("Pinned static preview could not start")
            with HTTP.open(BASE, timeout=1) as response:
                return hashlib.sha256(response.read()).hexdigest() == manifest["files"]["index.html"]

        wait_for(http_ready, 15, "pinned Pages response")
        driver, service = native_driver()
        def driver_ready():
            if driver.poll() is not None:
                raise RuntimeError("Apple safaridriver could not start")
            return webdriver(service, "GET", "/status")

        wait_for(driver_ready, 15, "Apple safaridriver service")
        result = webdriver(service, "POST", "/session", {"capabilities": {"alwaysMatch": {"browserName": "safari"}}})
        session = "/session/" + result["sessionId"]
        caps = result["capabilities"]
        require(caps.get("browserName", "").lower() == "safari" and caps.get("browserVersion"),
                "No genuine Safari capabilities returned")
        version = caps["browserVersion"]

        def cmd(method, path, payload=None):
            return webdriver(service, method, session + path, payload)

        def js(script, *arguments):
            return cmd("POST", "/execute/sync", {"script": script, "args": arguments})

        def file_input(path):
            found = cmd("POST", "/element", {"using": "css selector", "value": "input[type=file]#word-file"})
            element = found["element-6066-11e4-a52e-4f735466cecf"]
            cmd("POST", f"/element/{element}/value", {"text": str(path), "value": list(str(path))})

        def load(fragment=""):
            cmd("POST", "/url", {"url": BASE + fragment})
            wait_for(lambda: js("return Boolean(document.querySelector('#word-file'));"), 20, "actual page UI")

        def absent_pdf_controls():
            return js("""
              return !document.querySelector('[href="#pdf-demo"]') &&
                !Array.from(document.querySelectorAll('button,a,[role=tab]')).some(e=>e.textContent.includes('Попробовать PDF')) &&
                !document.querySelector('#word-file').accept.toLowerCase().includes('.pdf');
            """)

        load("#pdf-demo")
        require(absent_pdf_controls(), "Direct hash incorrectly exposed PDF")
        file_input(pdf_path)
        wait_for(lambda: js("return document.body.innerText.includes('В этой версии поддерживается только DOCX.');"),
                 15, "real PDF input refusal")
        require(js("""
          return !document.querySelector('a[download]') &&
            Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()==='Оформить документ')?.disabled===true
        """), "PDF refusal exposed a result or enabled formatting")
        require(not actual.exists() and absent_pdf_controls(), "Unexpected PDF control after refusal")

        load()
        file_input(source)
        wait_for(lambda: js("""
          return Array.from(document.querySelectorAll('button'))
            .some(b=>b.textContent.trim()==='Оформить документ' && !b.disabled)
        """), 90, "real DOCX analysis")
        button = cmd("POST", "/element", {"using": "xpath", "value": "//button[normalize-space(.)='Оформить документ']"})
        cmd("POST", f"/element/{button['element-6066-11e4-a52e-4f735466cecf']}/click", {})
        wait_for(lambda: js("""
          const a=document.querySelector('a[download]');
          return Boolean(a && a.href.startsWith('blob:') && a.download==='safari-control_fkgost-full16-next.docx');
        """), 90, "download anchor with expected filename")
        link = cmd("POST", "/element", {"using": "css selector", "value": "a[download]"})
        cmd("POST", f"/element/{link['element-6066-11e4-a52e-4f735466cecf']}/click", {})
        wait_for(lambda: complete(actual), 60, "fresh physical Safari DOCX download (not a blob read)")
        proof = out / "actual-safari.docx"
        shutil.copyfile(actual, proof)
        expected = out / "expected-cpython.docx"
        subprocess.run([sys.executable, "-m", "scripts.process", str(source), str(expected),
                        "--backend", "estimate", "--blank-title"], check=True)
        subprocess.run([sys.executable, "-m", "tests.synthetic", "--semantic", str(proof), str(expected)], check=True)
        checked = subprocess.run(
            [sys.executable, "-m", "engine_py.fkgost.cli", "validate", str(source), str(proof)],
            check=True, capture_output=True, text=True)
        require(json.loads(checked.stdout).get("status") == "PASS", "Independent DOCX validator did not pass")
        evidence = {"status": "PASS", "scope": "review QA; not release approval",
                    "browser": "Safari", "browser_version": version, "platform": platform.platform(),
                    "pages_sha256": EXPECTED_PAGES, "core_sha256": EXPECTED_CORE,
                    "real_docx_upload": True, "actual_physical_download": True,
                    "docx_semantic_cpython_parity": True, "independent_docx_validator": True,
                    "real_pdf_upload_refused_under_pdf_demo_hash": True,
                    "download_sha256": hashlib.sha256(proof.read_bytes()).hexdigest()}
        (out / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence))
    finally:
        if driver and session:
            try:
                webdriver(service, "DELETE", session)
            except (OSError, RuntimeError):
                pass
        for process in (driver, server):
            if process and process.poll() is None:
                process.send_signal(signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    main()
