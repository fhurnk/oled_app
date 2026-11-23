"""SCPI driver for the dual-channel Tonghui TH1992 in local-sense mode."""

from __future__ import annotations

import math
import re
import socket
import time
from contextlib import ExitStack
from functools import partial


_READ_POLL_S = 0.25
_MAX_REPLY_BYTES = 1024
_QUERY_TIMEOUT_S = 3.0
_MEASUREMENT_TIMEOUT_S = 5.0


def _read_tcp_chunk(sock: socket.socket) -> bytes:
    try:
        chunk = sock.recv(_MAX_REPLY_BYTES)
    except socket.timeout:
        return b""
    if not chunk:
        raise ConnectionError("TH1992 закрыл TCP-соединение.")
    return chunk


def validate_connection(address: str) -> None:
    if re.fullmatch(r"COM[1-9][0-9]*", address, re.IGNORECASE):
        return
    host, separator, port = address.rpartition(":")
    if not (host and separator and not any(c.isspace() for c in host)
            and port.isascii() and port.isdecimal() and 1 <= int(port) <= 65535):
        raise ValueError("Укажите адрес TH1992: COM-порт USB CDC или IP:порт из меню System → Network.")


class TonghuiTH1992:
    def __init__(self, address: str):
        validate_connection(address)
        self._connection = ExitStack()
        self._receive_buffer = b""
        self._reply_desynchronized = False
        try:
            if address.upper().startswith("COM") and ":" not in address:
                from serial import Serial

                self._stream = self._connection.enter_context(
                    Serial(address, baudrate=115200, timeout=_READ_POLL_S, write_timeout=3)
                )
                self._stream.reset_input_buffer()
                self._read_chunk = partial(self._stream.read_until, size=_MAX_REPLY_BYTES)
                self._write_bytes = self._stream.write
            else:
                host, _, port = address.rpartition(":")
                sock = self._connection.enter_context(socket.create_connection((host, int(port)), timeout=3))
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(_READ_POLL_S)
                self._read_chunk = partial(_read_tcp_chunk, sock)
                self._write_bytes = sock.sendall
            self.identity = self.query("*IDN?")
            if not re.search(r"\bTH1992[AB]?\b", self.identity, re.IGNORECASE):
                raise RuntimeError(f"По адресу {address} ожидался Tonghui TH1992, получено: {self.identity}")
        except BaseException:
            self.close()
            raise
        self.smu1 = TonghuiChannel(self, 1)
        self.smu2 = TonghuiChannel(self, 2)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        self._connection.close()

    def write(self, command: str) -> None:
        data = (command + "\n").encode("ascii")
        written = self._write_bytes(data)
        if written is not None and written != len(data):
            raise OSError(f"TH1992: неполная отправка команды {command}")

    def query(self, command: str, *, timeout: float = _QUERY_TIMEOUT_S) -> str:
        if self._reply_desynchronized:
            raise OSError("TH1992: после сбоя чтения требуется переподключение.")
        self.write(command)
        deadline = time.monotonic() + timeout
        while True:
            line, separator, tail = self._receive_buffer.partition(b"\n")
            if len(line) >= _MAX_REPLY_BYTES:
                self._reply_desynchronized = True
                raise OSError(f"TH1992: слишком длинная строка ответа на {command}.")
            if separator:
                self._receive_buffer = tail
                reply = line.decode("ascii").strip()
                if reply and not reply.startswith((":", "*")):
                    return reply
                continue
            if time.monotonic() >= deadline:
                self._reply_desynchronized = True
                received = "без данных" if not line else f"получено {len(line)} байт без конца строки"
                raise TimeoutError(f"TH1992: нет полного ответа на {command} за {timeout:g} с ({received}).")
            try:
                self._receive_buffer += self._read_chunk()
            except OSError as exc:
                self._reply_desynchronized = True
                raise OSError(f"TH1992: сбой чтения ответа на {command}. {exc}") from exc

    def configure(self, current_limit_mA: float, photodiode_limit_uA: float, nplc: float) -> None:
        if not (0 < current_limit_mA <= 3030 and 0 < photodiode_limit_uA <= 3_030_000):
            raise ValueError("Токовые пределы TH1992 должны быть больше нуля и не превышать 3,03 А.")
        if not 0.001 <= nplc <= 10:
            raise ValueError("NPLC TH1992 должен быть от 0,001 до 10.")
        if not self.shutdown():
            raise OSError("TH1992: не удалось подтвердить выключение обоих каналов перед настройкой.")
        self.write(":FORM:ELEM:SENS VOLT,CURR")
        fields = self.query(":FORM:ELEM:SENS?").upper().split(",")
        if [field.strip()[:4] for field in fields] != ["VOLT", "CURR"]:
            raise RuntimeError(f"TH1992: прибор вернул другой формат измерения: {fields}")
        self.smu1.configure(current_limit_mA / 1000, nplc)
        self.smu2.configure(photodiode_limit_uA / 1_000_000, nplc)

    def measure(self, channels: str, count: int) -> tuple[float, ...]:
        reply = self.query(f":MEAS? (@{channels})", timeout=_MEASUREMENT_TIMEOUT_S)
        try:
            values = tuple(map(float, reply.split(",")))
        except ValueError as exc:
            raise ValueError(f"TH1992: неверный ответ измерения: {reply}") from exc
        if len(values) != count or any(not math.isfinite(value) or abs(value) >= 1e36 for value in values):
            raise ValueError(f"TH1992: отсутствуют измеренные V/I либо прибор сообщил перегрузку: {reply}")
        return values

    def measure_pair(self):
        v_led, i_led, v_pd, i_pd = self.measure("1,2", 4)
        return (v_led, i_led), (v_pd, i_pd)

    def shutdown(self) -> bool:
        confirmed = True
        for channel in (1, 2):
            try:
                self.write(f":OUTP{channel}:STAT OFF")
            except (OSError, ValueError):
                confirmed = False
        # After a missing reply, a late measurement must never be matched to
        # a subsequent status query. Confirm shutdown after reconnecting.
        if self._reply_desynchronized:
            return False
        for channel in (1, 2):
            try:
                self._wait_output_state(channel, enabled=False)
                self.write(f":SOUR{channel}:VOLT 0")
            except (OSError, ValueError):
                confirmed = False
        return confirmed

    def _wait_output_state(self, channel: int, enabled: bool) -> None:
        command = f":OUTP{channel}:STAT?"
        states = {"0": False, "OFF": False, "1": True, "ON": True}
        expected = "ON" if enabled else "OFF"
        # A state query sent right after the setter can still return the previous state.
        deadline = time.monotonic() + 1.0
        while True:
            reply = self.query(command)
            state = states.get(reply.upper())
            if state == enabled:
                return
            remaining = deadline - time.monotonic()
            if state is None or remaining <= 0:
                raise OSError(
                    f"TH1992 CH{channel}: выход не подтвердил {expected}. "
                    f"Ответ на {command}: {reply!r}."
                )
            time.sleep(min(0.05, remaining))


class TonghuiChannel:
    def __init__(self, device: TonghuiTH1992, index: int):
        self._device = device
        self.index = index
        self.set = self

    def configure(self, current_limit_A: float, nplc: float) -> None:
        index = self.index
        self._device.write(f":OUTP{index}:OFF:MODE HIZ")
        # Power mode makes the source settings available. Apply and check each setting
        # separately so the next command does not depend on compound-command parsing.
        for setter, query, accepted in (
            (f":SENS{index}:FUNC Power", f":SENS{index}:FUNC:ON?", {"POW", "POWER"}),
            (f":SOUR{index}:FUNC:MODE VOLT", f":SOUR{index}:FUNC:MODE?", {"VOLT", "VOLTAGE"}),
            (f":SOUR{index}:FUNC:SHAP DC", f":SOUR{index}:FUNC:SHAP?", {"DC"}),
            (f":SOUR{index}:VOLT:MODE FIX", f":SOUR{index}:VOLT:MODE?", {"FIX", "FIXED"}),
            (f":SOUR{index}:VOLT:RANG:AUTO ON", f":SOUR{index}:VOLT:RANG:AUTO?", {"1", "ON"}),
            (f":SENS{index}:REM OFF", f":SENS{index}:REM?", {"0", "OFF"}),
        ):
            self._device.write(setter)
            reply = self._device.query(query)
            if reply.strip('"').upper() not in accepted:
                raise RuntimeError(
                    f"TH1992 CH{index}: не подтверждена настройка {query}. "
                    f"Прибор вернул {reply!r}, ожидалось {' / '.join(sorted(accepted))}."
                )
        self._device.write(f":SENS{index}:CURR:RANG:AUTO ON")
        # In voltage-source mode the voltage range is controlled by SOUR:VOLT:RANG.
        self._device.write(f":SENS{index}:CURR:PROT {current_limit_A:.9g}")
        limit = self._query_number(f":SENS{index}:CURR:PROT?")
        if not math.isclose(limit, current_limit_A, rel_tol=0.001):
            raise RuntimeError(f"TH1992 CH{index}: ожидаемый предел {current_limit_A:g} А, прибор вернул {limit:g} А.")
        for quantity in ("CURR", "VOLT"):
            self._device.write(f":SENS{index}:{quantity}:NPLC {nplc:.9g}")
            actual = self._query_number(f":SENS{index}:{quantity}:NPLC?")
            if not math.isclose(actual, nplc, rel_tol=0.01):
                raise RuntimeError(f"TH1992 CH{index}: ожидаемый NPLC {nplc:g}, прибор вернул {actual:g}.")

    def voltage(self, value: float, response=0) -> None:
        if not math.isfinite(value) or abs(value) > 210:
            raise ValueError("TH1992: напряжение задания должно быть в пределах ±210 В.")
        self._device.write(f":SOUR{self.index}:VOLT {value:.9g}")

    def verify_voltage(self, value: float) -> None:
        actual = self._query_number(f":SOUR{self.index}:VOLT?")
        if not math.isclose(actual, value, rel_tol=1e-6, abs_tol=1e-6):
            raise RuntimeError(f"TH1992 CH{self.index}: уставка {actual:g} В вместо {value:g} В.")

    def _query_number(self, command: str) -> float:
        reply = self._device.query(command)
        try:
            return float(reply)
        except ValueError as exc:
            raise RuntimeError(
                f"TH1992 CH{self.index}: на {command} прибор вернул {reply!r} вместо числа."
            ) from exc

    def enabled(self, enabled: bool, response=0) -> None:
        self._device.write(f":OUTP{self.index}:STAT {'ON' if enabled else 'OFF'}")
        self._device._wait_output_state(self.index, enabled)

    def measure(self):
        return [self._device.measure(str(self.index), 2)]
