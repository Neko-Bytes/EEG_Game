# Car and traffic sound

Two sound sets, chosen in the game menu (Sound > "Sound set") or `sound.pack` in session.yaml:
- `synth`: built-in, made at start (devices/audio.py). Fallback, and what CI uses.
- a recorded pack: folder `assets/sounds/<name>/` with a `pack.yaml` (format in
  `shocksim/core/sound_pack.py`). Anything a pack leaves out is synthesised.

How it works: the engine is a few recordings at known rpm, each resampled (ratio 0.75-1.4)
to the six `engine_layers_rpm` and crossfaded by the simulated automatic gearbox
(`core/sound_mix.py`). Other cars: the nearest `traffic_voices` (6) cars within
`traffic_hear_m` (120) each get a voice, louder when close and fast, panned by direction
(`core/traffic_mix.py`, looked up 10 times a second from one world snapshot).
Settings: `master/engine/road/tyres/ambience/traffic_pct`, `pack`, `traffic_*` in
config/session.yaml; the menu has the sliders and the sound set.

## Recordings to get (a person must download: Freesound needs a login)
Use CC0 first; CC-BY is fine if the author is added to the pack's `credits:`. No
NonCommercial licences (the repo may be public). Prefer INTERIOR (cabin) recordings of an
AUTOMATIC car, because the camera is the driver's seat. Save as OGG or WAV, 3-10 s steady loops.

| Wanted | Search on freesound.org (filter License: CC0) | Pack key |
|---|---|---|
| engine idle (about 800 rpm) | "car interior idle" (e.g. AndrewAlexander, sound 369053: check licence) | `engine: rpm 850` |
| engine steady at about 2000, 3000 and 4500 rpm | "car interior steady rpm", "car cruise interior", "engine constant revs" | `engine: rpm ...` |
| another car passing / driving by outside | "car pass by", "car drive by loop" | `traffic` |
| distant city traffic | "city traffic ambience loop" (Signature Sounds "City Field Recordings" CC0 pack) | `ambience` |
| tyre roar on asphalt | "road noise interior", "tyre noise highway" | `road` |

Estimate each recording's rpm by ear or from a tuner app; being 15% off still sounds right
because the gearbox sets the pitch. Put files in `assets/sounds/<name>/`, write `pack.yaml`
(example in `shocksim/core/sound_pack.py`), pick the pack in the menu. Small packs (under
about 5 MB) with credits may be committed.

Sources checked 2026-12-18: opengameart.org refuses automated downloads (HTTP 403); its
"racing car engine sound loops" (CC0, six loops) must be downloaded in a browser.
