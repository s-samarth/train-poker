"""End-to-end in-app update on a disposable emulator: install an old build, serve a fake GitHub release,
tap Update, answer Android's own question, and check the new version runs with the saved game intact.

Needs two debug builds made with -PpokerUpdateApi=http://10.0.2.2:9000/latest (docs/DEVELOPMENT.md):
OLD_APK (7.9.0, code 5), NEW_APK (8.0.0, code 6), and optionally BAD_APK: NEW_APK signed with another key.
"""
import hashlib
import http.server
import json
import os
import re
import subprocess
import threading
import time
import xml.etree.ElementTree as ET

PKG = "com.trainpoker.host"
SLOW = float(os.environ.get("SLOW", "1"))  # Raise for an emulator without hardware acceleration.
served = {}


def adb(*args, check=True, timeout=120):
    done = subprocess.run(["adb", *args], capture_output=True, text=True, timeout=timeout * SLOW)
    if check and done.returncode:
        raise RuntimeError(f"adb {args}: {done.stdout}{done.stderr}")
    return done.stdout.strip()


class Fake(http.server.BaseHTTPRequestHandler):
    """The two things the app asks GitHub for: the latest release, then its files."""

    def log_message(self, *args):
        print("  server:", self.path, flush=True)

    def do_GET(self):
        body = served.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")


def publish(apk, tag, damage=False):
    data = open(apk, "rb").read()
    name = f"TrainPoker-{tag}-x86_64.apk"
    base = "http://10.0.2.2:9000/"
    served.clear()
    served["/" + name] = data[:-1] + b"!" if damage else data
    served["/SHA256SUMS"] = f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode()
    assets = [dict(name=n, browser_download_url=base + n, size=len(data)) for n in (name, "SHA256SUMS")]
    served["/latest"] = json.dumps(dict(tag_name=tag, assets=assets)).encode()


def nodes():
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", check=False)
    try:
        return list(ET.fromstring(adb("shell", "cat", "/sdcard/ui.xml")).iter("node"))
    except (ET.ParseError, RuntimeError):
        return []


def find(text, seconds=60):
    """Wait for a node whose text contains `text`; returns (full text, centre)."""
    end = time.monotonic() + seconds * SLOW
    seen = []
    while time.monotonic() < end:
        seen = nodes()
        for n in seen:
            if text.casefold() in n.get("text", "").casefold() and n.get("enabled") == "true":
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
                return n.get("text"), (str((x1 + x2) // 2), str((y1 + y2) // 2))
        time.sleep(1)
    raise AssertionError(f"'{text}' never appeared; screen had {[n.get('text') for n in seen if n.get('text')]}")


def tap(text, seconds=60):
    adb("shell", "input", "tap", *find(text, seconds)[1])


def version():
    return re.search(r"versionName=(\S+)", adb("shell", "dumpsys", "package", PKG))[1]


def launch():
    adb("shell", "am", "force-stop", PKG)
    adb("shell", "am", "start", "-n", PKG + "/.MainActivity")


def main():
    if adb("shell", "getprop", "ro.kernel.qemu") != "1" and "emu" not in adb("get-serialno"):
        raise SystemExit("This test erases the app's data. Run it only on a disposable emulator.")
    server = http.server.ThreadingHTTPServer(("0.0.0.0", 9000), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adb("uninstall", PKG, check=False)
    adb("install", os.environ["OLD_APK"], timeout=180)
    assert version() == "7.9.0"
    adb("shell", "pm", "grant", PKG, "android.permission.POST_NOTIFICATIONS", check=False)
    adb("shell", "appops", "set", PKG, "REQUEST_INSTALL_PACKAGES", "allow")
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard", check=False)
    marker = f"/data/data/{PKG}/files/train_poker_state.json"

    # No release files yet: the app stays quiet.
    served["/latest"] = json.dumps(dict(tag_name="v8.0.0", assets=[])).encode()
    launch()
    find("Host game")
    assert not any("Update to version" in n.get("text", "") for n in nodes())
    print("PASS a release without files does not prompt", flush=True)

    # Host once so there is a saved game.
    tap("Host game")
    text, _ = find("table code", 120)
    code = text.split()[-1]
    adb("shell", "am", "force-stop", PKG)
    saved = adb("shell", "run-as", PKG, "cat", marker)
    assert json.loads(saved)["code"] == code

    publish(os.environ["NEW_APK"], "v8.0.0", damage=True)
    launch()
    find("Version 8.0.0 is ready")
    tap_exact("Update")
    find("Not updated", 120)
    assert version() == "7.9.0"
    print("PASS a damaged download is refused", flush=True)

    if os.environ.get("BAD_APK"):
        publish(os.environ["BAD_APK"], "v8.0.0")
        launch()
        find("Version 8.0.0 is ready")
        tap_exact("Update")
        find("different key", 120)
        assert version() == "7.9.0"
        print("PASS an update signed with another key is refused with an explanation", flush=True)

    publish(os.environ["NEW_APK"], "v8.0.0")
    launch()
    find("Version 8.0.0 is ready")
    tap("Later")
    find("Update to version 8.0.0")
    launch()
    tap("Update to version 8.0.0")
    find("Version 8.0.0 is ready")
    tap_exact("Update")
    # Android's own confirmation. Its button reads Install or Update depending on the version.
    end = time.monotonic() + 180 * SLOW
    while version() != "8.0.0" and time.monotonic() < end:
        for word in ("Install", "Update"):
            for spot in find_exact(word):
                adb("shell", "input", "tap", *spot)
        time.sleep(2)
    assert version() == "8.0.0", version()
    assert json.loads(adb("shell", "run-as", PKG, "cat", marker))["code"] == code
    print("PASS updated in place 7.9.0 -> 8.0.0 with the saved game kept", flush=True)
    launch()
    find("version 8.0.0", 90)
    assert not any("Update to version" in n.get("text", "") for n in nodes())
    tap("Host game")
    assert find("table code", 120)[0].split()[-1] == code
    print("PASS the new version runs, resumes the same table and no longer prompts", flush=True)


def find_exact(word):
    for n in nodes():
        if n.get("text", "").casefold() == word.casefold():
            x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
            yield str((x1 + x2) // 2), str((y1 + y2) // 2)


def tap_exact(word):
    """For buttons whose word also appears inside longer texts."""
    adb("shell", "input", "tap", *next(find_exact(word)))


if __name__ == "__main__":
    main()
