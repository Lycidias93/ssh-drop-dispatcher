#!/usr/bin/env python3
"""Exact-candidate Android preinstall fixture; no installed module or production state writes."""
import argparse, ctypes, fcntl, hashlib, http.client, json, os, pathlib, re, secrets, subprocess, sys, tempfile, time, zipfile
from html.parser import HTMLParser
M=pathlib.Path('/data/adb/modules/ssh_drop_dispatcher')
S=pathlib.Path('/data/adb/ssh-drop-dispatcher')
B=pathlib.Path('/storage/emulated/0/PixelDropDispatch/main-bundle')
ENV={'PATH':'/system/bin:/system/xbin:/vendor/bin:/product/bin','HOME':'/data/local/tmp','LC_ALL':'C'}
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def inode(path): st=path.stat(); return (st.st_dev,st.st_ino)
def mount(src,dst,flags):
    f=ctypes.CDLL('libc.so',use_errno=True).mount
    f.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_ulong,ctypes.c_void_p]
    f.restype=ctypes.c_int
    if f(None if src is None else os.fsencode(src),os.fsencode(dst),None,flags,None):
        raise OSError(ctypes.get_errno(),'namespace mount failed')
def call(cmd,env=ENV,timeout=40,ok=True):
    p=subprocess.run(cmd,env=env,capture_output=True,timeout=timeout)
    if ok and p.returncode!=0: raise RuntimeError('command failed rc='+str(p.returncode))
    return p
def unpack(package,target):
    target.mkdir(mode=0o700)
    with zipfile.ZipFile(package) as z:
        assert len(z.namelist())==len(set(z.namelist()))==44 and z.testzip() is None
        for info in z.infolist():
            n=info.filename
            assert re.fullmatch(r'[A-Za-z0-9_./-]+',n) and not n.startswith('/') and '..' not in n.split('/')
            p=target/n; p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(z.read(info)); p.chmod(0o755 if n.startswith(('bin/','tools/')) or n.endswith('.sh') else 0o644)
def watch_fixture(module,d):
    src=d/'watch-src'; dst=d/'watch-dst'; src.mkdir();dst.mkdir()
    service=(module/'service.sh').read_text()
    def func(n):
        match=re.search(r'(?m)^'+n+r'\(\)\{\n[\s\S]*?^\}',service)
        assert match
        return match.group()
    script=d/'watch-test.sh'
    pre='MODULE_TOOLS_DIR="$1"\nTOOLS_DIR="$2"\nSTAT_BIN=/system/bin/stat\nCMP_BIN=/system/bin/cmp\nMKTEMP_BIN=/system/bin/mktemp\nCP_BIN=/system/bin/cp\nCHMOD_BIN=/system/bin/chmod\nMV_BIN=/system/bin/mv\nRM_BIN=/system/bin/rm\n'
    script.write_text(pre+func('sync_module_tool')+'\n'+func('module_tools_batch_ok')+'\nif [ "$3" = batch ]; then module_tools_batch_ok; else sync_module_tool "$MODULE_TOOLS_DIR/a.sh" "$TOOLS_DIR/a.sh"; fi\n')
    a=src/'a.sh'; b=dst/'a.sh'; a.write_text('fixture\n');b.write_bytes(a.read_bytes());b.chmod(0o755)
    cmd=['/system/bin/sh',str(script),str(src),str(dst),'batch']
    assert call(cmd,ok=False).returncode==0
    b.write_text('mismatch\n');assert call(cmd,ok=False).returncode!=0
    repair=cmd[:-1]+['repair'];call(repair);assert b.read_bytes()==a.read_bytes() and call(cmd,ok=False).returncode==0
    b.chmod(0o600);assert call(cmd,ok=False).returncode!=0;call(repair);assert call(cmd,ok=False).returncode==0
    b.unlink();assert call(cmd,ok=False).returncode!=0;call(repair);assert call(cmd,ok=False).returncode==0
    b.unlink();b.symlink_to(a);assert call(cmd,ok=False).returncode!=0 and call(repair,ok=False).returncode!=0 and b.is_symlink()
    print('watchdog_fast_path_mismatch_mode_missing_symlink_repair=PASS',flush=True)
def inventory_bench(module,d):
    for name,file,key in [('quarantine','dispatch.quarantined','SDD_WEBUI_QUAR_DB'),('receipts','delivery.receipts.jsonl','SDD_WEBUI_RECEIPT_DB')]:
        # Private, local fixture snapshot of the last 100 records; never print any row.
        raw=call(['/system/bin/tail','-n','100',str(S/file)]).stdout
        snap=d/(name+'.fixture');snap.write_bytes(raw)
        output=[]
        for label,mod in [('old',M),('new',module)]:
            env=dict(ENV,MODULE_DIR=str(mod),MODULE_STATE_DIR=str(S),WEBUI_RUNTIME_DIR=str(d/'adapter-runtime'))
            env[key]=str(snap)
            t=time.monotonic();p=call([str(mod/'bin/module-control-base'),'inventory',name],env=env)
            dur=time.monotonic()-t;obj=json.loads(p.stdout);assert obj['ok'] is True
            output.append((obj,dur))
        old,new=output
        if name=='quarantine':
            expected=[line.split(b'|',1)[0].decode('utf-8') for line in raw.split(b'\n') if line]
            assert len(expected)==len(new[0]['items'])==len(old[0]['items'])
            repaired=0
            for oldrow,newrow,basename in zip(old[0]['items'],new[0]['items'],expected):
                assert newrow['file']==basename and oldrow['file'] in ('',basename)
                assert {k:v for k,v in oldrow.items() if k!='file'}=={k:v for k,v in newrow.items() if k!='file'}
                repaired+=oldrow['file']=='' and bool(basename)
            assert {k:v for k,v in old[0].items() if k!='items'}=={k:v for k,v in new[0].items() if k!='items'}
            print(f'quarantine_restored_missing_basenames={repaired}',flush=True)
        else:
            assert old[0]==new[0],name+' inventory semantic mismatch'
        print(f'{name}_rows={len(new[0]["items"])} old_seconds={old[1]:.3f} new_seconds={new[1]:.3f} semantic_contract=PASS',flush=True)
class Assets(HTMLParser):
    def __init__(self):super().__init__();self.names=set()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='script' and a.get('src'):self.names.add(a['src'].lstrip('/'))
        if tag=='link' and a.get('rel')=='stylesheet' and a.get('href'):self.names.add(a['href'].lstrip('/'))
def http_fixture(module,d,fixture):
    runtime=d/'runtime';runtime.mkdir(mode=0o700)
    token=secrets.token_hex(32);tf=runtime/'bootstrap.token';tf.write_text(token+'\n');tf.chmod(0o600)
    ready=runtime/'server.ready.json'
    args=[str(module/'bin/webui-server-arm64'),'-listen','127.0.0.1:0','-webroot',str(module/'webroot'),'-control',str(module/'bin/module-control'),'-module-dir',str(module),'-state-dir',str(S),'-runtime-dir',str(runtime),'-token-file',str(tf),'-state-file',str(ready),'-pid-file',str(runtime/'server.pid'),'-idle-timeout','15m','-session-ttl','15m','-job-timeout','30m','-max-jobs','2']
    with (runtime/'server.log').open('wb') as log:
        proc=subprocess.Popen(args,env=ENV,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
        try:
            for _ in range(40):
                if ready.exists() and ready.stat().st_size:break
                assert proc.poll() is None
                time.sleep(.25)
            port=json.loads(ready.read_text())['port'];assert 1024<=port<=65535
            base=f'http://127.0.0.1:{port}';cookie=''
            def req(path,method='GET',payload=None,auth=True,origin=None):
                headers={}
                if auth and cookie:headers['Cookie']=cookie
                if method=='POST':headers.update({'Origin':origin or base,'X-WebUI-Request':'1','Content-Type':'application/json'})
                c=http.client.HTTPConnection('127.0.0.1',port,timeout=35)
                try:
                    c.request(method,path,None if payload is None else json.dumps(payload),headers)
                    r=c.getresponse();body=r.read(4*1024*1024)
                    return r.status,body,dict(r.getheaders())
                finally:c.close()
            code,_,hdr=req('/bootstrap?token='+token,auth=False)
            cookie=next(v for k,v in hdr.items() if k.lower()=='set-cookie').split(';')[0]
            assert code==303 and cookie and not tf.exists()
            assert req('/bootstrap?token='+token,auth=False)[0]==403
            assert req('/api/v1/status',auth=False)[0]==401
            code,body,_=req('/');assert code==200
            parser=Assets();parser.feed(body.decode());assert len(parser.names)==9
            for n in parser.names:
                code,body,_=req('/'+n);assert code==200 and body==(module/'webroot'/n).read_bytes()
            print('http_static_assets=9/9 bootstrap_auth=PASS',flush=True)
            code,body,_=req('/api/v1/capabilities');assert code==200
            assert json.loads(body)['capabilities']['features']['notifications'] is False
            assert req('/api/v1/notifications/status')[0]==404
            assert req('/api/v1/notifications/test','POST',{})[0]==404
            print('notification_capability_disabled_preserving_legacy_action=PASS',flush=True)
            code,body,_=req('/api/v1/config');assert code==200;cfg=json.loads(body);assert cfg['ntfy_enabled'] is False
            assert req('/api/v1/config','POST',dict(cfg,ntfy_enabled='invalid'))[0]==400
            assert req('/api/v1/config','POST',dict(cfg,ntfy_enabled=True),origin='http://invalid.example')[0]==403
            lock=fixture/'.webui-mutation.lock'
            with lock.open('a') as f:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                code,_,_=req('/api/v1/config','POST',dict(cfg,ntfy_enabled=True))
                assert code>=400 and 'NTFY_ENABLED=0' in (fixture/'config.env').read_text().splitlines()
            for value in (True,False):
                code,_,_=req('/api/v1/config','POST',dict(cfg,ntfy_enabled=value))
                assert code==200,'config POST HTTP '+str(code)
                code,body,_=req('/api/v1/config');assert code==200 and json.loads(body)['ntfy_enabled'] is value
                assert 'NTFY_ENABLED='+str(int(value)) in (fixture/'config.env').read_text().splitlines()
            assert not (runtime/'requests').exists() or not list((runtime/'requests').iterdir())
            print('config_false_true_false_lock_contention_origin_cleanup=PASS',flush=True)
            code,body,_=req('/api/v1/action','POST',{'name':'enable','dry_run':True})
            assert code==200 and json.loads(body)['dry_run'] is True
            for name in ('quarantine','receipts'):
                code,body,_=req('/api/v1/inventory?name='+name)
                assert code==200 and json.loads(body)['items']==[]
            print('empty_inventories_action_dry_run=PASS',flush=True)
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
def main():
    p=argparse.ArgumentParser();p.add_argument('package',type=pathlib.Path);p.add_argument('sha');p.add_argument('--child');a=p.parse_args()
    assert os.getuid()==0
    assert subprocess.check_output(['/system/bin/getprop','ro.product.device'],text=True).strip()=='mustang'
    assert digest(a.package)==a.sha and re.fullmatch(r'[0-9a-f]{64}',a.sha)
    if not a.child:
        before=digest(S/'config.env');orig=inode(S);bundle=inode(B)
        rc=subprocess.run(['/system/bin/unshare','-m',sys.executable,__file__,str(a.package),a.sha,'--child',os.readlink('/proc/self/ns/mnt')],timeout=150).returncode
        assert inode(S)==orig and inode(B)==bundle and digest(S/'config.env')==before
        print('production_mounts_config_unchanged=PASS',flush=True)
        assert rc==0
        print('RESULT: SDD_V4146_PREINSTALL_DEVICE_FIXTURE_PASS',flush=True)
        return
    assert os.readlink('/proc/self/ns/mnt')!=a.child
    mount(None,'/',(1<<14)|(1<<18))
    for line in pathlib.Path('/proc/self/mountinfo').read_text().splitlines():
        assert not any(x.startswith(('shared:','master:','propagate_from:')) for x in line.split(' - ',1)[0].split()[6:])
    with tempfile.TemporaryDirectory(prefix='sdd-v4146-device-',dir='/data/local/tmp') as td:
        d=pathlib.Path(td);module=d/'module';unpack(a.package,module)
        watch_fixture(module,d);inventory_bench(module,d)
        fixture=d/'state';fixture.mkdir(mode=0o700);empty=d/'empty-bundle';empty.mkdir(mode=0o700)
        (fixture/'scan').mkdir()
        (fixture/'config.env').write_text('DROP_DISPATCH_ENABLED=0\nDROP_DISPATCH_SCAN_DIR='+str(fixture/'scan')+'\nNTFY_ENABLED=0\nNTFY_PRIORITY=default\nNTFY_TAGS=package\nNTFY_TOPIC=\nNTFY_URL=\nNTFY_TOKEN_FILE=\n')
        os.chmod(fixture/'config.env',0o600)
        mount(fixture,S,4096);mount(empty,B,4096)
        assert inode(S)==inode(fixture) and inode(B)==inode(empty) and not list(B.iterdir())
        try:http_fixture(module,d,fixture)
        finally:
            u=ctypes.CDLL('libc.so',use_errno=True).umount2;u.argtypes=[ctypes.c_char_p,ctypes.c_int];u.restype=ctypes.c_int
            for target in (B,S):assert u(os.fsencode(target),0)==0
if __name__=='__main__':main()
