"""Packs in packs/: the layouts are valid, the built file matches its sources, the
image is one CircuitPython can show, and the Visibox layout speaks Visibox's MIDI."""

import base64
import json
import struct

import jsonschema
import pytest

from tests.firmware_harness import REPO, ControlChange, NoteOff, NoteOn

PACKS = sorted((REPO / "packs").glob("*/*.mcmpack"))
SCHEMA = json.loads((REPO / "config.schema.json").read_text())

# Visibox's default MIDI map: https://spaceage.tv/news/selecting-songs-in-visibox-using-midi
STOP, PREV, NEXT, CLIP_1 = 48, 58, 59, 60


@pytest.mark.parametrize("path", PACKS, ids=lambda p: p.stem)
def test_pack_is_built_from_its_folder_and_valid(path):
    pack = json.loads(path.read_text())
    assert pack["mcm_pack"] == 1
    sources = [json.loads(p.read_text()) for p in sorted(path.parent.glob("*.json"), reverse=True)]
    assert pack["configs"] == sources, "stale pack: rerun tools/make-pack.py"
    for config in sources:
        jsonschema.validate(config, SCHEMA)


@pytest.mark.parametrize("path", PACKS, ids=lambda p: p.stem)
def test_background_is_an_indexed_bmp_that_fits_the_screen(path):
    bmp = base64.b64decode(json.loads(path.read_text())["background"])
    assert bmp[:2] == b"BM"
    width, height = struct.unpack_from("<ii", bmp, 18)
    bpp, compression = struct.unpack_from("<HI", bmp, 28)
    colors = struct.unpack_from("<I", bmp, 46)[0]
    assert (width, height, bpp, compression) == (240, 240, 8, 0)
    assert 0 < colors <= 64  # the palette is the image's RAM cost


def visibox(device):
    return json.loads((REPO / "packs" / "visibox" / f"{device}.json").read_text())


@pytest.mark.parametrize("device, first_switch, notes", [
    ("std10", 1, [60, 61, 62, 63, PREV, 64, 65, 66, 67, NEXT]),
    ("mini6", 0, [60, 61, 62, 63, PREV, NEXT]),
    ("nano4", 0, [60, 61, PREV, NEXT]),
])
def test_visibox_switches_send_its_default_notes(boot, device, first_switch, notes):
    pedal = boot(visibox(device))
    for i, note in enumerate(notes):
        pedal.press(first_switch + i)
        pedal.release(first_switch + i)
        assert pedal.sent() == [(NoteOn(note, 127), 0), (NoteOff(note, 0), 0)]


def test_visibox_std10_encoder_push_stops(boot):
    pedal = boot(visibox("std10"))
    pedal.tap(0)
    assert pedal.sent()[0] == (NoteOn(STOP, 127), 0)


def test_visibox_lights_a_switch_while_its_clip_plays(boot):
    pedal = boot(visibox("mini6"))
    off = pedal.leds()[:3]
    pedal.receive(NoteOn(CLIP_1, 127, channel=0))
    assert pedal["button_states"][0].state and pedal.leds()[:3] != off
    pedal.receive(NoteOff(CLIP_1, 0, channel=0))
    assert not pedal["button_states"][0].state and pedal.leds()[:3] == off
