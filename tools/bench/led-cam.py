#!/usr/bin/env python3
"""Camera LED check: watch a pedal's LEDs through a webcam and report what each switch shows.

  snap OUT.png [--screen]            save one frame, to aim the camera (--screen: only an STD10's screen, 2x)
  selftest --serial PORT             check the saved map still lines up (after a bump, recalibrate)
  calibrate --serial PORT            find each LED in the frame, save the map, then selftest
  watch --map DEVICE [--expect SPEC] classify each switch: off, solid, flash or spin, with speed

Maps are saved per device in ~/.cache/midi-captain/led-cam/ (std10.json, duo2.json, ...).

Capture runs through camgrab.swift (macOS), compiled on first use and cached in
the temp directory. Standard library only. See docs/bench-tests.md, "Camera LED checks".
"""

import argparse
import hashlib
import json
import os
import re
import select
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import tty
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAMGRAB_SRC = HERE / "camgrab.swift"
LEDS_PER_SWITCH = 3
FIRMWARE_BRIGHTNESS = 0.3  # code.py's NeoPixel brightness; selftest plays its patterns at it
# Calibration lights each LED dim first: in a dark room the webcam turns its exposure all the
# way up, and a bright LED floods its neighbors. In room light a dim LED barely registers, so
# when the LEDs don't stand out clearly (median dark->lit change), it lights them bright.
LOCATE_BRIGHTNESS = (0.05, 0.5)
CLEAR_CHANGE = 150
MIN_SWING = 30         # 0-255 channel swing that counts as an LED changing
MOVING_FRACTION = 0.35  # ...and at least this much of its calibrated dark->lit range: a solid
                        # LED near saturation jitters ~25 levels, camera drift ~25% of the range
LIT_FRACTION = 0.25     # of the calibrated dark->lit range, above which an LED counts as lit
SAME_PHASE = 0.2        # LEDs whose rises are within this fraction of a period flash together
MAPS = Path.home() / ".cache" / "midi-captain" / "led-cam"
SELFTEST_SECONDS = 5
# Lighting the pattern brightens the scene, and the webcam keeps adapting (exposure, gain,
# white balance) for over a second, enough to read a solid LED as changing.
SELFTEST_SETTLE = 3
# Cycled across switches by selftest_rounds(); spin and flash first so small pedals see them,
# then off beside a flash: one switch's glow can reach a dark neighbor (the DUO's, in a dark room).
SELFTEST_LOOKS = ["spin:150", "flash:250", "off", "solid", "spin:300",
                  "flash:600", "spin:120", "flash:150", "solid", "off"]


# --- Analysis (pure; covered by tests/test_led_cam.py) ---------------------------

def median(xs):
  s = sorted(xs)
  n = len(s)
  return (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2) if n else None


def led_wave(samples):
  """Per-LED summary from [(t, (r, g, b)), ...]: the channel that changes most,
  its range, rising-edge times and period (s)."""
  best = max(range(3), key=lambda c: max(s[1][c] for s in samples) - min(s[1][c] for s in samples))
  vals = [s[1][best] for s in samples]
  lo, hi = min(vals), max(vals)
  mid = (lo + hi) / 2
  rises = [samples[i][0] for i in range(1, len(vals)) if vals[i] > mid >= vals[i - 1]]
  period = median([b - a for a, b in zip(rises, rises[1:])])
  return {"swing": hi - lo, "rises": rises, "period": period,
          "level": max(sum(s[1][c] for s in samples) / len(samples) for c in range(3))}


def classify(leds, dark, lit):
  """Classify one switch from its three LEDs' samples.

  leds: three [(t, (r, g, b)), ...] lists. dark/lit: per-LED calibrated
  brightness (max channel) when off and when lit white.
  Returns {"look": off|solid|flash|spin|changing, "speed_ms", "period_ms"}.
  """
  waves = [led_wave(s) for s in leds]
  # Is the switch changing at all? Then time every LED that moves: in a spin, a box
  # that also catches its neighbors' light can swing well under MOVING_FRACTION.
  if not any(w["swing"] >= max(MIN_SWING, MOVING_FRACTION * (hi - lo)) for w, lo, hi in zip(waves, dark, lit)):
    on = any(w["level"] > lo + LIT_FRACTION * (hi - lo) for w, lo, hi in zip(waves, dark, lit))
    return {"look": "solid" if on else "off", "speed_ms": None, "period_ms": None}
  periodic = [w for w in waves if w["swing"] >= MIN_SWING and w["period"]]
  if not periodic:
    return {"look": "changing", "speed_ms": None, "period_ms": None}
  period = median([w["period"] for w in periodic])
  ref = periodic[0]["rises"][0]
  # Offset of each LED's first rise from the reference, wrapped to +/- half a period.
  offsets = [((w["rises"][0] - ref) / period + 0.5) % 1 - 0.5 for w in periodic]
  together = all(abs(o) <= SAME_PHASE for o in offsets)
  look = "flash" if together else "spin"
  frames = 2 if together else LEDS_PER_SWITCH
  return {"look": look, "speed_ms": round(period * 1000 / frames), "period_ms": round(period * 1000)}


def parse_expect(spec):
  """"1=solid,2=flash:250,3=spin:120,6=off" -> {1: ("solid", None), 2: ("flash", 250), ...}"""
  out = {}
  for part in filter(None, (p.strip() for p in spec.split(","))):
    m = re.fullmatch(r"(\d+)=(off|solid|flash|spin)(?::(\d+))?", part)
    if not m:
      raise ValueError(f"bad --expect entry {part!r}; use N=off|solid|flash:MS|spin:MS")
    look, ms = m.group(2), m.group(3)
    if look in ("flash", "spin") and not ms:
      raise ValueError(f"{part!r}: flash and spin need a speed, e.g. {m.group(1)}={look}:250")
    out[int(m.group(1))] = (look, int(ms) if ms else None)
  return out


def selftest_rounds(switches):
  """Expectations for selftest: round r gives switch N look N-1+r from
  SELFTEST_LOOKS, with rounds added until off, solid, flash and spin have each
  been shown and every switch has been lit (an expected "off" alone proves
  nothing about where the map thinks a switch is)."""
  rounds, looks, lit = [], set(), set()
  while looks != {"off", "solid", "flash", "spin"} or len(lit) < switches:
    r = len(rounds)
    spec = {sw: SELFTEST_LOOKS[(sw - 1 + r) % len(SELFTEST_LOOKS)] for sw in range(1, switches + 1)}
    rounds.append(parse_expect(",".join(f"{sw}={look}" for sw, look in spec.items())))
    looks |= {look.split(":")[0] for look in spec.values()}
    lit |= {sw for sw, look in spec.items() if look != "off"}
  return rounds


def check(result, look, speed_ms, frame_ms=33):
  """True when a classify() result matches the expected look and speed.
  Speed passes within 1.5 camera frames or 8% of the expected period."""
  if result["look"] != look:
    return False
  if speed_ms is None:
    return True
  period = speed_ms * (2 if look == "flash" else LEDS_PER_SWITCH)
  return abs(result["period_ms"] - period) <= max(1.5 * frame_ms, 0.08 * period)


# --- Camera -------------------------------------------------------------------

def camgrab_binary():
  src = CAMGRAB_SRC.read_bytes()
  out = Path(tempfile.gettempdir()) / f"midicaptain-camgrab-{hashlib.sha1(src).hexdigest()[:12]}"
  if not out.exists():
    print("Compiling camgrab.swift (first run only)...", file=sys.stderr)
    subprocess.run(["swiftc", "-O", str(CAMGRAB_SRC), "-o", str(out)], check=True)
  return out


def roi_rgb(px, width, box):
  x0, y0, x1, y1 = box
  r = g = b = 0
  for y in range(y0, y1):
    row = px[(y * width + x0) * 4:(y * width + x1) * 4]
    b += sum(row[0::4])
    g += sum(row[1::4])
    r += sum(row[2::4])
  n = (x1 - x0) * (y1 - y0)
  return (r / n, g / n, b / n)


class Camera:
  """Streams camgrab frames on a thread. Keeps the newest frame; while recording,
  stores each frame's (t, [rgb per box]) instead of the pixels."""

  def __init__(self, device=None, width=1280, height=720):
    cmd = [str(camgrab_binary()), "--width", str(width), "--height", str(height)]
    if device:
      cmd += ["--device", device]
    self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    header = self.proc.stdout.readline()
    if not header:
      sys.exit("FAIL camera did not start (see the camgrab message above)")
    info = json.loads(header)
    self.w, self.h = info["width"], info["height"]
    self.cond = threading.Condition()
    self.frame, self.t, self.boxes, self.rec = None, 0.0, None, None
    threading.Thread(target=self._read, daemon=True).start()
    self.frame_after(time.monotonic() + 2)  # auto-exposure settles

  def _read(self):
    size = self.w * self.h * 4
    while True:
      t = self.proc.stdout.read(8)
      px = self.proc.stdout.read(size)
      if len(px) < size:
        return
      ts = struct.unpack("<d", t)[0]
      stats = [roi_rgb(px, self.w, b) for b in self.boxes] if self.rec is not None else None
      with self.cond:
        self.frame, self.t = px, ts
        if self.rec is not None:
          self.rec.append((ts, stats))
        self.cond.notify_all()

  def frame_after(self, t):
    """The first frame captured at or after monotonic time t.

    Frames carry their capture time on the same clock as time.monotonic(), so
    this stays right even when the reader falls behind (it does while the main
    thread is busy): counting frames would hand back stale ones.
    """
    with self.cond:
      if not self.cond.wait_for(lambda: self.t >= t, timeout=max(t - time.monotonic(), 0) + 5):
        sys.exit("FAIL camera stopped delivering frames")
      return self.frame

  def settled(self):
    """A frame showing what the LEDs do now: captured 50 ms after this call
    (longer than one exposure at 30 fps)."""
    return self.frame_after(time.monotonic() + 0.05)

  def record(self, seconds, boxes):
    self.boxes = boxes
    start = time.monotonic()
    with self.cond:
      self.rec = []
    self.frame_after(start + seconds)
    with self.cond:
      rec, self.rec = self.rec, None
    return [(t, s) for t, s in rec if t >= start]

  def close(self):
    self.proc.terminate()


def write_png(path, px, w, h, boxes=()):
  """Save a BGRA frame as PNG, outlining boxes in green."""
  rgb = bytearray(w * h * 3)
  rgb[0::3], rgb[1::3], rgb[2::3] = px[2::4], px[1::4], px[0::4]
  for x0, y0, x1, y1 in boxes:
    for x in range(max(x0 - 1, 0), min(x1 + 1, w)):
      for y in (max(y0 - 1, 0), min(y1, h - 1)):
        rgb[(y * w + x) * 3:(y * w + x) * 3 + 3] = b"\x00\xff\x00"
    for y in range(max(y0 - 1, 0), min(y1 + 1, h)):
      for x in (max(x0 - 1, 0), min(x1, w - 1)):
        rgb[(y * w + x) * 3:(y * w + x) * 3 + 3] = b"\x00\xff\x00"
  raw = b"".join(b"\x00" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))

  def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
  Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                         + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# --- Pedal REPL -----------------------------------------------------------------

class Repl:
  """Minimal raw-serial REPL driver (stdlib only, like serial-stall.py)."""

  def __init__(self, dev):
    self.fd = os.open(dev, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    tty.setraw(self.fd)
    attrs = termios.tcgetattr(self.fd)
    attrs[4] = attrs[5] = termios.B115200
    termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
    # A Ctrl-C that lands while code.py is still booting leaves "Press any key to enter
    # the REPL" waiting, so retry instead of assuming one Ctrl-C reaches the prompt.
    for attempt in range(3):
      os.write(self.fd, b"\x03")
      time.sleep(0.3)
      os.write(self.fd, b"\x03\r")
      try:
        self.read_until(b">>> ", 3)
        return
      except TimeoutError:
        if attempt == 2:
          raise

  def read_until(self, marker, timeout):
    buf, end = b"", time.time() + timeout
    while marker not in buf:
      if time.time() > end:
        raise TimeoutError(f"no {marker!r} from the pedal; got {buf[-200:]!r}")
      if select.select([self.fd], [], [], 0.1)[0]:
        buf += os.read(self.fd, 4096)
    return buf

  def run(self, line, timeout=5):
    """Run one line; return what it printed (without the echo and prompt)."""
    while select.select([self.fd], [], [], 0.2)[0]:  # drop stale prompts/output
      os.read(self.fd, 4096)
    os.write(self.fd, line.encode() + b"\r")
    out = self.read_until(b"\n>>> ", timeout).decode(errors="replace").replace("\r", "")
    if "Traceback" in out:
      raise RuntimeError(f"pedal REPL error running {line!r}:\n{out}")
    return out.split("\n", 1)[1].rsplit("\n>>> ", 1)[0] if "\n" in out else ""

  def restart_firmware(self):
    os.write(self.fd, b"\x04")  # Ctrl-D: soft reload back into code.py
    time.sleep(0.5)
    os.close(self.fd)


# --- Commands ---------------------------------------------------------------------

def find_led(before, lit, after, w, h, step=2):
  """Box around what brightened when the LED turned on and dimmed again when it
  turned off (sampled grid, brightest channel). Requiring both rejects changes
  elsewhere in the frame, like a running pedal redrawing its screen."""
  pts = []
  for y in range(0, h, step):
    for x in range(0, w, step):
      i = (y * w + x) * 4
      d = min(max(lit[i + c] - before[i + c] for c in range(3)),
              max(lit[i + c] - after[i + c] for c in range(3)))
      if d > 0:
        pts.append((x, y, d))
  # Keep only the blob around the strongest change, so stray changes elsewhere
  # in the frame can't drag the centroid off the LED.
  px, py, peak = max(pts, key=lambda pt: pt[2], default=(0, 0, 0))
  if peak < 40:
    return None
  hot =[(x, y, d) for x, y, d in pts if d >= peak * 0.5 and abs(x - px) <= 30 and abs(y - py) <= 30]
  tot = sum(d for _, _, d in hot)
  cx = sum(x * d for x, _, d in hot) / tot
  cy = sum(y * d for _, y, d in hot) / tot
  r = int(min(max((len(hot) * step * step / 3.14) ** 0.5, 3), 14))
  x, y = int(cx), int(cy)
  return [max(x - r, 0), max(y - r, 0), min(x + r + 1, w), min(y + r + 1, h)]


def separate(lits, k, box, w, h, step=2, reach=40):
  """Re-center LED k's box on where it outshines its siblings. A switch's three
  LEDs share one diffused ring: each LED alone lights the whole ring, and
  find_led can land all three on the same hot spot, which makes a spin look like
  a flash. Returns the box unchanged if no spot favors LED k."""
  cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
  pts = []
  for y in range(max(cy - reach, 0), min(cy + reach, h), step):
    for x in range(max(cx - reach, 0), min(cx + reach, w), step):
      i = (y * w + x) * 4
      d = min(max(lits[k][i + c] - o[i + c] for c in range(3)) for j, o in enumerate(lits) if j != k)
      pts.append((x, y, d))
  px, py, peak = max(pts, key=lambda pt: pt[2])
  if peak < MIN_SWING:
    return box
  hot = [(x, y, d) for x, y, d in pts if d >= peak * 0.5 and abs(x - px) <= 15 and abs(y - py) <= 15]
  tot = sum(d for _, _, d in hot)
  x, y = int(sum(x * d for x, _, d in hot) / tot), int(sum(y * d for _, y, d in hot) / tot)
  r = int(min(max((len(hot) * step * step / 3.14) ** 0.5, 3), 10))
  return [max(x - r, 0), max(y - r, 0), min(x + r + 1, w), min(y + r + 1, h)]


def screen_box(m):
  """Where an STD10's screen is in the frame: between switches 2-3 (top row) and 7-8
  (bottom row), found from the LED map so it follows the camera's aim."""
  def center(sw):
    bs = [led["box"] for i, led in enumerate(m["leds"]) if i // 3 + 1 == sw]
    return sum((b[0] + b[2]) / 2 for b in bs) / len(bs), sum((b[1] + b[3]) / 2 for b in bs) / len(bs)
  (x2, y2), (x3, y3), (x7, y7), (x8, y8) = (center(s) for s in (2, 3, 7, 8))
  cx, cy = (x2 + x3 + x7 + x8) / 4, (y2 + y3 + y7 + y8) / 4
  w, h = 0.45 * (x3 - x2 + x8 - x7), 0.425 * (y7 - y2 + y8 - y3)  # 90% / 85% of the switch spacing
  return [int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)]


def crop(px, w, box, scale=1):
  """The BGRA pixels inside box, each repeated scale x scale. Returns (pixels, width, height)."""
  x0, y0, x1, y1 = box
  rows = []
  for y in range(y0, y1):
    row = px[(y * w + x0) * 4:(y * w + x1) * 4]
    if scale > 1:
      row = b"".join(row[i:i + 4] * scale for i in range(0, len(row), 4))
    rows += [row] * scale
  return b"".join(rows), (x1 - x0) * scale, (y1 - y0) * scale


def default_camera(name):
  """--camera, else the camera of the most recent calibration. Never just the
  first camera: on a desk that is often the one facing the person."""
  if name:
    return name
  maps = sorted(MAPS.glob("*.json"), key=lambda p: p.stat().st_mtime)
  if maps:
    return json.loads(maps[-1].read_text())["camera"]
  cams = subprocess.run([str(camgrab_binary()), "--list"], capture_output=True, text=True).stdout
  sys.exit(f"FAIL pick the bench camera with --camera NAME (part of its name). Cameras:\n{cams}")


def map_path(arg, device=None):
  """--map is a file path, or a device name (std10, duo2, ...) for its saved map."""
  name = arg or device
  if not name:
    sys.exit("FAIL give --map: a device name like std10, or a path")
  return Path(name) if "/" in name or name.endswith(".json") else MAPS / f"{name}.json"


def load_map(arg, device=None):
  path = map_path(arg, device)
  if not path.exists():
    sys.exit(f"FAIL no LED map at {path}; run calibrate first")
  return json.loads(path.read_text())


def open_pedal(port):
  """Stop the firmware and take over the LEDs. Returns (repl, device, LED count)."""
  repl = Repl(port)
  device = repl.run("import json;print(json.load(open('/config.json'))['device'])").strip()
  spec = (HERE.parent.parent / "firmware" / "dev" / "devices" / f"{device}.py").read_text()
  count = int(re.search(r"^LED_COUNT\s*=\s*(\d+)", spec, re.M).group(1))
  # With the firmware stopped, CircuitPython mirrors the REPL on a TFT; every
  # command below would change the screen. Releasing the display freezes it
  # (code.py sets it up again on reload).
  repl.run("import displayio;displayio.release_displays()")
  # An earlier run cut short can leave `p` holding the LED pin in this REPL.
  repl.run('exec("try:\\n p.deinit()\\nexcept Exception:\\n pass")')
  repl.run(f"import board,neopixel,time;p=neopixel.NeoPixel(board.GP7,{count},brightness={FIRMWARE_BRIGHTNESS},auto_write=False)")
  return repl, device, count


def release_pedal(repl):
  repl.run("p.fill(0);p.show();p.deinit()")
  repl.restart_firmware()


def locate_leds(cam, repl, count, brightness):
  """Light each LED alone and find it. Returns (leds, missing, all-on frame)."""
  leds, missing = [], []
  repl.run(f"p.brightness={brightness};p.fill(0);p.show()")
  time.sleep(2)
  before = cam.settled()
  group = []  # (lit frame, off frame, box) for the current switch's LEDs
  for k in range(count):
    # One statement on purpose: on CP 7.3.1, `p[k]=...` then `p.show()` on its
    # own line left the LED dark (or lit a different one) in bench testing,
    # while fill + set + show together lights exactly LED k.
    repl.run(f"p.fill(0);p[{k}]=(255,255,255);p.show()")
    lit = cam.settled()
    repl.run("p.fill(0);p.show()")
    after = cam.settled()
    group.append((lit, after, find_led(before, lit, after, cam.w, cam.h)))
    before = after
    if len(group) < LEDS_PER_SWITCH and k < count - 1:
      continue
    lits = [g[0] for g in group]
    for j, (lit, off_frame, box) in enumerate(group):
      n = k - len(group) + 1 + j
      if box and len(group) > 1:
        box = separate(lits, j, box, cam.w, cam.h)
      on = max(roi_rgb(lit, cam.w, box)) if box else 0
      off = max(roi_rgb(off_frame, cam.w, box)) if box else 0
      if on - off < MIN_SWING:
        missing.append(f"{n} (brightest change {on - off:.0f} at {box})")
        leds.append(None)
      else:
        leds.append({"box": box, "dark": round(off, 1), "lit": round(on, 1)})
    group = []
  repl.run("p.fill((255,255,255));p.show()")
  allon = cam.settled()
  repl.run(f"p.fill(0);p.brightness={FIRMWARE_BRIGHTNESS};p.show()")
  return leds, missing, allon


def report(m, rec, expect):
  """Print what each switch showed; return the switches that don't match expect."""
  fps = (len(rec) - 1) / (rec[-1][0] - rec[0][0])
  frame_ms = 1000 / fps
  print(f"{len(rec)} frames at {fps:.1f} fps")
  failed = []
  for sw in range(1, len(m["leds"]) // LEDS_PER_SWITCH + 1):
    idx = range((sw - 1) * LEDS_PER_SWITCH, sw * LEDS_PER_SWITCH)
    res = classify([[(t, s[i]) for t, s in rec] for i in idx],
                   [m["leds"][i]["dark"] for i in idx], [m["leds"][i]["lit"] for i in idx])
    line = f"  switch {sw:2d}: {res['look']}"
    if res["speed_ms"]:
      line += f" {res['speed_ms']} ms (period {res['period_ms']} ms)"
    if sw in expect:
      ok = check(res, *expect[sw], frame_ms=frame_ms)
      want = expect[sw][0] + (f" {expect[sw][1]} ms" if expect[sw][1] else "")
      line += f"   [{'ok' if ok else 'FAIL'}: expected {want}]"
      if not ok:
        failed.append(sw)
    print(line)
  return failed


def run_selftest(cam, repl, m):
  """Play known patterns from the REPL and check the camera reads them back."""
  boxes = [led["box"] for led in m["leds"]]
  failed = []
  for n, expect in enumerate(selftest_rounds(len(m["leds"]) // LEDS_PER_SWITCH), 1):
    looks = {sw: (look, ms or 0) for sw, (look, ms) in expect.items()}
    code = (f"S={looks!r}\nW=(255,255,255)\nend=time.monotonic()+{SELFTEST_SECONDS + SELFTEST_SETTLE + 2}\n"
            "while time.monotonic()<end:\n"
            " ms=time.monotonic()*1000\n"
            " p.fill(0)\n"
            " for sw,(look,sp) in S.items():\n"
            "  b=3*(sw-1)\n"
            "  if look=='solid' or (look=='flash' and int(ms//sp)%2==0):\n"
            "   p[b]=W;p[b+1]=W;p[b+2]=W\n"
            "  elif look=='spin':\n"
            "   p[b+int(ms//sp)%3]=W\n"
            " p.show()\n")
    player = threading.Thread(target=repl.run, args=(f"exec({code!r})", SELFTEST_SECONDS + SELFTEST_SETTLE + 15))
    player.start()
    time.sleep(SELFTEST_SETTLE)
    rec = cam.record(SELFTEST_SECONDS, boxes)
    player.join()
    print(f"selftest round {n}:")
    failed += report(m, rec, expect)
  return not failed


def cmd_snap(args):
  if args.screen:
    m = load_map("std10")
    cam = Camera(args.camera or m["camera"], m["width"], m["height"])
    write_png(args.out, *crop(cam.settled(), cam.w, screen_box(m), 2))
  else:
    cam = Camera(default_camera(args.camera))
    write_png(args.out, cam.settled(), cam.w, cam.h)
  cam.close()
  print(f"saved {args.out}")


def cmd_calibrate(args):
  camera = default_camera(args.camera)
  cam = Camera(camera)
  repl, device, count = open_pedal(args.serial)
  try:
    for brightness in LOCATE_BRIGHTNESS:
      leds, missing, allon = locate_leds(cam, repl, count, brightness)
      if not missing and median([led["lit"] - led["dark"] for led in leds]) >= CLEAR_CHANGE:
        break
    path = map_path(args.map, device)
    path.parent.mkdir(parents=True, exist_ok=True)
    shot = path.with_suffix(".png")
    write_png(shot, allon, cam.w, cam.h, [led["box"] for led in leds if led])
    if missing:
      sys.exit(f"FAIL LEDs not seen by the camera: {missing} (check the aim, and that nothing covers them); see {shot}")
    m = {"device": device, "width": cam.w, "height": cam.h, "camera": camera, "leds": leds}
    path.write_text(json.dumps(m, indent=1))
    print(f"calibrated {count} LEDs on {device} at brightness {brightness}: {path} (boxes drawn on {shot})")
    ok = run_selftest(cam, repl, m)
  finally:
    release_pedal(repl)
    cam.close()
  if not ok:
    sys.exit(f"FAIL calibrated, but the selftest didn't read the known patterns back; look at {shot}")
  print(f"PASS calibrated and selftested {device}")


def cmd_selftest(args):
  repl, device, _ = open_pedal(args.serial)
  try:
    m = load_map(args.map, device)
    if m["device"] != device:
      sys.exit(f"FAIL the map is for {m['device']}, but this pedal is {device}")
    cam = Camera(m["camera"], m["width"], m["height"])
    try:
      ok = run_selftest(cam, repl, m)
    finally:
      cam.close()
  finally:
    release_pedal(repl)
  if not ok:
    sys.exit(f"FAIL the camera didn't read the known patterns back. If the camera or pedal moved, "
             f"recalibrate: tools/bench/led-cam.py calibrate --serial {args.serial}. If a switch that "
             f"should be off reads as its neighbor's look, the neighbor's glow is reaching it: add light.")
  print(f"PASS {device} camera map still lines up")


def cmd_watch(args):
  m = load_map(args.map)
  expect = parse_expect(args.expect) if args.expect else {}
  cam = Camera(m["camera"], m["width"], m["height"])
  rec = cam.record(args.seconds, [led["box"] for led in m["leds"]])
  if args.snap:
    write_png(args.snap, cam.settled(), cam.w, cam.h)
  cam.close()
  failed = report(m, rec, expect)
  if failed:
    sys.exit(f"FAIL switches {failed} don't match --expect")
  if expect:
    print(f"PASS {len(expect)} switches match --expect")


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--camera", help="camera name (part of it); default: the camera from the last calibration")
  sub = ap.add_subparsers(dest="cmd", required=True)
  p = sub.add_parser("snap", help="save one frame")
  p.add_argument("out")
  p.add_argument("--screen", action="store_true", help="only an STD10's screen, enlarged 2x (placed from the saved std10 map)")
  p = sub.add_parser("calibrate", help="locate each LED, then selftest (stops the firmware for a minute or two)")
  p.add_argument("--serial", required=True, help="pedal serial port, e.g. /dev/cu.usbmodem1101")
  p.add_argument("--map", help=f"where to save the map; default {MAPS}/DEVICE.json (a PNG with the LED boxes goes beside it)")
  p = sub.add_parser("selftest", help="check the saved map still lines up (stops the firmware briefly)")
  p.add_argument("--serial", required=True)
  p.add_argument("--map", help="default: the saved map for the pedal's device")
  p = sub.add_parser("watch", help="record and classify each switch")
  p.add_argument("--map", required=True, help="device name (std10, duo2, ...) or a map path")
  p.add_argument("--seconds", type=float, default=4)
  p.add_argument("--expect", help='e.g. "1=solid,2=flash:250,3=spin:120,6=off" (speeds in ms)')
  p.add_argument("--snap", help="also save a frame to this PNG")
  args = ap.parse_args()
  {"snap": cmd_snap, "calibrate": cmd_calibrate, "selftest": cmd_selftest, "watch": cmd_watch}[args.cmd](args)


if __name__ == "__main__":
  main()
