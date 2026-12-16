"""IVL measurement workflow for the modular OLED application."""

from __future__ import annotations

import math
import time
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from oled_app.hardware import prepare_hardware_environment, safe_shutdown_smu, shutdown_smu_with_reconnect
from oled_app.hardware.smu import current_limit_reached as at_current_limit
from oled_app.hardware.smu import measure_pair, open_smu, start_voltage_measurement, uses_tonghui
from oled_app.hardware.tonghui import TonghuiConnectionError, TonghuiTH1992
from oled_app.hardware.tonghui_trace import keep_tonghui_trace_on_failure, trace_tonghui
from oled_app.measurements.raw_io import RawCsvWriter, cleanup_raw_files, raw_csv_path
from oled_app.processing.ivl_results import (
    IVL_RAW_HEADERS,
    build_ivl_workbook_from_raw_csv,
    confirmed_burned_cycle,
    describe_ivl_first_measurement as describe_ivl_result,
    final_ivl_status,
    save_ivl_workbook as write_ivl_workbook,
)
from oled_app.processing.ivl_preview import create_ivl_thumbnail, ivl_thumbnail_path
from oled_app.settings import load_app_settings
from oled_app.utils import (
    current_density_mA_cm2,
    luminance_cd_m2_at_voltage,
    now_str,
    safe_filename,
    timestamp_for_file,
)


class MeasurementStopped(Exception):
    """Raised by progress callbacks when a measurement should stop."""


@dataclass
class IVLParams:
    com_port: str = "COM3"
    sweep_start: float = 0.0
    sweep_end: float = 5.0
    sweep_increment: float = 0.02
    sweep_time_per_point: float = 0.01
    num_cycles: int = 1
    delay_between_cycles: float = 1.0
    current_limit_mA: float = 10.0
    photodiode_bias_V: float = -5.0
    photodiode_range: int = 4
    photodiode_threshold_uA: float = 0.5
    working_confirmation_points: int = 5
    opening_photodiode_threshold_uA: float = 0.5
    opening_confirmation_points: int = 5
    burnout_current_threshold_mA: float = 10.0
    mark_current_limit_as_burnout: bool = False
    no_contact_max_led_current_mA: float = 0.05
    burned_confirmation_cycles: int = 1
    pixel_area_mm2: float = 1.0
    luminance_cd_m2_per_uA: float = 1.0
    geometric_coefficient: float = 1.0
    luminance_calibration_model: Optional[Dict[str, Any]] = None

    def as_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


def define_ivl_pixel_status(
    max_photo_uA: float,
    max_led_current_mA: float,
    current_limit_reached: bool,
    params: IVLParams,
    cycle_data: List[Dict[str, Any]],
    *,
    tonghui: bool = False,
) -> Tuple[str, str]:
    light_detected = first_sustained_photodiode_index(
        cycle_data,
        params.photodiode_threshold_uA,
        params.working_confirmation_points,
    ) is not None
    # TH1992 regulates at compliance. Rounding around that current cannot
    # distinguish a dark shunt from a normally emitting pixel.
    if not tonghui and max_led_current_mA >= params.burnout_current_threshold_mA:
        return "BURNED", "Пробой / сгорание по току"
    if light_detected:
        return (
            "WORKING",
            "Рабочий: устойчивый фототок выше порога "
            f"({params.working_confirmation_points} следующих точек)",
        )
    if tonghui and current_limit_reached:
        return "NONWORKING", "Достигнут лимит тока без подтверждённого свечения"
    if max_led_current_mA <= params.no_contact_max_led_current_mA:
        return "NO_CONTACT", "Нет контакта: ток почти нулевой"
    return "NONWORKING", "Нерабочий: ток есть, фототока нет"


def first_sustained_photodiode_index(
    cycle_data: List[Dict[str, Any]],
    threshold_uA: float,
    confirmation_points: int = 0,
) -> Optional[int]:
    """Return the first sustained threshold-crossing row index.

    ``confirmation_points`` is the number of points *after* the candidate that
    must also remain at or above the photodiode-current threshold.
    """

    if threshold_uA < 0:
        raise ValueError("Порог фототока для открытия не может быть отрицательным.")
    if confirmation_points < 0:
        raise ValueError("Количество подтверждающих точек не может быть отрицательным.")

    window_size = int(confirmation_points) + 1
    last_candidate = len(cycle_data) - window_size
    for candidate_idx in range(last_candidate + 1):
        window = cycle_data[candidate_idx : candidate_idx + window_size]
        if all(float(row.get("Photodiode current (uA)", 0.0)) >= threshold_uA for row in window):
            return candidate_idx
    return None


def detect_opening_voltage(
    cycle_data: List[Dict[str, Any]],
    threshold_uA: float,
    confirmation_points: int = 0,
) -> Optional[float]:
    """Return the first threshold crossing confirmed by following points."""

    candidate_idx = first_sustained_photodiode_index(
        cycle_data,
        threshold_uA,
        confirmation_points,
    )
    if candidate_idx is None:
        return None
    row = cycle_data[candidate_idx]
    return float(
        row.get("Voltage OLED / LED measured (V)", row.get("Voltage set (V)", 0))
    )


def describe_ivl_first_measurement(cycles: List[Dict[str, Any]]) -> str:
    return describe_ivl_result(cycles)


def ivl_differential(previous, voltage_V: float, current_mA: float):
    """Return midpoint voltage, differential conductance (mS) and resistance (Ω)."""
    if previous is None:
        return None, None, None
    old_v, old_i = previous
    dv = voltage_V - old_v
    di = current_mA - old_i
    if not all(map(math.isfinite, (dv, di))) or abs(dv) <= 1e-6:
        return None, None, None
    conductance = di / dv
    resistance = 1000 / conductance if abs(di) > 1e-9 else None
    return (old_v + voltage_V) / 2, conductance, resistance


def breakdown_at_current_limit(data, voltage_V, current_mA, photo_uA, photo_threshold_uA):
    if not data:
        return False
    previous = data[-1]
    previous_voltage = abs(previous["Voltage OLED / LED measured (V)"])
    previous_current = abs(previous["Current OLED / LED (mA)"])
    # The light can disappear one point before the current reaches the limit.
    recent_photo = max(row["Photodiode current (uA)"] for row in data[-2:])
    return (
        previous_voltage - abs(voltage_V) >= max(0.1, 0.1 * previous_voltage)
        and abs(current_mA) >= 2 * previous_current
        and recent_photo > 0
        and recent_photo >= photo_threshold_uA
        and photo_uA <= 0.2 * recent_photo
    )


def run_ivl_cycle(
    smu,
    pixel_id: str,
    cycle_number: int,
    params: IVLParams,
    log: Callable[[str], None],
    progress_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None,
    write_raw_row: Optional[Callable[[Dict[str, Any]], None]] = None,
    measurement_started_monotonic: Optional[float] = None,
    app_settings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    log(f"\nВАЯХ {pixel_id}, цикл {cycle_number}: до {params.sweep_end:.3f} В, лимит {params.current_limit_mA:.3f} мА")
    trace_tonghui(f"CYCLE {cycle_number}")

    if not math.isfinite(params.sweep_time_per_point) or params.sweep_time_per_point < 0:
        raise ValueError("Выдержка после установки напряжения должна быть неотрицательной.")
    start_voltage_measurement(smu, params, app_settings, log)
    time.sleep(0.2)

    data: List[Dict[str, Any]] = []
    tonghui = isinstance(smu, TonghuiTH1992)
    current_limit_reached = False
    current_limit_elapsed_s: Optional[float] = None
    current_limit_point: Optional[int] = None
    breakdown_description = None

    voltage_values = np.arange(
        params.sweep_start,
        params.sweep_end + params.sweep_increment / 2,
        params.sweep_increment,
    )
    voltage_values = np.round(voltage_values, 6)

    previous = None
    last_sample_at = None
    first_sample_at = None
    log(f"  Выдержка перед считыванием: {params.sweep_time_per_point:g} с.")
    for idx, set_v in enumerate(voltage_values, start=1):
        trace_tonghui(f"POINT {cycle_number}/{idx} {set_v:g} V")
        smu.smu1.set.voltage(float(set_v), response=0)
        time.sleep(params.sweep_time_per_point)

        try:
            (voltage_led, current_led), (voltage_pd, current_pd) = measure_pair(smu)
        except TimeoutError as exc:
            raise TimeoutError(f"ВАЯХ, точка {idx}/{len(voltage_values)} ({set_v:g} В). {exc}") from exc
        sample_at = time.perf_counter()
        if first_sample_at is None:
            first_sample_at = sample_at
        interval_s = sample_at - last_sample_at if last_sample_at is not None else None
        last_sample_at = sample_at
        current_led_mA = current_led * 1000.0
        current_pd_uA = -current_pd * 1_000_000.0
        date_time = now_str()
        measurement_elapsed_s = (
            time.monotonic() - measurement_started_monotonic
            if measurement_started_monotonic is not None
            else 0.0
        )

        limit_hit = at_current_limit(smu, current_led_mA, params.current_limit_mA)
        if limit_hit:
            smu.smu1.set.voltage(0, response=0)
            if breakdown_at_current_limit(
                data, voltage_led, current_led_mA, current_pd_uA, params.photodiode_threshold_uA
            ) and (not tonghui or first_sustained_photodiode_index(
                data, params.photodiode_threshold_uA, params.working_confirmation_points
            ) is not None):
                breakdown_description = (
                    f"Признаки пробоя: при заданных {set_v:g} В напряжение упало до "
                    f"{voltage_led:.3f} В, ток достиг {current_led_mA:.3f} мА, свечение пропало."
                )
        midpoint, conductance, resistance = ivl_differential(
            previous if not limit_hit else None, voltage_led, current_led_mA
        )
        previous = voltage_led, current_led_mA
        point_row = {
            "Point": idx,
            "Voltage set (V)": float(set_v),
            "Voltage OLED / LED measured (V)": float(voltage_led),
            "Current OLED / LED (mA)": float(current_led_mA),
            "Current density (mA/cm^2)": current_density_mA_cm2(current_led_mA, params.pixel_area_mm2),
            "Voltage photodiode measured (V)": float(voltage_pd),
            "Photodiode current (uA)": float(current_pd_uA),
            "Luminance (cd/m^2)": luminance_cd_m2_at_voltage(
                current_pd_uA,
                params.luminance_cd_m2_per_uA,
                set_v,
                params.luminance_calibration_model,
            ),
            "Measurement time (s)": float(measurement_elapsed_s),
            "Point interval (s)": interval_s,
            "Differential voltage (V)": midpoint,
            "dI/dV (mS)": conductance,
            "dV/dI (Ohm)": resistance,
        }
        if write_raw_row is not None:
            write_raw_row(
                {
                    "cycle": cycle_number,
                    "point": idx,
                    "date_time": date_time,
                    "elapsed_s": float(measurement_elapsed_s),
                    "voltage_set_V": float(set_v),
                    "voltage_led_measured_V": float(voltage_led),
                    "current_led_A": float(current_led),
                    "voltage_photodiode_measured_V": float(voltage_pd),
                    "current_photodiode_A": float(current_pd),
                    "current_led_mA": float(current_led_mA),
                    "current_photodiode_uA": float(current_pd_uA),
                    "point_interval_s": interval_s,
                    "differential_voltage_V": midpoint,
                    "dI_dV_mS": conductance,
                    "dV_dI_ohm": resistance,
                    "excluded_reason": "breakdown_at_current_limit" if breakdown_description else "",
                }
            )
        if not breakdown_description:
            data.append(point_row)
            if progress_callback is not None:
                progress_callback(cycle_number, point_row)

        if idx == 1 or idx % 25 == 0:
            log(f"  {idx}/{len(voltage_values)}: V={voltage_led:.3f} В, I={current_led_mA:.3f} мА, PD={current_pd_uA:.3f} мкА")

        if limit_hit:
            current_limit_reached = True
            current_limit_elapsed_s = float(measurement_elapsed_s)
            current_limit_point = idx
            log(f"  Остановка по току: измерено {current_led_mA:.3f} мА, предел {params.current_limit_mA:.3f} мА.")
            break

    if not safe_shutdown_smu(smu):
        raise RuntimeError("Не удалось подтвердить выключение SMU после цикла ВАЯХ.")
    samples = len(data) + int(breakdown_description is not None)
    if samples > 1:
        mean_interval = (last_sample_at - first_sample_at) / (samples - 1)
        log(f"  Фактический средний интервал: {mean_interval:.4f} с/точку.")

    max_photo = max([row["Photodiode current (uA)"] for row in data], default=0.0)
    max_current = max([row["Current OLED / LED (mA)"] for row in data], default=0.0)
    status, status_desc = define_ivl_pixel_status(
        max_photo,
        max_current,
        current_limit_reached,
        params,
        data,
        tonghui=tonghui,
    )
    if breakdown_description:
        status, status_desc = "BURNED", breakdown_description
        max_current = max(max_current, abs(current_led_mA))
        log(f"  {breakdown_description} Точка исключена из графиков.")
    opening = detect_opening_voltage(
        data,
        params.opening_photodiode_threshold_uA,
        params.opening_confirmation_points,
    )

    log(f"  Цикл {cycle_number}: статус {status}, max I={max_current:.3f} мА, max PD={max_photo:.3f} мкА")
    return {
        "cycle": cycle_number,
        "status": status,
        "status_desc": status_desc,
        "current_limit_reached": current_limit_reached,
        "current_limit_elapsed_s": current_limit_elapsed_s,
        "current_limit_point": current_limit_point,
        "max_photo_uA": max_photo,
        "max_current_mA": max_current,
        "opening_voltage": opening,
        "data": data,
    }


def save_ivl_workbook(pixel_id: str, output_dir: Path, params: IVLParams, cycles: List[Dict[str, Any]]) -> Path:
    filename = output_dir / f"IVL_{safe_filename(pixel_id)}_{timestamp_for_file()}.xlsx"
    return write_ivl_workbook(pixel_id, filename, params, cycles)


def ivl_tonghui_trace(raw_file, params, settings, log):
    settings = settings if settings is not None else load_app_settings()
    if not uses_tonghui(settings):
        return nullcontext()
    tonghui = settings.get("tonghui", {})
    details = (
        f"Address {params.com_port}, NPLC {tonghui.get('nplc', 0.1)}, CH2 bias {params.photodiode_bias_V:g} V\n"
        f"CH1 limit {params.current_limit_mA:g} mA, CH2 limit {tonghui.get('photodiode_limit_uA', 100)} uA\n"
        f"Sweep {params.sweep_start:g}–{params.sweep_end:g} V, step {params.sweep_increment:g} V, "
        f"dwell {params.sweep_time_per_point:g} s, requested cycles {params.num_cycles}\n"
    )
    return keep_tonghui_trace_on_failure(raw_file, details, log)


def acquire_ivl_cycles(
    pixel_id, params, settings, log, raw_writer, started, *, progress_callback=None,
    retry_cycle=None, stopped=None, wait=time.sleep, report_shutdown=None,
):
    cycles = []
    cycles_to_run = max(1, int(params.num_cycles))
    confirmations_left = max(0, int(params.burned_confirmation_cycles))

    def confirm_shutdown(smu):
        confirmed = shutdown_smu_with_reconnect(smu, params.com_port, log=log)
        if report_shutdown is not None:
            report_shutdown(confirmed)
        if not confirmed:
            raise RuntimeError("Не удалось подтвердить выключение SMU. Отключите выходы на приборе вручную.")

    with ExitStack() as connection:
        smu = connection.enter_context(open_smu(params.com_port, settings))
        try:
            cycle_number = 1
            while cycle_number <= cycles_to_run:
                checkpoint = raw_writer.checkpoint() if retry_cycle is not None else None
                retry_rows = None
                while True:
                    if stopped is not None and stopped():
                        raise MeasurementStopped("Измерение остановлено пользователем")
                    if smu is None:
                        try:
                            smu = connection.enter_context(open_smu(params.com_port, settings))
                        except OSError as exc:
                            if not retry_cycle(cycle_number, exc):
                                raise MeasurementStopped("Повтор цикла отменён пользователем") from exc
                            continue
                    if report_shutdown is not None:
                        report_shutdown(None)
                    try:
                        cycle = run_ivl_cycle(
                            smu, pixel_id, cycle_number, params, log,
                            progress_callback=progress_callback,
                            write_raw_row=raw_writer.writerow if retry_rows is None else retry_rows.append,
                            measurement_started_monotonic=started, app_settings=settings,
                        )
                    except TonghuiConnectionError as exc:
                        if retry_cycle is None:
                            raise
                        failed_device, smu = smu, None
                        confirm_shutdown(failed_device)
                        connection.close()
                        log(f"ВАЯХ {pixel_id}, цикл {cycle_number}: {exc}")
                        if not retry_cycle(cycle_number, exc):
                            raise MeasurementStopped("Повтор цикла отменён пользователем") from exc
                        retry_rows = []
                        continue
                    break

                if report_shutdown is not None:
                    report_shutdown(True)
                if retry_rows is not None:
                    raw_writer.replace_tail(checkpoint, retry_rows)
                    log(f"ВАЯХ {pixel_id}: повтор цикла {cycle_number} сохранён.")
                if (isinstance(smu, TonghuiTH1992) and cycles and cycles[-1]["status"] == "WORKING"
                        and cycle["status"] == "NONWORKING" and cycle["current_limit_reached"]):
                    cycle["status"] = "BURNED"
                    cycle["status_desc"] = "После рабочего цикла достигнут лимит тока без свечения"
                    log(cycle["status_desc"])
                cycles.append(cycle)
                if cycle["status"] == "BURNED" and confirmations_left > 0:
                    confirmations_left -= 1
                    cycles_to_run = max(cycles_to_run, cycle_number + 1)
                    log("BURNED: запускается дополнительный подтверждающий цикл.")
                elif cycle["status"] in {"BURNED", "NO_CONTACT", "NONWORKING"}:
                    break
                if cycle_number < cycles_to_run and wait(params.delay_between_cycles):
                    raise MeasurementStopped("Измерение остановлено пользователем")
                cycle_number += 1
        except BaseException:
            if smu is not None:
                confirm_shutdown(smu)
            raise
        else:
            if report_shutdown is not None:
                confirm_shutdown(smu)
    return cycles


def run_ivl_measurement(
    pixel_id: str,
    output_dir: Path,
    params: IVLParams,
    log: Callable[[str], None],
    app_settings: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None,
    measurement_started_monotonic: Optional[float] = None,
    retry_cycle: Optional[Callable[[int, OSError], bool]] = None,
) -> Dict[str, Any]:
    prepare_hardware_environment(pixel_id, app_settings, log)

    measurement_timestamp = timestamp_for_file()
    file_stem = f"IVL_{safe_filename(pixel_id)}_{measurement_timestamp}"
    filename = output_dir / f"{file_stem}.xlsx"
    raw_file = raw_csv_path(output_dir, f"{file_stem}_raw.csv", app_settings)
    log(f"Raw CSV ВАЯХ: {raw_file}")

    measurement_started_monotonic = measurement_started_monotonic or time.monotonic()
    with ivl_tonghui_trace(raw_file, params, app_settings, log), RawCsvWriter(raw_file, IVL_RAW_HEADERS) as raw_writer:
        cycles = acquire_ivl_cycles(
            pixel_id, params, app_settings, log, raw_writer, measurement_started_monotonic,
            progress_callback=progress_callback, retry_cycle=retry_cycle,
        )

    filename = build_ivl_workbook_from_raw_csv(raw_file, filename, pixel_id, params, cycles)
    thumbnail = create_ivl_thumbnail(
        ivl_thumbnail_path(filename, pixel_id),
        cycles,
    )
    kept_raw_files = cleanup_raw_files([raw_file], app_settings, log)
    best_opening = next((cycle.get("opening_voltage") for cycle in cycles if cycle.get("opening_voltage") is not None), None)
    max_current = max([cycle["max_current_mA"] for cycle in cycles], default=0.0)
    max_photo = max([cycle["max_photo_uA"] for cycle in cycles], default=0.0)
    ivl_diagnosis = describe_ivl_first_measurement(cycles)
    burned_cycle = confirmed_burned_cycle(cycles)
    final_status = final_ivl_status(cycles)
    events = []
    for cycle_result in cycles:
        event_time = cycle_result.get("current_limit_elapsed_s")
        if event_time is not None:
            events.append(
                {
                    "event": "current_limit_or_breakdown",
                    "label": "Лимит тока / возможный пробой или шунт",
                    "measurement_time_s": float(event_time),
                    "cycle": int(cycle_result.get("cycle") or 1),
                    "point": int(cycle_result.get("current_limit_point") or 0),
                }
            )
    return {
        "file": filename,
        "thumbnail": thumbnail,
        "raw_file": kept_raw_files[0] if kept_raw_files else None,
        "status": final_status,
        "opening_voltage": best_opening,
        "max_current_mA": max_current,
        "max_photo_uA": max_photo,
        "ivl_diagnosis": ivl_diagnosis,
        "burned_cycle": burned_cycle,
        "first_cycle_status": cycles[0]["status"] if cycles else "FAILED",
        "events": events,
    }
