#!/bin/sh
# Host test of the sketch logic (no board needed): ./run.sh
set -e
cd "$(dirname "$0")"
cp ../najda_sms_alert.ino sketch_copy.ino
g++ -std=c++17 -Wall -Wextra -Istubs -I. test_sms_alert.cpp -o /tmp/najda_sms_test
rm -f sketch_copy.ino
/tmp/najda_sms_test
