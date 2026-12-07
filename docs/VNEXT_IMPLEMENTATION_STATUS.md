# SSH Drop Dispatcher vNext Implementation Status

Roadmap: [`docs/VNEXT_ROADMAP.md`](VNEXT_ROADMAP.md)  
Stable Return guide: [`docs/RETURN_CHANNEL_V1_STABLE.md`](RETURN_CHANNEL_V1_STABLE.md)  
Frozen Return contract: [`docs/RETURN_CHANNEL_V1.md`](RETURN_CHANNEL_V1.md)

## Current baseline

- Public stable: [v4.14.7](https://github.com/Lycidias93/ssh-drop-dispatcher/releases/tag/v4.14.7) / `4140700`.
- Accepted runtime basis: `4.14.7-core072-profile-compat-v1` (existing release acceptance; no fresh device execution in this reconciliation).
- Exact public ZIP SHA-256: `e88deb94d97267be162c6d7c34ec54238bd4371a5cb549ba7705bc886abb9774`, 6531665 bytes.
- Stable tag source: `6c97f7387a00618c6c0f5295c98c50174178dc84`; metadata main baseline `78e1ce99c1dd9f995c3cb7e4410dcd019fddc9f8`.
- CLI remains v3.
- Persistent Android runtime SoT remains `/data/adb/ssh-drop-dispatcher`.
- Outbound dispatcher, dispatcher-owned remote SHA-256 verification and delivery state remain authoritative.
- Target payload autoexecution, arbitrary remote-command transport and RPC remain forbidden.

## Return Channel v1

Return Channel v1 was implemented and accepted for the v4.14.0 stable promotion; it remains part of the current stable line. The public generic layer includes:

- target-specific `SDD_DELIVERY_BINDING_V1` evidence after successful outbound remote-SHA verification;
- versioned Return request, receipt, acceptance and state contracts;
- optional per-target Return capability sidecars;
- exact-path pull-based SSH/SCP collection initiated by Android;
- dedicated inbound storage outside the outbound dispatch scan path;
- strict origin, correlation, path, symlink, size, count, SHA and replay checks;
- atomic local adoption;
- independent outbound-delivery, Return-transport and producer-result semantics;
- additive CLI v3 `sdd return ...` commands;
- read-only Returns inventory and bounded typed operations in WebUI Core 0.6.

## Historical RC4 acceptance

The accepted RC4 line adds bounded named-delivery scan fairness on top of the Return/Core-0.6 candidate:

- `dispatch-file` uses a named-file scan rather than a full queue scan;
- named-file lock acquisition is bounded;
- single-flight follow-up was the design intent; a shipped scheduler regression was later fixed in v4.14.2 (#69 / #70);
- the real outbound-delivery + Return round trip completed successfully with remote SHA verification, Return request/probe/collect, correlation and marker verification.

Stable `v4.14.0` was the deterministic promotion of the accepted RC4 payload. The original promotion contract required identical functional bytes and only a `module.prop` change. This is historical evidence, not the current release procedure or current package identity.

## Current backlog reconciliation — 2026-12-07

The exact downloaded v4.14.7 ZIP was SHA-256 verified and inspected without executing module code. No new runtime or device test is claimed.

- **M1 (#53):** the packaged identity-v2 helper exists and normal SCP verifies remote SHA before done/complete (service lines 1712–1729). Active record still uses basename/cksum (513–518); canonicalization still strips numeric dash suffixes generically (527–539). Alias-aware terminal states are not implemented as specified; Sortify marker lacks an explicit v2 identity and retains a cksum fallback (665–694). Both pi3/pi4 use pi4 free-space variables (784–799). Keep the original issue open until the complete fixture/device gates pass.
- **M2 (#54):** v4.14.2 coalescing is shipped; the current package contains the helper and service binding. Existing diagnostics/counts and v4.14.7 bounded inventories do not establish versioned retry state, queue-age/terminal metrics or safe maintenance. Preserve the no-auto-requeue default and require M1 acceptance first.
- **M3 (#55):** CLI v3 queue/trace/preflight/receipts, named-file dispatch and Return v1 are implemented. Machine capability explicitly reports `python_delivery=unsupported`; audit current documentation rather than silently supporting Python. Canonical caller identity/follow-up, remaining identity-centric visibility and Windows target scope remain after M1/M2. Reuse Return v1 instead of duplicating its transport.

The exact remaining requirements and original acceptance markers are retained in [#53](https://github.com/Lycidias93/ssh-drop-dispatcher/issues/53), [#54](https://github.com/Lycidias93/ssh-drop-dispatcher/issues/54), and [#55](https://github.com/Lycidias93/ssh-drop-dispatcher/issues/55).

## M1 source preparation — independent target free-space limits

`tools/prepare_vnext_m1_space.py` derives a source-only service overlay from the exact published v4.14.7 ZIP. It rejects a different archive or service digest and changes only the two pi3/pi4 minimum/warning selectors. It verifies the extracted functions in isolation: defaults, explicit independent values, absent/empty values, zero and unchanged other-target defaults. No service is started and no transfer is performed. The source fixture is wired into `verify.yml`.

The overlay is **not** a new module package or installed fix. The released service still has the old behavior until a separately accepted M1 candidate is built and promoted. Existing custom pi3 values become effective independently; missing/empty values retain the established pi3 defaults. Check effective policy before any later installation.

Remaining M1 migration design (not implementation): preserve old delivery records as historical evidence; introduce a versioned identity index keyed by semantic name, verified SHA-256, normalized target set and policy. Never derive verified content identity from cksum alone. Resolve aliases only with trusted content/target evidence; retain intentional suffixes. Backward-compatible readers must distinguish legacy, exact, alias-reused, conflict, quarantine and terminal-failure states. Keep old records and Sortify `policy=v4115` readable; atomically publish a verified v2 marker only after delivery verification. Require fixtures for migration/restart, alias conflicts, partial target success, rollback, remote mismatch, missing source and independent free-space policy before complete M1 acceptance.

## M1 additive identity evidence index (source-only)

`source/vnext-m1/identity_index.go` is an isolated Go library implementing `SDD_IDENTITY_INDEX_V2`. It is not yet a packaged binary, a dispatcher callsite, a migration runner, or a new runtime authority.

- `Import` requires the exact existing legacy record, an independently established expected SHA-256 and exact remote filename/SHA evidence for every normalized target. It keeps the original `SDD-<16 hex>` delivery ID derivation and `policy=v4115`. It refuses missing, duplicate, foreign-target or inconsistent proofs and never promotes cksum alone.
- `Lookup` distinguishes exact and parenthesized-alias **candidates**, SHA conflict, target conflict, ambiguity and absence. Dash/date/build suffixes remain literal. Candidate match is not a terminal delivery PASS; the trusted caller must freshly reverify the selected actual remote filename and content on every target.
- `Publish` stores immutable, content-addressed, canonical JSON in a trusted, caller-owned 0700 directory (0600 records), using same-directory staging, sync, no-overwrite atomic hard link and exact readback. `Load` rejects corrupt, malformed, symlink or incompatible evidence. An orphan staging file is not evidence. Idempotent publication of an existing exact record works at capacity.
- The source fixture bounds the directory to 4096 entries (including orphan staging files), record reads to 64 KiB, and target sets to 64 inputs. Capacity is fail-closed, not eviction. A production sizing/retention and Android filesystem/ownership/serialization review is required before integration. The caller must own the trusted state directory and existing scan lock, and handle interrupted staging cleanup without deleting committed evidence.
- The existing `dispatch.done`, `dispatch.complete`, quarantine/inflight data, receipts, Sortify markers and Return v1 correlation remain unchanged. No historical records are silently upgraded. The caller must prove that the expected digest and legacy record refer to the same actual artifact, preserve verified per-target evidence, and never reconstruct an expected SHA from an unverified remote object alone.

The v4.14.7 service also has two concrete integration hazards: `handle_duplicate_alias` may reuse a digest-named Sortify marker on existence alone, without checking its target set; `delivery_status` can report `final_gate=PASS` from remote existence and legacy state without comparing all remote digests to an independently established expected SHA. These are part of existing M1 #53, not fixed by the isolated library.

Next implementation boundary: integrate this evidence contract into exact v4.14.7-derived scan/status/wait and marker paths under the existing lock, with fresh expected-content/target binding and compatibility with legacy state and Return/Sortify consumers. Add the six original terminal outcomes and fail-closed quarantine/terminal handling; test partial delivery, stale/missing source, alias conflicts, requeue/restart and rollback, then build an exact candidate. Keep full M1 acceptance and device installation separate. Do not treat the library fixture marker as the original full M1 marker.

## M1 status/wait source integration

The read-only status helper and shell adapter implement all six M1 terminal outcomes plus PENDING. They require independently established SHA-256, fresh exact remote filename/content proof on every normalized target, exact legacy done records and no quarantine. Legacy records without expected SHA are insufficient; aliases without a trusted digest fail closed. Wait pins the expected identity across polls. The workflow preflight captures the artifact SHA and exact record, rechecks after target checks, and passes both to wait. No scan/index/marker state is written by status.

`tools/prepare_vnext_m1_status.py` derives only service/workflow sources from the exact published archive, after the space overlay, checking anchors, syntax, determinism and readback. CI runs native Go/race/vet, 16 synthetic adapter cases and an Android arm64 cross-build. The original `final_gate` and wait result fields remain, but terminal failures return 2 rather than pending 1; unavailable remote hashes are unknown, and the historical Sortify marker field is not checked. Audit existing consumers before acceptance. Poll count is bounded; this does not establish a hard overall deadline for individual SSH calls.

Remaining: scan-side evidence publication and exact target-set alias reuse; Sortify v2 marker writer and rollback; complete restart/requeue/migration and consumer compatibility tests. Source-only, not an installed fix or a new release. The released v4.14.7 service has no `record_delivery_binding` call or `SDD_DELIVERY_BINDING_V1` writer in its shell files, although the historical Return candidate has one and the Return helper expects binding records. This is a source finding, not a proven live Return failure. Verify/restore binding publication and correlation before complete M1 acceptance; preserve existing receipts and IDs.

## M1 Return binding restoration (source-only)

The new deterministic source overlay in tools/prepare_vnext_m1_return.py composes the accepted M1 status overlay with a Return v1 writer for newly SHA-verified regular deliveries. It pins the local expected SHA before transfer, requires remote parity and an exact legacy done row, rechecks the local record and digest before publication, and preserves the historical SDD_DELIVERY_BINDING_V1 schema and ID. Publication uses private staging and an atomic no-replace hard link; existing exact bindings are idempotent and conflicting or symlink bindings fail closed without rewriting them. The dispatcher logs binding failure independently from outbound success. No old rows are backfilled, and the fixture does not establish Android filesystem durability or a full Return round trip. CI runs the isolated fixture and deterministic overlay preparation from the exact published stable archive.

This is not the scan identity-index publisher, alias reuse fix, or Sortify v2 writer. Those remain open together with restart/requeue/rollback, consumer compatibility, exact candidate packaging and device acceptance. Stable and update metadata remain unchanged.

## M1 scan-side identity index publication (source-only)

The separate write-only scan helper in source/vnext-m1/cmd/scan-publish uses the existing Import, Lookup and Publish contracts. It validates complete proof sets before directory creation, rejects conflicting/ambiguous/alias candidates rather than rewriting the index, preserves exact idempotent evidence, and requires a real non-group/world-writable state parent and a private index directory. It does not expose a new command through the public CLI and never contacts a target itself.

The deterministic tools/prepare_vnext_m1_scan_index.py overlay composes the accepted Return overlay. Only the normal completion branch after at least one newly recorded delivery with the pinned SHA can request publication. The scan caller checks ownership of the existing scan lock, exact local legacy record and SHA, all target-specific done/quarantine states, and a fresh SHA for the actual remote name on every routed target. It rechecks local and state evidence plus scan ownership before invoking the writer. Existing legacy completion and markers are not rewritten; publication failure logs independently and does not change legacy delivery state. Synthetic fixtures cover partial/mismatched/quarantined delivery, changed source, duplicate targets, lock loss, exact idempotence, SHA/target/alias conflicts and symlink refusal.

This increment does not yet change the legacy alias decision or Sortify marker, repair interrupted publication from existing completion records, or bind the helper binary into a module candidate. The existing cooperative scan lock and trusted parent directory are preconditions; this is not a new cross-process lock design or live Android filesystem acceptance. Remaining integration and full device gates still apply.

## M1 exact-target alias reuse (source-only)

The tools/prepare_vnext_m1_alias.py overlay composes the merged scan-index overlay. The queue and processing callsites use the same subshell guard. The guard checks the current artifact digest/legacy record, current target route and scan-lock owner; uses the existing read-only status helper to select a validated identity candidate; and allows alias reuse only on PASS_ALIAS_REUSED with fresh per-target SHA, exact selected remote name and legacy record, plus local identity and lock rechecks. It no longer trusts legacy digest markers as a successful reuse decision. Historical alias markers or completion without sufficient proof block ambiguous alias delivery rather than silently upgrading it. Intentional dash/date/build suffixes remain literal; only parenthesized positive download suffixes are canonicalized.

No alias done/completion/Return binding is fabricated for the requested filename; existing state remains intact. Notification and a log report successful reuse. If the alias guard is disabled, an indexed alias is held instead of falling through to a conflicting transfer; conflict/corruption also holds the candidate without creating permanent quarantine state. Historical canonical-collision quarantine is respected for each target in the regular transfer loop. Synthetic fixtures cover unindexed aliases, untrusted markers/completion, exact normalized targets, both alias directions, remote/local drift, missing remote, quarantine, lock loss, disabled reuse, corrupt index, and literal suffixes.

The new gate hashes and plans each eligible queue/processing candidate; scan performance and bounded retry behavior require candidate acceptance. Sortify still consumes the legacy marker contract; v2 publication, alias-aware consumer behavior, legacy migration/restart/rollback and device acceptance remain mandatory. No stable package, runtime or update metadata change.

## M1 prerequisite: follow-up scheduler generation safety (source-only)

Repeated Verify failures at main a0204ce and alias PR #92 observed two reservations during the unchanged 220-request test despite all M1 fixtures passing. The original request-only failure remains unexplained: the old exact coordinator passed the same test on Cloud1 and the request-only fixture does not invoke reconcile. Separately, #54 demonstrated a stale-reaper race in the original coordinator.

The corrected coordinator in source/vnext-issue69/tools/sdd-followup-coalesce.sh uses a persistent kernel flock gate, acquired nonblocking before any recovery or reservation and inherited by the worker through FD 9 for its entire lifetime. The legacy slot remains diagnostic and migration evidence. The gate inode is never unlinked; recovery, retirement and reservation share the same exclusion boundary, an unbound worker is refused, unavailable flock preserves pending state, and the gate descriptor is closed in service/sleep children. Worker start/exit and reason are logged to distinguish future request-only failures without logging each coalesced request. The original contention assertion is unchanged; added deterministic stale-reaper interleaving, unbound worker and missing-capability fixtures.

The historical v4.14.2 CI-only candidate builder consumes this corrected source, not a replacement public v4.14.2 release. tools/prepare_vnext_m1_scheduler.py composes the alias source overlay and substitutes the corrected coordinator only after exact v4.14.7 archive and coordinator SHA verification. The released archives, stable update metadata, and installed runtime are unchanged. Linux fixture evidence is not an Android acceptance: prove actual Toybox flock/FD inheritance and filesystem semantics, quiesce all old non-flock workers before candidate activation, preserve legacy state and existing rollback, and verify recovery/requeue/latency on the device. Never mix old and new scheduler writers. This prerequisite does not promote M2 or close #54.

## M1 Sortify marker v2 source integration

The source overlay tools/prepare_vnext_m1_sortify.py composes the exact stable scheduler overlay. The portable marker contract is embedded byte-identically in the paired Sortify candidate; CI verifies independent canonical marker vectors. The previous digest-only marker name allowed identical bytes for another target to pass the old Sortify reader. The v2 key is SHA-256 of four LF-terminated lines: SDD_SORTIFY_RELEASE_V2, requested basename, strict lowercase SHA-256 and the sorted unique explicit target-prefix CSV. The wire record has exact canonical fields, actual verified remote name, PASS_EXACT or PASS_ALIAS_REUSED, complete targets and policy=v4115. No cksum fallback, shell evaluation, fabricated done/Return rows or write to the legacy digest namespace. Unknown/non-explicit routes hold instead of inventing target evidence. The scan-owner writer checks local identity and current route before and after fresh status evidence; publication requires a private activated v2 directory, same-directory staging, 0600 ownership, no-replace hard link, exact canonical readback. Existing exact committed grants are idempotent and do not claim new live remote verification; corrupt or conflicting grants are not overwritten. Completed/restart queue paths retry missing grants without re-delivery; alias handling reuses its already-fresh status result. Linux fixtures use the real Go helper and actual queue/alias callsites, with synthetic remote files; no host command execution on a target.

Activation/rollback boundary: no mixed old/new writer/reader activation. Quiesce both consumers and old producers; retain a verified backup of legacy markers, index, done/complete/quarantine and Return data. Install the matched candidate reader and writer, verify ownership and capability, then activate the separate sortify-release-v2 directory (0700, same owner) while both are stopped. Keep the legacy directory and archive any active digest-only grants out of old-consumer reach before enabling the pair. New reader supports exact-name/target legacy evidence only before v2 activation; thereafter missing or invalid v2 evidence never falls back to legacy. The configured marker_or_age policy is a distinct existing opt-in and is not changed. Rollback must quiesce both sides and preserve v2 evidence; do not remove the activation boundary or expose old grants merely to make legacy sorting resume. An old consumer cannot read v2 markers and must not run against active old grants during the transition. A coordinated migration/rollback rehearsal and real Android Toybox/flock/stat/ln, performance, Return, and device acceptance are still required. No package, stable metadata, release or live runtime change. Atomic visibility is tested; power-loss durability is not claimed.


## Security boundaries

- no host autoexecution;
- no arbitrary remote command endpoint;
- no incoming SSH requirement on Android;
- no returned data in the outbound scan directory;
- no Return acceptance without delivery correlation, source-target validation and SHA-256 parity;
- no recursive/list-all remote outbox pull;
- bounded polling, counts and sizes;
- no secret result content in normal status/WebUI output;
- no private target/path/key material in the public repository.

## Current machine status

```text
stable_target=4.14.7
stable_versionCode=4140700
accepted_runtime=4.14.7-core072-profile-compat-v1
return_channel_v1_contract=defined
return_channel_v1_implementation=accepted
return_channel_v1_stable_promotion=published
webui_core=0.7.2
webui_core_commit=438377217984c575d9caaa0ce401e990ca5cc343
named_delivery_scan_fairness=accepted
followup_coalescing=shipped_since_v4.14.2
vnext_m1=partial_open
vnext_m2=partial_open
vnext_m3=partial_open
fresh_device_execution=no
host_autoexecution_added=no
arbitrary_remote_command_added=no
```

### Android M1 scheduler descriptor portability

The M1 preinstallation gate on Pixel 10 Pro XL (2026-12-07) exposed Android mksh's close-on-exec behavior: Toybox flock on a shell-private FD 9 returned Bad file descriptor, while explicit 9>&9 forwarding worked. The coordinator explicitly forwards FD 9 both to flock and to the reserved worker, while retaining the existing close in scan/sleep descendants. The real Android system-shell fixture with 32 concurrent requests observed exactly one reservation, one synthetic scan, and rejected an unbound worker. No live module install or marker migration occurred. Linux and CI acceptance remain separate from the complete paired device acceptance.
