"""Check all ten block palettes in an AetherUIDriver-rendered frame."""

import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image


STYLES = ("grass", "stone", "wood", "brick", "gold", "crystal", "obsidian", "lava", "water", "planks")
DISTANCE = 2.4
COLORS = {
    "grass": (34, 197, 94),
    "stone": (148, 163, 184),
    "wood": (217, 119, 6),
    "brick": (239, 68, 68),
    "gold": (254, 240, 138),
    "crystal": (255, 0, 190),
    "obsidian": (49, 46, 129),
    "lava": (249, 115, 22),
    "water": (2, 132, 199),
    "planks": (245, 158, 11),
}
SIDES = {
    "grass": ((120, 53, 15), (69, 26, 3)),
    "stone": ((100, 116, 139), (71, 85, 105)),
    "wood": ((146, 64, 14), (120, 53, 15)),
    "brick": ((185, 28, 28), (153, 27, 27)),
    "gold": ((250, 204, 21), (202, 138, 4)),
    "crystal": ((255, 0, 136), (179, 0, 95)),
    "obsidian": ((30, 27, 75), (15, 23, 42)),
    "lava": ((234, 88, 12), (194, 65, 12)),
    "water": ((3, 105, 161), (7, 89, 133)),
    "planks": ((180, 83, 9), (120, 53, 15)),
}


def run(directory):
    world = directory / "blocks.json"
    pieces = []
    for index, style in enumerate(STYLES):
        horizontal = (index - (len(STYLES) - 1) / 2) * DISTANCE
        pieces.append(dict(style="voxel-block-" + style, x=horizontal / 2,
                           y=0, z=-horizontal / 2, bottom=0, size=1))
    world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=pieces)))
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]

    opener = build_opener(ProxyHandler({}))

    def request(path, method="GET", **query):
        url = f"http://127.0.0.1:{port}{path}"
        if query:
            url += "?" + urlencode(query)
        with opener.open(Request(url, method=method), timeout=20) as response:
            data = response.read()
        if path.endswith("/pixelgrid"):
            # The driver emits one packed ARGB value per pixel in row order.
            argb = bytes.fromhex(data.decode("ascii"))
            return Image.frombytes("RGB", (query["w"], query["h"]), argb, "raw", "XRGB")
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
            last_scene = None
            while True:
                try:
                    widgets = request("/widgets")
                    scene, = [item for item in widgets if item.get("a11y_name") == "Isometric voxel world"]
                    last_scene = (scene.get("w"), scene.get("h"))
                    if scene["w"] > 400 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(
                        f"Voxel did not lay out the block test scene; last size was {last_scene}"
                    )
                time.sleep(0.1)

            center, = [item for item in widgets if item["type"] == "button" and item["text"] == "Center"]
            request(f"/widget/{center['id']}/click", "POST")
            if sys.platform == "darwin":
                scene_image = request(f"/canvas/{scene['canvas']}/pixelgrid",
                                      w=scene["w"], h=scene["h"], step=1)
            else:
                frame = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
                scene_image = frame.crop((scene["x"], scene["y"],
                                          scene["x"] + scene["w"], scene["y"] + scene["h"]))
            scene_pixels = set(scene_image.getdata())
            outline_distance = min(
                max(abs(channel - expected)
                    for channel, expected in zip(pixel, (53, 64, 79)))
                for pixel in scene_pixels
            )
            assert outline_distance <= 3, (
                "stone face outline was not rendered within antialiasing tolerance",
                outline_distance,
            )
            zoom = min(44, (scene["w"] - 50) / (DISTANCE * (len(STYLES) - 1) + 2.6))
            ground_y = scene["h"] * 0.53 + 0.75 * zoom
            pixels = scene_image.load()
            for index, style in enumerate(STYLES):
                center_x = scene["w"] * 0.5 + (index - (len(STYLES) - 1) / 2) * DISTANCE * zoom
                x0, x1 = max(0, round(center_x - 1.1 * zoom)), min(scene["w"], round(center_x + 1.1 * zoom))
                y0, y1 = max(0, round(ground_y - 1.4 * zoom)), min(scene["h"], round(ground_y + 0.25 * zoom))
                target = COLORS[style]
                found = any(
                    max(abs(channel - expected) for channel, expected in zip(pixels[x, y], target)) <= 2
                    for y in range(y0, y1) for x in range(x0, x1)
                )
                assert found, (style, target)
                for offset, side_name, side_color in (
                    (-0.55, "left", SIDES[style][0]),
                    (0.55, "right", SIDES[style][1]),
                ):
                    sample_x = center_x + offset * zoom
                    # Search the interior half of each projected side. A
                    # narrow band can miss solid pixels after rasterization.
                    side_found = any(
                        max(abs(channel - expected) for channel, expected in
                            zip(pixels[x, y], side_color)) <= 2
                        for y in range(round(ground_y + 0.04 * zoom),
                                       round(ground_y + 0.48 * zoom))
                        for x in range(round(sample_x - 0.24 * zoom),
                                       round(sample_x + 0.24 * zoom))
                        if 0 <= x < scene["w"] and 0 <= y < scene["h"]
                    )
                    assert side_found, (style, side_name, side_color)
            water_index = STYLES.index("water")
            water_x = scene["w"] * 0.5 + (water_index - (len(STYLES) - 1) / 2) * DISTANCE * zoom
            water_roi = {
                pixels[x, y]
                for y in range(y0, y1)
                for x in range(max(0, round(water_x - zoom)), min(scene["w"], round(water_x + zoom)))
            }
            for detail in ((21, 152, 216), (36, 154, 214), (91, 175, 219),
                           (194, 225, 242), (4, 133, 200)):
                distance = min(max(abs(channel - expected)
                                   for channel, expected in zip(pixel, detail))
                               for pixel in water_roi)
                # The high-alpha glint is smaller than a destination pixel in
                # the 3× path, so its preblended ink is averaged with water.
                tolerance = 70 if detail == (194, 225, 242) else 8
                assert distance <= tolerance, (detail, distance, sorted(
                    water_roi,
                    key=lambda pixel: max(abs(channel - expected)
                                          for channel, expected in zip(pixel, detail)),
                )[:8])
            grass_x = scene["w"] * 0.5 + (0 - (len(STYLES) - 1) / 2) * DISTANCE * zoom
            grass_roi = {
                pixels[x, y]
                for y in range(y0, y1)
                for x in range(max(0, round(grass_x - zoom)), min(scene["w"], round(grass_x + zoom)))
            }
            for detail in ((22, 163, 74), (21, 128, 61)):
                assert detail in grass_roi, (detail, grass_roi)
            wood_x = scene["w"] * 0.5 + (STYLES.index("wood") - (len(STYLES) - 1) / 2) * DISTANCE * zoom
            wood_roi = {
                pixels[x, y]
                for y in range(y0, y1)
                for x in range(max(0, round(wood_x - zoom)), min(scene["w"], round(wood_x + zoom)))
            }
            for detail in ((178, 93, 10), (164, 83, 11)):
                assert detail in wood_roi, ("wood growth-ring ink", detail, wood_roi)
            ring_x = [x for y in range(y0, y1)
                      for x in range(max(0, round(wood_x - zoom)), min(scene["w"], round(wood_x + zoom)))
                      if pixels[x, y] == (178, 93, 10)]
            ring_span = max(ring_x) - min(ring_x)
            assert 1.1 * zoom < ring_span < 1.5 * zoom, (ring_span, zoom)
            pith_x = [x for y in range(y0, y1)
                      for x in range(max(0, round(wood_x - zoom)), min(scene["w"], round(wood_x + zoom)))
                      if pixels[x, y] == (164, 83, 11)]
            assert abs(sum(pith_x) / len(pith_x) - wood_x) < 0.1 * zoom, pith_x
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
    with TemporaryDirectory(prefix="voxel-blocks-") as temporary:
        run(Path(temporary))
    print("Block palettes, wood rings, grass rim, stone outline, crystal accent, and QML water details passed.")
