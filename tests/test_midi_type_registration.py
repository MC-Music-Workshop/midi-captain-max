"""Every MIDI message type shipped in lib/adafruit_midi/ must be imported by code.py.

adafruit_midi only parses types whose module was imported (each registers itself
on import), so a shipped-but-unimported type is silently dropped by MIDI thru (#258).
"""
import re
from pathlib import Path

FW = Path(__file__).resolve().parent.parent / "firmware" / "dev"

# Library plumbing, not message types.
NOT_MESSAGE_TYPES = {"__init__", "midi_message", "control_change_values"}


def test_code_py_imports_every_shipped_message_type():
    shipped = {p.stem for p in (FW / "lib" / "adafruit_midi").glob("*.mpy")} - NOT_MESSAGE_TYPES
    imported = set(re.findall(r"^from adafruit_midi\.(\w+) import", (FW / "code.py").read_text(), re.M))
    assert shipped - imported == set()
