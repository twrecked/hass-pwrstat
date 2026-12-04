# Release Notes — v0.3.0-beta.2

Version `0.3.0-beta.2` introduces a lightweight, standalone USB daemon setup for Raspberry Pi OS systems (`extras/pwrstat/pi/`), handles percentage-only UPS load reports without synthesizing unmeasured power, and synchronizes versioning across the integration.

---

## What's Changed

### 1. Standalone Raspberry Pi USB Daemon (`extras/pwrstat/pi/`)
* **No Docker or PowerPanel Required**: Provides a dedicated, low-resource daemon setup designed specifically for Raspberry Pi OS where CyberPower's proprietary `pwrstat` binary is not supported or Docker is undesired.
* **Direct Driver Integration**: Directly runs the standard packaged `usbhid-ups` driver from Debian/Raspbian repositories—bypassing the complexity and memory overhead of `upsd` and `upsmon`.
* **Clean Security Boundaries**:
  * An isolated telemetry collector (`pwrstat-telemetry.service`) polls the local driver socket and writes an atomic snapshot to `/run` in RAM (avoiding SD card wear).
  * A separate sandboxed Waitress HTTP service (`pwrstat-api.service`) serves the read-only `/pwrstat` and `/health` endpoints.
  * The HTTP process runs as an unprivileged dynamic user with no write permissions to the driver socket, eliminating remote shutdown or outlet-switching vulnerabilities.
* **Staleness Protection**: Returns `HTTP 503 Service Unavailable` automatically if the USB driver stops responding or data becomes stale (>12 seconds).
* **Network Access Controls**: Supports subnet and IP restrictions (e.g. limiting access to Home Assistant via `/etc/default/pwrstat-pi`).

### 2. Standby UPS & Percentage-Only Load Handling
* Added explicit handling and documentation for consumer standby UPS units (such as CyberPower ST Series / ST625) that report `ups.load` as a percentage but do not measure live real power (Watts).
* For percentage-only units, the integration populates the `Load Percent` sensor while leaving `Load` (Watts) and cumulative `Energy` (kWh) unpopulated, ensuring Home Assistant Energy Dashboard data remains truthful rather than based on synthetic Watt estimates.

### 3. Existing Docker / x86 PowerPanel Deployments Unchanged
* The existing Docker wrapper in `extras/pwrstat/` for systems running CyberPower PowerPanel for Linux remains fully supported and unchanged. Users with existing setups do not need to alter their configuration.

### 4. CI / Validation Workflows
* Added GitHub Actions workflows for continuous integration validation:
  * **HACS Validation** (`.github/workflows/hacs.yaml`): Validates custom integration repository standards via `hacs/action` with `brands` ignored.
  * **Hassfest Validation** (`.github/workflows/hassfest.yaml`): Validates manifest, translation strings, and component structure via official `home-assistant/actions/hassfest`.

### 5. Version Synchronization
* Synchronized integration version strings across `custom_components/pwrstat/manifest.json`, `custom_components/pwrstat/__init__.py`, and `README.md` documentation badges to `0.3.0-beta.2`.

---

## Upgrade Instructions

### HACS
1. Open **HACS** > **Integrations** > **pwrstat (Cyberpower) Support**.
2. Select **Redownload** (or update if prompted) and choose version `0.3.0-beta.2`.
3. Restart Home Assistant.

### Manual / Script
Run `./scripts/install go /path/to/homeassistant/config` and restart Home Assistant.

### Deploying the Raspberry Pi Daemon
If you are deploying on a Raspberry Pi connected directly via USB to your UPS:
1. Follow the setup guide in [`extras/pwrstat/pi/README.md`](../extras/pwrstat/pi/README.md).
2. Configure your Home Assistant integration entry URL to `http://<pi-ip>:5002/pwrstat`.
