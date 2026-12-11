"""Exercise RexxAE gameplay, checking both output and failed-save behavior."""

import json
import argparse
from contextlib import nullcontext
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import os
import shutil


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path,
                    help="copy the final successful world to this file")
parser.add_argument("--runner", type=Path)
parser.add_argument("--wine", action="store_true")
options = parser.parse_args()
runner = (options.runner or Path("build/voxel-script.exe" if options.wine
                                else "build/voxel-script")).resolve()
if options.output and options.output.resolve() == runner:
    parser.error("--output must not overwrite the script runner")
wine_env = None


class WineRuntime:
    """Keep Wine's prefix and server socket inside writable temporary paths."""

    def __enter__(self):
        self.temporary = TemporaryDirectory(prefix="voxel-script-wine-")
        directory = Path(self.temporary.name)
        runtime = directory / "runtime"
        runtime.mkdir(mode=0o700)
        self.env = dict(os.environ, WINEPREFIX=str(directory / "prefix"),
                        XDG_RUNTIME_DIR=str(runtime), WINEDEBUG="-all")
        return self.env

    def __exit__(self, exc_type, exc, traceback):
        subprocess.run(["wineserver", "-k"], env=self.env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10, check=False)
        self.temporary.cleanup()
        return False


def run_script(script, world, **kwargs):
    if options.wine:
        winepath = shutil.which("winepath")
        if not winepath:
            raise RuntimeError("--wine requires winepath")
        convert = lambda path: subprocess.check_output(
            [winepath, "-w", str(Path(path).resolve())], text=True,
            env=wine_env, timeout=15
        ).strip()
        command = ["wine", convert(runner), convert(script), convert(world)]
    else:
        command = [str(runner), str(script), str(world)]
    return subprocess.run(command, env=wine_env if options.wine else None, **kwargs)


wine_runtime = WineRuntime() if options.wine else nullcontext(None)
with wine_runtime as configured_wine_env, TemporaryDirectory(prefix="voxel-script-") as temporary:
    wine_env = configured_wine_env
    directory = Path(temporary)
    world = directory / "world.json"
    run_script("tests/island.rexx", world, check=True, timeout=15)
    saved = world.read_bytes()
    grass, stone, oak = json.loads(saved)["pieces"]

    def pose(piece):
        return tuple(piece[field] for field in
                     ("x", "y", "z", "bottom", "rotation", "locked"))

    pixel_rounding = 0.8 / 28
    for piece, expected in (
        (grass, (0.5 + pixel_rounding, 1, -0.5 + pixel_rounding,
                 1 + pixel_rounding, 1, True)),
        (stone, (0.5 + pixel_rounding, 1, 0.5 + pixel_rounding,
                 1 + pixel_rounding, 1, False)),
        (oak, (6, 0, 4, 0, 0, False)),
    ):
        actual = pose(piece)
        assert all(abs(value - target) < 1e-9 for value, target in zip(actual, expected)), \
            (actual, expected, piece)

    restoration = directory / "restoration.json"
    run_script("examples/island-restoration.rexx", restoration,
               check=True, timeout=15)
    restored = json.loads(restoration.read_text())
    restored_styles = [piece["style"] for piece in restored["pieces"]]
    assert len(restored_styles) == 22 and restored["animationLevel"] == "high", restored
    for style, count in (
            ("voxel-block-grass", 13), ("voxel-block-water", 1),
            ("voxel-block-stone", 1), ("voxel-tree-oak", 1),
            ("voxel-tree-sakura", 1), ("voxel-prop-flowers", 1),
            ("voxel-prop-bridge", 1),
            ("voxel-prop-stepping-stones", 1),
            ("voxel-animal-chicken", 1), ("voxel-animal-sheep", 1)):
        assert restored_styles.count(style) == count, (style, count, restored_styles)

    habitat = directory / "habitat.json"
    run_script("tests/wildlife.rexx", habitat, check=True, timeout=15)
    chicken = json.loads(habitat.read_text())["pieces"][-1]
    assert chicken["style"] == "voxel-animal-chicken" and chicken["x"] == 0, chicken

    edited_habitat = directory / "edited-habitat.json"
    run_script("tests/wildlife-edit.rexx", edited_habitat, check=True, timeout=15)
    edited_chicken = json.loads(edited_habitat.read_text())["pieces"][-1]
    assert edited_chicken["style"] == "voxel-animal-chicken" and \
        0.9 < edited_chicken["x"] < 2.1 and edited_chicken["bottom"] > 1.2, edited_chicken

    overlap = directory / "overlap.json"
    run_script("tests/overlap.rexx", overlap, check=True, timeout=15)
    pieces = json.loads(overlap.read_text())["pieces"]
    assert len(pieces) == 2 and (pieces[0]["x"], pieces[0]["y"], pieces[0]["z"]) == (
        pieces[1]["x"], pieces[1]["y"], pieces[1]["z"]
    ), pieces

    locked_island = directory / "locked-island.json"
    run_script("tests/locked-island.rexx", locked_island, check=True, timeout=15)
    assert json.loads(locked_island.read_text())["pieces"] == []

    resized = directory / "resized.json"
    run_script("tests/resize.rexx", resized, check=True, timeout=15)
    block, = json.loads(resized.read_text())["pieces"]
    assert abs(block["x"] - (-0.13095238)) < 0.00001 and \
        abs(block["z"] - (-0.27380952)) < 0.00001 and block["size"] == 1.1, block

    automated = directory / "automated.json"
    automated.write_text(json.dumps(dict(
        version=2, animationLevel="low", activeScreen="Main", pieces=[
            dict(id="main-piece", style="voxel-block-grass", screen="Main",
                 x=0, y=0, z=0, bottom=0, size=1),
            dict(id="remote-piece", style="voxel-tree-oak", screen="Remote",
                 x=5, y=0, z=2, bottom=0, size=1),
        ]
    )))
    run_script("tests/automation.rexx", automated, check=True, timeout=15)
    automated_world = json.loads(automated.read_text())
    assert automated_world["pieces"] == [] and automated_world["animationLevel"] == "high" and \
        automated_world["screens"] == ["Main", "Remote"] and \
        automated_world["activeScreen"] == "Main", automated_world

    removed_by_id = directory / "removed-by-id.json"
    run_script("tests/remove-id.rexx", removed_by_id, check=True, timeout=15)
    remaining, = json.loads(removed_by_id.read_text())["pieces"]
    assert remaining["style"] == "voxel-tree-oak" and remaining["locked"] is False, remaining

    failed = directory / "failed.rexx"
    edit = "LET part = VOXEL_PLACE('voxel-block-wood', 10, 0, 8, 1)\n"
    for ending, expected in (
        ("EXIT 24", 24),
        ("LET bad = VOXEL_PLACE('voxel-block-grass', 10, 0.5, 8, 1)", 1),
        ("ADDRESS SYSTEM 'unavailable'", 1),
    ):
        failed.write_text(edit + ending)
        result = run_script(failed, world, timeout=15, capture_output=True, text=True)
        assert result.returncode == expected, result
        assert world.read_bytes() == saved, ending
    if options.output:
        options.output.write_bytes(saved)
    print("RexxAE passed island editing, lock semantics, live mid-hop selection and edit adoption, screen cycling, automation controls, argument validation, and atomic save checks.")
