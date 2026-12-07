#!/usr/bin/env python3
"""Source-only M1 Sortify v2 overlay from the exact accepted v4.14.7 archive."""
import argparse
from pathlib import Path
import re
import subprocess

from prepare_vnext_m1_scheduler import prepare as prepare_scheduler
from prepare_vnext_m1_space import require, sha
from prepare_vnext_m1_status import once

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "source/vnext-m1/sortify-marker-v2.inc.sh"
WRITER = ROOT / "source/vnext-m1/sortify-marker-writer.inc.sh"


def prepare(base):
    result = prepare_scheduler(base)
    service = result["service.sh"].decode()
    service, count = re.subn(r"(?ms)^release_sortify_marker\(\)\{\n.*?^\}\n",
                             lambda _: CONTRACT.read_text() + "\n" + WRITER.read_text(), service)
    require(count == 1, "unexpected legacy marker writer")
    # New delivery, interrupted completion, and previously verified exact delivery.
    old = 'release_sortify_marker "$file" "$base" "$rec" "$targets" "all_targets_done"'
    require(service.count(old) == 2, "unexpected completion callsites")
    service = service.replace(old, old + ' "$m1_scan_expected" || true')
    service = once(service, '  if complete_recorded "$rec"; then\n    notify_already_present "$file" "$rec" "$targets"',
        '  if complete_recorded "$rec"; then\n    release_sortify_marker "$file" "$base" "$rec" "$targets" "recover_complete" "$m1_scan_expected" || true\n    notify_already_present "$file" "$rec" "$targets"')
    # Queue skips previously completed files; retry missing publication without re-delivery.
    for condition in ('complete_recorded "$rec"', 'fully_done_or_blocked "$rec" "$targets"'):
        anchor = '  if ' + condition + '; then\n    notify_already_present "$f" "$rec" "$targets"'
        service = once(service, anchor, '  if ' + condition + '; then\n    release_sortify_marker "$f" "$b" "$rec" "$targets" "recover_complete" || true\n    notify_already_present "$f" "$rec" "$targets"')
    # Reuse the fresh status already obtained by alias handling.
    anchor = '          return 0\n        fi\n        if [ -e "$SORTIFY_RELEASE_DIR/$m1_expected.env" ]'
    service = once(service, anchor,
        '          m1_release_marker_v2 "$m1_file" "$m1_base" "$m1_rec" "$m1_route" "$m1_expected" "$m1_status" || log "WARN sortify_v2 marker_not_published file=$m1_base"\n' + anchor)
    anchor = '      notify_duplicate_alias_once INFO duplicate_alias "$m1_base" "$m1_canon" "$m1_expected" "$m1_route"\n'
    service = once(service, anchor, '      m1_release_marker_v2 "$m1_file" "$m1_base" "$m1_rec" "$m1_route" "$m1_expected" "$m1_status" || log "WARN sortify_v2 marker_not_published file=$m1_base"\n' + anchor)
    subprocess.run(["sh", "-n"], input=service.encode(), check=True)
    result["service.sh"] = service.encode()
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
    print("RESULT: SDD_VNEXT_M1_SORTIFY_V2_SOURCE_OVERLAY_PASS")


if __name__ == "__main__":
    main()
