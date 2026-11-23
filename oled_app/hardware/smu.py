"""Shared SMU operations for the modular measurement workflows."""

from __future__ import annotations

import time

from oled_app.constants import HARDWARE_MODE_REAL, SMU_TONGHUI
from oled_app.settings import load_app_settings

from .ossila import open_ossila, read_ossila_setting, set_ossila_setting
from .tonghui import TonghuiTH1992


def uses_tonghui(settings) -> bool:
    return settings.get("hardware_mode") == HARDWARE_MODE_REAL and settings.get("smu_model") == SMU_TONGHUI


def open_smu(address: str, settings=None):
    settings = settings if settings is not None else load_app_settings()
    if uses_tonghui(settings):
        return TonghuiTH1992(address)
    if settings.get("hardware_mode") == HARDWARE_MODE_REAL:
        return open_ossila(address)
    import xtralien

    return xtralien.Device(address)


def start_voltage_measurement(smu, params, settings, log) -> None:
    tonghui = isinstance(smu, TonghuiTH1992)
    if tonghui:
        config = (settings or load_app_settings()).get("tonghui", {})
        nplc = float(config.get("nplc", 0.1))
        smu.configure(params.current_limit_mA, float(config.get("photodiode_limit_uA", 100)), nplc)
        log(f"Tonghui TH1992: CH1 OLED, CH2 фотодиод, 2 провода, NPLC={nplc:g}.")
    else:
        real_ossila = (settings or {}).get("hardware_mode") == HARDWARE_MODE_REAL
        osr = (settings or {}).get("ossila_osr")
        if osr is not None and not isinstance(osr, int):
            raise ValueError("OSR Ossila должен быть целым числом от 1 до 9.")
        if osr is not None and osr not in range(1, 10):
            raise ValueError("OSR Ossila должен быть от 1 до 9.")
        # The simulator has no ADC speed setting.
        if osr is not None and real_ossila:
            current_osr = [read_ossila_setting(smu, index, "osr") for index in (1, 2)]
            if None in current_osr:
                log("Ossila: прошивка ответила Command not found на запрос OSR. "
                    "Измерение продолжится с текущей скоростью прибора.")
            else:
                for index, previous in enumerate(current_osr, 1):
                    if previous != osr:
                        set_ossila_setting(smu, index, "osr", osr)
                log(f"Ossila: подтверждён OSR {osr} на обоих каналах.")
        if real_ossila:
            actual_range = read_ossila_setting(smu, 2, "range")
            if actual_range != params.photodiode_range:
                set_ossila_setting(smu, 2, "range", params.photodiode_range)
        else:
            smu.smu2.set.range(params.photodiode_range, response=0)
            time.sleep(0.05)

    for index, voltage in ((1, 0), (2, params.photodiode_bias_V)):
        # xtralien builds commands by accessor order on a single mutable object.
        channel = getattr(smu, f"smu{index}")
        channel.set.voltage(voltage, response=0)
        if tonghui:
            channel.verify_voltage(voltage)
        else:
            time.sleep(0.05)
    smu.smu1.set.enabled(True, response=0)
    smu.smu2.set.enabled(True, response=0)


def measure_pair(smu):
    if isinstance(smu, TonghuiTH1992):
        return smu.measure_pair()
    return smu.smu1.measure()[0], smu.smu2.measure()[0]


def current_limit_reached(smu, current_mA: float, limit_mA: float) -> bool:
    if isinstance(smu, TonghuiTH1992):
        # Hardware compliance can hold slightly below the requested current.
        return abs(current_mA) >= 0.995 * limit_mA
    return current_mA >= limit_mA
