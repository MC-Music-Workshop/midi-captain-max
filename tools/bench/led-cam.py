#!/usr/bin/env python3
"""Camera LED check: watch a pedal's LEDs through a webcam and report what each switch shows.

  snap OUT.png                          save one frame, to aim the camera
  calibrate --serial PORT --map MAP     light each LED over the REPL, find it in the frame
  watch --map MAP [--expect SPEC]       classify each switch: off, solid, flash or spin, with speed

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
MIN_SWING = 30          # 0-255 channel swing that counts as an LED changing
LIT_FRACTION = 0.25     # of the calibrated dark->lit range, above which an LED counts as lit
SAME_PHASE = 0.2        # LEDs whose rises are within this fraction of a period flash together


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
  moving = [w for w in waves if w["swing"] >= MIN_SWING]
  if not moving:
    on = any(w["level"] > lo + LIT_FRACTION * (hi - lo) for w, lo, hi in zip(waves, dark, lit))
    return {"look": "solid" if on else "off", "speed_ms": None, "period_ms": None}
  periodic = [w for w in moving if w["period"]]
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
    cmd = [str(camgrab_binary()), "--width", str(width), "--height", str(height),
           "--lock-exposure-after", "1.5"]
    if device:
      cmd += ["--device", device]
    self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    header = self.proc.stdout.readline()
    if not header:
      sys.exit("FAIL camera did not start (see the camgrab message above)")
    info = json.loads(header)
    self.w, self.h = info["width"], info["height"]
    self.cond = threading.Condition()
    self.frame, self.count, self.boxes, self.rec = None, 0, None, None
    threading.Thread(target=self._read, daemon=True).start()
    self.wait(60)  # ~2 s: auto-exposure settles, then camgrab locks it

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
        self.frame = px
        self.count += 1
        if self.rec is not None:
          self.rec.append((ts, stats))
        self.cond.notify_all()

  def wait(self, frames):
    with self.cond:
      target = self.count + frames
      if not self.cond.wait_for(lambda: self.count >= target, timeout=frames / 10 + 5):
        sys.exit("FAIL camera stopped delivering frames")
      return self.frame

  def record(self, seconds, boxes):
    self.boxes = boxes
    with self.cond:
      self.rec = []
    time.sleep(seconds)
    with self.cond:
      rec, self.rec = self.rec, None
    return rec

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
    os.write(self.fd, b"\x03")
    time.sleep(0.3)
    os.write(self.fd, b"\x03\r")
    self.read_until(b">>> ", 5)

  def read_until(self, marker, timeout):
    buf, end = b"", time.time() + timeout
    while marker not in buf:
      if time.time() > end:
        raise TimeoutError(f"no {marker!r} from the pedal; got {buf[-200:]!r}")
      if select.select([self.fd], [], [], 0.1)[0]:
        buf += os.read(self.fd, 4096)
    return buf

  def run(self, line, timeout=5):
    os.write(self.fd, line.encode() + b"\r")
    out = self.read_until(b">>> ", timeout).decode(errors="replace")
    if "Traceback" in out:
      raise RuntimeError(f"pedal REPL error running {line!r}:\n{out}")
    return out

  def restart_firmware(self):
    os.write(self.fd, b"\x04")  # Ctrl-D: soft reload back into code.py
    time.sleep(0.5)
    os.close(self.fd)


# --- Commands ---------------------------------------------------------------------

def find_led(base, lit, w, h, step=2):
  """Centroid and box of what changed between two frames (green channel, sampled grid)."""
  pts, peak = [], 0
  for y in range(0, h, step):
    for x in range(0, w, step):
      i = (y * w + x) * 4 + 1
      d = lit[i] - base[i]
      if d > 0:
        pts.append((x, y, d))
        peak = max(peak, d)
  if peak < 40:
    return None
  hot = [(x, y, d) for x, y, d in pts if d >= peak * 0.5]
  tot = sum(d for _, _, d in hot)
  cx = sum(x * d for x, _, d in hot) / tot
  cy = sum(y * d for _, y, d in hot) / tot
  r = int(min(max((len(hot) * step * step / 3.14) ** 0.5, 3), 14))
  x, y = int(cx), int(cy)
  return [max(x - r, 0), max(y - r, 0), min(x + r + 1, w), min(y + r + 1, h)]


def cmd_snap(args):
  cam = Camera(args.camera, args.width, args.height)
  write_png(args.out, cam.wait(1), cam.w, cam.h)
  cam.close()
  print(f"saved {args.out}")


def cmd_calibrate(args):
  cam = Camera(args.camera, args.width, args.height)
  repl = Repl(args.serial)
  device = repl.run("import json;print(json.load(open('/config.json'))['device'])").split("\n")[1].strip()
  spec = (HERE.parent.parent / "firmware" / "dev" / "devices" / f"{device}.py").read_text()
  count = int(re.search(r"^LED_COUNT\s*=\s*(\d+)", spec, re.M).group(1))
  repl.run(f"import board,neopixel;p=neopixel.NeoPixel(board.GP7,{count},brightness=0.2,auto_write=False)")
  repl.run("p.fill(0);p.show()")
  base = cam.wait(4)
  leds, missing = [], []
  for k in range(count):
    repl.run(f"p.fill(0);p[{k}]=(255,255,255);p.show()")
    lit = cam.wait(4)
    box = find_led(base, lit, cam.w, cam.h)
    if box is None:
      missing.append(k)
      leds.append(None)
      continue
    on = max(roi_rgb(lit, cam.w, box))
    off = max(roi_rgb(base, cam.w, box))
    leds.append({"box": box, "dark": round(off, 1), "lit": round(on, 1)})
  repl.run("p.fill((255,255,255));p.show()")
  allon = cam.wait(4)
  repl.run("p.fill(0);p.show();p.deinit()")
  repl.restart_firmware()
  cam.close()
  shot = Path(args.map).with_suffix(".png")
  write_png(shot, allon, cam.w, cam.h, [led["box"] for led in leds if led])
  if missing:
    sys.exit(f"FAIL LEDs not seen by the camera: {missing} (check the aim, and that nothing covers them); see {shot}")
  Path(args.map).write_text(json.dumps(
    {"device": device, "width": cam.w, "height": cam.h, "camera": args.camera, "leds": leds}, indent=1))
  print(f"PASS calibrated {count} LEDs on {device}: {args.map} (boxes drawn on {shot})")


def cmd_watch(args):
  m = json.loads(Path(args.map).read_text())
  expect = parse_expect(args.expect) if args.expect else {}
  cam = Camera(m.get("camera"), m["width"], m["height"])
  rec = cam.record(args.seconds, [led["box"] for led in m["leds"]])
  if args.snap:
    write_png(args.snap, cam.wait(1), cam.w, cam.h)
  cam.close()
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
  if failed:
    sys.exit(f"FAIL switches {failed} don't match --expect")
  if expect:
    print(f"PASS {len(expect)} switches match --expect")


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--camera", help="camera name (substring); default: first camera")
  ap.add_argument("--width", type=int, default=1280)
  ap.add_argument("--height", type=int, default=720)
  sub = ap.add_subparsers(dest="cmd", required=True)
  p = sub.add_parser("snap", help="save one frame")
  p.add_argument("out")
  p = sub.add_parser("calibrate", help="locate each LED (interrupts the firmware briefly)")
  p.add_argument("--serial", required=True, help="pedal serial port, e.g. /dev/cu.usbmodem1101")
  p.add_argument("--map", required=True, help="output JSON; a PNG with the LED boxes is saved beside it")
  p = sub.add_parser("watch", help="record and classify each switch")
  p.add_argument("--map", required=True)
  p.add_argument("--seconds", type=float, default=4)
  p.add_argument("--expect", help='e.g. "1=solid,2=flash:250,3=spin:120,6=off" (speeds in ms)')
  p.add_argument("--snap", help="also save a frame to this PNG")
  args = ap.parse_args()
  {"snap": cmd_snap, "calibrate": cmd_calibrate, "watch": cmd_watch}[args.cmd](args)


if __name__ == "__main__":
  main()
