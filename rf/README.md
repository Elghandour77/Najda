# NAJDA-RF: offline proximity warning from emergency vehicles

The part of NAJDA that still works when there is no network: a BLE beacon on the ambulance or fire truck, and a
small unit inside each car that hears it, judges how close it is and whether it is approaching, and beeps.
No phone, no internet and no server are needed.

```
 emergency vehicle                                car
 ┌─────────────────────┐   BLE adverts, 2.4 GHz   ┌───────────────────────────────────────────────┐
 │ ESP32 beacon        │ ───────────────────────► │ ESP32 car unit                                │
 │ +9 dBm, every       │   type · id · seq ·       │ RSSI → Kalman (level + trend) → 6 features →  │
 │ 20–40 ms            │   own power at 1 m        │ decision tree → SAFE / CAUTION / DANGER → beep │
 └─────────────────────┘                          └───────────────────────────────────────────────┘
```

| Part | Where | What it does |
|---|---|---|
| Beacon firmware | `firmware/najda_rf_beacon/` | Non-connectable BLE advert every 20–40 ms on channels 37/38/39; payload carries vehicle type, id, sequence number and the beacon's own calibrated RSSI at 1 m, plus the NAJDA service UUID `6e6a6461-0001-4b0a-9c1e-2d5e7a9b3c41` so iPhones can find it in the background. TX power selectable from serial (−12 to +9 dBm). `LONG_RANGE 1` switches to BLE 5 Coded PHY on ESP32-C3/S3/C6. |
| Car-unit firmware | `firmware/najda_rf_car/` (also accepts phone beacons named `NJD-A1`; `LONG_RANGE 1` = extended scan on 1M and Coded PHY) | Continuous passive scan; per vehicle a 2-state Kalman filter (RSSI level and dB/s trend), a 2 s feature window, the trained tree, and confirmation (2 decisions to raise, 6 to lower). Buzzer and LEDs. Logs CSV on serial. |
| Core logic | `firmware/najda_rf_car/najda_rf.h` | Everything except radio calls, so it is unit-tested on a PC (`firmware/test/`) and compiled into the ML tools. |
| Measurement tools | `tools/` | `rf_logger.py` records the car unit's serial output; `calibrate.py` fits the path-loss model and writes it into the firmware; `link_budget.py` computes the range physics allows. |
| Dashboard | `web/dashboard/` | Arabic control room for testing and demos: live view (ESP32 over USB, laptop Bluetooth, Android Bluetooth or simulation) with satellite map, range calculator, in-browser calibration, pass-by trial analysis, the model, and the product roadmap. Online at https://elghandour77.github.io/Najda/rf/dashboard/ ; served locally by `laptop_car_unit.bat`. |
| Laptop car unit | `tools/laptop_car_unit.py` | A Windows/Linux/macOS laptop as the in-car unit (Bluetooth via `bleak`), same logic, beeps, pops an always-on-top Arabic alert (`tools/alert_popup.py`, `--no-popup` to turn off), and feeds the dashboard. |
| Phone in-car unit | `web/` | The same logic and tree in JavaScript (`najda_rf.js`, `model.js` written by `train.py`), so an Android phone in Chrome can be the car unit: https://elghandour77.github.io/Najda/rf/ . Needs `chrome://flags/#enable-experimental-web-platform-features`; has a no-Bluetooth demo. `test_parity.mjs` checks it against the C++. |
| ML | `ml/` | `sim.py` simulates the radio channel; `train.py` trains the tree on features computed by the firmware's own code and exports it to `model.h`; `tradeoff.py` compares it with two non-learned baselines. |

## Design in numbers (`tools/link_budget.py`)

- 2.44 GHz, wavelength 12.3 cm. Free-space path loss 40.2 dB at 1 m, +20 dB per decade.
- ESP32 at +9 dBm, receiver inside a car (assumed 8 dB body loss), path-loss exponent 2.5, 10 dB fade margin:
  mean range about **82 m**. That gives **5 s** of warning before 25 m at a closing speed of 40 km/h, 3.4 s at 60 km/h.
- The car body is steel 0.8 mm thick against a skin depth of 0.38 µm, so the signal enters through the windows
  (glass with εr ≈ 6 costs about 1.7 dB); tinted metallised film costs much more, which is why body loss must be measured.
- Two-ray breakpoint (roof 2.5 m, dashboard 1.2 m): about 98 m, beyond which loss grows 40 dB per decade.
- Doppler at 30 m/s is 244 Hz, negligible for BLE.

## Results so far (simulation, before field measurements)

500 test runs, mostly an emergency vehicle overtaking a car at 5–60 km/h faster, with random path-loss exponent
(1.9–3.0), car-body loss (0–12 dB), shadowing (3–7 dB) and Rician fading. All numbers come from the firmware's code
compiled for the PC.

| System | Overtakes warned before 25 m | Median warning lead | Needless alarms* |
|---|---|---|---|
| Decision tree (on the ESP32) | **55.5 %** | 4.0 s | **7.3 %** |
| Physics rule (path-loss distance, no learning) | 77.0 % | 5.8 s | 20.7 % |
| Plain RSSI threshold (the first NAJDA sketch) | 48.1 % | 3.5 s | 9.5 % |
| What the radio allowed (enough packets before 25 m) | 85.8 % | | |

\* share of time an alarm sounds while the vehicle is over 60 m away and not coming.

The tree is the best of the three at low alarm rates; `docs/figs/tradeoff.png` shows each system across its whole
sensitivity range. What limits all three is the uncertainty in how much a given car body and antenna lose. When the
simulation is narrowed to one measured set-up (`train.py --calib`), the same pipeline warned before 25 m in 93.5 % of
runs with 1 % needless alarms. That is why the next step is measurement.

## How to run

```
pip install -r rf/requirements.txt
python rf/tools/link_budget.py                         # physics, no hardware
python rf/ml/train.py                                  # train and write firmware/najda_rf_car/model.h
python rf/ml/tradeoff.py                               # comparison figure
g++ -std=c++17 -I rf/firmware/najda_rf_car rf/firmware/test/test_core.cpp -o t && ./t   # core unit tests
```

With the boards (step by step in `docs/TEAM_GUIDE_AR.md`):

1. Flash `najda_rf_beacon` on one ESP32 and `najda_rf_car` on the other (Arduino IDE, "esp32 by Espressif" 3.x).
2. Static runs outdoors at 1, 2, 5, 10, 20, 30, 50, 80 m, then 5, 10, 20, 30 m with the receiver in a closed car:
   `python rf/tools/rf_logger.py --port COM5 --distance 10` (add `--incar` inside the car).
3. `python rf/tools/calibrate.py` fits P1m, n, σ and the car-body loss and writes them into `rf_config.h`.
4. `python rf/ml/train.py --calib rf/data/calib.json` retrains for your hardware; flash the car unit again.
5. Pass-by runs to check it: `python rf/tools/rf_logger.py --port COM5 --passby --speed 4.2` (Enter when it passes).

## Limits

- The `LONG_RANGE` build uses the BLE 5 API of the Bluedroid stack (`BLEMultiAdvertising`, extended scan) and is untested on hardware.
- Not yet compiled against the real ESP32 core here (its download servers were unreachable); the sketches compile
  against stubs with the same API and the core logic passes unit tests. First flash will tell.
- Results above are simulated. The channel model's parameters are typical values, not measurements, until step 3.
- One-dimensional road geometry; no multi-lane blocking by trucks, which costs extra loss when they cut the Fresnel zone
  (radius about 1.2 m at 50 m).
- Payload is not authenticated: anyone with an ESP32 could imitate a beacon. A deployed version needs signed adverts.
