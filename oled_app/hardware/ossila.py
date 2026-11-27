"""Small Ossila/Xtralien helpers for the modular hardware layer."""

from __future__ import annotations

import time
from typing import Callable, Optional

from .tonghui import TonghuiTH1992
from .tonghui_trace import trace_tonghui


def read_ossila_setting(smu, index: int, setting: str) -> Optional[int]:
    command = f"smu{index} get {setting}"
    reply = str(smu(command, format=None)).strip()
    if setting == "osr" and reply.casefold() == "command not found":
        return None
    maximum = 19 if setting == "osr" else 5
    try:
        value = float(reply)
        if value.is_integer() and 0 <= value <= maximum:
            return int(value)
    except ValueError:
        pass
    raise RuntimeError(f"Ossila SMU{index}: ответ на {command}: {reply!r}.")


def set_ossila_setting(smu, index: int, setting: str, value: int) -> None:
    # A successful setter is silent. Read separately so an error from the
    # setter cannot be consumed as the reply to the following getter.
    command = f"smu{index} set {setting} {value}"
    reply = smu(command, format=None)
    if reply and reply.strip():
        raise RuntimeError(f"Ossila SMU{index}: ответ на {command}: {reply.strip()!r}.")
    actual = read_ossila_setting(smu, index, setting)
    if actual != value:
        detail = str(actual) if actual is not None else "Command not found"
        raise RuntimeError(f"Ossila SMU{index}: после установки {setting.upper()} {value} получен ответ {detail}.")


def open_ossila(address: str):
    import xtralien

    device = xtralien.Device(address)
    try:
        read_ossila_setting(device, 1, "range")
        read_ossila_setting(device, 2, "range")
    except Exception as exc:
        device.close()
        raise RuntimeError(f"На {address} не удалось подтвердить Ossila. {exc}") from exc
    return device


def safe_shutdown_smu(smu) -> bool:
    """Try to bring both SMU channels to a safe state on the current connection."""

    if isinstance(smu, TonghuiTH1992):
        return smu.shutdown()
    smu1_zero = False
    smu2_zero = False
    smu1_disabled = False
    smu2_disabled = False
    try:
        smu.smu1.set.voltage(0, response=0)
        smu1_zero = True
    except Exception:
        pass
    try:
        smu.smu2.set.voltage(0, response=0)
        smu2_zero = True
    except Exception:
        pass
    time.sleep(0.2)
    try:
        smu.smu1.set.enabled(False, response=0)
        smu1_disabled = True
    except Exception:
        pass
    try:
        smu.smu2.set.enabled(False, response=0)
        smu2_disabled = True
    except Exception:
        pass
    return (smu1_zero or smu1_disabled) and (smu2_zero or smu2_disabled)


def shutdown_smu_with_reconnect(
    smu,
    com_port: str,
    log: Optional[Callable[[str], None]] = None,
    attempts: int = 4,
    retry_delay_s: float = 0.5,
    device_factory=None,
) -> bool:
    """Shut down an SMU, reopening its serial port if the active connection has failed."""

    def report(message):
        trace_tonghui(message)
        if log:
            log(message)

    if safe_shutdown_smu(smu):
        trace_tonghui("SHUTDOWN: оба выхода выключены.")
        return True

    report("Аварийное выключение через текущее соединение SMU не удалось; переподключение к прибору.")
    try:
        smu.close()
    except Exception:
        pass

    if device_factory is None and isinstance(smu, TonghuiTH1992):
        device_factory = TonghuiTH1992
    if device_factory is None:
        device_factory = open_ossila

    for attempt in range(1, max(1, int(attempts)) + 1):
        time.sleep(max(0.0, float(retry_delay_s)))
        recovery_smu = None
        try:
            recovery_smu = device_factory(com_port)
            if safe_shutdown_smu(recovery_smu):
                report(f"Выходы SMU сброшены после переподключения (попытка {attempt}).")
                return True
            report(f"SMU переподключён, но команды аварийного сброса не приняты (попытка {attempt}).")
        except Exception as exc:
            report(f"Попытка аварийного переподключения SMU {attempt} не удалась: {exc}")
        finally:
            if recovery_smu is not None:
                try:
                    recovery_smu.close()
                except Exception:
                    pass

    report(
        "КРИТИЧЕСКИ: приложение не смогло подтвердить отключение выходов SMU. "
        "Немедленно отключите выход прибора вручную."
    )
    return False
