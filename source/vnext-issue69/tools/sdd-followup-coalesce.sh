#!/system/bin/sh
# One reserved follow-up worker per dispatcher state directory. No recursive forks.
STATE_DIR=${SDD_FOLLOWUP_STATE_DIR:-/data/adb/ssh-drop-dispatcher}
SERVICE=${SDD_FOLLOWUP_SERVICE:-/data/adb/modules/ssh_drop_dispatcher/service.sh}
SLOT="$STATE_DIR/.followup.worker.lock"
GATE="$STATE_DIR/.followup.worker.flock"
PENDING="$STATE_DIR/.event.pending"
SCAN="$STATE_DIR/scan.lock"
LOG="$STATE_DIR/log/dispatch.log"
DELAY=${SDD_FOLLOWUP_DELAY_SECONDS:-5}
MAX=${SDD_FOLLOWUP_MAX_ATTEMPTS:-24}
case "$DELAY" in ''|*[!0-9]*) DELAY=5;; esac
case "$MAX" in ''|*[!0-9]*) MAX=24;; esac
[ "$DELAY" -ge 1 ] && [ "$DELAY" -le 60 ] || DELAY=5
[ "$MAX" -ge 1 ] && [ "$MAX" -le 240 ] || MAX=120

now(){ date +%s 2>/dev/null || printf '0\n'; }
note(){ printf '%s %s\n' "$(now)" "$*" >> "$LOG" 2>/dev/null || true; }
slot_owner(){ [ -f "$SLOT/pid" ] && cat "$SLOT/pid" 2>/dev/null || true; }
owner_alive(){
  owner="$(slot_owner)"
  case "$owner" in ''|*[!0-9]*) return 1;; esac
  [ "$owner" -gt 1 ] 2>/dev/null && kill -0 "$owner" 2>/dev/null
}
# All new contenders share one stable inode. Never unlink the gate. The
# directory is a legacy diagnostic/migration record, not the exclusion lock.
# Android mksh closes shell-private descriptors across exec unless forwarded.
gate_lock(){
  if [ -x /system/bin/toybox ]; then /system/bin/toybox flock -n 9 9>&9
  else flock -n 9 9>&9
  fi
}
gate_supported(){
  if [ -x /system/bin/toybox ]; then /system/bin/toybox flock --help >/dev/null 2>&1
  else command -v flock >/dev/null 2>&1
  fi
}
cleanup(){
  [ "$(slot_owner)" = "$$" ] || return 0
  rm -f "$SLOT/pid" "$SLOT/created_at" 2>/dev/null || true
  rmdir "$SLOT" 2>/dev/null || true
}
reserve(){
  [ -f "$PENDING" ] || return 0
  if mkdir "$SLOT" 2>/dev/null; then
    now > "$SLOT/created_at" || return 1
    # Worker inherits the locked open file description, not just its pathname.
    sh "$0" worker </dev/null >/dev/null 2>&1 9>&9 &
    note "INFO followup_reserved pid=$! policy=singleflight"
  fi
}
recover_slot(){
  [ -d "$SLOT" ] && [ ! -L "$SLOT" ] || return 0
  owner_alive && return 0
  created=0
  [ -f "$SLOT/created_at" ] && created="$(cat "$SLOT/created_at" 2>/dev/null || printf '0')"
  case "$created" in ''|*[!0-9]*) created=0;; esac
  [ "$created" -gt 0 ] 2>/dev/null || created="$(stat -c %Y "$SLOT" 2>/dev/null || printf '0')"
  case "$created" in ''|*[!0-9]*) return 0;; esac
  age=$(( $(now) - created ))
  [ "$age" -ge 60 ] || return 0
  # The same gate protects observation, retirement and replacement.
  retired="$SLOT.stale.$$.$age"
  [ ! -e "$retired" ] && [ ! -L "$retired" ] || return 1
  if mv "$SLOT" "$retired" 2>/dev/null; then
    rm -rf "$retired" 2>/dev/null || true
    note "WARN followup_orphan_recovered age=$age"
  fi
}
schedule()(
  umask 077
  [ -d "$STATE_DIR" ] && [ ! -L "$STATE_DIR" ] || return 1
  [ ! -L "$GATE" ] || return 1
  if [ -e "$GATE" ]; then [ -f "$GATE" ] || return 1; fi
  gate_supported || { note "WARN followup_gate_unavailable pending_preserved=yes"; return 1; }
  exec 9>>"$GATE" || return 1
  # Busy is a normal coalescing result; leave PENDING for the owner/watchdog.
  gate_lock || return 0
  [ "$1" != reconcile ] || recover_slot || return 1
  reserve
)
run_worker(){
  # Refuse a standalone worker without the inherited gate descriptor.
  [ "/proc/$$/fd/9" -ef "$GATE" ] && gate_lock || exit 1
  [ -d "$SLOT" ] && [ ! -L "$SLOT" ] || exit 0
  printf '%s\n' "$$" > "$SLOT/pid" || exit 1
  worker_reason=running
  trap 'worker_rc=$?; cleanup; note "INFO followup_worker_exit pid=$$ rc=$worker_rc reason=$worker_reason"' 0
  trap 'worker_reason=signal_hup; exit 129' 1
  trap 'worker_reason=signal_int; exit 130' 2
  trap 'worker_reason=signal_term; exit 143' 15
  note "INFO followup_worker_started pid=$$ policy=singleflight"
  attempt=0
  backoff=$DELAY
  while [ "$attempt" -lt "$MAX" ]; do
    [ -f "$PENDING" ] || { worker_reason=pending_cleared; return 0; }
    if [ ! -d "$SCAN" ]; then
      # Don't leak the gate into a scan or any of its descendants.
      if ! "$SERVICE" --scan-once event_followup 9>&- >/dev/null 2>&1; then
        printf '1\n' > "$PENDING"
        note "WARN followup_scan_error retry_preserved=yes"
      fi
      [ -f "$PENDING" ] || { worker_reason=pending_cleared; return 0; }
    fi
    attempt=$((attempt + 1))
    sleep "$backoff" 9>&-
    [ "$backoff" -ge 30 ] || backoff=$((backoff * 2))
    [ "$backoff" -le 30 ] || backoff=30
  done
  worker_reason=retry_deferred
  note "WARN followup_retry_deferred attempts=$MAX event_pending=yes"
  return 0
}
case "${1:-}" in
  request)
    printf '1\n' > "$PENDING" || exit 1
    schedule request
    ;;
  reconcile)
    schedule reconcile
    ;;
  worker)
    run_worker
    ;;
  *)
    echo "usage: sdd-followup-coalesce.sh request|reconcile|worker" >&2
    exit 64
    ;;
esac
