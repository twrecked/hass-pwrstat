# Release Notes — v0.3.0-beta.3

`v0.3.0-beta.3` is a prerelease that fixes load availability and energy accounting. Neither the Raspberry Pi nor the Docker API needs an upgrade.

## Highlights since `v0.2.1`

* A native Energy sensor accumulates kWh from reported watts and restores its last value after a Home Assistant restart. Use it in the Energy Dashboard instead of an integration helper if you want to switch; it does not import the helper's history. Cumulative kWh totals are preserved even if Home Assistant restarts while telemetry or energy is unavailable.
* Telemetry gap protection: energy accumulation pauses across missing or invalid watt readings and resumes cleanly without integrating unmeasured power over gaps or extended downtime.
* The Load Percent sensor reports UPS utilization separately from Load (W). When a UPS reports load percentage without watts (e.g. `(23 %)`), `Load Percent` remains active while `Load (W)` and `Energy (kWh)` report unavailable. Real `0 Watt` readings remain fully valid.
* Numeric telemetry supports Home Assistant statistics. Setup validates the API connection, and you can change the polling interval or API URL from the integration's options.
* The Docker PowerPanel API wrapper now includes a health check. Raspberry Pi OS users can instead run the standalone, read-only API backed by the packaged NUT `usbhid-ups` driver, without Docker or PowerPanel. You do not need to switch backends to upgrade the Home Assistant integration.

## Upgrading

1. Back up Home Assistant before upgrading.
2. In HACS, enable prereleases and select `0.3.0-beta.3` for **CyberPower pwrstat**. For a manual install, check out `v0.3.0-beta.3` and run `./scripts/install go /path/to/homeassistant/config`.
3. Restart Home Assistant. Entity IDs are unchanged from `0.3.0-beta.2`. A saved numeric Energy state migrates to the new format; a previously saved `unavailable` state alone contains no total to recover.

**From `0.2.1` or `0.3.0-alpha.1`:** The **Power** binary sensor became **Utility Power** and has a different unique ID. The default entity ID changes from `binary_sensor.<ups_id>_power` to `binary_sensor.<ups_id>_utility_power`. Look up the actual entity ID on the UPS device page and update dashboards, automations, and templates that reference the old entity.

**To roll back:** In HACS, use **Redownload** to select your previous version, or reinstall that tag manually. Restart Home Assistant and recheck any entity references you changed after upgrading.
