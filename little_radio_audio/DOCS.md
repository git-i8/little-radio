# Little Radio 3.2

1. Install and start this app. Keep **Install bundled Home Assistant integration** enabled and leave the API key blank for automatic setup.
2. Restart Home Assistant Core once (Settings → System → Restart Home Assistant).
3. Open **Settings → Devices & services → Discovered**. Select **Configure** on Little Radio and confirm to create the device and its entities. If the discovery card is missing, check the app log for discovery registration. You can also use **Add Integration → Little Radio** with the app's internal hostname and the API key from Configuration.
4. Enable **Show in sidebar** on the Little Radio app page to open the radio controls from the sidebar, or add the media player and dropdowns to your dashboard.

## Dashboard

Paste into a Manual dashboard card; adjust entity IDs if different on your system.

```yaml
# Paste into Dashboard > Edit > Add card > Manual.
# If HA assigned different entity IDs, replace them below.
type: vertical-stack
cards:
  - type: tile
    entity: media_player.little_radio
    name: Radio
    icon: mdi:radio
    state_content: now_playing
    features_position: bottom
    features:
      - type: media-player-playback
        controls:
          - media_play_pause
          - media_stop
      - type: media-player-volume-slider
        show_mute_button: true
  - type: tile
    entity: select.little_radio_station
    name: Station
    icon: mdi:radio-tower
    hide_state: true
    features:
      - type: select-options
        style: dropdown
  - type: tile
    entity: select.little_radio_audio_output
    name: Audio output
    icon: mdi:speaker
    hide_state: true
    features:
      - type: select-options
        style: dropdown
```

## Stations and speakers

Set station presets in the app Configuration tab with unique names and direct HTTP(S) audio URLs. Save and restart the app. The media player shows track title and artist from the stream or, for supported ABC stations, from ABC’s track listings. The station name is shown when track data is unavailable. Dropped streams reconnect automatically while Play is active. Stop or Pause cancels a pending retry. Choose an available speaker from **Audio output**. Little Radio adjusts its own playback volume. Other apps can share the same output.

## Bluetooth speakers

Expand **Bluetooth speakers** in the Little Radio sidebar. Select a paired speaker and click **Reconnect speaker**. For a new speaker, put it in pairing mode and click **Scan for speakers**, then choose it and click **Pair and connect**. Little Radio selects the output once it appears in Home Assistant audio. If the radio stopped when the speaker disconnected, press **Play** after reconnecting.

With your Bluetooth speaker selected as the audio output, press its play/pause button to pause or resume Little Radio. The UE Boom's Pause command acts as a toggle, and a press starts the selected station when the radio is stopped.

The sidebar uses the Home Assistant host's local Bluetooth adapter through BlueZ over D-Bus. Pair speakers that require a PIN or passkey from the Home Assistant host first, then reconnect them in Little Radio.

## HAPass guest access

To use preset switches, enable **Expose station switches for guest access** in the app configuration and restart the app. Add the Little Radio media player (play/pause/stop/volume) and the individual **Little Radio Station …** switches to the guest access link. Switching a preset on starts it; switching it off stops it only if that station is active. HAPass does not document dropdown support, so the separate station switches provide a supported switch interface. The audio output selector can remain private; guests never see or need the local radio API key. Actual HAPass and HA OS operation still require live verification.

## Permissions and updates

The app has read/write access to Home Assistant configuration so it can install its own bundled integration into `custom_components/little_radio`. The installer checks file hashes, refuses to overwrite externally managed or modified files, and leaves other configuration files alone. Disable **Install bundled Home Assistant integration** if you maintain that integration yourself (the declared configuration mount remains). It never restarts Home Assistant automatically. Restart Core after bundled integration changes.

If an older Marketplace or manual Little Radio integration is detected, remove its files through the original installer after backing up, then restart this app and Core. Keep the existing config entry if migrating v2, and use Reconfigure if the audio app hostname/key changes. Stop the old audio app first.

To uninstall completely, remove the device integration entry, uninstall the app, and optionally delete the remaining `custom_components/little_radio` directory; restart Core afterward.

Experimental: automated tests pass, but this version requires testing on live Home Assistant OS.
