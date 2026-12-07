# SDD_SORTIFY_RELEASE_V2: portable data-only marker contract.
sdd_marker_hex(){ case "$1" in ''|*[!0-9a-f]*) return 1;; esac; [ "${#1}" -eq 64 ]; }
sdd_marker_name(){
    case "$1" in ''|.|..|*/*|*\\*|*'|'*|*[[:cntrl:]]*) return 1;; esac
    [ "$(printf '%s' "$1" | wc -c | tr -d ' ')" -le 255 ]
}
sdd_marker_norm()(
    set -f; LC_ALL=C; export LC_ALL
    words=$(printf '%s' "$1" | tr ',' ' ') || return 1
    set -- $words
    [ "$#" -gt 0 ] && [ "$#" -le 64 ] || return 1
    for word do
        case "$word" in ''|*[!a-z0-9_]*) return 1;; esac
        [ "${#word}" -le 32 ] || return 1
    done
    printf '%s\n' "$@" | sort -u | tr '\n' ',' | sed 's/,$//'
)
sdd_marker_route()(
    sdd_marker_name "$1" || return 1
    n=$(printf '%s' "$1" | LC_ALL=C tr '[:upper:]' '[:lower:]')
    case "$n" in
      target-*__*) p=${n#target-}; p=${p%%__*}; case "$p" in ''|*[!a-z0-9_]*) return 1;; esac ;;
      targets-*__*) p=${n#targets-}; p=${p%%__*}; case "$p" in ''|-*|*-|*--*|*[!a-z0-9_-]*) return 1;; esac ;;
      *) return 1;;
    esac
    sdd_marker_norm "$(printf '%s' "$p" | tr '-' ' ')"
)
sdd_marker_hash()(
    if command -v sha256sum >/dev/null 2>&1; then h=$(sha256sum) || return 1; else h=$(toybox sha256sum) || return 1; fi
    h=${h%% *}; sdd_marker_hex "$h" || return 1
    printf '%s' "$h"
)
sdd_marker_key(){
    sdd_marker_hex "$2" && [ "$(sdd_marker_route "$1")" = "$3" ] && [ -n "$3" ] || return 1
    printf '%s\n' SDD_SORTIFY_RELEASE_V2 "$1" "$2" "$3" | sdd_marker_hash
}
sdd_marker_semantic(){ printf '%s' "$1" | sed -E 's/(.*) \([1-9][0-9]*\)(\.[^/]+)$/\1\2/'; }
sdd_marker_body()(
    name=$1; digest=$2; bytes=$3; targets=$4; remote=$5; outcome=$6
    sdd_marker_key "$name" "$digest" "$targets" >/dev/null || return 1
    sdd_marker_name "$remote" && [ "$(sdd_marker_route "$remote")" = "$targets" ] || return 1
    case "$bytes" in ''|*[!0-9]*) return 1;; esac
    case "$outcome" in
      PASS_EXACT) [ "$name" = "$remote" ] || return 1;;
      PASS_ALIAS_REUSED) [ "$name" != "$remote" ] && [ "$(sdd_marker_semantic "$name")" = "$(sdd_marker_semantic "$remote")" ] || return 1;;
      *) return 1;;
    esac
    printf '%s\n' 'schema=SDD_SORTIFY_RELEASE_V2' 'released=yes' 'authority=dispatcher' 'policy=v4115' \
      "filename=$name" "sha256=$digest" "size=$bytes" "targets=$targets" "done_targets=$targets" \
      'pending_targets=' "remote_name=$remote" "identity_outcome=$outcome" 'remote_sha_verified=yes'
)
sdd_marker_private_dir(){ [ -d "$1" ] && [ ! -L "$1" ] && [ "$(stat -c '%a:%u' "$1")" = "700:$(id -u)" ]; }
sdd_marker_valid()(
    marker=$1; shift
    [ -f "$marker" ] && [ ! -L "$marker" ] && [ "$(stat -c '%a:%u' "$marker")" = "600:$(id -u)" ] || return 1
    size=$(wc -c < "$marker" | tr -d ' ') || return 1
    [ "$size" -gt 0 ] && [ "$size" -le 4096 ] || return 1
    remote=$(sed -n 's/^remote_name=//p' "$marker") || return 1
    outcome=$(sed -n 's/^identity_outcome=//p' "$marker") || return 1
    body=$(sdd_marker_body "$@" "$remote" "$outcome") || return 1
    expected=$(printf '%s\n' "$body" | sdd_marker_hash) || return 1
    actual=$(sdd_marker_hash < "$marker") || return 1
    [ "$actual" = "$expected" ]
)
