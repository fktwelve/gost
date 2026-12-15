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

EXPECTED_PAGES = "158743857aacc64a4b83adeb1bdf99b6bef13f3757e10bfcb1e5ea80ee5a7f34"
EXPECTED_CORE = "7c53e91cb7952df24ce9ffd59bb9b799ce7b32c07c51916c718492b12181c26f"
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


class InvalidFileChoice(RuntimeError):
    """File-specific W3C refusal, not an arbitrary WebDriver failure."""


def webdriver(base, method, route, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(base + route, data=data, method=method,
                      headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with HTTP.open(request, timeout=30) as response:
            result = json.load(response)["value"]
    except HTTPError as exc:
        error = json.loads(exc.read().decode("utf-8", "replace")).get("value", {})
        if (exc.code == 400 and method == "POST" and route.endswith("/value")
                and error.get("error") == "invalid argument"):
            raise InvalidFileChoice(error.get("message", "Invalid file choice")) from None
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


def exercise_inputs(js, load, file_input, absent_pdf_controls, source, pdf_path, actual):
    """Check picker + app independently; never count a driver error as app rejection."""
    target = "input[type=file]#word-file"
    probe = "input[type=file]#qa-native-probe"
    docx_accept = ".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    def choose(path, selector):
        # The app clears its input on change. Capture the selected File first.
        # Keep a DOM receipt, not a mutable JS global across WebDriver calls.
        js("""
          const el = document.querySelector(arguments[0]);
          const root = document.documentElement;
          delete root.dataset.qaNativeChange;
          el.addEventListener('change', ev => {
            const file = el.files[0];
            const observed = {trusted:ev.isTrusted, name:file?.name, count:el.files.length};
            const record = () => { root.dataset.qaNativeChange = JSON.stringify(observed); };
            record();
            if (!file) return;
            const reader = new FileReader();
            reader.onloadend = () => {
              if (reader.error || !reader.result) observed.failure = reader.error?.name || 'empty result';
              else observed.bytes = Array.from(new Uint8Array(reader.result));
              record();
            };
            reader.readAsArrayBuffer(file);
          }, {capture:true, once:true, passive:true});
        """, selector)
        try:
            file_input(path, selector)
        except InvalidFileChoice:
            require(js("""
              return !document.documentElement.dataset.qaNativeChange &&
                document.querySelector(arguments[0]).files.length === 0;
            """, selector), "Driver rejected a selection after change")
            return False

        def receipt():
            raw = js("return document.documentElement.dataset.qaNativeChange || null;")
            if not raw:
                return None
            event = json.loads(raw)
            require(event["trusted"] is True and event["count"] == 1 and event.get("name") == path.name,
                    f"Untrusted or unexpected file change on {selector}")
            require(not event.get("failure"), f"FileReader failed on {selector}: {event.get('failure')}")
            return event if "bytes" in event else None

        try:
            observed = wait_for(receipt, 10, f"trusted file selection on {selector}")
        except RuntimeError:
            print("Selection state:", selector, js("""
              return {files:document.querySelector(arguments[0])?.files.length,
                      change:!!document.documentElement.dataset.qaNativeChange};
            """, selector), flush=True)
            raise
        require(bytes(observed["bytes"]) == path.read_bytes(), "Native selection did not match the fixture")
        return True

    def fresh_negative():
        load("#pdf-demo")
        require(absent_pdf_controls() and js("""
          return location.hash === '#pdf-demo' && document.querySelector('#word-file').accept === arguments[0]
            && !document.querySelector('.error') && !document.querySelector('a[download]');
        """, docx_accept), "Direct hash exposed PDF, a stale error, or an unexpected picker")

    def add_probe(accept):
        # Disposable sibling outside the product form. Never change its actual accept filter.
        js("""
          const probe = document.createElement('input');
          probe.type = 'file';
          probe.id = 'qa-native-probe'; probe.accept = arguments[0];
          document.body.prepend(probe);
          probe.scrollIntoView({block:'center'});
          probe.focus();
          const rect = probe.getBoundingClientRect();
          if (rect.width <= 1 || rect.height <= 1 || getComputedStyle(probe).clip !== 'auto')
            throw Error('Disposable file input is not visible');
        """, accept)

    def transfer(kind):
        add_probe(".pdf")
        require(choose(pdf_path, probe), "Driver could not select the same PDF on an accepting control")
        js("""
          const probe = document.getElementById('qa-native-probe');
          const dataTransfer = new DataTransfer();
          dataTransfer.items.add(probe.files[0]);
          probe.remove();
          if (arguments[0] === 'change') {
            const el = document.getElementById('word-file');
            el.files = dataTransfer.files;
            el.dispatchEvent(new Event('change', {bubbles:true}));
          } else {
            const drop = new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer});
            document.querySelector('.dropzone').dispatchEvent(drop);
            if (!drop.defaultPrevented) throw Error('Drop handler did not run');
          }
        """, kind)

    def check_refusal():
        wait_for(lambda: js("""
          return document.querySelector('[role=status] .error')?.innerText.trim()
            === 'В этой версии поддерживается только DOCX.';
        """), 15, "real PDF input refusal")
        require(js("""
          return !document.querySelector('a[download]') && !document.querySelector('.file-summary') &&
            Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()==='Оформить документ')?.disabled===true
        """), "PDF refusal exposed a result or enabled formatting")
        require(not actual.exists() and not any(actual.parent.glob(pdf_path.stem + "*")) and
                absent_pdf_controls(), "Unexpected download or PDF control after refusal")

    pdf_error = None
    route = None
    try:
        fresh_negative()
        direct = choose(pdf_path, target)
        if not direct:
            # Some Apple WebDriver versions enforce accept before change. Establish
            # this with opposite native control outcomes for identical PDF bytes.
            require(js("return !document.querySelector('.error,a[download],.file-summary');"),
                    "Picker claimed rejection after modifying app state")
            add_probe(docx_accept)
            require(not choose(pdf_path, probe), "PDF choice failed only on the app's input")
            js("document.getElementById('qa-native-probe').remove();")
            fresh_negative()  # Discard both refused native selections before the positive control.
            transfer("change")
        check_refusal()
        fresh_negative()
        transfer("drop")
        check_refusal()
        route = "native-change" if direct else "native-filter-confirmed-and-forced-change"
    except Exception as exc:
        # Keep the error fatal, but diagnose DOCX independently on a fresh page.
        print("PDF-off stage failed:", exc, flush=True)
        pdf_error = exc
    require(not actual.exists() and not actual.is_symlink() and not any(actual.parent.glob(pdf_path.stem + "*")),
            "Unexpected physical download before the DOCX control")
    load()
    require(choose(source, target), "Native DOCX selection failed")
    return route, pdf_error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    require(platform.system() == "Darwin" and os.environ.get("GITHUB_ACTIONS") == "true",
            "Run only on the review macOS Actions runner")
    manifest = json.loads(args.manifest.read_bytes())
    require(manifest["pages_sha256"] == EXPECTED_PAGES and manifest["core_sha256"] == EXPECTED_CORE,
            "Build did not match the pinned DOCX-only candidate bytes")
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
            return webdriver(service, "GET", "/status").get("ready") is True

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

        def file_input(path, selector):
            found = cmd("POST", "/element", {"using": "css selector", "value": selector})
            element = found["element-6066-11e4-a52e-4f735466cecf"]
            cmd("POST", f"/element/{element}/value", {"text": str(path), "value": list(str(path))})

        def load(fragment=""):
            cmd("POST", "/url", {"url": "about:blank"})  # No stale state across hash changes.
            cmd("POST", "/url", {"url": BASE + fragment})
            wait_for(lambda: js("return Boolean(document.querySelector('#word-file'));"), 20, "actual page UI")

        def absent_pdf_controls():
            return js("""
              return !document.querySelector('[href="#pdf-demo"]') &&
                !Array.from(document.querySelectorAll('button,a,[role=tab]')).some(e=>e.textContent.includes('Попробовать PDF')) &&
                !document.querySelector('#word-file').accept.toLowerCase().includes('.pdf');
            """)

        pdf_route, pdf_error = exercise_inputs(js, load, file_input, absent_pdf_controls, source, pdf_path, actual)
        print("Native DOCX selection and exact bytes verified", flush=True)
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
        evidence = {"scope": "review QA; not release approval",
                    "candidate_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                    "workflow_run_id": os.environ["GITHUB_RUN_ID"],
                    "workflow_run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
                    "browser": "Safari", "browser_version": version, "platform": platform.platform(),
                    "pages_sha256": EXPECTED_PAGES, "core_sha256": EXPECTED_CORE,
                    "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                    "native_docx_selection_bytes_verified": True,
                    "real_docx_upload": True, "actual_physical_download": True,
                    "docx_semantic_cpython_parity": True, "independent_docx_validator": True,
                    "download_sha256": hashlib.sha256(proof.read_bytes()).hexdigest()}
        if pdf_error is not None or not pdf_route:
            print(json.dumps({**evidence, "status": "HOLD", "scope": "DOCX stage only; PDF-off incomplete"}), flush=True)
            raise RuntimeError("Safari QA incomplete: the PDF-off stage failed") from pdf_error
        evidence.update({"status": "PASS", "pdf_picker_route": pdf_route, "pdf_drop_refused": True,
                         "pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
                         "real_pdf_upload_refused_under_pdf_demo_hash": True})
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
