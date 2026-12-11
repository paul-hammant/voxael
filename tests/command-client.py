"""Exercise the live-command client's configurable request timeout."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "command.py"


def request_files(directory):
    return list(directory.glob("*.request.json"))


def wait_for_request(directory, process):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        requests = request_files(directory)
        if requests:
            return requests[0]
        if process.poll() is not None:
            raise AssertionError(f"command client exited early: {process.returncode}")
        time.sleep(0.01)
    raise AssertionError("command client did not publish its request")


with TemporaryDirectory(prefix="voxel-command-place-") as temporary:
    directory = Path(temporary)
    command = subprocess.Popen(
        [sys.executable, str(CLIENT), "--dir", str(directory),
         "place", "rock", "at", "1.5,2,-3.25"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    request = wait_for_request(directory, command)
    assert json.loads(request.read_text()) == {
        "action": "VOXEL_PLACE", "args": ["rock", 1.5, 2, -3.25, 1]
    }
    reply = Path(str(request) + ".reply")
    temporary_reply = Path(str(reply) + ".tmp")
    temporary_reply.write_text(json.dumps(
        {"value": "piece-1", "error": "", "saved": True}
    ))
    temporary_reply.replace(reply)
    stdout, stderr = command.communicate(timeout=2)
    assert command.returncode == 0, (stdout, stderr)
    assert json.loads(stdout) == {"value": "piece-1", "error": "", "saved": True}

with TemporaryDirectory(prefix="voxel-command-client-") as temporary:
    directory = Path(temporary)
    command = subprocess.Popen(
        [sys.executable, str(CLIENT), "--dir", str(directory), "--timeout", "1", "state"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    request = wait_for_request(directory, command)
    assert json.loads(request.read_text()) == {"action": "VOXEL_STATE", "args": []}
    time.sleep(0.2)
    assert request.exists(), "the request should remain queued while the app is busy"
    claimed = Path(str(request) + ".processing")
    request.rename(claimed)
    reply = Path(str(request) + ".reply")
    temporary_reply = Path(str(reply) + ".tmp")
    temporary_reply.write_text(json.dumps(
        {"value": {"pieces": []}, "error": "", "saved": False}
    ))
    claimed.unlink()
    temporary_reply.replace(reply)
    stdout, stderr = command.communicate(timeout=2)
    assert command.returncode == 0, (stdout, stderr)
    assert json.loads(stdout) == {"value": {"pieces": []}, "error": "", "saved": False}
    assert not reply.exists()

with TemporaryDirectory(prefix="voxel-command-timeout-") as temporary:
    directory = Path(temporary)
    expired = subprocess.run(
        [sys.executable, str(CLIENT), "--dir", str(directory), "--timeout", "0.1", "state"],
        capture_output=True, text=True, timeout=2,
    )
    assert expired.returncode == 1, (expired.stdout, expired.stderr)
    assert "request was cancelled" in expired.stderr, expired.stderr
    assert request_files(directory) == [], "timed-out requests must be removed from the queue"

    invalid = subprocess.run(
        [sys.executable, str(CLIENT), "--dir", str(directory), "--timeout", "nan", "state"],
        capture_output=True, text=True, timeout=2,
    )
    assert invalid.returncode == 2 and "finite number greater than zero" in invalid.stderr, invalid.stderr
    assert request_files(directory) == [], "an invalid timeout must not publish a request"

print("Live place syntax, timeout, and queued-request behavior passed.")
