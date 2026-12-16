import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.error
from datetime import datetime, timedelta
from unittest.mock import patch

SCRIPT_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "biometric_sync_tool", "biometric_sync.py")
spec = importlib.util.spec_from_file_location("biometric_sync", SCRIPT_PATH)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

START = datetime(2026, 12, 1, 9, 0, 0)


class Record:
    def __init__(self, user_id, timestamp, punch=0):
        self.user_id, self.timestamp, self.punch = user_id, timestamp, punch


class FakeZK:
    instances = []
    serial_fails = False

    def __init__(self, ip, port=4370, timeout=60, password=0, ommit_ping=False, **kwargs):
        self.ip, self.port, self.password = ip, port, password
        self.records, self.disconnected = [], False
        FakeZK.instances.append(self)

    def connect(self):
        return self

    def get_serialnumber(self):
        if self.serial_fails:
            raise OSError("unsupported")
        return "SN-1"

    def get_attendance(self):
        return self.records

    def disconnect(self):
        self.disconnected = True


class TestBiometricSyncTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_path = os.path.join(self.tmp.name, "state.json")
        self.site = {"url": "http://site.test", "api_key": "k", "api_secret": "s"}
        self.device = {"device_id": "1", "ip": "10.0.0.5"}

    def tearDown(self):
        self.tmp.cleanup()

    def records(self, count, start=START):
        return [Record(str(i % 7), start + timedelta(seconds=i)) for i in range(count)]

    def sync(self, records, serial_number="SN-1", state=None, sent=None, fail_on=None):
        sent = [] if sent is None else sent

        def fake_send(site, device_id, punches, serial_number=None, complete=True, read_age=0):
            if fail_on is not None and len(sent) == fail_on:
                raise OSError("site down")
            sent.append((device_id, punches, serial_number))
            return {}

        state = {} if state is None else state
        with patch.object(sync, "read_device", return_value=(serial_number, records)), patch.object(sync, "send", fake_send):
            sync.sync_device(self.site, self.device, state, self.state_path)
        return sent, state

    def test_load_config_reads_the_site_section(self):
        path = os.path.join(self.tmp.name, "local_config.ini")
        with open(path, "w") as f:
            f.write("[site]\nurl = http://site.test\napi_secret = p%ss\n")

        self.assertEqual(sync.load_config(path), {"url": "http://site.test", "api_secret": "p%ss"})

        with open(path, "w") as f:
            f.write("[device:1]\nip = a\n")
        self.assertRaises(SystemExit, sync.load_config, path)

    def test_to_punches_keeps_the_boundary_second_and_sorts(self):
        records = [Record(7, START + timedelta(seconds=5)), Record("2", START), Record("1", START - timedelta(seconds=1))]
        punches = sync.to_punches(records, START)

        self.assertEqual([p["user_id"] for p in punches], ["2", "7"])
        self.assertEqual(punches[0], {"user_id": "2", "timestamp": "2026-12-01 09:00:00", "log_type": None})

    def test_punch_direction(self):
        records = [Record("1", START, punch=0), Record("2", START, punch=1), Record("3", START, punch=255)]

        log_types = lambda direction: [p["log_type"] for p in sync.to_punches(records, START, direction)]
        self.assertEqual(log_types("Auto"), ["IN", "OUT", None])
        self.assertEqual(log_types("IN"), ["IN", "IN", "IN"])
        self.assertEqual(log_types("OUT"), ["OUT", "OUT", "OUT"])
        self.assertEqual(log_types(None), [None, None, None])

    def test_import_start_date_takes_a_date_or_a_time(self):
        self.assertEqual(sync.parse_start("2026-12-01"), datetime(2026, 12, 1))
        self.assertEqual(sync.parse_start("2026-12-01 09:30:00"), datetime(2026, 12, 1, 9, 30))
        self.assertEqual(sync.parse_start(None), datetime(2000, 1, 1))

    def test_sends_in_batches_and_saves_state_after_each(self):
        sent, state = self.sync(self.records(1001))

        self.assertEqual([len(punches) for _, punches, _ in sent], [500, 500, 1])
        self.assertEqual({serial for _, _, serial in sent}, {"SN-1"})
        self.assertEqual(state["1"], (START + timedelta(seconds=1000)).strftime(sync.TIME_FORMAT))
        with open(self.state_path) as f:
            self.assertEqual(json.load(f), state)

    def test_failed_batch_keeps_state_at_the_last_sent_batch(self):
        sent = []
        with self.assertRaises(OSError):
            self.sync(self.records(1001), sent=sent, fail_on=1)

        with open(self.state_path) as f:
            self.assertEqual(json.load(f)["1"], (START + timedelta(seconds=499)).strftime(sync.TIME_FORMAT))

    def test_next_sync_replays_the_clock_tolerance_before_the_saved_second(self):
        state = {"1": (START + sync.CLOCK_TOLERANCE + timedelta(seconds=2)).strftime(sync.TIME_FORMAT)}
        sent, _ = self.sync(self.records(5), state=state)

        self.assertEqual([p["timestamp"][-2:] for p in sent[0][1]], ["02", "03", "04"])

    def test_no_new_punches_still_sends_a_heartbeat(self):
        sent, state = self.sync([], serial_number=None)

        self.assertEqual(sent, [("1", [], None)])
        self.assertEqual(state, {})
        self.assertFalse(os.path.exists(self.state_path))

    def test_read_device_returns_serial_and_disconnects(self):
        FakeZK.instances = []
        with patch.dict(sys.modules, {"zk": types.SimpleNamespace(ZK=FakeZK)}):
            self.assertEqual(sync.read_device({**self.device, "port": 4371, "comm_key": 12}), ("SN-1", []))

            with patch.object(FakeZK, "serial_fails", True):
                serial_number, _ = sync.read_device(self.device)

        first = FakeZK.instances[0]
        self.assertEqual((first.ip, first.port, first.password, first.disconnected), ("10.0.0.5", 4371, 12, True))
        self.assertIsNone(serial_number)
        self.assertTrue(FakeZK.instances[1].disconnected)

    def test_server_error_shows_the_site_message(self):
        body = {"_server_messages": json.dumps([json.dumps({"message": "Attendance Device 1 is disabled."})])}
        error = urllib.error.HTTPError("http://site.test", 417, "EXPECTATION FAILED", {}, io.BytesIO(json.dumps(body).encode()))

        self.assertEqual(sync.server_error(error), "Attendance Device 1 is disabled.")

    def run_once(self, devices):
        path = os.path.join(self.tmp.name, "local_config.ini")
        with open(path, "w") as f:
            f.write("[site]\nurl = http://site.test\n")
        synced = []

        def fake_sync(site, device, state, state_path):
            synced.append(device["device_id"])
            if device["device_id"] == "1":
                raise OSError("can't reach")

        source = {"side_effect": devices} if isinstance(devices, Exception) else {"return_value": devices}
        with patch.object(sync, "get_devices", **source), patch.object(sync, "sync_device", fake_sync), patch.object(sys, "argv", ["biometric_sync", "-c", path, "--once"]):
            with self.assertRaises(SystemExit) as exit:
                sync.main()
        return exit.exception.code, synced

    def test_devices_come_from_the_site(self):
        self.assertEqual(self.run_once([{"device_id": "2", "ip": "b"}]), (0, ["2"]))
        self.assertEqual(self.run_once(OSError("site down")), (1, []))

    def test_direction_comes_from_the_device_record(self):
        records = [Record("1", START, punch=1)]
        self.device["punch_direction"] = "Auto"
        sent, _ = self.sync(records)
        self.assertEqual(sent[0][1][0]["log_type"], "OUT")

    def test_once_exits_with_failure_when_a_device_fails(self):
        self.assertEqual(self.run_once([{"device_id": "1", "ip": "a"}, {"device_id": "2", "ip": "b"}]), (1, ["1", "2"]))
