// The firmware's own najda_rf.h, built for the PC so Python trains and scores on exactly what runs on the ESP32.
// Build (rf/ml/train.py does it): g++ -O2 -shared -fPIC -I<model dir> -I../../firmware/najda_rf_car track_lib.cpp
#include "najda_rf.h"

extern "C" {

// Feed packets (time s, RSSI dBm) and read features every `step` seconds up to T.
// Writes up to max rows of 6 features + their times; returns the number of rows (windows with too few packets skipped).
int extract(const float* pt, const float* pr, int np, float p1m, float T, float step, float* feats, float* times, int max) {
  najda::Track tr; tr.used = true; tr.p1m = (int8_t)p1m;
  int i = 0, k = 0;
  for (float now = step; now < T && k < max; now += step) {
    while (i < np && pt[i] <= now) { tr.add(pt[i], pr[i]); i++; }
    if (tr.last_t < 0 || now - tr.last_t > LOST_S) continue;
    najda::Features f;
    if (!tr.features(now, f)) continue;
    float* o = feats + 6 * k;
    o[0] = f.mean; o[1] = f.std; o[2] = f.slope; o[3] = f.rate; o[4] = f.filt; o[5] = f.trend;
    times[k++] = now;
  }
  return k;
}

// The full on-board decision (model + confirmation + lost-signal reset) every `step` seconds.
int levels(const float* pt, const float* pr, int np, float p1m, float T, float step, unsigned char* out, float* times, int max) {
  najda::Track tr; tr.used = true; tr.p1m = (int8_t)p1m;
  int i = 0, k = 0;
  for (float now = step; now < T && k < max; now += step) {
    while (i < np && pt[i] <= now) { tr.add(pt[i], pr[i]); i++; }
    out[k] = tr.decide(now);
    times[k++] = now;
  }
  return k;
}

float distance(float rssi, float p1m) { return najda::distance_m(rssi, p1m); }
}
