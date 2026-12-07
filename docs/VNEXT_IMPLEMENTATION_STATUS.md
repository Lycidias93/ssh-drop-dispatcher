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
