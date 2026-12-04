# Raspberry Pi USB support

This service provides the same read-only `GET /pwrstat` endpoint without Docker
or CyberPower PowerPanel. It runs the packaged `usbhid-ups` driver directly;
neither `upsd` nor `upsmon` is needed. The collector reads the local driver
socket and publishes snapshots in `/run`. The HTTP service can read only the
snapshots, not the driver socket. There is no remote shutdown or outlet control.

## Install on Raspberry Pi OS Bookworm

The supplied driver unit targets one CyberPower HID UPS with USB ID `0764:0501`.
For different hardware, verify the driver and USB IDs before adapting it. Do not
run more than one driver or PowerPanel against the same UPS. On a fresh NUT
installation, leave `MODE=none` in `/etc/nut/nut.conf`.

From this directory on the Pi:

```sh
sudo apt install --no-install-recommends nut-server python3-waitress
sudo install -d -m 0755 /usr/local/lib/pwrstat-pi
sudo install -m 0644 pwrstat_pi.py /usr/local/lib/pwrstat-pi/
sudo install -m 0644 pwrstat-{driver,telemetry,api}.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pwrstat-api.service
curl -i http://127.0.0.1:5002/pwrstat
```

The default listener is loopback only. For Home Assistant access, create
`/etc/default/pwrstat-pi` and restrict access to the Home Assistant source IP
or a trusted IPv4 subnet. For example:

```ini
PWRSTAT_LISTEN=0.0.0.0:5002
PWRSTAT_ALLOW_ARGS="--allow 192.168.1.0/24"
```

Restart `pwrstat-api.service`, then set the integration's URL to
`http://<pi-address>:5002/pwrstat`. Do not forward this port to the internet.
`/pwrstat` and `/health` return HTTP 503 while telemetry is unavailable or stale.
Load percentage may be available without measured watts; in that case the
endpoint serves only the percentage and does not supply a value for energy
calculations.

```sh
journalctl -b -u pwrstat-driver -u pwrstat-telemetry -u pwrstat-api
sudo systemctl disable --now pwrstat-api.service
sudo systemctl stop pwrstat-telemetry.service pwrstat-driver.service
```
