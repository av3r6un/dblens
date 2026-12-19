"""Read-only checks on the target Linux host before any service is stopped."""

import os
import platform
import shutil
import sys
from pathlib import Path

GIB = 1024**3


def check_host(docker_root, backups):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise SystemExit("The published images target a Linux x86-64 VPS.")
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":")
        memory[key] = int(value.split()[0]) // 1024
    print(
        f"RAM {memory['MemTotal']} MiB, available {memory['MemAvailable']} MiB, "
        f"swap {memory['SwapTotal']} MiB"
    )
    if memory["SwapTotal"] < 2000:
        print("Warning: 2 GiB of swap is recommended on a 1 GiB VPS.", file=sys.stderr)
    if (
        not backups.is_dir()
        or not os.access(backups, os.W_OK | os.X_OK)
        or backups.stat().st_mode & 0o077
    ):
        raise SystemExit(f"Create a private writable directory with mode 0700 at {backups}.")
    for path, minimum in ((docker_root, 8), (backups, 4)):
        free = shutil.disk_usage(path).free / GIB
        print(f"{path} has {free:.1f} GiB free")
        if free < minimum:
            raise SystemExit(f"Keep at least {minimum} GiB free at {path} before deploying.")


if __name__ == "__main__":
    check_host(Path(sys.argv[1]), Path(sys.argv[2]))
