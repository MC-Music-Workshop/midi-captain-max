---
name: bench-led-camera
description: Check a real MIDI Captain pedal's LEDs through the bench webcam (off/solid/flash/spin and their speeds) with tools/bench/led-cam.py. Use when bench-testing LED behavior or an LED-related PR on hardware, when asked to watch/verify the pedal's LEDs, or when the bench camera or pedal was moved or bumped and needs recalibrating.
---

# Bench LED camera checks

The tool is `tools/bench/led-cam.py`; setup, pass criteria and the #239 recipe are in `docs/bench-tests.md` ("Camera LED checks"). Read that section first. This skill is the order of operations.

## 1. Find the pedal

```bash
ls /dev/cu.usbmodem*
```

Port names change on every replug. `selftest`/`calibrate` print the device they reached (`std10`, `duo2`, ...), which tells two pedals apart. Close anything holding the port (`screen`, the Config Editor's serial console).

## 2. Check the rig, recalibrate if needed

```bash
python3 tools/bench/led-cam.py selftest --serial PORT
```

- `PASS`: the saved map still lines up; go to step 3.
- `FAIL`, or "no LED map": recalibrate. The map is saved per device and the camera is remembered from the last calibration:

  ```bash
  python3 tools/bench/led-cam.py calibrate --serial PORT     # add --camera NAME the first time
  ```

  It ends with its own selftest. Then look at `~/.cache/midi-captain/led-cam/<device>.png`: three separate green boxes on each switch.
- Calibration can't find LEDs, or boxes overlap: save a frame (`led-cam.py snap /tmp/aim.png`), look at it, and ask the user to re-aim the camera (every switch in view, straight down, close enough that each ring is more than ~60 px across). Recalibrate after they move it.

## 3. Drive and watch

Put the config the test needs on the pedal (`docs/bench-tests.md`, "Putting a bench config on the pedal"), set the states with `sendmidi`, then:

```bash
python3 tools/bench/led-cam.py watch --map DEVICE --expect "1=solid,2=flash:250,3=spin:120" --snap /tmp/watch.png
```

Speeds are `speed_ms` as configured. Colors aren't checked: look at the `--snap` frame for them.

## Gotchas

- **Camera privacy:** use only the bench camera. Without a saved map and without `--camera`, the tool refuses and lists cameras. If a frame shows a person instead of the pedal, delete it without describing it and use the right `--camera`.
- **Lighting:** room light on, and steady between calibrating and watching. In a dark room `calibrate` still works (it prints the LED brightness it picked: dim 0.05 there) and flash/spin speeds read right, but a lit switch's glow can make a dark neighbor read lit: on the DUO always (`selftest` fails), on the STD10 when only a few switches are lit. Ask for light before trusting an `off` in the dark. If `selftest` results flip between runs with no code or aim change, suspect changing light before touching the tool. If `watch` reports well under 30 fps, there's too little light for that camera.
- **Camera disappears mid-run** ("camera stopped delivering frames", or "no camera matching"): check `camgrab --list` (the tool compiles it to the temp dir). A camera dropping off USB usually means a bus-powered hub; ask the user to replug it or power the hub.
- **Unattended runs** (background jobs, overnight): the Mac idle-sleeps once the user is away, and while it sleeps (or sits in dark wake) the camera delivers no frames: "camera stopped delivering frames". Keep it awake for the session with `caffeinate -is -t SECONDS` in the background.
- **`sendmidi` fails with `fffffed0` ("Couldn't find MIDI output port") after a ~5 s wait:** the message didn't go out, and the port name is fine. While no other MIDI app is open, macOS now and then refuses a new MIDI client ([SendMIDI #66](https://github.com/gbevin/SendMIDI/issues/66)). Run it again; for repeated sends, feed one `sendmidi dev PORT --` on stdin.
- `selftest` and `calibrate` stop the firmware over the REPL and reload it after (Ctrl-D). They don't change the pedal's files.
- A DUO/ONE segment display stays blank while idle; a dark pedal may still be running.
