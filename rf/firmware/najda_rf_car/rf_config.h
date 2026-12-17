// NAJDA-RF settings. rf/tools/calibrate.py rewrites the CALIBRATION block from your measurements.
#pragma once

// ---- CALIBRATION (from measurements; defaults until you measure) ----
#define P1M_DBM      -59      // RSSI at 1 m from the beacon, dBm (beacon at +9 dBm, receiver antenna in the open)
#define PATH_LOSS_N  2.2f     // path-loss exponent: 2 = free space, ~2.5-3.5 near cars and buildings
#define SHADOW_SIGMA 5.0f     // spread of RSSI around the model, dB
// ---- END CALIBRATION ----

#define KF_Q          8.0f    // Kalman process noise: how fast the RSSI trend may change, (dB/s^2)^2 per s
#define KF_V0        25.0f    // initial uncertainty of the trend, (dB/s)^2
#define KF_R         16.0f    // Kalman measurement noise, dB^2 (single-packet RSSI spread ~4 dB)
#define WIN_S         2.0f    // feature window, seconds
#define MIN_PACKETS   4       // fewer packets in the window = not enough to decide
#define LOST_S        3.0f    // no packet for this long = vehicle gone
#define CONFIRM_UP    2       // decisions in a row to raise the level (4 per second)
#define CONFIRM_DOWN  6       // decisions in a row to lower it
#define DECIDE_HZ     4
