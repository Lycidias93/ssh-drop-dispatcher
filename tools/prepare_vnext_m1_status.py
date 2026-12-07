#!/usr/bin/env python3
"""Prepare status/wait source only, from the exact published v4.14.7 archive."""
import argparse
from pathlib import Path
import re
import subprocess
import zipfile

from prepare_vnext_m1_space import BASE_SHA, sha, patch_service, require

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT = ROOT / "source/vnext-m1/status-service.inc.sh"
WORKFLOW_SHA = "c8a787515166b0e34e5e3d43f30e7e1e39e42fbcc8036f2b2647ad45e57f37cb"


def once(text, old, new):
    require(text.count(old) == 1, "unexpected workflow anchor")
    return text.replace(old, new, 1)


def prepare(base):
    require(sha(base.read_bytes()) == BASE_SHA, "unexpected base archive")
    with zipfile.ZipFile(base) as z:
        require(z.testzip() is None and len(z.namelist()) == len(set(z.namelist())) == 44, "base archive integrity")
        service = patch_service(z.read("service.sh")).decode()
        workflow = z.read("tools/sdd-workflow.sh")
    require(sha(workflow) == WORKFLOW_SHA, "unexpected workflow source")
    fragment = FRAGMENT.read_text()
    pattern = r"(?ms)^delivery_status\(\)\{\n.*?^\}\n\nwait_delivery\(\)\{\n.*?^\}\n(?=\nremote_verify_basic\(\)\{)"
    service, count = re.subn(pattern, lambda _: fragment, service)
    require(count == 1, "unexpected status/wait source anchor")
    workflow = workflow.decode()
    workflow = once(workflow, "preflight_collect(){\n", '''m1_workflow_file_sha256(){
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" 2>/dev/null
  elif [ -x /system/bin/toybox ]; then
    /system/bin/toybox sha256sum "$1" 2>/dev/null
  else
    return 1
  fi | awk '{print $1}' | grep -Ex '[0-9a-f]{64}'
}

preflight_collect(){
''')
    workflow = once(workflow, "  PREFLIGHT_REC=\n  PREFLIGHT_ID=\n", "  PREFLIGHT_REC=\n  PREFLIGHT_SHA256=\n  PREFLIGHT_ID=\n")
    workflow = once(workflow, '  [ -f "$PREFLIGHT_FILE" ] || { PREFLIGHT_OUTCOME=BLOCKED; PREFLIGHT_REASON=local_file_missing; return 1; }\n', '''  [ -f "$PREFLIGHT_FILE" ] && [ ! -L "$PREFLIGHT_FILE" ] || { PREFLIGHT_OUTCOME=BLOCKED; PREFLIGHT_REASON=local_file_missing_or_symlink; return 1; }
''')
    anchor = '  PREFLIGHT_ID=$(delivery_id_from_record "$PREFLIGHT_REC" 2>/dev/null || true)\n'
    workflow = once(workflow, anchor, anchor + '''  PREFLIGHT_SHA256=$(m1_workflow_file_sha256 "$PREFLIGHT_FILE" 2>/dev/null || true)
  printf '%s\\n' "$PREFLIGHT_SHA256" | grep -Eq '^[0-9a-f]{64}$' || { PREFLIGHT_OUTCOME=BLOCKED; PREFLIGHT_REASON=local_sha_unavailable; return 1; }
''')
    anchor = '  PREFLIGHT_TARGET_RESULTS=$(printf \'%s\' "$PREFLIGHT_TARGET_RESULTS" | sed \'s/^ *//\')\n'
    workflow = once(workflow, anchor, anchor + '''  [ -f "$PREFLIGHT_FILE" ] && [ ! -L "$PREFLIGHT_FILE" ] && [ "$(m1_workflow_file_sha256 "$PREFLIGHT_FILE" 2>/dev/null || true)" = "$PREFLIGHT_SHA256" ] && [ "$(record_for_file "$PREFLIGHT_FILE" 2>/dev/null || true)" = "$PREFLIGHT_REC" ] || { PREFLIGHT_OUTCOME=BLOCKED; PREFLIGHT_REASON=local_identity_changed; return 1; }
''')
    workflow = once(workflow, '    "$SERVICE" --wait-delivery "$PREFLIGHT_FILE" "$timeout" "$interval" >/dev/null 2>&1\n', '''    SDD_M1_EXPECTED_SHA256="$PREFLIGHT_SHA256" SDD_M1_EXPECTED_RECORD="$PREFLIGHT_REC" "$SERVICE" --wait-delivery "$PREFLIGHT_FILE" "$timeout" "$interval" >/dev/null 2>&1
''')
    result = {"service.sh": service.encode(), "tools/sdd-workflow.sh": workflow.encode()}
    for data in result.values():
        subprocess.run(["sh", "-n"], input=data, check=True)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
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
    print("RESULT: SDD_VNEXT_M1_STATUS_SOURCE_OVERLAY_PASS")


if __name__ == "__main__":
    main()
