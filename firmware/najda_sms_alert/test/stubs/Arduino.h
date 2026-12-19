// Host stubs: just enough Arduino to compile and run the sketch logic on a PC.
#pragma once
#include <cstdio>
#include <string>
#include <cstdarg>
class String : public std::string {
 public:
  String() {}
  String(const char* s) : std::string(s ? s : "") {}
  String(const std::string& s) : std::string(s) {}
  String(int v) : std::string(std::to_string(v)) {}
  bool startsWith(const char* p) const { return rfind(p, 0) == 0; }
  String substring(size_t a) const { return String(std::string::substr(a)); }
  void trim() { size_t a = find_first_not_of(" \r\n\t"), b = find_last_not_of(" \r\n\t");
                *this = a == npos ? String("") : String(std::string::substr(a, b - a + 1)); }
};
inline String operator+(const String& a, const char* b) { return String(std::string(a) + b); }
inline String operator+(const char* a, const String& b) { return String(std::string(a) + std::string(b)); }
inline String operator+(const String& a, const String& b) { return String(std::string(a) + std::string(b)); }
struct HardwareSerial {
  void begin(long) {}
  void print(const char* s) { fputs(s, stdout); }
  void println(const String& s = "") { puts(s.c_str()); }
  void println(const char* s) { puts(s); }
  int printf(const char* f, ...) { va_list v; va_start(v, f); int n = vprintf(f, v); va_end(v); return n; }
};
extern HardwareSerial Serial;
extern unsigned long fake_ms;
extern int fake_button;
inline unsigned long millis() { return fake_ms; }
inline void delay(unsigned long ms) { fake_ms += ms; }
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT_PULLUP 2
inline void pinMode(int, int) {}
inline void digitalWrite(int, int) {}
inline int digitalRead(int) { return fake_button; }
