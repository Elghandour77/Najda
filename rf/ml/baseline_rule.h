// Baseline for comparison: the physics rule, no learning. Distance from the log-distance model with nominal values
// (beacon's own P1m from its payload, 6 dB car-body loss, n = 2.3): within 25 m -> DANGER; within 60 m and rising -> CAUTION.
#ifndef NAJDA_MODEL_H
#define NAJDA_MODEL_H
#include <math.h>
#define N_FEATURES 6
static inline int model_predict(const float* x) {
  const float body = 6.0f, n = 2.3f;               // x[4] = p1m - filtered RSSI = path loss incl. body
  float d = powf(10.0f, (x[4] - body) / (10.0f * n));
  if (d < 25.0f) return 2;
  if (d < 60.0f && x[5] > 0.5f) return 1;
  return 0;
}
#endif
