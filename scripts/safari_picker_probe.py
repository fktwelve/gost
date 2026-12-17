"""One real Safari/NSOpenPanel smoke test, NOT full Safari or release approval.

Only for a fresh GitHub-hosted Intel Mac. No WebDriver, browser settings,
AppleScript, clipboard, accessibility grants, user data or uploaded fixtures.
The native dialog selects one synthetic file. Only a summary leaves the VM.
"""
import argparse
import hashlib
from html import escape
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PIN = json.loads((ROOT / "gates/browser-review-pin.json").read_text(encoding="utf-8"))
PAGES, CORE, BRANCH = (PIN["pages_sha256"], PIN["core_sha256"], PIN["branch"])
assert re.fullmatch(r"[a-f0-9]{64}", PAGES) and re.fullmatch(r"[a-f0-9]{64}", CORE)
UI_TEST = r'''
import Foundation
import XCTest

final class PickerTests: XCTestCase {
    @MainActor
    func testRealInput() throws {
        continueAfterFailure = false
        let input = URL(fileURLWithPath: __FIXTURE__)
        let safari = XCUIApplication(bundleIdentifier: "com.apple.Safari")
        safari.activate()
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 20), "Safari not active")
        func named(_ kind: XCUIElement.ElementType, _ text: String) -> XCUIElement {
            return safari.descendants(matching: kind).matching(NSPredicate(
                format: "label == %@ OR title == %@ OR identifier == %@ OR value == %@", text, text, text, text
            )).firstMatch
        }
        let choose = named(.button, "Выбрать файл")
        let format = named(.button, "Оформить документ")
        let link = named(.link, "Скачать DOCX")
        let pdf = named(.button, "Попробовать PDF")
        XCTAssertTrue(choose.waitForExistence(timeout: 25), "No native web upload button")
        XCTAssertFalse(format.exists, "Unexpected extra formatting step")
        XCTAssertFalse(pdf.exists)
        XCTAssertFalse(link.exists)
        XCTAssertFalse(safari.sheets.firstMatch.exists, "Unexpected initial system sheet")
        print("FKGOST_STAGE launch")
        choose.click()
        let sheet = safari.sheets.firstMatch
        XCTAssertTrue(sheet.waitForExistence(timeout: 10), "No native open panel")
        print("FKGOST_STAGE open-panel")
        safari.typeKey("g", modifierFlags: [.command, .shift])
        Thread.sleep(forTimeInterval: 0.8)
        safari.typeText(input.path)
        Thread.sleep(forTimeInterval: 0.9)
        safari.typeKey(.return, modifierFlags: [])
        Thread.sleep(forTimeInterval: 1.3)
        // Go to Folder selects a file, but some macOS builds still require Open.
        if sheet.exists {
            let open = sheet.buttons.matching(NSPredicate(
                format: "title IN {'Choose', 'Open', 'Upload'} OR label IN {'Choose', 'Open', 'Upload'}"
            )).firstMatch
            XCTAssertTrue(open.waitForExistence(timeout: 5) && open.isEnabled, "File not selectable")
            open.click()
        }
        XCTAssertTrue(named(.staticText, input.lastPathComponent).waitForExistence(timeout: 15),
                      "Synthetic filename not displayed")
        print("FKGOST_STAGE selected")
        XCTAssertTrue(link.waitForExistence(timeout: 95), "No download after automatic formatting")
        XCTAssertFalse(format.exists, "Unexpected extra formatting step")
        XCTAssertFalse(pdf.exists)
        print("FKGOST_STAGE formatted")
        XCTAssertTrue(link.isHittable, "Download link cannot be clicked")
        link.click()
        // Only the normal, site-specific synthetic download confirmation may be accepted.
        // Never answer a system permission, Apple ID, TCC or unrelated browser prompt.
        var clickedPrompt = false
        let browserPromptKinds: [XCUIElement.ElementType] = [.sheet, .alert, .popover, .dialog]
        let siteDownload = NSPredicate(
            format: "(label CONTAINS[c] 'download' AND label CONTAINS '127.0.0.1') OR " +
                    "(value CONTAINS[c] 'download' AND value CONTAINS '127.0.0.1')"
        )
        let promptDeadline = Date().addingTimeInterval(8)
        while Date() < promptDeadline && !clickedPrompt {
            for kind in browserPromptKinds {
                let dialogs = safari.descendants(matching: kind).allElementsBoundByIndex
                for dialog in dialogs {
                    guard dialog.staticTexts.matching(siteDownload).firstMatch.exists else { continue }
                    let allows = dialog.buttons.matching(identifier: "Allow")
                    XCTAssertEqual(allows.count, 1, "Ambiguous site download confirmation")
                    let allow = allows.firstMatch
                    XCTAssertTrue(allow.isEnabled && allow.isHittable, "Site download confirmation unavailable")
                    allow.click()
                    clickedPrompt = true
                    print("FKGOST_DOWNLOAD_PROMPT accepted-site-confirmation")
                    break
                }
                if clickedPrompt { break }
            }
            if !clickedPrompt { Thread.sleep(forTimeInterval: 0.3) }
        }
        if !clickedPrompt {
            XCTAssertFalse(sheet.exists, "Unrecognized sheet after download click")
            print("FKGOST_DOWNLOAD_PROMPT no-recognized-site-confirmation")
        }
        print("FKGOST_STAGE download-click")

        safari.typeKey(.escape, modifierFlags: [])
        safari.typeKey("l", modifierFlags: [.command])
        safari.typeText(__PDF_PROBE__)
        safari.typeKey(.return, modifierFlags: [])
        let pdfReady = named(.staticText, "FKGOST PDF OFF READY")
        XCTAssertTrue(pdfReady.waitForExistence(timeout: 20), "Safari PDF-off probe did not start")
        // The secondary input is a same-origin QA fixture, not the product picker.
        // It captures a real PDF selected in NSOpenPanel. The QA script independently
        // verifies both change and drop on the unmodified product pages.
        let pdfInput = named(.button, "Open synthetic PDF probe")
        XCTAssertTrue(pdfInput.waitForExistence(timeout: 10), "No native PDF fixture picker")
        pdfInput.click()
        XCTAssertTrue(sheet.waitForExistence(timeout: 10), "No native PDF open panel")
        safari.typeKey("g", modifierFlags: [.command, .shift])
        Thread.sleep(forTimeInterval: 0.8)
        safari.typeText(__PDF_FIXTURE__)
        Thread.sleep(forTimeInterval: 0.9)
        safari.typeKey(.return, modifierFlags: [])
        Thread.sleep(forTimeInterval: 1.3)
        if sheet.exists {
            let open = sheet.buttons.matching(NSPredicate(
                format: "title IN {'Choose', 'Open', 'Upload'} OR label IN {'Choose', 'Open', 'Upload'}"
            )).firstMatch
            XCTAssertTrue(open.waitForExistence(timeout: 5) && open.isEnabled, "Synthetic PDF not selectable")
            open.click()
        }
        let pdfResult = named(.staticText, "FKGOST PDF OFF VERIFIED")
        XCTAssertTrue(pdfResult.waitForExistence(timeout: 65), "No explicit Safari change/drop refusal: " +
            safari.staticTexts.allElementsBoundByIndex.map { $0.label }.filter { $0.hasPrefix("FKGOST PDF OFF") }.joined(separator: "; "))
        print("FKGOST_STAGE pdf-off-verified")
    }
}
'''


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def create_project(base, source, pdf, pdf_probe):
    """Build a throwaway macOS test host and one XCUITest with a shared scheme."""
    require(all(re.fullmatch(r"/[a-zA-Z0-9._/-]+", str(p)) for p in (source, pdf)), "Unsafe fixture path")
    require(re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/qa-pdf-off\.html", pdf_probe), "Unexpected QA probe URL")
    path = base / "Picker.xcodeproj"
    scheme = path / "xcshareddata/xcschemes"
    scheme.mkdir(parents=True)
    (base / "PickerTests.swift").write_text(
        UI_TEST.replace("__FIXTURE__", json.dumps(str(source)))
               .replace("__PDF_FIXTURE__", json.dumps(str(pdf)))
               .replace("__PDF_PROBE__", json.dumps(pdf_probe)))
    (base / "main.swift").write_text("import AppKit\nNSApplication.shared.run()\n")
    objects = {}

    def ref(key):
        return hashlib.sha256(key.encode()).hexdigest()[:24].upper()

    def obj(key, isa, **props):
        require(ref(key) not in objects, "Duplicate project ID")
        objects[ref(key)] = dict(isa=isa, **props)
        return ref(key)

    def config(key, **settings):
        item = obj(key + ":debug", "XCBuildConfiguration", name="Debug", buildSettings=settings)
        return obj(key + ":configs", "XCConfigurationList", buildConfigurations=[item],
                   defaultConfigurationIsVisible=0, defaultConfigurationName="Debug")

    files, products, targets = [], [], []
    for name, file, product, file_type, kind in [
            ("Host", "main.swift", "Host.app", "wrapper.application", "application"),
            ("PickerTests", "PickerTests.swift", "PickerTests.xctest", "wrapper.cfbundle", "bundle.ui-testing")]:
        swift = obj(file, "PBXFileReference", lastKnownFileType="sourcecode.swift", path=file, sourceTree="<group>")
        files.append(swift)
        product_id = obj(product, "PBXFileReference", explicitFileType=file_type,
                         includeInIndex=0, path=product, sourceTree="BUILT_PRODUCTS_DIR")
        products.append(product_id)
        code = obj(name + ":file", "PBXBuildFile", fileRef=swift)
        phases = [obj(name + ":sources", "PBXSourcesBuildPhase", buildActionMask=2147483647,
                      files=[code], runOnlyForDeploymentPostprocessing=0),
                  obj(name + ":frameworks", "PBXFrameworksBuildPhase", buildActionMask=2147483647,
                      files=[], runOnlyForDeploymentPostprocessing=0)]
        dependencies = []
        settings = dict(PRODUCT_BUNDLE_IDENTIFIER="org.fkgost.qa." + name, PRODUCT_NAME="$(TARGET_NAME)",
                        GENERATE_INFOPLIST_FILE="YES", CODE_SIGN_IDENTITY="-", SWIFT_VERSION="5.0")
        if name == "PickerTests":
            proxy = obj("proxy", "PBXContainerItemProxy", containerPortal=ref("project"), proxyType=1,
                        remoteGlobalIDString=ref("Host"), remoteInfo="Host")
            dependencies.append(obj("dependency", "PBXTargetDependency", target=ref("Host"), targetProxy=proxy))
            settings["TEST_TARGET_NAME"] = "Host"
        targets.append(obj(name, "PBXNativeTarget", buildConfigurationList=config(name, **settings),
                           buildPhases=phases, buildRules=[], dependencies=dependencies, name=name,
                           productName=name, productReference=product_id, productType="com.apple.product-type." + kind))
    group = obj("products", "PBXGroup", children=products, name="Products", sourceTree="<group>")
    top = obj("root", "PBXGroup", children=files + [group], sourceTree="<group>")
    project = obj("project", "PBXProject", attributes={"TargetAttributes": {ref("PickerTests"): {
        "TestTargetID": ref("Host")}}}, buildConfigurationList=config(
            "project", SDKROOT="macosx", MACOSX_DEPLOYMENT_TARGET="13.0", ONLY_ACTIVE_ARCH="YES",
            CLANG_ENABLE_MODULES="YES", SWIFT_OPTIMIZATION_LEVEL="-Onone"),
        compatibilityVersion="Xcode 14.0", developmentRegion="en", hasScannedForEncodings=0,
        knownRegions=["en", "Base"], mainGroup=top, productRefGroup=group, projectDirPath="",
        projectRoot="", targets=targets)

    def render(value):
        if isinstance(value, dict):
            return "{\n" + "".join(f"{key} = {render(part)};\n" for key, part in value.items()) + "}"
        if isinstance(value, list):
            return "(" + ", ".join(map(render, value)) + ")"
        return json.dumps(value)

    pbx = dict(archiveVersion=1, classes={}, objectVersion=56, objects=objects, rootObject=project)
    (path / "project.pbxproj").write_text("// !$*UTF8*$!\n" + render(pbx) + "\n")

    def build_ref(name, product):
        return (f'<BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="{ref(name)}" '
                f'BuildableName="{product}" BlueprintName="{name}" ReferencedContainer="container:Picker.xcodeproj"/>')

    host = build_ref("Host", "Host.app")
    test = build_ref("PickerTests", "PickerTests.xctest")
    (scheme / "Picker.xcscheme").write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<Scheme LastUpgradeVersion="1640" version="1.7">
  <BuildAction parallelizeBuildables="NO" buildImplicitDependencies="YES">
    <BuildActionEntries>
      <BuildActionEntry buildForTesting="YES" buildForRunning="YES" buildForProfiling="NO" buildForArchiving="NO" buildForAnalyzing="NO">{host}</BuildActionEntry>
      <BuildActionEntry buildForTesting="YES" buildForRunning="NO" buildForProfiling="NO" buildForArchiving="NO" buildForAnalyzing="NO">{test}</BuildActionEntry>
    </BuildActionEntries>
  </BuildAction>
  <TestAction buildConfiguration="Debug" selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier="Xcode.DebuggerFoundation.Launcher.LLDB" shouldUseLaunchSchemeArgsEnv="NO">
    <Testables><TestableReference skipped="NO" parallelizable="NO">{test}</TestableReference></Testables>
  </TestAction>
</Scheme>
''')
    return path


def shell(*args):
    return subprocess.check_output(args, text=True, timeout=30).strip()


def serve(manifest, pdf):
    """Serve immutable dist bytes plus an isolated QA page, never the temporary fixture."""
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    filename = escape(pdf.name, quote=True)
    qa = f"""<!doctype html><meta charset="utf-8"><title>Safari PDF-off check</title>
      <p id="result" aria-live="polite">FKGOST PDF OFF WAITING</p>
      <input id="fixture" type="file" accept=".pdf,application/pdf" disabled
             data-filename="{filename}" data-sha="{sha}">
      <button id="open-fixture" type="button" disabled>Open synthetic PDF probe</button>
      <script type="module" src="/qa-pdf-off.mjs"></script>""".encode()
    assets = {}
    for rel, expected in manifest["files"].items():
        path = ROOT / "dist" / rel
        require(not path.is_symlink() and (ROOT / "dist") in path.resolve().parents, "Untrusted asset")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == expected, "Unexpected asset")
        assets["/gost/" + rel] = data
    assets["/qa-pdf-off.html"] = qa
    assets["/qa-pdf-off.mjs"] = (ROOT / "scripts" / "safari_pdf_off_probe.mjs").read_bytes()
    accesses = set()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            path = self.path.partition("?")[0]
            if path == "/gost/":
                path += "index.html"
            if path not in assets:
                self.send_error(404)
                return
            ua = self.headers.get("User-Agent", "")
            if "Macintosh" in ua and "Version/" in ua and "Safari/" in ua and "Chrome/" not in ua:
                accesses.add(path)
            body = assets[path]
            content = {".css": "text/css", ".wasm": "application/wasm", ".js": "text/javascript",
                       ".mjs": "text/javascript", ".html": "text/html; charset=utf-8",
                       ".json": "application/json", ".zip": "application/zip"}.get(
                       Path(path).suffix, "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", content)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, accesses


def verify_download(source, actual):
    """No JS egress or fixture loopback: prove a new local download from Safari."""
    require(actual.is_file() and not actual.is_symlink(), "Physical download missing")
    with zipfile.ZipFile(actual) as z:
        require(z.testzip() is None and "word/document.xml" in z.namelist(), "Invalid download")
    expected = source.with_name("expected.docx")
    subprocess.run([sys.executable, "-m", "scripts.process", str(source), str(expected),
                    "--backend", "estimate", "--blank-title"], check=True, timeout=60, capture_output=True)
    subprocess.run([sys.executable, "-m", "tests.synthetic", "--semantic", str(actual), str(expected)],
                   check=True, timeout=60, capture_output=True)
    result = shell(sys.executable, "-m", "engine_py.fkgost.cli", "validate", str(source), str(actual))
    require(json.loads(result).get("status") == "PASS", "Independent DOCX validator did not pass")
    require(source.read_bytes() != actual.read_bytes(), "Input was copied instead of formatted")


def native_review_commit(env):
    """Derive the checked-out SHA from a trusted same-repository CI event."""
    repository = "fktwelve/gost"
    require(env.get("GITHUB_ACTIONS") == "true" and env.get("FKGOST_RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("GITHUB_REPOSITORY") == repository, "Requires exact ephemeral review branch")
    if env.get("GITHUB_EVENT_NAME") == "push":
        require(env.get("GITHUB_REF") == BRANCH, "Unexpected Safari review branch")
        sha = env.get("GITHUB_SHA")
    elif env.get("GITHUB_EVENT_NAME") == "pull_request":
        event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        head = event["pull_request"]["head"]
        require(event["action"] == "synchronize" and event["number"] == 6
                and head["repo"]["full_name"] == repository
                and event["pull_request"]["base"]["ref"] == "main"
                and env.get("GITHUB_REF") == "refs/pull/6/merge"
                and BRANCH == "refs/heads/review/docx-ba8440d"
                and "refs/heads/" + head["ref"] == BRANCH, "Unexpected Safari review PR")
        sha = head["sha"]
    else:
        raise ValueError("Unexpected Safari review event")
    require(isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{40}", sha)
            and sha == env.get("FKGOST_NATIVE_HEAD_SHA"), "Unexpected Safari review commit")
    return sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    require(platform.system() == "Darwin" and platform.machine() == "x86_64" and
            platform.mac_ver()[0].split(".")[0] == "15", "Requires macOS 15 Intel")
    candidate_sha = native_review_commit(os.environ)
    require(Path.cwd().resolve() == ROOT and shell("git", "rev-parse", "HEAD") == candidate_sha,
            "Unexpected checkout")
    require("DOES NOT REQUIRE" in subprocess.check_output(
            ["/usr/bin/automationmodetool"], stderr=subprocess.STDOUT, text=True, timeout=15),
            "Standard unattended XCTest not configured on this image; stop")
    manifest = json.loads(args.manifest.read_bytes())
    require(manifest["pages_sha256"] == PAGES and manifest["core_sha256"] == CORE,
            "Unexpected candidate hashes")
    from scripts.pages_artifact import inventory, core_hash, assert_docx_only_artifact
    from tests.test_references import report
    import fitz

    def pinned():
        require((inventory(ROOT / "dist") | {"core_sha256": core_hash()}) == manifest,
                "Candidate changed")
        assert_docx_only_artifact(ROOT / "dist")

    pinned()
    downloads = Path.home() / "Downloads"
    downloads.mkdir(exist_ok=True)
    require(not downloads.is_symlink(), "Unexpected Downloads directory")
    args.out.mkdir(exist_ok=False)
    version = shell("/usr/bin/plutil", "-extract", "CFBundleShortVersionString", "raw", "-o", "-",
                    "/Applications/Safari.app/Contents/Info.plist")
    print("System Safari", version, "on", platform.mac_ver()[0], flush=True)
    with tempfile.TemporaryDirectory(prefix="fkgost-qa-", dir="/private/tmp") as tmp:
        base = Path(tmp)
        source = base / ("fkgost" + os.urandom(6).hex() + ".docx")
        source.write_bytes(report())
        original = hashlib.sha256(source.read_bytes()).hexdigest()
        actual = downloads / (source.stem + "_fkgost-full16-next.docx")
        require(not actual.exists() and not actual.is_symlink(), "Stale file")
        def download_names():
            return {p.name for p in downloads.iterdir()}

        existing_downloads = download_names()
        pdf = source.with_name(source.stem + "-pdf-off.pdf")
        with fitz.open() as control:
            control.new_page()
            pdf.write_bytes(control.tobytes(no_new_id=True))
        pdf_sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        server, requests = serve(manifest, pdf)
        try:
            origin = "http://127.0.0.1:" + str(server.server_port)
            project = create_project(base, source, pdf, origin + "/qa-pdf-off.html")
            url = origin + "/gost/#pdf-demo"
            subprocess.run(["/usr/bin/open", "-b", "com.apple.Safari", url], check=True, timeout=20)
            command = ["xcodebuild", "test", "-project", str(project), "-scheme", "Picker",
                       "-destination", "platform=macOS,arch=x86_64", "-derivedDataPath", str(base / "Build"),
                       "-parallel-testing-enabled", "NO", "-only-testing:PickerTests/PickerTests/testRealInput"]
            # The XCUITest runner sandbox does not permit a second process to
            # create a marker file next to the fixture. Use normal XCTest logs,
            # then independently require the physical download and its content.
            ui = subprocess.run(command, cwd=base, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace", timeout=360)
            print(ui.stdout, end="", flush=True)
            stages = [line.strip().removeprefix("FKGOST_STAGE ")
                      for line in ui.stdout.splitlines()
                      if line.strip().startswith("FKGOST_STAGE ")]
            docx_stages = ["launch", "open-panel", "selected", "formatted", "download-click"]
            require(stages[:len(docx_stages)] == docx_stages,
                    "Real DOCX picker stages missing, duplicated or out of order")
            require("/gost/index.html" in requests and
                    any(p.endswith(".wasm") for p in requests) and
                    any(p.startswith("/gost/assets/worker-") for p in requests), "Missing Safari asset proof")
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and not (actual.is_file() and zipfile.is_zipfile(actual)):
                time.sleep(0.5)
            require(hashlib.sha256(source.read_bytes()).hexdigest() == original, "Input changed")
            new_names = download_names() - existing_downloads
            print("FKGOST_DOWNLOAD_DELTA " + json.dumps(dict(
                new_entries=len(new_names),
                new_docx=sum(n.lower().endswith(".docx") for n in new_names),
                new_partial=sum(n.lower().endswith(".download") for n in new_names),
                synthetic_nonce_matches=sum(n.startswith(source.stem) for n in new_names),
                exact=actual.name in new_names,
            )), flush=True)
            require(actual.name in new_names, "Expected physical download not found among new entries")
            verify_download(source, actual)
            pinned()
            pdf_ok = (ui.returncode == 0 and stages == [*docx_stages, "pdf-off-verified"]
                      and {"/qa-pdf-off.html", "/qa-pdf-off.mjs"} <= requests
                      and hashlib.sha256(pdf.read_bytes()).hexdigest() == pdf_sha
                      and not any(name.startswith(pdf.stem) for name in new_names))
            summary = dict(scope="macOS Safari DOCX-only browser evidence, not release approval",
                           status="PASS" if pdf_ok else "HOLD", docx_smoke="PASS",
                           pdf_refusal="PASS" if pdf_ok else "HOLD", word_native="NOT RUN",
                           workflow_run_id=os.environ["GITHUB_RUN_ID"], attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                           candidate_sha=candidate_sha, macOS=platform.mac_ver()[0],
                           safari=version, route="XCUIApplication/NSOpenPanel",
                           pages_sha256=PAGES, core_sha256=CORE, synthetic_input_sha256=original,
                           native_docx_picker=True, physical_download=True, semantic_cpython_parity=True,
                           native_stage_marks=stages,
                           independent_docx_validator=True,
                           pdf_picker_route="native Safari fixture chooser → product change" if pdf_ok else None,
                           pdf_drop_route="Safari DragEvent using the natively selected file" if pdf_ok else None,
                           pdf_controls_off_and_filter_verified=pdf_ok,
                           synthetic_pdf_sha256=pdf_sha,
                           output_sha256=hashlib.sha256(actual.read_bytes()).hexdigest())
            print(json.dumps(summary))
            (args.out / "docx-smoke.json").write_text(json.dumps(summary, indent=2) + "\n")
            require(pdf_ok, "Native DOCX passed; explicit Safari PDF-off proof is incomplete")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
