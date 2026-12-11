"""Exercise native Win32 Open and Save dialogs under Wine/X11."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def run(app):
    missing = [name for name in ("wine", "wineserver", "xdotool") if not shutil.which(name)]
    if missing:
        raise SystemExit("tests/win32-dialogs.py requires " + ", ".join(missing))

    with TemporaryDirectory(prefix="voxel-win32-dialogs-") as temporary:
        directory = Path(temporary)
        source = directory / "world.json"
        destination = directory / "saved.json"
        legacy = directory / "legacy.json"
        imported = directory / "imported.json"
        source.write_text(json.dumps({
            "version": 3,
            "animationLevel": "none",
            "activeScreen": "Default",
            "screens": ["Default"],
            "pieces": [{
                "style": "voxel-block-stone", "id": "stone", "screen": "Default",
                "bottom": 0, "x": 0, "y": 0, "z": 0, "rotation": 0,
                "size": 1, "locked": False,
            }],
        }))
        legacy_data = {
            "animationLevel": "none",
            "widgets": [
                {"id": "legacy-grass", "style": "voxel-block-grass",
                 "screen": "Internal", "x": 119.4, "y": 210, "scale": 3.6},
                {"id": "legacy-clock", "style": "voxel-clock",
                 "screen": "External", "x": 419.25, "y": 10, "scale": 1.0},
            ],
        }
        legacy_bytes = json.dumps(legacy_data, separators=(",", ":")).encode()
        legacy.write_bytes(legacy_bytes)
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = reserved.getsockname()[1]

        env = dict(os.environ, VOXEL_WORLD=str(source),
                   VOXEL_SETTINGS=str(directory / "settings.json"),
                   AETHER_UI_TEST_PORT=str(port), VOXEL_RENDER_SCALE="1",
                   VOXEL_IMPORT_UI_SCALE="1.25", WINEDEBUG="-all")
        env.pop("AETHER_UI_HEADLESS", None)
        env.pop("VOXEL_IMPORT", None)
        process = subprocess.Popen(["wine", str(app.resolve())], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"

        def request(path, method="GET"):
            with urlopen(Request(base + path, data=b"" if method == "POST" else None,
                                 method=method), timeout=35 if method == "POST" else 3) as response:
                return json.load(response)

        def click_dialog_button(label, dialogs):
            widgets = request("/widgets")
            button, = [w for w in widgets if w.get("type") == "button" and
                       w.get("text") == label]
            result = []

            def click():
                try:
                    request(f"/widget/{button['id']}/click", "POST")
                except Exception as error:  # surfaced below after the modal closes
                    result.append(error)

            worker = threading.Thread(target=click, daemon=True)
            worker.start()
            for title, filename in dialogs:
                pattern = f"^{title}$"
                deadline = time.monotonic() + 12
                window = None
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError(f"Win32 app exited before showing {title}")
                    found = subprocess.run(["xdotool", "search", "--onlyvisible", "--name",
                                            pattern], capture_output=True, text=True, check=False)
                    if found.returncode == 0 and found.stdout.strip():
                        window = found.stdout.splitlines()[0]
                        break
                    time.sleep(0.1)
                if window is None:
                    raise TimeoutError(f"Win32 native dialog did not appear: {title}")
                subprocess.run(["xdotool", "windowfocus", "--sync", window], check=True)
                subprocess.run(["xdotool", "type", "--clearmodifiers", filename], check=True)
                subprocess.run(["xdotool", "key", "Return"], check=True)
            worker.join(timeout=35)
            if worker.is_alive():
                raise TimeoutError(f"AetherUiDriver click stayed blocked after {title} closed")
            if result:
                raise result[0]

        try:
            deadline = time.monotonic() + 20
            while True:
                if process.poll() is not None:
                    raise RuntimeError("Win32 app exited before AetherUiDriver became ready")
                try:
                    widgets = request("/widgets")
                    if any(w.get("text") == "Open world…" for w in widgets):
                        break
                except (URLError, ValueError):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)

            click_dialog_button("Open world…", [
                ("Open a Voxel world", "world.json"),
            ])
            click_dialog_button("Save As…", [
                ("Save Voxel world as", "saved.json"),
            ])
            if not destination.is_file():
                raise AssertionError(f"Win32 Save As did not create {destination}")
            saved = json.loads(destination.read_text())
            if saved.get("version") != 3 or saved.get("pieces", [{}])[0].get("style") != \
                    "voxel-block-stone":
                raise AssertionError(f"Win32 Open/Save As changed the world: {saved}")
            click_dialog_button("Open world…", [
                ("Open a Voxel world", "legacy.json"),
                ("Save imported world as", "imported.json"),
            ])
            if legacy.read_bytes() != legacy_bytes:
                raise AssertionError("Win32 import changed the original Quickshell save")
            converted = json.loads(imported.read_text())
            if converted.get("version") != 3 or converted.get("sourceUiScale") != 1.25 or \
                    converted.get("animationLevel") != "none" or \
                    converted.get("screens") != ["Internal", "External"] or \
                    [(piece["id"], piece["style"], piece["screen"])
                     for piece in converted.get("pieces", [])] != [
                        ("legacy-grass", "voxel-block-grass", "Internal"),
                        ("legacy-clock", "voxel-clock", "External"),
                    ]:
                raise AssertionError(f"Win32 legacy import differs from the source world: {converted}")
            print("Win32 Open, Save As, and legacy import dialogs round-tripped worlds under Wine.")
        finally:
            if process.poll() is None:
                windows = subprocess.run(["xdotool", "search", "--onlyvisible", "--name",
                                          "^Voxel$"], capture_output=True, text=True,
                                         check=False)
                if windows.returncode == 0 and windows.stdout.strip():
                    subprocess.run(["xdotool", "windowclose", windows.stdout.splitlines()[0]],
                                   check=False)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            subprocess.run(["wineserver", "-k"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 tests/win32-dialogs.py build/voxel-test.exe")
    run(Path(sys.argv[1]))
