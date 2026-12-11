"""Verify first-launch migration of the original Omarchy world via AetherUiDriver."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener


def run(directory, command, path_for_app, supports_auto_discovery):
    home = directory / "home"
    old_file = home / ".local/state/omarchy/voxel/widgets.json"
    native_file = home / ".local/state/voxel/world.json"
    old_file.parent.mkdir(parents=True)
    source = {
        "animationLevel": "none",
        "widgets": [
            dict(id="legacy-stone", style="voxel-block-stone", screen="Garden",
                 x=140, y=220, scale=3.6, elevation=1, rotation=0, locked=False),
            dict(style="voxel-block-grass", screen="Garden", x=260, y=220),
            None,
            dict(id="legacy-zero-scale", style="voxel-block-stone", screen="Garden",
                 x=300, y=220, scale=0),
            dict(id="legacy-lamp", style="voxel-prop-lamp", screen="Patio",
                 x=520, y=380, scale=2.2, elevation=0, rotation=90, locked=True),
        ],
    }
    original = json.dumps(source, separators=(",", ":")).encode()
    old_file.write_bytes(original)
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    opener = build_opener(ProxyHandler({}))

    def request(path):
        url = f"http://127.0.0.1:{port}{path}"
        with opener.open(Request(url), timeout=3) as response:
            return json.load(response)

    env = dict(os.environ, HOME=str(home), AETHER_UI_TEST_PORT=str(port),
               AETHER_UI_HEADLESS="1", VOXEL_IMPORT_UI_SCALE="1.25",
               VOXEL_RENDER_SCALE="2")
    for key in ("VOXEL_WORLD", "VOXEL_IMPORT", "VOXEL_COMMAND_DIR", "XDG_STATE_HOME",
                "GTK_IM_MODULE"):
        env.pop(key, None)
    if not supports_auto_discovery:
        # Automatic discovery follows the original Linux Omarchy path only.
        # Pin the native save path so the rest of the migration checks remain
        # portable across each host's default application-data convention.
        env["VOXEL_WORLD"] = path_for_app(native_file)
    log = directory / "driver.log"
    with log.open("w") as output:
        process = subprocess.Popen(command, env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 15
            widgets = []
            while time.monotonic() < deadline:
                try:
                    widgets = request("/widgets")
                    if any(item.get("text") == "Place in staging area" for item in widgets):
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None:
                    raise RuntimeError("Voxel exited before exposing AetherUiDriver controls")
                time.sleep(0.1)
            if supports_auto_discovery:
                assert any(item.get("text") == "World: Garden" for item in widgets), widgets
                save_deadline = time.monotonic() + 3
                while not native_file.exists() and time.monotonic() < save_deadline:
                    time.sleep(0.05)
                assert native_file.exists(), "automatic legacy import did not create the native save"
                native = json.loads(native_file.read_text())
                assert native["animationLevel"] == "none", native
                assert native["activeScreen"] == "Garden", native
                assert native["sourceUiScale"] == 1.25, native
                assert [(item["id"], item["style"], item["screen"], item["locked"])
                        for item in native["pieces"]] == [
                            ("legacy-stone", "voxel-block-stone", "Garden", False),
                            ("legacy-zero-scale", "voxel-block-stone", "Garden", False),
                            ("legacy-lamp", "voxel-prop-lamp", "Patio", True),
                        ], native
                zero_scale, = [item for item in native["pieces"]
                               if item["id"] == "legacy-zero-scale"]
                assert abs(zero_scale["size"] - (2.2 / 3.6)) < 0.000001, native
                assert old_file.read_bytes() == original, "migration modified the original Quickshell save"
                print("AetherUiDriver confirmed first-launch legacy discovery, multi-screen metadata, and source preservation.")
            else:
                assert not any(item.get("text") == "World: Garden" for item in widgets), widgets
                assert not native_file.exists(), "an unrelated Omarchy path should not auto-import on this OS"
                print("AetherUiDriver confirmed the Linux-only default Omarchy discovery path stays inactive on this OS.")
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

    # An explicit import must take precedence when the conventional Omarchy
    # file is also present. This mirrors the supported migration override.
    override_file = directory / "custom" / "widgets.json"
    override_file.parent.mkdir()
    override = {"animationLevel": "high", "widgets": [
        dict(id="explicit-import", style="voxel-block-dirt", screen="Override",
             x=240, y=180, scale=3.6, elevation=0, rotation=0, locked=False),
    ]}
    override_bytes = json.dumps(override, separators=(",", ":")).encode()
    override_file.write_bytes(override_bytes)
    native_file.unlink(missing_ok=True)
    env["VOXEL_IMPORT"] = path_for_app(override_file)
    with log.open("w") as output:
        process = subprocess.Popen(command, env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 15
            widgets = []
            while time.monotonic() < deadline:
                try:
                    widgets = request("/widgets")
                    if any(item.get("text") == "World: Override" for item in widgets):
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None:
                    raise RuntimeError("Voxel exited before exposing override import")
                time.sleep(0.1)
            assert any(item.get("text") == "World: Override" for item in widgets), widgets
            native = json.loads(native_file.read_text())
            assert native["animationLevel"] == "high", native
            assert [item["id"] for item in native["pieces"]] == ["explicit-import"], native
            assert old_file.read_bytes() == original, "override modified the discovered source"
            assert override_file.read_bytes() == override_bytes, "override source was modified"
            migrated_native = native_file.read_bytes()
            print("AetherUiDriver confirmed explicit import overrides default discovery and preserves both sources.")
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

    # Once a native save exists, it wins over either import source on restart.
    with log.open("w") as output:
        process = subprocess.Popen(command, env=env,
                                   stdout=output, stderr=output)
        try:
            deadline = time.monotonic() + 15
            widgets = []
            while time.monotonic() < deadline:
                try:
                    widgets = request("/widgets")
                    if any(item.get("text") == "World: Override" for item in widgets):
                        break
                except (URLError, ValueError):
                    pass
                if process.poll() is not None:
                    raise RuntimeError("Voxel exited before exposing its existing native save")
                time.sleep(0.1)
            assert any(item.get("text") == "World: Override" for item in widgets), widgets
            assert native_file.read_bytes() == migrated_native, "startup import replaced the native save"
            assert override_file.read_bytes() == override_bytes, "startup changed its import source"
            print("AetherUiDriver confirmed an existing native world takes precedence on restart.")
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wine", action="store_true",
                        help="run the x86-64 Win32 AetherUiDriver executable under Wine")
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    executable = root / ("build/voxel-test.exe" if options.wine or os.name == "nt"
                         else "build/voxel-test")
    with TemporaryDirectory(prefix="voxel-legacy-autodiscovery-") as temporary:
        directory = Path(temporary)
        if options.wine:
            wine_env = dict(os.environ, WINEPREFIX=str(directory / "wine-prefix"),
                            WINEDEBUG="-all")
            runtime = directory / "runtime"
            runtime.mkdir(mode=0o700)
            wine_env["XDG_RUNTIME_DIR"] = str(runtime)
            os.environ.update(wine_env)

            def path_for_app(path):
                return subprocess.check_output(
                    ["winepath", "-w", str(path)], text=True, timeout=15,
                    env=wine_env
                ).strip()

            command = ["wine", str(executable)]
        else:
            wine_env = None
            path_for_app = str
            command = [str(executable)]
        try:
            supports_auto_discovery = sys.platform.startswith("linux") and not options.wine
            run(directory, command, path_for_app, supports_auto_discovery)
        finally:
            if wine_env is not None:
                subprocess.run(["wineserver", "-k"], env=wine_env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10, check=False)
