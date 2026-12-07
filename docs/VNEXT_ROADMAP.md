# SSH Drop Dispatcher vNext Roadmap

Status: reconciled 2026-12-07 against the public `v4.14.7` stable archive. Issues #53–#55 are the actionable work queue; this roadmap is the scope/dependency frontdoor.

## Stable baseline

- stable: `4.14.7` / `4140700`;
- CLI: v3;
- WebUI Core: 0.7.2 (accepted consumer pin `438377217984c575d9caaa0ce401e990ca5cc343`);
- persistent runtime SoT: `/data/adb/ssh-drop-dispatcher`;
- Sortify marker policy: `v4115`;
- Android remains the dispatcher control plane;
- no automatic target payload execution;
- no arbitrary remote-command/RPC surface.

## Completed in v4.14.0

Return Channel v1 is no longer an active roadmap milestone. It is part of the stable product and includes:

- target-specific delivery-to-SHA binding after verified outbound delivery;
- explicit Return request/state contracts;
- opt-in per-target Return capability sidecars;
- exact-path, pull-based SSH/SCP collection initiated by Android;
- dedicated inbound storage separated from the outbound scan directory;
- origin/path/bounds/SHA/replay validation and atomic local adoption;
- CLI v3 `sdd return ...` operations;
- WebUI Returns inventory and bounded typed operations;
- bounded named-file dispatch for `sdd dispatch-file`;
- single-flight/coalesced event follow-up scans (design intent; **not actually present in the installed v4.14.1 follow-up scheduler**; see issue #69).

The historic v4.14.0/4.14.1 scheduler could spawn recursively when scans held a lock. Issue #69 / PR #70 corrected the regression in public v4.14.2; the exact public v4.14.7 ZIP contains the coalescing helper and its service binding. This is completion of that specific fix, not full M2 acceptance (#54).

Stable v4.13.0 already includes dispatcher-owned remote SHA verification and CLI v3 workflow/receipt primitives. v4.14.7 retains those capabilities, improves scan/watchdog and inventory performance, and adopts Core 0.7.2. The public [changelog](../CHANGELOG.md) records the release delta.

The frozen design contract remains at [`RETURN_CHANNEL_V1.md`](RETURN_CHANNEL_V1.md); the stable user guide is [`RETURN_CHANNEL_V1_STABLE.md`](RETURN_CHANNEL_V1_STABLE.md).

## Stable invariants to preserve

Future work must preserve:

- explicit `target-*__*` / `targets-*__*` routing;
- dispatcher-owned remote verification and mandatory SHA-256 parity;
- fail-closed target shell policy;
- duplicate/browser-alias suppression;
- CLI v3 receipts, trace, preflight and incident context;
- secret-safe machine/WebUI output;
- no returned data in the outbound scan directory;
- no Return acceptance without a known delivery correlation and SHA identity;
- no incoming SSH requirement on Android;
- no hidden automatic requeue or target execution;
- no private target, path, key or token data in public packages.

## Remaining milestones (ordered)

| Work item | Current disposition | Dependency |
|---|---|---|
| [#53 — M1 identity/integrity](https://github.com/Lycidias93/ssh-drop-dispatcher/issues/53) | Partial: helper and remote SHA shipped; active v2 identity, alias-aware terminal status, marker contract, independent free-space policy and complete acceptance remain. | Next |
| [#54 — M2 retry/health](https://github.com/Lycidias93/ssh-drop-dispatcher/issues/54) | Partial: coalescing and existing queue diagnostics shipped; retry store, queue health and maintenance remain. | M1 acceptance |
| [#55 — M3 workflow/targets](https://github.com/Lycidias93/ssh-drop-dispatcher/issues/55) | Partial: CLI v3, named-file dispatch, delivery receipts and Return v1 shipped; caller/identity UX, documentation reconciliation and target-specific follow-up remain. | M1 + M2 acceptance |

See [implementation status](VNEXT_IMPLEMENTATION_STATUS.md) for the exact archive evidence. The existing issues retain the original requirements and updated acceptance criteria; no milestone is closed from partial implementation alone.

## Candidate future work

These are separate proposals and are not implied by the current stable release:

1. **Retry/backoff policy** — a bounded, inspectable retry design without silently changing the current no-auto-requeue default.
2. **Additional target platforms** — onboarding and compatibility work must remain target-specific rather than weakening the core shell/verification contract.
3. **Return lifecycle UX** — optional retention/cleanup tooling may be considered, but automatic remote outbox deletion remains out of scope until explicitly designed.
4. **Broader device compatibility evidence** — expand the Android/root-device support matrix without weakening the reference-device acceptance gates.
5. **WebUI/CLI observability** — continue improving inventories and troubleshooting while preserving redaction and typed operations.

## Explicitly out of scope without a separate design

- automatic target payload execution;
- arbitrary remote commands;
- worker lifecycle management;
- generic remote file browsing;
- RPC/task-protocol transport;
- automatic remote Return outbox deletion;
- unrelated network/DNS/HA/routing changes.

## Release discipline

A future stable release must be based on accepted runtime evidence, use a reproducible package build, keep public changelogs user-facing, preserve existing configuration on normal update and publish stable update metadata only with an available release asset.
