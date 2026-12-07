# M1 source-only read-only status/wait integration. No DB or marker writes.
m1_field(){
  printf '%s\n' "$1" | "$SED_BIN" -n "s/^$2=//p"
}

m1_result(){
  printf 'identity_outcome=%s\nidentity_reason=%s\n' "$1" "$2"
  case "$1" in
    PASS_EXACT|PASS_ALIAS_REUSED) printf 'final_gate=PASS\n'; return 0 ;;
    PENDING) printf 'final_gate=FAIL\n'; return 1 ;;
    *) printf 'final_gate=FAIL\n'; return 2 ;;
  esac
}

m1_quarantined(){
  [ -n "$1" ] && [ -f "$QUAR_DB" ] || return 1
  while IFS= read -r m1_line || [ -n "$m1_line" ]; do
    case "$m1_line" in "$1|target=$2|reason="*"|policy=$PIDD_POLICY_VERSION") return 0 ;; esac
  done < "$QUAR_DB"
  return 1
}

delivery_status(){
  (
    set -f
    m1_in=${1:-}; m1_expected=${2:-${SDD_M1_EXPECTED_SHA256:-}}; m1_requested_rec=${3:-${SDD_M1_EXPECTED_RECORD:-}}
    m1_helper="$MODDIR/bin/sdd-identity-status-arm64"
    printf 'host_run=no\n'
    [ -x "$m1_helper" ] || { m1_result FAIL_TERMINAL_DELIVERY helper_unavailable; return $?; }
    case "$m1_in" in ''|*[[:cntrl:]]*) m1_result FAIL_TERMINAL_DELIVERY invalid_input; return $? ;; esac
    case "$m1_in" in /*) m1_file=$m1_in ;; *) m1_file="$DROP_DISPATCH_SCAN_DIR/$m1_in" ;; esac
    m1_base=$("$BASENAME_BIN" "$m1_file")
    case "$m1_base" in ''|*'|'*|*[[:cntrl:]]*) m1_result FAIL_TERMINAL_DELIVERY invalid_name; return $? ;; esac
    printf 'delivery_status_file=%s\ndelivery_status_base=%s\n' "$m1_file" "$m1_base"
    is_partial "$m1_base" && { m1_result FAIL_TERMINAL_DELIVERY partial_file; return $?; }
    is_sidecar "$m1_base" && { m1_result FAIL_TERMINAL_DELIVERY sidecar_file; return $?; }
    is_supported "$m1_base" || { m1_result FAIL_TERMINAL_DELIVERY unsupported_file; return $?; }
    m1_route=$(targets_for "$m1_base")
    [ -n "$m1_route" ] || { m1_result FAIL_TARGET_CONFLICT no_targets; return $?; }
    printf 'targets=%s\n' "$m1_route"
    m1_local=no
    if [ -L "$m1_file" ]; then m1_result FAIL_TERMINAL_DELIVERY symlink_source; return $?; fi
    if [ -f "$m1_file" ]; then
      m1_local=yes
      m1_observed=$(file_sha256_strict "$m1_file" 2>/dev/null || true)
      m1_rec=$(record "$m1_file" 2>/dev/null || true)
      printf '%s\n' "$m1_observed" | "$GREP_BIN" -Eq '^[0-9a-f]{64}$' || { m1_result FAIL_TERMINAL_DELIVERY local_sha_unavailable; return $?; }
      [ -z "$m1_expected" ] || [ "$m1_observed" = "$m1_expected" ] || { m1_result FAIL_SHA_CONFLICT local_sha_changed; return $?; }
      [ -z "$m1_requested_rec" ] || [ "$m1_rec" = "$m1_requested_rec" ] || { m1_result FAIL_TERMINAL_DELIVERY local_record_changed; return $?; }
      m1_expected=$m1_observed; m1_requested_rec=$m1_rec
    elif [ -e "$m1_file" ]; then
      m1_result FAIL_TERMINAL_DELIVERY nonregular_source; return $?
    fi
    printf 'local_exists=%s\n' "$m1_local"
    m1_plan=$("$m1_helper" plan "$STATE_DIR/identity-index-v2" "$m1_base" "$m1_expected" "$m1_requested_rec" $m1_route) || { m1_result FAIL_TERMINAL_DELIVERY helper_failed; return $?; }
    m1_kind=$(m1_field "$m1_plan" outcome)
    case "$m1_kind" in
      READY_EXACT|READY_ALIAS) ;;
      FAIL_SHA_CONFLICT|FAIL_TARGET_CONFLICT|FAIL_TERMINAL_DELIVERY) m1_result "$m1_kind" "$(m1_field "$m1_plan" reason)"; return $? ;;
      *) m1_result FAIL_TERMINAL_DELIVERY invalid_plan; return $? ;;
    esac
    m1_remote=$(m1_field "$m1_plan" remote_name)
    m1_legacy=$(m1_field "$m1_plan" legacy_record)
    m1_expected=$(m1_field "$m1_plan" expected_sha256)
    m1_targets=$(m1_field "$m1_plan" targets)
    printf 'm1_expected_sha256=%s\nm1_requested_record=%s\neffective_remote_name=%s\nrec=%s\n' "$m1_expected" "$m1_requested_rec" "$m1_remote" "$m1_legacy"
    m1_complete=no; complete_recorded "$m1_legacy" && m1_complete=yes
    printf 'dispatch_complete=%s\nsortify_marker=not_checked\n' "$m1_complete"
    m1_list=$(printf '%s' "$m1_targets" | tr ',' ' ')
    set -- decide "$m1_kind" "$m1_base" "$m1_remote" "$m1_legacy" "$m1_expected" "$m1_targets"
    m1_done_all=yes; m1_remote_all=yes; m1_done_targets=; m1_remote_targets=; m1_missing_targets=
    for m1_t in $m1_list; do
      m1_done=no; m1_quar=no; m1_sha=
      already_done "$m1_legacy" "$m1_t" && m1_done=yes
      if m1_quarantined "$m1_legacy" "$m1_t" || m1_quarantined "$m1_requested_rec" "$m1_t"; then m1_quar=yes; fi
      if [ "$m1_done" = yes ] && [ "$m1_quar" = no ]; then
        m1_sha=$(remote_sha256 "$(target_host "$m1_t")" "$(target_dir "$m1_t")/$m1_remote" 2>/dev/null || true)
        printf '%s\n' "$m1_sha" | "$GREP_BIN" -Eq '^[0-9a-f]{64}$' || m1_sha=
      fi
      if [ "$m1_done" = yes ]; then m1_done_targets="$m1_done_targets $m1_t"; else m1_done_all=no; fi
      if [ -n "$m1_sha" ]; then
        m1_remote_targets="$m1_remote_targets $m1_t"; m1_exists=yes
      else
        m1_remote_all=no; m1_missing_targets="$m1_missing_targets $m1_t"; m1_exists=unknown
      fi
      printf 'dispatch_done_%s=%s\nremote_%s_exists=%s\nremote_%s_digest=%s\n' "$m1_t" "$m1_done" "$m1_t" "$m1_exists" "$m1_t" "${m1_sha:-unknown}"
      set -- "$@" "$m1_t|$m1_done|$m1_quar|$m1_sha"
    done
    printf 'done_targets=%s\nremote_targets=%s\nmissing_targets=%s\ndispatch_done_all=%s\nremote_all=%s\n' "$m1_done_targets" "$m1_remote_targets" "$m1_missing_targets" "$m1_done_all" "$m1_remote_all"
    m1_decision=$("$m1_helper" "$@") || { m1_result FAIL_TERMINAL_DELIVERY helper_failed; return $?; }
    m1_outcome=$(m1_field "$m1_decision" outcome)
    case "$m1_outcome" in
      PASS_EXACT|PASS_ALIAS_REUSED)
        # Recheck mutable local identity after remote reads; a disappeared
        # source is safe only because the expected digest was already pinned.
        if [ -L "$m1_file" ]; then m1_result FAIL_TERMINAL_DELIVERY symlink_source; return $?; fi
        if [ -f "$m1_file" ]; then
          [ "$(file_sha256_strict "$m1_file" 2>/dev/null || true)" = "$m1_expected" ] || { m1_result FAIL_SHA_CONFLICT local_sha_changed; return $?; }
          if [ -n "$m1_requested_rec" ]; then
            [ "$(record "$m1_file" 2>/dev/null || true)" = "$m1_requested_rec" ] || { m1_result FAIL_TERMINAL_DELIVERY local_record_changed; return $?; }
          fi
        elif [ -e "$m1_file" ]; then m1_result FAIL_TERMINAL_DELIVERY nonregular_source; return $?; fi
        for m1_t in $m1_list; do
          if m1_quarantined "$m1_legacy" "$m1_t" || m1_quarantined "$m1_requested_rec" "$m1_t"; then m1_result FAIL_QUARANTINED state_changed; return $?; fi
          already_done "$m1_legacy" "$m1_t" || { m1_result PENDING state_changed; return $?; }
        done
        if [ "$m1_local" = yes ]; then printf 'recovery_mode=local_source_confirmed\n'; else printf 'recovery_mode=remote_first\n'; fi
        m1_result "$m1_outcome" fresh_all_target_sha ;;
      PENDING) m1_result PENDING target_evidence_incomplete ;;
      FAIL_SHA_CONFLICT|FAIL_TARGET_CONFLICT|FAIL_QUARANTINED|FAIL_TERMINAL_DELIVERY) m1_result "$m1_outcome" target_evidence_rejected ;;
      *) m1_result FAIL_TERMINAL_DELIVERY invalid_decision ;;
    esac
  )
}

wait_delivery(){
  (
    m1_wait_in=${1:-}; m1_timeout=${2:-300}; m1_interval=${3:-5}
    case "$m1_timeout" in ''|*[!0-9]*) m1_timeout=300 ;; esac
    case "$m1_interval" in ''|*[!0-9]*) m1_interval=5 ;; esac
    m1_timeout=$(printf '%s' "$m1_timeout" | "$SED_BIN" 's/^0*//'); m1_timeout=${m1_timeout:-0}
    m1_interval=$(printf '%s' "$m1_interval" | "$SED_BIN" 's/^0*//'); m1_interval=${m1_interval:-0}
    [ "$m1_timeout" -ge 0 ] 2>/dev/null || m1_timeout=300
    [ "$m1_interval" -ge 0 ] 2>/dev/null || m1_interval=5
    [ "$m1_timeout" -ge 10 ] || m1_timeout=10
    [ "$m1_timeout" -le 3600 ] || m1_timeout=3600
    [ "$m1_interval" -ge 2 ] || m1_interval=2
    [ "$m1_interval" -le 60 ] || m1_interval=60
    m1_wait_sha=${SDD_M1_EXPECTED_SHA256:-}; m1_wait_rec=${SDD_M1_EXPECTED_RECORD:-}
    m1_tmp=$("$MKTEMP_BIN" "$STATE_DIR/wait-delivery.XXXXXX") || { m1_result FAIL_TERMINAL_DELIVERY status_temp_unavailable; return $?; }
    trap '"$RM_BIN" -f "$m1_tmp"' 0
    trap 'exit 129' HUP; trap 'exit 130' INT; trap 'exit 143' TERM
    m1_start=$("$DATE_BIN" +%s) || return 2
    m1_max_polls=$((m1_timeout / m1_interval + 2)); m1_poll=0
    printf 'wait_delivery_file=%s\ntimeout_seconds=%s\ninterval_seconds=%s\nhost_run=no\n' "$m1_wait_in" "$m1_timeout" "$m1_interval"
    while [ "$m1_poll" -lt "$m1_max_polls" ]; do
      m1_poll=$((m1_poll + 1))
      if delivery_status "$m1_wait_in" "$m1_wait_sha" "$m1_wait_rec" > "$m1_tmp" 2>&1; then m1_rc=0; else m1_rc=$?; fi
      "$CAT_BIN" "$m1_tmp" || return 2
      case "$m1_rc" in
        0) printf 'wait_delivery=PASS\nfinal_gate=PASS\nRESULT: SDD_WAIT_DELIVERY_DONE\n'; return 0 ;;
        1) ;;
        *) printf 'wait_delivery=FAIL\nfinal_gate=FAIL\nRESULT: SDD_WAIT_DELIVERY_TERMINAL\n'; return 2 ;;
      esac
      if [ -z "$m1_wait_sha" ]; then m1_wait_sha=$("$SED_BIN" -n 's/^m1_expected_sha256=//p' "$m1_tmp"); fi
      if [ -z "$m1_wait_rec" ]; then m1_wait_rec=$("$SED_BIN" -n 's/^m1_requested_record=//p' "$m1_tmp"); fi
      printf '%s\n' "$m1_wait_sha" | "$GREP_BIN" -Eq '^[0-9a-f]{64}$' || { m1_result FAIL_TERMINAL_DELIVERY expected_identity_unavailable; return $?; }
      m1_now=$("$DATE_BIN" +%s) || return 2
      [ "$((m1_now - m1_start))" -lt "$m1_timeout" ] || break
      [ "$m1_poll" -lt "$m1_max_polls" ] || break
      "$SLEEP_BIN" "$m1_interval" || return 2
    done
    printf 'wait_delivery=FAIL\nRESULT: SDD_WAIT_DELIVERY_TIMEOUT\n'
    m1_result FAIL_TERMINAL_DELIVERY timeout
  )
}
