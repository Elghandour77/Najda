// Copy this file to secrets.h (same folder) and fill it in. secrets.h is in .gitignore:
// never commit it, never put it in a zip you share, never paste it in a group chat.
#pragma once

// 1. Wi-Fi: the ESP32, the laptop and the phone with the SMS gateway on the same network
#define NAJDA_WIFI_SSID      "your-wifi"
#define NAJDA_WIFI_PASSWORD  "your-wifi-password"

// 2. Traccar SMS Gateway app on the phone -> Local service (shows the URL and the token)
#define NAJDA_SMS_GATEWAY_URL    "http://192.168.1.3:8082/"
#define NAJDA_SMS_GATEWAY_TOKEN  "token-from-the-app"

// 3. NAJDA backend on the laptop (ipconfig -> IPv4 address) and the same NAJDA_HW_TOKEN as in .env
#define NAJDA_BACKEND_URL  "http://192.168.1.6:8000"
#define NAJDA_HW_TOKEN     "same-long-random-value-as-NAJDA_HW_TOKEN-in-.env"

// 4. Who gets the SMS: only people who agreed to receive it. E.164 format.
#define NAJDA_TARGET_PHONES { "+2010XXXXXXXX", "+2011XXXXXXXX" }
