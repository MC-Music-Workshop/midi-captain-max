"""Write the demo show's configs for the bench STD10 and DUO2 (see show.py), next to the
backups of the user's own configs. usage: configs.py

Keeps each pedal's own device, drive name, dev_mode, display and MIDI-thru
settings (so the drive stays mounted and named the same); only the pages change.
"""
import json
import os
import sys

# This Mac's bench folder: the user's config backups and the demo configs, kept out of the repo.
BENCH = os.path.expanduser("~/.claude/midi-captain-max-release-checks")
BACKUPS, OUT = os.path.join(BENCH, "configs"), os.path.join(BENCH, "demo")
KEEP = ("device", "dev_mode", "usb_drive_name", "display", "midi_thru_usb_to_din",
        "midi_thru_din_to_usb", "midi_thru_din_to_din", "midi_thru_usb_to_usb",
        "midi_local_to_usb", "midi_local_to_din", "midi_usb_to_local", "midi_din_to_local")


def base(name):
  user = json.load(open(os.path.join(BACKUPS, name)))
  cfg = {k: user[k] for k in KEEP if k in user}
  cfg.update(global_channel=0, active_page=0)
  return cfg


def btn(label, cc, color, on=None, off=None, off_mode=None):
  b = {"label": label, "cc": cc, "color": color, "mode": "toggle"}
  if off_mode:
    b["off_mode"] = off_mode
  if on:
    b["led_on"] = on
  if off:
    b["led_off"] = off
  return b


def style(pixels=None, animation=None, speed_ms=None):
  s = {}
  if pixels:
    s["pixels"] = pixels
  if animation:
    s["animation"] = animation
  if speed_ms:
    s["speed_ms"] = speed_ms
  return s


# Page 1: a tour of the styles. Off = the switch's colors dimmed; on = the style.
styles = [
  btn("SOLID", 20, "red"),
  btn("FLASH", 21, "yellow", style(animation="flash", speed_ms=250)),
  btn("SPIN", 22, "cyan", style(animation="spin", speed_ms=120)),
  btn("CCW", 23, "magenta", style(animation="spin_ccw", speed_ms=120)),
  btn("RGB", 24, "white", style(["red", "green", "blue"])),
  btn("WHEEL", 25, "green", style(["red", "green", "blue"], "spin", 150)),
  btn("SIREN", 26, "blue", style(["red", "off", "blue"], "spin", 90)),
  btn("FAST", 27, "white", style(animation="flash", speed_ms=150)),
  btn("SLOW", 28, "green", style(animation="flash", speed_ms=700)),
  btn("FIRE", 29, "orange", style(["red", "orange", "yellow"], "spin", 80)),
]

# Page 2: every switch a color wheel, alternating directions. Off = a white dot circling.
wheels = [["red", "green", "blue"], ["orange", "cyan", "magenta"], ["yellow", "purple", "cyan"],
          ["red", "white", "blue"], ["green", "yellow", "red"], ["magenta", "cyan", "yellow"],
          ["blue", "purple", "red"], ["cyan", "green", "orange"], ["white", "red", "white"],
          ["purple", "orange", "green"]]
speeds = [120, 120, 100, 140, 110, 110, 130, 100, 150, 120]
rainbow = []
for i, px in enumerate(wheels):
  anim = "spin" if i % 2 == 0 else "spin_ccw"
  rainbow.append(btn("CW" if anim == "spin" else "CCW", 30 + i, px[0],
                     style(px, anim, speeds[i]), style(["white", "off", "off"], anim, 200)))

# Page 3: dark until the host lights it; colors run around the pedal's edge.
ring = [1, 2, 3, 4, 5, 10, 9, 8, 7, 6]
ring_colors = ["red", "orange", "yellow", "green", "cyan", "blue", "purple", "magenta", "white", "orange"]
short = {"red": "RED", "orange": "ORNG", "yellow": "YELW", "green": "GRN", "cyan": "CYAN",
         "blue": "BLUE", "purple": "PURP", "magenta": "MAG", "white": "WHT"}
color_of = {sw: c for sw, c in zip(ring, ring_colors)}
chase = [btn(short[color_of[sw]], 39 + sw, color_of[sw], off_mode="off") for sw in range(1, 11)]

# The bench STD10's expression jacks are empty and float: left on, they drift and send
# CC12/CC13 (#160). Off on every page, as in tools/bench/configs and the editor's checkboxes.
exp_off = {"exp1": {"enabled": False, "cc": 12, "label": "EXP1"},
           "exp2": {"enabled": False, "cc": 13, "label": "EXP2"}}

std10 = base("std10-config-user.json")
std10["pages"] = [{"name": "STYLES", "buttons": styles, "expression": exp_off},
                  {"name": "RAINBOW", "buttons": rainbow, "expression": exp_off},
                  {"name": "CHASE", "buttons": chase, "expression": exp_off}]
std10["page_control"] = {"enabled": True, "jump": {"cc": 60}}

duo2 = base("duo2-config-user.json")
duo2["pages"] = [{"name": "DEMO", "buttons": [
  btn("CW", 50, "red", style(["red", "green", "blue"], "spin", 120), style(["white", "off", "off"], "spin", 200)),
  btn("CCW", 51, "blue", style(["blue", "green", "red"], "spin_ccw", 120), style(["white", "off", "off"], "spin_ccw", 200)),
]}]

os.makedirs(OUT, exist_ok=True)
for name, cfg in (("std10-demo.json", std10), ("duo2-demo.json", duo2)):
  with open(os.path.join(OUT, name), "w") as f:
    json.dump(cfg, f, indent=2)
  print("wrote", name)
