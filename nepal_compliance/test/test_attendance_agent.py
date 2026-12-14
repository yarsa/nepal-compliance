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

AGENT_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "attendance_agent", "attendance_agent.py")
spec = importlib.util.spec_from_file_location("attendance_agent", AGENT_PATH)
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

START = datetime(2026, 12, 1, 9, 0, 0)


class Record:
    def __init__(self, user_id, timestamp, punch=0):
        self.user_id, self.timestamp, self.punch = user_id, timestamp, punch


class FakeZK:
    instances = []
    serial_fails = False

    def __init__(self, host, port=4370, timeout=60, password=0, ommit_ping=False, **kwargs):
        self.host, self.port, self.password = host, port, password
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


class TestAttendanceAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_path = os.path.join(self.tmp.name, "state.json")
        self.site = {"url": "http://site.test", "api_key": "k", "api_secret": "s"}
        self.device = {"device_id": "1", "host": "10.0.0.5"}

    def tearDown(self):
        self.tmp.cleanup()

    def records(self, count, start=START):
        return [Record(str(i % 7), start + timedelta(seconds=i)) for i in range(count)]

    def sync(self, records, serial_number="SN-1", state=None, sent=None, fail_on=None):
        sent = [] if sent is None else sent

        def fake_send(site, device_id, punches, serial_number=None):
            if fail_on is not None and len(sent) == fail_on:
                raise OSError("site down")
            sent.append((device_id, punches, serial_number))
            return {}

        state = {} if state is None else state
        with patch.object(agent, "read_device", return_value=(serial_number, records)), patch.object(agent, "send", fake_send):
            agent.sync_device(self.site, self.device, state, self.state_path)
        return sent, state

    def test_load_config_reads_the_site_section(self):
        path = os.path.join(self.tmp.name, "agent.ini")
        with open(path, "w") as f:
            f.write("[site]\nurl = http://site.test\napi_secret = p%ss\n")

        self.assertEqual(agent.load_config(path), {"url": "http://site.test", "api_secret": "p%ss"})

        with open(path, "w") as f:
            f.write("[device:1]\nhost = a\n")
        self.assertRaises(SystemExit, agent.load_config, path)

    def test_to_punches_keeps_the_boundary_second_and_sorts(self):
        records = [Record(7, START + timedelta(seconds=5)), Record("2", START), Record("1", START - timedelta(seconds=1))]
        punches = agent.to_punches(records, START, use_direction=False)

        self.assertEqual([p["user_id"] for p in punches], ["2", "7"])
        self.assertEqual(punches[0], {"user_id": "2", "timestamp": "2026-12-01 09:00:00", "log_type": None})

    def test_to_punches_maps_direction_only_when_enabled(self):
        records = [Record("1", START, punch=0), Record("2", START, punch=1), Record("3", START, punch=255)]

        self.assertEqual([p["log_type"] for p in agent.to_punches(records, START, True)], ["IN", "OUT", None])
        self.assertEqual({p["log_type"] for p in agent.to_punches(records, START, False)}, {None})

    def test_sends_in_batches_and_saves_state_after_each(self):
        sent, state = self.sync(self.records(1001))

        self.assertEqual([len(punches) for _, punches, _ in sent], [500, 500, 1])
        self.assertEqual({serial for _, _, serial in sent}, {"SN-1"})
        self.assertEqual(state["1"], (START + timedelta(seconds=1000)).strftime(agent.TIME_FORMAT))
        with open(self.state_path) as f:
            self.assertEqual(json.load(f), state)

    def test_failed_batch_keeps_state_at_the_last_sent_batch(self):
        sent = []
        with self.assertRaises(OSError):
            self.sync(self.records(1001), sent=sent, fail_on=1)

        with open(self.state_path) as f:
            self.assertEqual(json.load(f)["1"], (START + timedelta(seconds=499)).strftime(agent.TIME_FORMAT))

    def test_next_sync_starts_from_the_saved_second(self):
        state = {"1": (START + timedelta(seconds=2)).strftime(agent.TIME_FORMAT)}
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
            self.assertEqual(agent.read_device({**self.device, "port": 4371, "password": 12}), ("SN-1", []))

            with patch.object(FakeZK, "serial_fails", True):
                serial_number, _ = agent.read_device(self.device)

        first = FakeZK.instances[0]
        self.assertEqual((first.port, first.password, first.disconnected), (4371, 12, True))
        self.assertIsNone(serial_number)
        self.assertTrue(FakeZK.instances[1].disconnected)

    def test_server_error_shows_the_site_message(self):
        body = {"_server_messages": json.dumps([json.dumps({"message": "Attendance Device 1 is disabled."})])}
        error = urllib.error.HTTPError("http://site.test", 417, "EXPECTATION FAILED", {}, io.BytesIO(json.dumps(body).encode()))

        self.assertEqual(agent.server_error(error), "Attendance Device 1 is disabled.")

    def run_once(self, devices):
        path = os.path.join(self.tmp.name, "agent.ini")
        with open(path, "w") as f:
            f.write("[site]\nurl = http://site.test\n")
        synced = []

        def fake_sync(site, device, state, state_path):
            synced.append(device["device_id"])
            if device["device_id"] == "1":
                raise OSError("can't reach")

        source = {"side_effect": devices} if isinstance(devices, Exception) else {"return_value": devices}
        with patch.object(agent, "get_devices", **source), patch.object(agent, "sync_device", fake_sync), patch.object(sys, "argv", ["agent", "-c", path, "--once"]):
            with self.assertRaises(SystemExit) as exit:
                agent.main()
        return exit.exception.code, synced

    def test_devices_come_from_the_site(self):
        self.assertEqual(self.run_once([{"device_id": "2", "host": "b"}]), (0, ["2"]))
        self.assertEqual(self.run_once(OSError("site down")), (1, []))

    def test_direction_comes_from_the_device_record(self):
        records = [Record("1", START, punch=1)]
        self.device["use_device_direction"] = True
        sent, _ = self.sync(records)
        self.assertEqual(sent[0][1][0]["log_type"], "OUT")

    def test_once_exits_with_failure_when_a_device_fails(self):
        self.assertEqual(self.run_once([{"device_id": "1", "host": "a"}, {"device_id": "2", "host": "b"}]), (1, ["1", "2"]))
