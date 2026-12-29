"""GUI integration: changing the SOC profile updates battery/sweep fields."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

pytest.importorskip("customtkinter")
import tkinter as tk  # noqa: E402


@pytest.fixture
def app():
    from ui.app import BattLabApp
    from ui.theme import set_language

    try:
        application = BattLabApp(mock=True, theme="dark", window_size=(1200, 800))
    except tk.TclError as exc:
        pytest.skip(f"Tk no disponible: {exc}")
    application.withdraw()
    application._save_ui_settings = lambda: None
    application.update_idletasks()
    yield application
    application.destroy()
    set_language("es")


def _select(app, name: str):
    app.chem_var.set(name)
    app._on_profile_change()
    app.update_idletasks()


def test_profile_change_updates_battery_and_sweep_fields(app):
    assert app.chem_var.get() == "LiIon.csv"
    assert app.capacity_var.get() == "1426.6"
    assert app.cutoff_var.get() == "3.2"
    assert app.vout_var.get() == "3.7"
    assert app.sweep_start_var.get() == "4.1"
    assert app.sweep_end_var.get() == "3.2"

    _select(app, "LiFePO4.csv")
    assert app.capacity_var.get() == "1526"
    assert app.cells_var.get() == "1"
    assert app.cutoff_var.get() == "2.8"
    assert app.vout_var.get() == "3.2"
    assert app.sweep_start_var.get() == "3.6"
    assert app.sweep_end_var.get() == "2.8"
    assert "LiFePO4.csv" in app.bottom_status.cget("text")

    _select(app, "AA_AAA_2.csv")
    assert app.capacity_var.get() == "811.4"
    assert app.cutoff_var.get() == "1.8"
    assert app.vout_var.get() == "3.0"
    assert app.sweep_start_var.get() == "3.15"
    assert app.sweep_end_var.get() == "1.8"


def test_profile_change_overrides_manual_edits_and_resets_cells(app):
    _select(app, "LiIon.csv")
    app.capacity_var.set("9999")
    app.cells_var.set("2")
    app.cutoff_var.set("1.0")
    _select(app, "CR2032.csv")
    assert app.capacity_var.get() == "212.5"
    assert app.cells_var.get() == "1"
    assert app.cutoff_var.get() == "2.4"
    assert app.vout_var.get() == "3.0"
    assert app.sweep_start_var.get() == "3.3"
    assert app.sweep_end_var.get() == "2.4"


def test_manual_cells_change_is_not_overwritten_by_battery_update(app):
    _select(app, "LiIon.csv")
    app.cells_var.set("2")
    app._on_battery_setting_changed()
    app.update_idletasks()
    assert app.cells_var.get() == "2"
    assert app.cutoff_var.get() == "3.2"


def test_profile_and_language_roundtrip_keep_sweep_settings(app):
    _select(app, "NiMH_AA_3.csv")
    if app.lang != "es":
        app._set_language("es")
    app.sweep_speed_var.set("7")
    app.sweep_step_var.set("20")
    app._set_language("en")
    app.update_idletasks()
    assert app.chem_var.get() == "NiMH_AA_3.csv"
    assert app.capacity_var.get() == "1514.7"
    assert app.cutoff_var.get() == "3.0"
    assert app.vout_var.get() == "3.6"
    assert app.sweep_start_var.get() == "3.9"
    assert app.sweep_end_var.get() == "3.0"
    assert app.sweep_speed_var.get() == "7"
    assert app.sweep_step_var.get() == "20"
