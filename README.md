# Multiple Universe

[Android APK · Lobby 138](https://github.com/nekobyran/multiple-universe/releases/tag/v0.100.378-20270102-lobby-138) · [Previous APK · Lobby 137](https://github.com/nekobyran/multiple-universe/releases/tag/v0.100.378-20270101-lobby-137) · [Server](https://github.com/nekobyran/multiple-universe-server)

Lobby 138 starts at native resolution, requests FXAA and adjusts render scale using the rendered frame rate. The built-in server console uses Material navigation and supports light and dark themes. This is an ARM64 build using the same certificate as Lobby 134. It cannot be installed over an older build signed with the previous key. Keep your previous installation and back up your data. Older content packages use the previous certificate.

This repository publishes the Android client modifications and signed APKs. The `client` directory contains the Python scripts shipped in the APK and the Android file picker. The Java activities and Rust bridge for the embedded server are in `server/android`. The bridge depends on the matching server crate. This source tree does not include the original game package, extracted game assets or signing keys and cannot build a standalone APK by itself.

The client reads `astracraft-update.json` from the latest release and prompts only when a newer content revision is available. It verifies the package signature before installation. Restart the game when prompted to activate the update.
