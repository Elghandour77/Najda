// Minimal stand-ins with the arduino-esp32 3.x signatures, only to compile-check the sketches on a PC.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <cmath>
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define pdTRUE 1
class String : public std::string { public: using std::string::string; String() {} String(const std::string& s) : std::string(s) {}
  String& operator+=(char c) { push_back(c); return *this; } };
struct HardwareSerial { void begin(long) {} int available() { return 0; } int read() { return -1; }
  template <class... A> int printf(const char* f, A... a) { return ::printf(f, a...); } };
static HardwareSerial Serial;
inline unsigned long millis() { return 0; }
inline void delay(unsigned long) {}
inline void pinMode(int, int) {}
inline void digitalWrite(int, int) {}
inline void tone(int, unsigned int, unsigned long = 0) {}
inline void noTone(int) {}
typedef void* QueueHandle_t; typedef int BaseType_t;
inline QueueHandle_t xQueueCreate(int, int) { return nullptr; }
inline BaseType_t xQueueSend(QueueHandle_t, const void*, int) { return 1; }
inline BaseType_t xQueueReceive(QueueHandle_t, void*, int) { return 0; }
