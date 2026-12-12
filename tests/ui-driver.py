"""Drive Voxel through AetherUIDriver and check the saved game state."""

import argparse
from concurrent.futures import ThreadPoolExecutor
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


def run(app, directory, scripted_world=None, path_for_app=str, live_rexx=False,
        live_wine=False, visible_gameplay=False):
    opener = build_opener(ProxyHandler({}))
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]

    def request(path, method="GET", **query):
        url = f"http://127.0.0.1:{port}{path}"
        if query:
            url += "?" + urlencode(query)
        with opener.open(Request(url, method=method), timeout=3) as response:
            content_type = response.headers.get_content_type()
            if content_type == "image/png":
                return response.read()
            if content_type == "text/plain":
                return response.read().decode("ascii")
            return json.load(response)

    def press(text):
        if visible_gameplay and text in ("Open world…", "Save As…"):
            return
        matches = request("/widgets", type="button", text=text)
        assert len(matches) == 1, (text, matches)
        request(f"/widget/{matches[0]['id']}/click", "POST")

    categories = ("Blocks", "Trees", "Animals", "Props", "Clock", "Settings")

    def choose_category(label):
        picker, = request("/widgets", type="picker")
        index = categories.index(label)
        request(f"/widget/{picker['id']}/set_value", "POST", v=index)
        updated, = request("/widgets", type="picker")
        assert updated["selected"] == index, (label, updated)

    def answer(kind, value):
        if visible_gameplay:
            assert kind == "open", f"visible gameplay mode cannot answer {kind!r} dialogs"
            source = Path(value)
            if world.exists():
                active_bytes = world.read_bytes()
                for alias in directory.glob("*.json"):
                    if alias.is_symlink():
                        try:
                            is_active_alias = alias.resolve() == world.resolve()
                        except OSError:
                            is_active_alias = False
                        if is_active_alias:
                            alias.unlink()
                            alias.write_bytes(active_bytes)
            fixture = json.loads(source.read_text())
            fixture_bytes = source.read_bytes()
            def signature(piece):
                return tuple(piece.get(key, default) for key, default in (
                    ("style", ""), ("screen", ""), ("x", 0), ("y", 0),
                    ("z", 0), ("bottom", piece.get("y", 0)),
                    ("rotation", 0), ("size", 1), ("locked", False),
                ))

            expected = {piece["id"]: signature(piece) for piece in fixture["pieces"]}
            replacement = world.with_name("native.pending.json")
            replacement.write_bytes(fixture_bytes)
            replacement.replace(world)
            if source.absolute() != world.absolute() and not source.is_symlink():
                source.unlink()
                source.symlink_to(world)
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                state = gameplay("state")
                actual = state.get("value", {}).get("pieces", []) if state.get("value") else []
                if {piece["id"]: signature(piece) for piece in actual} == expected:
                    return
                time.sleep(0.05)
            raise AssertionError(
                f"active world did not reload fixture {source.name}: expected {expected}, "
                f"got {state.get('value', {}).get('pieces', []) if state.get('value') else state}"
            )
        request("/prompts/answer", "POST", kind=kind, value=path_for_app(value))

    def canvas(prefix):
        matches = [item for item in request("/widgets", type="canvas")
                   if item.get("a11y_name", "").startswith(prefix)]
        assert len(matches) == 1, (prefix, matches)
        return matches[0]

    def canvas_signature(target, step=4, anchor=None):
        if sys.platform != "darwin":
            return request(
                f"/canvas/{target['canvas']}/pixelgrid", w=target["w"],
                h=target["h"], step=step
            ).splitlines()

        try:
            import io
            from PIL import Image

            screenshot = Image.open(io.BytesIO(request("/screenshot"))).convert("RGB")
            left, top = round(target["x"]), round(target["y"])
            return screenshot.crop((left, top, left + target["w"],
                                    top + target["h"])).tobytes()
        except (ImportError, OSError, URLError, ValueError):
            pass

        # If an AppKit screenshot is unavailable, sample the gameplay region.
        cx, cy = target["w"] // 2, round(target["h"] * 0.53)
        points = {(cx + dx, cy + dy)
                  for dx in (-40, -20, 0, 20, 40)
                  for dy in (-40, -20, 0, 20, 40)}
        if anchor is not None:
            ax, ay = anchor
            points.update((ax + dx, ay + dy)
                          for dx in (-20, 0, 20) for dy in (-20, 0, 20))
        return tuple(request(
            f"/canvas/{target['canvas']}/pixel", x=x, y=y,
            w=target["w"], h=target["h"]
        )["pixel"] for x, y in sorted(points)
            if 0 <= x < target["w"] and 0 <= y < target["h"])

    def pointer(target, action, x, y):
        request(f"/canvas/{target['canvas']}/{action}", "POST", x=x, y=y)

    visible_window_id = None

    def resize_window(width, height):
        if visible_gameplay:
            subprocess.run(["xdotool", "windowsize", visible_window_id,
                            str(width), str(height)], check=True, timeout=5)
        else:
            request("/window/resize", "POST", w=width, h=height)

    def focused_key(target, name):
        request(f"/widget/{target['id']}/focus", "POST")
        reply = request("/window/key", "POST", combo=name)
        assert reply["fired"], (name, reply)

    world = directory / "native.json"
    queue = directory / "commands"
    queue.mkdir()
    settings = directory / "settings.json"
    settings.write_text(json.dumps({"renderScale": 3}))
    log = directory / "driver.log"
    env = dict(os.environ, VOXEL_WORLD=path_for_app(world), VOXEL_IMPORT_UI_SCALE="1.25",
               VOXEL_COMMAND_DIR=path_for_app(queue),
               VOXEL_SETTINGS=path_for_app(settings),
               VOXEL_ACCENT="#e11d48",
               AETHER_UI_TEST_PORT=str(port))
    if visible_gameplay:
        env.pop("AETHER_UI_HEADLESS", None)
        # This mode verifies a mapped X11 window. On Wayland hosts, GTK may
        # otherwise prefer the inherited WAYLAND_DISPLAY over xvfb-run's X11.
        env["GDK_BACKEND"] = "x11"
    else:
        env["AETHER_UI_HEADLESS"] = "1"
    env.pop("VOXEL_IMPORT", None)
    override_scale = os.environ.get("VOXEL_TEST_RENDER_SCALE")
    if override_scale in {"1", "2", "3"}:
        env["VOXEL_RENDER_SCALE"] = override_scale
    else:
        override_scale = None
        env.pop("VOXEL_RENDER_SCALE", None)
    env.pop("GTK_IM_MODULE", None)
    sender = [sys.executable, str(Path(__file__).resolve().parents[1] / "command.py"),
              "--dir", str(queue)]

    def gameplay(*words):
        result = subprocess.run([*sender, *words], timeout=5,
                                capture_output=True, text=True)
        assert result.returncode == 0, (words, result.stdout, result.stderr)
        return json.loads(result.stdout)
    with log.open("w") as output:
        process = subprocess.Popen(app, env=env, stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 12
            while True:
                try:
                    widgets = request("/widgets")
                    if any(item["text"] == "Place in staging area" for item in widgets):
                        break
                except URLError:
                    pass
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("AetherUIDriver did not expose Voxel's controls")
                time.sleep(0.1)

            assert not world.exists(), "a missing world should open as an unsaved empty scene"

            if visible_gameplay:
                mapped = subprocess.run(
                    ["xdotool", "search", "--onlyvisible", "--pid", str(process.pid)],
                    text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=5, check=False,
                )
                assert mapped.returncode == 0 and mapped.stdout.strip(), \
                    f"AetherUiDriver app has no mapped X11 window: {mapped.stderr.strip()}"
                visible_window_id = mapped.stdout.strip().splitlines()[0]
                print(f"Visible gameplay suite uses X11 window {visible_window_id}.")

            preview = canvas("Catalog preview")
            time.sleep(0.25)
            preview_pixels = request(
                f"/canvas/{preview['canvas']}/pixelgrid", w=preview["w"],
                h=preview["h"], step=3
            ).splitlines()
            focused_key(preview, "Right")
            time.sleep(0.25)
            stone_preview = request(
                f"/canvas/{preview['canvas']}/pixelgrid", w=preview["w"],
                h=preview["h"], step=3
            ).splitlines()
            assert stone_preview != preview_pixels, \
                "Right on the focused catalog preview should browse to the next item"
            focused_key(preview, "Left")
            time.sleep(0.25)
            left_preview = request(
                f"/canvas/{preview['canvas']}/pixelgrid", w=preview["w"],
                h=preview["h"], step=3
            ).splitlines()
            assert left_preview == preview_pixels, \
                "Left should return to the previous catalog item"
            focused_key(preview, "Right")
            time.sleep(0.25)
            stone_preview = request(
                f"/canvas/{preview['canvas']}/pixelgrid", w=preview["w"],
                h=preview["h"], step=3
            ).splitlines()
            focused_key(preview, "Down")
            picker, = request("/widgets", type="picker")
            assert picker["selected"] == 1, picker
            time.sleep(0.25)
            tree_preview = request(
                f"/canvas/{preview['canvas']}/pixelgrid", w=preview["w"],
                h=preview["h"], step=3
            ).splitlines()
            assert tree_preview != stone_preview, \
                "Down on the focused catalog preview should switch to the next category"
            focused_key(preview, "Up")
            picker, = request("/widgets", type="picker")
            assert picker["selected"] == 0, picker
            time.sleep(0.25)
            initial_preview = request(
                f"/canvas/{preview['canvas']}/pixelgrid", w=preview["w"],
                h=preview["h"], step=3
            ).splitlines()
            assert initial_preview == preview_pixels, \
                "Up should return to the original category and its first catalog item"
            print("AetherUiDriver confirmed preview arrow-key item and category navigation.")

            toolbar = ("Select", "Island", "Raise", "Lower", "Turn left", "Turn right",
                       "Lock / unlock", "Remove", "Zoom out", "Zoom in", "Center")
            toolbar_buttons = []
            for label in toolbar:
                button, = [item for item in widgets if item["type"] == "button" and item["text"] == label]
                assert button.get("a11y_name") == label, button
                assert 0 < button["h"] <= 44, button
                toolbar_buttons.append(button)
                face, = [item for item in widgets if item["type"] == "canvas" and item["parent"] == button["id"]]
                assert face["w"] > 0 and face["h"] > 0, (label, face)
                pixels = request(f"/canvas/{face['canvas']}/pixelgrid", w=face["w"],
                                 h=face["h"], step=2).splitlines()
                assert len(set(pixels)) > 1, (label, face)
            toolbar_x = [button["x"] for button in toolbar_buttons]
            toolbar_y = [button["y"] for button in toolbar_buttons]
            assert toolbar_x == sorted(toolbar_x) and max(toolbar_y) - min(toolbar_y) <= 1, \
                ("toolbar buttons must keep the QML's left-to-right action order in one row",
                 toolbar_buttons)

            swatch, = request("/widgets", type="button", text="Stone")
            face, = [item for item in widgets if item["type"] == "canvas" and item["parent"] == swatch["id"]]
            pixels = request(f"/canvas/{face['canvas']}/pixelgrid", w=face["w"],
                             h=face["h"], step=3).splitlines()
            assert swatch["visible"] and len(set(pixels)) > 3, (swatch, face)
            press("Stone")
            assert not world.exists(), "choosing a swatch should not create a world save"
            preview_frames = []
            for _ in range(12):
                preview_frames.append(canvas_signature(preview, step=3))
                time.sleep(0.012)
            time.sleep(0.24)
            preview_settled = canvas_signature(preview, step=3)
            assert any(frame != preview_settled for frame in preview_frames), \
                "changing the catalog item should animate the preview into its settled pose"
            highlighted = request(f"/canvas/{face['canvas']}/pixelgrid", w=face["w"],
                                  h=face["h"], step=3).splitlines()
            assert highlighted != pixels, "selecting a swatch should change its appearance"
            accent_pixels = request(f"/canvas/{face['canvas']}/pixelgrid", w=face["w"],
                                    h=face["h"], step=1).splitlines()
            assert any(
                ((int(pixel, 16) >> 16) & 255) > 180 and
                ((int(pixel, 16) >> 8) & 255) < 100 and
                (int(pixel, 16) & 255) < 140
                for pixel in accent_pixels
            ), "the active swatch border should use VOXEL_ACCENT"
            press("Stone")
            placement_frames = []
            for _ in range(12):
                placement_frames.append(canvas_signature(preview, step=3))
                time.sleep(0.012)
            time.sleep(0.20)
            placement_settled = canvas_signature(preview, step=3)
            assert any(frame != placement_settled for frame in placement_frames), \
                "placing the selected item should replay the preview spring feedback"
            piece, = json.loads(world.read_text())["pieces"]
            assert piece["style"] == "voxel-block-stone", piece
            press("Select")
            press("Center")
            scene = canvas("Isometric voxel world")
            def scene_pixels():
                return canvas_signature(scene)

            fitted_pixels = scene_pixels()
            press("Zoom in")
            button_zoom_pixels = scene_pixels()
            assert button_zoom_pixels != fitted_pixels, "Zoom in should change the rendered scene scale"
            press("Center")
            assert scene_pixels() == fitted_pixels, "Center should restore the fitted scene view"
            request(f"/canvas/{scene['canvas']}/scroll", "POST", dx=0, dy=-1)
            wheel_zoom_pixels = scene_pixels()
            assert wheel_zoom_pixels != fitted_pixels, "wheel input should zoom the rendered scene"
            press("Center")
            assert scene_pixels() == fitted_pixels, "Center should restore the view after wheel zoom"
            x = scene["w"] / 2
            # The centred block's top face is 11 pixels above the camera pivot at fit zoom.
            y = scene["h"] * 0.53 - 11
            pointer(scene, "click", x, y)
            with subprocess.Popen([*sender, "place", "rock", "at", "9,0,-4"],
                                  stdout=subprocess.PIPE, text=True) as placement:
                with subprocess.Popen([*sender, "place", "block-planks", "at", "11,0,-4"],
                                      stdout=subprocess.PIPE, text=True) as second_placement:
                    deadline = time.monotonic() + 2
                    while len(list(queue.glob("*.request.json"))) < 2 and time.monotonic() < deadline:
                        time.sleep(0.025)
                    # Several command timer intervals pass with the pointer held down.
                    time.sleep(0.18)
                    assert len(list(queue.glob("*.request.json"))) == 2, \
                        "concurrent live placements should wait for the active drag"
                    pointer(scene, "move", x + 88, y)
                    pointer(scene, "release", x + 88, y)
                    press("Raise")
                    reply, _ = placement.communicate(timeout=5)
                    second_reply, _ = second_placement.communicate(timeout=5)
                    assert placement.returncode == 0, reply
                    assert second_placement.returncode == 0, second_reply
            placed = json.loads(reply)
            second_placed = json.loads(second_reply)
            assert placed["value"] and placed["saved"] and not placed["error"], placed
            assert second_placed["value"] and second_placed["saved"] and \
                not second_placed["error"], second_placed
            pieces = json.loads(world.read_text())["pieces"]
            dragged = next(p for p in pieces if p["id"] == piece["id"])
            rock = next(p for p in pieces if p["id"] == placed["value"])
            planks = next(p for p in pieces if p["id"] == second_placed["value"])
            assert abs(dragged["x"] - piece["x"] - 1) < 0.001, (piece, dragged)
            assert abs(dragged["z"] - piece["z"] + 1) < 0.001, dragged
            assert (rock["id"], rock["style"], rock["x"], rock["y"], rock["z"]) == (
                placed["value"], "voxel-block-stone", 9, 0, -4
            ), rock
            assert (planks["id"], planks["style"], planks["x"], planks["y"], planks["z"]) == (
                second_placed["value"], "voxel-block-planks", 11, 0, -4
            ), planks
            press("Lower")
            lowered = json.loads(world.read_text())["pieces"]
            first_piece = next(item for item in lowered if item["id"] == dragged["id"])
            assert first_piece["y"] == 0 and first_piece["bottom"] == 0, first_piece
            press("Lower")
            still_grounded = next(item for item in json.loads(world.read_text())["pieces"]
                                  if item["id"] == dragged["id"])
            assert still_grounded["y"] == 0 and still_grounded["bottom"] == 0, still_grounded
            press("Raise")
            duplicate = subprocess.run([*sender, "place rock at 9,0,-4"], timeout=5,
                                       check=False, capture_output=True, text=True)
            assert duplicate.returncode == 0, duplicate
            duplicate_result = json.loads(duplicate.stdout)
            assert duplicate_result["value"] and duplicate_result["saved"] and not duplicate_result["error"], duplicate_result
            overlaps = [p for p in json.loads(world.read_text())["pieces"]
                        if (p["x"], p["y"], p["z"]) == (9, 0, -4)]
            assert len(overlaps) == 2, overlaps
            removed = subprocess.run([*sender, "remove", duplicate_result["value"]], timeout=5,
                                     check=False, capture_output=True, text=True)
            assert removed.returncode == 0, removed
            remaining_overlap = [p for p in json.loads(world.read_text())["pieces"]
                                 if (p["x"], p["y"], p["z"]) == (9, 0, -4)]
            assert len(remaining_overlap) == 1, remaining_overlap
            # Separate clients may issue gameplay edits while the UI stays
            # interactive. Both requests must be claimed once and persisted.
            with ThreadPoolExecutor(max_workers=2) as commands:
                east = commands.submit(subprocess.run,
                    [*sender, "place", "rock", "at", "16,0,-4"],
                    timeout=5, check=False, capture_output=True, text=True)
                west = commands.submit(subprocess.run,
                    [*sender, "place", "block-planks", "at", "20,0,-4"],
                    timeout=5, check=False, capture_output=True, text=True)
                # Keep experimenting through AetherUiDriver while the
                # independent command clients are waiting for the UI timer.
                # These view-only actions should interleave with world edits
                # without losing either command or changing its coordinates.
                press("Zoom out")
                press("Center")
                concurrent = [east.result(), west.result()]
            replies = [json.loads(result.stdout) for result in concurrent]
            assert all(result.returncode == 0 and reply["value"] and reply["saved"] and
                       not reply["error"] for result, reply in zip(concurrent, replies)), concurrent
            state = json.loads(world.read_text())["pieces"]
            for style, position in (("voxel-block-stone", (16, 0, -4)),
                                    ("voxel-block-planks", (20, 0, -4))):
                assert any((p["style"], p["x"], p["y"], p["z"]) ==
                           (style, *position) for p in state), (style, position, state)
            rejected = subprocess.run([*sender, "place rock at 100001,0,0"], timeout=5,
                                      check=False, capture_output=True, text=True)
            assert rejected.returncode == 1 and json.loads(rejected.stdout)["error"], rejected
            press("Turn right")
            press("Larger")
            press("Lock / unlock")
            locked = world.read_bytes()
            press("Larger")
            assert world.read_bytes() == locked, "the Larger action must not resize a locked piece"
            press("Remove")
            assert world.read_bytes() == locked
            piece, = [p for p in json.loads(locked)["pieces"] if p["id"] == dragged["id"]]
            assert (piece["y"], piece["bottom"], piece["rotation"], piece["size"],
                    piece["locked"]) == (1, 8 * 3.6 / 28, 1, 1.125, True), piece

            legacy = directory / "Quickshell world + copy.json"
            imported = directory / "editable world.json"
            legacy_text = json.dumps(dict(animationLevel="none", widgets=[
                dict(id="ground", style="voxel-block-grass", screen="Built-in",
                     x=116.25, y=217, scale=3.6),
                dict(id="adjacent", style="voxel-block-stone", screen="Built-in",
                     x=152.25, y=235, scale=3.6),
                dict(id="time", style="voxel-clock", screen="External",
                     x=455, y=160, scale=1),
            ])).encode()
            legacy.write_bytes(legacy_text)
            if visible_gameplay:
                native_import = directory / "imported-native.json"
                native_import.write_text(json.dumps({
                    "version": 3,
                    "animationLevel": "none",
                    "activeScreen": "Built-in",
                    "screens": ["Built-in", "External"],
                    "pieces": [
                        {"id": "ground", "style": "voxel-block-grass", "screen": "Built-in",
                         "x": 0, "y": 0, "z": 0, "bottom": 0, "rotation": 0,
                         "size": 1, "locked": False},
                        {"id": "adjacent", "style": "voxel-block-stone", "screen": "Built-in",
                         "x": 1, "y": 0, "z": 0, "bottom": 0, "rotation": 0,
                         "size": 1, "locked": False},
                        {"id": "time", "style": "voxel-clock", "screen": "External",
                         "x": 0, "y": 0, "z": 0, "bottom": 0, "rotation": 0,
                         "size": 1, "locked": False},
                    ],
                }))
                answer("open", native_import)
                imported.symlink_to(world)
            else:
                answer("open", legacy)
                answer("save", legacy)
                press("Open world…")
                assert world.read_bytes() == locked and legacy.read_bytes() == legacy_text
                answer("open", legacy)
                answer("save", imported)
                press("Open world…")
                assert legacy.read_bytes() == legacy_text
                converted = json.loads(imported.read_text())
                assert [(p["id"], p["screen"]) for p in converted["pieces"]] == [
                    ("ground", "Built-in"), ("adjacent", "Built-in"), ("time", "External")
                ]
                grass, adjacent, _ = converted["pieces"]
                assert abs(adjacent["x"] - grass["x"] - 1) < 0.000001, converted
                assert abs(adjacent["z"] - grass["z"]) < 0.000001, converted
            press("Next world")
            choose_category("Settings")
            assert not canvas("Catalog preview")["visible"]
            setting_text = [item.get("text", "") for item in request("/widgets")]
            assert any("Off · freeze ambient animation; clock still updates" in text
                       for text in setting_text), setting_text
            initial_scale = int(override_scale or "3")
            scale_labels = {1: "1× · fastest", 2: "2× · balanced", 3: "3× · smoothest"}
            assert any(scale_labels[initial_scale] in text for text in setting_text), setting_text
            next_scale = 3 if initial_scale == 1 else 1
            press(f"{next_scale}×")
            setting_text = [item.get("text", "") for item in request("/widgets")]
            assert any(scale_labels[next_scale] in text for text in setting_text), setting_text
            assert json.loads((directory / "settings.json").read_text()) == {"renderScale": next_scale}
            press("2×")
            setting_text = [item.get("text", "") for item in request("/widgets")]
            assert any("2× · balanced" in text for text in setting_text), setting_text
            assert json.loads((directory / "settings.json").read_text()) == {"renderScale": 2}
            if override_scale:
                print("AetherUiDriver confirmed VOXEL_RENDER_SCALE overrides the saved render-quality preference.")
            press("Low")
            setting_text = [item.get("text", "") for item in request("/widgets")]
            assert any("Low · wildlife, lanterns, fountains, and fire" in text
                       for text in setting_text), setting_text
            choose_category("Blocks")
            assert canvas("Catalog preview")["visible"]
            converted = json.loads(imported.read_text())
            assert (converted["activeScreen"], converted["animationLevel"]) == ("External", "low")
            if not visible_gameplay:
                assert [event["answer"] for event in request("/prompts")] == [
                    path_for_app(path) for path in (legacy, legacy, legacy, imported)
                ]

            cleared_screens = gameplay("clear")
            assert cleared_screens["saved"] and cleared_screens["value"], cleared_screens
            empty_worlds = json.loads(imported.read_text())
            assert empty_worlds["pieces"] == [] and \
                empty_worlds["screens"] == ["Built-in", "External"] and \
                empty_worlds["activeScreen"] == "External", empty_worlds
            press("Next world")
            assert any(item.get("text") == "World: Built-in" for item in request("/widgets")), \
                "an empty imported screen must remain reachable after clearing its pieces"
            placed_in_empty = gameplay("place", "rock", "at", "4,0,4")
            assert placed_in_empty["saved"] and placed_in_empty["value"], placed_in_empty
            worlds_after_place = json.loads(imported.read_text())
            assert len(worlds_after_place["pieces"]) == 1 and \
                worlds_after_place["pieces"][0]["screen"] == "Built-in" and \
                worlds_after_place["screens"] == ["Built-in", "External"], worlds_after_place
            press("Next world")
            assert any(item.get("text") == "World: External" for item in request("/widgets")), \
                "the other empty imported screen must stay reachable after a new placement"
            press("Next world")
            assert any(item.get("text") == "World: Built-in" for item in request("/widgets")), \
                "the newly populated screen must remain in the original screen order"
            print("AetherUiDriver retained empty imported screens through clear, placement, and save.")

            habitat = directory / "wildlife-habitat.json"
            habitat.write_text(json.dumps(dict(version=2, activeScreen="Built-in",
                animationLevel="low", pieces=[
                    dict(id="patrol-grass-a", style="voxel-block-grass",
                         screen="Built-in", x=0, y=0, z=0, bottom=0, size=1),
                    dict(id="patrol-grass-b", style="voxel-block-grass",
                         screen="Built-in", x=1, y=0, z=0, bottom=0, size=1),
                    dict(id="patrol-chicken", style="voxel-animal-chicken",
                         screen="Built-in", x=0, y=1, z=0, bottom=1, size=1),
                ])))
            answer("open", habitat)
            press("Open world…")
            press("Center")
            animal_deadline = time.monotonic() + 15
            animal = None
            while time.monotonic() < animal_deadline:
                result = gameplay("animal", "patrol-chicken")
                animal = result["value"]
                if animal and animal["walking"] and animal["progress"] < 0.25:
                    break
                time.sleep(0.05)
            assert animal and animal["walking"], \
                f"the live chicken should expose an active hop after the habitat loads: {animal}"
            progress_before_selection = animal["progress"]
            selection = gameplay("select", "patrol-chicken")
            assert selection["value"] and not selection["error"], selection
            time.sleep(0.15)
            after_selection = gameplay("animal", "patrol-chicken")["value"]
            assert after_selection["walking"] and \
                after_selection["progress"] > progress_before_selection + 0.03, after_selection
            print("AetherUiDriver confirmed selection preserves a live wildlife hop.")

            if scripted_world is not None and not visible_gameplay:
                original = scripted_world.read_bytes()
                initial = json.loads(original)
                answer("open", scripted_world)
                press("Open world…")
                copy = directory / "scripted-copy.json"
                answer("save", copy)
                press("Save As…")
                assert json.loads(copy.read_text()) == initial

                grass, stone, oak = initial["pieces"]
                assert grass["locked"] and not stone["locked"], initial
                subprocess.run([*sender, "select", stone["id"], "island"], check=True,
                               timeout=5, capture_output=True, text=True)
                press("Raise")
                press("Turn left")

                def pose(piece):
                    return tuple(piece[k] for k in ("id", "x", "y", "z", "bottom", "rotation", "locked"))

                edited = json.loads(copy.read_text())
                raised_grass, raised_stone, distant_oak = edited["pieces"]
                # The Rexx fixture starts at rotation 1; this UI turn-left
                # brings both island members back to rotation 0.
                assert pose(raised_grass) == (grass["id"], 0, 2, 0, 2, 0, True), raised_grass
                assert pose(raised_stone) == (stone["id"], 1, 2, 0, 2, 0, False), raised_stone
                assert distant_oak == oak and scripted_world.read_bytes() == original

                answer("open", copy)
                press("Open world…")
                reloaded = subprocess.check_output([*sender, "state"], timeout=5, text=True)
                assert json.loads(reloaded)["value"] == edited
                print("AetherUIDriver moved and rotated a locked island member, preserving its lock and reload state.")

            handle_world = directory / "handles.json"
            handle_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="handle-test", style="voxel-block-grass", x=0, y=0, z=0, bottom=0, size=1),
            ])))
            answer("open", handle_world)
            press("Open world…")
            scene = canvas("Isometric voxel world")
            cx = scene["w"] / 2
            cy = scene["h"] * 0.53
            pointer(scene, "click", cx, cy - 11)
            pointer(scene, "release", cx, cy - 11)
            # The selected block's source-matched top-row handles put
            # counter-clockwise and clockwise rotation at these positions.
            turn_left_x, turn_right_x, turn_y = cx + 6, cx + 29, cy - 41
            pointer(scene, "click", turn_right_x, turn_y)
            pointer(scene, "release", turn_right_x, turn_y)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert block["rotation"] == 1, "the in-scene clockwise handle should turn one quarter"
            pointer(scene, "click", turn_left_x, turn_y)
            pointer(scene, "release", turn_left_x, turn_y)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert block["rotation"] == 0, "the in-scene counter-clockwise handle should reverse the turn"
            # At fit the selected block spans 44 pixels either side of its
            # centre. The control sits just outside the port's 8 px control bounds.
            raise_x, raise_y = cx - 52, cy - 41
            pixel = request(f"/canvas/{scene['canvas']}/pixel", x=round(raise_x), y=round(raise_y))["pixel"]
            assert (pixel >> 16) & 255 > 180, (raise_x, raise_y, hex(pixel & 0xffffffff))
            pointer(scene, "click", raise_x, raise_y)
            pointer(scene, "release", raise_x, raise_y)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert (block["y"], block["bottom"]) == (1, 8 * 3.6 / 28), block

            press("Center")
            resize_x, resize_y = cx + 52, cy + 63
            pointer(scene, "click", resize_x, resize_y)
            pointer(scene, "move", resize_x + 18, resize_y)
            pointer(scene, "release", resize_x + 18, resize_y)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert abs(block["size"] - 1.1) < 0.001, block
            expected_center_x = (76 - 68) * 0.5 / 28
            expected_anchor_y = (76 - 68) * (1.7 / 2.4) / 28
            assert abs(block["x"] - (expected_center_x * 0.5 - expected_anchor_y)) < 0.001 and \
                abs(block["z"] - (-expected_center_x * 0.5 - expected_anchor_y)) < 0.001, block

            press("Center")
            vertical_resize_x, vertical_resize_y = cx + 57.2, cy + 69.3
            pointer(scene, "click", vertical_resize_x, vertical_resize_y)
            pointer(scene, "move", vertical_resize_x, vertical_resize_y + 18)
            pointer(scene, "release", vertical_resize_x, vertical_resize_y + 18)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert abs(block["size"] - 1.21) < 0.001, \
                "vertical resize movement should add to the QML's diagonal scale gesture"

            # Keep the resize pointer on the source-matched bottom-right handle
            # as the card grows, then drag beyond each limit. The card anchor
            # remains centered after Center, so its handle follows these source
            # pixel dimensions at the fitted view scale.
            press("Center")
            max_handle_x = cx + 44 * block["size"] + 8
            max_handle_y = cy + 63 * block["size"]
            pointer(scene, "click", max_handle_x, max_handle_y)
            pointer(scene, "move", max_handle_x + 120, max_handle_y + 120)
            pointer(scene, "release", max_handle_x + 120, max_handle_y + 120)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert abs(block["size"] - 5 / 3.6) < 0.001, \
                "a resize drag past QML's upper scale limit should clamp to 5.0"

            press("Center")
            min_handle_x = cx + 44 * block["size"] + 8
            min_handle_y = cy + 63 * block["size"]
            pointer(scene, "click", min_handle_x, min_handle_y)
            pointer(scene, "move", min_handle_x - 200, min_handle_y - 160)
            pointer(scene, "release", min_handle_x - 200, min_handle_y - 160)
            block, = json.loads(handle_world.read_text())["pieces"]
            assert abs(block["size"] - 0.6 / 3.6) < 0.001, \
                "a resize drag past QML's lower scale limit should clamp to 0.6"

            remove_world = directory / "remove-handle.json"
            remove_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="remove-handle", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", remove_world)
            press("Open world…")
            press("Center")
            pointer(scene, "click", cx, cy - 11)
            pointer(scene, "release", cx, cy - 11)
            remove_x, remove_y = cx + 52, cy - 41
            pointer(scene, "click", remove_x, remove_y)
            pointer(scene, "release", remove_x, remove_y)
            assert json.loads(remove_world.read_text())["pieces"] == []

            settle_world = directory / "resize-settle.json"
            settle_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="settle-support", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
                dict(id="settle-moving", style="voxel-block-stone", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", settle_world)
            press("Open world…")
            press("Center")
            press("Select")
            pointer(scene, "click", cx, cy - 11)
            pointer(scene, "release", cx, cy - 11)
            pointer(scene, "click", cx + 52, cy + 63)
            pointer(scene, "move", cx + 70, cy + 63)
            pointer(scene, "release", cx + 70, cy + 63)
            # The 180 ms OutBack pulse can finish while a full-canvas Win32
            # readback is still replaying the scene. Probe a few pixels just
            # outside the settled block bounds instead.
            snap_point = (round(cx), round(cy - 78))

            def snap_pixel():
                return request(f"/canvas/{scene['canvas']}/pixel", x=snap_point[0],
                               y=snap_point[1], w=scene["w"], h=scene["h"])["pixel"]

            snap_frames = []
            for _ in range(16):
                snap_frames.append(snap_pixel())
                time.sleep(0.01)
            settled = json.loads(settle_world.read_text())["pieces"]
            resized, = [item for item in settled if item["id"] == "settle-moving"]
            assert abs(resized["size"] - 1.0) < 0.001 and resized["y"] == 1 and \
                abs(resized["bottom"] - 1.0) < 0.001, resized
            time.sleep(0.22)
            settled_pixel = snap_pixel()
            assert any(frame != settled_pixel for frame in snap_frames), \
                "a snap should animate through its QML OutBack scale"

            side_snap_world = directory / "side-snap-opposite.json"
            side_snap_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="side-support", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
                dict(id="side-moving", style="voxel-block-stone", x=2, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", side_snap_world)
            press("Open world…")
            press("Select")
            press("Center")
            # At fit zoom 44, the moving block starts at (+44,+22) relative
            # to the viewport center. Dragging to (-88,0) projects onto the
            # support's opposite z-side slot, which covers the QML's lower
            # left isometric neighbor.
            pointer(scene, "click", cx + 44, cy + 22)
            pointer(scene, "move", cx - 88, cy)
            pointer(scene, "release", cx - 88, cy)
            side_pieces = json.loads(side_snap_world.read_text())["pieces"]
            side_moving, = [item for item in side_pieces if item["id"] == "side-moving"]
            assert (round(side_moving["x"], 4), side_moving["y"],
                    round(side_moving["z"], 4), side_moving["bottom"]) == (0, 0, 1, 0), side_moving

            scaled_top_world = directory / "scaled-top-snap.json"
            scaled_top_world.write_text(json.dumps(dict(
                version=2, sourceUiScale=1.25, animationLevel="none", pieces=[
                    dict(id="scaled-top-support", style="voxel-block-grass", x=0, y=0, z=0,
                         bottom=0, size=1.25),
                    dict(id="scaled-top-moving", style="voxel-block-stone", x=4, y=0, z=0,
                         bottom=0, size=1),
                ])))
            answer("open", scaled_top_world)
            press("Open world…")
            press("Select")
            press("Center")
            scene = canvas("Isometric voxel world")
            # Reproduce diorama.fit's bounds and orthographic projection so
            # the drag ends at the resized support's exact QML top slot.
            view_w, view_h = scene["w"], scene["h"]
            left, right = -1.625, 5.3
            top, bottom = -2.5, 2.5
            zoom = min(44, (view_w - 50) / (right - left),
                       (view_h - 50) / (bottom - top))
            sx = view_w * 0.5 - (left + right) * 0.5 * zoom
            sy = view_h * 0.53 - (top + bottom) * 0.5 * zoom
            click_x, click_y = sx + 4 * zoom, sy + 1.5 * zoom
            drag_x, drag_y = sx, sy - (0.5 + 46 / 36) * zoom
            pointer(scene, "click", click_x, click_y)
            pointer(scene, "move", drag_x, drag_y)
            pointer(scene, "release", drag_x, drag_y)
            scaled_top_pieces = json.loads(scaled_top_world.read_text())["pieces"]
            scaled_top_moving = next(item for item in scaled_top_pieces
                                     if item["id"] == "scaled-top-moving")
            assert (round(scaled_top_moving["x"], 4), scaled_top_moving["y"],
                    round(scaled_top_moving["z"], 4),
                    round(scaled_top_moving["bottom"], 4),
                    round(scaled_top_moving["size"], 4)) == (0, 1, 0, round(46 / 36, 4), 1.25), \
                scaled_top_moving
            print("AetherUiDriver snapped a dragged block to the QML-rounded scaled top slot.")

            answer("open", settle_world)
            press("Open world…")
            press("Center")
            selected = subprocess.run([*sender, "select", "settle-moving"], timeout=5,
                                      check=True, capture_output=True, text=True)
            assert json.loads(selected.stdout)["value"], selected.stdout
            turn_points = [(round(cx + dx), round(cy + dy))
                           for dx, dy in ((-45, -11), (45, -11), (0, -53))]
            before_turn = [request(f"/canvas/{scene['canvas']}/pixel", x=x, y=y,
                                   w=scene["w"], h=scene["h"])["pixel"]
                           for x, y in turn_points]
            press("Turn right")
            # The click callback can return before GTK/Win32 paints its first
            # animation frame. Poll during the 120 ms source pulse so a slow
            # backend does not turn that scheduling delay into a false fail.
            turn_pulse = before_turn
            pulse_deadline = time.monotonic() + 0.18
            while turn_pulse == before_turn and time.monotonic() < pulse_deadline:
                time.sleep(0.015)
                turn_pulse = [request(f"/canvas/{scene['canvas']}/pixel", x=x, y=y,
                                      w=scene["w"], h=scene["h"])["pixel"]
                              for x, y in turn_points]
            time.sleep(0.20)
            after_turn = [request(f"/canvas/{scene['canvas']}/pixel", x=x, y=y,
                                  w=scene["w"], h=scene["h"])["pixel"]
                          for x, y in turn_points]
            turned_piece = next(item for item in json.loads(settle_world.read_text())["pieces"]
                                if item["id"] == "settle-moving")
            assert before_turn == after_turn and turned_piece["rotation"] == 1, \
                ("rotation pulse/final frame mismatch", turn_pulse == before_turn,
                 before_turn == after_turn, turned_piece)
            # At 1× the short bounce can quantize to the same sampled pixels;
            # still verify the final pose there, and require the visible pulse
            # at the higher sampling scales.
            if os.environ.get("VOXEL_TEST_RENDER_SCALE", "3") != "1":
                assert turn_pulse != before_turn, \
                    ("the rotation bounce should produce a visible intermediate frame at 2× or 3×",
                     turn_pulse, before_turn)

            cloud_world = directory / "cloud-turn.json"
            cloud_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="turn-cloud", style="voxel-cloud", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", cloud_world)
            press("Open world…")
            press("Center")
            selected = subprocess.run([*sender, "select", "turn-cloud"], timeout=5,
                                      check=True, capture_output=True, text=True)
            assert json.loads(selected.stdout)["value"], selected.stdout
            cloud_before = canvas_signature(scene, step=2)
            press("Turn right")
            cloud_after = canvas_signature(scene, step=2)
            cloud_piece, = json.loads(cloud_world.read_text())["pieces"]
            assert cloud_before != cloud_after and cloud_piece["rotation"] == 1, \
                "an imported cloud rotates its drawing in screen space"

            prop_turn_world = directory / "prop-turn.json"
            prop_styles = ("bench", "lamp", "fountain", "campfire", "flowers",
                           "fence", "bridge", "stepping-stones")
            prop_pieces = []
            for index, style in enumerate(prop_styles):
                column, row = index % 4, index // 4
                prop_pieces.append(dict(
                    id=f"turn-{style}", style=f"voxel-prop-{style}",
                    x=(column - 1.5) * 2.5, y=0, z=(row - 0.5) * 2.5,
                    bottom=0, size=1,
                ))
            prop_turn_world.write_text(json.dumps(dict(
                version=2, animationLevel="none", pieces=prop_pieces,
            )))
            answer("open", prop_turn_world)
            press("Open world…")
            press("Center")
            for style in prop_styles:
                piece_id = f"turn-{style}"
                selected = subprocess.run([*sender, "select", piece_id], timeout=5,
                                          check=True, capture_output=True, text=True)
                assert json.loads(selected.stdout)["value"], selected.stdout
                prop_before = canvas_signature(scene, step=2)
                press("Turn right")
                prop_after = canvas_signature(scene, step=2)
                prop_piece = next(item for item in json.loads(prop_turn_world.read_text())["pieces"]
                                  if item["id"] == piece_id)
                assert prop_before != prop_after and prop_piece["rotation"] == 1, \
                    (f"quarter-turn should rotate {style} geometry and save its facing", prop_piece)

            group_turn_world = directory / "group-turn.json"
            group_turn_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="group-turn-block", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
                dict(id="group-turn-bench", style="voxel-prop-bench", x=0, y=0, z=0,
                     bottom=0, size=1),
                dict(id="group-turn-cloud", style="voxel-cloud", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", group_turn_world)
            press("Open world…")
            press("Center")
            selected = subprocess.run([*sender, "select", "group-turn-block", "island"], timeout=5,
                                      check=True, capture_output=True, text=True)
            assert json.loads(selected.stdout)["value"], selected.stdout
            group_before = canvas_signature(scene, step=2)
            press("Turn right")
            group_after = canvas_signature(scene, step=2)
            group_turned = json.loads(group_turn_world.read_text())["pieces"]
            assert all(piece["rotation"] == 1 for piece in group_turned), group_turned
            assert group_before != group_after, \
                "turning an island rotates member props and clouds as well as their saved angles"

            scaled_turn_world = directory / "scaled-turn.json"
            scaled_turn_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="scaled-turn-support", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1.25),
                dict(id="scaled-turn-top", style="voxel-block-stone", x=0, y=1, z=0,
                     bottom=1.25, size=1),
            ])))
            answer("open", scaled_turn_world)
            press("Open world…")
            selected = subprocess.run([*sender, "select", "scaled-turn-top", "island"], timeout=5,
                                      check=True, capture_output=True, text=True)
            assert json.loads(selected.stdout)["value"], selected.stdout
            press("Turn right")
            scaled_turned = json.loads(scaled_turn_world.read_text())["pieces"]
            assert [(round(piece["x"], 6), round(piece["z"], 6)) for piece in scaled_turned] == [
                (round(-15 / 56, 6), round(-1 / 56, 6)),
                (round(13 / 56, 6), round(-1 / 56, 6))
            ], scaled_turned
            print("AetherUiDriver preserved QML's pixel-rounded rotation for a mixed-scale vertical island.")

            vertical_island = directory / "vertical-island.json"
            vertical_island.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="stack-support", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
                dict(id="stack-tree", style="voxel-tree-oak", x=0, y=1, z=0,
                     bottom=1, size=1),
                dict(id="upper-tree", style="voxel-tree-oak", x=0, y=2, z=0,
                     bottom=2, size=1),
                dict(id="separate-tree", style="voxel-tree-oak", x=0, y=4, z=0,
                     bottom=4, size=1),
            ])))
            answer("open", vertical_island)
            press("Open world…")
            selected = gameplay("select", "stack-support", "island")
            assert selected["value"], selected
            press("Raise")
            raised = json.loads(vertical_island.read_text())["pieces"]
            assert [(piece["id"], piece["y"], piece["bottom"]) for piece in raised] == [
                ("stack-support", 1, 8 * 3.6 / 28),
                ("stack-tree", 2, 1 + 8 * 3.6 / 28),
                ("upper-tree", 3, 2 + 8 * 3.6 / 28),
                ("separate-tree", 4, 4)
            ], raised
            print("AetherUiDriver raised a transitive two-level island and left a tree beyond its elevation gap.")

            edge_turn_world = directory / "edge-turn.json"
            edge_turn_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id=f"edge-turn-{i}", style="voxel-block-grass", x=i, y=0, z=i,
                     bottom=0, size=1)
                for i in range(13)
            ])))
            answer("open", edge_turn_world)
            press("Open world…")
            press("Center")
            selected = subprocess.run([*sender, "select", "edge-turn-0", "island"], timeout=5,
                                      check=True, capture_output=True, text=True)
            assert json.loads(selected.stdout)["value"], selected.stdout
            press("Turn right")
            edge_turned = json.loads(edge_turn_world.read_text())["pieces"]
            expected_rotation = [(12 - i, i) for i in range(13)]
            actual_rotation = [(round(piece["x"], 4), round(piece["z"], 4))
                               for piece in edge_turned]
            assert actual_rotation != expected_rotation, \
                "an island turn near the viewport edge should clamp its off-screen members"
            assert all(piece["rotation"] == 1 for piece in edge_turned), edge_turned

            clamp_world = directory / "clamp-world.json"
            clamp_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="edge-grass", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", clamp_world)
            press("Open world…")
            press("Center")
            press("Select")
            pointer(scene, "click", cx, cy - 11)
            pointer(scene, "move", scene["w"] + 300, cy - 11)
            pointer(scene, "release", scene["w"] + 300, cy - 11)
            clamped, = json.loads(clamp_world.read_text())["pieces"]
            assert abs(clamped["x"] - clamped["z"]) < 10.0, clamped

            bounds_world = directory / "bounds-drag.json"
            bounds_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="bounds-grass", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", bounds_world)
            press("Open world…")
            # This point is inside the source's 2.4-unit square Item but past
            # the rendered cube's horizontal extent; dragging still moves it.
            pointer(scene, "click", cx + 50, cy - 30)
            pointer(scene, "move", cx + 90, cy - 30)
            pointer(scene, "release", cx + 90, cy - 30)
            dragged, = json.loads(bounds_world.read_text())["pieces"]
            assert abs(dragged["x"]) + abs(dragged["z"]) > 0.1, dragged

            border_world = directory / "island-border.json"
            border_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="border-grass", style="voxel-block-grass", x=0, y=0, z=0, bottom=0, size=1),
                dict(id="border-stone", style="voxel-block-stone", x=1, y=0, z=0, bottom=0,
                     size=1, locked=True),
            ])))
            answer("open", border_world)
            press("Open world…")
            press("Island")
            pointer(scene, "click", cx - 22, cy - 22)
            pointer(scene, "release", cx - 22, cy - 22)
            pointer(scene, "click", cx, cy + 74)
            pointer(scene, "move", cx + 88, cy + 74)
            pointer(scene, "release", cx + 88, cy + 74)
            moved = json.loads(border_world.read_text())["pieces"]
            assert [(round(p["x"], 4), round(p["z"], 4)) for p in moved] == [(1, -1), (2, -1)], moved
            press("Center")
            pointer(scene, "click", cx + 51, cy - 52)
            pointer(scene, "release", cx + 51, cy - 52)
            turned = json.loads(border_world.read_text())["pieces"]
            assert [(round(p["x"], 4), round(p["z"], 4), p["rotation"]) for p in turned] == [
                (1.5, -1.5, 1), (1.5, -0.5, 1)
            ], turned
            assert turned[1]["locked"] is True, turned
            press("Center")
            pointer(scene, "click", cx + 74, cy - 52)
            pointer(scene, "release", cx + 74, cy - 52)
            assert json.loads(border_world.read_text())["pieces"] == []

            hover_world = directory / "hover.json"
            hover_fixture = json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="hover-grass", style="voxel-block-grass", x=0, y=0, z=0, bottom=0, size=1),
                dict(id="hover-stone", style="voxel-block-stone", x=1, y=0, z=0, bottom=0, size=1),
            ]))
            hover_world.write_text(hover_fixture)
            answer("open", hover_world)
            press("Open world…")
            raise_x, raise_y = cx - 74, cy - 52

            def handle_visible(x, y):
                for dy in (0, -2, 2):
                    for dx in (0, -2, 2):
                        pixel = request(f"/canvas/{scene['canvas']}/pixel", x=round(x) + dx, y=round(y) + dy,
                                        w=scene["w"], h=scene["h"])["pixel"]
                        r, g, b = ((pixel >> shift) & 255 for shift in (16, 8, 0))
                        if r > 180 and ((g > 180 and b > 150) or
                                        (r > g * 1.4 and b > g * 1.2)):
                            return True
                return False

            assert not handle_visible(raise_x, raise_y)
            # The card's rectangular Item bounds include transparent corners
            # beyond the isometric mesh. QML still starts hover there.
            pointer(scene, "move", cx + 50, cy - 30)
            deadline = time.monotonic() + 0.35
            while not handle_visible(cx + 100, cy - 78):
                assert time.monotonic() < deadline, "connected-island controls did not fade in"
                time.sleep(0.02)
            assert handle_visible(cx + 100, cy - 78), "transparent card margins should retain QML hover hit bounds"
            pointer(scene, "move", cx - 22, cy - 22)
            deadline = time.monotonic() + 0.35
            while not handle_visible(raise_x, raise_y):
                assert time.monotonic() < deadline, "hover outline did not fade in"
                time.sleep(0.02)
            assert handle_visible(raise_x, raise_y), "hover should show Raise without selecting the piece"
            assert handle_visible(cx + 100, cy - 78), "hover should show the connected island's controls"
            assert hover_world.read_text() == hover_fixture
            control_x, control_y = round(cx + 100), round(cy - 78)
            control_pixel = request(
                f"/canvas/{scene['canvas']}/pixel", x=control_x, y=control_y,
                w=scene["w"], h=scene["h"]
            )["pixel"]
            pointer(scene, "move", control_x, control_y)
            deadline = time.monotonic() + 0.4
            hot_pixel = control_pixel
            while hot_pixel == control_pixel and time.monotonic() < deadline:
                time.sleep(0.02)
                hot_pixel = request(
                    f"/canvas/{scene['canvas']}/pixel", x=control_x, y=control_y,
                    w=scene["w"], h=scene["h"]
                )["pixel"]
            assert control_pixel != hot_pixel, "hovered QML controls should tint their background and symbol"
            pointer(scene, "move", 40, 150)
            time.sleep(0.52)
            fading_pixels = canvas_signature(scene, anchor=(raise_x, raise_y))
            time.sleep(0.14)
            faded_pixels = canvas_signature(scene, anchor=(raise_x, raise_y))
            assert fading_pixels != faded_pixels, "hover controls should animate opacity on leave"
            deadline = time.monotonic() + 2
            while handle_visible(raise_x, raise_y):
                assert time.monotonic() < deadline, "hover controls stayed visible after the pointer left"
                time.sleep(0.05)
            pointer(scene, "move", cx - 22, cy - 22)
            pointer(scene, "move", raise_x, raise_y)
            deadline = time.monotonic() + 0.35
            while not handle_visible(raise_x, raise_y):
                assert time.monotonic() < deadline, "hover control did not fade back in"
                time.sleep(0.02)
            pointer(scene, "click", raise_x, raise_y)
            pointer(scene, "release", raise_x, raise_y)
            raised = json.loads(hover_world.read_text())["pieces"]
            assert [p["y"] for p in raised] == [1, 0], raised

            hover_island = directory / "hover-island.json"
            hover_island.write_text(hover_fixture)
            answer("open", hover_island)
            press("Open world…")
            pointer(scene, "move", cx - 22, cy - 22)
            pointer(scene, "move", cx, cy + 100)
            pointer(scene, "click", cx, cy + 100)
            pointer(scene, "move", cx + 88, cy + 100)
            pointer(scene, "release", cx + 88, cy + 100)
            moved = json.loads(hover_island.read_text())["pieces"]
            assert [(round(p["x"], 4), round(p["z"], 4)) for p in moved] == [(1, -1), (2, -1)], moved

            singleton_border = directory / "singleton-border.json"
            singleton_border.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="singleton-border-grass", style="voxel-block-grass",
                     x=0, y=0, z=0, bottom=0, size=1),
            ])))
            answer("open", singleton_border)
            press("Open world…")
            press("Center")
            pointer(scene, "move", cx - 22, cy - 22)
            deadline = time.monotonic() + 0.5
            singleton_action = (cx + 70, cy - 70)
            while not handle_visible(*singleton_action):
                assert time.monotonic() < deadline, \
                    ("a single QML card should show its surrounding island action row",
                     (cx, cy, singleton_action))
                time.sleep(0.02)
            pointer(scene, "click", cx, cy + 60)
            pointer(scene, "move", cx + 60, cy + 60)
            pointer(scene, "release", cx + 60, cy + 60)
            singleton = json.loads(singleton_border.read_text())["pieces"]
            assert len(singleton) == 1 and abs(singleton[0]["x"]) + abs(singleton[0]["z"]) > 0.1, singleton
            print("AetherUiDriver confirmed a singleton retains the QML island border and drag target.")

            right_click_world = directory / "right-click.json"
            right_click_world.write_text(json.dumps(dict(version=2, animationLevel="none", pieces=[
                dict(id="right-click-grass", style="voxel-block-grass", x=0, y=0, z=0,
                     bottom=0, size=1),
            ])))
            answer("open", right_click_world)
            press("Open world…")
            press("Center")
            pointer(scene, "click", cx, cy - 11)
            pointer(scene, "release", cx, cy - 11)
            assert handle_visible(cx - 52, cy - 41), "selecting a piece should show its handles"
            pointer(scene, "rightclick", 40, 150)
            assert not handle_visible(cx - 52, cy - 41), "right-clicking empty sky should clear selection"
            animated = subprocess.run([*sender, "animation", "high"], timeout=5,
                                      check=True, capture_output=True, text=True)
            animated_result = json.loads(animated.stdout)
            assert animated_result["value"] and animated_result["saved"] and not animated_result["error"], animated_result
            assert json.loads(right_click_world.read_text())["animationLevel"] == "high"
            cleared_profile = subprocess.run([*sender, "animation", "off"], timeout=5,
                                             check=True, capture_output=True, text=True)
            assert json.loads(cleared_profile.stdout)["saved"]
            cleared = subprocess.run([*sender, "clear"], timeout=5,
                                     check=True, capture_output=True, text=True)
            cleared_result = json.loads(cleared.stdout)
            assert cleared_result["value"] and cleared_result["saved"] and not cleared_result["error"], cleared_result
            assert json.loads(right_click_world.read_text())["pieces"] == []

            staging_world = directory / "staging-clearance.json"
            staging_world.write_text(json.dumps(dict(
                version=2, animationLevel="none", pieces=[],
            )))
            answer("open", staging_world)
            press("Open world…")
            choose_category("Blocks")
            press("Place in staging area")
            press("Place in staging area")
            staged = json.loads(staging_world.read_text())["pieces"]
            assert len(staged) == 2, staged
            first, second = staged
            dx = (first["x"] - first["z"]) - (second["x"] - second["z"])
            dy = ((first["x"] + first["z"]) - (second["x"] + second["z"])) * 0.5
            dy -= first["bottom"] - second["bottom"]
            assert (dx * dx + dy * dy) ** 0.5 * 44.0 >= 76.0, \
                ("staging should keep the original 76-pixel clearance", first, second)
            empty_staging = subprocess.run([*sender, "clear"], timeout=5,
                                           check=False, capture_output=True, text=True)
            assert empty_staging.returncode == 0 and json.loads(empty_staging.stdout)["saved"], \
                empty_staging
            staging_scene = canvas("Isometric voxel world")
            staging_size = (staging_scene["w"], staging_scene["h"])
            if visible_gameplay:
                # Xvfb has no window manager here, so top-level resizing cannot
                # reliably exercise the desktop's narrow-window fallback.
                print("Headless AetherUiDriver covers narrow-window staging clearance and full-ring fallback.")
            else:
                resize_window(450, 760)
                narrow_deadline = time.monotonic() + 3
                while time.monotonic() < narrow_deadline:
                    staging_scene = canvas("Isometric voxel world")
                    if staging_scene["w"] < 220:
                        break
                    time.sleep(0.05)
                if staging_scene["w"] < 220:
                    press("Place in staging area")
                    press("Place in staging area")
                    staged = json.loads(staging_world.read_text())["pieces"]
                    assert len(staged) == 2, staged
                    first, second = staged
                    assert (first["x"], first["y"], first["z"], first["bottom"]) == \
                        (second["x"], second["y"], second["z"], second["bottom"]), \
                        ("a full staging scan should fall back to the original origin", first, second)
                else:
                    assert sys.platform == "darwin", \
                        ("the narrow staging viewport should exclude every ring candidate", staging_scene)
                    print(f"AppKit kept the minimum scene viewport at {staging_scene['w']} px; "
                          "narrow-window staging fallback is covered on GTK and Win32.")
                resize_window(1140, 760)
                restore_staging_deadline = time.monotonic() + 3
                while time.monotonic() < restore_staging_deadline:
                    staging_scene = canvas("Isometric voxel world")
                    if (staging_scene["w"], staging_scene["h"]) == staging_size:
                        break
                    time.sleep(0.05)
                assert (staging_scene["w"], staging_scene["h"]) == staging_size, \
                    ("the staging check should restore the original window allocation",
                     staging_size, staging_scene)

            external_doc = dict(version=2, animationLevel="high", activeScreen="",
                                pieces=[dict(id="external-edit", style="voxel-block-water",
                                             screen="", x=4, y=0, z=-2, bottom=0,
                                             rotation=0, size=1, locked=False)])
            external_bytes = json.dumps(external_doc).encode()
            active_file = world if visible_gameplay else staging_world
            external_temp = active_file.with_suffix(".external.tmp")
            external_temp.write_bytes(external_bytes)
            external_temp.replace(active_file)

            def live_state():
                result = subprocess.run([*sender, "state"], timeout=5, check=False,
                                        capture_output=True, text=True)
                assert result.returncode == 0, result
                return json.loads(result.stdout)["value"]

            reload_deadline = time.monotonic() + 3
            reloaded_external = live_state()
            while time.monotonic() < reload_deadline:
                pieces = reloaded_external.get("pieces", [])
                if len(pieces) == 1 and pieces[0]["id"] == "external-edit":
                    break
                time.sleep(0.05)
                reloaded_external = live_state()
            assert reloaded_external["animationLevel"] == "high" and \
                [(p["id"], p["style"], p["x"], p["z"]) for p in reloaded_external["pieces"]] == [
                    ("external-edit", "voxel-block-water", 4, -2)], reloaded_external
            assert active_file.read_bytes() == external_bytes, \
                "observing an external edit should not rewrite its save file"

            invalid_bytes = b"{"
            external_temp.write_bytes(invalid_bytes)
            external_temp.replace(active_file)
            time.sleep(0.2)
            invalid_state = live_state()
            assert [(p["id"], p["style"]) for p in invalid_state["pieces"]] == [
                ("external-edit", "voxel-block-water")], invalid_state
            assert active_file.read_bytes() == invalid_bytes, \
                "a malformed external edit should be left untouched"

            active_file.unlink()
            if visible_gameplay and staging_world.is_symlink():
                staging_world.unlink()
            delete_deadline = time.monotonic() + 3
            cleared_external = live_state()
            while time.monotonic() < delete_deadline:
                if cleared_external.get("pieces") == []:
                    break
                time.sleep(0.05)
                cleared_external = live_state()
            assert cleared_external["pieces"] == [] and \
                cleared_external["animationLevel"] == "high", cleared_external

            drag_world = directory / "external-during-drag.json"
            drag_start = dict(version=2, animationLevel="none", activeScreen="", pieces=[
                dict(id="drag-start", style="voxel-block-grass", screen="", x=0,
                     y=0, z=0, bottom=0, rotation=0, size=1, locked=False),
            ])
            drag_world.write_text(json.dumps(drag_start))
            answer("open", drag_world)
            press("Open world…")
            press("Center")
            scene = canvas("Isometric voxel world")
            drag_x = scene["w"] / 2
            drag_y = scene["h"] * 0.53 - 11
            pointer(scene, "click", drag_x, drag_y)
            pointer(scene, "move", drag_x + 88, drag_y)
            drag_external = dict(version=2, animationLevel="high", activeScreen="", pieces=[
                dict(id="external-wins", style="voxel-block-gold", screen="", x=7,
                     y=0, z=-3, bottom=0, rotation=0, size=1, locked=False),
            ])
            drag_external_bytes = json.dumps(drag_external).encode()
            external_temp.write_bytes(drag_external_bytes)
            drag_target = world if visible_gameplay else drag_world
            external_temp.replace(drag_target)
            pointer(scene, "release", drag_x + 88, drag_y)
            drag_deadline = time.monotonic() + 3
            after_drag = live_state()
            while time.monotonic() < drag_deadline:
                pieces = after_drag.get("pieces", [])
                if len(pieces) == 1 and pieces[0]["id"] == "external-wins":
                    break
                time.sleep(0.05)
                after_drag = live_state()
            assert after_drag["animationLevel"] == "high" and \
                [(p["id"], p["style"], p["x"], p["z"]) for p in after_drag["pieces"]] == [
                    ("external-wins", "voxel-block-gold", 7, -3)], after_drag
            assert drag_world.read_bytes() == drag_external_bytes, \
                "releasing an active drag must not overwrite an external world edit"

            reset_world = directory / "reset-confirmation.json"
            reset_world.write_text(json.dumps(dict(version=2, animationLevel="high", pieces=[
                dict(id="keep-until-confirmed", style="voxel-block-stone", x=0, y=0,
                     z=0, bottom=0, size=1),
            ])))
            answer("open", reset_world)
            press("Open world…")
            choose_category("Settings")
            press("Off")
            assert json.loads(reset_world.read_text())["animationLevel"] == "none"
            before_reset = reset_world.read_bytes()
            press("Empty world")
            assert reset_world.read_bytes() == before_reset, \
                "the first Empty world click should only request confirmation"
            press("Empty world")
            empty = json.loads(reset_world.read_text())
            assert empty["pieces"] == [] and empty["animationLevel"] == "none", empty
            press("Starter island")
            assert json.loads(reset_world.read_text())["pieces"] == [], \
                "the first Starter island click should only request confirmation"
            press("Starter island")
            starter = json.loads(reset_world.read_text())
            assert len(starter["pieces"]) > 20 and starter["animationLevel"] == "none", starter

            split, = request("/widgets", type="splitview")
            split_result = request(f"/widget/{split['id']}/split_position",
                                   "POST", px=700)
            assert split_result["position"] == 700, split_result
            initial_scene = canvas("Isometric voxel world")
            split_deadline = time.monotonic() + 2
            while initial_scene["w"] != 700 and time.monotonic() < split_deadline:
                time.sleep(0.05)
                initial_scene = canvas("Isometric voxel world")
            assert initial_scene["w"] == 700, initial_scene
            time.sleep(0.25)
            initial_size = (initial_scene["w"], initial_scene["h"])
            if visible_gameplay:
                print("Headless AetherUiDriver covers split recovery when the outer window resizes.")
            else:
                resize_window(900, 640)
                resize_deadline = time.monotonic() + 3
                narrow_scene = initial_scene
                while time.monotonic() < resize_deadline:
                    widgets = request("/widgets")
                    narrow_scene = next(item for item in widgets
                                        if item.get("type") == "canvas" and
                                        item.get("a11y_name", "").startswith("Isometric voxel world"))
                    if (narrow_scene["w"], narrow_scene["h"]) != initial_size:
                        break
                    time.sleep(0.05)
                assert narrow_scene["w"] > 0 and narrow_scene["h"] > 0 and \
                    (narrow_scene["w"], narrow_scene["h"]) != initial_size, \
                    ("the scene canvas should follow a narrower window", initial_size, narrow_scene)
                for label in toolbar:
                    button, = request("/widgets", type="button", text=label)
                    assert button["visible"] and button["h"] > 0, (label, button)
                narrow_pixels = canvas_signature(narrow_scene)
                assert len(set(narrow_pixels)) > 1, \
                    "the resized scene canvas should still render the staged world"
                resize_window(1140, 760)
                restore_deadline = time.monotonic() + 3
                restored_scene = narrow_scene
                while time.monotonic() < restore_deadline:
                    widgets = request("/widgets")
                    restored_scene = next(item for item in widgets
                                          if item.get("type") == "canvas" and
                                          item.get("a11y_name", "").startswith("Isometric voxel world"))
                    if (restored_scene["w"], restored_scene["h"]) == initial_size:
                        break
                    time.sleep(0.05)
                assert (restored_scene["w"], restored_scene["h"]) == initial_size, \
                    ("the scene pane should recover its intended width after the window grows",
                     initial_size, (narrow_scene["w"], narrow_scene["h"]), restored_scene)

            cleared_for_return = gameplay("clear")
            assert cleared_for_return["value"] and cleared_for_return["saved"] and \
                not cleared_for_return["error"], cleared_for_return
            choose_category("Blocks")
            preview = canvas("Catalog preview")
            focused_key(preview, "Return")
            return_deadline = time.monotonic() + 3
            staged = json.loads(reset_world.read_text())
            while time.monotonic() < return_deadline:
                if staged.get("pieces"):
                    break
                if process.poll() is not None:
                    raise RuntimeError("Voxel exited while staging the keyboard preview")
                time.sleep(0.05)
                staged = json.loads(reset_world.read_text())
            assert len(staged["pieces"]) == 1 and \
                staged["pieces"][0]["style"] == "voxel-block-grass", staged
            print("AetherUiDriver confirmed Return stages the focused preview item.")

            # Exercise each QML picker category through the real staging
            # button. Preview navigation alone does not prove that category
            # selection creates the right world style and default scale.
            category_placements = (
                ("Trees", "voxel-tree-sakura"),
                ("Animals", "voxel-animal-chicken"),
                ("Props", "voxel-prop-bench"),
                ("Clock", "voxel-clock"),
            )
            for category, style in category_placements:
                before = len(staged["pieces"])
                choose_category(category)
                press("Place in staging area")
                placement_deadline = time.monotonic() + 3
                while time.monotonic() < placement_deadline:
                    staged = json.loads(reset_world.read_text())
                    if len(staged["pieces"]) > before:
                        break
                    if process.poll() is not None:
                        raise RuntimeError(f"Voxel exited while staging {category}")
                    time.sleep(0.05)
                assert len(staged["pieces"]) == before + 1, (category, staged)
                piece = staged["pieces"][-1]
                # Native saves store scale as a multiplier of each style's
                # catalog default, so 1.0 is the QML default size here.
                assert piece["style"] == style and abs(piece["size"] - 1.0) < 1e-9, \
                    (category, style, piece)
            print("AetherUiDriver staged the QML-matched default item for all five categories.")

            if live_rexx:
                root = Path(__file__).resolve().parents[1]
                live_windows = live_wine or os.name == "nt"
                runner = root / ("build/voxel-script.exe" if live_windows else "build/voxel-script")
                script = root / "tests/live-place.rexx"
                before = gameplay("state")["value"]["pieces"]
                before_ids = {piece["id"] for piece in before}
                zoom_button, = request("/widgets", type="button", text="Zoom in")
                if live_wine:
                    live_command = ["wine", path_for_app(runner), "--live",
                                    path_for_app(queue), path_for_app(script)]
                else:
                    live_command = [str(runner), "--live", str(queue), str(script)]
                rexx = subprocess.Popen(live_command, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True)
                with ThreadPoolExecutor(max_workers=3) as pool:
                    driver_zoom = pool.submit(
                        request, f"/widget/{zoom_button['id']}/click", "POST"
                    )
                    python_placement = pool.submit(
                        subprocess.run,
                        [*sender, "place", "rock", "at", "10,0,4"],
                        timeout=10, check=False, capture_output=True, text=True,
                    )
                    rexx_stdout, rexx_stderr = rexx.communicate(timeout=35)
                    driver_zoom.result(timeout=5)
                    python_process = python_placement.result(timeout=12)
                assert rexx.returncode == 0, (rexx_stdout, rexx_stderr)
                assert python_process.returncode == 0, (
                    python_process.stdout, python_process.stderr
                )
                python_result = json.loads(python_process.stdout)
                assert python_result["saved"] and python_result["value"], python_result
                live_state = gameplay("state")["value"]
                live_pieces = live_state["pieces"]
                additions = [piece for piece in live_pieces if piece["id"] not in before_ids]
                assert live_state["animationLevel"] == "high", live_state
                assert len(additions) == 2 and {
                    (piece["style"], piece["x"], piece["z"]) for piece in additions
                } == {
                    ("voxel-block-wood", 8, 4), ("voxel-block-stone", 10, 4)
                }, additions
                print("AetherUiDriver, RexxAE, and Python exercised the same live app concurrently.")

                # Run the user-facing multi-step Rexx example through the live
                # app queue as well as through the offline runner. Clearing
                # first makes its expected world independent of earlier UI
                # interactions in this driver session.
                cleared = subprocess.run([*sender, "clear"], timeout=10,
                                          check=False, capture_output=True, text=True)
                assert cleared.returncode == 0, (cleared.stdout, cleared.stderr)
                restoration = root / "examples/island-restoration.rexx"
                live_restore = subprocess.run(
                    ["wine", path_for_app(runner), "--live", path_for_app(queue),
                     path_for_app(restoration)] if live_wine else
                    [str(runner), "--live", str(queue), str(restoration)],
                    timeout=90, check=False, capture_output=True, text=True,
                )
                assert live_restore.returncode == 0, (
                    live_restore.stdout, live_restore.stderr
                )
                restored = gameplay("state")["value"]
                restored_styles = [piece["style"] for piece in restored["pieces"]]
                assert len(restored_styles) == 22 and \
                    restored["animationLevel"] == "high", restored
                assert restored_styles.count("voxel-block-grass") == 13 and \
                    restored_styles.count("voxel-block-water") == 1 and \
                    restored_styles.count("voxel-block-stone") == 1 and \
                    restored_styles.count("voxel-animal-chicken") == 1 and \
                    restored_styles.count("voxel-animal-sheep") == 1, restored_styles
                print("AetherUiDriver verified the Rexx island-restoration example in the live app.")
        except Exception:
            print(log.read_text(), file=sys.stderr, end="")
            raise
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, nargs="?")
    parser.add_argument("scripted_world", type=Path, nargs="?")
    parser.add_argument("--wine", action="store_true")
    parser.add_argument("--live-rexx", action="store_true",
                        help="exercise RexxAE and Python commands concurrently against the live app")
    parser.add_argument("--visible-gameplay", action="store_true",
                        help="run gameplay interactions in a mapped X11 window; file dialogs are tested separately")
    options = parser.parse_args()
    if options.visible_gameplay and (options.wine or os.name == "nt"):
        parser.error("--visible-gameplay requires a native X11 build; do not combine it with --wine")
    default = "build/voxel-test.exe" if options.wine or os.name == "nt" else "build/voxel-test"
    executable = (options.executable or Path(default)).resolve()
    source = options.scripted_world.resolve() if options.scripted_world else None
    command = ["wine", str(executable)] if options.wine else [str(executable)]

    with TemporaryDirectory(prefix="voxel-driver-") as temporary:
        directory = Path(temporary)
        if options.wine:
            # Wine otherwise tries to create its server socket under the host's
            # read-only /run/user runtime directory in sandboxed test runs.
            wine_env = dict(os.environ, WINEPREFIX=str(directory / "wine-prefix"),
                            XDG_RUNTIME_DIR=str(directory / "runtime"), WINEDEBUG="-all")
            Path(wine_env["XDG_RUNTIME_DIR"]).mkdir(mode=0o700)

            def wine_path(path):
                return subprocess.check_output(
                    ["winepath", "-w", str(path)], text=True, timeout=15,
                    env=wine_env
                ).strip()

            os.environ.update(wine_env)
        else:
            wine_path = str
        try:
            run(command, directory, source, wine_path, options.live_rexx, options.wine,
                options.visible_gameplay)
        finally:
            if options.wine:
                subprocess.run(["wineserver", "-k"], env=wine_env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10, check=False)
    print("AetherUIDriver passed preview navigation and placement, hover/selection handles, piece and island editing, live commands, external-world handling, wildlife patrol and mid-hop selection, confirmed replacement, split-preserving resizing, scaled import, and render-quality restore/save.")
