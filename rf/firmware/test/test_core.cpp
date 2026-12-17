// Unit tests of najda_rf.h on a PC:  g++ -std=c++17 -Wall -I../najda_rf_car test_core.cpp && ./a.out
#include <cassert>
#include <cstdio>
#include <cmath>
#include "najda_rf.h"
using namespace najda;

int main() {
  // payload parsing
  uint8_t ok[] = {'N', 'J', 'D', 2, 1, 7, 42, 59}; Packet p;
  assert(parse(ok, 8, p) && p.type == AMBULANCE && p.id == 7 && p.seq == 42 && p.p1m == -59);
  uint8_t bad[] = {'N', 'J', 'X', 2, 1, 7, 42, 59};
  assert(!parse(bad, 8, p) && !parse(ok, 7, p));

  // log-distance model: at P1m the distance is 1 m; 10 n dB more loss = 10x farther
  assert(fabsf(distance_m(-59, -59) - 1.0f) < 1e-4f);
  assert(fabsf(distance_m(-59 - 10 * PATH_LOSS_N, -59) - 10.0f) < 1e-3f);

  // Kalman: on a steady ramp of +3 dB/s the trend converges to ~3 and the level tracks the ramp
  Kalman k; float t = 0, z = -95;
  for (int i = 0; i < 400; i++) { t += 0.03f; z = -95 + 3 * t; k.update(z, 0.03f); }
  printf("kalman level %.2f (true %.2f) trend %.2f dB/s\n", k.r, z, k.v);
  assert(fabsf(k.v - 3) < 0.3f && fabsf(k.r - z) < 1.0f);

  // features: window of a +4 dB/s ramp gives slope ~4, path loss = p1m - mean
  Track tr; tr.used = true; tr.p1m = -52;
  for (int i = 0; i < 100; i++) tr.add(i * 0.03f, -90 + 4 * i * 0.03f);
  Features f; assert(tr.features(99 * 0.03f, f));
  printf("slope %.2f dB/s, rate %.1f pkt/s, mean path loss %.1f dB\n", f.slope, f.rate, f.mean);
  assert(fabsf(f.slope - 4) < 0.05f && f.rate > 30 && f.mean > 30 && f.mean < 40);

  // whole decision: a vehicle closing in from 150 m to 3 m (noise-free) must end in DANGER,
  // and silence returns SAFE after LOST_S
  Track a; a.used = true; a.p1m = -52; uint8_t lv = SAFE; float now = 0; int first_alarm_step = -1;
  for (int i = 0; i < 1200; i++) {
    now = i * 0.025f; float d = fmaxf(150 - 6 * now, 3.0f);
    float rssi = -52 - 10 * 2.3f * log10f(d) - 6;
    if (rssi > -97) a.add(now, roundf(rssi));
    if (i % 10 == 0) { lv = a.decide(now); if (lv >= CAUTION && first_alarm_step < 0) first_alarm_step = i; }
  }
  printf("approach: final level %d, first alarm at %.1f s (d = %.0f m)\n", lv, first_alarm_step * 0.025f,
         150 - 6 * first_alarm_step * 0.025f);
  assert(lv == DANGER && first_alarm_step > 0);
  lv = a.decide(now + LOST_S + 0.5f);
  assert(lv == SAFE);

  // tracker keeps separate vehicles apart
  Tracker T; Track* x = T.get(AMBULANCE, 1); Track* y = T.get(FIRE_TRUCK, 1); assert(x != y && T.get(AMBULANCE, 1) == x);
  puts("all core tests passed");
}
