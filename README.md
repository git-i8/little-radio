# Little Radio — single Home Assistant app

Little Radio is an internet radio for Home Assistant OS, with a native media player, station and speaker selectors, artist/title metadata where available, play/pause/stop and volume. MPV streams directly to Home Assistant's PulseAudio outputs. No VLC, Marketplace integration, MQTT or Music Assistant to install separately.

## Install

1. Open Home Assistant **Settings → Apps → Install app → ⋮ → Repositories**.
2. Add `https://github.com/git-i8/little-radio` (no branch suffix).
3. Find and install **Little Radio**. The app is built locally for amd64 or aarch64.
4. Start it with default Configuration. Leave the API key blank; the app creates a private key automatically and installs its bundled integration in Home Assistant's configuration directory.
5. Restart **Home Assistant Core** once to load the new integration (Settings → System → Restart Home Assistant). Do not merely restart the app.
6. Go to **Settings → Devices & services → Discovered**, select **Little Radio**, then **Configure** and confirm. This creates the **Little Radio** device and its media player, switches and selectors. If the discovery card is missing, check the app log for discovery registration or open **Add Integration → Little Radio**. For manual setup, use the app's internal hostname (`1858277d-little-radio-audio` for this repository) and the private key from its Configuration.

Enable **Show in sidebar** on the Little Radio app page for playback controls and station and speaker dropdowns. Add the native media player to your dashboard, or paste [dashboard-card.yaml](dashboard-card.yaml) into a Manual dashboard card for station, speaker, track and playback controls together. If Home Assistant chose different entity IDs, update the YAML.

## Radio controls

- `media_player.little_radio` — media player with station/source, track title/artist, volume, play/pause/stop.
- `switch.little_radio_power` — power switch.
- `select.little_radio_station` — station selector.
- `select.little_radio_audio_output` — audio output selector.
- Optional **Station …** switches — enable **Expose station switches for guest access** in app Configuration to use one switch per preset.

### Guest access through HAPass

HAPass documents support for media-player play/pause/stop/volume and ordinary switch on/off, but not select dropdowns or media-player source selection. When preset switches are enabled, each station gets a regular switch such as **Little Radio Station triple j (NSW)**. Switching to dropdown-only mode can leave previously registered switches visible as unavailable. Switching on starts that preset; switching it off stops only that preset if it is active. Selecting another preset sets the previous switch off. Presets are discovered automatically as the app's station list changes. A deleted or renamed station's old entity becomes unavailable; remove stale entries from HAPass as needed.

In HAPass, add the Little Radio media player and whichever individual station switches guests are allowed to use to the guest link. Keep the Audio output selector private. Use HAPass's ordinary scoped guest token; guests never need Little Radio's local API key. This is designed against the documented HAPass controls, not yet tested with a live HAPass installation. See https://github.com/Rohithkadaveru/ha-pass#supported-entity-types.

Open **Bluetooth speakers** in the Little Radio sidebar. Choose a paired speaker and click **Reconnect speaker**. For a new speaker, put it in pairing mode, click **Scan for speakers**, then select it and click **Pair and connect**. Little Radio selects it when Home Assistant exposes the audio output. If playback stopped when the speaker disconnected, press **Play** to resume.

Press the connected speaker's play/pause button to control Little Radio when that speaker is the radio's audio output. The UE Boom's Pause command toggles playback.

Bluetooth controls use a local Bluetooth adapter on the Home Assistant host and require Home Assistant's audio service to expose the speaker as an output. Speakers that prompt for a PIN or passkey can be paired from the Home Assistant host first. Little Radio's volume is independent of system volume, and other audio may mix on the same output.

Use the app's Configuration tab to change direct radio stream URLs and preset names. Save and restart after modifying them. Little Radio uses track tags from the stream or ABC’s published listings for supported ABC streams. It shows the station name when track data is unavailable. If a stream drops, Little Radio retries automatically with increasing delays and keeps the station, speaker, volume and mute settings. Pause and Stop cancel reconnection.

## Integration file management and permissions

To avoid a separate Marketplace install, the app requests read/write access to Home Assistant's configuration directory. Its installer only creates its own `custom_components/little_radio` directory (and `custom_components` if needed). It validates the bundled manifest and tracks file hashes to update only its own unmodified files. It refuses to overwrite unmanaged, modified or newer integration files and rejects symbolic links. It does not alter `configuration.yaml`, secrets, other integrations, or registry files, does not automatically restart Core, and does not open a host port.

The app's `install_integration` setting defaults to true. Turn it off if you want to maintain the integration manually. The read/write configuration mount remains declared even when this setting is off; install only if you trust the app. The generated API key stays in the local Home Assistant app configuration and is transmitted through authenticated Supervisor discovery. It is not part of the public repository or logs.

## Updating and migrating

Install updates through the Apps store. When an update changes the bundled integration, restart Home Assistant Core after the updated app starts. Existing entities should retain their IDs when the same config entry is reused. If only the app is updated, a Core restart may not be necessary; check the app log.

If you installed the previous separate-branch/local audio app, stop it before starting this one. If the old integration was manually installed or managed through Marketplace/HACS, this app will **not** overwrite it. Remove the old integration's files using its original installer (back up Home Assistant first, and do not delete its configured device if you intend to retain entity IDs), then start this app and restart Core. Use the existing Little Radio integration's Reconfigure menu to point it at the new app hostname/key if needed. If your installation has the older VLC-based v1 config entry, remove that entry and add the new integration.

## Uninstall

Remove the Little Radio integration entry from Devices & services, then uninstall the app. App uninstall does not automatically remove integration files in Home Assistant's configuration directory. If desired, delete only `custom_components/little_radio` after uninstall and restart Core.

## Development status

Experimental v3.4.0. Local automated tests exercise the API client, simulated audio engine, authentication/discovery payload and scoped installer. Bluetooth pairing, audio output and media buttons require verification on a live Home Assistant OS host.
