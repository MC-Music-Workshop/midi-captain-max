"""LED light show on the STD10 + DUO2, driven over MIDI from the Mac.

Puts the demo configs on both pedals, plays a ~50 s show, leaves a hands-on window,
then always puts the user's own configs back (also on Ctrl-C / SIGTERM). Write the demo
configs first with configs.py.
usage: show.py [HANDS_ON_SECONDS]   (default 90)
"""
import glob
import hashlib
import importlib.util
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
import tty

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lc", os.path.join(HERE, "..", "led-cam.py"))
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

HANDS_ON = float(sys.argv[1]) if len(sys.argv) > 1 else 90
BENCH = os.path.expanduser("~/.claude/midi-captain-max-release-checks")  # this Mac only
BACKUPS, DEMO = os.path.join(BENCH, "configs"), os.path.join(BENCH, "demo")
PEDALS = [("/Volumes/STD10", "std10-config-user.json", "std10-demo.json"),
          ("/Volumes/DUO2", "duo2-config-user.json", "duo2-demo.json")]
PORTS = ["Pico Midi Captain- usb_midi.ports[0] (1)", "Pico Midi Captain- usb_midi.ports[0] (2)"]
T0 = time.monotonic()
# SHOW_REC=DIR records what happened: send times, camera brightness per LED box
# (numbers only, no pixels kept) and both pedals' serial output.
REC = os.environ.get("SHOW_REC")
log = {"scenes": [], "sends": [], "serial": []}


def say(msg):
  log["scenes"].append((time.monotonic(), msg))
  print(f"[{time.monotonic() - T0:5.1f}s] {msg}", flush=True)


class SerialTap:
  """Read-only listener on a pedal's console (raw mode: no echo back to the pedal)."""

  def __init__(self, port):
    self.port, self.stop = port, False
    self.fd = os.open(port, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    tty.setraw(self.fd)
    self.th = threading.Thread(target=self.run, daemon=True)
    self.th.start()

  def run(self):
    buf = b""
    while not self.stop:
      if select.select([self.fd], [], [], 0.05)[0]:
        try:
          buf += os.read(self.fd, 4096)
        except BlockingIOError:
          continue
        while b"\n" in buf:
          line, buf = buf.split(b"\n", 1)
          log["serial"].append((time.monotonic(), self.port, line.decode(errors="replace").strip()))

  def close(self):
    self.stop = True
    self.th.join(1)
    os.close(self.fd)


def sha(path):
  with open(path, "rb") as f:
    return hashlib.sha1(f.read()).hexdigest()[:8]


def put(kind):
  for vol, user, demo in PEDALS:
    src = os.path.join(DEMO, demo) if kind == "demo" else os.path.join(BACKUPS, user)
    shutil.copyfile(src, os.path.join(vol, "config.json"))
  os.sync()
  # Both configs are on before either reload, so which port is which pedal doesn't matter.
  for port in sorted(glob.glob("/dev/cu.usbmodem*")):
    lc.Repl(port).restart_firmware()
  time.sleep(9)  # boot: display init and font preload
  for vol, user, demo in PEDALS:
    want = sha(os.path.join(DEMO, demo) if kind == "demo" else os.path.join(BACKUPS, user))
    got = sha(os.path.join(vol, "config.json"))
    say(f"{vol}: {kind} config {'on' if got == want else 'MISMATCH ' + got + ' != ' + want}")


def on_term(*_):
  raise KeyboardInterrupt


signal.signal(signal.SIGTERM, on_term)

for vol, user, _ in PEDALS:
  if sha(os.path.join(vol, "config.json")) != sha(os.path.join(BACKUPS, user)):
    sys.exit(f"{vol}/config.json doesn't match the backup of your config; not touching it")

procs, taps, cam, boxes = [], [], None, []
if REC:
  os.makedirs(REC, exist_ok=True)
  for dev in ("std10", "duo2"):
    m = json.load(open(os.path.expanduser(f"~/.cache/midi-captain/led-cam/{dev}.json")))
    boxes += [(dev, i // 3 + 1, i % 3, led["box"]) for i, led in enumerate(m["leds"])]
  try:
    cam = lc.Camera(device="N60")  # the bench camera only
    cam.boxes = [b[3] for b in boxes]
  except BaseException as e:
    print("no camera, recording serial and sends only:", e, flush=True)
    cam = None
try:
  def midi_out(port):
    return subprocess.Popen(["sendmidi", "dev", port, "ch", "1", "--"], stdin=subprocess.PIPE, text=True)

  # Open the MIDI outputs first: a refused one (sendmidi "fffffed0") exits after ~5 s,
  # which the ~10 s config load covers, so it can be reopened before the show.
  procs = [midi_out(p) for p in PORTS]
  say("loading demo configs")
  put("demo")
  for i, pr in enumerate(procs):
    if pr.poll() is not None:
      say(f"reopening MIDI out {PORTS[i]}")
      procs[i] = midi_out(PORTS[i])
  time.sleep(0.5)
  if REC:
    taps = [SerialTap(p) for p in sorted(glob.glob("/dev/cu.usbmodem*"))]
    if cam:
      with cam.cond:
        cam.rec = []

  def send(*pairs):
    line = " ".join(f"cc {c} {v}" for c, v in pairs) + "\n"
    log["sends"].append((time.monotonic(), pairs))
    for pr in procs:
      try:
        pr.stdin.write(line)
        pr.stdin.flush()
      except BrokenPipeError:
        pass

  def jump(page):
    send((60, page))
    time.sleep(0.6)  # the screen redraw pauses the loop briefly

  STY = [20 + i for i in range(10)]        # page 1, switches 1-10
  RBW = [30 + i for i in range(10)]        # page 2
  CHS = {sw: 39 + sw for sw in range(1, 11)}  # page 3
  DUO = (50, 51)
  RING = [1, 2, 3, 4, 5, 10, 9, 8, 7, 6]   # around the pedal's edge
  A = [0, 2, 4, 6, 8]                      # checkerboard halves (index = switch - 1)
  B = [1, 3, 5, 7, 9]

  say("scene 1: ten LED styles, switched on one by one from the computer")
  jump(0)
  send(*[(c, 0) for c in STY], *[(c, 0) for c in DUO])
  time.sleep(2.5)
  for i, c in enumerate(STY):
    send((c, 127))
    if i == 2:
      send((DUO[0], 127))
    if i == 6:
      send((DUO[1], 127))
    time.sleep(0.45)
  time.sleep(5)
  for c in reversed(STY):
    send((c, 0))
    time.sleep(0.12)
  send(*[(c, 0) for c in DUO])
  time.sleep(1.2)

  say("scene 2: page jump; every switch a color wheel, alternating directions")
  jump(1)
  time.sleep(3)
  for col in range(5):
    send((RBW[col], 127), (RBW[col + 5], 127))
    if col == 2:
      send(*[(c, 127) for c in DUO])
    time.sleep(0.35)
  time.sleep(4.5)
  for _ in range(3):
    send(*[(RBW[i], 0) for i in A])
    time.sleep(0.9)
    send(*[(RBW[i], 127) for i in A], *[(RBW[i], 0) for i in B])
    time.sleep(0.9)
    send(*[(RBW[i], 127) for i in B])
  time.sleep(2.5)
  for col in reversed(range(5)):
    send((RBW[col], 0), (RBW[col + 5], 0))
    time.sleep(0.2)
  send(*[(c, 0) for c in DUO])
  time.sleep(1.5)

  say("scene 3: the computer runs a light around the edge")
  jump(2)
  time.sleep(0.8)
  prev = None
  for k in range(20):
    sw = RING[k % 10]
    send((CHS[sw], 127), *([(CHS[prev], 0)] if prev else []))
    if k % 10 == 0:
      send((DUO[(k // 10) % 2], 127), (DUO[1 - (k // 10) % 2], 0))
    prev = sw
    time.sleep(0.13)
  send((CHS[prev], 0))
  for k in range(23):  # comet with a 3-switch tail
    pairs = [(CHS[RING[k % 10]], 127)] if k < 20 else []
    if k >= 3:
      pairs.append((CHS[RING[(k - 3) % 10]], 0))
    send(*pairs)
    time.sleep(0.1)
  for sw in RING:  # fill the ring with a rainbow
    send((CHS[sw], 127))
    time.sleep(0.08)
  send(*[(c, 127) for c in DUO])
  time.sleep(1.8)
  for _ in range(3):
    send(*[(CHS[sw], 0) for sw in RING], *[(c, 0) for c in DUO])
    time.sleep(0.35)
    send(*[(CHS[sw], 127) for sw in RING], *[(c, 127) for c in DUO])
    time.sleep(0.35)
  time.sleep(1)
  for sw in reversed(RING):
    send((CHS[sw], 0))
    time.sleep(0.08)
  send(*[(c, 0) for c in DUO])
  time.sleep(0.8)

  say("finale: all wheels")
  jump(1)
  send(*[(c, 127) for c in RBW], *[(c, 127) for c in DUO])
  time.sleep(6)
  send(*[(c, 0) for c in RBW], *[(c, 0) for c in DUO])
  time.sleep(1.5)
  jump(0)

  say(f"hands-on for {HANDS_ON:.0f} s: press any switch to see its style")
  time.sleep(HANDS_ON)
except KeyboardInterrupt:
  say("stopped early")
finally:
  for tap in taps:  # free the ports before the reload below opens them
    tap.close()
  if cam:
    with cam.cond:
      log["frames"], cam.rec = cam.rec, None
    cam.close()
  if REC:
    log["boxes"] = boxes
    with open(os.path.join(REC, "log.json"), "w") as f:
      json.dump(log, f)
    say(f"recorded {len(log['sends'])} sends, {len(log.get('frames') or [])} frames, {len(log['serial'])} serial lines")
  for pr in procs:
    try:
      pr.stdin.close()
      pr.wait(timeout=3)
    except Exception:
      pr.kill()
  say("restoring your configs")
  put("user")
  say("done")
