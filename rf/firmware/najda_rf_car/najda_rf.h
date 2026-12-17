// NAJDA-RF core logic: no Arduino or BLE calls in here, so it is unit-tested on a PC (rf/firmware/test_core.cpp).
// One Track per emergency vehicle heard. Every received advertisement goes through:
//   raw RSSI -> Kalman filter (level + trend) -> distance (log-distance path-loss model)
//   raw RSSI window (2 s) + filter -> 6 features -> alert level (tiny decision tree, model.h)
#pragma once
#include <math.h>
#include <stdint.h>
#include "rf_config.h"
#include "model.h"

namespace najda {

// ---- payload (manufacturer data after the 0xFFFF company id) ----
// 'N' 'J' 'D' ver type id seq p1m      (no byte is ever 0, so Arduino String keeps all of it)
enum : uint8_t { PAYLOAD_LEN = 8, PAYLOAD_VER = 2 };
enum UnitType : uint8_t { AMBULANCE = 1, FIRE_TRUCK = 2 };
enum Level : uint8_t { SAFE = 0, CAUTION = 1, DANGER = 2 };

struct Packet {
  uint8_t type, id, seq;
  int8_t p1m;      // beacon's calibrated RSSI at 1 m, dBm (sent as its absolute value)
};

// Parses the 8 bytes after the company id. Returns false if it is not a NAJDA beacon.
inline bool parse(const uint8_t* b, int n, Packet& p) {
  if (n < PAYLOAD_LEN || b[0] != 'N' || b[1] != 'J' || b[2] != 'D' || b[3] != PAYLOAD_VER) return false;
  p.type = b[4]; p.id = b[5]; p.seq = b[6]; p.p1m = (int8_t)(-(int)b[7]);
  return p.type == AMBULANCE || p.type == FIRE_TRUCK;
}

// iPhones cannot send manufacturer data, so a phone beacon names itself instead:
// "NJD-A1" (ambulance 1) or "NJD-F12-55" (fire truck 12, RSSI at 1 m = -55 dBm). No p1m in the name -> default_p1m.
inline bool parse_name(const char* s, int n, Packet& p, int8_t default_p1m) {
  if (n < 6 || s[0] != 'N' || s[1] != 'J' || s[2] != 'D' || s[3] != '-') return false;
  if (s[4] != 'A' && s[4] != 'F') return false;
  int i = 5, id = 0, pw = 0;
  if (i >= n || s[i] < '0' || s[i] > '9') return false;
  while (i < n && s[i] >= '0' && s[i] <= '9') { id = id * 10 + (s[i] - '0'); i++; if (id > 250) return false; }
  if (i < n) {
    if (s[i] != '-' || i + 1 >= n) return false;
    for (i++; i < n; i++) { if (s[i] < '0' || s[i] > '9') return false; pw = pw * 10 + (s[i] - '0'); if (pw > 127) return false; }
  }
  if (id == 0) return false;
  p.type = s[4] == 'A' ? AMBULANCE : FIRE_TRUCK; p.id = (uint8_t)id; p.seq = 0;
  p.p1m = pw ? (int8_t)(-pw) : default_p1m;
  return true;
}

// NAJDA service UUID 6e6a6461-0001-4b0a-9c1e-2d5e7a9b3c41, in advertising (little-endian) byte order.
// iPhones can only scan in the background for a known service UUID, so the beacon advertises it.
static const uint8_t SERVICE_UUID_LE[16] = {0x41, 0x3c, 0x9b, 0x7a, 0x5e, 0x2d, 0x1e, 0x9c,
                                            0x0a, 0x4b, 0x01, 0x00, 0x61, 0x64, 0x6a, 0x6e};

// Walks raw advertising data (length, type, value...) as received by a long-range (extended) scan.
// Accepts the manufacturer-data payload (company 0xFFFF) or an NJD- name.
inline bool parse_ad(const uint8_t* ad, int len, Packet& p, int8_t default_p1m) {
  bool named = false; Packet byName;
  for (int i = 0; i + 1 < len;) {
    int l = ad[i];
    if (l == 0 || i + 1 + l > len) break;
    uint8_t type = ad[i + 1];
    const uint8_t* v = ad + i + 2; int vl = l - 1;
    if (type == 0xFF && vl >= 2 + PAYLOAD_LEN && v[0] == 0xFF && v[1] == 0xFF && parse(v + 2, vl - 2, p)) return true;
    if ((type == 0x09 || type == 0x08) && parse_name((const char*)v, vl, byName, default_p1m)) named = true;
    i += 1 + l;
  }
  if (named) p = byName;
  return named;
}

// ---- Kalman filter on RSSI with two states: level r (dBm) and trend r' (dB/s) ----
// Constant-velocity model with white-noise acceleration KF_Q; each packet measures r with variance KF_R.
// The trend tells an approaching vehicle (rising signal) from one driving away, with far less noise than raw slopes.
struct Kalman {
  float r = 0, v = 0, P00 = 0, P01 = 0, P11 = 0; bool init = false;
  float update(float z, float dt) {
    if (!init) { r = z; v = 0; P00 = KF_R; P01 = 0; P11 = KF_V0; init = true; return r; }
    // predict
    r += v * dt;
    float dt2 = dt * dt, dt3 = dt2 * dt;
    float n00 = P00 + 2 * dt * P01 + dt2 * P11 + KF_Q * dt3 / 3;
    float n01 = P01 + dt * P11 + KF_Q * dt2 / 2;
    float n11 = P11 + KF_Q * dt;
    // update with the measured RSSI
    float S = n00 + KF_R, k0 = n00 / S, k1 = n01 / S, e = z - r;
    r += k0 * e; v += k1 * e;
    P00 = (1 - k0) * n00; P01 = (1 - k0) * n01; P11 = n11 - k1 * n01;
    return r;
  }
};

// Log-distance model: RSSI(d) = P1m - 10 n log10(d)  ->  d = 10^((P1m - RSSI) / (10 n))
inline float distance_m(float rssi, float p1m, float n = PATH_LOSS_N) {
  return powf(10.0f, (p1m - rssi) / (10.0f * n));
}

// ---- 2-second window of raw samples -> features ----
enum { WIN_MAX = 96 };
// mean and filt are path losses relative to the beacon's own power at 1 m (p1m - RSSI, dB),
// so every beacon reads the same whatever its transmit power: bigger number = farther away.
struct Features { float mean, std, slope, rate, filt, trend; };   // dB, dB, dB/s, packets/s, dB, dB/s

struct Track {
  uint8_t id = 0, type = 0; bool used = false;
  int8_t p1m = P1M_DBM;
  Kalman kf;
  float t[WIN_MAX], r[WIN_MAX]; int head = 0, count = 0;
  float last_t = -1, filt = -100;
  uint8_t level = SAFE, cand = SAFE, cand_n = 0;

  void add(float now_s, float rssi) {
    float dt = last_t < 0 ? 0.05f : now_s - last_t;
    last_t = now_s;
    filt = kf.update(rssi, dt);
    t[head] = now_s; r[head] = rssi; head = (head + 1) % WIN_MAX; if (count < WIN_MAX) count++;
  }

  // Features over the samples newer than now - WIN_S. Returns false if too few samples.
  bool features(float now_s, Features& f) const {
    float sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0; int n = 0;
    for (int k = 0; k < count; k++) {
      int i = (head - 1 - k + WIN_MAX) % WIN_MAX;
      float dt = now_s - t[i];
      if (dt > WIN_S) break;
      float x = -dt, y = r[i];
      sx += x; sy += y; sxx += x * x; sxy += x * y; syy += y * y; n++;
    }
    if (n < MIN_PACKETS) return false;
    float m = sy / n;
    float var = syy / n - m * m; f.std = var > 0 ? sqrtf(var) : 0;
    f.mean = p1m - m;
    float den = n * sxx - sx * sx;
    f.slope = den > 1e-6f ? (n * sxy - sx * sy) / den : 0;      // least-squares dB per second
    f.rate = n / WIN_S;
    f.filt = p1m - filt;
    f.trend = kf.v;
    return true;
  }

  // Decide the level; a new level must win several decisions in a row (no flicker).
  uint8_t decide(float now_s) {
    if (last_t < 0 || now_s - last_t > LOST_S) { level = SAFE; cand_n = 0; return level; }
    Features f;
    if (!features(now_s, f)) return level;
    float x[N_FEATURES] = {f.mean, f.std, f.slope, f.rate, f.filt, f.trend};
    uint8_t want = (uint8_t)model_predict(x);
    if (want == level) { cand_n = 0; return level; }
    if (want == cand) cand_n++; else { cand = want; cand_n = 1; }
    uint8_t need = want > level ? CONFIRM_UP : CONFIRM_DOWN;   // warn fast, calm down slowly
    if (cand_n >= need) { level = want; cand_n = 0; }
    return level;
  }
};

enum { MAX_TRACKS = 4 };
struct Tracker {
  Track tr[MAX_TRACKS];
  Track* get(uint8_t type, uint8_t id) {
    Track* freeT = nullptr; Track* oldest = &tr[0];
    for (auto& x : tr) {
      if (x.used && x.type == type && x.id == id) return &x;
      if (!x.used && !freeT) freeT = &x;
      if (x.last_t < oldest->last_t) oldest = &x;
    }
    Track* n = freeT ? freeT : oldest;
    *n = Track(); n->used = true; n->type = type; n->id = id;
    return n;
  }
  // Highest level over all vehicles heard (what the buzzer plays).
  uint8_t worst(float now_s) {
    uint8_t w = SAFE;
    for (auto& x : tr) if (x.used) { uint8_t l = x.decide(now_s); if (l > w) w = l; }
    return w;
  }
};

}  // namespace najda
