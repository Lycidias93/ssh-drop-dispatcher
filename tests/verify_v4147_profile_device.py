#!/usr/bin/env python3
"""Exact Android package collection transaction test, strictly private state."""
import argparse, ctypes, fcntl, hashlib, http.client, json, os, pathlib, re, secrets, subprocess, sys, tempfile, time, zipfile
S=pathlib.Path('/data/adb/ssh-drop-dispatcher')
M=pathlib.Path('/data/adb/modules/ssh_drop_dispatcher')
B=pathlib.Path('/storage/emulated/0/PixelDropDispatch/main-bundle')
ENV={'PATH':'/system/bin:/system/xbin:/vendor/bin:/product/bin','HOME':'/data/local/tmp','LC_ALL':'C'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def inode(p):
    st=p.stat();return (st.st_dev,st.st_ino)
def snapshot(p):
    return {f.name:(sha(f),f.stat().st_mode&0o777) for f in p.glob('*.conf') if f.is_file() and not f.is_symlink()}
def mount(src,dst,flags):
    f=ctypes.CDLL('libc.so',use_errno=True).mount
    f.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_ulong,ctypes.c_void_p]
    f.restype=ctypes.c_int
    if f(None if src is None else os.fsencode(src),os.fsencode(dst),None,flags,None):raise OSError(ctypes.get_errno(),'mount')
def unpack(z,target):
    target.mkdir(mode=0o700)
    with zipfile.ZipFile(z) as f:
        assert len(f.namelist())==len(set(f.namelist()))==44 and f.testzip() is None
        for n in f.namelist():
            assert re.fullmatch(r'[A-Za-z0-9_./-]+',n) and not n.startswith('/') and '..' not in n.split('/')
            p=target/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(f.read(n));p.chmod(0o755 if n.startswith(('bin/','tools/')) or n.endswith('.sh') else 0o644)
def http_test(module,root,fixture):
    rt=root/'runtime';rt.mkdir(mode=0o700)
    token=secrets.token_hex(32);tf=rt/'bootstrap.token';tf.write_text(token+'\n');tf.chmod(0o600)
    ready=rt/'server.ready.json'
    targetdir=fixture/'config/targets.d'
    orig=snapshot(targetdir)
    lint=module/'tools/pidd-config.sh'
    cmd=[str(module/'bin/webui-server-arm64'),'-listen','127.0.0.1:0','-webroot',str(module/'webroot'),'-control',str(module/'bin/module-control'),'-module-dir',str(module),'-state-dir',str(S),'-runtime-dir',str(rt),'-token-file',str(tf),'-state-file',str(ready),'-pid-file',str(rt/'server.pid'),'-idle-timeout','15m','-session-ttl','15m','-job-timeout','30m','-max-jobs','2']
    with (rt/'server.log').open('wb') as log:
        proc=subprocess.Popen(cmd,env=ENV,stdout=log,stderr=log,stdin=subprocess.DEVNULL)
        try:
            for _ in range(40):
                if ready.exists() and ready.stat().st_size:break
                assert proc.poll() is None
                time.sleep(.25)
            port=json.loads(ready.read_text())['port'];assert 1024<=port<=65535
            base=f'http://127.0.0.1:{port}';cookie=''
            def req(path,method='GET',body=None,origin=None,auth=True):
                h={}
                if auth and cookie:h['Cookie']=cookie
                if method=='POST':h.update({'Origin':origin or base,'X-WebUI-Request':'1','Content-Type':'application/json'})
                c=http.client.HTTPConnection('127.0.0.1',port,timeout=35)
                try:
                    c.request(method,path,None if body is None else json.dumps(body),h);r=c.getresponse()
                    return r.status,r.read(4*1024*1024),dict(r.getheaders())
                finally:c.close()
            c,_,h=req('/bootstrap?token='+token,auth=False);assert c==303
            cookie=next(v for k,v in h.items() if k.lower()=='set-cookie').split(';')[0]
            assert req('/api/v1/v03/collection?name=targets',auth=False)[0]==401
            ep='/api/v1/v03/collection'
            def get():
                c,b,_=req(ep+'?name=targets');assert c==200
                return json.loads(b)['records']
            initial=get();assert len(initial)==1 and initial[0]['name']=='fixture' and initial[0]['enabled'] is False
            proposed=[dict(initial[0],role='changed')]
            def preview(rows):
                c,b,_=req(ep,'POST',{'name':'targets','mode':'preview','records':rows});assert c==200,'preview HTTP '+str(c)
                data=json.loads(b);assert data['ok'] and data['result']['validation']=='pass' and data['preview_token']
                return data
            def apply(rows,tok,confirm='APPLY TARGETS',origin=None):
                return req(ep,'POST',{'name':'targets','mode':'apply','records':rows,'preview_token':tok,'confirmation':confirm},origin)
            data=preview(proposed);tok=data['preview_token']
            assert data['result']['changes']['changed']==['fixture'] and snapshot(targetdir)==orig
            print('canonical_preview_diff_nonmutating=PASS',flush=True)
            assert apply(proposed,tok,'wrong')[0]==400
            assert apply(proposed,tok,origin='http://invalid.example')[0]==403
            assert apply([dict(proposed[0],role='different')],tok)[0]==409
            assert snapshot(targetdir)==orig and get()==initial
            print('confirmation_origin_payload_digest_rejected=PASS',flush=True)
            with (fixture/'.webui-mutation.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                c,_,_=apply(proposed,tok);assert c>=400 and snapshot(targetdir)==orig
            print('webui_concurrent_apply_lock_rejected=PASS',flush=True)
            c,b,_=apply(proposed,tok);assert c==200,'apply HTTP '+str(c)
            obj=json.loads(b);assert obj['verify_state']=='pass' and obj['rollback_available'] is True
            backup=pathlib.Path(obj['backup'])
            assert backup.parent==S/'backups' and backup.is_dir() and snapshot(backup)==orig
            assert get()==proposed and snapshot(targetdir)!=orig
            assert apply(proposed,tok)[0]==409
            print('canonical_apply_real_lint_backup_readback_replay_rejection=PASS',flush=True)
            current=snapshot(targetdir)
            failed=[dict(proposed[0],role='rollback')]
            p=preview(failed)['preview_token']
            lint.chmod(0o644)
            try:
                c,_,_=apply(failed,p);assert c==502,'injected lint failure HTTP '+str(c)
            finally:lint.chmod(0o755)
            assert snapshot(targetdir)==current and get()==proposed
            assert not list(targetdir.parent.glob('targets.d.webui.*'))
            print('injected_lint_failure_exact_rollback=PASS',flush=True)
            # Restore using a separate confirmed preview/apply, not by manipulating production files.
            tok=preview(initial)['preview_token'];c,b,_=apply(initial,tok);assert c==200
            assert get()==initial and snapshot(targetdir)==orig
            assert not list(targetdir.parent.glob('targets.d.webui.*'))
            assert not (rt/'requests').exists() or not list((rt/'requests').iterdir())
            print('restored_original_target_bytes_modes_request_cleanup=PASS',flush=True)
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
def main():
    p=argparse.ArgumentParser();p.add_argument('package',type=pathlib.Path);p.add_argument('sha');p.add_argument('--child');a=p.parse_args()
    assert os.getuid()==0 and subprocess.check_output(['/system/bin/getprop','ro.product.device'],text=True).strip()=='mustang'
    assert sha(a.package)==a.sha and a.sha=='e88deb94d97267be162c6d7c34ec54238bd4371a5cb549ba7705bc886abb9774'
    if not a.child:
        before=(sha(S/'config.env'),snapshot(S/'config/targets.d'),inode(S),inode(B),sha(M/'module.prop'))
        rc=subprocess.run(['/system/bin/unshare','-m',sys.executable,__file__,str(a.package),a.sha,'--child',os.readlink('/proc/self/ns/mnt')],timeout=150).returncode
        assert before==(sha(S/'config.env'),snapshot(S/'config/targets.d'),inode(S),inode(B),sha(M/'module.prop'))
        print('production_config_targets_mounts_module_unchanged=PASS',flush=True)
        assert rc==0
        print('RESULT: SDD_V4147_PROFILE_PREINSTALL_DEVICE_PASS',flush=True)
        return
    assert os.readlink('/proc/self/ns/mnt')!=a.child
    mount(None,'/',(1<<14)|(1<<18))
    assert not any(x.startswith(('shared:','master:','propagate_from:')) for line in pathlib.Path('/proc/self/mountinfo').read_text().splitlines() for x in line.split(' - ',1)[0].split()[6:])
    with tempfile.TemporaryDirectory(prefix='sdd-v4147-profile-',dir='/data/local/tmp') as td:
        root=pathlib.Path(td);module=root/'module';unpack(a.package,module)
        fixture=root/'state';fixture.mkdir(mode=0o700);empty=root/'empty';empty.mkdir(mode=0o700)
        targets=fixture/'config/targets.d';targets.mkdir(parents=True,mode=0o700)
        # Exact writer format, so final restore can assert byte parity.
        f=targets/'fixture.conf'
        f.write_text('target_name="fixture"\nenabled="0"\naliases="fixture"\nssh_user="fixture"\nssh_host="fixture"\nhost="fixture"\nssh_port="22"\nremote_drop="/fixture"\nplatform="linux"\nshell="sh"\nscp_flags=""\ncritical_role="fixture"\nrole="fixture"\nallow_fallback="0"\n');f.chmod(0o600)
        (fixture/'config.env').write_text('DROP_DISPATCH_ENABLED=0\nNTFY_ENABLED=0\n');(fixture/'config.env').chmod(0o600)
        mount(fixture,S,4096);mount(empty,B,4096)
        assert inode(S)==inode(fixture) and inode(B)==inode(empty) and not list(B.iterdir())
        try:http_test(module,root,fixture)
        finally:
            u=ctypes.CDLL('libc.so',use_errno=True).umount2;u.argtypes=[ctypes.c_char_p,ctypes.c_int];u.restype=ctypes.c_int
            for target in (B,S):assert u(os.fsencode(target),0)==0
if __name__=='__main__':main()
