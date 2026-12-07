#!/usr/bin/env python3
"""Source-only M1 scheduler overlay on the exact accepted v4.14.7 archive."""
import argparse
from pathlib import Path
import subprocess
import zipfile

from prepare_vnext_m1_alias import prepare as prepare_alias
from prepare_vnext_m1_space import require, sha

ROOT = Path(__file__).resolve().parents[1]
COORD = ROOT / "source/vnext-issue69/tools/sdd-followup-coalesce.sh"
ENTRY = "tools/sdd-followup-coalesce.sh"
BASE_COORD_SHA = "02e6c88633f7787f2aabfe9fe8bc47d5604a13c94fd1f10e8473b7bfe6e56346"


def prepare(base):
    result = prepare_alias(base)
    with zipfile.ZipFile(base) as archive:
        require(archive.namelist().count(ENTRY) == 1, "unexpected base coordinator entry")
        require(sha(archive.read(ENTRY)) == BASE_COORD_SHA, "unexpected base coordinator digest")
    source = COORD.read_bytes()
    subprocess.run(["sh", "-n"], input=source, check=True)
    require(source.count(b'flock -n 9 9>&9') == 2 and
            b'worker </dev/null >/dev/null 2>&1 9>&9 &' in source,
            "scheduler gate contract missing")
    result[ENTRY] = source
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(not args.output.exists(), "output already exists")
    first = prepare(args.base)
    require(prepare(args.base) == first, "non-deterministic transform")
    args.output.mkdir()
    for name, data in first.items():
        path = args.output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
        require(path.read_bytes() == data, "output readback")
        print(name + " sha256=" + sha(data))
    print("RESULT: SDD_VNEXT_M1_SCHEDULER_SOURCE_OVERLAY_PASS")


if __name__ == "__main__":
    main()
