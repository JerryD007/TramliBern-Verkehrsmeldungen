"""Offline esptool CLI smoke test with an OS-created pseudo-terminal only.

Install one esptool 4.x or 5.x package in the current Python environment.
No physical serial device, production image or external service is used.
The emulator never acknowledges the ESP ROM SYNC packet, so the tool
cannot reach erase/write. Success proves argument parsing and initial SYNC
transmission, not bootloader response, flash reads/writes, or USB wiring.
"""
import importlib.metadata
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile
import time
import tty

SYNC = b"\xc0\x00\x08\x24\x00" + bytes(4) + b"\x07\x07\x12\x20" + b"\x55" * 32 + b"\xc0"
OPERATIONS = [
    ("no-reset", "flash-id"),
    ("no-reset", "read-flash", "0x8000", "0xc00", "read.bin"),
    ("hard-reset", "read-flash", "0x0", "0x400000", "read.bin"),
    ("no-reset", "write-flash", "0x10000", "new.bin"),
    ("no-reset", "erase-region", "0xe000", "0x2000"),
]


def check_sync(directory, major, after, command, *params):
    def token(name):
        return name.replace("-", "_") if major == 4 else name

    master, slave = pty.openpty()
    try:
        tty.setraw(slave)
        args = [
            sys.executable, "-m", "esptool", "--chip", "esp32",
            "--port", os.ttyname(slave), "--baud", "115200",
            "--before", token("no-reset"), "--after", token(after),
            token(command), *params,
        ]
        env = dict(os.environ, PYTHONUNBUFFERED="1", NO_COLOR="1")
        with subprocess.Popen(args, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            data = bytearray()
            deadline = time.monotonic() + 15
            try:
                while time.monotonic() < deadline and SYNC not in data:
                    if select.select([master], [], [], 0.1)[0]:
                        data.extend(os.read(master, 4096))
                    elif proc.poll() is not None:
                        break
            finally:
                if proc.poll() is None:
                    proc.terminate()
                try:
                    log, _ = proc.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    log, _ = proc.communicate()
        if SYNC not in data:
            raise RuntimeError(
                f"No ROM SYNC for {command} {params} (exit {proc.returncode}). "
                f"First bytes: {bytes(data[:72]).hex()}\n{log.decode(errors='replace')[-3000:]}"
            )
        print("PASS CLI -> PTY ROM SYNC:", token(command), *params, flush=True)
    finally:
        os.close(master)
        os.close(slave)


def main():
    version = importlib.metadata.version("esptool")
    major = int(version.split(".", 1)[0])
    if major not in (4, 5):
        raise ValueError(f"Unsupported esptool version {version}")
    print(f"Testing esptool {version} on {sys.platform}", flush=True)
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "new.bin").write_bytes(bytes(4096))
        for operation in OPERATIONS:
            check_sync(directory, major, *operation)


if __name__ == "__main__":
    main()
