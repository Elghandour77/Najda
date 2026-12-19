// Runs the real sketch against a fake backend, gateway and clock.  g++ -std=c++17 -Istubs -I. test_sms_alert.cpp
#include <cassert>
#include "Arduino.h"
#include "WiFi.h"
#include "HTTPClient.h"
HardwareSerial Serial; WiFiClass WiFi; unsigned long fake_ms = 1000; int fake_button = HIGH;
std::vector<Req> fake_log; int fake_poll_code = 200; std::string fake_poll_body;
#include "sketch_copy.ino"   // run.sh copies the sketch here, so the test secrets.h is used, not the real one

static int count(const char* url_part, const char* method = "POST") {
  int n = 0;
  for (auto& r : fake_log) if (r.method == method && r.url.find(url_part) != std::string::npos) n++;
  return n;
}
static std::string header(const Req& r, const char* k) {
  for (auto& h : r.headers) if (h.first == k) return h.second;
  return "";
}
static void run_for(unsigned long ms) { unsigned long end = fake_ms + ms; while (fake_ms < end) { loop(); fake_ms += 100; } }

int main() {
  setup();
  fake_poll_body = "";                    run_for(10000);
  assert(count("gw/") == 0);              // nothing approved: no SMS
  for (auto& r : fake_log) if (r.method == "GET") assert(header(r, "X-Najda-Token") == "hwtoken");

  fake_poll_body = "INC-ABC123\n";        run_for(10000);
  assert(count("gw/") == 3);              // every number once
  assert(count("sms_alert_sent") == 1);
  const Req* n = nullptr; for (auto& r : fake_log) if (r.url.find("sms_alert_sent") != std::string::npos) n = &r;
  assert(n->body == "{\"incident_id\":\"INC-ABC123\",\"sent\":3,\"total\":3,\"manual\":false}");
  assert(header(*n, "X-Najda-Token") == "hwtoken");
  for (auto& r : fake_log) if (r.url == "http://gw/") assert(header(r, "Authorization") == "gwtoken");

  run_for(20000);  assert(count("gw/") == 3);             // same incident: not again
  fake_poll_body = "INC-\"x\",\"y"; run_for(5000); assert(count("gw/") == 3);   // malformed id ignored
  fake_poll_body = "INC-SECOND1"; run_for(5000);
  assert(count("gw/") == 3);                               // within the 1-minute cooldown
  run_for(70000); assert(count("gw/") == 6);               // after the cooldown
  fake_poll_body = "INC-THIRD22"; run_for(70000); assert(count("gw/") == 9);
  fake_poll_body = "INC-FOURTH3"; run_for(70000); assert(count("gw/") == 9);   // 3 per power-on, then stop
  fake_button = LOW; loop(); fake_button = HIGH; loop(); assert(count("gw/") == 9);  // BOOT test also capped
  fake_poll_code = 401; run_for(3000);                      // wrong token: just a message, no crash
  puts("\nALL FIRMWARE CHECKS PASSED");
}
