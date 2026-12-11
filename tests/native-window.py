"""Verify a native Aether UI window renders and accepts basic gameplay input."""

from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
GRASS = (34, 197, 94)


def assert_platform_window_visible(pid):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        matches = []
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.GetWindowRect.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.RECT)
        ]
        user32.GetWindowRect.restype = wintypes.BOOL

        @enum_proc
        def visit(hwnd, _):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != pid or not user32.IsWindowVisible(hwnd):
                return True
            rect = wintypes.RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                on_screen = bool(user32.MonitorFromWindow(hwnd, 0))
                if (width >= 500 and height >= 350 and on_screen and
                        not user32.IsIconic(hwnd)):
                    matches.append((width, height))
            return True

        user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        if not user32.EnumWindows(visit, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        if matches:
            return f"visible Win32 window {matches[0][0]}×{matches[0][1]}"
        return None

    if sys.platform == "darwin":
        helper = ROOT / "tests/macos-window-visible.swift"
        result = subprocess.run(
            ["swift", str(helper), str(pid)], check=False, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"on-screen AppKit window {result.stdout.strip()}"
        return None

    if os.environ.get("DISPLAY") and shutil.which("xdotool"):
        result = subprocess.run(
            ["xdotool", "search", "--onlyvisible", "--pid", str(pid)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=5, check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"mapped X11 window {result.stdout.strip().splitlines()[0]}"
    return "OS window mapping not queried"


def run(executable):
    with TemporaryDirectory(prefix="voxel-native-window-") as temporary:
        directory = Path(temporary)
        state = directory / "state"
        state.mkdir()
        world = directory / "world.json"
        world.write_text(json.dumps({
            "version": 2,
            "animationLevel": "none",
            "pieces": [{
                "id": "native-grass",
                "style": "voxel-block-grass",
                "x": 0,
                "y": 0,
                "z": 0,
                "bottom": 0,
                "size": 1,
            }],
        }))
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = reserved.getsockname()[1]

        opener = build_opener(ProxyHandler({}))

        def request(path, method="GET", **query):
            url = f"http://127.0.0.1:{port}{path}"
            if query:
                url += "?" + urlencode(query)
            with opener.open(Request(url, method=method), timeout=5) as response:
                data = response.read()
            if path == "/screenshot":
                return data
            return json.loads(data)

        env = dict(
            os.environ,
            VOXEL_WORLD=str(world),
            VOXEL_SETTINGS=str(directory / "settings.json"),
            XDG_STATE_HOME=str(state),
            AETHER_UI_TEST_PORT=str(port),
            VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "1"),
        )
        for key in ("AETHER_UI_HEADLESS", "VOXEL_IMPORT"):
            env.pop(key, None)
        log = directory / "voxel.log"
        app = None
        try:
            with log.open("w") as output:
                app = subprocess.Popen([str(executable)], cwd=ROOT, env=env,
                                       stdout=output, stderr=output)
                deadline = time.monotonic() + 25
                widgets = []
                scene = None
                while time.monotonic() < deadline:
                    try:
                        widgets = request("/widgets")
                        scenes = [item for item in widgets
                                  if item.get("a11y_name") == "Isometric voxel world"]
                        if scenes and scenes[0]["w"] > 400 and scenes[0]["h"] > 250:
                            scene = scenes[0]
                            break
                    except (URLError, ValueError):
                        pass
                    if app.poll() is not None:
                        raise RuntimeError(f"Voxel exited before presenting its scene:\n{log.read_text()}")
                    time.sleep(0.1)
                if scene is None:
                    names = [(item.get("type"), item.get("text"), item.get("a11y_name"),
                              item.get("w"), item.get("h")) for item in widgets]
                    raise TimeoutError(
                        f"Voxel did not lay out a native window; widgets={names}:\n{log.read_text()}"
                    )
                visibility_deadline = time.monotonic() + 5
                visible_window = None
                while time.monotonic() < visibility_deadline:
                    visible_window = assert_platform_window_visible(app.pid)
                    if visible_window:
                        break
                    if app.poll() is not None:
                        raise RuntimeError(f"Voxel exited before its window was shown:\n{log.read_text()}")
                    time.sleep(0.1)
                assert visible_window, \
                    f"Voxel did not map its OS window before the timeout ({sys.platform})"

                frame = None
                grass_pixels = 0
                capture_path = os.environ.get("VOXEL_VISIBLE_SCREENSHOT")
                render_deadline = time.monotonic() + 8
                while time.monotonic() < render_deadline:
                    try:
                        captured = Image.open(BytesIO(request("/screenshot")))
                        frame = captured.convert("RGB")
                    except (OSError, URLError):
                        frame = None
                    if frame is not None:
                        if capture_path:
                            frame.save(capture_path)
                        grass_pixels = sum(1 for pixel in frame.getdata() if pixel == GRASS)
                        if frame.width >= scene["w"] and frame.height >= scene["h"] and grass_pixels >= 100:
                            break
                    if app.poll() is not None:
                        raise RuntimeError(f"Voxel exited before its window rendered:\n{log.read_text()}")
                    time.sleep(0.1)
                if frame is None or grass_pixels < 100:
                    raise AssertionError(
                        f"native window did not paint the saved grass world ({grass_pixels} pixels)"
                    )
                assert frame.width >= scene["w"] and frame.height >= scene["h"], \
                    (frame.size, scene)

                def drive(path, **query):
                    return request(path, "POST", **query)

                drive(f"/canvas/{scene['canvas']}/click", x=scene["w"] / 2,
                      y=scene["h"] * 0.53 - 11)
                raise_button, = [item for item in widgets
                                 if item.get("type") == "button" and item.get("text") == "Raise"]
                drive(f"/widget/{raise_button['id']}/click")
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    saved = json.loads(world.read_text())
                    if saved["pieces"][0]["y"] == 1:
                        break
                    if app.poll() is not None:
                        raise RuntimeError(f"Voxel exited during native scene editing:\n{log.read_text()}")
                    time.sleep(0.05)
                else:
                    raise AssertionError(f"native canvas click and Raise did not edit the world: {saved}")

                preview, = [item for item in widgets
                            if item.get("type") == "canvas" and
                            item.get("a11y_name", "").startswith("Catalog preview")]
                drive(f"/widget/{preview['id']}/focus")
                assert drive("/window/key", combo="Right").get("fired")
                time.sleep(0.25)
                assert drive("/window/key", combo="Return").get("fired")
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    saved = json.loads(world.read_text())
                    if len(saved["pieces"]) == 2:
                        break
                    if app.poll() is not None:
                        raise RuntimeError(f"Voxel exited during native preview placement:\n{log.read_text()}")
                    time.sleep(0.05)
                else:
                    raise AssertionError(f"native preview Right and Return did not place an item: {saved}")
                assert {piece["style"] for piece in saved["pieces"]} == {
                    "voxel-block-grass", "voxel-block-stone"
                }, saved
                print(
                    "Native Aether UI window rendered the saved world "
                    f"({frame.width}×{frame.height}, {grass_pixels} grass pixels) "
                    f"through {visible_window}; it passed canvas selection, Raise, "
                    "and preview placement."
                )
        except Exception:
            if log.exists():
                print(log.read_text(), end="", flush=True)
            raise
        finally:
            if app is not None:
                app.terminate()
                try:
                    app.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()


if __name__ == "__main__":
    default = "build/voxel-test.exe" if os.name == "nt" else "build/voxel-test"
    executable = Path(os.environ.get("VOXEL_TEST_EXE", default))
    if not executable.is_absolute():
        executable = ROOT / executable
    run(executable.resolve())
