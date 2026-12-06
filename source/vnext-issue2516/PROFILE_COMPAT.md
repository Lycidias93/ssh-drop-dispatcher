# V4.14.7 Core 0.7.2 profile adapter compatibility

Refs Lycidias93/heimnetz-geraete#2516. The V4.14.6 device audit confirmed collection preview HTTP 502: the pinned Core 0.7.2 intentionally serializes canonical name/records only, while the older SDD helper required mode.

The helper derives the operation from the allowlisted targets-preview or targets-apply command. If a legacy mode is supplied it must exactly match the operation; explicit null, empty, wrong, opposite and non-string modes fail closed. Existing strict JSON, path, schema, record validation, Core preview digest/confirmation, mutation lock, backup, lint and rollback remain in force. This is consumer-specific compatibility, not a shared Core change.

Exact baseline ZIP SHA256 062d7a1f85c9e136a993403287dd90257f7291540ba5db51e99b4156d677eb37. Core pin unchanged 438377217984c575d9caaa0ce401e990ca5cc343. Candidate version 4.14.7-core072-profile-compat-v1, code4140700, SHA256 e88deb94d97267be162c6d7c34ec54238bd4371a5cb549ba7705bc886abb9774, 6531665 bytes; two independent builds byte-identical with Go1.27.4. Exactly two changed archive entries: module.prop and bin/sdd-webui-v03-helper-arm64. 44 entries, 43 installed payloads. Stage controller binds exact baseline and candidate, preserves config and rollback; never reboots automatically.

Go tests pass. Android exact candidate private mount namespace fixture: actual HTTP preview non-mutating diff, apply with real lint/backup/readback, incorrect confirmation, foreign Origin, changed payload digest, held lock, consumed token replay rejected, injected lint failure restores exact previous bytes/modes, independent confirmed restore to initial target bytes/modes, request cleanup. Production config/targets/mounts/module unchanged. Fixture marker SDD_V4147_PROFILE_PREINSTALL_DEVICE_PASS, verifier SHA256 b6a980fa7ee3e57e7d3b1d7b2754de13acb80c3e3a6a9672e9e02e4e901c2bd4.

Not installed, not publicly released. Previous V4.14.6 browser acceptance does not waive the fresh installed-candidate WebUI release audit after explicit installation approval and owner reboot.
