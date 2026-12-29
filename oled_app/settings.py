"""Application settings and simulator config defaults."""

from __future__ import annotations

import json
import os
import shutil
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Optional

from .constants import (
    APP_SETTINGS_FILE,
    DEFAULT_ROOT,
    HARDWARE_MODE_SIM,
    RAW_DATA_FOLDER,
    RAW_DATA_POLICY_KEEP_SEPARATE,
    SCRIPT_DIR,
    SIM_CONFIG_FILE,
    SMU_OSSILA,
)


APP_DATA_DIR_ENV = "OLED_APP_DATA_DIR"
APP_DATA_FOLDER = "OLED Measurement App"


def application_data_root(
    *,
    frozen: Optional[bool] = None,
    local_app_data: Optional[str] = None,
) -> Path:
    """Return writable user data for packaged v2 and the project root in source runs."""

    override = os.environ.get(APP_DATA_DIR_ENV)
    if override:
        return Path(override).expanduser().resolve()
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    if not is_frozen:
        return SCRIPT_DIR
    configured = local_app_data if local_app_data is not None else os.environ.get("LOCALAPPDATA")
    base = Path(configured).expanduser() if configured else Path.home() / "AppData" / "Local"
    return (base / APP_DATA_FOLDER).resolve()


APP_DATA_ROOT = application_data_root()

DEFAULT_SIMULATOR_CONFIG: Dict[str, Any] = {
    "active": True,
    "global": {
        "random_seed": 42,
        "current_noise_relative": 0.01,
        "photodiode_noise_uA": 0.01,
        "voltage_noise_V": 0.002,
        "spectrum_noise_relative": 0.008,
    },
    "default_pixel": {
        "mode": "working",
        "turn_on_voltage_V": 2.65,
        "current_at_5V_mA": 6.0,
        "iv_exponent": 2.0,
        "leakage_mA": 0.0005,
        "max_current_mA": 30.0,
        "short_resistance_ohm": 120.0,
        "burnout_voltage_V": None,
        "burnout_after_s": None,
        "photodiode_gain_uA_per_mA": 0.55,
        "degradation_tau_s": None,
        "voltage_drift_V_per_s": 0.0,
        "spectrum": {
            "dark_offset_counts": 120.0,
            "dark_counts_per_s": 250.0,
            "background_counts_per_s": 50.0,
            "counts_per_mA_per_s": 1_200_000.0,
            "saturation_counts": 65535.0,
            "peaks": [
                {"center_nm": 465.0, "fwhm_nm": 42.0, "amplitude": 0.75},
                {"center_nm": 535.0, "fwhm_nm": 70.0, "amplitude": 1.00},
                {"center_nm": 625.0, "fwhm_nm": 85.0, "amplitude": 0.62},
            ],
        },
    },
    "pixels": {
        "Q1_1_1": {"mode": "working", "turn_on_voltage_V": 2.60, "current_at_5V_mA": 6.5, "photodiode_gain_uA_per_mA": 0.60},
        "Q1_1_2": {"mode": "weak", "photodiode_gain_uA_per_mA": 0.05, "spectrum": {"counts_per_mA_per_s": 130_000.0}},
        "Q1_1_3": {"mode": "nonworking", "photodiode_gain_uA_per_mA": 0.0},
        "Q1_1_4": {"mode": "no_contact", "leakage_mA": 0.001},
        "Q1_2_1": {"mode": "working", "burnout_voltage_V": 3.45, "short_resistance_ohm": 80.0},
        "Q1_2_2": {"mode": "working", "degradation_tau_s": 35.0, "voltage_drift_V_per_s": 0.001},
        "Q1_2_3": {
            "mode": "working",
            "turn_on_voltage_V": 2.75,
            "current_at_5V_mA": 5.5,
            "spectrum": {
                "peaks": [
                    {"center_nm": 455.0, "fwhm_nm": 38.0, "amplitude": 0.95},
                    {"center_nm": 540.0, "fwhm_nm": 72.0, "amplitude": 0.90},
                    {"center_nm": 610.0, "fwhm_nm": 92.0, "amplitude": 0.70},
                ]
            },
        },
    },
}

DEFAULT_APP_SETTINGS: Dict[str, Any] = {
    "default_root": str(APP_DATA_ROOT / DEFAULT_ROOT),
    "hardware_mode": HARDWARE_MODE_SIM,
    "com_port": "SIM",
    "auto_com_port": False,
    "smu_model": SMU_OSSILA,
    "ossila_osr": 5,
    "tonghui": {"address": "", "nplc": 0.1, "photodiode_limit_uA": 100.0},
    "simulator_config_path": str(APP_DATA_ROOT / SIM_CONFIG_FILE),
    "camera": {
        "host": "192.168.4.1",
        "port": 8765,
        "request_timeout_s": 8.0,
        "stream_timeout_s": 12.0,
        "auto_connect_wifi": False,
        "wifi_profile": "",
        "wifi_interface": "",
        "wifi_connect_timeout_s": 25.0,
        "restore_previous_wifi": True,
        "download_dir": str(APP_DATA_ROOT / "camera_downloads"),
        "keep_remote_files_after_download": True,
        "combine_stability_telemetry_video": True,
        "crop_width_percent": 100.0,
        "crop_height_percent": 100.0,
        "video_camera_settings": {},
        "photo_quality_settings": {},
        "photo_exposure_settings": {},
    },
    "spectral_calibration": {
        "median_tolerance_percent": 10.0,
        "linear_model_outlier_percent": 50.0,
    },
    "ivl_advanced": {
        "photodiode_bias_V": -5.0,
        "photodiode_range": 4,
        "photodiode_threshold_uA": 0.5,
        "working_confirmation_points": 5,
        "opening_photodiode_threshold_uA": 0.5,
        "opening_confirmation_points": 5,
        "burnout_current_threshold_mA": 10.0,
        "mark_current_limit_as_burnout": False,
        "no_contact_max_led_current_mA": 0.05,
        "burned_confirmation_cycles": 1,
    },
    "spectrum_advanced": {
        "photodiode_bias_V": -5.0,
        "photodiode_range": 4,
        "target_intensity": 40000.0,
        "intensity_min": 20000.0,
        "intensity_max": 55000.0,
        "saturation_level": 60000.0,
        "min_peak_width_nm": 15.0,
        "t_int_initial_s": 0.01,
        "t_int_min_s": 0.001,
        "t_int_max_s": 10.0,
        "reuse_previous_integration_time": True,
        "discard_first_scan_after_tint_change": True,
        "kp": 0.3,
        "ki": 0.05,
        "max_iterations": 20,
        "tolerance": 0.05,
        "peak_search_mode_for_tint": "auto",
        "settle_time_voltage_s": 0.1,
        "settle_time_spectrum_s": 0.05,
        "dark_spectrum_enabled": False,
        "dark_spectrum_scans": 3,
        "baseline_correction_enabled": True,
        "peak_detection_enabled": False,
    },
    "measurement_units": {
        "pixel_area_mm2": 1.0,
        "luminance_red_cd_m2_per_uA": 1.0,
        "luminance_green_cd_m2_per_uA": 1.0,
        "luminance_blue_cd_m2_per_uA": 1.0,
        "luminance_white_cd_m2_per_uA": 1.0,
        "geometric_conversion_coefficient": 1.0,
        "integral_conversion_coefficient": 1.0,
    },
    "raw_data": {
        "policy": RAW_DATA_POLICY_KEEP_SEPARATE,
        "folder_name": RAW_DATA_FOLDER,
    },
    "stability_advanced": {
        "voltage_step_max": 0.02,
        "current_control_kp": 0.01,
        "photodiode_bias_V": -5.0,
        "photodiode_threshold_uA": 0.1,
        "photodiode_range": 4,
    },
    "ui": {
        "last_ivl_graph_mode": "raw",
    },
    "measurement_defaults": {
        "ivl": {
            "sweep_start_V": "0",
            "sweep_end_V": "5",
            "step_V": "0.02",
            "time_per_point_s": "0.01",
            "cycles": "1",
            "delay_between_cycles_s": "1",
            "current_limit_mA": "10",
            "skip_nonworking_pixels": False,
        },
        "spectrum": {
            "voltage_start_V": "2.0",
            "voltage_end_V": "5",
            "voltage_step_V": "0.1",
            "current_limit_mA": "6",
            "led_type": "auto",
            "use_opening_voltage": True,
        },
        "stability": {
            "control_mode": "current",
            "current_setpoint_mA": "3.5",
            "voltage_setpoint_V": "3.5",
            "voltage_limit_V": "5",
            "current_limit_mA": "10",
            "measurement_time_s": "86400",
            "sample_interval_s": "1",
            "autosave_interval_s": "600",
        },
    },
}


def deep_update(base: Dict[str, Any], update: Dict[str, Any]) -> Dict[str, Any]:
    out = deepcopy(base)
    for key, value in (update or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_update(out[key], value)
        else:
            out[key] = value
    return out


def app_settings_path() -> Path:
    return application_data_root() / APP_SETTINGS_FILE


def legacy_app_settings_candidates() -> list[Path]:
    """Find portable settings locations used before installed user-data storage."""

    if not getattr(sys, "frozen", False):
        return []
    candidates = [Path(sys.executable).resolve().parent / APP_SETTINGS_FILE]
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidates.append(Path(bundled).resolve() / APP_SETTINGS_FILE)
    unique: list[Path] = []
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    return unique


def migrate_legacy_app_settings(
    target: Optional[Path] = None,
    candidates: Optional[list[Path]] = None,
) -> Optional[Path]:
    """Copy the first portable settings file once without overwriting user data."""

    destination = Path(target) if target is not None else app_settings_path()
    if destination.exists():
        return None
    for candidate in candidates if candidates is not None else legacy_app_settings_candidates():
        source = Path(candidate)
        if source == destination or not source.is_file():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".migrating")
        try:
            shutil.copy2(source, temporary)
            temporary.replace(destination)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            continue
        return source
    return None


def load_app_settings() -> Dict[str, Any]:
    path = app_settings_path()
    migrate_legacy_app_settings(path)
    settings = deepcopy(DEFAULT_APP_SETTINGS)
    if not path.exists():
        # A partial local file also takes precedence over the shared bench profile.
        path = Path(__file__).parent / "data" / "measurement_profile.json"
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            settings = deep_update(settings, loaded)
        except Exception:
            pass
    return settings


def save_app_settings(settings: Dict[str, Any]) -> None:
    path = app_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)


def ensure_default_sim_config(config_path: Optional[Path] = None) -> Path:
    path = Path(config_path) if config_path else application_data_root() / SIM_CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(DEFAULT_SIMULATOR_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def hardware_mode_label(settings: Dict[str, Any]) -> str:
    return "Эмулятор" if settings.get("hardware_mode") == HARDWARE_MODE_SIM else "Реальное оборудование"
