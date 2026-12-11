"""Check the ordinary Win32 production app's mapped window under Wine."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
GRASS = (34, 197, 94)


def run():
    with tempfile.TemporaryDirectory(prefix="voxel-win32-production-") as temporary:
        directory = Path(temporary)
        runtime = directory / "runtime"
        runtime.mkdir(mode=0o700)
        world = directory / "world.json"
        world.write_text(json.dumps({
            "version": 2,
            "animationLevel": "none",
            "pieces": [{
                "id": "production-grass",
                "style": "voxel-block-grass",
                "x": 0,
                "y": 0,
                "z": 0,
                "bottom": 0,
                "size": 1,
            }],
        }))

        environment = dict(
            os.environ,
            WINEPREFIX=str(directory / "wine-prefix"),
            XDG_RUNTIME_DIR=str(runtime),
            WINEDEBUG="-all",
            VOXEL_RENDER_SCALE=os.environ.get("VOXEL_TEST_RENDER_SCALE", "1"),
        )
        win_world = subprocess.check_output(
            ["winepath", "-w", str(world)], text=True, timeout=15,
            env=environment,
        ).strip()
        environment["VOXEL_WORLD"] = win_world
        executable = Path(os.environ.get("VOXEL_PRODUCTION_EXE", ROOT / "build/voxel.exe"))
        if not executable.is_absolute():
            executable = ROOT / executable

        app_log = directory / "voxel.log"
        app = None
        screenshot = directory / "window.png"
        try:
            with app_log.open("w") as output:
                app = subprocess.Popen(["wine", str(executable)], cwd=ROOT,
                                       env=environment, stdout=output,
                                       stderr=output)
                deadline = time.monotonic() + 20
                rendered = 0
                while time.monotonic() < deadline:
                    if app.poll() is not None:
                        raise RuntimeError(
                            f"Production Win32 app exited before rendering:\n{app_log.read_text()}"
                        )
                    windows = subprocess.run(
                        ["xdotool", "search", "--onlyvisible", "--name", "Voxel"],
                        env=environment, capture_output=True, text=True, timeout=5,
                    )
                    for window in windows.stdout.splitlines():
                        geometry = subprocess.run(
                            ["xdotool", "getwindowgeometry", "--shell", window],
                            env=environment, capture_output=True, text=True,
                            timeout=5, check=True,
                        ).stdout
                        size = {}
                        for line in geometry.splitlines():
                            if "=" in line:
                                key, value = line.split("=", 1)
                                size[key] = value
                        if int(size.get("WIDTH", "0")) < 800 or int(size.get("HEIGHT", "0")) < 600:
                            continue
                        capture = subprocess.run(
                            ["import", "-window", window, str(screenshot)],
                            env=environment, capture_output=True, text=True,
                            timeout=10,
                        )
                        if capture.returncode != 0:
                            continue
                        with Image.open(screenshot) as image:
                            frame = image.convert("RGB")
                            rendered = sum(1 for pixel in frame.getdata() if pixel == GRASS)
                        if rendered >= 100:
                            retained = os.environ.get("VOXEL_VISIBLE_SCREENSHOT")
                            if retained:
                                frame.save(retained)
                            print(
                                "Production Win32 app rendered the saved grass world "
                                f"in a mapped Wine window ({frame.width}×{frame.height}, "
                                f"{rendered} grass pixels)."
                            )
                            return
                    time.sleep(0.2)
                raise AssertionError(
                    "mapped production Win32 screenshot did not show the saved grass world "
                    f"within 20 seconds ({rendered} exact grass pixels)\n{app_log.read_text()}"
                )
        finally:
            if app is not None:
                app.terminate()
                try:
                    app.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()
            subprocess.run(["wineserver", "-k"], env=environment,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, check=False)


if __name__ == "__main__":
    run()
