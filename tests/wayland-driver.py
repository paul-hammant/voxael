"""Run the AetherUiDriver gameplay suite on a CPU-only Weston Wayland server."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory


def run(executable, scripted_world):
    weston_command = shutil.which("weston")
    if not weston_command:
        raise SystemExit("tests/wayland-driver.py requires Weston")

    with TemporaryDirectory(prefix="voxel-driver-wayland-") as temporary:
        root = Path(temporary)
        runtime = root / "runtime"
        runtime.mkdir(mode=0o700)
        weston_log = root / "weston.log"
        environment = dict(os.environ, XDG_RUNTIME_DIR=str(runtime))
        weston = subprocess.Popen([
            weston_command, "--backend=headless-backend.so", "--use-pixman",
            "--width=1366", "--height=900", "--socket=voxel-driver",
            "--no-config", "--idle-time=0", f"--log={weston_log}",
        ], env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            socket_path = runtime / "voxel-driver"
            deadline = time.monotonic() + 10
            while not socket_path.exists() and time.monotonic() < deadline:
                if weston.poll() is not None:
                    raise RuntimeError(weston_log.read_text())
                time.sleep(0.05)
            if not socket_path.exists():
                raise TimeoutError(f"Weston did not create {socket_path}:\n{weston_log.read_text()}")

            app_environment = dict(environment, WAYLAND_DISPLAY="voxel-driver",
                                    GDK_BACKEND="wayland")
            app_environment.pop("DISPLAY", None)
            command = [sys.executable, str(Path(__file__).with_name("ui-driver.py")),
                       str(executable)]
            if scripted_world is not None:
                command.append(str(scripted_world))
            result = subprocess.run(command, env=app_environment, timeout=180)
            if result.returncode:
                if weston_log.exists():
                    print(weston_log.read_text(), file=sys.stderr)
                raise SystemExit(result.returncode)
        finally:
            weston.terminate()
            try:
                weston.wait(timeout=5)
            except subprocess.TimeoutExpired:
                weston.kill()
                weston.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, nargs="?", default=Path("build/voxel-test"))
    parser.add_argument("scripted_world", type=Path, nargs="?")
    arguments = parser.parse_args()
    run(arguments.executable.resolve(),
        arguments.scripted_world.resolve() if arguments.scripted_world else None)
