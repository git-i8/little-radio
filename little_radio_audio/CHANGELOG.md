# 3.4.0
- Use the selected Bluetooth speaker's media button to pause or resume Little Radio.

# 3.3.0
- Reconnect paired Bluetooth speakers and scan for, pair, and connect new speakers from the Little Radio sidebar.
- Select a connected speaker when its audio output becomes available in Home Assistant.

# 3.2.0
- Add an optional Little Radio sidebar panel with station and speaker dropdowns.
- Use the native Station select for the dashboard and make individual preset switches opt-in.
- Use ABC's published track listings when the built-in ABC streams lack song metadata.
- Buffer live audio and retry dropped streams with increasing delays while playback is active. Pause and Stop cancel retries.

# 3.1.1
- Use the Supervisor socket when provided and retain support for token-based Supervisor connections.
- Retry Little Radio discovery after a temporary Supervisor failure.

# 3.1.0
- Add one native Home Assistant switch per station for HAPass and other guest dashboards.
- Start a selected preset atomically; stop a preset only when it is active.
- Keep preset entities synchronized with the station list.
- Preserve authenticated local API and the one-repository installation.

# 3.0.0
- Install everything from one app repository and its default branch.
- Bundle the native Home Assistant integration in the audio app and install it on first start.
- Add guarded, hash-checked integration updates, protect existing configurations, and require a manual Core restart instead of restarting automatically.
- Retain automatic API key setup, native media player, station and speaker selection, metadata and direct audio playback.

# 2.2.0
- Support app store installation from a Git repository.
- Advertise the app and secure key to Home Assistant over authenticated Supervisor discovery.
- Default to system audio output, with dynamic speaker selection.

# 2.1.0
- Automatically provision the API key into app Configuration on first start; keep existing keys.
- Discover connected PulseAudio sinks with display names, select output from Home Assistant, remember selection.
- Read live ICY and other stream metadata; expose now-playing artist and title.
- Add pause/resume and preserve pause when changing station or output.

# 2.0.0
- Standalone MPV audio engine with preset-only API and native HA device.
