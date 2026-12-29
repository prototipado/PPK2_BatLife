"""Capture the calibration dialog from the real GUI using the simulated PPK2.

Run on an interactive Windows desktop with `python docs/capture_calibration.py`.
"""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ui.demo import enable_dpi_awareness

enable_dpi_awareness()

from PIL import ImageGrab
from ui.app import BattLabApp
from core.ppk2_driver import FakePPK2

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, default=ROOT / 'docs' / 'img')
out = parser.parse_args().out.resolve()
out.mkdir(parents=True, exist_ok=True)
app = BattLabApp(mock=True, theme='dark', window_size=(1100, 720),
                 ppk2=FakePPK2(model='resistive', resistance_ohm=100000))
errors = []


def snapshot(number):
    win = app._calibration_window
    win.lift()
    win.attributes('-topmost', True)
    win.update_idletasks()
    image = ImageGrab.grab(window=win.winfo_id())
    image.save(out / f'fig_{number}.png')
    image.save(out / f'fig_{number}_anotada.png')


def capture():
    try:
        snapshot(31)
        app._calibration_window.values[3].set(1.05)
        app._calibration_window.save()
        app.after(700, finish)
    except Exception as exc:
        errors.append(exc)
        app.destroy()


def finish():
    try:
        snapshot(32)
        win = app._calibration_window
        win.resistance.insert(0, '100000')
        win.voltage.insert(0, '3.7')
        win.start_measure()
        app.after(3500, finish_measure)
    except Exception as exc:
        errors.append(exc)
        app.destroy()


def finish_measure():
    try:
        snapshot(33)
    except Exception as exc:
        errors.append(exc)
    finally:
        app.destroy()


def start():
    app._toggle_connect()
    app.vout_var.set('3.7')
    app._output_on()
    app._show_calibration()
    app.after(900, capture)


app.after(900, start)
app.mainloop()
if errors:
    raise RuntimeError(errors)
print('Capturas de calibración guardadas en', out)
