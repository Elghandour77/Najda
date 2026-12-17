// NAJDA-RF beacon for the emergency vehicle (ESP32, Arduino core 2.x or 3.x).
// Broadcasts a non-connectable BLE advertisement every 20-40 ms on the three advertising channels (2402, 2426, 2480 MHz).
// Manufacturer data: 0xFFFF (test company id) 'N' 'J' 'D' ver type id seq p1m
//   p1m = this beacon's RSSI at 1 m, measured with rf/tools (calibrate.py prints it); sent as its absolute value.
// No byte is ever 0, so the Arduino String carrying it is never cut short.
// Serial 115200 commands: 0..4 = TX power (-12, -6, 0, +6, +9 dBm), s = status.
#include <BLEDevice.h>
#include <BLEAdvertising.h>

#define UNIT_TYPE 1      // 1 = ambulance, 2 = fire truck
#define UNIT_ID   1      // 1..250, different on every vehicle
#define P1M_ABS   59     // -RSSI at 1 m in dBm (59 means -59 dBm). Replace with your calibrated value.
#define LED_PIN   2

static const esp_power_level_t LEVELS[] = {ESP_PWR_LVL_N12, ESP_PWR_LVL_N6, ESP_PWR_LVL_N0, ESP_PWR_LVL_P6, ESP_PWR_LVL_P9};
static const int LEVEL_DBM[] = {-12, -6, 0, 6, 9};
static int power = 4;    // start at +9 dBm (the ESP32 maximum)

BLEAdvertising* adv;
uint8_t seq = 1;

void setPower(int i) {
  power = i;
  BLEDevice::setPower(LEVELS[i], ESP_BLE_PWR_TYPE_ADV);
  BLEDevice::setPower(LEVELS[i], ESP_BLE_PWR_TYPE_DEFAULT);
  Serial.printf("TX power %d dBm\n", LEVEL_DBM[i]);
}

void advertise() {
  BLEAdvertisementData data;
  data.setFlags(0x06);                         // LE general discoverable, BR/EDR not supported
  uint8_t b[] = {0xFF, 0xFF, 'N', 'J', 'D', 2, UNIT_TYPE, UNIT_ID, seq, P1M_ABS};
  String md; for (uint8_t c : b) md += (char)c;
  data.setManufacturerData(md);                // core 2.x: std::string md(b, b + sizeof b)
  adv->stop();
  adv->setAdvertisementData(data);
  adv->start();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  BLEDevice::init("NAJDA-RF");
  setPower(power);
  adv = BLEDevice::getAdvertising();
  adv->setAdvertisementType(ADV_TYPE_NONCONN_IND);   // broadcast only, nobody connects
  adv->setMinInterval(0x20);                         // 0x20 x 0.625 ms = 20 ms
  adv->setMaxInterval(0x40);                         // 40 ms
  advertise();
  Serial.printf("NAJDA-RF beacon: type %d id %d, p1m -%d dBm\n", UNIT_TYPE, UNIT_ID, P1M_ABS);
}

void loop() {
  static uint32_t next = 0;
  if (millis() >= next) {                      // new sequence number once a second (lets the receiver count lost packets)
    next = millis() + 1000;
    seq = seq >= 250 ? 1 : seq + 1;
    advertise();
    digitalWrite(LED_PIN, HIGH);
  }
  if (millis() % 1000 > 150) digitalWrite(LED_PIN, LOW);
  if (Serial.available()) {
    char c = Serial.read();
    if (c >= '0' && c <= '4') setPower(c - '0');
    if (c == 's') Serial.printf("type %d id %d seq %d power %d dBm p1m -%d\n", UNIT_TYPE, UNIT_ID, seq, LEVEL_DBM[power], P1M_ABS);
  }
  delay(10);
}
