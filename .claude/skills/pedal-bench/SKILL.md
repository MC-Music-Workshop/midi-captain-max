---
name: pedal-bench
description: Test firmware or a PR on the real pedals on this Mac's bench (STD10 + DUO2): check nobody else is using them, load a test config and always restore the user's, install a build and put the release back, drive the pedals over MIDI, measure per-message cost, and check LEDs (off/solid/flash/spin and their speeds) and the STD10 screen through the bench webcam with tools/bench/led-cam.py. Use when bench-testing anything on hardware, verifying LEDs or screen output, running the demo show or a MIDI load test, or when the bench camera or pedal was moved and needs recalibrating.
---

# Pedal bench

The bench is this Mac: an STD10 and a DUO2 on USB and a webcam looking straight down at them. `docs/bench-tests.md` has the automated suite (`tools/bench/run.sh`), pass criteria and camera setup. The scripts below assume this Mac's pedals; the user's config backups and past recordings stay out of the repo:

```bash
B=~/.claude/midi-captain-max-release-checks
```

| Path | What it is |
|---|---|
| `$B/configs/{std10,duo2}-config-user.json` | backups of the user's own configs |
| `tools/bench/hard-reset.py PORT VOLUME` | reset like a power cycle, print the boot log, `PASS` if clean |
| `tools/bench/demo/configs.py` | writes the show's demo configs to `$B/demo/` from the backups (run after the user changes a config) |
| `tools/bench/demo/show.py [HANDS_ON_S]` | LED show on both pedals; `SHOW_REC=DIR` records sends, camera brightness per LED and serial output. Restores the user's configs at the end, also on Ctrl-C |
| `tools/bench/demo/analyze.py DIR/log.json` | MIDI-to-LED lag, burst spread and the firmware's `[MIDI RX]` numbers from a recording |
| `$B/demo/baseline-v1.17.0/`, `$B/demo/pr250-fix-build/` | recordings to compare a build against |

## 1. Before touching a pedal

- **Other sessions use the same bench.** Run `ListAgents`; if one is doing bench work, message it and wait. A deploy, reset, REPL stop or config copy silently breaks another session's test.
- **Look at what's on each pedal:**

  ```bash
  ls /dev/cu.usbmodem*; sendmidi list
  for d in STD10 DUO2; do echo "$d: $(cat /Volumes/$d/VERSION.txt) config $(shasum /Volumes/$d/config.json | cut -c1-8)"; done
  shasum $B/configs/*-config-user.json | cut -c1-8
  ```

  A build you didn't install, or a config that doesn't match its backup, means someone else is testing or a run didn't restore. Ask before going on.
- Port names change on replug. `hard-reset.py` prints the config's buttons, which tells the pedals apart; MIDI ports `(1)` and `(2)` can only be told apart by sending to one.
- Installing firmware needs the user's go: it changes what they play on.

## 2. Load a test config, always restore

```bash
cp TEST.json /Volumes/STD10/config.json && sync
python3 tools/bench/hard-reset.py /dev/cu.usbmodem211401 /Volumes/STD10     # expect PASS boot log clean
# ... test ...
cp $B/configs/std10-config-user.json /Volumes/STD10/config.json && sync
python3 tools/bench/hard-reset.py /dev/cu.usbmodem211401 /Volumes/STD10
```

- Check a test config first with the loader of the firmware you'll run: from `firmware/dev`, `validate_config()` in `core/config.py` prints the same warnings the pedal would.
- **STD10: turn both expression inputs off on every page** (`"expression": {"exp1": {"enabled": false, "cc": 12, "label": "EXP1"}, "exp2": {"enabled": false, "cc": 13, "label": "EXP2"}}`). The bench jacks are empty and float; left on (the default when a page leaves them out), they drift and send CC12/CC13 (#160).
- Keep `dev_mode` on (copy it from the user's config) so the drive stays mounted.
- Never refresh a backup from a drive unless the user says they changed their config: the drive may hold a test config.

## 3. Install a build, put the release back

- **A PR:** `wt switch BRANCH` from the main checkout, then `./tools/deploy.sh /Volumes/STD10` from the worktree. It keeps `config.json`, stamps `VERSION.txt` from `git describe` and doesn't reload: hard-reset after.
- **A branch behind main:** bench it merged with main, since that's what main will run. Build the merge as a local commit; the branch stays untouched and nothing is pushed:

  ```bash
  TREE=$(git merge-tree --write-tree origin/main HEAD)   # fails on a conflict
  git checkout --detach "$(git commit-tree "$TREE" -p HEAD -p origin/main -m 'LOCAL TEST ONLY')"
  # deploy, test, then: git checkout BRANCH
  ```

- **Put the release back** (the version `VERSION.txt` showed in step 1) with the release zip's own `deploy.sh`, which stamps the plain version:

  ```bash
  D=$(mktemp -d)
  gh release download v1.17.0 -R MC-Music-Workshop/midi-captain-max -p 'midicaptain-firmware-*.zip' -D "$D"
  unzip -q "$D"/*.zip -d "$D/pkg" && bash "$D/pkg/deploy.sh" /Volumes/STD10
  ```

  Then hard-reset, and check `VERSION.txt` and the config hash against step 1.

## 4. Drive over MIDI

```bash
sendmidi dev "Pico Midi Captain- usb_midi.ports[0] (1)" ch 1 cc 20 127
```

For many messages, feed one `sendmidi dev PORT ch 1 --` on stdin. A page jump (`page_control` CC) is applied on the next loop pass, and an STD10 page redraw takes about half a second: wait before checking.

## 5. Measure load

With `dev_mode` on, the firmware prints `[MIDI RX] N msgs/s, avg X us/msg` once a second while messages arrive, and `ram low-water: N bytes`. For a before/after, record the show on the release and on the build (`SHOW_REC=DIR python3 tools/bench/demo/show.py 5`), then `analyze.py` both.

- A gap between reports isn't a stall: reports print only in seconds that had messages, and the show has pauses.
- The average mixes switch messages with ones that match nothing (about 3 ms), so a pedal with few switches understates what one switch message costs.
- STD10 costs measured for #250: about 30 ms per status-line redraw, about 12 ms for the switch's LED and tile.

## 6. LEDs through the camera

1. **Check the rig:** `python3 tools/bench/led-cam.py selftest --serial PORT`. `PASS`: go to step 3.
2. **`FAIL` or "no LED map": recalibrate.** `python3 tools/bench/led-cam.py calibrate --serial PORT` (add `--camera N60` the first time). It ends with its own selftest. Look at `~/.cache/midi-captain/led-cam/<device>.png`: three separate green boxes on each switch. If it can't find LEDs or boxes overlap, `snap /tmp/aim.png`, look at it, and ask the user to re-aim (every switch in view, straight down, each ring more than ~60 px across).
3. **Drive and watch:** set states with `sendmidi`, then

   ```bash
   python3 tools/bench/led-cam.py watch --map DEVICE --expect "1=solid,2=flash:250,3=spin:120" --snap /tmp/watch.png
   ```

   Speeds are `speed_ms` as configured. Colors aren't checked: look at the `--snap` frame.

## 7. The STD10 screen through the camera

```bash
python3 tools/bench/led-cam.py snap --screen /tmp/screen-1.png
```

It crops the screen out of the frame, placed from the saved `std10` map (recalibrate if the camera moved), and enlarges it 2×; then look at the PNG. Take one after each step, about a second after the MIDI that changed it. It shows on vs off, outline vs filled boxes and the text clearly; not exact shades, and dimmed labels barely show. The bright bar at the screen's left edge is glare on its window.

## Gotchas

- **Camera privacy:** use only the bench camera. Without a saved map and without `--camera`, the tool refuses and lists cameras. If a frame shows a person instead of the pedal, delete it without describing it and use the right `--camera`.
- **Lighting:** room light on, and steady between calibrating and watching. In a dark room `calibrate` still works (it prints the LED brightness it picked: dim 0.05 there) and flash/spin speeds read right, but a lit switch's glow can make a dark neighbor read lit: on the DUO always (`selftest` fails), on the STD10 when only a few switches are lit. Ask for light before trusting an `off` in the dark. If `selftest` results flip between runs with no code or aim change, suspect changing light. If `watch` reports well under 30 fps, there's too little light.
- **Camera disappears mid-run** ("camera stopped delivering frames", or "no camera matching"): check `camgrab --list` (compiled to the temp dir). A camera dropping off USB usually means a bus-powered hub; ask the user to replug it.
- **Unattended runs:** the Mac idle-sleeps once the user is away, and then the camera delivers no frames. Keep it awake with `caffeinate -is -t SECONDS` in the background.
- **`sendmidi` fails with `fffffed0` ("Couldn't find MIDI output port") after a ~5 s wait:** the message didn't go out; the port name is fine. While no other MIDI client is open, macOS sometimes refuses a new one ([SendMIDI #66](https://github.com/gbevin/SendMIDI/issues/66), #232). Run it again; for repeated sends, keep one `sendmidi dev PORT --` open.
- `selftest`, `calibrate` and `hard-reset.py` use the serial port: close `screen` and the Config Editor's serial console. `selftest` and `calibrate` stop the firmware and reload it after; they don't change the pedal's files.
- A DUO/ONE segment display stays blank while idle; a dark pedal may still be running.
