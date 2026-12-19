"""Unit tests for the camera LED check's analysis (tools/bench/led-cam.py).

Synthetic per-LED brightness traces stand in for camera frames: 30 fps sampling of
LEDs driven exactly like the firmware's flash/spin frames, so classify() must
recover the look and the configured speed.
"""

import importlib.util
from pathlib import Path

import pytest

BENCH_DIR = Path(__file__).resolve().parent.parent / "tools" / "bench"
_spec = importlib.util.spec_from_file_location("led_cam", BENCH_DIR / "led-cam.py")
led_cam = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(led_cam)

OFF, RED, WHITE, BLUE, CYAN = (5, 5, 5), (220, 30, 30), (230, 230, 230), (20, 40, 220), (20, 200, 210)
DARK, LIT = [5, 5, 5], [230, 230, 230]


def trace(frames, speed_ms, seconds=4, fps=30, phase_ms=7):
  """Three LED traces sampled at fps, cycling through frames every speed_ms."""
  leds = [[], [], []]
  for n in range(int(seconds * fps)):
    t = n / fps
    i = int(((t * 1000) + phase_ms) / speed_ms) % len(frames)
    for k in range(3):
      leds[k].append((t, frames[i][k]))
  return leds


def flash(pattern):
  return [pattern, (OFF, OFF, OFF)]


def spin(pattern):
  p = pattern if len(set(pattern)) > 1 else (pattern[0], OFF, OFF)
  return [p, (p[2], p[0], p[1]), (p[1], p[2], p[0])]


def test_off_and_solid():
  assert led_cam.classify(trace([(OFF, OFF, OFF)], 250), DARK, LIT)["look"] == "off"
  assert led_cam.classify(trace([(RED, WHITE, (20, 200, 40))], 250), DARK, LIT)["look"] == "solid"


def test_solid_with_camera_jitter_and_drift_stays_solid():
  # Measured on the bench: a solid LED near saturation jitters ~27 levels frame to
  # frame, and camera gain drifts ~40 after the scene brightens. Neither is a flash.
  leds = [[(n / 30, (v, v, v)) for n in range(120)
           for v in [max(0, 245 - min(n, 12) * 3 - (n * 7919 + k * 31) % 28)]] for k in range(3)]
  assert led_cam.classify(leds, DARK, LIT)["look"] == "solid"


def test_spin_where_two_boxes_barely_change():
  # Measured on the bench (oblique camera): during a 300 ms spin two of a switch's
  # boxes swung only ~30% of their calibrated range. Their timing still shows the spin.
  peaks = (80, 200, 75)
  leds = [[(n / 30, (v, v, v)) for n in range(120)
           for v in [peaks[k] if int(n / 30 * 1000 / 300) % 3 == k else 5]] for k in range(3)]
  res = led_cam.classify(leds, DARK, LIT)
  assert res["look"] == "spin"
  assert led_cam.check(res, "spin", 300)


@pytest.mark.parametrize("speed", [250, 600, 150])
def test_flash_speed(speed):
  res = led_cam.classify(trace(flash((RED, RED, RED)), speed), DARK, LIT)
  assert res["look"] == "flash"
  assert led_cam.check(res, "flash", speed)


@pytest.mark.parametrize("speed", [120, 200])
def test_spin_single_color(speed):
  res = led_cam.classify(trace(spin((CYAN, CYAN, CYAN)), speed), DARK, LIT)
  assert res["look"] == "spin"
  assert led_cam.check(res, "spin", speed)


def test_spin_pattern_where_brightness_barely_changes():
  # blue/white/blue: each LED alternates blue and white, so only the
  # red/green channels move. The per-LED channel pick has to find that.
  res = led_cam.classify(trace(spin((BLUE, WHITE, BLUE)), 200), DARK, LIT)
  assert res["look"] == "spin"
  assert led_cam.check(res, "spin", 200)


def test_flash_with_an_off_pixel():
  # orange/off/orange: the middle LED never lights, the outer two flash together.
  orange = (230, 120, 10)
  res = led_cam.classify(trace(flash((orange, OFF, orange)), 600, seconds=6), DARK, LIT)
  assert res["look"] == "flash"
  assert led_cam.check(res, "flash", 600)


def test_check_rejects_wrong_speed_and_look():
  res = led_cam.classify(trace(flash((RED, RED, RED)), 250), DARK, LIT)
  assert not led_cam.check(res, "flash", 400)
  assert not led_cam.check(res, "spin", 250)


def test_parse_expect():
  assert led_cam.parse_expect("1=solid, 2=flash:250,3=spin:120,6=off") == {
    1: ("solid", None), 2: ("flash", 250), 3: ("spin", 120), 6: ("off", None)}
  with pytest.raises(ValueError):
    led_cam.parse_expect("2=flash")
  with pytest.raises(ValueError):
    led_cam.parse_expect("2=blink:250")


def test_selftest_rounds_show_every_look_and_light_every_switch():
  for switches in (1, 2, 4, 6, 10):
    rounds = led_cam.selftest_rounds(switches)
    assert {look for r in rounds for look, _ in r.values()} == {"off", "solid", "flash", "spin"}, switches
    assert all(set(r) == set(range(1, switches + 1)) for r in rounds)
    lit = {sw for r in rounds for sw, (look, _) in r.items() if look != "off"}
    assert lit == set(range(1, switches + 1)), switches
    if switches > 1:  # a dark switch beside a flashing one, whose glow can reach it
      assert any({"off", "flash"} <= {look for look, _ in r.values()} for r in rounds), switches
  assert len(led_cam.selftest_rounds(10)) == 2


def test_screen_box_sits_between_switches_2_3_and_7_8():
  # A level camera: switch n's three LED boxes centered on its column and row, 200 px apart.
  def boxes(sw):
    col, row = (sw - 1) % 5, (sw - 1) // 5
    x, y = 100 + 200 * col, 100 + 200 * row
    return [{"box": [x - 5, y - 5, x + 5, y + 5]}] * 3
  m = {"leds": [led for sw in range(1, 11) for led in boxes(sw)]}
  assert led_cam.screen_box(m) == [310, 115, 490, 285]  # centered on (400, 200): 90% x 85% of the spacing


def test_crop_takes_the_box_and_enlarges_it():
  w = 4
  px = b"".join(bytes([x, y, 0, 255]) for y in range(3) for x in range(w))  # BGRA, blue = x, green = y
  out, cw, ch = led_cam.crop(px, w, [1, 1, 3, 2], scale=2)
  assert (cw, ch) == (4, 2)
  pixels = [tuple(out[i:i + 4]) for i in range(0, len(out), 4)]
  assert pixels == [(1, 1, 0, 255), (1, 1, 0, 255), (2, 1, 0, 255), (2, 1, 0, 255)] * 2
