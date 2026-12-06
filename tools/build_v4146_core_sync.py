#!/usr/bin/env python3
"""Build a deterministic overlay of the verified V4.14.5 ZIP, using a pinned Core checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile
from copy import copy
from html.parser import HTMLParser

BASE_SHA = "204950c064b7c07a1970868fd1e0d0113831f747630a1f97bea5b72df250143a"
CORE = "438377217984c575d9caaa0ce401e990ca5cc343"
VERSION = "4.14.6-core072-perf-v1"
ROOT = Path(__file__).resolve().parents[1]
GO_FILES = ["main.go", "v03.go", "v03_collection_digest.go", "v04.go"]
BATCH = r'''module_tools_batch_ok(){
  local x bn hashes modes count=0
  set --
  for x in "$MODULE_TOOLS_DIR"/*.sh; do
    [ -f "$x" ] && [ ! -L "$x" ] || return 1
    bn=${x##*/}
    case "$bn" in *[!A-Za-z0-9._-]*) return 1 ;; esac
    [ -f "$TOOLS_DIR/$bn" ] && [ ! -L "$TOOLS_DIR/$bn" ] || return 1
    set -- "$@" "$x" "$TOOLS_DIR/$bn"
    count=$((count+1))
  done
  [ "$count" -gt 0 ] || return 1
  hashes=$(/system/bin/sha256sum "$@" 2>/dev/null) || return 1
  printf '%s\n' "$hashes" | LC_ALL=C /system/bin/awk -v n="$count" '
    length($1)!=64 || $1 ~ /[^0-9a-f]/ {bad=1}
    NR%2==1 {h=$1}
    NR%2==0 && $1!=h {bad=1}
    END {exit (bad || NR!=2*n)}
  ' || return 1
  set --
  for x in "$MODULE_TOOLS_DIR"/*.sh; do
    bn=${x##*/}
    [ -f "$x" ] && [ ! -L "$x" ] && [ -f "$TOOLS_DIR/$bn" ] && [ ! -L "$TOOLS_DIR/$bn" ] || return 1
    set -- "$@" "$TOOLS_DIR/$bn"
  done
  [ "$#" -eq "$count" ] || return 1
  modes=$("$STAT_BIN" -c %a "$@" 2>/dev/null) || return 1
  printf '%s\n' "$modes" | LC_ALL=C /system/bin/awk -v n="$count" '
    $0!="755" {bad=1}
    END {exit (bad || NR!=n)}
  '
}

'''
OLD_LOOP = r'''    for x in "$MODULE_TOOLS_DIR"/*.sh; do
      [ -f "$x" ] || continue
      bn=${x##*/}
      sync_module_tool "$x" "$TOOLS_DIR/$bn" || log "WARN module_tool_sync_failed file=$bn"
    done'''
NEW_LOOP = '    if ! module_tools_batch_ok; then\n' + '\n'.join('  '+x for x in OLD_LOOP.splitlines()) + '\n    fi'
GO_HELPER = ROOT / "source/vnext-issue2516/inventory-batch.go"

def require(ok, why):
    if not ok: raise RuntimeError(why)
def sha(b): return hashlib.sha256(b).hexdigest()
def once(s, old, new, label):
    require(s.count(old)==1, "anchor:"+label)
    return s.replace(old,new,1)
def function(s,name,new):
    pat=r'(?m)^'+re.escape(name)+r'\(\) \{\n[\s\S]*?^\}'
    out,n=re.subn(pat,lambda _:new,s)
    require(n==1,"function:"+name)
    return out
def patch_service(s):
    s=once(s,"copy_module_runtime_defaults(){",BATCH+"copy_module_runtime_defaults(){","batch_function")
    return once(s,OLD_LOOP,NEW_LOOP,"batch_loop")
def patch_adapter(s):
    for name,db in (("quarantine","QUAR_DB"),("receipts","RECEIPT_DB")):
        new='''inventory_@NAME@() {
  helper="$MODDIR/bin/sdd-inventory-batch-arm64"
  [ -x "$helper" ] || return 69
  if [ ! -e "$@DB@" ]; then
    "$helper" @NAME@ /dev/null
  else
    [ -f "$@DB@" ] && [ ! -L "$@DB@" ] || return 2
    "$helper" @NAME@ "$@DB@"
  fi
}'''.replace("@NAME@",name).replace("@DB@",db)
        s=function(s,"inventory_"+name,new)
    # The existing NTFY action remains the sole send path; no second provider integration.
    s=once(s,'"inventory":true},','"inventory":true,"notifications":false},',"notification_feature")
    return s
def patch_control(s):
    anchor = 'case "${1:-}" in'
    guard = r'''# Serialize WebUI config and collection mutations across browser sessions.
# This does not claim to serialize the independent CLI or dispatcher daemons.
case "${1:-}" in
  config-apply|action-file|collection-apply|import-apply)
    [ -d "$STATE_DIR" ] && [ ! -L "$STATE_DIR" ] || exit 73
    [ "$(stat -c '%u:%a' "$STATE_DIR" 2>/dev/null)" = '0:700' ] || exit 73
    lock="$STATE_DIR/.webui-mutation.lock"
    [ ! -L "$lock" ] && { [ ! -e "$lock" ] || [ -f "$lock" ]; } || exit 73
    exec 9>>"$lock" || exit 73
    /system/bin/flock -xn 9 9>&9 || { echo "WebUI mutation busy" >&2; exit 75; }
    # Android mksh closes implicit descriptors for external programs; pass fd 9 explicitly.
    "$V03" "$@" 9>&9
    exit $?
    ;;
esac

'''
    return once(s,anchor,guard+anchor,"webui_mutation_lock")

class Assets(HTMLParser):
    def __init__(self): super().__init__(); self.names=set()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="script" and a.get("src"): self.names.add(a["src"].lstrip("/"))
        if tag=="link" and a.get("rel")=="stylesheet" and a.get("href"): self.names.add(a["href"].lstrip("/"))
def run(cmd,**kw): return subprocess.run(cmd,check=True,**kw)
def build(base,core,out):
    require(sha(base.read_bytes())==BASE_SHA,"base_sha")
    require(not out.exists(),"output_exists")
    require(subprocess.check_output(["git","-C",str(core),"rev-parse","HEAD"],text=True).strip()==CORE,"core_pin")
    require(not subprocess.check_output(["git","-C",str(core),"status","--porcelain"],text=True).strip(),"core_dirty")
    require((core/"CORE_VERSION").read_text().strip()=="0.7.2","core_version")
    run(["python3",str(core/"scripts/webui-release-audit.py")])
    env=dict(os.environ,CGO_ENABLED="0",GOOS="android",GOARCH="arm64",GOTOOLCHAIN="local")
    with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(base) as old:
        d=Path(td)
        require(old.testzip() is None and len(set(old.namelist()))==len(old.namelist())==42,"base_zip")
        changes={}
        changes["service.sh"]=patch_service(old.read("service.sh").decode()).encode()
        changes["bin/module-control-base"]=patch_adapter(old.read("bin/module-control-base").decode()).encode()
        changes["bin/module-control"]=patch_control(old.read("bin/module-control").decode()).encode()
        for name in ("service.sh","bin/module-control-base","bin/module-control"):
            f=d/Path(name).name; f.write_bytes(changes[name]); run(["sh","-n",str(f)])
        prop=old.read("module.prop").decode()
        prop=once(prop,"version=4.14.5-batched-inventory-v1\n","version="+VERSION+"\n","version")
        prop=once(prop,"versionCode=4140500\n","versionCode=4140600\n","versionCode")
        prop=re.sub(r'(?m)^description=.*$',"description=SSH Drop Dispatcher with verified delivery, Return Channel v1 and WebUI Core 0.7.2",prop)
        changes["module.prop"]=prop.encode()
        # Copy the exact pinned shared assets; retain the old unreferenced SDD assets.
        root=core/"module/webroot"
        parser=Assets(); parser.feed((root/"index.html").read_text())
        require(len(parser.names)==9,"expected_asset_count")
        for f in sorted(root.iterdir()):
            require(f.is_file() and not f.is_symlink(),"core_asset")
            changes["webroot/"+f.name]=f.read_bytes()
        require(all("webroot/"+name in changes for name in parser.names),"asset_presence")
        server=d/"webui-server-arm64"; helper=d/"sdd-inventory-batch-arm64"
        run(["go","build","-buildvcs=false","-trimpath","-ldflags","-s -w -buildid= -X main.version=0.7.2","-o",str(server),*GO_FILES],cwd=core/"server/cmd/webui-server",env=env)
        run(["go","build","-buildvcs=false","-trimpath","-ldflags","-s -w -buildid=","-o",str(helper),str(GO_HELPER)],env=env)
        changes["bin/webui-server-arm64"]=server.read_bytes()
        changes["bin/sdd-inventory-batch-arm64"]=helper.read_bytes()
        def write(p):
            with zipfile.ZipFile(p,"w") as z:
                z.comment=old.comment
                for info in old.infolist():
                    z.writestr(copy(info),changes.get(info.filename,old.read(info.filename)))
                for name in sorted(set(changes)-set(old.namelist())):
                    info=zipfile.ZipInfo(name,date_time=(2020,1,1,0,0,0))
                    info.create_system=3;info.external_attr=(0o100755 if name.startswith("bin/") else 0o100644)<<16
                    info.compress_type=zipfile.ZIP_DEFLATED
                    z.writestr(info,changes[name])
        a=d/"a.zip"; b=d/"b.zip";write(a);write(b)
        require(a.read_bytes()==b.read_bytes(),"reproducibility")
        with zipfile.ZipFile(a) as z:
            require(z.testzip() is None,"candidate_integrity")
            require(all(z.read(n)==old.read(n) for n in old.namelist() if n not in changes),"unchanged_payload")
            print("changed_or_added="+",".join(n for n in z.namelist() if n not in old.namelist() or z.read(n)!=old.read(n)))
        out.parent.mkdir(parents=True,exist_ok=True)
        with out.open("xb") as f: f.write(a.read_bytes())
        print("candidate_sha256="+sha(out.read_bytes()))
        print("candidate_bytes="+str(out.stat().st_size))
    print("RESULT: SDD_V4146_CORE_SYNC_BUILD_PASS")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--base",type=Path,required=True)
    p.add_argument("--core",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    build(a.base.resolve(),a.core.resolve(),a.output.resolve())
