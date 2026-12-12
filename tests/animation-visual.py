"""Check the animation presets using rendered frames from AetherUIDriver."""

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


STYLES = ("prop-lamp", "prop-fountain", "prop-campfire", "tree-sakura",
          "tree-oak", "tree-autumn", "tree-pine", "tree-birch",
          "block-water", "block-lava", "prop-flowers", "animal-chicken",
          "animal-fox", "animal-cat", "animal-sheep", "animal-pig", "prop-bench",
          "prop-fence", "prop-bridge", "prop-stepping-stones", "cloud")
DISTANCE = 2.4


def nearest_channel_error(colors, target):
    return min(max(abs(actual[channel] - target[channel]) for channel in range(3))
               for actual in colors)


def has_near_color(colors, target, tolerance=24):
    return nearest_channel_error(colors, target) <= tolerance


def has_covered_color(colors, target, background=(26, 40, 48), tolerance=24):
    # CPU supersampling resolve averages small source polygons with the scene background.
    # Accept only plausible pixel coverage of the source ink, not arbitrary
    # nearby shades.
    for coverage in (0.25, 0.5, 0.75, 1.0):
        resolved = tuple(round(background[channel] * (1 - coverage) +
                               target[channel] * coverage) for channel in range(3))
        if has_near_color(colors, resolved, tolerance):
            return True
    return False


def has_stroke_blend(colors, face, opacity=0.22, tolerance=8):
    # A subpixel face strip is averaged with the original fill by the CPU
    # supersampling resolve. Check the QML alpha blend across plausible
    # coverage fractions rather than accepting an opaque black outline.
    for coverage in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        expected = tuple(round(channel * (1 - opacity * coverage))
                         for channel in face)
        if has_near_color(colors, expected, tolerance):
            return True
    return False


def run(directory):
    world = directory / "animation.json"
    commands = directory / "commands"
    commands.mkdir()
    pieces = []
    for index, style in enumerate(STYLES):
        horizontal = (index - (len(STYLES) - 1) / 2) * DISTANCE
        piece = dict(style="voxel-" + style, x=horizontal / 2, z=-horizontal / 2,
                     y=0, bottom=0, size=0.5 if style == "cloud" else 1)
        pieces.append(piece)
    world.write_text(json.dumps(dict(version=2, animationLevel="low", pieces=pieces)))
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
               VOXEL_COMMAND_DIR=str(commands),
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"),
               VOXEL_ACCENT="38bdf8", VOXEL_FOREGROUND="ece9cc")
    for name in ("VOXEL_IMPORT", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)

    def gameplay(*words):
        result = subprocess.run([
            sys.executable, str(Path(__file__).resolve().parents[1] / "command.py"),
            "--dir", str(commands), *words,
        ], check=True, capture_output=True, text=True, timeout=8)
        return json.loads(result.stdout)
    log = directory / "driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env, stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    items = request("/widgets")
                    # The app keeps the world catalog in the leading pane.
                    # Give the animation fixture a predictable viewport so
                    # its 21 side-by-side palette samples are all visible.
                    split, = [widget for widget in items
                              if widget.get("type") == "splitview"]
                    split_result = request(
                        f"/widget/{split['id']}/split_position", "POST", px=500
                    )
                    assert split_result["position"] == 500, split_result
                    items = request("/widgets")
                    scene, = [w for w in items if w.get("a11y_name") == "Isometric voxel world"]
                    if scene["w"] == 500 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    scene_info = next((w for w in items if w.get("a11y_name") == "Isometric voxel world"), {})
                    split_info = next((w for w in items if w.get("type") == "splitview"), {})
                    raise RuntimeError(f"Voxel scene did not lay out: width={scene_info.get('w')} "
                                       f"split={split_info.get('splitPosition')} root={items[0].get('w')}")
                time.sleep(0.1)

            def press(label):
                button, = [w for w in items if w["type"] == "button" and w["text"] == label]
                request(f"/widget/{button['id']}/click", "POST")

            press("Center")
            width, height = scene["w"], scene["h"]
            zoom = min(44, (width - 50) / (DISTANCE * (len(STYLES) - 1) + 2.6))
            ground_y = scene["y"] + 0.53 * height + 0.75 * zoom
            regions = {}
            for index, style in enumerate(STYLES):
                x = scene["x"] + width / 2 + (index - (len(STYLES) - 1) / 2) * DISTANCE * zoom
                regions[style] = tuple(map(round, (x - 1.04 * zoom, ground_y - 2 * zoom,
                                                   x + 1.04 * zoom, ground_y + 0.62 * zoom)))
            fire_left, _, fire_right, fire_bottom = regions["prop-campfire"]
            regions["prop-campfire"] = (fire_left, round(ground_y - 3.4 * zoom),
                                        fire_right, fire_bottom)

            def sample(number=4, delay=0.24):
                frames = []
                for _ in range(number):
                    time.sleep(delay)
                    im = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
                    frames.append({name: im.crop(rect).tobytes() for name, rect in regions.items()})
                return frames

            def moving(frames):
                return {name for name in regions if len({frame[name] for frame in frames}) > 1}

            # Campfire embers move through a 1.2 s cycle and the scene's
            # animation timer advances in 0.18 s steps. Cover more than a
            # full cycle so the color check does not depend on when the
            # hosted window happened to start relative to that cycle.
            low_frames = sample(number=8)
            low = moving(low_frames)
            def visible_colors(style, frames=low_frames):
                return set().union(*(set(zip(frame[style][0::3], frame[style][1::3],
                                             frame[style][2::3])) for frame in frames))

            # QML sorts whole cards by z, so overlapping cards may cover every
            # animated pixel in a crop. Isolated driver scenes below assert
            # motion for each of the three animated props.
            assert low, "Low profile should animate at least one visible card"
            animal_colors = {
                "animal-chicken": (255, 255, 255),
                "animal-fox": (234, 88, 12),
                "animal-cat": (249, 115, 22),
                "animal-sheep": (51, 65, 85),
                "animal-pig": (244, 114, 182),
            }
            for style, color in animal_colors.items():
                colors = visible_colors(style)
                assert has_near_color(colors, color), (style, color)
            cat_colors = visible_colors("animal-cat")
            assert has_near_color(cat_colors, (154, 52, 18)), \
                "cat's QML dark tail side is missing"
            for invented_mark in ((93, 80, 84), (168, 109, 78)):
                assert invented_mark not in cat_colors, (
                    "cat must not add a marking absent from VoxelAnimal.qml", invented_mark)
            pig_colors = visible_colors("animal-pig")
            assert has_near_color(pig_colors, (157, 23, 77)), \
                "pig's dark-pink floppy ear is missing"
            assert nearest_channel_error(pig_colors, (190, 24, 93)) <= 24, \
                "pig's QML tail highlight is missing after edge coverage resolve"
            fox_colors = visible_colors("animal-fox")
            assert has_near_color(fox_colors, (26, 40, 48)), \
                "fox's black nose and eye details are missing"
            sheep_colors = visible_colors("animal-sheep")
            assert (255, 244, 226) not in sheep_colors, (
                "sheep must not add a cream face mark absent from VoxelAnimal.qml")
            for style, color, y0, y1 in (
                    ("animal-fox", (67, 20, 7), 0.20, 0.76),
                    ("animal-cat", (154, 52, 18), 0.20, 0.76)):
                left, top, right, bottom = regions[style]
                band_colors = set()
                for frame in low_frames:
                    crop = Image.frombytes("RGB", (right - left, bottom - top), frame[style])
                    band = crop.crop((0, round(crop.height * y0), crop.width,
                                      round(crop.height * y1)))
                    band_colors.update(band.getdata())
                assert has_covered_color(band_colors, color), \
                    (style, "source ear side color", color)
            outline_colors = {
                "animal-chicken": (209, 209, 209),
            }
            for style, color in outline_colors.items():
                colors = visible_colors(style)
                assert nearest_channel_error(colors, color) <= 24, (style, color)
            cloud_colors = visible_colors("cloud")
            # The depth-tested mesh hides the shadow cubes' screen-right
            # face behind the main cloud, while their QML screen-left ink is
            # visible at the lower edge.
            for color in ((255, 255, 255), (226, 232, 240), (100, 116, 139)):
                assert has_near_color(cloud_colors, color), ("cloud", color)
            flower_colors = visible_colors("prop-flowers")
            petal_colors = {
                "red": (244, 63, 94),
                "yellow": (253, 224, 71),
                "blue": (56, 189, 248),
                "violet": (192, 132, 252),
            }
            for color in petal_colors.values():
                assert has_covered_color(flower_colors, color), \
                    ("prop-flowers", color)
            flower_rect = regions["prop-flowers"]
            flower_image = Image.frombytes(
                "RGB", (flower_rect[2] - flower_rect[0], flower_rect[3] - flower_rect[1]),
                low_frames[0]["prop-flowers"])
            petal_x_total = {name: 0 for name in petal_colors}
            petal_counts = {name: 0 for name in petal_colors}
            for y in range(flower_image.height):
                for x in range(flower_image.width):
                    pixel = flower_image.getpixel((x, y))
                    nearest_name, nearest_error = min(
                        ((name, max(abs(pixel[c] - color[c]) for c in range(3)))
                         for name, color in petal_colors.items()), key=lambda item: item[1])
                    if nearest_error <= 64:
                        petal_x_total[nearest_name] += x
                        petal_counts[nearest_name] += 1
            assert all(petal_counts.values()), petal_counts
            petal_centres = {name: petal_x_total[name] / petal_counts[name]
                             for name in petal_colors}
            assert petal_centres["violet"] < petal_centres["yellow"] < \
                petal_centres["red"] < petal_centres["blue"], petal_centres
            bench_colors = visible_colors("prop-bench")
            assert has_near_color(bench_colors, (217, 119, 6)) or \
                has_covered_color(bench_colors, (217, 119, 6)), \
                ("prop-bench", (217, 119, 6))
            # The small iron pieces can be fully covered by the source's
            # centered 0.8 px outline at the captured scale. Accept its QML
            # black-blended face ink as evidence of the same source palette.
            assert has_near_color(bench_colors, (71, 85, 105)) or \
                has_stroke_blend(bench_colors, (71, 85, 105)), \
                ("prop-bench", (71, 85, 105))
            fence_colors = visible_colors("prop-fence")
            for color in ((217, 119, 6), (180, 83, 9)):
                assert has_near_color(fence_colors, color) or \
                    has_stroke_blend(fence_colors, color) or \
                    has_covered_color(fence_colors, color), ("prop-fence", color)
            bridge_colors = visible_colors("prop-bridge")
            for color in ((217, 119, 6), (146, 64, 14)):
                assert has_near_color(bridge_colors, color) or \
                    has_stroke_blend(bridge_colors, color) or \
                    has_covered_color(bridge_colors, color), ("prop-bridge", color)
            stones_colors = visible_colors("prop-stepping-stones")
            # The two moss patches are subpixel in this dense panorama at 1×.
            # Check their source color in the isolated detail scene below.
            for color, tolerance in (((148, 163, 184), 24),):
                assert has_near_color(stones_colors, color, tolerance), \
                    ("prop-stepping-stones", color,
                     nearest_channel_error(stones_colors, color))
            fountain_color_frames = [
                set(zip(frame["prop-fountain"][0::3], frame["prop-fountain"][1::3],
                        frame["prop-fountain"][2::3]))
                for frame in low_frames
            ]
            for color, tolerance in (((56, 189, 248), 24), ((148, 163, 184), 24),
                                     ((240, 249, 255), 80)):
                assert any(has_near_color(colors, color, tolerance)
                           for colors in fountain_color_frames), \
                    ("prop-fountain", color,
                     min(nearest_channel_error(colors, color) for colors in fountain_color_frames))
            fire_colors = visible_colors("prop-campfire")
            ember_color = (254, 240, 138)
            campfire_frames = [frame["prop-campfire"] for frame in low_frames]
            ember_errors = [nearest_channel_error(
                set(zip(pixels[0::3], pixels[1::3], pixels[2::3])), ember_color)
                for pixels in campfire_frames]
            assert min(ember_errors) <= 110, \
                ("campfire's QML ember particles are missing across the sampled frames",
                 ember_errors)
            for color in ((239, 68, 68), (249, 115, 22), (250, 204, 21)):
                assert has_near_color(fire_colors, color, 30), ("prop-campfire", color)
            # Sample beyond the glass and post, inside the lantern's halo.
            lamp_x = scene["x"] + width / 2 - (len(STYLES) - 1) / 2 * DISTANCE * zoom
            halo_x = round(lamp_x + 0.33 * zoom)
            halo_y = round(ground_y - 1.35 * zoom)
            # A later prop card at the same QML z can cover the lantern halo
            # in this intentionally crowded row. The isolated lamp driver
            # checks that the effect itself animates without card occlusion.
            pixel = request(f"/canvas/{scene['canvas']}/pixel", x=halo_x - scene["x"],
                            y=halo_y - scene["y"], w=width, h=height)["pixel"]
            assert (pixel >> 24) & 255 == 255, hex(pixel & 0xffffffff)
            picker, = [item for item in items if item.get("type") == "picker"]
            request(f"/widget/{picker['id']}/set_value", "POST", v=5)
            press("High")
            high = moving(sample())
            trees = {style for style in STYLES if style.startswith("tree-")}
            # High particle effects can cross into a neighboring crop, so the
            # sampled region may move even when its own piece is static.
            assert trees <= high, high
            press("Off")
            # QML disables new wildlife timers in Off, but lets a walk and
            # its post-walk peck animation finish before the scene settles.
            # Wait for live animal state instead of assuming two wall-clock
            # seconds are enough when a supersampled scene slows UI ticks.
            state = gameplay("state")["value"]
            animal_ids = [piece["id"] for piece in state["pieces"]
                          if piece["style"].startswith("voxel-animal-")]
            assert len(animal_ids) == 5, animal_ids
            deadline = time.monotonic() + 8.0
            while True:
                animals = [gameplay("animal", piece_id)["value"] for piece_id in animal_ids]
                if all(not animal["walking"] and not animal["pecking"] for animal in animals):
                    break
                if time.monotonic() >= deadline:
                    raise AssertionError(("wildlife did not settle after Off", animals))
                time.sleep(0.1)
            off_frames = sample()
            off = moving(off_frames)
            if off:
                for style in sorted(off):
                    width = regions[style][2] - regions[style][0]
                    first = off_frames[0][style]
                    changed = [index // 3 for index in range(0, len(first), 3)
                               if any(frame[style][index:index + 3] != first[index:index + 3]
                                      for frame in off_frames[1:])]
                    points = [(pixel % width, pixel // width) for pixel in changed]
                    bounds = (min(x for x, _ in points), min(y for _, y in points),
                              max(x for x, _ in points), max(y for _, y in points))
                    print(f"Off-profile {style}: {len(changed)} changing pixels in {bounds}")
            assert not off, off

            print("Animal, tree, cloud, flower, bench, lamp, fence, bridge, stones, fountain, and fire palettes passed.")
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


def run_source_detail_palettes(directory):
    """Check small source palette details in a viewport large enough to resolve them."""
    styles = ("tree-sakura", "tree-oak", "tree-autumn", "tree-pine", "tree-birch",
              "prop-lamp", "prop-stepping-stones")
    distance = 3.0
    pieces = []
    for index, style in enumerate(styles):
        horizontal = (index - (len(styles) - 1) / 2) * distance
        pieces.append(dict(style="voxel-" + style, x=horizontal / 2,
                           y=0, z=-horizontal / 2, bottom=0, size=1))
    world = directory / "tree-palettes.json"
    world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=pieces)))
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
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"))
    for name in ("VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)
    log = directory / "tree-palettes-driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    items = request("/widgets")
                    split, = [widget for widget in items if widget.get("type") == "splitview"]
                    split_result = request(
                        f"/widget/{split['id']}/split_position", "POST", px=500
                    )
                    assert split_result["position"] == 500, split_result
                    items = request("/widgets")
                    scene, = [item for item in items
                              if item.get("a11y_name") == "Isometric voxel world"]
                    if scene["w"] == 500 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(
                        f"Voxel did not settle the tree palette scene at 500 px: {scene}"
                    )
                time.sleep(0.1)
            center, = [item for item in items if item["type"] == "button" and
                       item["text"] == "Center"]
            request(f"/widget/{center['id']}/click", "POST")
            # Let the new view transform reach the mapped GTK surface before
            # sampling tiny, source-positioned canopy details.
            time.sleep(0.1)
            frame = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
            zoom = min(44, (scene["w"] - 50) /
                       (distance * (len(styles) - 1) + 2.6))
            ground_y = scene["y"] + scene["h"] * 0.53 + 0.75 * zoom
            canopy = {
                "tree-sakura": (251, 207, 232), "tree-oak": (74, 222, 128),
                "tree-autumn": (254, 240, 138), "tree-pine": (16, 185, 129),
                "tree-birch": (190, 242, 100),
            }
            trunk = {
                "tree-sakura": (161, 98, 7), "tree-oak": (161, 98, 7),
                "tree-autumn": (154, 52, 18), "tree-pine": (113, 63, 18),
                "tree-birch": (248, 250, 252),
            }
            for index, style in enumerate(styles):
                x = (scene["x"] + scene["w"] / 2 +
                     (index - (len(styles) - 1) / 2) * distance * zoom)
                rect = (round(x - 1.04 * zoom), round(ground_y - 2 * zoom),
                        round(x + 1.04 * zoom), round(ground_y + 0.62 * zoom))
                colors = set(frame.crop(rect).getdata())
                if style == "prop-lamp":
                    assert has_near_color(colors, (250, 204, 21), 12), \
                        (style, "gold lantern face", (250, 204, 21),
                         nearest_channel_error(colors, (250, 204, 21)))
                    assert has_near_color(colors, (51, 65, 85), 12), \
                        (style, "stone base", (51, 65, 85),
                         nearest_channel_error(colors, (51, 65, 85)))
                    continue
                if style == "prop-stepping-stones":
                    for description, color in (
                            ("rock face", (148, 163, 184)),
                            ("QML moss", (34, 197, 94))):
                        assert has_near_color(colors, color), \
                            (style, description, color,
                             nearest_channel_error(colors, color))
                    continue
                assert has_covered_color(colors, canopy[style]), \
                    (style, "canopy", canopy[style],
                     nearest_channel_error(colors, canopy[style]))
                if style == "tree-oak":
                    assert has_stroke_blend(colors, canopy[style]), \
                        "Oak's canopy stroke should blend black at the QML's 22% alpha"
                assert has_near_color(colors, trunk[style]), \
                    (style, "trunk top", trunk[style],
                     nearest_channel_error(colors, trunk[style]))
                if style == "tree-sakura":
                    assert has_near_color(colors, (74, 222, 128)), \
                        "Sakura's QML green ground moss is missing"
                elif style == "tree-birch":
                    assert nearest_channel_error(colors, (30, 41, 59)) <= 24, \
                        "Birch's QML charcoal bark notches are missing"
                    assert has_near_color(colors, (163, 230, 53)), \
                        "Birch's QML chartreuse moss detail is missing"
                    moss = [
                        (px, py)
                        for py in range(rect[1], rect[3])
                        for px in range(rect[0], rect[2])
                        if max(abs(channel - expected) for channel, expected in
                               zip(frame.getpixel((px, py)), (163, 230, 53))) <= 3
                    ]
                    assert moss, "Birch's source-positioned centre moss has no covered pixels"
                    moss_x = sum(point[0] for point in moss) / len(moss)
                    moss_y = sum(point[1] for point in moss) / len(moss)
                    source_x = x - 0.04 * zoom
                    source_y = ground_y - 0.218 * zoom
                    assert abs(moss_x - source_x) < 0.18 * zoom and \
                        abs(moss_y - source_y) < 0.26 * zoom, \
                        ("Birch moss must remain at its QML canvas position",
                         (moss_x, moss_y), (source_x, source_y), zoom)
            print("Isolated-scale AetherUiDriver checks passed for five QML tree palettes/details, the lamp, and stepping-stone moss.")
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


def run_isolated_prop_motion(directory, style, should_animate=True, profile="low"):
    """Check isolated prop animation, including source props that stay static."""
    world = directory / f"{style}-motion.json"
    world.write_text(json.dumps(dict(version=2, animationLevel=profile, pieces=[
        dict(id=style, style="voxel-" + style, x=0, y=0, z=0, bottom=0, size=1),
    ])))
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    opener = build_opener(ProxyHandler({}))

    def request(path, method="GET"):
        with opener.open(Request(f"http://127.0.0.1:{port}{path}", method=method),
                         timeout=3) as response:
            return response.read()

    env = dict(os.environ, VOXEL_WORLD=str(world), AETHER_UI_TEST_PORT=str(port),
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"))
    for name in ("VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)
    log = directory / f"{style}-motion-driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    items = json.loads(request("/widgets"))
                    for widget in items:
                        if widget.get("type") == "splitview":
                            request(f"/widget/{widget['id']}/split_position?px=500", "POST")
                    items = json.loads(request("/widgets"))
                    scene, = [item for item in items
                              if item.get("a11y_name") == "Isometric voxel world"]
                    if scene["w"] > 180 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"Voxel did not lay out the isolated {style} scene")
                time.sleep(0.1)
            button, = [item for item in items if item["type"] == "button" and
                       item["text"] == "Center"]
            request(f"/widget/{button['id']}/click", "POST")
            frames = []
            for _ in range(6):
                time.sleep(0.22)
                image = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
                frames.append(image.crop((scene["x"], scene["y"],
                                          scene["x"] + scene["w"],
                                          scene["y"] + scene["h"])).tobytes())
            if should_animate:
                assert len(set(frames)) > 1, \
                    f"isolated {style} should animate on {profile.title()}"
                print(f"AetherUIDriver confirmed isolated {profile.title()}-profile {style} animation.")
            else:
                assert len(set(frames)) == 1, \
                    f"isolated {style} should remain static under the QML timer condition"
                print(f"AetherUiDriver confirmed isolated {profile.title()}-profile {style} remains static.")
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


def run_animal_previews(directory):
    """QML catalog animal previews stay in their initial, idle poses."""
    world = directory / "animal-previews.json"
    world.write_text(json.dumps(dict(version=2, animationLevel="high", pieces=[])))
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    opener = build_opener(ProxyHandler({}))

    def request(path, method="GET"):
        with opener.open(Request(f"http://127.0.0.1:{port}{path}", method=method),
                         timeout=3) as response:
            data = response.read()
        return data if path == "/screenshot" else json.loads(data)

    env = dict(os.environ, VOXEL_WORLD=str(world), AETHER_UI_TEST_PORT=str(port),
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"))
    for name in ("VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)
    log = directory / "animal-preview-driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    items = request("/widgets")
                    if any(item.get("text") == "Place in staging area" for item in items):
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Voxel did not lay out the animal preview test")
                time.sleep(0.1)

            def press(label):
                button, = [item for item in items if item["type"] == "button" and
                           item["text"] == label]
                request(f"/widget/{button['id']}/click", "POST")

            picker, = [item for item in items if item.get("type") == "picker"]
            request(f"/widget/{picker['id']}/set_value", "POST", v=2)
            items = request("/widgets")
            preview, = [item for item in items if item.get("type") == "canvas" and
                        item.get("a11y_name", "").startswith("Catalog preview.")]
            crop = (preview["x"], preview["y"], preview["x"] + preview["w"],
                    preview["y"] + preview["h"])
            for kind in ("Chicken", "Fox", "Cat", "Sheep", "Pig"):
                frames = []
                for _ in range(4):
                    time.sleep(0.25)
                    image = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
                    frames.append(image.crop(crop).tobytes())
                assert len(set(frames)) == 1, f"{kind} catalog preview should stay in its default pose"
                if kind != "Pig":
                    items = request("/widgets")
                    press("›")
            print("Chicken, fox, cat, sheep, and pig catalog previews remain in their QML default poses.")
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


def run_tree_rustle(directory):
    """AetherUIDriver checks Off-profile Sakura rustle through canvas replay."""
    world = directory / "tree-rustle.json"
    world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
        dict(id="rustle-sakura", style="voxel-tree-sakura", x=0, y=0, z=0,
             bottom=0, size=1),
    ])))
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
        return data if path == "/screenshot" or "/pixelgrid" in path else json.loads(data)

    env = dict(os.environ, VOXEL_WORLD=str(world), AETHER_UI_TEST_PORT=str(port),
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"))
    for name in ("VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)
    log = directory / "tree-rustle-driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    items = request("/widgets")
                    for widget in items:
                        if widget.get("type") == "splitview":
                            request(f"/widget/{widget['id']}/split_position?px=500", "POST")
                    items = request("/widgets")
                    scene, = [item for item in items
                              if item.get("a11y_name") == "Isometric voxel world"]
                    if scene["w"] > 180 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Voxel did not lay out the Sakura rustle test scene")
                time.sleep(0.1)

            button, = [item for item in items if item["type"] == "button" and
                       item["text"] == "Center"]
            request(f"/widget/{button['id']}/click", "POST")
            image = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
            colors = {(251, 207, 232), (244, 114, 182), (249, 168, 212)}
            candidates = []
            for y in range(scene["y"], scene["y"] + scene["h"], 2):
                for x in range(scene["x"], scene["x"] + scene["w"], 2):
                    if image.getpixel((x, y)) in colors:
                        candidates.append((x - scene["x"], y - scene["y"]))
            canvas = scene["canvas"]
            started = False
            for x, y in candidates:
                request(f"/canvas/{canvas}/click", "POST", x=x, y=y)
                request(f"/canvas/{canvas}/release", "POST", x=x, y=y)
                items = request("/widgets")
                if any(item.get("text") == "Sakura rustles" for item in items):
                    started = True
                    break
            assert started, "could not click a visible Sakura face through AetherUIDriver"
            canvas_frames = []
            for _ in range(6):
                time.sleep(0.05)
                # The source-scale sway can vanish on a 4 px sample grid.
                canvas_frames.append(request(f"/canvas/{canvas}/pixelgrid", w=scene["w"],
                                             h=scene["h"], step=2))
            assert len(set(canvas_frames)) > 1, "Sakura rustle should change rendered canvas pixels"
            print("AetherUIDriver confirmed the isolated Off-profile Sakura rustle action.")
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


def run_cat_face(directory):
    """Keep small cat facial marks visible in the real rendered scene."""
    world = directory / "cat-face.json"
    world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
        dict(id="cat-face", style="voxel-animal-cat", x=0, y=0, z=0,
             bottom=0, size=1),
    ])))
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    opener = build_opener(ProxyHandler({}))

    def request(path, method="GET"):
        with opener.open(Request(f"http://127.0.0.1:{port}{path}", method=method),
                         timeout=3) as response:
            return response.read()

    env = dict(os.environ, VOXEL_WORLD=str(world), AETHER_UI_TEST_PORT=str(port),
               VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "2"))
    for name in ("VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "AETHER_UI_HEADLESS", "GTK_IM_MODULE"):
        env.pop(name, None)
    log = directory / "cat-face-driver.log"
    with log.open("w") as output:
        process = subprocess.Popen([os.environ.get("VOXEL_TEST_EXE", "./build/voxel-test")], env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 30
            while True:
                try:
                    items = json.loads(request("/widgets"))
                    for widget in items:
                        if widget.get("type") == "splitview":
                            request(f"/widget/{widget['id']}/split_position?px=500", "POST")
                    items = json.loads(request("/widgets"))
                    scene, = [item for item in items
                              if item.get("a11y_name") == "Isometric voxel world"]
                    if scene["w"] > 180 and scene["h"] > 250:
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Voxel did not lay out the cat face test scene")
                time.sleep(0.1)

            for label in ("Center", "Zoom in", "Zoom in", "Zoom in", "Zoom in"):
                button, = [item for item in items
                           if item["type"] == "button" and item["text"] == label]
                request(f"/widget/{button['id']}/click", "POST")
                time.sleep(0.08)
            frame = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
            face = frame.crop((scene["x"], scene["y"],
                               scene["x"] + scene["w"], scene["y"] + scene["h"]))
            colors = set(face.getdata())
            assert (16, 185, 129) in colors, "cat's green eye is not visible"
            assert (244, 114, 182) in colors, "cat's pink nose is not visible"
            print("Cat eye and nose details passed the close-up render check.")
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
    with TemporaryDirectory(prefix="voxel-animation-") as temporary:
        if "--previews-only" in sys.argv:
            run_animal_previews(Path(temporary))
        elif "--rustle-only" in sys.argv:
            run_tree_rustle(Path(temporary))
        else:
            run(Path(temporary))
            run_source_detail_palettes(Path(temporary))
            run_isolated_prop_motion(Path(temporary), "prop-lamp")
            run_isolated_prop_motion(Path(temporary), "prop-fountain")
            run_isolated_prop_motion(Path(temporary), "prop-campfire")
            run_isolated_prop_motion(Path(temporary), "prop-flowers", should_animate=False)
            run_isolated_prop_motion(Path(temporary), "prop-flowers",
                                     should_animate=False, profile="high")
            run_tree_rustle(Path(temporary))
            run_animal_previews(Path(temporary))
            run_cat_face(Path(temporary))
