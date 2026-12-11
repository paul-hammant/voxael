"""Drive the mapped Win32 window under Wine and verify its rendered world."""

import argparse
import io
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
            {"id": "visible-grass", "style": "voxel-block-grass", "x": 0,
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
                frame = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
                capture_path = os.environ.get("VOXEL_VISIBLE_SCREENSHOT")
                if capture_path:
                    frame.save(capture_path)
                assert frame.width >= scene["w"] and frame.height >= scene["h"], \
                    (frame.size, scene)
                assert (34, 197, 94) in set(frame.getdata()), \
                    "mapped Win32 screenshot lacks the Grass block"
                print(f"Mapped Win32 window rendered its world ({frame.width}×{frame.height}).")

                def drive(path, **query):
                    return request(path, "POST", **query)

                drive(f"/canvas/{scene['canvas']}/click", x=scene["w"] / 2,
                      y=scene["h"] * 0.53 - 11)
                raise_button, = [item for item in widgets
                                 if item.get("type") == "button" and item.get("text") == "Raise"]
                drive(f"/widget/{raise_button['id']}/click")
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    saved = json.loads(world.read_text())
                    if saved["pieces"][0]["y"] == 1:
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
                    if len(saved["pieces"]) == 2:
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
