#!/usr/bin/env python3
"""Send a gameplay command to a running Voxel window."""

import argparse
import json
import math
import os
from pathlib import Path
import shlex
import sys
import time
from uuid import uuid4


def number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("coordinates and sizes must be finite")
    return value


def coordinates(token):
    x, y, z = token.split(",")
    return [number(x), int(y), number(z)]


def timeout_seconds(token):
    value = float(token)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("timeout must be a finite number greater than zero")
    return value


def gameplay_command(words):
    name, *args = words
    name = name.lower()
    if name == "place" and len(args) in (3, 4) and args[1] == "at":
        return "VOXEL_PLACE", [args[0].lower(), *coordinates(args[2]),
                               number(args[3]) if len(args) == 4 else 1]
    if name == "select" and (len(args) == 1 or (len(args) == 2 and args[1] == "island")):
        return "VOXEL_SELECT", [args[0], len(args) == 2]
    if name == "animal" and len(args) == 1:
        return "VOXEL_ANIMAL", [args[0]]
    if name == "move" and len(args) in (1, 2):
        return "VOXEL_MOVE", [*coordinates(args[0]), int(args[1]) if len(args) == 2 else 0]
    if name == "resize" and len(args) == 1:
        return "VOXEL_RESIZE", [number(args[0])]
    if name == "animation" and len(args) == 1:
        level = args[0].lower()
        if level == "off":
            level = "none"
        if level not in ("none", "low", "high"):
            raise ValueError("Animation level must be off, low, or high")
        return "VOXEL_SET_ANIMATION", [level]
    if name == "remove" and len(args) == 1:
        return "VOXEL_REMOVE", [args[0]]
    if name in ("state", "clear", "lock", "remove", "next-world") and not args:
        return "VOXEL_" + name.replace("-", "_").upper(), []
    raise ValueError("Use 'place rock at x,y,z [size]', 'select ID [island]', 'move dx,dy,dz [turn]', "
                     "'resize SIZE', 'lock', 'remove [ID]', 'clear', 'animation off|low|high', "
                     "'next-world', 'state', or 'animal ID'")


def send(directory, action, args, wait=10.0):
    name = f"command-{time.time_ns():020d}-{uuid4().hex}.request.json"
    request = directory / name
    temporary = directory / (name + ".tmp")
    reply = directory / (name + ".reply")
    temporary.write_text(json.dumps(dict(action=action, args=args), allow_nan=False), encoding="utf-8")
    temporary.replace(request)
    deadline = time.monotonic() + wait
    while True:
        try:
            result = json.loads(reply.read_text(encoding="utf-8"))
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
            # Windows can briefly deny access to a newly published reply.
            time.sleep(0.05)
        except FileNotFoundError:
            if time.monotonic() >= deadline:
                # Removing a request that has not been claimed cancels it. A
                # claimed command can still finish after this client times out.
                try:
                    request.unlink()
                except FileNotFoundError:
                    raise TimeoutError(f"Voxel has not replied. Check {reply} for the outcome.") from None
                raise TimeoutError("Voxel did not claim the command before timeout. The request was cancelled.") from None
            time.sleep(0.025)
        else:
            while True:
                try:
                    reply.unlink()
                    break
                except PermissionError:
                    if os.name != "nt":
                        raise
                    if time.monotonic() >= deadline:
                        # The reply was received. A cleanup failure must not
                        # make the caller retry an already completed command.
                        break
                    time.sleep(0.05)
            return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=os.environ.get("VOXEL_COMMAND_DIR"),
                        help="directory shared with the running Voxel instance")
    parser.add_argument("--timeout", type=timeout_seconds, default=10.0,
                        metavar="SECONDS",
                        help="cancel an unclaimed request after this many seconds (default: 10)")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    if options.dir is None or not options.dir.is_dir():
        parser.error("set --dir or VOXEL_COMMAND_DIR to the running app's command directory")
    try:
        words = shlex.split(options.command[0]) if len(options.command) == 1 else options.command
        if not words:
            parser.error("supply a gameplay command")
        action, args = gameplay_command(words)
        result = send(options.dir, action, args, wait=options.timeout)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    readonly = action in ("VOXEL_STATE", "VOXEL_ANIMAL")
    return int(bool(result["error"] or (not readonly and not result["saved"])))


if __name__ == "__main__":
    sys.exit(main())
