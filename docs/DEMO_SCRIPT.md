# NAJDA demo video: 3:00 script

Clips come from `record_demo.bat` (`video/out/*.mp4`, one per scene). Voice-over in English with Arabic
subtitles, or Egyptian Arabic with English subtitles; pick one and keep it. Every sentence below is something
the prototype really does. Do not add claims.

| Time | Picture | Voice-over (English) |
|---|---|---|
| 0:00-0:15 | Black screen, white text, one line at a time: "25 November 2026 · Ring Road, Al-Warraq, Giza" / "A petroleum tanker overturned and caught fire" / "31 dead · about 27 vehicles burned" / small: "Sources: Ministry of Health, Public Prosecution" | (silence or low music) |
| 0:15-0:25 | Title: **NAJDA · نجدة** / "An AI incident commander for the first minutes" | "The fire spread to cars caught in the traffic around it. NAJDA is built for those first minutes." |
| 0:25-0:45 | `detect.mp4` | "A YOLO model watches a road camera. This is real detector output on stock footage. When smoke persists across frames, it wakes the commander." |
| 0:45-1:05 | `verify.mp4` | "The Incident Commander is one AI agent that works only through tools. Its first call: a vision model checks the raw frame. No confirmation, no dispatch." |
| 1:05-1:25 | `zone.mp4` | "For a burning tank truck, the Emergency Response Guidebook says isolate 800 metres. The agent fetches that rule and the live wind; the radius comes from the rule, not from the model." |
| 1:25-1:50 | `dispatch.mp4` | "It ranks fire units, ambulances and hospitals by travel time on the real roads of Warraq, and proposes a plan. Nothing moves until a human approves." |
| 1:50-2:10 | `corridor.mp4` | "Then two controllers take over, every second, with no AI in the loop. Cars ahead of the ambulance hear: move right." |
| 2:10-2:30 | `evac.mp4` | "Cars heading into the danger zone are sent to the nearest exit ahead of them, in Egyptian Arabic." |
| 2:30-2:48 | `replan.mp4` | "A road closes: the agent wakes up and re-plans. The network drops: each ambulance keeps warning nearby cars over Bluetooth." |
| 2:48-3:00 | Figure 1 (architecture) then team card | "One agent, eleven tools, two controllers, and a human in charge. Times shown are simulation estimates. NAJDA, by PixelByte, New Mansoura University." |

On-screen notes to keep (small, bottom corner):
- 0:25-0:45: "Stock footage (Pexels), not the Warraq incident"
- 1:05-2:48: "Simulation on OpenStreetMap roads, Ring Road at Warraq"

Do not use real footage or photos of the Warraq victims or vehicles.
