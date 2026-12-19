#pragma once
#include "Arduino.h"
#define WL_CONNECTED 3
#define WIFI_STA 1
struct IP { const char* c_str() const { return "10.0.0.9"; } operator String() const { return "10.0.0.9"; } };
struct WiFiClass {
  void mode(int) {} void setAutoReconnect(bool) {} void begin(const char*, const char*) {}
  int status() { return WL_CONNECTED; } String localIP() { return "10.0.0.9"; }
};
extern WiFiClass WiFi;
