# NAJDA hardware (ESP32, Arduino core 3.x)

| Sketch | Goes on | Does |
|---|---|---|
| `najda_beacon/` | the (model) ambulance | broadcasts "NJD" over BLE every second |
| `najda_car_unit/` | a car (or a second board on the table) | hears the beacon and beeps, with no phone and no network |

Arduino IDE → Boards Manager → "esp32 by Espressif" → open the sketch → choose board and port → Upload.
Buzzer on GPIO 25 and GND for the car unit.

**Demo of the network-down mode:** dashboard → 📡 قطع الشبكة, then carry the "ambulance" board past the "car" board: it beeps.

**Only one board or none?** A phone with the free app *nRF Connect* can play the ambulance:
Advertiser → New → Manufacturer data, Company ID `0xFFFF`, data `4E4A4401` → start.
(Phone browsers cannot scan BLE, so the offline path is the car unit, not the web page.)
