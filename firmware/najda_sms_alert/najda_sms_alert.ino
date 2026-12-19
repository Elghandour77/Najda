// NAJDA SMS alerter (ESP32, Arduino core 3.x)
//
// Watches the NAJDA backend. When a human has approved the dispatch for an incident, it texts every
// number in secrets.h once, through the Traccar SMS Gateway app on a phone, and reports the result to
// the dashboard. Prototype of the public alert: the real product would use Cell Broadcast.
//
// Setup: copy secrets.example.h to secrets.h and fill it in; put the same NAJDA_HW_TOKEN in the
// project's .env; run the backend; upload this sketch. Serial monitor at 115200.
//
// Safety limits, so a bug or a stranger on the Wi-Fi cannot turn the board into an SMS cannon:
//  - it only texts for an incident the backend says is approved (dispatched / on scene),
//    once per incident, and the backend remembers that across a board restart;
//  - every request to the backend carries the shared token (X-Najda-Token);
//  - at most one broadcast per COOLDOWN_MS and at most MAX_BROADCASTS per power-on,
//    the BOOT-button test included;
//  - the incident id is checked against INC-[A-Z0-9] before it is used anywhere.

#include <WiFi.h>
#include <HTTPClient.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Copy secrets.example.h to secrets.h and fill it in"
#endif

const char* targetPhones[] = NAJDA_TARGET_PHONES;
const int targetPhoneCount = sizeof(targetPhones) / sizeof(targetPhones[0]);

const char* alertMessage =
  "NAJDA EMERGENCY ALERT: A road incident has been detected near your area. "
  "Avoid the hazard zone, follow emergency detours, and stay alert.";

#define LED_PIN 2
#define BOOT_BTN 0

const unsigned long POLL_INTERVAL_MS = 2000;
const unsigned long COOLDOWN_MS = 60UL * 1000UL;         // 1 minute between broadcasts
const int MAX_BROADCASTS = 3;                            // per power-on

bool lastButtonState = HIGH;
String lastIncidentId = "";
unsigned long lastPollMs = 0;
unsigned long lastBroadcastMs = 0;
int broadcasts = 0;

bool validIncidentId(const String& id) {
  if (id.length() < 5 || id.length() > 16 || !id.startsWith("INC-")) return false;
  for (unsigned i = 4; i < id.length(); i++) {
    char c = id[i];
    if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'))) return false;
  }
  return true;
}

bool mayBroadcast() {
  static bool limitShown = false;
  if (broadcasts >= MAX_BROADCASTS) {
    if (!limitShown) Serial.println("Broadcast limit for this power-on reached; reset the board to allow more.");
    limitShown = true;
    return false;
  }
  if (broadcasts > 0 && millis() - lastBroadcastMs < COOLDOWN_MS) {
    Serial.printf("Cooldown: next broadcast allowed in %lu s\n", (COOLDOWN_MS - (millis() - lastBroadcastMs)) / 1000);
    return false;
  }
  return true;
}

bool sendSMS(const char* phone, const char* message) {
  HTTPClient http;
  http.begin(NAJDA_SMS_GATEWAY_URL);
  http.setTimeout(5000);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Authorization", NAJDA_SMS_GATEWAY_TOKEN);
  // phone and message are constants from this file, never text from the network
  String jsonPayload = "{\"to\":\"" + String(phone) + "\",\"message\":\"" + String(message) + "\"}";
  int code = http.POST(jsonPayload);
  bool ok = (code >= 200 && code < 300);
  // print only the last 3 digits: the serial log ends up in screenshots and screen recordings
  String p(phone);
  Serial.printf("SMS to ...%s -> %s (%d)\n", p.substring(p.length() - 3).c_str(), ok ? "OK" : "FAILED", code);
  http.end();
  return ok;
}

void notifyDashboard(int sent, int total, const String& incidentId, bool manual) {
  HTTPClient http;
  http.begin(String(NAJDA_BACKEND_URL) + "/api/hardware/sms_alert_sent");
  http.setTimeout(3000);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Najda-Token", NAJDA_HW_TOKEN);
  // incidentId passed validIncidentId (letters, digits, '-'), so it is safe inside the JSON string
  String payload = "{\"incident_id\":\"" + incidentId + "\",\"sent\":" + String(sent) +
                   ",\"total\":" + String(total) + ",\"manual\":" + (manual ? "true" : "false") + "}";
  int code = http.POST(payload);
  Serial.printf("Dashboard notify -> HTTP %d\n", code);
  http.end();
}

void broadcastAlert(const String& incidentId, bool manual) {
  broadcasts++;
  lastBroadcastMs = millis();
  digitalWrite(LED_PIN, HIGH);
  Serial.println("========================================");
  Serial.println(manual ? "BROADCASTING NAJDA ALERT (manual BOOT test)"
                        : "BROADCASTING NAJDA ALERT for " + incidentId);
  Serial.println("========================================");

  int sentCount = 0;
  for (int i = 0; i < targetPhoneCount; i++) {
    if (sendSMS(targetPhones[i], alertMessage)) sentCount++;
    delay(800);  // small gap so the phone gateway doesn't drop messages
  }
  notifyDashboard(sentCount, targetPhoneCount, incidentId, manual);
  delay(2000);
  digitalWrite(LED_PIN, LOW);
}

void checkNajdaBackend() {
  HTTPClient http;
  http.begin(String(NAJDA_BACKEND_URL) + "/api/hardware/alert");
  http.setTimeout(3000);
  http.addHeader("X-Najda-Token", NAJDA_HW_TOKEN);
  int code = http.GET();

  if (code == 200) {
    String incidentId = http.getString();   // tiny plain-text body: "" or "INC-1A2B3C"
    incidentId.trim();
    if (incidentId.length() == 0) {
      if (lastIncidentId.length() > 0) {
        Serial.println("Nothing to send. Ready for the next approved incident.");
        lastIncidentId = "";
      }
    } else if (!validIncidentId(incidentId)) {
      Serial.println("Ignoring a malformed incident id from the backend.");
    } else if (incidentId != lastIncidentId && mayBroadcast()) {
      lastIncidentId = incidentId;
      broadcastAlert(incidentId, false);
    }
  } else if (code == 401 || code == 503) {
    Serial.printf("Backend refused the board (HTTP %d): NAJDA_HW_TOKEN in secrets.h must match .env\n", code);
  } else {
    Serial.printf("Backend poll failed: %d\n", code);
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  pinMode(BOOT_BTN, INPUT_PULLUP);
  digitalWrite(LED_PIN, LOW);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(NAJDA_WIFI_SSID, NAJDA_WIFI_PASSWORD);
  Serial.print("Connecting to WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nConnected. Watching the NAJDA backend for approved incidents...");
  Serial.print("ESP32 IP: ");
  Serial.println(WiFi.localIP());
  Serial.printf("%d numbers on the list, max %d broadcasts per power-on\n", targetPhoneCount, MAX_BROADCASTS);
}

void loop() {
  // Manual test: BOOT button (real SMS to every number on the list; same limits apply)
  bool currentButtonState = digitalRead(BOOT_BTN);
  if (lastButtonState == HIGH && currentButtonState == LOW) {
    delay(50);
    if (digitalRead(BOOT_BTN) == LOW && WiFi.status() == WL_CONNECTED && mayBroadcast()) {
      broadcastAlert("", true);
    }
  }
  lastButtonState = currentButtonState;

  if (WiFi.status() == WL_CONNECTED && millis() - lastPollMs >= POLL_INTERVAL_MS) {
    lastPollMs = millis();
    checkNajdaBackend();
  }
}
