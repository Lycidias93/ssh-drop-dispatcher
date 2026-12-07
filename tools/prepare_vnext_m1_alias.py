#!/usr/bin/env python3
"""Source-only exact-target alias reuse, composing the M1 scan overlay."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from prepare_vnext_m1_scan_index import prepare as prepare_scan
from prepare_vnext_m1_status import once
from prepare_vnext_m1_space import require, sha

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = r'''canonical_name(){
  printf '%s' "$1" | "$SED_BIN" -E 's/(.*) \([1-9][0-9]*\)(\.[^/]+)$/\1\2/'
}
'''
FRAGMENT = r'''# Return 0 means handled or blocked; 1 permits the normal delivery path.
# Alias reuse must never invent a done row or bind a different remote filename.
handle_duplicate_alias()(
  set -f
  m1_file=$1; m1_rec=$2; m1_route=$3
  m1_base=$("$BASENAME_BIN" "$m1_file")
  m1_canon=$(canonical_name "$m1_base")
  m1_helper="$MODDIR/bin/sdd-identity-status-arm64"
  m1_block(){ log "WARN identity_scan_blocked file=$m1_base reason=$1"; return 0; }
  m1_scan_lock_owned(){
    [ -d "$SCAN_LOCKDIR" ] && [ ! -L "$SCAN_LOCKDIR" ] &&
      [ -f "$SCAN_LOCKDIR/owner.pid" ] && [ ! -L "$SCAN_LOCKDIR/owner.pid" ] &&
      [ "$(cat "$SCAN_LOCKDIR/owner.pid")" = "$$" ]
  }
  m1_scan_lock_owned || { m1_block scan_lock_unavailable; return 0; }
  [ -x "$m1_helper" ] || { m1_block identity_helper_unavailable; return 0; }
  [ -f "$m1_file" ] && [ ! -L "$m1_file" ] || { m1_block invalid_source; return 0; }
  [ -n "$m1_route" ] && [ "$(targets_for "$m1_base")" = "$m1_route" ] ||
    { m1_block target_route_changed; return 0; }
  m1_expected=$(file_sha256_strict "$m1_file") || { m1_block local_sha_unavailable; return 0; }
  [ "$(record "$m1_file")" = "$m1_rec" ] || { m1_block local_record_changed; return 0; }
  m1_plan=$("$m1_helper" plan "$STATE_DIR/identity-index-v2" "$m1_base" "$m1_expected" "$m1_rec" $m1_route) ||
    { m1_block identity_plan_unavailable; return 0; }
  m1_kind=$(m1_field "$m1_plan" outcome)
  m1_reason=$(m1_field "$m1_plan" reason)
  case "$m1_kind" in
    READY_EXACT)
      # Legacy digest markers can only raise a migration warning, never PASS.
      # Explicit numeric dash/date/build suffixes remain literal names.
      if [ "$m1_base" != "$m1_canon" ] && [ "$m1_reason" = legacy_candidate ]; then
        if complete_recorded "$m1_rec"; then
          m1_status=$(delivery_status "$m1_file" "$m1_expected" "$m1_rec") ||
            { m1_block legacy_alias_unverified; return 0; }
          [ "$(m1_field "$m1_status" identity_outcome)" = PASS_EXACT ] ||
            { m1_block legacy_alias_unverified; return 0; }
          m1_scan_lock_owned && [ -f "$m1_file" ] && [ ! -L "$m1_file" ] &&
            [ "$(record "$m1_file")" = "$m1_rec" ] && [ "$(file_sha256_strict "$m1_file")" = "$m1_expected" ] ||
            { m1_block source_or_lock_changed; return 0; }
          return 0
        fi
        if [ -e "$SORTIFY_RELEASE_DIR/$m1_expected.env" ] || [ -L "$SORTIFY_RELEASE_DIR/$m1_expected.env" ] ||
          canonical_complete_for_name_targets "$m1_canon" "$m1_route" || sortify_marker_for_base "$m1_canon"; then
          m1_block legacy_alias_migration_required
          return 0
        fi
      fi
      return 1 ;;
    READY_ALIAS)
      duplicate_alias_guard_enabled || { m1_block alias_reuse_disabled; return 0; }
      m1_remote=$(m1_field "$m1_plan" remote_name)
      m1_legacy=$(m1_field "$m1_plan" legacy_record)
      m1_status=$(delivery_status "$m1_file" "$m1_expected" "$m1_rec") ||
        { m1_block alias_target_evidence_unverified; return 0; }
      [ "$(m1_field "$m1_status" identity_outcome)" = PASS_ALIAS_REUSED ] &&
        [ "$(m1_field "$m1_status" effective_remote_name)" = "$m1_remote" ] &&
        [ "$(m1_field "$m1_status" rec)" = "$m1_legacy" ] &&
        [ "$(m1_field "$m1_status" m1_expected_sha256)" = "$m1_expected" ] ||
        { m1_block alias_plan_changed; return 0; }
      m1_scan_lock_owned && [ -f "$m1_file" ] && [ ! -L "$m1_file" ] &&
        [ "$(record "$m1_file")" = "$m1_rec" ] && [ "$(file_sha256_strict "$m1_file")" = "$m1_expected" ] &&
        [ "$(targets_for "$m1_base")" = "$m1_route" ] ||
        { m1_block source_or_lock_changed; return 0; }
      notify_duplicate_alias_once INFO duplicate_alias "$m1_base" "$m1_canon" "$m1_expected" "$m1_route"
      log "INFO identity_alias_reused file=$m1_base remote_name=$m1_remote policy=$PIDD_POLICY_VERSION"
      return 0 ;;
    FAIL_SHA_CONFLICT|FAIL_TARGET_CONFLICT|FAIL_TERMINAL_DELIVERY)
      m1_block "$m1_kind"; return 0 ;;
    *) m1_block invalid_identity_plan; return 0 ;;
  esac
)
'''


def prepare(base):
    result = prepare_scan(base)
    service = result["service.sh"].decode()
    for name, fragment in (("canonical_name", CANONICAL), ("handle_duplicate_alias", FRAGMENT)):
        pattern = rf"(?ms)^{name}\(\)\{{\n.*?^\}}\n"
        service, count = re.subn(pattern, lambda _: fragment, service)
        require(count == 1, "unexpected alias source anchor: " + name)
    # Quarantine rows from historical canonical collisions must still be honored
    # in the regular transfer loop, not merely when every target is quarantined.
    anchor = '    quarantined "$rec" "$t" remote_sha && continue\n'
    service = once(service, anchor, anchor + '    quarantined "$rec" "$t" canonical_collision && continue\n')
    subprocess.run(["sh", "-n"], input=service.encode(), check=True)
    result["service.sh"] = service.encode()
    return result


def fixture(status_helper, scan_helper):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        state = root / "state"
        state.mkdir(mode=0o700)
        mod = root / "mod/bin"
        mod.mkdir(parents=True)
        (mod / "sdd-identity-status-arm64").symlink_to(status_helper.resolve())
        scan = root / "scan"
        scan.mkdir()
        remote = root / "remote"
        for target in ("pi3", "pi4"):
            (remote / target).mkdir(parents=True)
        script = root / "fixture.sh"
        script.write_text(r'''
set -eu
STATE_DIR=$1; MODDIR=$2; DROP_DISPATCH_SCAN_DIR=$3; REMOTE=$4; PUBLISH=$5
SCAN_LOCKDIR="$STATE_DIR/scan.lock"
SORTIFY_RELEASE_DIR="$STATE_DIR/markers"
mkdir "$SCAN_LOCKDIR" "$SORTIFY_RELEASE_DIR"
printf '%s\n' "$$" > "$SCAN_LOCKDIR/owner.pid"
DONE_FILE="$STATE_DIR/done"; COMPLETE_DB="$STATE_DIR/complete"; QUAR_DB="$STATE_DIR/quar"
touch "$DONE_FILE" "$COMPLETE_DB" "$QUAR_DB"
PIDD_POLICY_VERSION=v4115
BASENAME_BIN=basename; SED_BIN=sed; GREP_BIN=grep
is_partial(){ return 1; }; is_sidecar(){ return 1; }; is_supported(){ return 0; }
targets_for(){ printf '%s' "$route"; }
record(){ printf '%s|' "$(basename "$1")"; cksum "$1" | awk '{printf "%s:%s",$1,$2}'; }
file_sha256_strict(){ sha256sum "$1" | awk '{printf "%s",$1}'; }
already_done(){ grep -Fqx "$1|target=$2" "$DONE_FILE"; }
complete_recorded(){ grep -Fqx "$1" "$COMPLETE_DB"; }
target_host(){ printf '%s' "$1"; }
target_dir(){ printf '%s/%s' "$REMOTE" "$1"; }
remote_sha256(){
  [ -f "$2" ] || return 1
  if [ "$1" = "$mutate" ]; then printf changed > "$alias"; fi
  if [ "$1" = "$lose_lock" ]; then printf '0\n' > "$SCAN_LOCKDIR/owner.pid"; fi
  file_sha256_strict "$2"
}
canonical_complete_for_name_targets(){ return 1; }
sortify_marker_for_base(){ return 1; }
duplicate_alias_guard_enabled(){ [ "$enabled" = yes ]; }
notify_duplicate_alias_once(){ printf '%s\n' "$*" >> "$STATE_DIR/notice"; }
log(){ printf '%s\n' "$*" >> "$STATE_DIR/log"; }
''' + (ROOT / "source/vnext-m1/status-service.inc.sh").read_text() + CANONICAL + FRAGMENT + r'''
name=targets-pi3-pi4__fixture.txt
base="$DROP_DISPATCH_SCAN_DIR/$name"
alias="$DROP_DISPATCH_SCAN_DIR/targets-pi3-pi4__fixture (1).txt"
dash="$DROP_DISPATCH_SCAN_DIR/targets-pi3-pi4__fixture-2026.txt"
printf 'fixture\n' > "$base"; cp "$base" "$alias"; cp "$base" "$dash"
rec=$(record "$base"); ar=$(record "$alias"); digest=$(file_sha256_strict "$base")
route='pi3 pi4'; enabled=yes; mutate=; lose_lock=
expect_continue(){ if handle_duplicate_alias "$1" "$(record "$1")" "$route"; then echo unexpected_block >&2; exit 1; fi; }
expect_block(){ handle_duplicate_alias "$1" "$(record "$1")" "$route"; }
expect_continue "$alias"
touch "$SORTIFY_RELEASE_DIR/$digest.env"
expect_block "$alias"
grep -q legacy_alias_migration_required "$STATE_DIR/log"
test ! -e "$STATE_DIR/notice"
expect_continue "$dash"
test "$(canonical_name "$(basename "$dash")")" = "$(basename "$dash")"
printf '%s\n' "$ar" > "$COMPLETE_DB"
expect_block "$alias"
grep -q legacy_alias_unverified "$STATE_DIR/log"
: > "$COMPLETE_DB"
rm "$SORTIFY_RELEASE_DIR/$digest.env"
for t in pi3 pi4; do cp "$base" "$REMOTE/$t/$name"; printf '%s|target=%s\n' "$rec" "$t" >> "$DONE_FILE"; done
printf '%s\n' "$rec" > "$COMPLETE_DB"
"$PUBLISH" "$STATE_DIR/identity-index-v2" "$rec" "$digest" pi3,pi4 "pi3|$name|$digest" "pi4|$name|$digest"
expect_block "$alias"
test "$(wc -l < "$STATE_DIR/notice")" -eq 1
grep -q identity_alias_reused "$STATE_DIR/log"
route=pi3
expect_block "$alias"
grep -q FAIL_TARGET_CONFLICT "$STATE_DIR/log"
route='pi4 pi3'
expect_block "$alias"
test "$(wc -l < "$STATE_DIR/notice")" -eq 2
route='pi3 pi4'
printf changed > "$alias"
expect_block "$alias"
grep -q FAIL_SHA_CONFLICT "$STATE_DIR/log"
cp "$base" "$alias"
rm "$REMOTE/pi4/$name"
expect_block "$alias"
cp "$base" "$REMOTE/pi4/$name"
printf changed > "$REMOTE/pi4/$name"
expect_block "$alias"
cp "$base" "$REMOTE/pi4/$name"
printf '%s|target=pi4|reason=verify|policy=v4115\n' "$rec" > "$QUAR_DB"
expect_block "$alias"
: > "$QUAR_DB"
mutate=pi4
expect_block "$alias"
mutate=; cp "$base" "$alias"
lose_lock=pi4
expect_block "$alias"
lose_lock=; printf '%s\n' "$$" > "$SCAN_LOCKDIR/owner.pid"
enabled=no
expect_block "$alias"
enabled=yes
test "$(wc -l < "$STATE_DIR/notice")" -eq 2
test "$(cat "$COMPLETE_DB")" = "$rec"
test "$(wc -l < "$DONE_FILE")" -eq 2
test ! -s "$QUAR_DB"
test "$(find "$STATE_DIR/identity-index-v2" -type f | wc -l)" -eq 1
expect_continue "$dash"
# Reuse in the reverse direction (the original indexed filename is an alias).
mv "$STATE_DIR/identity-index-v2" "$STATE_DIR/index-original"
an=$(basename "$alias")
for t in pi3 pi4; do cp "$alias" "$REMOTE/$t/$an"; done
printf '%s|target=pi3\n%s|target=pi4\n' "$ar" "$ar" > "$DONE_FILE"
printf '%s\n' "$ar" > "$COMPLETE_DB"
"$PUBLISH" "$STATE_DIR/identity-index-v2" "$ar" "$digest" pi3,pi4 "pi3|$an|$digest" "pi4|$an|$digest"
expect_block "$base"
test "$(wc -l < "$STATE_DIR/notice")" -eq 3
test "$(cat "$COMPLETE_DB")" = "$ar"
test "$(wc -l < "$DONE_FILE")" -eq 2
# Corrupted evidence blocks the candidate; it cannot fall back to transfer.
printf broken > "$STATE_DIR/identity-index-v2/untrusted.json"
expect_block "$base"
test "$(wc -l < "$STATE_DIR/notice")" -eq 3
grep -q FAIL_TERMINAL_DELIVERY "$STATE_DIR/log"
''')
        subprocess.run(["sh", str(script), str(state), str(root / "mod"), str(scan), str(remote), str(scan_helper.resolve())], check=True)
    print("RESULT: SDD_VNEXT_M1_ALIAS_REUSE_FIXTURES_PASS")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--status-helper", required=True, type=Path)
    p.add_argument("--scan-helper", required=True, type=Path)
    args = p.parse_args()
    require(not args.output.exists(), "output already exists")
    fixture(args.status_helper, args.scan_helper)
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
    print("RESULT: SDD_VNEXT_M1_ALIAS_SOURCE_OVERLAY_PASS")


if __name__ == "__main__":
    main()
