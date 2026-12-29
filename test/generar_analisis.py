"""Regenera las gráficas y el informe de los CSV/JSON presentes en test/."""
from pathlib import Path
import csv
import json
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "graficas_analisis"
OUT.mkdir(exist_ok=True)
RESISTORS = {"100R": 100, "1k": 1000, "10k": 10000, "50k": 50000, "70k": 70000, "100k": 100000}


def read_csv(path):
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
        return list(csv.DictReader(f))


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=150, bbox_inches="tight")
    translations = {
        "Consigna (V)": "Setpoint (V)",
        "Error frente a V/R nominal (%)": "Error relative to nominal V/R (%)",
        "R aparente / R nominal": "Apparent / nominal resistance",
        "UVP en history": "UVP in event history",
        "Tensión (V)": "Voltage (V)",
        "Minutos desde primera muestra del gauge": "Minutes since first gauge sample",
        "Corriente (mA)": "Current (mA)",
        "PPK2, consigna": "PPK2, setpoint",
        "Gauge, VCell": "Gauge, VCell",
        "Tensión (V), distinta en cada equipo": "Voltage (V), different for each instrument",
        "Magnitud de descarga (mA)": "Discharge magnitude (mA)",
        "SOC estimado (%)": "Estimated SOC (%)",
        "Corriente PPK2 (mA)": "PPK2 current (mA)",
    }
    for text in fig.findobj(match=matplotlib.text.Text):
        if text.get_text() in translations:
            text.set_text(translations[text.get_text()])
    fig.tight_layout()
    fig.savefig(OUT / (Path(name).stem + "_en.png"), dpi=150, bbox_inches="tight")
    plt.close(fig)


def main():
    plt.style.use("seaborn-v0_8-whitegrid")
    results = []
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for name, resistance in RESISTORS.items():
        folder = ROOT / "test_rload" / name
        rows = read_csv(folder / "barrido_descarga.csv")
        data = json.loads((folder / "barrido_descarga.json").read_text(encoding="utf8"))
        v = np.array([float(r["voltage_mv"]) / 1000 for r in rows])
        i = np.array([float(r["i_avg_ma"]) for r in rows])
        theory = v * 1000 / resistance
        error = (i / theory - 1) * 100
        apparent = v * 1000 / i
        results.append((name, resistance, v, i, error, apparent, data))
        order = np.argsort(v)
        axes[0].plot(v[order], error[order], ".-", label=name)
        axes[1].plot(v[order], apparent[order] / resistance, ".-", label=name)
    axes[0].axhline(0, color="black", linewidth=0.8)
    axes[1].axhline(1, color="black", linewidth=0.8)
    axes[0].set(xlabel="Consigna (V)", ylabel="Error frente a V/R nominal (%)")
    axes[1].set(xlabel="Consigna (V)", ylabel="R aparente / R nominal")
    for ax in axes:
        ax.legend()
    save(fig, "resistencias.png")

    folder = ROOT / "test_lipo"
    data = json.loads((folder / "barrido_descarga.json").read_text(encoding="utf8"))
    rows = read_csv(folder / "barrido_descarga.csv")
    v = np.array([float(r["voltage_mv"]) / 1000 for r in rows])
    i = np.array([float(r["i_avg_ma"]) for r in rows])
    soc = np.array([float(r["soc_percent"]) for r in rows])
    g = read_csv(sorted(folder.glob("graphs*.csv"))[-1])
    t = np.array([float(r["elapsed_s"]) for r in g])
    vc = np.array([float(r["VCell [V]"]) for r in g])
    cur = np.array([float(r["Current [mA]"]) for r in g])
    avg = np.array([float(r["AvgCurrent [mA]"]) for r in g])
    events = read_csv(folder / "history.csv")
    start = datetime.fromisoformat(g[0]["timestamp"])
    uvp = next((datetime.fromisoformat(e["Time"]) for e in events if "+UVP" in e["Value"]), None)
    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    axes[0].plot(t / 60, vc, label="VCell")
    axes[1].plot(t / 60, cur, label="Current")
    axes[1].plot(t / 60, avg, label="AvgCurrent", alpha=.8)
    if uvp:
        for ax in axes:
            ax.axvline((uvp - start).total_seconds() / 60, color="crimson", linestyle="--", label="UVP en history")
    axes[0].set_ylabel("Tensión (V)")
    axes[1].set(xlabel="Minutos desde primera muestra del gauge", ylabel="Corriente (mA)")
    for ax in axes:
        ax.legend()
    save(fig, "gauge_uvp.png")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    axes[0].plot(v, i, ".-", label="PPK2, consigna")
    axes[0].plot(vc, -cur, ".", alpha=.55, label="Gauge, VCell")
    axes[0].set(xlabel="Tensión (V), distinta en cada equipo", ylabel="Magnitud de descarga (mA)")
    axes[0].legend()
    axes[1].plot(soc, i, ".-")
    axes[1].set(xlabel="SOC estimado (%)", ylabel="Corriente PPK2 (mA)")
    save(fig, "lipo_corriente.png")
    q = -np.trapz(cur, t) / 3600 if hasattr(np, "trapz") else -np.trapezoid(cur, t) / 3600
    stamps = [datetime.fromisoformat(r["timestamp"]) for r in g]
    before = max((n for n, s in enumerate(stamps) if uvp and s < uvp), default=None)
    after = next((n for n, s in enumerate(stamps) if uvp and s >= uvp), None)
    low = np.flatnonzero(np.abs(i) < 1)
    cut = next((n for n in low if np.all(np.abs(i[n:]) < 1)), None)
    lines = ["# Análisis de ensayos con hardware real (PPK2)", "",
             "Datos presentes en las carpetas de ensayo.",
             "Gráficas y cifras reproducibles con `python test/generar_analisis.py`.", "",
             "## 1. Cargas resistivas", "",
             "Se compara la corriente media exportada con I = V/R nominal. V es la consigna del PPK2, sin medición de tensión en la carga. R aparente = V/I. El error medio es la media aritmética de los errores porcentuales por punto.", "",
             "| Carga | Puntos | I medida (mA) | R aparente (Ω) | Error medio | Rango de error | Vida integrada (h) |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name, resistance, v0, i0, err, r, d in results:
        lines.append(f"| {name} | {len(v0)} | {i0.min():.4f}–{i0.max():.4f} | {r.min():.1f}–{r.max():.1f} | {err.mean():+.2f}% | {err.min():+.2f}% a {err.max():+.2f}% | {d['life_hours']:.2f} |")
    lines += ["", "![Error y resistencia aparente](graficas_analisis/resistencias.png)", "",
              "Los ensayos se realizaron tras actualizar la aplicación Nordic. No se registró la versión del firmware.", "",
              "La consigna y la resistencia nominal aportan incertidumbre. Para atribuir las diferencias al PPK2 se necesitan medidas independientes de tensión y resistencia.", "",
              "## 2. Ensayo LiPo y gauge", "",
              f"El barrido exporta {len(rows)} puntos, de {v.max():.3f} a {v.min():.3f} V de consigna. El gauge registra {len(g)} muestras durante {t[-1]:.1f} s. Sus tensiones VCell y las consignas PPK2 son distintas. No hay una marca temporal común en el CSV del barrido para sincronizarlos exactamente.", "",
              f"El historial registra UVP y DIS FET desactivado a las {uvp:%H:%M:%S}." if uvp else "No se encontró un evento UVP en el historial.",
              (f"Antes de UVP, a las {stamps[before]:%H:%M:%S}, VCell = {vc[before]:.4f} V y corriente = {cur[before]:.4f} mA. "
               f"En la primera muestra posterior, a las {stamps[after]:%H:%M:%S}, VCell = {vc[after]:.4f} V y corriente = {cur[after]:.4f} mA."
               if before is not None and after is not None else "No hay muestras a ambos lados del evento UVP."),
              (f"En el barrido PPK2, el primer punto con corriente inferior a 1 mA que se mantiene por debajo de ese umbral está en {v[cut]:.3f} V de consigna ({i[cut]:.3f} mA). No se conoce el instante exacto de corte entre niveles."
               if cut is not None else "El barrido no presenta un corte sostenido por debajo de 1 mA."),
              "La tensión VCell puede recuperarse después de desconectar la descarga. Los puntos posteriores a UVP se incluyen en las gráficas y no representan consumo con la carga conectada. La curva PPK2 presenta una discontinuidad alrededor de 3,54–3,56 V. Sin una referencia simultánea de tensión y corriente no puede determinarse su causa.",
              f"La integral trapezoidal del registro del gauge da {q:.2f} mAh de descarga, incluyendo el período posterior a UVP. No representa la capacidad química medida de la celda.", "",
              "![Registro del gauge y UVP](graficas_analisis/gauge_uvp.png)", "",
              "![Corrientes frente a tensión y SOC](graficas_analisis/lipo_corriente.png)", "",
              f"El modelo del JSON estima {data['life_hours']:.2f} h integradas y {data['simple_life_hours']:.2f} h por el método simple, con {data['battery']['rated_capacity_mah']:.0f} mAh nominales. El corte configurado es {data['config']['cutoff_v']:.2f} V. La estimación requiere revisar la cobertura de SOC y el corte efectivo por UVP antes de usarla como autonomía real.",
              "", "Advertencias del barrido: " + "; ".join(w.rstrip(".") for w in data["warnings"]) + ".", "",
              "La comparación de la gráfica se hace por tensión, con frecuencias de muestreo y puntos de medida distintos. El barrido disponible carece de traza temporal detallada, por lo que no se puede fechar el corte del PPK2 con precisión."]
    (ROOT / "analisis.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
