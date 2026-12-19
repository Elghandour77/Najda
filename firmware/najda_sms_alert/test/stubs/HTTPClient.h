#pragma once
#include "Arduino.h"
#include <vector>
struct Req { std::string method, url, body; std::vector<std::pair<std::string, std::string>> headers; };
extern std::vector<Req> fake_log;
extern int fake_poll_code;
extern std::string fake_poll_body;
struct HTTPClient {
  Req r;
  void begin(const String& u) { r = Req(); r.url = u; }
  void setTimeout(int) {}
  void addHeader(const char* k, const char* v) { r.headers.push_back({k, v}); }
  int GET() { r.method = "GET"; fake_log.push_back(r); return fake_poll_code; }
  int POST(const String& b) { r.method = "POST"; r.body = b; fake_log.push_back(r); return 200; }
  String getString() { return r.method == "GET" ? String(fake_poll_body) : String("{}"); }
  void end() {}
};
