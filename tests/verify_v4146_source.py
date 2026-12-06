#!/usr/bin/env python3
"""Candidate patch anchors and watchdog fail-closed fixtures, with Linux system tools."""
import importlib.util
import pathlib
import re
import shutil
import subprocess
import tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('builder',ROOT/'tools/build_v4146_core_sync.py')
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
base=ROOT/'source/vnext-issue2516/strict-scan-service.sh'
service=b.patch_service(base.read_text())
adapter=b.patch_adapter((ROOT/'source/rc6-webui/module-control-base').read_text())
control=b.patch_control((ROOT/'source/vnext-return/module-control').read_text())
def function(n):
    m=re.search(r'(?m)^'+n+r'\(\)\{\n[\s\S]*?^\}',service)
    assert m
    return m.group()
with tempfile.TemporaryDirectory() as td:
    d=pathlib.Path(td)
    for name,body in [('service',service),('adapter',adapter),('control',control)]:
        path=d/name;path.write_text(body);subprocess.run(['sh','-n',str(path)],check=True)
    src=d/'src';dst=d/'dst';src.mkdir();dst.mkdir()
    variables={'STAT_BIN':'stat','CMP_BIN':'cmp','MKTEMP_BIN':'mktemp','CP_BIN':'cp','CHMOD_BIN':'chmod','MV_BIN':'mv','RM_BIN':'rm'}
    code='MODULE_TOOLS_DIR="$1"\nTOOLS_DIR="$2"\n'
    for k,v in variables.items():code+=f'{k}={shutil.which(v)}\n'
    code+=function('sync_module_tool')+'\n'+function('module_tools_batch_ok').replace('/system/bin/sha256sum',shutil.which('sha256sum')).replace('/system/bin/awk',shutil.which('awk'))+'\nif [ "$3" = batch ]; then module_tools_batch_ok; else sync_module_tool "$MODULE_TOOLS_DIR/a.sh" "$TOOLS_DIR/a.sh"; fi\n'
    script=d/'watch.sh';script.write_text(code)
    a=src/'a.sh';f=dst/'a.sh';a.write_text('fixture\n');f.write_bytes(a.read_bytes());f.chmod(0o755)
    cmd=['sh',str(script),str(src),str(dst)]
    def check(mode='batch'):return subprocess.run(cmd+[mode],capture_output=True).returncode
    assert check()==0
    f.write_text('different\n');assert check()!=0 and check('repair')==0 and check()==0
    f.chmod(0o600);assert check()!=0 and check('repair')==0 and check()==0
    f.unlink();assert check()!=0 and check('repair')==0 and check()==0
    f.unlink();f.symlink_to(a);assert check()!=0 and check('repair')!=0 and f.is_symlink()
print('RESULT: SDD_V4146_SOURCE_FIXTURE_PASS')
