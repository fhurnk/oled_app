from __future__ import annotations

from collections import deque
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import socket
import time
import unittest
from unittest.mock import Mock, patch

from openpyxl import load_workbook
from xtralien import Device as XtralienDevice

from oled_app.hardware.auto_com import effective_com_port
from oled_app.hardware.ossila import shutdown_smu_with_reconnect
from oled_app.hardware.smu import open_smu, start_voltage_measurement
from oled_app.measurements.ivl import IVLParams, ivl_differential, run_ivl_cycle, run_ivl_measurement
from oled_app.settings import DEFAULT_APP_SETTINGS
from oled_v2.ivl import IvlController


class TonghuiSerial:
    """Represent the per-channel values and point responses documented by the SMU."""

    def __init__(self, identity="Tonghui,TH1992,123,1.0"):
        self.identity = identity
        self.commands = []
        self.read_sizes = []
        self.replies = deque()
        self.values = {
            ":OUTP1:STAT": "0",
            ":OUTP2:STAT": "0",
            ":SOUR1:VOLT": "0",
            ":SOUR1:FUNC:MODE": "CURR",
            ":SENS1:FUNC": "AMM",
        }
        self.ignore_source_mode = False
        self.invalid_measurement = False
        self.measurement_chunks = None
        self.delay_output_state = False
        self.pending_output_states = {}

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def reset_input_buffer(self):
        self.replies.clear()

    def write(self, data):
        command = data.decode("ascii").strip()
        self.commands.append(command)
        if ";" in command:  # Emulate firmware that drops compound setup commands.
            return len(data)
        if command == "*IDN?":
            reply = self.identity
        elif command == ":MEAS? (@1,2)":
            if self.measurement_chunks is not None:
                self.replies.extend(self.measurement_chunks)
                return len(data)
            voltage = float(self.values[":SOUR1:VOLT"])
            reply = "9.91e37,0,-5,-1e-6" if self.invalid_measurement else f"{voltage},{voltage / 1000},-5,-1e-6"
        elif command.endswith("?"):
            key = command[:-1]
            if command.endswith(":FUNC:ON?"):
                key = key.removesuffix(":ON")
            reply = self.values[key]
            if key in self.pending_output_states:
                self.values[key] = self.pending_output_states.pop(key)
        else:
            key, value = command.split()
            if key.endswith(":VOLT:RANG:AUTO") and key.startswith(":SENS"):
                source = key.replace(":SENS", ":SOUR", 1).removesuffix(":VOLT:RANG:AUTO")
                if self.values.get(f"{source}:FUNC:MODE") == "VOLT":
                    self.replies.append(b"Source mode error\n")
                    return len(data)
            if self.delay_output_state and key.startswith(":OUTP") and key.endswith(":STAT"):
                self.pending_output_states[key] = value
            elif key != ":SOUR1:FUNC:MODE" or (
                not self.ignore_source_mode and self.values[":SENS1:FUNC"] == "Power"
            ):
                self.values[key] = value
            return len(data)
        self.replies.append((reply + "\n").encode("ascii"))
        return len(data)

    @property
    def in_waiting(self):
        return len(self.replies[0]) if self.replies else 0

    def read(self, size):
        self.read_sizes.append(size)
        chunk = self.replies.popleft() if self.replies else b""
        if len(chunk) > size:
            self.replies.appendleft(chunk[size:])
        return chunk[:size]


def th_settings():
    settings = deepcopy(DEFAULT_APP_SETTINGS)
    settings.update(hardware_mode="real", smu_model="Tonghui TH1992", auto_com_port=True)
    settings["tonghui"]["address"] = "COM12"
    return settings


class TestSmuMeasurement(unittest.TestCase):
    def test_differential_is_signed_and_handles_duplicate_values(self):
        self.assertEqual(ivl_differential((0, 0), 1, 0.5), (0.5, 0.5, 2000))
        self.assertEqual(ivl_differential((0, 0), 1, -0.5), (0.5, -0.5, -2000))
        self.assertEqual(ivl_differential((0, 0), 0, 1), (None, None, None))
        self.assertEqual(ivl_differential((0, 0), 1, 0), (0.5, 0, None))

    def test_tonghui_v2_real_run_pairs_channels_and_shuts_down(self):
        instrument = TonghuiSerial()
        instrument.delay_output_state = True
        settings = th_settings()
        with TemporaryDirectory() as folder, patch("serial.Serial", return_value=instrument), patch(
            "oled_v2.measurement_hardware.load_app_settings", return_value=settings
        ):
            self.assertEqual(effective_com_port(settings), "COM12")
            controller = IvlController(Path(folder), allow_real=True)
            payload = {"sweep_end": 0.3, "sweep_increment": 0.1, "sweep_time_per_point": 0}
            try:
                self.assertEqual(controller.preflight(payload)["mode"], "real")
                controller.start(payload)
                deadline = time.monotonic() + 5
                while controller.snapshot()["active"] and time.monotonic() < deadline:
                    time.sleep(0.02)
                state = controller.snapshot()
                self.assertEqual(state["status"], "completed", state.get("error"))
                self.assertTrue(state["safe_shutdown_confirmed"])
                self.assertAlmostEqual(state["points"][1]["resistance_ohm"], 1000)
                self.assertEqual(state["points"][1]["photodiode_uA"], 1)
                self.assertGreater(state["points"][1]["point_interval_s"], 0)
                self.assertIn(":SENS1:CURR:PROT 0.01", instrument.commands)
                self.assertIn(":SENS2:CURR:PROT 0.0001", instrument.commands)
                for index in (1, 2):
                    set_output = f":OUTP{index}:STAT ON"
                    state_query = f":OUTP{index}:STAT?"
                    first_enable = instrument.commands.index(set_output)
                    self.assertEqual(instrument.commands.count(set_output), 1)
                    self.assertEqual(instrument.commands[first_enable + 1:first_enable + 3], [state_query, state_query])
                    self.assertIn(f":SOUR{index}:VOLT:RANG:AUTO ON", instrument.commands)
                    self.assertIn(f":SENS{index}:CURR:RANG:AUTO ON", instrument.commands)
                    self.assertNotIn(f":SENS{index}:VOLT:RANG:AUTO ON", instrument.commands)
                self.assertLess(instrument.commands.index(":SENS1:FUNC Power"), instrument.commands.index(":SOUR1:FUNC:MODE VOLT"))
                self.assertFalse(any(";" in command for command in instrument.commands))
                self.assertLess(instrument.commands.index(":SENS2:REM OFF"), instrument.commands.index(":OUTP1:STAT ON"))
                self.assertEqual(instrument.values[":OUTP1:STAT"], "OFF")
                self.assertEqual(instrument.values[":OUTP2:STAT"], "OFF")
                with open(state["raw_file"], encoding="utf-8") as raw:
                    self.assertIn("dV_dI_ohm", raw.readline())
                self.assertFalse(Path(state["raw_file"]).with_suffix(".th1992.log").exists())
            finally:
                controller.shutdown()

    def test_tk_ivl_keeps_tonghui_trace_only_for_the_failed_run(self):
        failing = TonghuiSerial()
        read = failing.read

        def read_with_failure(size):
            if failing.commands.count(":MEAS? (@1,2)") == 2:
                raise OSError("ClearCommError failed (WinError 22)")
            return read(size)

        params = IVLParams(com_port="COM12", sweep_end=0.2, sweep_increment=0.1,
                           sweep_time_per_point=0, num_cycles=1)
        with TemporaryDirectory() as folder:
            output = Path(folder)
            log = Mock()
            with patch.object(failing, "read", side_effect=read_with_failure), patch(
                "serial.Serial", side_effect=[failing, TonghuiSerial()]
            ):
                with self.assertRaisesRegex(OSError, "ClearCommError failed"):
                    run_ivl_measurement("failed", output, params, log, th_settings())
            files = list(output.rglob("*.th1992.log"))
            self.assertEqual(len(files), 1)
            trace = files[0].read_text(encoding="utf-8")
            self.assertIn("POINT 1/2 0.1 V", trace)
            self.assertIn("READ ERROR COM12 (:MEAS? (@1,2))", trace)
            self.assertIn("ClearCommError failed (WinError 22)", trace)
            self.assertIn("Выходы SMU сброшены после переподключения", trace)
            with patch("serial.Serial", return_value=TonghuiSerial()):
                result = run_ivl_measurement("success", output, params, log, th_settings())
            self.assertTrue(result["file"].exists())
            self.assertEqual(list(output.rglob("*.th1992.log")), files)

    def test_tonghui_limit_is_not_a_burnout_threshold(self):
        for current, photo, expected in [
            (0.00999181, 5e-10, "NONWORKING"),
            (0.01, 5e-10, "NONWORKING"),
            (0.010001, 5e-10, "NONWORKING"),
            (0.01, 2e-6, "WORKING"),
        ]:
            with self.subTest(current=current, photo=photo), TemporaryDirectory() as folder:
                device = TonghuiSerial()
                device.measurement_chunks = [f"1.22325,{current},-0.5,{-photo}\n".encode()]
                params = IVLParams(com_port="COM12", sweep_time_per_point=0, working_confirmation_points=0,
                                   mark_current_limit_as_burnout=True, burnout_current_threshold_mA=9,
                                   delay_between_cycles=0, burned_confirmation_cycles=3)
                with patch("serial.Serial", return_value=device):
                    result = run_ivl_measurement("pixel", Path(folder), params, Mock(), th_settings())
                self.assertEqual(result["status"], expected)
                self.assertEqual(device.commands.count(":MEAS? (@1,2)"), 1)
                self.assertEqual(device.values[":OUTP1:STAT"], "OFF")
                self.assertEqual(device.values[":OUTP2:STAT"], "OFF")

    def test_tonghui_preflight_omits_threshold_and_preserves_limit(self):
        controller = IvlController(allow_real=True)
        with patch("oled_v2.measurement_hardware.load_app_settings", side_effect=th_settings):
            preview = controller.preflight({"burnout_current_threshold_mA": 13})
            self.assertNotIn("burnout_current_threshold_mA", preview["params"])
            with self.assertRaises(ValueError):
                controller.preflight({"current_limit_mA": 13})
        simulated = IvlController().preflight({"burnout_current_threshold_mA": 13})
        self.assertEqual(simulated["params"]["burnout_current_threshold_mA"], 13)

    def test_ivl_voltage_collapse_excludes_point_and_confirms_breakdown(self):
        working = [
            b"2.44,0.000098,-0.5,-3.28e-7\n",
            b"2.46,0.000114,-0.5,-3.51e-7\n",
            b"2.48,0.0099,-0.5,-4.18e-7\n",
            b"2.49,0.01,-0.5,-4.75e-7\n",
        ]
        breakdown = working[:2] + [
            b"2.48,0.000255,-0.5,2.49e-10\n",
            b"0.5417409,0.01,-0.5,-1.99e-10\n",
        ]
        cases = [
            ("Tkinter", [b"0.54,0.01,-0.5,0\n"], "BURNED"),
            ("WebView2", working, "WORKING"),
        ]
        for entrypoint, confirmation, expected in cases:
            with self.subTest(entrypoint=entrypoint), TemporaryDirectory() as folder:
                instrument = TonghuiSerial()
                replies = iter(working + breakdown + confirmation)
                write = instrument.write

                def respond(data):
                    if data == b":MEAS? (@1,2)\n":
                        instrument.measurement_chunks = [next(replies)]
                    return write(data)

                settings = th_settings()
                settings["ivl_advanced"]["burnout_current_threshold_mA"] = 13
                sweep = {
                    "sweep_start": 2.44, "sweep_end": 2.5, "sweep_increment": 0.02,
                    "sweep_time_per_point": 0, "num_cycles": 2, "delay_between_cycles": 0,
                    "photodiode_threshold_uA": 0.1, "working_confirmation_points": 1,
                    "burned_confirmation_cycles": 1,
                }
                with patch.object(instrument, "write", side_effect=respond), patch(
                    "serial.Serial", return_value=instrument
                ), patch("oled_v2.ivl.load_app_settings", return_value=settings), patch(
                    "oled_v2.measurement_hardware.load_app_settings", return_value=settings
                ):
                    if entrypoint == "Tkinter":
                        params = IVLParams(com_port="COM12", burnout_current_threshold_mA=13, **sweep)
                        progress = Mock()
                        result = run_ivl_measurement(
                            "pixel", Path(folder), params, Mock(), settings, progress_callback=progress
                        )
                        raw = Path(result["raw_file"])
                    else:
                        controller = IvlController(Path(folder), allow_real=True)
                        self.addCleanup(controller.shutdown)
                        with patch.object(controller, "_point", wraps=controller._point) as progress:
                            controller.start(sweep)
                            deadline = time.monotonic() + 5
                            while controller.snapshot()["active"] and time.monotonic() < deadline:
                                time.sleep(0.02)
                            state = controller.snapshot()
                            self.assertEqual(state["status"], "completed", state.get("error"))
                            self.assertTrue(state["safe_shutdown_confirmed"])
                            result = state["result"]
                            raw = Path(state["raw_file"])

                self.assertEqual(result["status"], expected)
                self.assertIn("цикле 2" if expected == "BURNED" else "контрольном цикле", result["ivl_diagnosis"])
                self.assertEqual([call.args[1]["Point"] for call in progress.call_args_list if call.args[0] == 2], [1, 2, 3])
                self.assertEqual(instrument.values[":OUTP1:STAT"], "OFF")
                self.assertEqual(instrument.values[":OUTP2:STAT"], "OFF")
                with raw.open(encoding="utf-8", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                excluded = [row for row in rows if row["excluded_reason"]]
                self.assertEqual([(row["cycle"], row["point"]) for row in excluded], [("2", "4")])
                self.assertAlmostEqual(float(excluded[0]["voltage_led_measured_V"]), 0.5417409)
                workbook = load_workbook(result["file"], read_only=True)
                try:
                    self.assertIn("WORKING", workbook["Cycle_1"]["A1"].value)
                    self.assertIn("BURNED", workbook["Cycle_2"]["A1"].value)
                    self.assertEqual(workbook["Cycle_1"].max_row, 8)
                    self.assertEqual(workbook["Cycle_2"].max_row, 7)
                    self.assertIn("Cycle_3", workbook.sheetnames)
                finally:
                    workbook.close()

    def test_v2_can_repeat_only_the_interrupted_th1992_cycle(self):
        original, recovery, retry = TonghuiSerial(), TonghuiSerial(), TonghuiSerial()
        retry.measurement_chunks = [b"0.02,0.000001,-0.5,-1e-6\n"]
        read = original.read

        def fail_in_second_cycle(size):
            if original.commands.count(":MEAS? (@1,2)") == 5:
                raise OSError("ClearCommError failed (WinError 22)")
            return read(size)

        def read_rows(path):
            with Path(path).open(encoding="utf-8", newline="") as stream:
                return list(csv.DictReader(stream))

        settings = th_settings()
        settings["ivl_advanced"]["working_confirmation_points"] = 1
        with TemporaryDirectory() as folder, patch.object(original, "read", side_effect=fail_in_second_cycle), patch(
            "serial.Serial", side_effect=[original, recovery, retry]
        ) as serial, patch("oled_v2.ivl.load_app_settings", return_value=settings), patch(
            "oled_v2.measurement_hardware.load_app_settings", return_value=settings
        ):
            controller = IvlController(Path(folder), allow_real=True)
            try:
                controller.start({"sweep_end": 0.2, "sweep_increment": 0.1, "num_cycles": 3,
                                  "sweep_time_per_point": 0, "delay_between_cycles": 0})
                deadline = time.monotonic() + 5
                state = controller.snapshot()
                while state["active"] and not state["decision"] and time.monotonic() < deadline:
                    time.sleep(0.02)
                    state = controller.snapshot()
                self.assertEqual(state["status"], "awaiting_cycle_retry", state.get("error"))
                self.assertEqual(state["decision"]["cycle"], 2)
                self.assertTrue(state["safe_shutdown_confirmed"])
                self.assertEqual(serial.call_count, 2)
                self.assertEqual(recovery.values[":OUTP1:STAT"], "OFF")
                self.assertEqual(recovery.values[":OUTP2:STAT"], "OFF")
                before = read_rows(state["raw_file"])
                self.assertEqual([row["cycle"] for row in before], ["1", "1", "1", "2"])
                decision = {"run_id": state["run_id"], "decision_id": state["decision"]["id"]}
                controller.decide_cycle_retry(decision)
                with self.assertRaises(RuntimeError):
                    controller.decide_cycle_retry(decision)
                deadline = time.monotonic() + 5
                while controller.snapshot()["active"] and time.monotonic() < deadline:
                    time.sleep(0.02)
                state = controller.snapshot()
                self.assertEqual(state["status"], "completed", state.get("error"))
                self.assertEqual(state["point_count"], 9)
                self.assertEqual(state["result"]["cycles"], 3)
                after = read_rows(state["raw_file"])
                self.assertEqual(after[:3], before[:3])
                self.assertEqual([row["cycle"] for row in after], ["1"] * 3 + ["2"] * 3 + ["3"] * 3)
                self.assertEqual([row["point"] for row in after], ["1", "2", "3"] * 3)
                self.assertEqual(float(after[3]["voltage_led_measured_V"]), 0.02)
                self.assertEqual(retry.commands.count(":MEAS? (@1,2)"), 6)
                self.assertFalse(Path(state["raw_file"]).with_suffix(".th1992.log").exists())
            finally:
                controller.shutdown()

    def test_tonghui_output_error_reports_reply_without_repeating_command(self):
        instrument = TonghuiSerial()
        with patch("serial.Serial", return_value=instrument), open_smu("COM12", th_settings()) as smu:
            with patch.object(smu, "query", return_value="Output error") as query:
                with self.assertRaisesRegex(OSError, r"CH1.*ON.*:OUTP1:STAT\?.*Output error"):
                    smu.smu1.enabled(True)
                query.assert_called_once_with(":OUTP1:STAT?")
            self.assertTrue(smu.shutdown())
        self.assertEqual(instrument.commands.count(":OUTP1:STAT ON"), 1)

    def test_tonghui_reads_delayed_measurement_fragments_as_one_sample(self):
        instrument = TonghuiSerial()
        instrument.measurement_chunks = [b"6.0,0.00", b"", b"012,-5.0,-3e-6\r\n"]
        with patch("serial.Serial", return_value=instrument), open_smu("COM12", th_settings()) as smu:
            instrument.read_sizes.clear()
            clock = Mock()
            clock.monotonic.side_effect = [0.0, 0.0, 3.1, 3.4]
            with patch("oled_app.hardware.tonghui.time", clock):
                self.assertEqual(smu.measure_pair(), ((6.0, 0.00012), (-5.0, -3e-6)))
        self.assertEqual(instrument.commands.count(":MEAS? (@1,2)"), 1)
        self.assertEqual(instrument.read_sizes, [len(instrument.measurement_chunks[0]), 1,
                                                len(instrument.measurement_chunks[2])])

    def test_tonghui_failed_write_reports_port_and_blocks_further_queries(self):
        instrument = TonghuiSerial()
        with patch("serial.Serial", return_value=instrument), open_smu("COM12", th_settings()) as smu:
            with patch.object(smu, "_write_bytes", side_effect=OSError("WriteFile failed")) as write:
                with self.assertRaisesRegex(OSError, r"COM12.*:MEAS\?.*WriteFile failed"):
                    smu.measure_pair()
                with self.assertRaisesRegex(OSError, "переподключение"):
                    smu.query(":OUTP1:STAT?")
                write.assert_called_once_with(b":MEAS? (@1,2)\n")

    def test_tonghui_timeout_confirms_outputs_on_fresh_connection(self):
        instrument = TonghuiSerial()
        recovery = TonghuiSerial()
        instrument.measurement_chunks = [b"4.76,"]
        with patch("serial.Serial", side_effect=[instrument, recovery]), open_smu("COM12", th_settings()) as smu:
            clock = Mock()
            clock.monotonic.side_effect = [0.0, 0.0, 5.0]
            with patch("oled_app.hardware.tonghui.time", clock):
                with self.assertRaisesRegex(TimeoutError, r":MEAS\? .*5 с.*5 байт"):
                    smu.measure_pair()
            instrument.replies.append(b"0.00012,-5,-3e-6\n")
            self.assertTrue(shutdown_smu_with_reconnect(smu, "COM12", attempts=1, retry_delay_s=0))
        self.assertEqual(instrument.commands, ["*IDN?", ":MEAS? (@1,2)", ":OUTP1:STAT OFF", ":OUTP2:STAT OFF"])
        self.assertIn(":OUTP1:STAT?", recovery.commands)
        self.assertIn(":OUTP2:STAT?", recovery.commands)

    def test_tonghui_lan_preserves_partial_line_across_read_timeout(self):
        network = Mock()
        network.__enter__ = Mock(return_value=network)
        network.__exit__ = Mock(return_value=False)
        network.sendall.return_value = None
        network.recv.side_effect = [
            b"Tonghui,TH1992,123,1.0\n", b":MEAS? (@1,2)\n6,0.00012,", socket.timeout(), b"-5,-3e-6\n",
        ]
        settings = th_settings()
        with patch("socket.create_connection", return_value=network), open_smu("127.0.0.1:5025", settings) as smu:
            self.assertEqual(smu.measure_pair(), ((6.0, 0.00012), (-5.0, -3e-6)))
        self.assertEqual([call.args[0] for call in network.sendall.call_args_list], [b"*IDN?\n", b":MEAS? (@1,2)\n"])

    def test_wrong_identity_and_overload_are_rejected(self):
        settings = th_settings()
        instrument = TonghuiSerial("other instrument")
        with patch("serial.Serial", return_value=instrument):
            with self.assertRaisesRegex(RuntimeError, "TH1992"):
                open_smu("COM12", settings)
        self.assertEqual(instrument.commands, ["*IDN?"])
        instrument = TonghuiSerial()
        instrument.invalid_measurement = True
        with patch("serial.Serial", return_value=instrument), open_smu("COM12", settings) as smu:
            with self.assertRaisesRegex(ValueError, "перегрузку"):
                smu.measure_pair()

    def test_unconfirmed_source_mode_reports_reply_and_keeps_outputs_off(self):
        instrument = TonghuiSerial()
        instrument.ignore_source_mode = True
        with patch("serial.Serial", return_value=instrument), open_smu("COM12", th_settings()) as smu:
            with self.assertRaisesRegex(RuntimeError, r":SOUR1:FUNC:MODE\?.*'CURR'"):
                smu.configure(current_limit_mA=1, photodiode_limit_uA=100, nplc=0.1)
        self.assertNotIn(":OUTP1:STAT ON", instrument.commands)
        self.assertNotIn(":OUTP2:STAT ON", instrument.commands)

    def test_protection_query_reports_instrument_error_with_channel_and_command(self):
        instrument = TonghuiSerial()
        with patch("serial.Serial", return_value=instrument), open_smu("COM12", th_settings()) as smu:
            original_query = smu.query

            def query(command):
                if command == ":SENS1:CURR:PROT?":
                    return "Source mode error"
                return original_query(command)

            with patch.object(smu, "query", side_effect=query):
                with self.assertRaisesRegex(RuntimeError, r"CH1.*:SENS1:CURR:PROT\?.*Source mode error"):
                    smu.configure(current_limit_mA=1, photodiode_limit_uA=100, nplc=0.1)
        self.assertNotIn(":OUTP1:STAT ON", instrument.commands)
        self.assertNotIn(":OUTP2:STAT ON", instrument.commands)

    def test_ossila_osr_and_settle_time_both_change_point_cadence(self):
        def acquire(osr, dwell):
            elapsed = 0.0
            smu = XtralienDevice()
            voltage = 0.0
            channel_osr = {"smu1": 5, "smu2": 5}

            def advance(seconds):
                nonlocal elapsed
                elapsed += seconds

            def respond(command, **_kwargs):
                nonlocal voltage
                channel, action, *args = command.split()
                if action == "measure":
                    advance(0.002 * channel_osr[channel])
                    return f"[{voltage:.6f},{voltage / 1000:.6f}]\n"
                if args == ["osr"] and action == "get":
                    return f"{channel_osr[channel]}\n"
                if action == "set" and args[0] == "osr":
                    channel_osr[channel] = int(args[1])
                if command == "smu2 get range":
                    return "4\n"
                if channel == "smu1" and action == "set" and args[0] == "voltage":
                    voltage = float(args[1])
                return ""

            smu.command = Mock(side_effect=respond)
            with patch("time.sleep", side_effect=advance), patch("time.perf_counter", side_effect=lambda: elapsed):
                cycle = run_ivl_cycle(
                    smu, "dummy", 1, IVLParams(sweep_end=0.2, sweep_increment=0.1,
                                                sweep_time_per_point=dwell), lambda _msg: None,
                    app_settings={"hardware_mode": "real", "ossila_osr": osr},
                )
            commands = [call.args[0] for call in smu.command.call_args_list]
            self.assertEqual(commands[:11], [
                "smu1 get osr", "smu2 get osr", f"smu1 set osr {osr}", "smu1 get osr",
                f"smu2 set osr {osr}", "smu2 get osr", "smu2 get range", "smu1 set voltage 0",
                "smu2 set voltage -5.0", "smu1 set enabled True", "smu2 set enabled True",
            ])
            return cycle["data"][1]["Point interval (s)"]

        self.assertAlmostEqual(acquire(2, 0.01), 0.018)
        self.assertAlmostEqual(acquire(8, 0.01), 0.042)
        self.assertAlmostEqual(acquire(2, 0.04), 0.048)

    def test_ossila_with_unsupported_osr_query_uses_existing_speed(self):
        smu = XtralienDevice()
        replies = {"smu1 get osr": "Command not found\r\n", "smu2 get osr": "5\n", "smu2 get range": "4\n"}
        smu.command = Mock(side_effect=lambda command, **_kwargs: replies.get(command, ""))
        log = Mock()
        settings = {"hardware_mode": "real", "ossila_osr": 8}
        with patch("oled_app.hardware.smu.time.sleep"):
            start_voltage_measurement(smu, IVLParams(), settings, log)
        commands = [call.args[0] for call in smu.command.call_args_list]
        self.assertFalse(any(" set osr " in command for command in commands))
        self.assertEqual(commands[-2:], ["smu1 set enabled True", "smu2 set enabled True"])
        self.assertIn("Command not found", log.call_args.args[0])

    def test_ossila_rejects_unrecognized_port_before_sending_setters(self):
        smu = Mock(return_value="Command not found\n")
        with patch("xtralien.Device", return_value=smu):
            with self.assertRaisesRegex(RuntimeError, r"COM9.*smu1 get range.*Command not found"):
                open_smu("COM9", {"hardware_mode": "real"})
        smu.assert_called_once_with("smu1 get range", format=None)
        smu.close.assert_called_once()

    def test_ossila_reports_rejected_osr_change_before_enabling_outputs(self):
        smu = Mock(side_effect=["5\n", "5\n", "Command not found\n"])
        settings = {"hardware_mode": "real", "ossila_osr": 8}
        with patch("oled_app.hardware.smu.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, r"SMU1.*smu1 set osr 8.*Command not found"):
                start_voltage_measurement(smu, IVLParams(), settings, Mock())
        self.assertEqual([call.args[0] for call in smu.call_args_list], [
            "smu1 get osr", "smu2 get osr", "smu1 set osr 8",
        ])
