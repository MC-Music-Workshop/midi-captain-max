# Bench Tests

Hardware tests that run against a real pedal from a Mac. The automated ones live in `tools/bench/` and print `PASS`/`FAIL`. LED looks and speeds are checked with a webcam ([Camera LED checks](#camera-led-checks-led-campy)); the rest of the manual tests are judged by watching the pedal.

**How:** run the whole automated suite and get a markdown table for the release notes:

```bash
tools/bench/run.sh              # NANO4
tools/bench/run.sh --gap 0.5    # STD10: it redraws a page more slowly
```

Run it before tagging a firmware release (see [`.github/AGENTS.md`](../.github/AGENTS.md#release-process)).

---

## Setup

You need:

- `sendmidi` and `receivemidi`: `brew install gbevin/tools/sendmidi gbevin/tools/receivemidi`
- A USB-to-DIN MIDI cable (the tests expect the port name `USB MIDI Interface`; override with `--din-port`)
- **One** pedal connected. Every MIDI Captain enumerates under the same port name (`Pico Midi Captain- usb_midi.ports[0]`), so a second pedal makes the target ambiguous. If two stay connected, name the one under test: `--pedal-port` (macOS adds ` (1)` and ` (2)` to the names), `--serial`, and `--fw-version` (`run.sh` stops if it finds two pedal drives and no `--fw-version`).

Wiring: pedal on USB the whole time; USB-to-DIN cable **OUT** into the pedal's **MIDI IN**.

### Putting a bench config on the pedal

Each test names the config it needs; they live in [`tools/bench/configs/`](../tools/bench/configs/).

**How:**

1. Unplug the pedal. Hold the top-left switch (switch 1 / `KEY0`) while plugging in USB. Performance mode hides the drive; the held switch mounts it.
2. Copy the bench config onto the drive as `config.json`:

   ```bash
   cp tools/bench/configs/nano4-207-serial-din-test.json /Volumes/<drive>/config.json
   ```

3. Eject the drive, then unplug and replug USB **without** holding a switch.

| Config | Used by | What it has |
|--------|---------|-------------|
| `nano4-207-serial-din-test.json` | `din-count.sh`, `serial-stall.py`, `run.sh` | 2 pages × 4 note toggles (notes 60–63, Ch 4 via `global_channel: 3`), `page_control` jump on CC100, `off_mode: off` |
| `std10-207-serial-din-test.json` | Same as above, on an STD10 | The NANO4 config's 2 pages with 10 note toggles each (notes 60–69), expression inputs off (empty jacks drift and send CCs, #160), `dev_mode` on so the drive stays mounted |
| `nano4-200-keytimes-rx-test.json` | Manual keytimes host-sync check | Two `keytimes` buttons with `short_cc_receive`/`long_cc_receive`, a CC toggle, a note toggle |

On another device, change `device` and adjust the button count; `tests/test_bench.py` checks every file in `configs/` against `config.schema.json` and the firmware validator.

---

## Automated tests

All scripts take `--pedal-port NAME` (and `--din-port NAME` where DIN is involved). Run `sendmidi list` to see port names. Each prints one `PASS ...` or `FAIL ...` line last and exits nonzero on `FAIL`.

The scripts send every message through one long-running `sendmidi dev <port> --` process (`--` reads commands from stdin). While no other MIDI client is open, macOS sometimes refuses a new one (CoreMIDI error -304, "Couldn't find MIDI output", after a ~5 s stall), so one `sendmidi` per message makes the tests fail with no pedal fault. It fails from macOS 26.7 on and only stalls on 15; with a `receivemidi` or a DAW open, short-lived clients are fast on every version (#232). It happens with no pedal attached (IAC Driver bus) and with a minimal CoreMIDI program, so it's the OS, not `sendmidi`. Run one-off `sendmidi`/`receivemidi` commands by hand as usual, but keep repeated sends in one process.

### DIN receive count (`din-count.sh`)

Checks that the pedal receives every message on its DIN MIDI IN while busy repainting. Sends `N` (default 100) alternating note 60 on/off on Ch 4 through the DIN cable and counts what the pedal forwards back over USB via its default-on DIN→USB thru. Every note toggles button 1, so every message forces a repaint.

- `paced`: one message every 60 ms (control)
- `burst`: all `N` in one `sendmidi` call, back to back at 31250 baud

**How:**

```bash
tools/bench/din-count.sh          # N = 100
tools/bench/din-count.sh 500
```

**Pass:** `paced N/N` and `burst N/N`. Fails fast if either MIDI port is missing.

### Serial console stall (`serial-stall.py`)

Checks that a serial console left open but unread (like a suspended `screen`) doesn't slow down or wedge the pedal. Flips pages via `page_control` CC100 (jump 0/1) once per 0.25 s, so the pedal prints one `[PAGE]` line per flip, and watches every send for errors or blocking.

- `read`: keeps reading the console (baseline; default 200 flips, ~1 min)
- `hold`: opens the console and never reads, then drains at the end (default 2000 flips, ~8 min: enough to overflow the host's buffer). Then it probes: 10 more flips 1 s apart while reading the console. A wedged pedal prints none of them.

**How:**

```bash
python3 tools/bench/serial-stall.py read
python3 tools/bench/serial-stall.py hold
python3 tools/bench/serial-stall.py hold --flips 3000 --serial /dev/cu.usbmodem1101
```

Close `screen` and the Config Editor's serial console first. If page changes arrive faster than the pedal redraws a page, it merges them: no `[PAGE]` line, same final page. Keep `--gap` at 0.25 s or more on a NANO4 and 0.5 s on an STD10, whose redraw time varies by firmware: at 0.35 s, `v1.15.0` delivered 100/100 lines and a December build (#246) 47/60; 0.45 s and 0.5 s delivered 60/60. During a `hold` run you can also press a footswitch to confirm the pedal still responds.

**Pass:** no send that failed or blocked over 0.2 s; in `read` mode also `[PAGE]` lines == flips (±2, `--tolerance`); in `hold` mode the probe's `[PAGE]` lines == 10 (±2). The `hold` run's own line count and bytes buffered are informational.

---

## Baseline results

Device NANO4, macOS, 2026-10-17.

| Test | Firmware | Result |
|------|----------|--------|
| DIN receive count, paced | `receiver_buffer_size=64` | 100/100 |
| DIN receive count, burst | `receiver_buffer_size=64` | 52, 53, 52 of 100 (three runs): **FAIL** |
| DIN receive count, burst | `receiver_buffer_size=512` | 100/100 (four runs). Draining the burst takes ~5.7 s (~57 ms per repainting note, see #208) |
| Serial console stall, `hold` | per-event prints on (`main` at `f8ddd56`) | No stall. macOS buffered ~44.9 KB (1,726 lines), then dropped the rest; the pedal kept flipping pages |

Device STD10, macOS 27.2, 2026-11-07, firmware `v1.15.0-beta.3` (same commit as `v1.15.0`), `std10-207-serial-din-test.json`, `run.sh --gap 0.4`.

| Test | Result |
|------|--------|
| DIN receive count | PASS: paced 100/100, burst 100/100 |
| Serial console stall, `read` | PASS: 200 flips, 200 `[PAGE]` lines, 0 failed sends |
| Serial console stall, `hold` | PASS: 2000 flips, 0 failed sends, probe 10/10. macOS 27.2 kept all 2,000 lines (77 KB) and delivered them within ~0.5 s of reading. A separate check during a hold: DIN→USB thru answered all 40 pings, slowest 93 ms, the same as with the console read |
| One `sendmidi` per message (before this change) | `read` and `hold` FAIL from the host: a failed send every ~10 s, then a ~5 s stall. DIN receive count still passed |

Linux and Windows hosts are untested.

---

## Camera LED checks (`led-cam.py`)

A webcam watches the pedal while the host drives its LEDs over MIDI. `tools/bench/led-cam.py` reports what each switch shows (`off`, `solid`, `flash` or `spin`) and measures the flash/spin speed. With `--expect` it prints `PASS`/`FAIL` like the other bench scripts. It's quicker and more consistent than judging by eye, and a coding agent can run it end to end.

### Setup

- A USB webcam aimed straight down at the pedal, with every switch's LEDs in view. A cheap webcam is enough if it holds 30 fps at 1280×720: on our bench a NexiGo N60 did, while a Microsoft LifeCam ran at 15 fps, which blurs fast flashes. A dedicated bench camera saves re-aiming (and re-calibrating) a desk webcam every time.
- Steady room light, on. The webcam picks its exposure from the scene and these cameras can't be set manually. In a dark room it turns the exposure all the way up. `calibrate` copes: it lights each LED dim first (a bright one would flood its neighbors) and switches to bright only when the dim LEDs don't stand out, as in room light. Flash and spin speeds then read right in the dark, but a lit switch's glow can make a dark neighbor read lit: on the DUO always (`selftest` fails), on the STD10 when only a few switches are lit. The light must not change between calibrating and watching (sunlight moving across the desk, a flickering lamp, a handheld flashlight); recalibrate if it does. If `watch` reports well under 30 fps, add light.
- The Swift toolchain (Xcode or its command line tools), which a Mac that builds the Config Editor already has. Capture runs through `tools/bench/camgrab.swift`, compiled on first use and cached in the temp directory.
- Camera access for the terminal app: System Settings → Privacy & Security → Camera. The first run asks.
- The pedal's serial port free (close `screen` and the Config Editor's serial console). `calibrate` uses the REPL.

Pick the camera with `--camera` (a substring of its name). Without it, the tool uses the camera from the last calibration, or lists the cameras and stops, so it never silently picks the Mac's own.

### How

Find the pedal's serial port with `ls /dev/cu.usbmodem*` (with two pedals, `calibrate` and `selftest` print which device they reached).

1. **Check the rig** before a session, or whenever the desk got bumped: plays known patterns (off, solid, flash, spin at set speeds) from the REPL at the firmware's LED brightness and checks the camera reads them back with the saved map. Every switch lights at least once. The firmware stops for under a minute, then reloads.

   ```bash
   python3 tools/bench/led-cam.py selftest --serial /dev/cu.usbmodem1101
   ```

   `PASS`: go to step 3. `FAIL` or "no LED map": recalibrate (step 2).

2. **Calibrate** (first time, or after `selftest` fails): lights each LED white in turn, finds it in the frame, saves the map for that device, then runs `selftest`. The firmware stops for a minute or two. Name the camera the first time; later runs reuse it.

   ```bash
   python3 tools/bench/led-cam.py --camera N60 snap /tmp/aim.png     # aim: every switch in frame?
   python3 tools/bench/led-cam.py --camera N60 calibrate --serial /dev/cu.usbmodem1101
   ```

   Maps go to `~/.cache/midi-captain/led-cam/<device>.json`, with `<device>.png` beside it: every LED lit with a green box on each, three separate boxes per switch. Each LED alone lights its switch's whole ring, so its box is placed where it outshines the other two. If calibration can't find an LED, or a switch's boxes overlap (a spin then reads as a flash), re-aim or move the camera closer and calibrate again.

3. **Drive and watch:** set the switch states over MIDI, then record for a few seconds:

   ```bash
   P="Pico Midi Captain- usb_midi.ports[0]"
   sendmidi dev "$P" ch 1 cc 20 127 cc 21 127
   python3 tools/bench/led-cam.py watch --map std10 --expect "1=solid,2=flash:250,10=off" --snap /tmp/std10-watch.png
   ```

   `--map` takes the device name (`std10`, `duo2`, ...) or a map path. `--expect` takes `SWITCH=off|solid|flash:MS|spin:MS`, with the speed (`speed_ms`) as configured. Switches you leave out are reported but not checked. Record for at least three cycles of the slowest animation (`--seconds`, default 4).

**Pass:** every expected switch matches its look, and its period is within 1.5 camera frames (50 ms at 30 fps) or 8% of the configured period, whichever is larger. A flash period is 2 × `speed_ms` (on, then off); a spin period is 3 × `speed_ms` (one step per LED).

Colors aren't checked automatically. Glare from the switch rings makes camera colors unreliable, so look at the `--snap` frame (or have the agent look) to confirm them.

### Screen checks (STD10)

The STD10's screen sits between the switch rows, in the camera's view. `snap --screen` saves only the screen, enlarged 2×, placed from the saved `std10` LED map (recalibrate if the camera moved):

```bash
python3 tools/bench/led-cam.py snap --screen /tmp/screen-1.png
```

Take one after each step, about a second after the MIDI that changed it, and look at it. It shows on vs off, outline vs filled label boxes and the text clearly, but not exact shades, and dimmed labels barely show. The #245 label settings (Dim, None, Invert) were checked this way.

### LED styles example (#239)

Needs firmware with LED styles and `firmware/dev/config-example-led-styles.json` on an STD10:

```bash
P="Pico Midi Captain- usb_midi.ports[0]"
sendmidi dev "$P" ch 1 cc 20 127 cc 21 127 cc 22 127 cc 23 127 cc 24 0 cc 60 1
python3 tools/bench/led-cam.py watch --map std10 \
  --expect "1=solid,2=flash:250,3=spin:120,4=spin:200,5=flash:600,6=flash:250,7=solid"
sendmidi dev "$P" ch 1 cc 60 2 cc 23 0
python3 tools/bench/led-cam.py watch --map std10 --expect "4=solid,6=spin:150"
```

### Notes

- Two pedals connected get port names `Pico Midi Captain- usb_midi.ports[0] (1)` and `(2)`. Send to a port and watch that pedal's serial console to tell which is which.
- A DUO's or ONE's segment display stays blank while idle (see [Manual tests](#manual-tests)), so a pedal that looks dark may still be running.
- **Cross-platform alternative:** `camgrab.swift` is macOS-only. `ffmpeg` can supply the same frames on Linux (`-f v4l2`) and Windows (`-f dshow`), as well as macOS (`-f avfoundation`): `ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i 0 -f rawvideo -pix_fmt bgra -`, with each frame's timestamp coming from `-vf showinfo`. We chose Swift because it adds no install. In testing, `ffmpeg`'s avfoundation input also ran the same webcam at 15 fps where `camgrab` got 30.

---

## Manual tests

These need a person watching the LEDs or display.

A DUO or ONE's segment display stays blank while idle, and its LEDs are dark when the config uses `off_mode: off`, so a dark pedal may still be running fine. Before judging it from the LEDs or a camera, make it show something: press a switch or send a message that lights one.

**How:** this turns on the switch mapped to CC 20 on Ch 1. Use a CC and channel from the pedal's config:

```bash
sendmidi dev "Pico Midi Captain- usb_midi.ports[0]" ch 1 cc 20 127
```

To check whether it's alive without looking, see whether its serial port enumerates: `ls /dev/cu.usbmodem*`.

### MIDI RX flood (`tools/visibox-flood.sh`)

Simulates Visibox omni-mode LED feedback (#205): notes 60–69 on all 16 channels every ~300 ms, plus 3× bursts on each clip change.

**How:**

```bash
tools/visibox-flood.sh "Pico Midi Captain- usb_midi.ports[0]" 30
```

**Pass:** the LEDs follow the playing clip without lag, settle on the last note within a moment of the flood stopping, then stay still. `Rejected sends: 0`.

### Keytimes host sync (#200)

Checks that when the host sets a `keytimes` button's state, the next press fires the entry *after* the host's, not the same one again. Needs `nano4-200-keytimes-rx-test.json`.

**How:** watch what the pedal sends in one terminal, set state from another:

```bash
receivemidi dev "Pico Midi Captain- usb_midi.ports[0]"
sendmidi dev "Pico Midi Captain- usb_midi.ports[0]" ch 4 cc 20 0    # KT1 short -> S-OFF
```

**Pass:**

- After `cc 20 0`, KT1 shows `S-OFF` and a short press sends CC20 127 (`S-ON`).
- After `cc 21 64`, KT1 shows `L-B` and a long press sends CC21 127 (`L-C`).
- After `cc 24 20`, KT2 shows `P2` and a press sends CC24 30 (`P3`).
