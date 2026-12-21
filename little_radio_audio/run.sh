#!/command/with-contenv bash
set -e
python3 -u /install_integration.py
exec python3 -u /radio_engine.py
