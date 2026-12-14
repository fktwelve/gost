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
    adb("shell", "uiautomator", "dump", "/data/local/tmp/fkgost-ui.xml")
    return ET.fromstring(adb("shell", "cat", "/data/local/tmp/fkgost-ui.xml"))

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
    for _ in range(5):
        try:
            tree = snapshot()
        except (ET.ParseError, subprocess.SubprocessError):
            return
        buttons = [n.attrib for n in tree.iter("node") if n.get("package") == "com.android.chrome"
                   and n.get("enabled") == "true"
                   and n.get("text", "").strip().casefold() in allowed]
        if len(buttons) != 1:
            return
        tap(buttons[0])
        time.sleep(1)


if __name__ == "__main__":
    if sys.argv[1] == "--chrome-first-run":
        chrome_first_run()
    else:
        run(sys.argv[1])
