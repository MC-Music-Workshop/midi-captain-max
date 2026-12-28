"""poll_console(): the Assistant's watch_midi tool turns on received-MIDI prints (#230)."""
from tests.firmware_harness import ControlChange

CFG = {"device": "one1", "pages": [{"buttons": [{"label": "A", "cc": 20, "color": "red"}]}]}


def rx_lines(pedal):
  return [line for line in pedal.serial().splitlines() if line.startswith("[MIDI RX")]


def test_received_midi_prints_only_after_the_console_asks_and_stops_by_itself(boot):
  pedal = boot(CFG)
  pedal.receive(ControlChange(20, 127, channel=0))
  assert rx_lines(pedal) == []

  pedal.type(b"r")
  assert "[RX LOG] on for 30 s" in pedal.serial()
  pedal.receive(ControlChange(20, 0, channel=0))
  assert rx_lines(pedal) == ["[MIDI RX USB] Ch1 CC20=0"]

  pedal.advance(31)
  pedal.receive(ControlChange(20, 127, channel=0))
  assert len(rx_lines(pedal)) == 1


def test_asking_again_restarts_the_timer(boot):
  pedal = boot(CFG)
  pedal.type(b"r")
  pedal.advance(20)
  pedal.type(b"r")
  pedal.advance(20)
  pedal.receive(ControlChange(20, 127, channel=0))
  assert len(rx_lines(pedal)) == 1


def test_other_console_bytes_are_drained_and_ignored(boot):
  pedal = boot(CFG)
  pedal.type(b"AT\r\n\xf0")  # what a Linux modem probe sends, plus a lone UTF-8 lead byte
  for _ in range(5):
    pedal.loop()
  assert pedal["usb_cdc"].console.in_waiting == 0
  assert pedal["MIDI_RX_LOG"] is False
  pedal.tap(0)  # still alive
  assert pedal.sent()


def test_runs_without_a_console(boot):
  pedal = boot(CFG)
  pedal["usb_cdc"].console = None
  pedal.loop()
