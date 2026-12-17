// NAJDA-RF beacon for the emergency vehicle (ESP32 family, Arduino core 3.x).
//
// LONG_RANGE 0: classic BLE advert (any ESP32), every 20-40 ms on channels 37/38/39 (2402/2426/2480 MHz).
// LONG_RANGE 1: BLE 5 Coded PHY (S8, 125 kbit/s) for several times the range. Needs ESP32-C3, ESP32-S3 or ESP32-C6,
//               and a car unit built with LONG_RANGE 1 too.
//
// Advert content (30 bytes, no flags: the advert is non-connectable):
//   NAJDA service UUID 6e6a6461-0001-4b0a-9c1e-2d5e7a9b3c41  -> iPhones can find it while in the background
//   manufacturer data 0xFFFF 'N' 'J' 'D' ver type id seq p1m  -> p1m = this beacon's RSSI at 1 m (from calibration)
// Serial 115200 commands: 0..4 = TX power (-12, -6, 0, +6, +9 dBm), s = status.
#define LONG_RANGE 0
#define UNIT_TYPE 1      // 1 = ambulance, 2 = fire truck
#define UNIT_ID   1      // 1..250, different on every vehicle
#define P1M_ABS   59     // -RSSI at 1 m in dBm (59 means -59 dBm). Replace with your calibrated value.
#define LED_PIN   2      // on-board LED on most DevKits (ESP32-C3 SuperMini: 8, ESP32-S3 DevKitC: 48 is an RGB pixel)

#include <BLEDevice.h>
#include <BLEAdvertising.h>
#if LONG_RANGE && !defined(SOC_BLE_50_SUPPORTED)
#error "LONG_RANGE 1 needs a BLE 5 chip: ESP32-C3, ESP32-S3 or ESP32-C6"
#endif

#if !LONG_RANGE
static const char* SERVICE_UUID = "6e6a6461-0001-4b0a-9c1e-2d5e7a9b3c41";
#endif
static const uint8_t SERVICE_UUID_LE[16] = {0x41, 0x3c, 0x9b, 0x7a, 0x5e, 0x2d, 0x1e, 0x9c,
                                            0x0a, 0x4b, 0x01, 0x00, 0x61, 0x64, 0x6a, 0x6e};
static const esp_power_level_t LEVELS[] = {ESP_PWR_LVL_N12, ESP_PWR_LVL_N6, ESP_PWR_LVL_N0, ESP_PWR_LVL_P6, ESP_PWR_LVL_P9};
static const int LEVEL_DBM[] = {-12, -6, 0, 6, 9};
static int power = 4;    // start at +9 dBm, the maximum of these chips
static uint8_t seq = 1;

#if LONG_RANGE
BLEMultiAdvertising multi(1);
#else
BLEAdvertising* adv;
#endif

#if LONG_RANGE
// Raw advertising data: service UUID (18 bytes) + manufacturer data (12 bytes) = 30 of the 31 allowed.
static int buildRaw(uint8_t* out) {
  int n = 0;
  out[n++] = 17; out[n++] = 0x07;                                    // complete list of 128-bit service UUIDs
  memcpy(out + n, SERVICE_UUID_LE, 16); n += 16;
  const uint8_t md[] = {0xFF, 0xFF, 'N', 'J', 'D', 2, UNIT_TYPE, UNIT_ID, seq, P1M_ABS};
  out[n++] = 1 + sizeof md; out[n++] = 0xFF;                         // manufacturer specific data
  memcpy(out + n, md, sizeof md); n += sizeof md;
  return n;
}
#endif

void setPower(int i) {
  power = i;
  BLEDevice::setPower(LEVELS[i], ESP_BLE_PWR_TYPE_ADV);
  BLEDevice::setPower(LEVELS[i], ESP_BLE_PWR_TYPE_DEFAULT);
  Serial.printf("TX power %d dBm\n", LEVEL_DBM[i]);
}

void advertise() {
#if LONG_RANGE
  uint8_t raw[31]; int n = buildRaw(raw);
  multi.setAdvertisingData(0, n, raw);                 // updating the data keeps the set running
#else
  BLEAdvertisementData data;                           // no flags: the advert is non-connectable
  data.setCompleteServices(BLEUUID(SERVICE_UUID));
  uint8_t md[] = {0xFF, 0xFF, 'N', 'J', 'D', 2, UNIT_TYPE, UNIT_ID, seq, P1M_ABS};
  String s; for (uint8_t c : md) s += (char)c;          // no byte is 0, so the String keeps all of it
  data.setManufacturerData(s);
  adv->stop();
  adv->setAdvertisementData(data);
  adv->start();
#endif
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  BLEDevice::init("NAJDA-RF");
  setPower(power);
#if LONG_RANGE
  esp_ble_gap_ext_adv_params_t p = {};
  p.type = ESP_BLE_GAP_SET_EXT_ADV_PROP_NONCONN_NONSCANNABLE_UNDIRECTED;
  p.interval_min = 0x30;                     // 0x30 x 0.625 ms = 30 ms
  p.interval_max = 0x40;                     // 40 ms
  p.channel_map = ADV_CHNL_ALL;
  p.own_addr_type = BLE_ADDR_TYPE_RANDOM;
  p.filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;
  p.tx_power = 9;
  p.primary_phy = ESP_BLE_GAP_PHY_CODED;     // long range on the primary advertising channels too
  p.max_skip = 0;
  p.secondary_phy = ESP_BLE_GAP_PHY_CODED;
  p.sid = 0;
  p.scan_req_notif = false;
  uint8_t addr[6] = {0xC0, 0xDE, 0x52, 0x00, UNIT_TYPE, UNIT_ID};   // random static address (top bits 11)
  multi.setAdvertisingParams(0, &p);
  multi.setInstanceAddress(0, addr);
  multi.setDuration(0);
  advertise();
  multi.start();
#else
  adv = BLEDevice::getAdvertising();
  adv->setAdvertisementType(ADV_TYPE_NONCONN_IND);   // broadcast only, nobody connects
  adv->setMinInterval(0x20);                         // 0x20 x 0.625 ms = 20 ms
  adv->setMaxInterval(0x40);                         // 40 ms
  advertise();
#endif
  Serial.printf("NAJDA-RF beacon%s: type %d id %d, p1m -%d dBm\n", LONG_RANGE ? " (long range)" : "", UNIT_TYPE, UNIT_ID, P1M_ABS);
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
    if (c == 's') Serial.printf("type %d id %d seq %d power %d dBm p1m -%d%s\n", UNIT_TYPE, UNIT_ID, seq, LEVEL_DBM[power],
                                P1M_ABS, LONG_RANGE ? " long range" : "");
  }
  delay(10);
}
