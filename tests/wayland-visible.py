"""Verify a mapped GTK window renders through a CPU-only Wayland compositor."""

from io import BytesIO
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


def wait_socket(path, compositor, log):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if path.exists():
            return
        if compositor.poll() is not None:
            raise RuntimeError(f"Weston exited before creating its socket:\n{log.read_text()}")
        time.sleep(0.05)
    raise TimeoutError(f"Weston did not create {path}:\n{log.read_text()}")


def wait_scene(opener, port, process, log):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            with opener.open(f"http://127.0.0.1:{port}/widgets", timeout=3) as response:
                widgets = json.load(response)
            scenes = [item for item in widgets
                      if item.get("a11y_name") == "Isometric voxel world"]
            if scenes and scenes[0]["w"] > 400 and scenes[0]["h"] > 250:
                return widgets, scenes[0]
        except (URLError, ValueError):
            pass
        if process.poll() is not None:
            raise RuntimeError(f"Voxel exited before presenting its scene:\n{log.read_text()}")
        time.sleep(0.1)
    raise TimeoutError(f"Voxel did not present a laid-out scene:\n{log.read_text()}")


def run(directory):
    runtime = directory / "runtime"
    runtime.mkdir(mode=0o700)
    world = directory / "visible-world.json"
    world.write_text(json.dumps({"version": 2, "animationLevel": "none", "pieces": [
        {"id": "visible-grass", "style": "voxel-block-grass", "x": 0,
         "y": 0, "z": 0, "bottom": 0, "size": 1},
        {"id": "visible-stone", "style": "voxel-block-stone", "x": 1,
         "y": 0, "z": 0, "bottom": 0, "size": 1, "locked": True},
    ]}))

    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    opener = build_opener(ProxyHandler({}))
    log = directory / "wayland.log"
    weston_log = directory / "weston.log"
    weston_env = dict(os.environ, XDG_RUNTIME_DIR=str(runtime))
    weston = subprocess.Popen([
        "weston", "--backend=headless-backend.so", "--use-pixman",
        "--width=1366", "--height=900", "--socket=voxel-visible",
        "--no-config", "--idle-time=0", f"--log={weston_log}",
    ], env=weston_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    app = None
    try:
        wait_socket(runtime / "voxel-visible", weston, weston_log)
        env = dict(os.environ, XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY="voxel-visible", GDK_BACKEND="wayland",
                   VOXEL_WORLD=str(world), AETHER_UI_TEST_PORT=str(port),
                   VOXEL_RENDER_SCALE=os.environ.get("VOXEL_RENDER_SCALE", "2"))
        for key in ("AETHER_UI_HEADLESS", "DISPLAY", "GTK_IM_MODULE", "VOXEL_IMPORT"):
            env.pop(key, None)
        with log.open("w") as output:
            app = subprocess.Popen(["./build/voxel-test"], env=env,
                                   stdout=output, stderr=output)
            widgets, scene = wait_scene(opener, port, app, log)
            with opener.open(f"http://127.0.0.1:{port}/screenshot", timeout=5) as response:
                frame = Image.open(BytesIO(response.read())).convert("RGB")
            capture_path = os.environ.get("VOXEL_VISIBLE_SCREENSHOT")
            if capture_path:
                frame.save(capture_path)
            assert frame.width >= scene["w"] and frame.height >= scene["h"], \
                (frame.size, scene)
            assert (34, 197, 94) in set(frame.getdata()), \
                "the visible Wayland window screenshot lacks the grass block's rendered top"
            scene_frame = frame.crop((scene["x"], scene["y"],
                                      scene["x"] + scene["w"], scene["y"] + scene["h"]))
            top_band = scene_frame.crop((0, 0, scene["w"], 80))
            assert len(set(top_band.getdata())) == 1, \
                "a one-block world should not draw unplaced geometry into the top of the scene"
            print(f"Mapped GTK window rendered its world over Weston/Pixman Wayland ({frame.width}×{frame.height}).")

            def drive(path, **query):
                url = f"http://127.0.0.1:{port}{path}"
                if query:
                    url += "?" + urlencode(query)
                with opener.open(Request(url, method="POST"), timeout=5) as response:
                    return json.load(response)

            def toolbar(label):
                query = urlencode({"type": "button", "text": label})
                with opener.open(f"http://127.0.0.1:{port}/widgets?{query}",
                                 timeout=5) as response:
                    matches = json.load(response)
                assert len(matches) == 1, (label, matches)
                drive(f"/widget/{matches[0]['id']}/click")

            def wait_world(predicate, description):
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    saved = json.loads(world.read_text())
                    if predicate(saved):
                        return saved
                    if app.poll() is not None:
                        raise RuntimeError(
                            f"Voxel exited during {description}:\n{log.read_text()}")
                    time.sleep(0.05)
                raise AssertionError(f"{description} did not update the saved world: {saved}")

            scene = next(item for item in widgets
                         if item.get("a11y_name") == "Isometric voxel world")
            drive(f"/canvas/{scene['canvas']}/click", x=scene["w"] / 2 - 30,
                  y=scene["h"] * 0.53 - 11)
            raise_button = next(item for item in widgets
                                if item.get("type") == "button" and item.get("text") == "Raise")
            drive(f"/widget/{raise_button['id']}/click")
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                saved = json.loads(world.read_text())
                if saved["pieces"][0]["y"] == 1:
                    break
                if app.poll() is not None:
                    raise RuntimeError(f"Voxel exited during mapped gameplay input:\n{log.read_text()}")
                time.sleep(0.05)
            else:
                raise AssertionError(f"mapped Wayland canvas click and Raise did not edit the world: {saved}")
            print("Mapped Wayland AetherUiDriver click and Raise updated the saved world.")

            piece = saved["pieces"][0]
            piece_id = piece["id"]
            toolbar("Turn left")
            saved = wait_world(
                lambda state: next((item for item in state["pieces"]
                                    if item["id"] == piece_id), {}).get("rotation") == 3,
                "mapped Wayland Turn left",
            )
            toolbar("Lock / unlock")
            saved = wait_world(
                lambda state: next((item for item in state["pieces"]
                                    if item["id"] == piece_id), {}).get("locked") is True,
                "mapped Wayland lock",
            )
            toolbar("Raise")
            saved = json.loads(world.read_text())
            locked_piece = next(item for item in saved["pieces"] if item["id"] == piece_id)
            assert locked_piece["y"] == 1, locked_piece
            toolbar("Lock / unlock")
            wait_world(
                lambda state: next((item for item in state["pieces"]
                                    if item["id"] == piece_id), {}).get("locked") is False,
                "mapped Wayland unlock",
            )
            toolbar("Lower")
            wait_world(
                lambda state: next((item for item in state["pieces"]
                                    if item["id"] == piece_id), {}).get("y") == 0,
                "mapped Wayland Lower",
            )
            toolbar("Raise")
            wait_world(
                lambda state: next((item for item in state["pieces"]
                                    if item["id"] == piece_id), {}).get("y") == 1,
                "mapped Wayland Raise",
            )
            print("Mapped Wayland toolbar rotation, lock protection, unlock, Lower, and Raise passed.")

            toolbar("Lower")
            wait_world(
                lambda state: next((item for item in state["pieces"]
                                    if item["id"] == piece_id), {}).get("y") == 0,
                "mapped Wayland island drag setup",
            )
            cx, cy = round(scene["w"] / 2), round(scene["h"] * 0.53)
            toolbar("Center")
            toolbar("Island")
            drive(f"/canvas/{scene['canvas']}/click", x=cx - 22, y=cy - 22)
            drive(f"/canvas/{scene['canvas']}/release", x=cx - 22, y=cy - 22)
            drive(f"/canvas/{scene['canvas']}/click", x=cx, y=cy + 74)
            drive(f"/canvas/{scene['canvas']}/move", x=cx + 88, y=cy + 74)
            drive(f"/canvas/{scene['canvas']}/release", x=cx + 88, y=cy + 74)
            moved = wait_world(
                lambda state: len(state["pieces"]) == 2 and all(
                    abs(piece["x"] - x) < 0.02 and abs(piece["z"] - z) < 0.02
                    for piece, (x, z) in zip(state["pieces"], ((1, -1), (2, -1)))),
                "mapped Wayland connected-island drag",
            )
            assert moved["pieces"][1]["locked"] is True, moved
            toolbar("Center")
            drive(f"/canvas/{scene['canvas']}/click", x=cx + 51, y=cy - 52)
            drive(f"/canvas/{scene['canvas']}/release", x=cx + 51, y=cy - 52)
            turned = wait_world(
                lambda state: len(state["pieces"]) == 2 and all(
                    abs(piece["x"] - x) < 0.02 and abs(piece["z"] - z) < 0.02
                    for piece, (x, z) in zip(state["pieces"],
                                             ((1.5, -1.5), (1.5, -0.5)))),
                "mapped Wayland connected-island turn",
            )
            assert [piece["rotation"] for piece in turned["pieces"]] == [0, 1], turned
            assert turned["pieces"][1]["locked"] is True, turned
            toolbar("Center")
            drive(f"/canvas/{scene['canvas']}/click", x=cx + 74, y=cy - 52)
            drive(f"/canvas/{scene['canvas']}/release", x=cx + 74, y=cy - 52)
            wait_world(lambda state: not state["pieces"], "mapped Wayland island removal")
            print("Mapped Wayland AetherUiDriver dragged, turned, and removed a connected island.")

            preview = next(item for item in widgets
                           if item.get("type") == "canvas" and
                           item.get("a11y_name", "").startswith("Catalog preview"))
            drive(f"/widget/{preview['id']}/focus")
            key_result = drive("/window/key", combo="Right")
            assert key_result.get("fired"), key_result
            time.sleep(0.25)
            key_result = drive("/window/key", combo="Return")
            assert key_result.get("fired"), key_result
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                saved = json.loads(world.read_text())
                if len(saved["pieces"]) == 1:
                    break
                if app.poll() is not None:
                    raise RuntimeError(f"Voxel exited during mapped preview keyboard input:\n{log.read_text()}")
                time.sleep(0.05)
            else:
                raise AssertionError(f"mapped preview Right and Return did not stage an item: {saved}")
            assert saved["pieces"][0]["style"] == "voxel-block-stone", saved
            print("Mapped Wayland AetherUiDriver preview Right and Return placed Stone.")
    except Exception:
        if log.exists():
            print(log.read_text())
        if weston_log.exists():
            print(weston_log.read_text())
        raise
    finally:
        if app is not None:
            app.terminate()
            try:
                app.wait(timeout=5)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()
        weston.terminate()
        try:
            weston.wait(timeout=5)
        except subprocess.TimeoutExpired:
            weston.kill()
            weston.wait()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="voxel-wayland-visible-") as temporary:
        run(Path(temporary))
