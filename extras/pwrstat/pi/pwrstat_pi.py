"""Read a local NUT driver and serve a read-only pwrstat JSON snapshot."""

import argparse
import asyncio
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal, InvalidOperation
from http import HTTPStatus
from ipaddress import IPv4Network, ip_address
import json
import logging
from pathlib import Path
import re
from time import monotonic
from typing import Any

LOG = logging.getLogger(__name__)
SOCKET = Path("/run/pwrstat-driver/usbhid-ups-pwrstat")
CACHE = Path("/run/pwrstat-telemetry/status.json")
POLL_SECONDS = 3
MAX_AGE_SECONDS = 12
MAX_FRAME_LINES = 512
MAX_CACHE_BYTES = 8192
SETINFO = re.compile(r'SETINFO ([a-zA-Z0-9_.-]+) "(.*)"')


def number(raw: str | None, maximum: int) -> Decimal | None:
    """Accept only bounded, nonnegative readings."""
    if raw is None or len(raw) > 24:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    return value if value.is_finite() and 0 <= value <= maximum else None


def to_pwrstat(values: Mapping[str, str]) -> dict[str, str]:
    """Convert actual readings to the existing Home Assistant format."""
    flags = set(values.get("ups.status", "").split())
    charge = number(values.get("battery.charge"), 100)
    if charge is None or ("OL" in flags) == ("OB" in flags):
        raise ValueError("Missing battery charge or unambiguous power state")
    on_battery = "OB" in flags
    data = {
        "State": "Power Failure" if on_battery else "Normal",
        "Power Supply by": "Battery Power" if on_battery else "Utility Power",
        "Battery Capacity": f"{int(charge)} %",
    }
    for key, output in (
        ("input.voltage", "Utility Voltage"),
        ("output.voltage", "Output Voltage"),
        ("input.voltage.nominal", "Rating Voltage"),
    ):
        voltage = number(values.get(key), 10000)
        if voltage is not None and (key != "input.voltage.nominal" or voltage):
            data[output] = f"{voltage:.1f} V"

    runtime = number(values.get("battery.runtime"), 31_536_000)
    if runtime is not None:
        data["Remaining Runtime"] = f"{int(runtime) // 60} min."
    rating = number(values.get("ups.realpower.nominal"), 10_000_000)
    if rating is not None and rating > 0:
        data["Rating Power"] = f"{int(rating)} Watt"

    watts = number(values.get("ups.realpower"), 10_000_000)
    percent = number(values.get("ups.load"), 1000)
    load = f"{round(watts)} Watt" if watts is not None else ""
    if percent is not None:
        # The integration reads the parenthesized percent separately. Without
        # a leading number, the watt and energy sensors won't consume it.
        load += f"({round(percent)} %)"
    if load:
        data["Load"] = load

    for key, output in (
        ("ups.model", "Model Name"),
        ("ups.firmware", "Firmware Number"),
        ("ups.test.result", "Test Result"),
    ):
        if value := values.get(key):
            data[output] = value[:256]
    return data


async def read_dump(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> dict[str, str] | None:
    """Read one complete snapshot, respecting the driver's freshness flag."""
    async with asyncio.timeout(2):
        writer.write(b"PING\n")
        await writer.drain()
        # Discard asynchronous updates queued since the previous snapshot.
        for _ in range(MAX_FRAME_LINES):
            if await reader.readuntil() == b"PONG\n":
                break
        else:
            raise ValueError("Missing NUT PONG")
        writer.write(b"DUMPALL\n")
        await writer.drain()
        values: dict[str, str] = {}
        fresh = False
        for _ in range(MAX_FRAME_LINES):
            line = (await reader.readuntil()).decode("utf-8", errors="replace")
            line = line.rstrip("\n")
            if line == "DUMPDONE":
                return values if fresh else None
            if line in {"DATAOK", "DATASTALE"}:
                fresh = line == "DATAOK"
            elif match := SETINFO.fullmatch(line):
                values[match[1]] = match[2]
            elif line.startswith("DELINFO "):
                values.pop(line[8:], None)
    raise ValueError("Missing NUT DUMPDONE")


def publish(data: dict[str, str] | None) -> None:
    """Publish a complete snapshot atomically; /run is not on the SD card."""
    if data is None:
        CACHE.unlink(missing_ok=True)
        return
    temporary = CACHE.with_suffix(".tmp")
    temporary.write_text(json.dumps([monotonic(), data]), encoding="utf-8")
    temporary.replace(CACHE)


async def collect() -> None:
    """Keep one connection to the driver and publish snapshots periodically."""
    available = False
    while True:
        try:
            async with asyncio.timeout(2):
                reader, writer = await asyncio.open_unix_connection(
                    SOCKET, limit=4096
                )
            try:
                while True:
                    values = await read_dump(reader, writer)
                    try:
                        data = to_pwrstat(values) if values is not None else None
                    except ValueError:
                        data = None
                    await asyncio.to_thread(publish, data)
                    if available != (data is not None):
                        available = data is not None
                        LOG.info(
                            "UPS data %s", "available" if available else "stale"
                        )
                    await asyncio.sleep(POLL_SECONDS)
            finally:
                writer.close()
        except (
            OSError,
            ValueError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ) as err:
            if available:
                LOG.warning("Lost UPS driver connection: %s", err)
            available = False
            await asyncio.to_thread(publish, None)
            await asyncio.sleep(POLL_SECONDS)


def cached_status() -> dict[str, str] | None:
    """Return only a valid snapshot from the last few seconds."""
    try:
        with CACHE.open("rb") as stream:
            raw = stream.read(MAX_CACHE_BYTES + 1)
        if len(raw) <= MAX_CACHE_BYTES:
            stamp, data = json.loads(raw)
            if (
                isinstance(stamp, (int, float))
                and 0 <= monotonic() - stamp <= MAX_AGE_SECONDS
                and isinstance(data, dict)
                and {"State", "Battery Capacity"} <= data.keys()
                and all(isinstance(value, str) for value in data.values())
            ):
                return data
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return None


def application(
    allowed: tuple[IPv4Network, ...],
) -> Callable[[Mapping[str, Any], Callable[..., Any]], Iterable[bytes]]:
    """Create a WSGI app with no access to the driver's command socket."""

    def handle(
        request: Mapping[str, Any], start_response: Callable[..., Any]
    ) -> Iterable[bytes]:
        peer = ip_address(request["REMOTE_ADDR"])
        headers = [
            ("Content-Type", "application/json"),
            ("Cache-Control", "no-store"),
        ]
        if not any(peer in subnet for subnet in allowed):
            status, data = HTTPStatus.FORBIDDEN, {"error": "Forbidden"}
        elif request["PATH_INFO"] not in {"/pwrstat", "/health", "/"}:
            status, data = HTTPStatus.NOT_FOUND, {"error": "Not found"}
        elif request["REQUEST_METHOD"] != "GET":
            status, data = HTTPStatus.METHOD_NOT_ALLOWED, {"error": "GET only"}
            headers.append(("Allow", "GET"))
        elif (snapshot := cached_status()) is None:
            status = HTTPStatus.SERVICE_UNAVAILABLE
            data = {"error": "UPS data unavailable"}
        else:
            status = HTTPStatus.OK
            data = (
                snapshot if request["PATH_INFO"] == "/pwrstat" else {"status": "ok"}
            )
        start_response(f"{status.value} {status.phrase}", headers)
        return [json.dumps(data).encode("utf-8")]

    return handle


def main() -> None:
    """Run the telemetry collector or the independently sandboxed HTTP app."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("collect")
    http = commands.add_parser("serve")
    http.add_argument("--listen", default="127.0.0.1:5002")
    http.add_argument("--allow", action="append", type=IPv4Network)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.command == "collect":
        asyncio.run(collect())
        return

    from waitress import serve

    allowed = (IPv4Network("127.0.0.0/8"), *(args.allow or ()))
    serve(
        application(allowed),
        listen=args.listen,
        threads=2,
        connection_limit=32,
        channel_timeout=5,
        cleanup_interval=5,
        max_request_header_size=8192,
        max_request_body_size=1024,
    )


if __name__ == "__main__":
    main()
