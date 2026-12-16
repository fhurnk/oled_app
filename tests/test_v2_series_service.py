from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from oled_app.constants import CONFIG_FILE, JOURNAL_FILE, PIXELS_SHEET
from oled_v2.series_service import (
    SeriesNotFoundError,
    SeriesService,
    SeriesValidationError,
)


def series_payload(root: Path) -> dict:
    return {
        "root": str(root),
        "deposition_date": "2026-07-31",
        "keyword": "alpha",
        "series_led_color": "green",
        "quarter_bases": {"1": "A", "2": "B", "3": "C", "4": "D"},
        "quarter_descriptions": {
            "1": "reference",
            "2": "transport",
            "3": "emission",
            "4": "control",
        },
    }


class V2SeriesServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name) / "Серии OLED"
        self.root.mkdir()
        self.service = SeriesService(default_root=self.root)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_create_list_open_and_edit_preserve_existing_contracts(self) -> None:
        state = self.service.create_series(series_payload(self.root))
        active = state["active"]

        self.assertIsNotNone(active)
        self.assertEqual(len(active["pixels"]), 48)
        self.assertEqual(active["metrics"]["substrates"], 12)
        self.assertEqual(active["quarters"][0]["code"], "AG")
        folder = Path(active["path"])
        self.assertTrue((folder / CONFIG_FILE).is_file())
        self.assertTrue((folder / JOURNAL_FILE).is_file())

        self.service.close_series()
        listed = self.service.state()
        self.assertEqual(len(listed["recent"]), 1)
        reopened = self.service.open_series(folder)
        self.assertEqual(reopened["active"]["path"], str(folder.resolve()))

        updated_payload = series_payload(self.root)
        updated_payload["keyword"] = "edited"
        updated = self.service.update_active(updated_payload)
        self.assertEqual(updated["active"]["keyword"], "edited")
        self.assertEqual(len(updated["active"]["pixels"]), 48)

    def test_list_orders_by_deposition_not_creation_and_keeps_undated_last(self):
        for name, deposited, created in [
            ("early", "2025-12-31", "31-12-2026 10:00:00"),
            ("latest", "2026-02-01", "01-02-2026 10:00:00"),
            ("legacy", "27.01.2026", "27-01-2026 10:00:00"),
            ("missing", None, "30-12-2026 10:00:00"),
            ("invalid", "2026-02-31", "29-12-2026 10:00:00"),
        ]:
            folder = self.root / name
            folder.mkdir()
            (folder / CONFIG_FILE).write_text(json.dumps({
                "deposition_date": deposited, "created_at": created,
            }), encoding="utf-8")
        rows = self.service.state()["recent"]
        self.assertEqual([row["folder_name"] for row in rows],
                         ["latest", "legacy", "early", "invalid", "missing"])
        self.assertEqual(rows[1]["deposition_date"], "2026-01-27")

    def test_spectrum_queue_supports_pixel_and_substrate_scope(self) -> None:
        state = self.service.create_series(series_payload(self.root))
        first = state["active"]["pixels"][0]["pixel_id"]

        one = self.service.set_spectrum_priority(first, True)
        self.assertEqual(one["queue_update"]["changed"], 1)
        self.assertEqual(one["active"]["metrics"]["spectrum_queue"], 1)

        substrate = self.service.set_spectrum_priority(first, True, "substrate")
        self.assertEqual(substrate["queue_update"]["requested"], 4)
        self.assertEqual(substrate["queue_update"]["changed"], 3)
        self.assertEqual(substrate["active"]["metrics"]["spectrum_queue"], 4)

        cleared = self.service.set_spectrum_priority(first, False, "substrate")
        self.assertEqual(cleared["queue_update"]["changed"], 4)
        self.assertEqual(cleared["active"]["metrics"]["spectrum_queue"], 0)

    def test_camera_session_uses_compatible_tree_and_journals_media(self) -> None:
        active = self.service.create_series(series_payload(self.root))["active"]
        pixel_id = active["pixels"][0]["pixel_id"]
        target = {"series_path": active["path"], "pixel_id": pixel_id}

        context = self.service.create_camera_session(target, "ivl")
        session_dir = Path(context["session_dir"])
        photo = session_dir / f"{pixel_id}_ivl_photo_test.jpg"
        photo.write_bytes(b"jpeg")
        self.service.record_camera_file(context, "photo", photo, "remote.jpg")

        self.assertEqual(session_dir.parts[-6], "04_CAMERA")
        self.assertEqual(session_dir.name, "1")
        state = self.service.state()
        self.assertEqual(state["active"]["history"][-1]["type"], "CAMERA_IVL")
        self.assertEqual(state["active"]["history"][-1]["pixel_id"], pixel_id)
        self.assertIn(photo.name, state["active"]["history"][-1]["file"])

    def test_ivl_queue_starts_at_selected_pixel_and_skips_known_unusable(self) -> None:
        active = self.service.create_series(series_payload(self.root))["active"]
        pixels = active["pixels"]
        start = pixels[1]["pixel_id"]
        burned = pixels[2]["pixel_id"]
        workbook = load_workbook(Path(active["path"]) / JOURNAL_FILE)
        try:
            sheet = workbook[PIXELS_SHEET]
            headers = {cell.value: cell.column for cell in sheet[1]}
            for row in range(2, sheet.max_row + 1):
                if sheet.cell(row, headers["Pixel ID"]).value == burned:
                    sheet.cell(row, headers["Last status"], "BURNED")
                    break
            workbook.save(Path(active["path"]) / JOURNAL_FILE)
        finally:
            workbook.close()

        queue = self.service.ivl_queue_targets({
            "series_path": active["path"],
            "start_pixel": start,
            "skip_nonworking": True,
        })

        self.assertEqual(queue["candidate_count"], 47)
        self.assertEqual(queue["targets"][0]["pixel_id"], start)
        self.assertNotIn(burned, [item["pixel_id"] for item in queue["targets"]])
        self.assertEqual(queue["skipped_pixels"], [burned])

    def test_refresh_builds_thumbnail_and_returns_history(self) -> None:
        state = self.service.create_series(series_payload(self.root))
        pixel_id = state["active"]["pixels"][0]["pixel_id"]
        manager = self.service._active
        assert manager is not None
        workbook_path = manager.series_folder / "measurements" / "ivl-test.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Cycle_1"
        sheet["A1"] = "Cycle 1 | WORKING"
        sheet.append([])
        sheet.append(
            [
                "Voltage OLED / LED measured (V)",
                "Current OLED / LED (mA)",
                "Photodiode current (uA)",
            ]
        )
        sheet.append([0.0, 0.0, 0.0])
        sheet.append([3.0, 1.2, 0.6])
        workbook.save(workbook_path)
        workbook.close()
        manager.journal.update_after_measurement(
            "IVL",
            pixel_id,
            "WORKING",
            workbook_path,
            params={"source": "test"},
            opening_voltage=2.7,
            max_current_mA=1.2,
            max_photo_uA=0.6,
        )

        # Opening an old series need not have pre-generated its previews.
        # Rendering on hover must leave the active-series lock available.
        from oled_app.processing.ivl_preview import create_ivl_thumbnail_from_workbook

        def render_without_blocking_state(source, output):
            completed = threading.Event()
            worker = threading.Thread(target=lambda: (self.service.app_summary(), completed.set()), daemon=True)
            worker.start()
            self.assertTrue(completed.wait(2), "Hover rendering held the series lock")
            worker.join()
            return create_ivl_thumbnail_from_workbook(source, output)

        with patch("oled_v2.series_service.create_ivl_thumbnail_from_workbook", side_effect=render_without_blocking_state) as render:
            thumbnail = self.service.thumbnail_for_pixel(pixel_id)
            self.assertTrue(thumbnail.is_file())
            self.assertEqual(render.call_count, 1)
            self.service.thumbnail_for_pixel(pixel_id)
            self.assertEqual(render.call_count, 1, "A current preview should be reused")
            newer = thumbnail.stat().st_mtime + 2
            os.utime(workbook_path, (newer, newer))
            self.service.thumbnail_for_pixel(pixel_id)
            self.assertEqual(render.call_count, 2, "A changed workbook must refresh its preview")

        refreshed = self.service.refresh_active()
        row = next(item for item in refreshed["active"]["pixels"] if item["pixel_id"] == pixel_id)
        self.assertTrue(row["thumbnail_available"])
        self.assertEqual(refreshed["active"]["metrics"]["history"], 1)
        self.assertEqual(refreshed["active"]["history"][0]["type"], "IVL")
        self.assertTrue(self.service.thumbnail_for_pixel(pixel_id).is_file())

    def test_hover_without_measurement_returns_not_found(self) -> None:
        active = self.service.create_series(series_payload(self.root))["active"]
        with self.assertRaisesRegex(SeriesNotFoundError, "нет файла ВАЯХ"):
            self.service.thumbnail_for_pixel(active["pixels"][0]["pixel_id"])

    def test_invalid_root_and_date_return_operator_facing_errors(self) -> None:
        with self.assertRaises(SeriesNotFoundError):
            self.service.set_root(self.root / "missing")

        payload = series_payload(self.root)
        payload["deposition_date"] = "31.07.2026"
        with self.assertRaisesRegex(SeriesValidationError, "ГГГГ-ММ-ДД"):
            self.service.create_series(payload)

    def test_white_color_and_half_description_scope_are_persisted(self) -> None:
        payload = series_payload(self.root)
        payload["series_led_color"] = "white"
        payload["description_scope"] = "half"
        payload["half_orientation"] = "left_right"
        payload["quarter_descriptions"] = {
            "1": "right",
            "2": "left",
            "3": "will be replaced",
            "4": "will be replaced",
        }

        active = self.service.create_series(payload)["active"]

        self.assertEqual(active["series_led_color"], "white")
        self.assertEqual(active["description_scope"], "half")
        self.assertEqual(active["half_orientation"], "left_right")
        self.assertEqual([item["code"] for item in active["quarters"]], ["AW", "BW", "BW", "AW"])
        self.assertEqual(
            [item["description"] for item in active["quarters"]],
            ["right", "left", "left", "right"],
        )


if __name__ == "__main__":
    unittest.main()
