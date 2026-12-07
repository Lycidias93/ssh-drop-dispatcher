#!/usr/bin/env python3
"""Exercise the actual M1 status helper and v2 marker writer with synthetic targets."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
P = argparse.ArgumentParser(description=__doc__)
P.add_argument("--helper", type=Path, required=True)
P.add_argument("--consumer", type=Path)
P.add_argument("--overlay", type=Path)
ARGS = P.parse_args()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def key(name, digest, targets):
    return sha(("\n".join(("SDD_SORTIFY_RELEASE_V2", name, digest, targets))+"\n").encode())

with tempfile.TemporaryDirectory(prefix="sdd-marker-v2-") as tmp:
    root = Path(tmp)
    state = root/"state"; state.mkdir(mode=0o700)
    legacy = state/"sortify-release"; legacy.mkdir(mode=0o700)
    v2 = state/"sortify-release-v2"
    scan = root/"scan"; scan.mkdir()
    remote = root/"remote"
    for t in ("pi3","pi4"):
        (remote/t).mkdir(parents=True)
    mod = root/"module"; (mod/"bin").mkdir(parents=True)
    shutil.copy2(ARGS.helper.resolve(), mod/"bin/sdd-identity-status-arm64")
    done=state/"dispatch.done"; complete=state/"dispatch.complete"; quar=state/"dispatch.quarantined"
    for p in (done,complete,quar): p.touch()
    name="targets-pi3-pi4__file.zip"; alias="targets-pi3-pi4__file (1).zip"
    a=scan/name; b=scan/alias
    data=b"synthetic release fixture\n"; digest=sha(data); a.write_bytes(data); b.write_bytes(data)
    other=scan/"target-pi4__file.zip"; other.write_bytes(data)
    crc, size, *_=subprocess.check_output(["cksum",str(a)],text=True).split()
    rec=f"{name}|{crc}:{size}"
    aliasrec=f"{alias}|{crc}:{size}"
    for t in ("pi3","pi4"): (remote/t/name).write_bytes(data)
    rows=f"{rec}|target=pi3\n{rec}|target=pi4\n"
    done.write_text(rows); complete.write_text(rec+"\n")
    shell = r'''
. "$FIX_CONTRACT"
. "$FIX_WRITER"
. "$FIX_STATUS"
STATE_DIR=$FIX_STATE; MODDIR=$FIX_MODULE; DROP_DISPATCH_SCAN_DIR=$FIX_SCAN
SORTIFY_RELEASE_DIR="$STATE_DIR/sortify-release"; SCAN_LOCKDIR="$STATE_DIR/scan.lock"
mkdir -p "$SCAN_LOCKDIR"
printf '%s\n' "$$" > "$SCAN_LOCKDIR/owner.pid"
DONE_FILE="$STATE_DIR/dispatch.done"; COMPLETE_DB="$STATE_DIR/dispatch.complete"; QUAR_DB="$STATE_DIR/dispatch.quarantined"
PIDD_POLICY_VERSION=v4115
BASENAME_BIN=basename; SED_BIN=sed; GREP_BIN=grep
is_partial(){ return 1; }; is_sidecar(){ return 1; }; is_supported(){ return 0; }
targets_for(){ sdd_marker_route "$1" | tr ',' ' '; }
record(){ printf '%s|' "$(basename "$1")"; cksum "$1" | awk '{printf "%s:%s",$1,$2}'; }
file_sha256_strict(){ sha256sum "$1" | awk '{print $1}'; }
file_size_bytes(){ wc -c < "$1" | tr -d ' '; }
already_done(){ grep -Fqx "$1|target=$2" "$DONE_FILE"; }
complete_recorded(){ grep -Fqx "$1" "$COMPLETE_DB"; }
target_host(){ printf '%s' "$1"; }
target_dir(){ printf '%s/%s' "$FIX_REMOTE" "$1"; }
remote_sha256(){
    [ -f "$2" ] || return 1
    printf '%s\n' "$1" >> "$STATE_DIR/probes"
    if [ "$FIX_DRIFT" = source ]; then printf mutated > "$FIX_SCAN/$FIX_NAME"; fi
    if [ "$FIX_DRIFT" = lock ]; then printf '0\n' > "$SCAN_LOCKDIR/owner.pid"; fi
    sha256sum "$2" | awk '{print $1}'
}
log(){ printf '%s\n' "$*" >&2; }
m1_release_marker_v2 "$FIX_SCAN/$FIX_NAME" "$FIX_NAME" "$(record "$FIX_SCAN/$FIX_NAME")" "$(targets_for "$FIX_NAME")" "$FIX_SHA"
'''
    # Exercise exact overlay queue/recovery and alias callsites when supplied.
    if ARGS.overlay:
        source=ARGS.overlay.read_text()
        functions=[]
        for pattern in (r"(?ms)^canonical_name\(\)\{\n.*?^\}\n",
                        r"(?ms)^handle_duplicate_alias\(\)\(\n.*?^\)\n",
                        r"(?ms)^queue_candidate\(\)\{\n.*?^\}\n"):
            found=re.findall(pattern,source); assert len(found)==1,pattern
            functions.extend(found)
        final=shell.splitlines()[-1]
        assert final.startswith("m1_release_marker_v2 ")
        shell=shell[:shell.rindex(final)]+"\n".join(functions)+r"""
duplicate_alias_guard_enabled(){ return 0; }
canonical_complete_for_name_targets(){ return 1; }
sortify_marker_for_base(){ return 1; }
notify_duplicate_alias_once(){ :; }
notify_already_present(){ :; }
fully_done_or_blocked(){ return 1; }
TMP_PENDING_LIST="$STATE_DIR/pending"
: > "$TMP_PENDING_LIST"
if [ "$FIX_ACTION" = queue ]; then
    queue_candidate "$FIX_SCAN/$FIX_NAME"
    test ! -s "$TMP_PENDING_LIST"
else
""" + final + "\nfi\n"
    src=ROOT/"source/vnext-m1"
    env=dict(os.environ,FIX_CONTRACT=str(src/"sortify-marker-v2.inc.sh"),FIX_WRITER=str(src/"sortify-marker-writer.inc.sh"),FIX_STATUS=str(src/"status-service.inc.sh"),FIX_STATE=str(state),FIX_MODULE=str(mod),FIX_SCAN=str(scan),FIX_REMOTE=str(remote),FIX_NAME=name,FIX_SHA=digest,FIX_DRIFT="",FIX_ACTION="direct")
    def run(label, ok, requested=name, **extra):
        r=subprocess.run(["sh","-c",shell,"fixture"],env={**env,"FIX_NAME":requested,**extra},capture_output=True,text=True,timeout=20)
        assert (r.returncode==0)==ok,(label,r.returncode,r.stdout,r.stderr)
        assert not list(v2.glob(".stage.*")),label
        print("PASS",label)
    marker=v2/(key(name,digest,"pi3,pi4")+".env")
    aliasmarker=v2/(key(alias,digest,"pi3,pi4")+".env")
    def consumer(label, artifact, ok):
        if not ARGS.consumer: return
        e=dict(os.environ,DOWNLOADS=str(scan),DEST_BASE=str(root/"sort"),MODULE_DIR=str(mod),CONF_PATH=str(root/"missing.conf"),SORTIFY_DISPATCHER_RELEASE_DIR=str(legacy),SORTIFY_NTFY_MODE="off")
        r=subprocess.run(["sh",str(ARGS.consumer.resolve()),"--marker-status",str(artifact)],env=e,text=True,capture_output=True,timeout=20)
        assert r.returncode==0 and (("final_gate=PASS" in r.stdout.splitlines())==ok),(label,r.stdout,r.stderr)
        print("PASS",label)
    # Legacy marker accepted only for its exact named route, not same-content peers.
    old=legacy/(digest+".env")
    old.write_text(f"released=yes\nauthority=dispatcher\nfilename='{name}'\nsha256={digest}\nsize={size}\npolicy=v4115\ntargets=' pi3 pi4'\ndone_targets=' pi3 pi4'\npending_targets=''\n")
    old.chmod(0o600)
    consumer("legacy exact target-set",a,True)
    consumer("legacy same SHA different route held",other,False)
    consumer("legacy alias held",b,False)
    run("inactive namespace refuses publication",False)
    v2.mkdir(mode=0o700)
    consumer("activated v2 never falls back to legacy",a,False)
    done.write_text(f"{rec}|target=pi3\n")
    run("partial delivery held",False)
    done.write_text(rows)
    (remote/"pi4"/name).write_bytes(b"wrong")
    run("wrong remote digest held",False)
    (remote/"pi4"/name).write_bytes(data)
    quar.write_text(f"{rec}|target=pi4|reason=remote_sha|policy=v4115\n")
    run("quarantined held",False)
    quar.write_text("")
    run("source drift held",False,FIX_DRIFT="source"); a.write_bytes(data)
    run("scan lock drift held",False,FIX_DRIFT="lock")
    run("incorrect pinned digest held",False,FIX_SHA="0"*64)
    assert not list(v2.glob("*.env"))
    run("restart publishes from fresh verified legacy completion",True,FIX_ACTION="queue" if ARGS.overlay else "direct")
    assert marker.exists() and marker.stat().st_mode & 0o777==0o600
    initial=marker.read_bytes()
    expected=("\n".join(("schema=SDD_SORTIFY_RELEASE_V2","released=yes","authority=dispatcher","policy=v4115",
        "filename="+name,"sha256="+digest,"size="+size,"targets=pi3,pi4","done_targets=pi3,pi4",
        "pending_targets=","remote_name="+name,"identity_outcome=PASS_EXACT","remote_sha_verified=yes"))+"\n").encode()
    assert initial==expected
    probes=(state/"probes").read_bytes()
    run("exact committed grant is idempotent",True)
    assert marker.read_bytes()==initial and (state/"probes").read_bytes()==probes
    consumer("v2 exact accepted",a,True)
    consumer("v2 cross-route held",other,False)
    consumer("unproven alias held",b,False)
    # Establish a synthetic immutable identity row for the actual delivered name.
    index=state/"identity-index-v2"; index.mkdir(mode=0o700)
    row={"schema":"SDD_IDENTITY_INDEX_V2","policy":"v4115","legacyRecord":rec,"legacyDeliveryId":"SDD-"+sha(rec.encode())[:16],"semanticName":name,"remoteName":name,"sha256":digest,"targets":["pi3","pi4"],"proofs":[{"target":t,"remoteName":name,"remoteSha256":digest} for t in ("pi3","pi4")]}
    raw=json.dumps(row,separators=(",",":")).encode()
    rowfile=index/(sha(raw)+".json"); rowfile.write_bytes(raw); rowfile.chmod(0o600)
    run("alias fresh proof releases requested name",True,requested=alias,FIX_ACTION="queue" if ARGS.overlay else "direct")
    assert b"identity_outcome=PASS_ALIAS_REUSED\n" in aliasmarker.read_bytes()
    consumer("v2 alias accepted",b,True)
    assert done.read_text()==rows and complete.read_text()==rec+"\n" and aliasrec not in rows
    marker.write_bytes(initial+b"pending_targets=\n")
    run("corrupt committed grant not overwritten",False)
    consumer("duplicate marker field held",a,False)
    marker.write_bytes(initial); marker.chmod(0o644)
    consumer("unsafe marker mode held",a,False)
    run("unsafe marker mode not overwritten",False)
    marker.chmod(0o600)
    consumer("restored exact grant accepted",a,True)
    marker.unlink(); marker.symlink_to(old)
    run("symlink marker not overwritten",False)
    consumer("symlink marker held",a,False)
    assert old.read_text().startswith("released=yes\n") and done.read_text()==rows
    print("RESULT: SDD_VNEXT_M1_SORTIFY_V2_MARKER_FIXTURES_PASS")
