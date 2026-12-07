#!/usr/bin/env python3
"""Regression for SDD issue #69: bounded, coalesced follow-up scheduling."""
import concurrent.futures
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
COORD = ROOT / "source/vnext-issue69/tools/sdd-followup-coalesce.sh"
SERVICE = ROOT / "source/vnext-issue69/service.sh"


class FollowupSingleflight(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="sdd-followup-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        (self.state / "log").mkdir(parents=True)
        self.calls = self.root / "calls"
        self.fake = self.root / "fake-service.sh"
        self.fake.write_text("""#!/bin/sh
printf 'scan\\n' >> "$SDD_TEST_CALLS"
if [ -d "$SDD_FOLLOWUP_STATE_DIR/scan.lock" ]; then
  printf '1\\n' > "$SDD_FOLLOWUP_STATE_DIR/.event.pending"
  exit 0
fi
rm -f "$SDD_FOLLOWUP_STATE_DIR/.event.pending"
if [ -n "${SDD_TEST_FAIL_ONCE_FILE:-}" ] && [ -f "$SDD_TEST_FAIL_ONCE_FILE" ]; then
  rm -f "$SDD_TEST_FAIL_ONCE_FILE"
  exit 23
fi
sleep "${SDD_TEST_SCAN_DELAY:-0}"
exit 0
""")
        self.fake.chmod(0o755)
        self.env = dict(os.environ,
                        SDD_FOLLOWUP_STATE_DIR=str(self.state),
                        SDD_FOLLOWUP_SERVICE=str(self.fake),
                        SDD_FOLLOWUP_DELAY_SECONDS="1",
                        SDD_FOLLOWUP_MAX_ATTEMPTS="8",
                        SDD_TEST_CALLS=str(self.calls),
                        SDD_TEST_SCAN_DELAY="0")

    def invoke(self, mode, env=None):
        result = subprocess.run(["sh", str(COORD), mode], env=env or self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=12, check=False)
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))

    def await_condition(self, predicate, deadline=12):
        until = time.monotonic() + deadline
        while time.monotonic() < until:
            if predicate():
                return
            time.sleep(0.05)
        self.fail("timed out waiting for follow-up condition")

    def call_count(self):
        return self.calls.read_text().count("scan") if self.calls.exists() else 0

    def slot(self):
        return self.state / ".followup.worker.lock"

    def pending(self):
        return self.state / ".event.pending"

    def test_220_simultaneous_requests_single_worker(self):
        (self.state / "scan.lock").mkdir()
        with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
            list(pool.map(self.invoke, ["request"] * 220))
        self.assertTrue(self.pending().exists())
        self.assertTrue(self.slot().exists())
        log = (self.state / "log/dispatch.log").read_text()
        self.assertEqual(log.count("followup_reserved"), 1, log)
        (self.state / "scan.lock").rmdir()
        self.await_condition(lambda: self.call_count() == 1 and not self.slot().exists())
        self.assertFalse(self.pending().exists())
        self.assertEqual(self.call_count(), 1)

    def test_bounded_retry_keeps_pending_until_watchdog(self):
        env = dict(self.env, SDD_FOLLOWUP_MAX_ATTEMPTS="2")
        (self.state / "scan.lock").mkdir()
        self.invoke("request", env)
        self.await_condition(lambda: not self.slot().exists(), deadline=5)
        self.assertTrue(self.pending().exists())
        self.assertEqual(self.call_count(), 0)
        (self.state / "scan.lock").rmdir()
        self.invoke("reconcile", env)
        self.await_condition(lambda: self.call_count() == 1 and not self.slot().exists())
        self.assertFalse(self.pending().exists())

    def test_stale_slot_recovery(self):
        self.pending().write_text("1\\n")
        self.slot().mkdir()
        (self.slot() / "pid").write_text("99999999\\n")
        (self.slot() / "created_at").write_text(str(int(time.time()) - 130))
        self.invoke("reconcile")
        self.await_condition(lambda: self.call_count() == 1 and not self.slot().exists())
        self.assertFalse(self.pending().exists())
        self.assertIn("followup_orphan_recovered",
                      (self.state / "log/dispatch.log").read_text())

    def test_concurrent_stale_reapers_cannot_replace_new_generation(self):
        import shutil
        self.pending().write_text("1\\n")
        self.slot().mkdir()
        (self.slot() / "pid").write_text("99999999\\n")
        (self.slot() / "created_at").write_text(str(int(time.time()) - 130))
        (self.state / "scan.lock").mkdir()
        bindir = self.root / "bin"
        bindir.mkdir()
        entered = self.root / "entered"
        release = self.root / "release"
        mv = bindir / "mv"
        real_mv = shutil.which("mv")
        self.assertIsNotNone(real_mv)
        mv.write_text("""#!/bin/sh
: > "$SDD_TEST_ENTERED"
attempt=0
while [ ! -f "$SDD_TEST_RELEASE" ]; do
  [ "$attempt" -lt 100 ] || exit 1
  attempt=$((attempt+1))
  sleep 0.05
done
exec "$SDD_TEST_REAL_MV" "$@"
""")
        mv.chmod(0o755)
        env = dict(self.env, PATH=str(bindir) + os.pathsep + os.environ["PATH"],
                   SDD_TEST_ENTERED=str(entered), SDD_TEST_RELEASE=str(release),
                   SDD_TEST_REAL_MV=real_mv)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.invoke, "reconcile", env)
            try:
                self.await_condition(entered.exists, deadline=4)
                # Reaper A is paused after observing the stale generation.
                # B must not retire it or reserve any replacement.
                self.invoke("reconcile")
                self.assertEqual((self.slot() / "pid").read_text(), "99999999\\n")
                self.assertFalse((self.state / "log/dispatch.log").exists())
            finally:
                release.touch()
            first.result(timeout=8)
        self.await_condition(lambda: (self.slot() / "pid").exists() and
                             (self.slot() / "pid").read_text().strip() != "99999999")
        gate = self.state / ".followup.worker.flock"
        self.assertTrue(gate.is_file())
        inode = gate.stat().st_ino
        self.invoke("reconcile")
        (self.state / "scan.lock").rmdir()
        self.await_condition(lambda: self.call_count() == 1 and not self.slot().exists())
        log = (self.state / "log/dispatch.log").read_text()
        self.assertEqual(log.count("followup_orphan_recovered"), 1, log)
        self.assertEqual(log.count("followup_reserved"), 1, log)
        self.assertFalse(self.pending().exists())
        self.assertEqual(gate.stat().st_ino, inode)
        self.assertFalse(list(self.state.glob(".followup.worker.lock.stale.*")))

    def test_android_mksh_explicit_fd_forwarding_contract(self):
        source = COORD.read_text()
        self.assertEqual(source.count("flock -n 9 9>&9"), 2)
        self.assertIn('sh "$0" worker </dev/null >/dev/null 2>&1 9>&9 &', source)
        self.assertIn('--scan-once event_followup 9>&-', source)
        self.assertIn('sleep "$backoff" 9>&-', source)

    def test_direct_worker_without_inherited_gate_refused(self):
        self.slot().mkdir()
        self.pending().write_text("1\\n")
        result = subprocess.run(["sh", str(COORD), "worker"], env=self.env,
                                capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.slot() / "pid").exists())
        self.assertTrue(self.pending().exists())
        self.assertEqual(self.call_count(), 0)

    def test_unavailable_flock_preserves_pending(self):
        empty_path = self.root / "no-tools"
        empty_path.mkdir()
        result = subprocess.run(["/bin/sh", str(COORD), "request"],
                                env=dict(self.env, PATH=str(empty_path)),
                                capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(self.pending().exists())
        self.assertFalse(self.slot().exists())
        self.assertEqual(self.call_count(), 0)

    def test_event_arrives_while_followup_scan_running(self):
        env = dict(self.env, SDD_TEST_SCAN_DELAY="2")
        self.invoke("request", env)
        self.await_condition(lambda: self.call_count() >= 1)
        self.invoke("request", env)
        self.await_condition(lambda: self.call_count() >= 2, deadline=8)
        self.await_condition(lambda: not self.slot().exists(), deadline=8)
        self.assertFalse(self.pending().exists())
        self.assertEqual(self.call_count(), 2)

    def test_nonzero_scan_retries_without_lost_wakeup(self):
        fail_marker = self.root / "fail_once"
        fail_marker.write_text("1")
        env = dict(self.env, SDD_TEST_FAIL_ONCE_FILE=str(fail_marker))
        self.invoke("request", env)
        self.await_condition(lambda: self.call_count() >= 2, deadline=8)
        self.await_condition(lambda: not self.slot().exists(), deadline=8)
        self.assertEqual(self.call_count(), 2)
        self.assertFalse(self.pending().exists())
        self.assertIn("retry_preserved=yes", (self.state / "log/dispatch.log").read_text())

    def test_scan_lock_stale_guard_preserves_live_owner(self):
        import time as _time
        lock = self.state / "scan.lock"
        lock.mkdir()
        timestamp = self.state / "scan.lock.ts"
        timestamp.write_text(str(int(_time.time()) - 3600))
        owner = lock / "owner.pid"
        owner.write_text(str(os.getpid()))
        inflight = self.state / "dispatch.inflight"
        inflight.write_text("orphaned|target\\n")
        source = SERVICE.read_text()
        guard = "stale_lock_guard(){" + source.split("stale_lock_guard(){", 1)[1].split("\n}\n", 1)[0] + "\n}"
        script = "\n".join((
            "SCAN_LOCKDIR=$SDD_TEST_SCAN_LOCKDIR",
            "SCAN_LOCK_TS=$SDD_TEST_SCAN_LOCK_TS",
            "INFLIGHT_DB=$SDD_TEST_INFLIGHT_DB",
            "DATE_BIN=date; CAT_BIN=cat; MV_BIN=mv; RM_BIN=rm",
            "log(){ :; }",
            "pid_alive(){ kill -0 \"$1\" 2>/dev/null; }",
            guard,
            "stale_lock_guard",
        ))
        env = dict(self.env, SDD_TEST_SCAN_LOCKDIR=str(lock),
                   SDD_TEST_SCAN_LOCK_TS=str(timestamp),
                   SDD_TEST_INFLIGHT_DB=str(inflight),
                   DROP_DISPATCH_STALE_LOCK_SECONDS="10")
        subprocess.run(["sh", "-c", script], env=env, check=True, timeout=5)
        self.assertTrue(lock.exists(), "live scan owner must not be evicted")
        self.assertEqual(inflight.read_text(), "orphaned|target\\n",
                         "active scan inflight must remain untouched")
        owner.write_text("99999999")
        blocked_env = dict(env, SDD_TEST_INFLIGHT_DB=str(self.root / "missing" / "dispatch.inflight"))
        blocked = subprocess.run(["sh", "-c", script], env=blocked_env,
                                 check=False, timeout=5, capture_output=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertTrue(lock.exists(), "failed inflight recovery must retain the stale lock")
        subprocess.run(["sh", "-c", script], env=env, check=True, timeout=5)
        self.assertFalse(lock.exists(), "orphaned scan lock should be released")
        self.assertFalse(timestamp.exists())
        self.assertEqual(inflight.read_text(), "",
                         "dead scanner reservations must be reconciled for retry")

    def test_hotfix_ci_checks_extracted_files_without_sigpipe(self):
        workflow = (ROOT / '.github/workflows/v4142-hotfix.yml').read_text()
        self.assertNotIn('unzip -p "$zip" service.sh | grep', workflow)
        self.assertNotIn('unzip -Z1 "$zip" | grep', workflow)
        self.assertIn('unzip -p "$zip" service.sh > /tmp/sdd-v4142-verify/service.sh', workflow)
        self.assertIn("grep -Fq 'scan_lock_old_but_owner_alive' /tmp/sdd-v4142-verify/service.sh", workflow)

    def test_production_integration(self):
        source = SERVICE.read_text()
        self.assertIn("sdd-followup-coalesce.sh", source)
        self.assertIn('"$FOLLOWUP_COORDINATOR" reconcile', source)
        self.assertIn('/tools/sdd-followup-coalesce.sh request >/dev/null 2>&1 &', source)
        self.assertNotIn('--scan-once inotify_event', source)
        self.assertEqual(source.count('> "$SCAN_LOCKDIR/owner.pid"'), 2)
        self.assertEqual(source.count("trap 'scan_lock_release' 0"), 2)
        self.assertNotIn("( $SLEEP_BIN 5; /data/adb/modules/ssh_drop_dispatcher/service.sh", source)


class V4142ActivationController(unittest.TestCase):
    """Test the exact operational controller's remote-SHA evidence boundary."""

    def setUp(self):
        self.controller = ROOT / "tools/pixel_local__sdd_v4142_finalize_activation_v1.sh"
        self.expected = "b75b24c6874910c1e04a9effd2f82330572cc797a271b4af784d5f8a86b2422e"

    def parse(self, raw):
        return subprocess.run(
            ["/bin/sh", str(self.controller), "fixture-parse", raw],
            check=False, capture_output=True, text=True, timeout=5,
        )

    def test_root_sha256_readback_parses_exact_value(self):
        response = self.parse(self.expected + "  /mnt/dietpi_userdata/BACKUP/_inbox/drop/canary.txt")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertIn("RESULT: SDD_V4142_HEX_PARSE_PASS", response.stdout)
        self.assertIn(self.expected, response.stdout)

    def test_read_permission_or_unavailable_evidence_is_not_a_hash(self):
        for bad in (
            "sha256sum: Permission denied",
            "sha256sum: Keine Berechtigung",
            "sha256sum: No such file or directory",
            "1234",
            "g" * 64,
            self.expected[:-1],
        ):
            with self.subTest(raw=bad):
                response = self.parse(bad)
                self.assertEqual(response.returncode, 3)
                self.assertIn("RESULT: SDD_V4142_HEX_PARSE_STOP", response.stdout)
                self.assertNotIn("HEX_PARSE_PASS", response.stdout)

    def test_activation_keeps_production_safety_contract(self):
        src = self.controller.read_text()
        for expected in (
            'DROP_DISPATCH_ENABLED=0',
            'DROP_DISPATCH_ENABLED=1',
            'backlog_changed',
            'remote_cleanup_probe_unavailable',
            'remote_canary_not_cleaned',
            'local_smoke_not_cleaned',
            'original_rollback_missing',
            'runtime_pid_timeout',
            'followup_process_storm',
            '/system/bin/sh "$SERVICE" --disable',
            '/system/bin/sh "$SERVICE" --enable',
            'RESULT: SDD_V4142_FINAL_ACTIVATION_PASS',
        ):
            self.assertIn(expected, src)
        self.assertIn("SMOKE_LOCAL_NAME='target-pi4__sdd-v4142-smoke-20261110114858-12669.txt'", src)
        self.assertIn("SMOKE_REMOTE_NAME='target-pi4__sdd-v4142-smoke-20261110114858.txt'", src)
        self.assertIn('grep -Fqx "$SMOKE_LOCAL_NAME|3501100229:54" "$STATE/dispatch.complete"', src)
        self.assertIn('remote_file="$SMOKE_DROP/$SMOKE_REMOTE_NAME"', src)
        self.assertNotIn('$SMOKE_NAME', src)
        self.assertNotIn('service.sh --dispatch-now', src)
        self.assertNotIn('git push', src)
        self.assertNotIn('magisk --install-module', src)

    def test_postcleanup_smoke_evidence_is_exact_and_no_second_transfer(self):
        src = self.controller.read_text()
        self.assertIn('[ "$total" = 6 ] && [ "$complete" = 4 ] && [ "$blocked" = 2 ]', src)
        self.assertIn('grep -Fqx "$SMOKE_LOCAL_NAME|3501100229:54" "$STATE/dispatch.complete"', src)
        self.assertIn('grep -Fqx "$SMOKE_LOCAL_NAME|3501100229:54|target=pi4" "$STATE/dispatch.done"', src)
        self.assertIn('remote_cleanup_proof', src)
        self.assertIn('canary_absent', src)
        self.assertNotIn("rm -- '$remote_file'", src)
        self.assertNotIn('remote_hash_mismatch', src)
        self.assertNotIn('service.sh --dispatch-now', src)

    def test_runtime_readiness_uses_bounded_consecutive_live_pid_checks(self):
        src = self.controller.read_text()
        self.assertIn('await_runtime_ready(){', src)
        self.assertIn('while [ "$attempt" -lt 12 ]; do', src)
        self.assertIn('sleep 3', src)
        self.assertIn('[ "$stable" -ge 2 ]', src)
        self.assertIn('fail runtime_pid_timeout', src)
        self.assertIn('fail runtime_unstable_after_ready', src)
        self.assertIn('RUNTIME_PROBE missing=%s pid=%s', src)
        self.assertIn('for name in main.pid watchdog.pid inotifyd.pid; do', src)
        self.assertNotIn('sleep 4\n  live_pids', src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
