"""Exercise QML's Ctrl-drag island gesture with GTK and AetherUiDriver."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
from tempfile import TemporaryDirectory


def run():
    if not shutil.which("xdotool"):
        raise RuntimeError("install xdotool to test physical modifier input")
    with TemporaryDirectory(prefix="voxel-modifier-") as temporary:
        directory = Path(temporary)
        world = directory / "island.json"
        before = [
            dict(id="ctrl-root", style="voxel-block-grass", x=0, y=0, z=0,
                 bottom=0, size=1),
            dict(id="ctrl-neighbour", style="voxel-block-stone", x=1, y=0, z=0,
                 bottom=0, size=1),
        ]
        world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=before)))
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            port = reserved.getsockname()[1]

        opener = build_opener(ProxyHandler({}))

        def request(path, method="GET", **query):
            url = f"http://127.0.0.1:{port}{path}"
            if query:
                url += "?" + urlencode(query)
            with opener.open(Request(url, method=method), timeout=5) as response:
                return json.load(response)

        env = dict(os.environ, VOXEL_WORLD=str(world), GDK_BACKEND="x11",
                   AETHER_UI_TEST_PORT=str(port), VOXEL_RENDER_SCALE="1")
        for key in ("VOXEL_IMPORT", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
            env.pop(key, None)
        log = directory / "app.log"
        with log.open("w") as output:
            process = subprocess.Popen(["./build/voxel-test"], env=env,
                                       stdout=output, stderr=output)
            held_keys = False
            try:
                deadline = time.monotonic() + 15
                while True:
                    try:
                        widgets = request("/widgets")
                        scene, = [item for item in widgets
                                  if item.get("a11y_name") == "Isometric voxel world"]
                        if scene["w"] > 250 and scene["h"] > 300:
                            break
                    except (OSError, ValueError):
                        pass
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("Voxel scene did not become available")
                    time.sleep(0.1)

                center, = [item for item in widgets
                           if item.get("type") == "button" and item.get("text") == "Center"]
                for modifier in ("ctrl", "alt"):
                    request(f"/widget/{center['id']}/click", "POST")
                    before = json.loads(world.read_text())["pieces"]
                    # Center the two-piece island. Then click its top face and
                    # drag through AetherUiDriver while the real modifier key
                    # remains down in GTK's keyboard seat.
                    x = round(scene["w"] * 0.5)
                    y = round(scene["h"] * 0.53 - 11)
                    subprocess.run(["xdotool", "keydown", modifier], check=True)
                    held_keys = True
                    request(f"/canvas/{scene['canvas']}/click", "POST", x=x, y=y)
                    request(f"/canvas/{scene['canvas']}/move", "POST", x=x + 96, y=y)
                    request(f"/canvas/{scene['canvas']}/release", "POST", x=x + 96, y=y)
                    subprocess.run(["xdotool", "keyup", modifier], check=True)
                    held_keys = False

                    deadline = time.monotonic() + 5
                    while True:
                        after = json.loads(world.read_text())["pieces"]
                        if any(abs(item["x"] - start["x"]) > 0.1 or
                               abs(item["z"] - start["z"]) > 0.1
                               for item, start in zip(after, before)):
                            break
                        if time.monotonic() >= deadline:
                            raise AssertionError(f"{modifier}-drag did not save the moved island")
                        time.sleep(0.05)

                    moved = {item["id"]: item for item in after}
                    starts = {item["id"]: item for item in before}
                    for axis in ("x", "z"):
                        root_delta = moved["ctrl-root"][axis] - starts["ctrl-root"][axis]
                        neighbour_delta = moved["ctrl-neighbour"][axis] - starts["ctrl-neighbour"][axis]
                        assert abs(root_delta) > 0.1 and abs(root_delta - neighbour_delta) < 1e-5, (
                            modifier, axis, root_delta, neighbour_delta, after)
                print("AetherUiDriver confirmed physical Ctrl- and Alt-drag move connected islands.")
            except Exception:
                print(log.read_text())
                raise
            finally:
                if held_keys:
                    subprocess.run(["xdotool", "keyup", "ctrl"], check=False)
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    run()
