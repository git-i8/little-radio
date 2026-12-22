FROM ghcr.io/home-assistant/base:3.23
RUN apk add --no-cache python3 mpv pulseaudio-utils ca-certificates py3-dbus-next
COPY radio_engine.py /radio_engine.py
COPY bluetooth_audio.py /bluetooth_audio.py
COPY bluetooth_player.py /bluetooth_player.py
COPY panel /panel
COPY setup_key.py /setup_key.py
COPY install_integration.py /install_integration.py
COPY bundled_integration/little_radio /bundled_integration/little_radio
COPY run.sh /run.sh
RUN chmod 0755 /run.sh
CMD ["/run.sh"]
