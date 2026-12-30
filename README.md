# Multiple Universe

[Android APK · r64](https://github.com/nekobyran/multiple-universe/releases/tag/v0.100.378-20261230-r64) · [Signed content update](https://github.com/nekobyran/multiple-universe/releases/latest) · [Server](https://github.com/nekobyran/multiple-universe-server)

This repository publishes the Android client modifications and signed APKs. The `client` directory contains the Python scripts shipped in the APK and the Android file picker. The Java activities and Rust bridge for the embedded server are in `server/android`. The bridge depends on the matching server crate. This source tree does not include the original game package, extracted game assets or signing keys and cannot build a standalone APK by itself.

The client reads `astracraft-update.json` from the latest release and prompts only when a newer content revision is available. It verifies the package signature before installation. Restart the game when prompted to activate the update.
