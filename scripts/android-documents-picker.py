"""Drive the stock Android DocumentsUI picker on a disposable Android emulator."""
from __future__ import annotations
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PKG = {"com.google.android.documentsui", "com.android.documentsui"}

def adb(*args):
    return subprocess.check_output(["adb", *args], text=True, timeout=15)

def snapshot():
    # UIAutomator can return exit code 0 on "null root node" during cold boot.
    # Never reuse a previous dump: a stale button could now be a different control.
    target = f"/data/local/tmp/fkgost-ui-{time.monotonic_ns()}.xml"
    adb("shell", "uiautomator", "dump", target)
    return ET.fromstring(adb("shell", "cat", target))

def tap(node):
    x, y, a, b = map(int, re.findall(r"\d+", node["bounds"]))
    if a <= x or b <= y:
        raise ValueError("Non-visible selectable document")
    adb("shell", "input", "tap", str((x+a)//2), str((y+b)//2))

def run(name):
    if not re.fullmatch(r"[a-z0-9._-]+\.docx", name):
        raise ValueError("Invalid synthetic fixture name")
    limit = time.monotonic() + 40
    opened_menu = opened_downloads = False
    while time.monotonic() < limit:
        try:
            tree = snapshot()
        except (ET.ParseError, subprocess.SubprocessError):
            continue
        nodes = [n.attrib for n in tree.iter("node") if n.get("package") in PKG]
        if not nodes:
            time.sleep(.4)
            continue
        for n in nodes:
            if n.get("text") == name or n.get("content-desc") == name:
                tap(n); return
        downloads = next((n for n in nodes if n.get("text") == "Downloads"), None)
        if downloads and not opened_downloads:
            tap(downloads); opened_downloads = True; continue
        drawer = next((n for n in nodes if n.get("content-desc") in {"Show roots", "Open navigation drawer"}), None)
        if drawer and not opened_menu:
            tap(drawer); opened_menu = True; continue
        time.sleep(.4)
    raise RuntimeError("The Android DocumentsUI picker did not expose the synthetic input")

def chrome_first_run():
    """Dismiss account/notification promos on a fresh CI emulator, nothing else."""
    allowed = {"use without an account", "continue without an account", "no thanks", "not now", "skip"}
    deadline = time.monotonic() + 70
    tapped = set()
    seen = None
    while time.monotonic() < deadline:
        try:
            tree = snapshot()
        except (ET.ParseError, subprocess.SubprocessError):
            time.sleep(1)
            continue
        nodes = [n.attrib for n in tree.iter("node") if n.get("package") == "com.android.chrome"]
        # Print only Chrome resource ids on this clean emulator (never arbitrary page text).
        current = sorted({n.get("resource-id", "").split("/")[-1] for n in nodes
                          if n.get("resource-id")})[:30]
        if current != seen:
            print("Chrome startup controls:", current, file=sys.stderr, flush=True)
            seen = current
        if any(n.get("resource-id", "").endswith("/url_bar") for n in nodes):
            return
        buttons = [n for n in nodes if n.get("enabled") == "true"
                   and n.get("text", "").strip().casefold() in allowed]
        if len(buttons) == 1:
            label = buttons[0]["text"].strip().casefold()
            if label not in tapped:
                print("Optional Chrome prompt:", label, file=sys.stderr, flush=True)
                tap(buttons[0])
                tapped.add(label)
        time.sleep(1)


def chrome_download(name):
    if not re.fullmatch(r"fkgost-android-qa[\w.-]*\.docx", name):
        raise ValueError("Not a synthetic DOCX")
    deadline = time.monotonic() + 22
    while time.monotonic() < deadline:
        if name in adb("shell", "ls", "-1", "/sdcard/Download").splitlines():
            return
        try:
            tree = snapshot()
        except (ET.ParseError, subprocess.SubprocessError):
            time.sleep(.5)
            continue
        nodes = [n.attrib for n in tree.iter("node")]
        chrome = [n for n in nodes if n.get("package") == "com.android.chrome"]
        labels = {n.get(k, "").strip() for n in chrome for k in ("text", "content-desc")}
        ids = sorted({n.get("resource-id", "").split("/")[-1] for n in nodes if n.get("resource-id")})
        print("Download controls:", ids[:60], "exact name:", name in labels, flush=True)
        if any(re.search(r"dangerous|unsafe|insecure|anyway|harmful|blocked|securely|malicious|overwrite|replace", label, re.I) for label in labels):
            raise RuntimeError("Chrome warning or duplicate file: not accepting")
        buttons = [n for n in chrome if n.get("text", "").strip().casefold() == "download"
                   and n.get("enabled") == "true" and n.get("clickable") == "true"
                   and n.get("resource-id", "").endswith(("/positive_button", "/button1"))]
        if len(buttons) == 1 and name in labels:
            print("Confirming only the named synthetic DOCX in Chrome's save dialog", flush=True)
            tap(buttons[0])
            return
        time.sleep(1)


if __name__ == "__main__":
    if sys.argv[1] == "--chrome-first-run":
        chrome_first_run()
    elif sys.argv[1] == "--download":
        chrome_download(sys.argv[2])
    else:
        run(sys.argv[1])
