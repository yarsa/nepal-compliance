#!/usr/bin/env python3
"""Pull punches from attendance devices on the office network and send them to a Nepal Compliance site."""

import argparse
import configparser
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

API = "/api/method/nepal_compliance.biometric_attendance."
BATCH_SIZE = 500
DEVICE_TIMEOUT = 10
CLOCK_TOLERANCE = timedelta(minutes=10)
IN_STATES, OUT_STATES = {0, 3, 4}, {1, 2, 5}
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"

log = logging.getLogger("biometric_sync")


def load_config(path):
    config = configparser.ConfigParser(interpolation=None)
    if not config.read(path):
        sys.exit(f"Config file not found: {path}")
    if not config.has_section("site"):
        sys.exit(f"No [site] section in {path}")
    return dict(config["site"])


def load_state(path):
    try:
        with open(path) as f:  # nosemgrep
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(path, state):
    tmp = f"{path}.tmp"
    with open(tmp, "w") as f:  # nosemgrep
        json.dump(state, f, indent=1)
    os.replace(tmp, path)


def read_device(device):
    from zk import ZK

    conn = ZK(
        device["ip"],
        port=int(device.get("port") or 4370),
        timeout=DEVICE_TIMEOUT,
        password=int(device.get("comm_key") or 0),
        ommit_ping=True,
    ).connect()
    try:
        try:
            serial_number = conn.get_serialnumber()
        except Exception:
            serial_number = None
        return serial_number, conn.get_attendance() or []
    finally:
        conn.disconnect()


def log_type_of(record, punch_direction):
    if punch_direction in ("IN", "OUT"):
        return punch_direction
    if punch_direction == "Auto":
        return "IN" if record.punch in IN_STATES else "OUT" if record.punch in OUT_STATES else None
    return None


def parse_start(value):
    value = (value or "2000-01-01").strip()
    return datetime.strptime(value, TIME_FORMAT if " " in value else DATE_FORMAT)


def to_punches(records, since, punch_direction=None):
    punches = []
    for record in records:
        # the boundary second is sent again in case a punch landed after the last read; the site ignores repeats
        if record.timestamp < since:
            continue
        punches.append(
            {
                "user_id": str(record.user_id),
                "timestamp": record.timestamp.strftime(TIME_FORMAT),
                "log_type": log_type_of(record, punch_direction),
            }
        )
    return sorted(punches, key=lambda p: p["timestamp"])


def call(site, method, payload=None):
    request = urllib.request.Request(
        site["url"].rstrip("/") + API + method,
        data=json.dumps(payload).encode() if payload is not None else None,
        method="POST" if payload is not None else "GET",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"token {site['api_key']}:{site['api_secret']}",
        },
    )
    with urllib.request.urlopen(request, timeout=int(site.get("timeout", 60))) as response:
        return json.load(response).get("message")


def get_devices(site):
    return call(site, "get_sync_tool_devices")


def send(site, device_id, punches, serial_number=None, complete=True, read_age=0):
    return call(
        site,
        "receive_punches",
        {
            "device_id": device_id,
            "punches": punches,
            "serial_number": serial_number,
            "complete": complete,
            "read_age": read_age,
        },
    )


def report_error(site, device_id, message):
    try:
        call(site, "report_device_error", {"device_id": device_id, "error": message})
    except Exception as e:
        log.warning("%s: can't report the error to the site: %s", device_id, e)


def sync_device(site, device, state, state_path):
    device_id = device["device_id"]
    latest_valid = (datetime.now() + CLOCK_TOLERANCE).strftime(TIME_FORMAT)
    since = parse_start(state.get(device_id) or site.get("import_start_date"))
    if since.strftime(TIME_FORMAT) > latest_valid:
        # saved from a device clock that was ahead; start over, the site ignores punches it already has
        log.warning("%s: saved position %s is in the future, reading from the start date again", device_id, since)
        since = parse_start(site.get("import_start_date"))
    read_started = time.monotonic()
    serial_number, records = read_device(device)
    punches = to_punches(records, since, device.get("punch_direction"))

    # an empty batch still tells the site the device is reachable
    for start in range(0, max(len(punches), 1), BATCH_SIZE):
        batch = punches[start : start + BATCH_SIZE]
        complete = start + BATCH_SIZE >= len(punches)
        # seconds since the read started, so the site's own clock places it
        read_age = round(time.monotonic() - read_started, 3) if complete else 0
        result = send(site, device_id, batch, serial_number, complete=complete, read_age=read_age)
        # a punch from a clock that is ahead must not move the position past today's punches
        valid = [p["timestamp"] for p in batch if p["timestamp"] <= latest_valid]
        if valid:
            state[device_id] = valid[-1]
            save_state(state_path, state)
        log.info("%s: sent %d punches, %s", device_id, len(batch), result)


def server_error(error):
    try:
        body = json.loads(error.read())
        messages = json.loads(body.get("_server_messages") or "[]")
        return "; ".join(json.loads(m).get("message", m) for m in messages) or body.get("exc_type") or error.reason
    except Exception:
        return error.reason


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-c", "--config", default="local_config.ini")
    parser.add_argument("--once", action="store_true", help="sync every device once and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    site = load_config(args.config)
    state_path = site.get("state_file") or os.path.join(os.path.dirname(os.path.abspath(args.config)), "sync_state.json")
    pull_frequency = float(site.get("pull_frequency", 1)) * 60

    while True:
        failed = False
        state = load_state(state_path)
        try:
            devices = get_devices(site)
        except urllib.error.HTTPError as e:
            failed, devices = True, []
            log.error("site returned %s: %s", e.code, server_error(e))
        except Exception as e:
            failed, devices = True, []
            log.error("can't get devices from the site: %s", e)
        if not devices and not failed:
            log.warning("no enabled Attendance Devices on the site")
        for device in devices:
            try:
                sync_device(site, device, state, state_path)
            except urllib.error.HTTPError as e:
                failed = True
                message = f"{e.code}: {server_error(e)}"
                log.error("%s: site returned %s", device["device_id"], message)
                report_error(site, device["device_id"], message)
            except Exception as e:
                failed = True
                log.error("%s: %s", device["device_id"], e)
                report_error(site, device["device_id"], str(e) or type(e).__name__)
        if args.once:
            sys.exit(1 if failed else 0)
        time.sleep(pull_frequency)


if __name__ == "__main__":
    main()
