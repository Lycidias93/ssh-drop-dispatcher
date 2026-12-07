#!/usr/bin/env python3
"""Source-only scan evidence publication, composing the M1 Return overlay."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from prepare_vnext_m1_return import prepare as prepare_return
from prepare_vnext_m1_status import once
from prepare_vnext_m1_space import require, sha

FRAGMENT = r'''# Scan caller owns the existing scan lock; never publish from a status read.
m1_publish_scan_index()(
  set -f
  m1_file=$1; m1_rec=$2; m1_base=$3; m1_targets=$4; m1_expected=$5
  m1_helper="$MODDIR/bin/sdd-identity-publish-arm64"
  [ -x "$m1_helper" ] || return 1
  m1_owns_scan_lock(){
    [ -d "$SCAN_LOCKDIR" ] && [ ! -L "$SCAN_LOCKDIR" ] &&
      [ -f "$SCAN_LOCKDIR/owner.pid" ] && [ ! -L "$SCAN_LOCKDIR/owner.pid" ] &&
      [ "$(cat "$SCAN_LOCKDIR/owner.pid")" = "$$" ]
  }
  m1_owns_scan_lock || return 1
  case "$m1_expected" in ''|*[!0-9a-f]*) return 1;; esac
  [ "${#m1_expected}" -eq 64 ] || return 1
  [ -f "$m1_file" ] && [ ! -L "$m1_file" ] || return 1
  [ "$(record "$m1_file")" = "$m1_rec" ] && [ "$(file_sha256_strict "$m1_file")" = "$m1_expected" ] || return 1
  m1_csv=; m1_count=0
  for m1_t in $m1_targets; do
    case "$m1_t" in ''|*[!a-z0-9_]*) return 1;; esac
    [ "${#m1_t}" -le 32 ] || return 1
    m1_count=$((m1_count+1))
    [ "$m1_count" -le 64 ] || return 1
    m1_csv="${m1_csv:+$m1_csv,}$m1_t"
  done
  [ "$m1_count" -gt 0 ] || return 1
  set -- "$STATE_DIR/identity-index-v2" "$m1_rec" "$m1_expected" "$m1_csv"
  for m1_t in $m1_targets; do
    already_done "$m1_rec" "$m1_t" || return 1
    m1_quarantined "$m1_rec" "$m1_t" && return 1
    m1_host=$(target_host "$m1_t") || return 1
    m1_dir=$(target_dir "$m1_t") || return 1
    [ -n "$m1_host" ] && [ -n "$m1_dir" ] || return 1
    m1_sha=$(remote_sha256 "$m1_host" "$m1_dir/$m1_base") || return 1
    [ "$m1_sha" = "$m1_expected" ] || return 1
    set -- "$@" "$m1_t|$m1_base|$m1_sha"
  done
  [ -f "$m1_file" ] && [ ! -L "$m1_file" ] || return 1
  [ "$(record "$m1_file")" = "$m1_rec" ] && [ "$(file_sha256_strict "$m1_file")" = "$m1_expected" ] || return 1
  for m1_t in $m1_targets; do
    already_done "$m1_rec" "$m1_t" || return 1
    m1_quarantined "$m1_rec" "$m1_t" && return 1
  done
  m1_owns_scan_lock || return 1
  "$m1_helper" "$@" >/dev/null
)
'''

def prepare(base):
    result = prepare_return(base)
    service = result["service.sh"].decode()
    service = once(service, "process_file(){\n", FRAGMENT + "\nprocess_file(){\n")
    start = '  m1_scan_expected=$(file_sha256_strict "$file" 2>/dev/null || true)\n'
    service = once(service, start, start + '  m1_scan_progress=no\n')
    anchor = '    if record_done "$rec" "$t"; then\n'
    service = once(service, anchor, anchor + '      [ "$m1_scan_expected" = "$remote_sha" ] && [ -n "$m1_scan_expected" ] && m1_scan_progress=yes\n')
    # Only the normal completion branch, not legacy skip/recovery branches.
    anchor = '    record_complete "$rec"\n    release_sortify_marker "$file" "$base" "$rec" "$targets" "all_targets_done"\n    log "KEEP local file=$base"\n'
    replacement = '''    if [ "$m1_scan_progress" = yes ]; then
      m1_publish_scan_index "$file" "$rec" "$base" "$targets" "$m1_scan_expected" ||
        log "WARN identity_index publication_failed file=$base delivery_state=unchanged"
    fi
''' + anchor
    service = once(service, anchor, replacement)
    subprocess.run(["sh", "-n"], input=service.encode(), check=True)
    result["service.sh"] = service.encode()
    return result


def fixture(helper):
    # All target proofs are synthetic; no service, SSH, SCP or device execution.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        state = root / "state"
        state.mkdir(mode=0o700)
        mod = root / "mod/bin"
        mod.mkdir(parents=True)
        (mod / "sdd-identity-publish-arm64").symlink_to(helper.resolve())
        artifact = root / "targets-pi3-pi4-fixture.txt"
        artifact.write_bytes(b"fixture\n")
        script = root / "fixture.sh"
        script.write_text(r'''
set -eu
STATE_DIR=$1; MODDIR=$2; artifact=$3
SCAN_LOCKDIR="$STATE_DIR/scan.lock"
mkdir "$SCAN_LOCKDIR"
printf '%s\n' "$$" > "$SCAN_LOCKDIR/owner.pid"
record(){ printf '%s|' "$(basename "$1")"; cksum "$1" | awk '{printf "%s:%s",$1,$2}'; }
file_sha256_strict(){ sha256sum "$1" | awk '{print $1}'; }
already_done(){ [ "$2" != "$missing" ]; }
m1_quarantined(){ [ "$2" = "$quar" ]; }
target_host(){ printf '%s' "$1"; }
target_dir(){ printf '/synthetic'; }
remote_sha256(){
  if [ "$1" = "$mutate" ]; then printf changed > "$artifact"; fi
  if [ "$1" = "$lose_lock" ]; then printf '0\n' > "$SCAN_LOCKDIR/owner.pid"; fi
  if [ "$1" = "$mismatch" ]; then printf '%064d' 1; else printf '%s' "$digest"; fi
}
''' + FRAGMENT + r'''
rec=$(record "$artifact")
base=$(basename "$artifact")
digest=$(file_sha256_strict "$artifact")
missing=; quar=; mutate=; mismatch=; lose_lock=
expect_fail(){ if m1_publish_scan_index "$@"; then echo unexpected_publish >&2; exit 1; fi; }
missing=pi4
expect_fail "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
missing=; quar=pi4
expect_fail "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
quar=; mismatch=pi4
expect_fail "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
mismatch=; mutate=pi4
expect_fail "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
mutate=; printf 'fixture\n' > "$artifact"
lose_lock=pi4
expect_fail "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
lose_lock=; printf '%s\n' "$$" > "$SCAN_LOCKDIR/owner.pid"
expect_fail "$artifact" "$rec" "$base" 'pi3 pi3' "$digest"
test ! -e "$STATE_DIR/identity-index-v2"
m1_publish_scan_index "$artifact" "$rec" "$base" 'pi4 pi3' "$digest"
test "$(find "$STATE_DIR/identity-index-v2" -name '*.json' -type f | wc -l)" -eq 1
m1_publish_scan_index "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
test "$(find "$STATE_DIR/identity-index-v2" -name '*.json' -type f | wc -l)" -eq 1
expect_fail "$artifact" "$rec" "$base" 'pi3' "$digest"
test "$(find "$STATE_DIR/identity-index-v2" -name '*.json' -type f | wc -l)" -eq 1
original_digest=$digest
printf 'changed' > "$artifact"
digest=$(file_sha256_strict "$artifact")
expect_fail "$artifact" "$(record "$artifact")" "$base" 'pi3 pi4' "$digest"
printf 'fixture\n' > "$artifact"
digest=$original_digest
alias=$(dirname "$artifact")/'targets-pi3-pi4-fixture (1).txt'
cp "$artifact" "$alias"
expect_fail "$alias" "$(record "$alias")" "$(basename "$alias")" 'pi3 pi4' "$digest"
test "$(find "$STATE_DIR/identity-index-v2" -name '*.json' -type f | wc -l)" -eq 1
mv "$STATE_DIR/identity-index-v2" "$STATE_DIR/index-original"
ln -s "$STATE_DIR/index-original" "$STATE_DIR/identity-index-v2"
expect_fail "$artifact" "$rec" "$base" 'pi3 pi4' "$digest"
test -L "$STATE_DIR/identity-index-v2"
test "$(find "$STATE_DIR/index-original" -name '*.json' -type f | wc -l)" -eq 1
''')
        subprocess.run(["sh", str(script), str(state), str(root / "mod"), str(artifact)], check=True)
    print("RESULT: SDD_VNEXT_M1_SCAN_INDEX_FIXTURES_PASS")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--helper", required=True, type=Path)
    args = p.parse_args()
    require(not args.output.exists(), "output already exists")
    fixture(args.helper)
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
    print("RESULT: SDD_VNEXT_M1_SCAN_INDEX_SOURCE_OVERLAY_PASS")


if __name__ == "__main__":
    main()
