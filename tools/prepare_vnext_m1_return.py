#!/usr/bin/env python3
"""Source-only Return binding restoration on the exact M1 status overlay."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from prepare_vnext_m1_status import prepare as prepare_status, once
from prepare_vnext_m1_space import require, sha

FRAGMENT = r'''# M1: publish a Return v1 binding only for the verified delivery.
# Never infer the artifact SHA from a legacy done row or rebind an old ID.
m1_record_return_binding()(
  m1_rec=$1; m1_target=$2; m1_file=$3
  m1_expected=$4; m1_remote=$5
  [ "$m1_expected" = "$m1_remote" ] || return 1
  case "$m1_expected" in ''|*[!0-9a-f]*) return 1;; esac
  [ "${#m1_expected}" -eq 64 ] || return 1
  case "$m1_target" in ''|*[!a-z0-9_-]*) return 1;; esac
  [ "${#m1_target}" -le 32 ] || return 1
  [ -f "$m1_file" ] && [ ! -L "$m1_file" ] || return 1
  [ "$(record "$m1_file")" = "$m1_rec" ] || return 1
  [ "$(file_sha256_strict "$m1_file")" = "$m1_expected" ] || return 1
  already_done "$m1_rec" "$m1_target" || return 1
  m1_digest=$(printf '%s' "$m1_rec" | "$TOYBOX_BIN" sha256sum | "$GREP_BIN" -E '^[0-9a-f]{64}[[:space:]]' | while read -r h rest; do printf '%s' "$h"; done)
  printf '%s\n' "$m1_digest" | "$GREP_BIN" -Eq '^[0-9a-f]{64}$' || return 1
  m1_id=SDD-$(printf '%s' "$m1_digest" | "$SED_BIN" 's/^\(.\{16\}\).*/\1/')
  m1_root="$STATE_DIR/delivery-bindings"; m1_dir="$m1_root/$m1_id"
  m1_final="$m1_dir/$m1_target.json"
  umask 077
  [ ! -L "$m1_root" ] && [ ! -L "$m1_dir" ] || return 1
  "$MKDIR_BIN" -p "$m1_dir" || return 1
  [ -d "$m1_root" ] && [ -d "$m1_dir" ] && [ ! -L "$m1_root" ] && [ ! -L "$m1_dir" ] || return 1
  "$CHMOD_BIN" 700 "$m1_root" "$m1_dir" || return 1
  # Same identity is idempotent; mismatched existing binding is not rewritten.
  m1_binding_matches(){
    [ -f "$m1_final" ] && [ ! -L "$m1_final" ] || return 1
    [ "$("$WC_BIN" -c < "$m1_final")" -le 1024 ] || return 1
    [ "$("$WC_BIN" -l < "$m1_final")" -eq 1 ] || return 1
    m1_existing=$(cat "$m1_final") || return 1
    [ "$("$WC_BIN" -c < "$m1_final")" -eq "$(printf '%s\n' "$m1_existing" | "$WC_BIN" -c)" ] || return 1
    "$GREP_BIN" -Eq '^\{"schema":"SDD_DELIVERY_BINDING_V1","deliveryId":"'"$m1_id"'","artifactSha256":"'"$m1_expected"'","target":"'"$m1_target"'","completedEpoch":[0-9]+,"remoteShaVerified":true\}$' "$m1_final"
  }
  if [ -e "$m1_final" ] || [ -L "$m1_final" ]; then m1_binding_matches; return $?; fi
  m1_epoch=$("$DATE_BIN" +%s) || return 1
  case "$m1_epoch" in ''|*[!0-9]*) return 1;; esac
  m1_tmp=$("$MKTEMP_BIN" "$m1_dir/.binding.XXXXXX") || return 1
  trap '"$RM_BIN" -f "$m1_tmp"' 0
  trap 'exit 1' 1 2 3 15
  printf '{"schema":"SDD_DELIVERY_BINDING_V1","deliveryId":"%s","artifactSha256":"%s","target":"%s","completedEpoch":%s,"remoteShaVerified":true}\n' "$m1_id" "$m1_expected" "$m1_target" "$m1_epoch" > "$m1_tmp" || return 1
  "$CHMOD_BIN" 600 "$m1_tmp" || return 1
  # Reconfirm artifact and legacy identity after staging.
  [ -f "$m1_file" ] && [ ! -L "$m1_file" ] || return 1
  [ "$(record "$m1_file")" = "$m1_rec" ] && [ "$(file_sha256_strict "$m1_file")" = "$m1_expected" ] || return 1
  "$TOYBOX_BIN" ln -T "$m1_tmp" "$m1_final" 2>/dev/null || m1_binding_matches || return 1
  m1_binding_matches
)
'''

def prepare(base):
    result = prepare_status(base)
    service = result["service.sh"].decode()
    service = once(service, "process_file(){\n", FRAGMENT + "\nprocess_file(){\n")
    start = '  record_delivery_latency "$file" "$base" process_start\n'
    service = once(service, start, start + '  m1_scan_expected=$(file_sha256_strict "$file" 2>/dev/null || true)\n')
    anchor = '    record_done "$rec" "$t"\n    clear_inflight "$rec" "$t"\n'
    replacement = '''    if record_done "$rec" "$t"; then
      m1_record_return_binding "$rec" "$t" "$file" "$m1_scan_expected" "$remote_sha" ||
        log "WARN return_binding write_failed file=$base target=$t delivery_state=unchanged"
    fi
    clear_inflight "$rec" "$t"
'''
    service = once(service, anchor, replacement)
    subprocess.run(["sh", "-n"], input=service.encode(), check=True)
    result["service.sh"] = service.encode()
    return result


def fixture():
    # No dispatcher, SSH, SCP, Android state, or actual service execution.
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        toybox = root / "toybox"
        toybox.write_text('#!/bin/sh\nexec "$@"\n')
        toybox.chmod(0o700)
        artifact = root / "target-pi3-fixture.txt"
        artifact.write_bytes(b"fixture\n")
        script = root / "fixture.sh"
        script.write_text(r'''
set -eu
STATE_DIR=$1; TOYBOX_BIN=$2; artifact=$3
GREP_BIN=grep; SED_BIN=sed; MKDIR_BIN=mkdir; CHMOD_BIN=chmod
DATE_BIN=date; MKTEMP_BIN=mktemp; RM_BIN=rm; WC_BIN=wc
record(){ printf '%s|' "$(basename "$1")"; cksum "$1" | awk '{printf "%s:%s",$1,$2}'; }
file_sha256_strict(){ sha256sum "$1" | awk '{print $1}'; }
already_done(){ [ "$2" != absent ]; }
''' + FRAGMENT + r'''
rec=$(record "$artifact")
digest=$(file_sha256_strict "$artifact")
expect_fail(){ if m1_record_return_binding "$@"; then echo unexpected_binding >&2; exit 1; fi; }
expect_fail "$rec" pi3 "$artifact" "$digest" invalid
expect_fail "$rec" absent "$artifact" "$digest" "$digest"
expect_fail wrong pi3 "$artifact" "$digest" "$digest"
test ! -e "$STATE_DIR/delivery-bindings"
m1_record_return_binding "$rec" pi3 "$artifact" "$digest" "$digest"
id=SDD-$(printf '%s' "$rec" | sha256sum | cut -c1-16)
binding="$STATE_DIR/delivery-bindings/$id/pi3.json"
original=$(cat "$binding")
m1_record_return_binding "$rec" pi3 "$artifact" "$digest" "$digest"
test "$(cat "$binding")" = "$original"
printf 'changed' > "$artifact"
expect_fail "$rec" pi4 "$artifact" "$digest" "$digest"
test ! -e "$STATE_DIR/delivery-bindings/$id/pi4.json"
printf 'fixture\n' > "$artifact"
printf '%s\nextra' "$original" > "$binding"
expect_fail "$rec" pi3 "$artifact" "$digest" "$digest"
printf 'conflict\n' > "$binding"
expect_fail "$rec" pi3 "$artifact" "$digest" "$digest"
test "$(cat "$binding")" = conflict
ln -s "$binding" "$STATE_DIR/delivery-bindings/$id/pi4.json"
expect_fail "$rec" pi4 "$artifact" "$digest" "$digest"
test -L "$STATE_DIR/delivery-bindings/$id/pi4.json"
test -z "$(find "$STATE_DIR" -name '.binding.*' -print)"
''')
        state = root / "state"
        state.mkdir(mode=0o700)
        subprocess.run(["sh", str(script), str(state), str(toybox), str(artifact)], check=True)
    print("RESULT: SDD_VNEXT_M1_RETURN_BINDING_FIXTURES_PASS")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    require(not args.output.exists(), "output already exists")
    fixture()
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
    print("RESULT: SDD_VNEXT_M1_RETURN_SOURCE_OVERLAY_PASS")


if __name__ == "__main__":
    main()
