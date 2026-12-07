"""The status display must not stall the main loop (it also reads the footswitches).

Measured on v1.17.0 hardware: every host message that changed a switch cost ~50 ms
on an STD10 (screen redraws) and ~130 ms on a DUO (the LCD frame sent three
times with sleeps in between), so a burst of host feedback left the switches unread
for seconds and a quick tap in that window was lost.
"""
import time

from tests.firmware_harness import ControlChange, NoteOn, ProgramChange


def spy_status(pedal):
  shown = []
  pedal.ns["update_status"] = lambda text, number=None: shown.append(text)
  return shown


def test_host_switch_feedback_skips_the_status_display(boot):
  # The switch's LED and screen tile already show host on/off feedback.
  btns = [{"label": "A", "cc": 20, "color": "red"},
          {"label": "N", "type": "note", "note": 60, "color": "blue"}]
  btns += [{"label": str(i + 1), "cc": 20 + i, "color": "white"} for i in range(2, 10)]
  pedal = boot({"device": "std10", "pages": [{"buttons": btns}]})
  shown = spy_status(pedal)
  pedal.receive(ControlChange(20, 127, channel=0))
  pedal.receive(NoteOn(60, 127, channel=0))
  assert pedal["button_states"][0].state and pedal["button_states"][1].state
  assert shown == []
  pedal.tap(1)  # presses and host program changes still show
  pedal.receive(ProgramChange(5, channel=0))
  assert shown == ["TX CC20=0", "RX PC5"]


def test_duo_display_repeats_its_frame_without_stalling(boot, monkeypatch):
  # The LCD controller wants each frame 3 times, 40 ms apart (the OEM firmware's
  # DP_SEND1..3 states): the main loop sends the repeats, nothing sleeps.
  pedal = boot({"device": "duo2", "pages": [{"buttons": [
    {"label": "A", "cc": 20, "color": "red"},
    {"label": "B", "cc": 21, "cc_on": 64, "color": "blue"}]}]})
  writes = []
  pedal["_seg_uart"].write = lambda b: writes.append((round(pedal.clock.t - 1000, 3), bytes(b)))
  sleeps = []
  monkeypatch.setattr(time, "sleep", sleeps.append)
  show_127 = bytes([0xA5, 0x06, 0x5B, 0x07, 0x5A])
  show_64 = bytes([0xA5, 0x00, 0x7D, 0x66, 0x5A])
  pedal.tap(0)  # "TX CC20=127"
  pedal.tap(1)  # "TX CC21=64" replaces it, still 40 ms after the last frame
  for _ in range(4):
    pedal.advance(0.04)
  assert writes == [(0, show_127), (0.04, show_64), (0.08, show_64), (0.12, show_64)]
  assert sleeps == []
