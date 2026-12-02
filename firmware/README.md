# NAJDA beacon (ESP32)

1. Arduino IDE → Boards Manager → install "esp32 by Espressif" (3.x).
2. Open `najda_beacon/najda_beacon.ino`, choose your ESP32 board and port, Upload.
3. Power it from a power bank and tape it on the model ambulance.

**No ESP32?** Use a second Android phone with the free app *nRF Connect*: Advertiser → New → Add record →
Manufacturer data, Company ID `0xFFFF`, data `4E4A4401` → start. Same effect for the demo.
