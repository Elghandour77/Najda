#pragma once
#include "Arduino.h"
typedef enum { ESP_PWR_LVL_N12, ESP_PWR_LVL_N9, ESP_PWR_LVL_N6, ESP_PWR_LVL_N3, ESP_PWR_LVL_N0, ESP_PWR_LVL_P3, ESP_PWR_LVL_P6, ESP_PWR_LVL_P9 } esp_power_level_t;
typedef enum { ESP_BLE_PWR_TYPE_ADV = 9, ESP_BLE_PWR_TYPE_SCAN = 10, ESP_BLE_PWR_TYPE_DEFAULT = 11 } esp_ble_power_type_t;
typedef enum { ADV_TYPE_IND, ADV_TYPE_DIRECT_IND_HIGH, ADV_TYPE_SCAN_IND, ADV_TYPE_NONCONN_IND } esp_ble_adv_type_t;
class BLEScanResults { public: int getCount() { return 0; } };
class BLEAdvertisedDevice { public: bool haveManufacturerData() { return true; } String getManufacturerData() { return String(); } int getRSSI() { return 0; }
  bool haveName() { return true; } String getName() { return String(); } };
class BLEUUID { public: BLEUUID(String) {} BLEUUID(const char*) {} };
// BLE 5 (ESP32-C3/S3/C6) pieces, with the ESP-IDF names
#define SOC_BLE_50_SUPPORTED 1
typedef uint8_t esp_ble_gap_phy_t;
#define ESP_BLE_GAP_PHY_1M 1
#define ESP_BLE_GAP_PHY_CODED 3
#define ESP_BLE_GAP_SET_EXT_ADV_PROP_NONCONN_NONSCANNABLE_UNDIRECTED 0
typedef enum { ADV_CHNL_37 = 1, ADV_CHNL_ALL = 7 } esp_ble_adv_channel_t;
typedef enum { BLE_ADDR_TYPE_PUBLIC, BLE_ADDR_TYPE_RANDOM } esp_ble_addr_type_t;
typedef enum { ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY } esp_ble_adv_filter_t;
typedef struct { uint16_t type; uint32_t interval_min, interval_max; esp_ble_adv_channel_t channel_map; esp_ble_addr_type_t own_addr_type;
  esp_ble_addr_type_t peer_addr_type; uint8_t peer_addr[6]; esp_ble_adv_filter_t filter_policy; int8_t tx_power; uint8_t primary_phy;
  uint8_t max_skip; uint8_t secondary_phy; uint8_t sid; bool scan_req_notif; } esp_ble_gap_ext_adv_params_t;
typedef enum { BLE_SCAN_FILTER_ALLOW_ALL } esp_ble_scan_filter_t;
typedef enum { BLE_SCAN_DUPLICATE_DISABLE, BLE_SCAN_DUPLICATE_ENABLE } esp_ble_scan_duplicate_t;
typedef enum { BLE_SCAN_TYPE_PASSIVE, BLE_SCAN_TYPE_ACTIVE } esp_ble_scan_type_t;
#define ESP_BLE_GAP_EXT_SCAN_CFG_UNCODE_MASK 0x01
#define ESP_BLE_GAP_EXT_SCAN_CFG_CODE_MASK 0x02
typedef struct { esp_ble_scan_type_t scan_type; uint16_t scan_interval; uint16_t scan_window; } esp_ble_ext_scan_cfg_t;
typedef struct { esp_ble_addr_type_t own_addr_type; esp_ble_scan_filter_t filter_policy; esp_ble_scan_duplicate_t scan_duplicate;
  uint8_t cfg_mask; esp_ble_ext_scan_cfg_t uncoded_cfg; esp_ble_ext_scan_cfg_t coded_cfg; } esp_ble_ext_scan_params_t;
typedef struct { int8_t rssi; uint8_t adv_data_len; uint8_t adv_data[251]; } esp_ble_gap_ext_adv_reprot_t;
class BLEExtAdvertisingCallbacks { public: virtual ~BLEExtAdvertisingCallbacks() {} virtual void onResult(esp_ble_gap_ext_adv_reprot_t report) {} };
class BLEMultiAdvertising { public: BLEMultiAdvertising(uint8_t n = 1) {}
  bool setAdvertisingParams(uint8_t inst, const esp_ble_gap_ext_adv_params_t* p) { return true; }
  bool setAdvertisingData(uint8_t inst, uint16_t len, const uint8_t* data) { return true; }
  bool setInstanceAddress(uint8_t inst, uint8_t* addr) { return true; }
  bool setDuration(uint8_t inst, int duration = 0, int max_events = 0) { return true; }
  bool start() { return true; } };
class BLEAdvertisedDeviceCallbacks { public: virtual ~BLEAdvertisedDeviceCallbacks() {} virtual void onResult(BLEAdvertisedDevice advertisedDevice) = 0; };
class BLEScan { public:
  void setAdvertisedDeviceCallbacks(BLEAdvertisedDeviceCallbacks*, bool wantDuplicates = false, bool shouldParse = true) {}
  void setActiveScan(bool) {} void setInterval(uint16_t) {} void setWindow(uint16_t) {}
  bool start(uint32_t duration, void (*scanCompleteCB)(BLEScanResults), bool is_continue = false) { return true; }
  void setExtendedScanCallback(BLEExtAdvertisingCallbacks*) {} void setExtScanParams(esp_ble_ext_scan_params_t*) {}
  void startExtScan(uint32_t duration, uint16_t period) {}
  void clearResults() {} };
class BLEAdvertisementData { public: void setFlags(uint8_t) {} void setManufacturerData(String) {} void setCompleteServices(BLEUUID) {} };
class BLEAdvertising { public: void setAdvertisementType(esp_ble_adv_type_t) {} void setMinInterval(uint16_t) {} void setMaxInterval(uint16_t) {}
  void setAdvertisementData(BLEAdvertisementData&) {} void start() {} void stop() {} };
class BLEDevice { public: static void init(String) {} static BLEScan* getScan() { static BLEScan s; return &s; }
  static BLEAdvertising* getAdvertising() { static BLEAdvertising a; return &a; }
  static void setPower(esp_power_level_t, esp_ble_power_type_t = ESP_BLE_PWR_TYPE_DEFAULT) {} };
