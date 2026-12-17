#pragma once
#include "Arduino.h"
typedef enum { ESP_PWR_LVL_N12, ESP_PWR_LVL_N9, ESP_PWR_LVL_N6, ESP_PWR_LVL_N3, ESP_PWR_LVL_N0, ESP_PWR_LVL_P3, ESP_PWR_LVL_P6, ESP_PWR_LVL_P9 } esp_power_level_t;
typedef enum { ESP_BLE_PWR_TYPE_ADV = 9, ESP_BLE_PWR_TYPE_SCAN = 10, ESP_BLE_PWR_TYPE_DEFAULT = 11 } esp_ble_power_type_t;
typedef enum { ADV_TYPE_IND, ADV_TYPE_DIRECT_IND_HIGH, ADV_TYPE_SCAN_IND, ADV_TYPE_NONCONN_IND } esp_ble_adv_type_t;
class BLEScanResults { public: int getCount() { return 0; } };
class BLEAdvertisedDevice { public: bool haveManufacturerData() { return true; } String getManufacturerData() { return String(); } int getRSSI() { return 0; } };
class BLEAdvertisedDeviceCallbacks { public: virtual ~BLEAdvertisedDeviceCallbacks() {} virtual void onResult(BLEAdvertisedDevice advertisedDevice) = 0; };
class BLEScan { public:
  void setAdvertisedDeviceCallbacks(BLEAdvertisedDeviceCallbacks*, bool wantDuplicates = false, bool shouldParse = true) {}
  void setActiveScan(bool) {} void setInterval(uint16_t) {} void setWindow(uint16_t) {}
  bool start(uint32_t duration, void (*scanCompleteCB)(BLEScanResults), bool is_continue = false) { return true; }
  void clearResults() {} };
class BLEAdvertisementData { public: void setFlags(uint8_t) {} void setManufacturerData(String) {} };
class BLEAdvertising { public: void setAdvertisementType(esp_ble_adv_type_t) {} void setMinInterval(uint16_t) {} void setMaxInterval(uint16_t) {}
  void setAdvertisementData(BLEAdvertisementData&) {} void start() {} void stop() {} };
class BLEDevice { public: static void init(String) {} static BLEScan* getScan() { static BLEScan s; return &s; }
  static BLEAdvertising* getAdvertising() { static BLEAdvertising a; return &a; }
  static void setPower(esp_power_level_t, esp_ble_power_type_t = ESP_BLE_PWR_TYPE_DEFAULT) {} };
