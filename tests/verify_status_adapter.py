#!/usr/bin/env python3
"""Synthetic status/wait fixtures against the real read-only Go helper."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

FRAGMENT = Path(sys.argv[1]).resolve()
HELPER = Path(sys.argv[2]).resolve()

def sha(data):
    return hashlib.sha256(data).hexdigest()

with tempfile.TemporaryDirectory(prefix="sdd-m1-status-fixture-") as temp:
    root = Path(temp)
    state = root / "state"
    state.mkdir(mode=0o700)
    index = state / "identity-index-v2"
    index.mkdir(mode=0o700)
    mod = root / "module"
    (mod / "bin").mkdir(parents=True)
    shutil.copy2(HELPER, mod / "bin/sdd-identity-status-arm64")
    scan = root / "scan"
    scan.mkdir()
    remote = root / "remote"
    for t in ("pi3", "pi4"):
        (remote / t).mkdir(parents=True)
    done = state / "dispatch.done"
    complete = state / "dispatch.complete"
    quar = state / "dispatch.quarantined"
    for path in (done, complete, quar):
        path.touch()
    name = "targets-pi3-pi4__file.zip"
    alias = "targets-pi3-pi4__file (1).zip"
    file = scan / name
    data = b"verified fixture bytes\n"
    file.write_bytes(data)
    expected = sha(data)
    crc, size, *_ = subprocess.check_output(["cksum", str(file)], text=True).split()
    record = f"{name}|{crc}:{size}"
    alias_record = f"{alias}|{crc}:{size}"
    for t in ("pi3", "pi4"):
        (remote / t / name).write_bytes(data)
    done.write_text(f"{record}|target=pi3\n{record}|target=pi4\n")
    complete.write_text(record + "\n")
    shell = r'''
. "$FIX_FRAGMENT"
MODDIR=$FIX_MODULE; STATE_DIR=$FIX_STATE; DROP_DISPATCH_SCAN_DIR=$FIX_SCAN
DONE_FILE=$STATE_DIR/dispatch.done; COMPLETE_DB=$STATE_DIR/dispatch.complete; QUAR_DB=$STATE_DIR/dispatch.quarantined
PIDD_POLICY_VERSION=v4115
BASENAME_BIN=basename; SED_BIN=sed; GREP_BIN=grep; MKTEMP_BIN=mktemp; RM_BIN=rm; CAT_BIN=cat; DATE_BIN=date; SLEEP_BIN=fixture_sleep
is_partial(){ return 1; }; is_sidecar(){ return 1; }; is_supported(){ return 0; }
targets_for(){ printf '%s' "${FIX_TARGETS:-pi3 pi4}"; }
record(){ printf '%s|' "$(basename "$1")"; cksum "$1" | awk '{printf "%s:%s",$1,$2}'; }
file_sha256_strict(){ sha256sum "$1" | awk '{printf "%s",$1}'; }
already_done(){ grep -Fqx "$1|target=$2" "$DONE_FILE"; }
complete_recorded(){ grep -Fqx "$1" "$COMPLETE_DB"; }
target_host(){ printf '%s' "$1"; }
target_dir(){ printf '%s/%s' "$FIX_REMOTE" "$1"; }
remote_sha256(){
  [ -f "$2" ] || return 1
  if [ "${FIX_CHANGE_ON_REMOTE:-no}" = yes ]; then printf 'mutated\n' > "$FIX_SCAN/$FIX_NAME"; fi
  sha256sum "$2" | awk '{printf "%s",$1}'
}
fixture_sleep(){
  printf 'sleep\n' >> "$FIX_STATE/sleeps"
  if [ "${FIX_CHANGE_ON_SLEEP:-no}" = yes ]; then printf 'changed\n' > "$FIX_SCAN/$FIX_NAME"; fi
}
case "$1" in status) delivery_status "$2" ;; wait) wait_delivery "$2" 10 2 ;; esac
'''
    env = dict(os.environ, FIX_FRAGMENT=str(FRAGMENT), FIX_MODULE=str(mod), FIX_STATE=str(state), FIX_SCAN=str(scan), FIX_REMOTE=str(remote), FIX_NAME=name)
    def run(label, want, rc, requested=name, mode="status", **extra):
        result = subprocess.run(["sh", "-c", shell, "fixture", mode, requested], env={**env, **extra}, capture_output=True, text=True, timeout=15)
        outcomes = [line.split("=", 1)[1] for line in result.stdout.splitlines() if line.startswith("identity_outcome=")]
        if result.returncode != rc or not outcomes or outcomes[-1] != want:
            raise AssertionError((label, result.returncode, result.stdout, result.stderr))
        if rc != 0 and "final_gate=PASS" in result.stdout.splitlines():
            raise AssertionError((label, "false PASS", result.stdout))
        print("PASS", label)
        return result.stdout
    run("exact local all target SHA", "PASS_EXACT", 0)
    (remote / "pi4" / name).write_bytes(b"mismatch")
    run("done plus wrong remote SHA", "FAIL_SHA_CONFLICT", 2)
    run("wait stops on terminal SHA", "FAIL_SHA_CONFLICT", 2, mode="wait")
    assert not (state / "sleeps").exists()
    (remote / "pi4" / name).write_bytes(data)
    done.write_text(f"{record}|target=pi3\n")
    run("partial target pending", "PENDING", 1)
    run("wait pins SHA across polls", "FAIL_SHA_CONFLICT", 2, mode="wait", FIX_CHANGE_ON_SLEEP="yes")
    file.write_bytes(data)
    done.write_text(f"{record}|target=pi3\n{record}|target=pi4\n")
    quar.write_text(f"{record}|target=pi4|reason=remote_sha|policy=v4115\n")
    run("quarantine beats success", "FAIL_QUARANTINED", 2)
    quar.write_text("")
    file.unlink()
    run("missing local with legacy history alone", "FAIL_TERMINAL_DELIVERY", 2)
    run("missing local with caller-pinned exact identity", "PASS_EXACT", 0, SDD_M1_EXPECTED_SHA256=expected, SDD_M1_EXPECTED_RECORD=record)
    # Synthetic canonical v2 evidence only; no production state or trust change.
    row = {"schema":"SDD_IDENTITY_INDEX_V2","policy":"v4115","legacyRecord":record,"legacyDeliveryId":"SDD-"+sha(record.encode())[:16],"semanticName":name,"remoteName":name,"sha256":expected,"targets":["pi3","pi4"],"proofs":[{"target":t,"remoteName":name,"remoteSha256":expected} for t in ("pi3","pi4")]}
    raw = json.dumps(row, separators=(",", ":")).encode()
    path = index / (sha(raw) + ".json")
    path.write_bytes(raw); path.chmod(0o600)
    run("missing local with unique exact index", "PASS_EXACT", 0)
    (scan / alias).write_bytes(data)
    run("alias actual remote name verified", "PASS_ALIAS_REUSED", 0, requested=alias)
    run("alias target mismatch", "FAIL_TARGET_CONFLICT", 2, requested=alias, FIX_TARGETS="pi3")
    (remote / "pi4" / name).write_bytes(b"mismatch")
    run("alias stale remote digest rejected", "FAIL_SHA_CONFLICT", 2, requested=alias)
    (remote / "pi4" / name).write_bytes(data)
    quar.write_text(f"{alias_record}|target=pi3|reason=canonical_collision|policy=v4115\n")
    run("requested alias quarantine", "FAIL_QUARANTINED", 2, requested=alias)
    quar.write_text("")
    (scan / alias).unlink()
    run("missing alias cannot infer its digest", "FAIL_TERMINAL_DELIVERY", 2, requested=alias)
    file.write_bytes(data)
    run("source changes during remote verification", "FAIL_SHA_CONFLICT", 2, FIX_CHANGE_ON_REMOTE="yes")
    file.write_bytes(data)
    path.write_bytes(b"corrupt")
    run("corrupt index cannot fall back to legacy", "FAIL_TERMINAL_DELIVERY", 2)
    assert not list(state.glob("wait-delivery.*")), "wait temp leak"
    assert done.read_text() == f"{record}|target=pi3\n{record}|target=pi4\n"
    assert complete.read_text() == record + "\n"
    print("RESULT: SDD_VNEXT_M1_STATUS_ADAPTER_FIXTURES_PASS")
