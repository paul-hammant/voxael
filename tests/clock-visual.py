"""Check the native clock mesh through an AetherUIDriver rendered frame."""

import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image


def check_source_glyphs():
    root = Path(__file__).resolve().parents[1]
    qml = (root / "VoxelClock.qml").read_text()
    font = qml.split("readonly property var fontDefs: ({", 1)[1].split("\n    })", 1)[0]
    source = {
        key: "".join(re.findall(r"[01]", rows))
        for key, rows in re.findall(r'"(.)": \[([^]]+)\]', font)
    }
    native_text = (root / "lib/diorama/module.ae").read_text()
    digits_text = re.search(r"digits = \[([^]]+)\]", native_text).group(1)
    letters_text = re.search(r"letters = \[([^]]+)\]", native_text).group(1)
    digits = [f"{int(value, 8):015b}" for value in re.findall(r"0o([0-7]+)", digits_text)]
    letters = [f"{int(value, 8):015b}" for value in re.findall(r"0o([0-7]+)", letters_text)]
    native = {str(index): mask for index, mask in enumerate(digits)}
    native.update({chr(65 + index): mask for index, mask in enumerate(letters)})
    native[" "] = "0" * 15
    assert set(source) == set(native), (set(source) ^ set(native))
    mismatches = {key: (source[key], native[key]) for key in source
                  if source[key] != native[key]}
    assert not mismatches, mismatches


def run(directory):
    world = directory / "clock.json"
    world.write_text(json.dumps(dict(
        version=2,
        animationLevel="none",
        pieces=[dict(style="voxel-clock", x=0, y=0, z=0, bottom=0, size=1)],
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
        return data if path == "/screenshot" else json.loads(data)

    env = dict(os.environ, VOXEL_WORLD=str(world), AETHER_UI_TEST_PORT=str(port),
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"),
               VOXEL_ACCENT="#ff0088", VOXEL_FOREGROUND="#15aaff")
    for name in ("VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)
    log = directory / "driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env, stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    widgets = request("/widgets")
                    scene, = [item for item in widgets if item.get("a11y_name") == "Isometric voxel world"]
                    if scene["w"] > 400 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Voxel did not lay out the clock test scene")
                time.sleep(0.1)

            button, = [item for item in widgets if item["type"] == "button" and item["text"] == "Center"]
            request(f"/widget/{button['id']}/click", "POST")
            frame = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
            x0, y0 = scene["x"], scene["y"]
            crop = frame.crop((x0, y0, x0 + scene["w"], y0 + scene["h"]))
            accent_top, date_top = (255, 0, 184), (29, 238, 255)

            def matching_points(target):
                points = []
                pixels = crop.load()
                for y in range(crop.height):
                    for x in range(crop.width):
                        if max(abs(channel - expected) for channel, expected in zip(pixels[x, y], target)) <= 8:
                            points.append((x, y))
                return points

            time_points = matching_points(accent_top)
            date_points = matching_points(date_top)
            # QML strokes each time/date face with 0.8px translucent ink.
            # At this configured accent, a fully covered time-top edge is
            # black blended at 22% over #ff00b8.
            time_outline = matching_points((199, 0, 143))
            # The white colon outline mixes green into its otherwise magenta
            # accent. Restrict the sample to the two centered colon rows so
            # normal time-face outlines cannot satisfy this check.
            colon_outline = []
            for y in range(min(py for _, py in time_points),
                           max(py for _, py in time_points) + 1):
                for x in range(round(crop.width * 0.5 - 0.35 * scene["w"] / 12),
                               round(crop.width * 0.5 + 0.35 * scene["w"] / 12)):
                    pixel = crop.getpixel((x, y))
                    if pixel[0] > 220 and 12 < pixel[1] < 150 and pixel[2] > 180:
                        colon_outline.append((x, y))
            assert len(time_points) > 30, ("time glyphs", len(time_points))
            assert len(date_points) > 20, ("date glyphs", len(date_points))
            assert len(time_outline) > 10, ("time glyph outlines", len(time_outline))
            assert len(colon_outline) > 1, ("white colon outlines", len(colon_outline))
            assert max(y for _, y in time_points) < min(y for _, y in date_points), (
                "time should sit above the date",
                (min(y for _, y in time_points), max(y for _, y in time_points)),
                (min(y for _, y in date_points), max(y for _, y in date_points)),
            )
        except Exception:
            print(log.read_text())
            raise
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    check_source_glyphs()
    with TemporaryDirectory(prefix="voxel-clock-") as temporary:
        run(Path(temporary))
    print("All 37 clock glyphs match QML; the rendered time and date use source colors and order.")
