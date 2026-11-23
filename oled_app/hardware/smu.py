"""Shared SMU operations for the modular measurement workflows."""

from __future__ import annotations

import time

from oled_app.constants import HARDWARE_MODE_REAL, SMU_TONGHUI
from oled_app.settings import load_app_settings

from .tonghui import TonghuiTH1992


def uses_tonghui(settings) -> bool:
    return settings.get("hardware_mode") == HARDWARE_MODE_REAL and settings.get("smu_model") == SMU_TONGHUI


def open_smu(address: str, settings=None):
    if uses_tonghui(settings if settings is not None else load_app_settings()):
        return TonghuiTH1992(address)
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
        smu.smu2.set.range(params.photodiode_range, response=0)
        time.sleep(0.05)
        osr = (settings or {}).get("ossila_osr")
        if osr is not None and not isinstance(osr, int):
            raise ValueError("OSR Ossila должен быть целым числом от 1 до 9.")
        if osr is not None and osr not in range(1, 10):
            raise ValueError("OSR Ossila должен быть от 1 до 9.")
        # The simulator has no ADC speed setting.
        if osr is not None and (settings or {}).get("hardware_mode") == HARDWARE_MODE_REAL:
            for index, channel in enumerate((smu.smu1, smu.smu2), 1):
                channel.set.osr(osr, response=0)
                time.sleep(0.05)
                actual = float(channel.get.osr())
                if actual != osr:
                    raise RuntimeError(f"Ossila SMU{index}: прибор вернул OSR {actual:g} вместо {osr}.")
            log(f"Ossila: подтверждён OSR {osr} на обоих каналах.")

    for channel, voltage in ((smu.smu1, 0), (smu.smu2, params.photodiode_bias_V)):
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
