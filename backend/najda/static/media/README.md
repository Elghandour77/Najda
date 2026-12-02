Drop real road-camera footage here to replace the illustrated camera in the demo video:

- `camera.mp4`  : 10-20 s, 16:9, a vehicle / tanker fire on a highway (free stock footage, e.g. Pexels or Pixabay; check the licence)
- `camera.json` : optional, where the detection boxes go on the 1060x596 camera panel, e.g.
  {"bFire": [410, 190, 250, 200], "bSmoke": [470, 70, 230, 150], "bTruck": [380, 360, 345, 140]}

Then re-record: `python video/record_agents.py detect verify`
