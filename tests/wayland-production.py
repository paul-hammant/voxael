"""Check that the production GTK app maps and renders on CPU-only Wayland."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


def run():
    with tempfile.TemporaryDirectory(prefix="voxel-wayland-production-") as temporary:
        directory = Path(temporary)
        runtime = directory / "runtime"
        runtime.mkdir(mode=0o700)
        state = directory / "state"
        state.mkdir()
        world = directory / "world.json"
        world.write_text(json.dumps({
            "version": 2,
            "animationLevel": "none",
            "pieces": [{
                "id": "wayland-grass",
                "style": "voxel-block-grass",
                "x": 0,
                "y": 0,
                "z": 0,
                "bottom": 0,
                "size": 1,
            }],
        }))

        weston_log = directory / "weston.log"
        weston_environment = dict(os.environ, XDG_RUNTIME_DIR=str(runtime))
        with weston_log.open("w") as output:
            weston = subprocess.Popen([
                "weston", "--backend=headless-backend.so", "--use-pixman",
                "--width=1366", "--height=900", "--socket=voxel-production",
                "--no-config", "--idle-time=0", "--debug", f"--log={weston_log}",
            ], env=weston_environment, stdout=output, stderr=output)

        app = None
        app_log = directory / "app.log"
        try:
            socket_path = runtime / "voxel-production"
            deadline = time.monotonic() + 10
            while not socket_path.exists() and time.monotonic() < deadline:
                if weston.poll() is not None:
                    raise RuntimeError(f"Weston exited early:\n{weston_log.read_text()}")
                time.sleep(0.05)
            if not socket_path.exists():
                raise TimeoutError(f"Weston did not create {socket_path}:\n{weston_log.read_text()}")

            environment = dict(
                weston_environment,
                WAYLAND_DISPLAY="voxel-production",
                GDK_BACKEND="wayland",
                VOXEL_WORLD=str(world),
                XDG_STATE_HOME=str(state),
                VOXEL_RENDER_SCALE=os.environ.get("VOXEL_RENDER_SCALE", "1"),
            )
            for name in ("AETHER_UI_HEADLESS", "DISPLAY", "GTK_IM_MODULE", "VOXEL_IMPORT"):
                environment.pop(name, None)

            executable = Path(os.environ.get("VOXEL_PRODUCTION_EXE", ROOT / "build/voxel"))
            if not executable.is_absolute():
                executable = ROOT / executable
            with app_log.open("w") as output:
                app = subprocess.Popen([str(executable)], cwd=directory, env=environment,
                                       stdout=output, stderr=output)
                deadline = time.monotonic() + 15
                while True:
                    if app.poll() is not None:
                        raise RuntimeError(f"Production app exited before capture:\n{app_log.read_text()}")
                    capture = subprocess.run(
                        ["weston-screenshooter"], cwd=directory, env=environment,
                        capture_output=True, text=True, timeout=10,
                    )
                    if capture.returncode != 0:
                        raise RuntimeError(
                            f"weston-screenshooter failed: {capture.stdout}{capture.stderr}\n"
                            f"Weston log:\n{weston_log.read_text()}"
                        )
                    screenshots = list(directory.glob("wayland-screenshot-*.png"))
                    if len(screenshots) != 1:
                        raise AssertionError(f"expected one Weston screenshot, found {screenshots}")
                    with Image.open(screenshots[0]) as image:
                        frame = image.convert("RGB")
                        scene_width = frame.width * 2 // 3
                        green_pixels = sum(
                            1 for y in range(frame.height) for x in range(scene_width)
                            if frame.getpixel((x, y)) == (34, 197, 94)
                        )
                        assert frame.width >= 1000 and frame.height >= 700, frame.size
                    if green_pixels >= 100:
                        break
                    screenshots[0].unlink()
                    if time.monotonic() >= deadline:
                        raise AssertionError(
                            "production Wayland screenshot did not show the grass world "
                            f"within 15 seconds ({green_pixels} green pixels)"
                        )
                    time.sleep(0.2)
                if app.poll() is not None:
                    raise RuntimeError(f"Production app exited during capture:\n{app_log.read_text()}")
                print(
                    "Production GTK app rendered the saved grass world in a CPU-only "
                    f"Wayland window ({frame.width}×{frame.height}, {green_pixels} grass pixels)."
                )
        except Exception:
            if app_log.exists():
                print(app_log.read_text())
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
    run()
