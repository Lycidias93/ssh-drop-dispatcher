# Called only by the dispatcher scan owner; no legacy SHA-only grants.
m1_release_marker_v2()(
    set -f
    mr_file=$1; mr_name=$2; mr_rec=$3; mr_route=$4; mr_sha=$5; mr_status=${6:-}
    mr_lock_owned(){
        [ -d "$SCAN_LOCKDIR" ] && [ ! -L "$SCAN_LOCKDIR" ] &&
        [ -f "$SCAN_LOCKDIR/owner.pid" ] && [ ! -L "$SCAN_LOCKDIR/owner.pid" ] &&
        [ "$(cat "$SCAN_LOCKDIR/owner.pid")" = "$$" ]
    }
    mr_local_matches(){
        mr_lock_owned && [ -f "$mr_file" ] && [ ! -L "$mr_file" ] &&
        [ "${mr_file##*/}" = "$mr_name" ] &&
        [ "$(record "$mr_file")" = "$mr_rec" ] &&
        [ "$(file_sha256_strict "$mr_file")" = "$mr_sha" ] &&
        [ "$(targets_for "$mr_name")" = "$mr_route" ] &&
        [ "$(file_size_bytes "$mr_file")" = "$mr_size" ]
    }
    [ "$PIDD_POLICY_VERSION" = v4115 ] || return 1
    sdd_marker_hex "$mr_sha" || return 1
    mr_targets=$(sdd_marker_norm "$mr_route") || return 1
    mr_key=$(sdd_marker_key "$mr_name" "$mr_sha" "$mr_targets") || return 1
    mr_size=$(file_size_bytes "$mr_file") || return 1
    mr_local_matches || return 1
    mr_dir="$SORTIFY_RELEASE_DIR-v2"
    mr_marker="$mr_dir/$mr_key.env"
    sdd_marker_private_dir "$mr_dir" || return 1
    if [ -e "$mr_marker" ] || [ -L "$mr_marker" ]; then
        sdd_marker_valid "$mr_marker" "$mr_name" "$mr_sha" "$mr_size" "$mr_targets"
        return $?
    fi
    if [ -z "$mr_status" ]; then
        mr_status=$(delivery_status "$mr_file" "$mr_sha" "$mr_rec") || return 1
    fi
    [ "$(m1_field "$mr_status" m1_expected_sha256)" = "$mr_sha" ] &&
    [ "$(m1_field "$mr_status" m1_requested_record)" = "$mr_rec" ] &&
    [ "$(m1_field "$mr_status" delivery_status_base)" = "$mr_name" ] &&
    [ "$(m1_field "$mr_status" final_gate)" = PASS ] &&
    [ "$(sdd_marker_norm "$(m1_field "$mr_status" done_targets)")" = "$mr_targets" ] &&
    [ "$(sdd_marker_norm "$(m1_field "$mr_status" remote_targets)")" = "$mr_targets" ] || return 1
    mr_remote=$(m1_field "$mr_status" effective_remote_name)
    mr_outcome=$(m1_field "$mr_status" identity_outcome)
    mr_legacy=$(m1_field "$mr_status" rec)
    [ -n "$mr_legacy" ] || return 1
    for mr_target in $mr_route; do
        already_done "$mr_legacy" "$mr_target" || return 1
        if m1_quarantined "$mr_legacy" "$mr_target" || m1_quarantined "$mr_rec" "$mr_target"; then return 1; fi
        [ "$(m1_field "$mr_status" "remote_${mr_target}_digest")" = "$mr_sha" ] || return 1
    done
    mr_body=$(sdd_marker_body "$mr_name" "$mr_sha" "$mr_size" "$mr_targets" "$mr_remote" "$mr_outcome") || return 1
    mr_local_matches || return 1
    umask 077
    sdd_marker_private_dir "$mr_dir" || return 1
    mr_tmp=$(mktemp "$mr_dir/.stage.XXXXXX") || return 1
    trap 'rm -f "$mr_tmp"' 0
    trap 'exit 1' HUP INT TERM
    printf '%s\n' "$mr_body" > "$mr_tmp" || return 1
    chmod 600 "$mr_tmp" || return 1
    sdd_marker_valid "$mr_tmp" "$mr_name" "$mr_sha" "$mr_size" "$mr_targets" || return 1
    mr_local_matches || return 1
    if ! ln -T "$mr_tmp" "$mr_marker" 2>/dev/null; then
        sdd_marker_valid "$mr_marker" "$mr_name" "$mr_sha" "$mr_size" "$mr_targets" || return 1
    fi
    sdd_marker_valid "$mr_marker" "$mr_name" "$mr_sha" "$mr_size" "$mr_targets"
)

release_sortify_marker()(
    rm_expected=${6:-}
    [ -n "$rm_expected" ] || rm_expected=$(file_sha256_strict "$1") || return 1
    m1_release_marker_v2 "$1" "$2" "$3" "$4" "$rm_expected" ||
        { log "WARN sortify_v2 marker_not_published file=$2"; return 1; }
)
