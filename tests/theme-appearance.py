"""Check that Voxel's scene foreground follows Aether UI appearance changes."""

import json
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--wine", action="store_true")
options = parser.parse_args()


def run(directory):
    root = Path(__file__).resolve().parents[1]
    world = directory / "clock.json"
    world.write_text(json.dumps(dict(
        version=2, animationLevel="none",
        pieces=[dict(id="clock", style="voxel-clock", x=0, y=0, z=0,
                     bottom=0, size=1)],
    )))
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    opener = build_opener(ProxyHandler({}))

    def request(path, method="GET", **query):
        url = f"http://127.0.0.1:{port}{path}"
        if query:
            url += "?" + urlencode(query)
        with opener.open(Request(url, method=method), timeout=3) as response:
            data = response.read()
            if response.headers.get_content_type() == "text/plain":
                return data.decode("ascii")
            return json.loads(data)

    env = dict(os.environ, VOXEL_WORLD=str(world),
               AETHER_UI_TEST_PORT=str(port), AETHER_UI_HEADLESS="1",
               VOXEL_RENDER_SCALE="2")
    for name in ("VOXEL_IMPORT", "VOXEL_FOREGROUND", "VOXEL_COMMAND_DIR", "GTK_IM_MODULE"):
        env.pop(name, None)
    app = root / ("build/voxel-test.exe" if options.wine or os.name == "nt"
                 else "build/voxel-test")
    command = [str(app)]
    wine_env = None
    if options.wine:
        winepath = shutil.which("winepath")
        if not winepath:
            raise RuntimeError("--wine requires winepath")
        runtime = directory / "runtime"
        runtime.mkdir(mode=0o700)
        wine_env = dict(env, WINEPREFIX=str(directory / "wine-prefix"),
                        XDG_RUNTIME_DIR=str(runtime), WINEDEBUG="-all")
        convert = lambda path: subprocess.check_output(
            [winepath, "-w", str(Path(path).resolve())], text=True,
            env=wine_env, timeout=15
        ).strip()
        wine_env["VOXEL_WORLD"] = convert(world)
        command = ["wine", convert(app)]
    log = directory / "driver.log"
    with log.open("w") as output:
        process = subprocess.Popen(command, env=wine_env or env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    widgets = request("/widgets")
                    scene, = [item for item in widgets
                              if item.get("a11y_name") == "Isometric voxel world"]
                    select, = [item for item in widgets
                               if item.get("type") == "button" and item.get("text") == "Select"]
                    select_icon, = [item for item in widgets
                                    if item.get("type") == "canvas" and
                                    item.get("parent") == select["id"]]
                    if scene["w"] > 400 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Voxel did not lay out the clock appearance scene")
                time.sleep(0.1)

            def scene_pixels():
                return request(f"/canvas/{scene['canvas']}/pixelgrid", w=scene["w"],
                               h=scene["h"], step=1).splitlines()

            def icon_pixels():
                return request(f"/canvas/{select_icon['canvas']}/pixelgrid",
                               w=select_icon["w"], h=select_icon["h"], step=1).splitlines()

            def set_mode(dark):
                result = request("/appearance", "POST", dark=dark)
                assert result["fired"], result
                time.sleep(0.15)
                return scene_pixels(), icon_pixels()

            dark_scene, dark_icon = set_mode(1)
            light_scene, light_icon = set_mode(0)
            scene_changes = sum(a != b for a, b in zip(dark_scene, light_scene))
            icon_changes = sum(a != b for a, b in zip(dark_icon, light_icon))
            assert scene_changes > 8, (scene_changes, dark_scene, light_scene)
            assert icon_changes > 3, (icon_changes, dark_icon, light_icon)
            print("AetherUiDriver confirmed the clock scene and toolbar symbol follow light/dark changes.")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if options.wine:
                subprocess.run(["wineserver", "-k"], env=wine_env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10, check=False)


with TemporaryDirectory(prefix="voxel-theme-") as temporary:
    run(Path(temporary))
