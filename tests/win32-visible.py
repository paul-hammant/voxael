"""Drive the mapped Win32 window under Wine; verify rendering, hover and gameplay."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image


def run(executable):
    with TemporaryDirectory(prefix="voxel-win32-visible-") as temporary:
        directory = Path(temporary)
        prefix = directory / "wine-prefix"
        runtime = directory / "runtime"
        runtime.mkdir(mode=0o700)
        env = dict(os.environ, WINEPREFIX=str(prefix), XDG_RUNTIME_DIR=str(runtime),
                   WINEDEBUG="-all")
        world = directory / "world.json"
        world.write_text(json.dumps({"version": 2, "animationLevel": "none", "pieces": [
            {"id": "hover-grass", "style": "voxel-block-grass", "x": 0,
             "y": 0, "z": 0, "bottom": 0, "size": 1},
            {"id": "hover-stone", "style": "voxel-block-stone", "x": 1,
             "y": 0, "z": 0, "bottom": 0, "size": 1},
        ]}))
        win_world = subprocess.check_output(
            ["winepath", "-w", str(world)], text=True, timeout=15, env=env
        ).strip()
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = reserved.getsockname()[1]

        opener = build_opener(ProxyHandler({}))

        def request(path, method="GET", **query):
            url = f"http://127.0.0.1:{port}{path}"
            if query:
                url += "?" + urlencode(query)
            with opener.open(Request(url, method=method), timeout=5) as response:
                if path == "/screenshot":
                    return response.read()
                return json.load(response)

        env.update(VOXEL_WORLD=win_world, AETHER_UI_TEST_PORT=str(port),
                   VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"))
        env.pop("AETHER_UI_HEADLESS", None)
        env.pop("VOXEL_IMPORT", None)
        log = directory / "voxel.log"
        process = None
        try:
            with log.open("w") as output:
                process = subprocess.Popen(["wine", str(executable)], env=env,
                                           stdout=output, stderr=output)
                deadline = time.monotonic() + 25
                widgets = []
                last_request_error = None
                while time.monotonic() < deadline:
                    try:
                        widgets = request("/widgets")
                        last_request_error = None
                        scenes = [item for item in widgets if
                                  item.get("a11y_name") == "Isometric voxel world"]
                        if scenes and scenes[0]["w"] > 400 and scenes[0]["h"] > 250:
                            break
                    except (URLError, ValueError) as error:
                        last_request_error = repr(error)
                    if process.poll() is not None:
                        raise RuntimeError("Win32 Voxel exited before laying out its window")
                    time.sleep(0.1)
                else:
                    raise TimeoutError(
                        "Win32 Voxel did not lay out its mapped scene; "
                        f"last widgets response={widgets!r}; "
                        f"last loopback error={last_request_error!r}"
                    )

                visible_windows = subprocess.check_output(
                    ["xdotool", "search", "--onlyvisible", "--name", "Voxel"],
                    text=True, timeout=5
                ).splitlines()
                assert visible_windows, "Wine did not map a visible Voxel window"

                scene = scenes[0]
                capture_path = os.environ.get("VOXEL_VISIBLE_SCREENSHOT")
                screenshot = directory / "window.png"
                frame = None
                grass_pixels = 0
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    for window in visible_windows:
                        capture = subprocess.run(
                            ["import", "-window", window, str(screenshot)],
                            capture_output=True, text=True, timeout=10,
                        )
                        if capture.returncode != 0:
                            continue
                        with Image.open(screenshot) as image:
                            frame = image.convert("RGB")
                        grass_pixels = sum(
                            1 for pixel in frame.getdata() if pixel == (34, 197, 94)
                        )
                        if frame.width >= scene["w"] and frame.height >= scene["h"] \
                                and grass_pixels >= 100:
                            break
                    if frame is not None and grass_pixels >= 100:
                        break
                    time.sleep(0.1)
                assert frame is not None and frame.width >= scene["w"] \
                    and frame.height >= scene["h"], (None if frame is None else frame.size, scene)
                assert grass_pixels >= 100, \
                    f"mapped Win32 screenshot lacks the Grass block ({grass_pixels} pixels)"
                if capture_path:
                    frame.save(capture_path)
                print(f"Mapped Win32 window rendered its world ({frame.width}×{frame.height}).")

                def drive(path, **query):
                    return request(path, "POST", **query)

                def cursor_in_window(x, y):
                    subprocess.run(
                        ["xdotool", "mousemove", "--sync", "--window", visible_windows[0],
                         str(round(x)), str(round(y))],
                        check=True, timeout=5,
                    )

                def hover_handle_visible(x, y):
                    for dy in (0, -2, 2):
                        for dx in (0, -2, 2):
                            pixel = request(
                                f"/canvas/{scene['canvas']}/pixel", x=round(x) + dx,
                                y=round(y) + dy, w=scene["w"], h=scene["h"]
                            )["pixel"]
                            red, green, blue = ((pixel >> shift) & 255
                                                for shift in (16, 8, 0))
                            if red > 180 and ((green > 180 and blue > 150) or
                                              (red > green * 1.4 and blue > green * 1.2)):
                                return True
                    return False

                cx, cy = scene["w"] / 2, scene["h"] * 0.53
                # AetherUiDriver delivers the canvas move callback directly;
                # move the real X11 cursor to the same point so Win32's
                # fallback poll sees it inside the canvas. Then leave without
                # another canvas event, which is the callback gap being
                # covered here.
                island_x, island_y = cx + 50, cy - 30
                drive(f"/canvas/{scene['canvas']}/move", x=island_x, y=island_y)
                cursor_in_window(scene["x"] + island_x, scene["y"] + island_y)
                island_control = (cx + 100, cy - 78)
                deadline = time.monotonic() + 1.0
                while not hover_handle_visible(*island_control):
                    assert time.monotonic() < deadline, \
                        "mapped Win32 hover did not show its island handle"
                    time.sleep(0.02)

                hover_x, hover_y = cx - 22, cy - 22
                raise_x, raise_y = cx - 74, cy - 52
                drive(f"/canvas/{scene['canvas']}/move", x=hover_x, y=hover_y)
                cursor_in_window(scene["x"] + hover_x, scene["y"] + hover_y)
                deadline = time.monotonic() + 1.0
                while not hover_handle_visible(raise_x, raise_y):
                    if time.monotonic() >= deadline:
                        raise AssertionError(
                            "mapped Win32 hover did not show its Raise handle: "
                            f"scene={scene!r}, hover=({hover_x}, {hover_y})"
                        )
                    time.sleep(0.02)
                cursor_in_window(scene["x"] + scene["w"] + 40, scene["y"] + 30)
                deadline = time.monotonic() + 2.0
                while hover_handle_visible(raise_x, raise_y) or hover_handle_visible(*island_control):
                    assert time.monotonic() < deadline, \
                        "Win32 hover poll did not clear the handle after the real cursor left"
                    time.sleep(0.03)
                print("Mapped Win32 cursor hover and leave grace period passed.")

                drive(f"/canvas/{scene['canvas']}/click", x=hover_x, y=hover_y)
                raise_button, = [item for item in widgets
                                 if item.get("type") == "button" and item.get("text") == "Raise"]
                drive(f"/widget/{raise_button['id']}/click")
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    saved = json.loads(world.read_text())
                    grass = next(piece for piece in saved["pieces"] if piece["id"] == "hover-grass")
                    if grass["y"] == 1:
                        break
                    if process.poll() is not None:
                        raise RuntimeError("Win32 Voxel exited during mapped scene editing")
                    time.sleep(0.05)
                else:
                    raise AssertionError(f"mapped canvas click and Raise did not edit the world: {saved}")

                preview, = [item for item in widgets
                            if item.get("type") == "canvas" and
                            item.get("a11y_name", "").startswith("Catalog preview")]
                drive(f"/widget/{preview['id']}/focus")
                assert drive("/window/key", combo="Right").get("fired")
                time.sleep(0.25)
                assert drive("/window/key", combo="Return").get("fired")
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    saved = json.loads(world.read_text())
                    if len(saved["pieces"]) == 3:
                        break
                    if process.poll() is not None:
                        raise RuntimeError("Win32 Voxel exited during preview placement")
                    time.sleep(0.05)
                else:
                    raise AssertionError(f"mapped preview navigation did not place Stone: {saved}")
                assert {piece["style"] for piece in saved["pieces"]} == {
                    "voxel-block-grass", "voxel-block-stone"
                }, saved
                print("Mapped Win32 AetherUiDriver click, Raise, preview navigation, and placement passed.")
        except Exception:
            if log.exists():
                print(log.read_text(), end="", flush=True)
            raise
        finally:
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            subprocess.run(["wineserver", "-k"], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", nargs="?", type=Path,
                        default=Path("build/voxel-test.exe"))
    options = parser.parse_args()
    run(options.executable.resolve())
