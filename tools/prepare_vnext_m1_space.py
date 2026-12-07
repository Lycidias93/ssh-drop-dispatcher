#!/usr/bin/env python3
"""Prepare and verify a source-only M1 free-space policy overlay from stable v4.14.7."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import zipfile

BASE_SHA = "e88deb94d97267be162c6d7c34ec54238bd4371a5cb549ba7705bc886abb9774"
SERVICE_SHA = "3f6ad0609e230a2df283161a66cb8d4383eb3de88538b89658cce32027a599a4"

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def patch_service(data):
    require(sha(data) == SERVICE_SHA, "unexpected base service")
    text = data.decode("utf-8")
    for kind, default in (("MIN", 3145728), ("WARN", 5242880)):
        old = '    pi3|pi4) printf "%s" "${REMOTE_' + kind + '_FREE_KB_pi4:-' + str(default) + '}" ;;'
        new = old.replace("pi3|pi4)", "pi3)").replace("_pi4:-", "_pi3:-") + "\n" + old.replace("pi3|pi4)", "pi4)")
        require(text.count(old) == 1, "unexpected selector: " + kind)
        text = text.replace(old, new, 1)
    return text.encode("utf-8")

def selector(text, name):
    match = re.search(r"^" + name + r"\(\)\{.*?^\}", text, re.M | re.S)
    require(match is not None, "selector missing: " + name)
    return match.group()

def verify(source):
    text = source.decode("utf-8")
    shell = "\n".join(selector(text, name) for name in ("target_min_free_kb", "target_warn_free_kb"))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("REMOTE_MIN_FREE_KB_", "REMOTE_WARN_FREE_KB_"))}
    def values(target, overrides):
        cmd = shell + '\nprintf "%s:%s" "$(target_min_free_kb "$1")" "$(target_warn_free_kb "$1")"'
        return subprocess.check_output(["sh", "-eu", "-c", cmd, "fixture", target], env={**env, **overrides}, text=True)
    for target, expected in (("pi3", "3145728:5242880"), ("pi4", "3145728:5242880"), ("zeropi2", "524288:1048576"), ("berylax", "51200:102400"), ("other", "524288:1048576")):
        require(values(target, {}) == expected, "default " + target)
    both = {"REMOTE_MIN_FREE_KB_pi3": "111", "REMOTE_WARN_FREE_KB_pi3": "222", "REMOTE_MIN_FREE_KB_pi4": "333", "REMOTE_WARN_FREE_KB_pi4": "444"}
    require(values("pi3", both) == "111:222", "pi3 independent")
    require(values("pi4", both) == "333:444", "pi4 independent")
    require(values("pi3", {"REMOTE_MIN_FREE_KB_pi4": "333", "REMOTE_WARN_FREE_KB_pi4": "444"}) == "3145728:5242880", "pi4 must not set pi3")
    require(values("pi4", {"REMOTE_MIN_FREE_KB_pi3": "111", "REMOTE_WARN_FREE_KB_pi3": "222"}) == "3145728:5242880", "pi3 must not set pi4")
    require(values("pi3", {"REMOTE_MIN_FREE_KB_pi3": "", "REMOTE_WARN_FREE_KB_pi3": ""}) == "3145728:5242880", "empty defaults")
    require(values("pi4", {"REMOTE_MIN_FREE_KB_pi4": "0", "REMOTE_WARN_FREE_KB_pi4": "0"}) == "0:0", "explicit zero")
    subprocess.run(["sh", "-n"], input=source, check=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new source file only; not a Magisk package")
    args = parser.parse_args()
    require(sha(args.base.read_bytes()) == BASE_SHA, "unexpected base archive")
    with zipfile.ZipFile(args.base) as z:
        require(z.testzip() is None and len(z.namelist()) == len(set(z.namelist())) == 44, "base archive integrity")
        original = z.read("service.sh")
    patched = patch_service(original)
    verify(patched)
    require(patch_service(original) == patched, "non-deterministic transform")
    with args.output.open("xb") as f:
        f.write(patched)
    require(args.output.read_bytes() == patched, "output readback")
    print("base_service_sha256=" + SERVICE_SHA)
    print("overlay_service_sha256=" + sha(patched))
    print("RESULT: SDD_VNEXT_M1_SPACE_POLICY_SOURCE_FIXTURES_PASS")

if __name__ == "__main__":
    main()
