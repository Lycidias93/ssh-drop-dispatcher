#!/usr/bin/env python3
"""Minimal reproducible overlay; preserve exact V4.14.6 bytes except helper and metadata."""
import argparse, hashlib, os, pathlib, subprocess, tempfile, zipfile
from copy import copy
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE_SHA="062d7a1f85c9e136a993403287dd90257f7291540ba5db51e99b4156d677eb37"
HELPER="bin/sdd-webui-v03-helper-arm64"
def sha(b):return hashlib.sha256(b).hexdigest()
def build(base,out):
    assert sha(base.read_bytes())==BASE_SHA and not out.exists()
    with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(base) as old:
        d=pathlib.Path(td)
        assert old.testzip() is None and len(set(old.namelist()))==len(old.namelist())==44
        src=ROOT/"source/vnext-issue2516/profile-compat/v03-helper.go"
        helper=d/"helper"
        subprocess.run(["go","build","-buildvcs=false","-trimpath","-ldflags","-s -w -buildid=","-o",str(helper),str(src)],env=dict(os.environ,GOOS="android",GOARCH="arm64",CGO_ENABLED="0",GOTOOLCHAIN="local"),check=True)
        prop=old.read("module.prop").decode()
        assert prop.count("version=4.14.6-core072-perf-v1\n")==1 and prop.count("versionCode=4140600\n")==1
        prop=prop.replace("version=4.14.6-core072-perf-v1\n","version=4.14.7-core072-profile-compat-v1\n").replace("versionCode=4140600\n","versionCode=4140700\n")
        changes={"module.prop":prop.encode(),HELPER:helper.read_bytes()}
        for name in changes:assert changes[name]!=old.read(name)
        a=d/"candidate.zip"
        with zipfile.ZipFile(a,"w") as z:
            z.comment=old.comment
            for info in old.infolist():z.writestr(copy(info),changes.get(info.filename,old.read(info.filename)))
        with zipfile.ZipFile(a) as z:
            assert z.testzip() is None and z.namelist()==old.namelist()
            assert {n for n in z.namelist() if z.read(n)!=old.read(n)}==set(changes)
        with out.open("xb") as f:f.write(a.read_bytes())
        print("candidate_sha256="+sha(out.read_bytes()))
        print("candidate_bytes="+str(out.stat().st_size))
        for name,data in changes.items():print(name+" sha256="+sha(data))
    print("RESULT: SDD_V4147_BUILD_PASS")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--base",type=pathlib.Path,required=True);p.add_argument("--output",type=pathlib.Path,required=True);a=p.parse_args()
    build(a.base.resolve(),a.output.resolve())
