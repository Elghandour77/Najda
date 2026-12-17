"""EMF link budget for the NAJDA-RF beacon at 2.4 GHz: what range physics allows, before any measurement.

    python rf/tools/link_budget.py            -> tables on screen, rf/docs/figs/link_budget.png, rf/data/link_budget.json

Every number is from a formula below with stated inputs; replace the inputs with measured values as you get them.
"""
import json
import math
from pathlib import Path

import numpy as np

RF = Path(__file__).resolve().parents[1]
C, F = 299_792_458.0, 2.44e9            # middle of the BLE band (advertising channels 2402 / 2426 / 2480 MHz)
LAM = C / F
MU0, EPS0 = 4e-7 * math.pi, 8.854e-12
SENS = -97.0                             # ESP32 BLE 1 Mbit/s receiver sensitivity, dBm (Espressif datasheet)
TX = [-12, -6, 0, 6, 9]                  # ESP32 BLE TX power steps used by the beacon sketch, dBm
G_ANT = 0.0                              # PCB antenna gain, dBi (assumed; the ESP32-WROOM antenna is about 0-2 dBi)
H_TX, H_RX = 2.5, 1.2                    # beacon on the ambulance roof, receiver on a car dashboard, m


def fspl(d):
    """Free-space path loss, dB:  20 log10(4 pi d / lambda)  (Friis)."""
    return 20 * np.log10(4 * math.pi * np.asarray(d, float) / LAM)


def rx_power(d, tx, n=2.0, body=0.0, gains=2 * G_ANT):
    """Log-distance model anchored at 1 m by Friis: Pr = Pt + Gt + Gr - FSPL(1 m) - 10 n log10(d) - L_body."""
    return tx + gains - fspl(1.0) - 10 * n * np.log10(np.asarray(d, float)) - body


def max_range(tx, n, body, margin):
    """Distance at which the mean received power falls to sensitivity + fade margin."""
    budget = tx + 2 * G_ANT - fspl(1.0) - body - (SENS + margin)
    return 10 ** (budget / (10 * n))


def main():
    res = {"f_hz": F, "lambda_m": LAM, "sensitivity_dbm": SENS}
    print(f"f = {F / 1e9:.2f} GHz   wavelength = {LAM * 100:.1f} cm   half-wave dipole = {LAM / 2 * 100:.1f} cm")
    print(f"FSPL: 1 m {float(fspl(1)):.1f} dB, 10 m {float(fspl(10)):.1f} dB, 100 m {float(fspl(100)):.1f} dB (+20 dB per decade)")

    # two-ray ground reflection: beyond the breakpoint the loss grows 40 dB per decade instead of 20
    d_break = 4 * H_TX * H_RX / LAM
    res["two_ray_breakpoint_m"] = round(d_break, 1)
    print(f"two-ray breakpoint 4 h_t h_r / lambda = {d_break:.0f} m  (h_t {H_TX} m, h_r {H_RX} m)")

    # first Fresnel zone: radius at the midpoint; cars between beacon and receiver block part of it
    fres = {d: math.sqrt(LAM * d / 4) for d in (10, 25, 50, 100)}
    res["fresnel_midpoint_radius_m"] = {str(k): round(v, 2) for k, v in fres.items()}
    print("first Fresnel zone radius at mid-path: " + ", ".join(f"{d} m -> {r:.2f} m" for d, r in fres.items()))

    # why the car body is a near-perfect shield and the windows are what let the signal in
    rho, mur = 1.4e-7, 100.0          # mild steel resistivity (ohm m), relative permeability (order of magnitude)
    w = 2 * math.pi * F
    skin_steel = math.sqrt(2 * rho / (w * MU0 * mur))
    skin_al = math.sqrt(2 * 2.65e-8 / (w * MU0))
    er = 6.0                           # window glass relative permittivity
    gamma = (1 - math.sqrt(er)) / (1 + math.sqrt(er))
    glass_loss = -10 * math.log10((1 - gamma ** 2) ** 2)   # two faces, no multiple reflections
    res.update(skin_depth_steel_um=round(skin_steel * 1e6, 2), skin_depth_aluminium_um=round(skin_al * 1e6, 2),
               glass_reflection_coeff=round(gamma, 3), glass_two_face_loss_db=round(glass_loss, 2))
    print(f"skin depth: steel {skin_steel * 1e6:.2f} um, aluminium {skin_al * 1e6:.2f} um (body panels are ~800 um: opaque)")
    print(f"window glass (er = {er:g}): reflection coefficient {gamma:.2f}, two-face loss {glass_loss:.1f} dB; "
          f"windows are many wavelengths wide ({LAM * 100:.0f} cm), so they act as apertures")

    doppler = {v: v / LAM for v in (10, 20, 30)}
    res["doppler_hz"] = {str(k): round(v) for k, v in doppler.items()}
    print("Doppler shift v / lambda: " + ", ".join(f"{v} m/s -> {f:.0f} Hz" for v, f in doppler.items()) +
          " (BLE tolerates +-150 kHz: negligible)")

    # range table
    rows = []
    print("\nmax range (m) where mean RSSI = sensitivity + 10 dB fade margin")
    print("TX dBm | n=2 open | n=2.5 open | n=2 in car (8 dB) | n=2.5 in car (8 dB) | n=3 in car (8 dB)")
    for tx in TX:
        r = [max_range(tx, 2.0, 0, 10), max_range(tx, 2.5, 0, 10), max_range(tx, 2.0, 8, 10),
             max_range(tx, 2.5, 8, 10), max_range(tx, 3.0, 8, 10)]
        rows.append({"tx_dbm": tx, "n2_open": r[0], "n25_open": r[1], "n2_car": r[2], "n25_car": r[3], "n3_car": r[4]})
        print(f"{tx:+6d} | " + " | ".join(f"{x:8.0f}" for x in r))
    res["range_table_m"] = [{k: (round(v) if k != "tx_dbm" else v) for k, v in row.items()} for row in rows]

    # warning time: range minus the 25 m danger zone, divided by the closing speed
    print("\nwarning time before 25 m at +9 dBm, n = 2.5, in car (s):")
    r9 = max_range(9, 2.5, 8, 10)
    warn = {}
    for kmh in (10, 20, 40, 60):
        t = (r9 - 25) / (kmh / 3.6)
        warn[str(kmh)] = round(t, 1)
        print(f"  closing at {kmh} km/h -> {t:.1f} s")
    res["warning_time_s_at_9dbm_n25_car"] = warn
    res["inputs"] = {"tx_dbm": TX, "antenna_gain_dbi": G_ANT, "h_tx_m": H_TX, "h_rx_m": H_RX, "fade_margin_db": 10,
                     "car_body_loss_db": 8, "steel_resistivity": rho, "steel_mur": mur, "glass_er": er}
    (RF / "data").mkdir(exist_ok=True)
    (RF / "data" / "link_budget.json").write_text(json.dumps(res, indent=2))

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    d = np.logspace(0, np.log10(300), 200)
    fig, ax = plt.subplots(figsize=(6.6, 4.2))
    ax.plot(d, rx_power(d, 9, 2.0), c="black", lw=1.6, label="+9 dBm, free space (n = 2)")
    ax.plot(d, rx_power(d, 9, 2.5), c="black", lw=1, ls="--", label="+9 dBm, n = 2.5")
    ax.plot(d, rx_power(d, 9, 2.5, body=8), c="#d33", lw=1.6, label="+9 dBm, n = 2.5, inside a car (8 dB)")
    ax.plot(d, rx_power(d, 0, 2.5, body=8), c="#d33", lw=1, ls=":", label="0 dBm, n = 2.5, inside a car")
    ax.axhline(SENS, c="#666", lw=.9); ax.text(1.1, SENS + 1, "sensitivity -97 dBm", fontsize=8, color="#555")
    ax.axhline(SENS + 10, c="#999", lw=.8, ls=":"); ax.text(1.1, SENS + 11, "+10 dB fade margin", fontsize=8, color="#777")
    ax.axvline(25, c="#e9a400", lw=.8); ax.text(26, -107, "25 m", fontsize=8, color="#a07000")
    ax.axvline(d_break, c="#bbb", lw=.8); ax.text(d_break * 1.03, -107, "two-ray breakpoint", fontsize=8, color="#888")
    ax.set_xscale("log"); ax.set_xlabel("distance (m, log scale)"); ax.set_ylabel("mean received power (dBm)")
    ax.set_ylim(-110, -25); ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    (RF / "docs" / "figs").mkdir(parents=True, exist_ok=True)
    fig.tight_layout(); fig.savefig(RF / "docs" / "figs" / "link_budget.png", dpi=160)
    print("\nsaved rf/docs/figs/link_budget.png and rf/data/link_budget.json")


if __name__ == "__main__":
    main()
