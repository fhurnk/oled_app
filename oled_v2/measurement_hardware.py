"""Select the desktop hardware profile and isolate simulator runs."""

from oled_app.constants import HARDWARE_MODE_REAL, HARDWARE_MODE_SIM, SMU_OSSILA
from oled_app.hardware import effective_com_port
from oled_app.hardware.tonghui import validate_connection
from oled_app.hardware.smu import uses_tonghui
from oled_app.settings import load_app_settings


def hardware_settings(allow_real: bool):
    settings = load_app_settings()
    if not allow_real:
        settings["hardware_mode"] = HARDWARE_MODE_SIM
    if uses_tonghui(settings):
        validate_connection(settings["tonghui"]["address"])
    return settings


def is_real(settings):
    return settings["hardware_mode"] == HARDWARE_MODE_REAL


def hardware_label(settings):
    return settings.get("smu_model", SMU_OSSILA) if is_real(settings) else "Эмулятор"


def configure_run(settings, private_folder, params, log, standalone_id):
    if is_real(settings):
        params.com_port = effective_com_port(settings, log)
        log(f"{hardware_label(settings)}: {params.com_port}")
        return standalone_id
    settings["simulator_config_path"] = str(private_folder / "simulator_config.json")
    params.com_port = "SIM"
    return f"SIM_{standalone_id}"
