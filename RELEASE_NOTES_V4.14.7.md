# SSH Drop Dispatcher v4.14.7

## What changed since v4.14.2

- Reduced unnecessary watchdog writes and directory scans, especially with many unrelated files in the download directory.
- Improved the loading speed of failure, quarantine and delivery receipt inventories; restored missing filenames in quarantine entries.
- Updated the standalone WebUI to Core 0.7.2, with improved navigation and settings handling.
- Fixed target/profile preview and apply compatibility with the current WebUI, including import confirmation and rollback handling.
- Serialized overlapping WebUI settings and profile changes to prevent conflicting updates.

## Updating

Install the Magisk ZIP over your existing SSH Drop Dispatcher installation and reboot Android normally. Back up the current module and persistent configuration first.

Existing target configuration, delivery records and SSH settings are preserved. Previously quarantined transfers remain quarantined. The module displays the full version string `4.14.7-core072-profile-compat-v1` for this release.

## Compatibility

Existing filename routing, remote SHA-256 verification, CLI v3, Return Channel v1 and Sortify integration remain supported.
