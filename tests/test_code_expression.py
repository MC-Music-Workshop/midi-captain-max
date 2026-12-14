"""
An empty expression jack floats and its reading drifts. The STD10's expression inputs
are on only when a page's config turns them on (#160), so a page without an expression
block, and the shipped config, send nothing while the readings drift. Drives the real
firmware/dev/code.py on desktop mocks (tests/firmware_harness.py).
"""

import json

from tests.firmware_harness import FW


def std10(expression=None):
    page = {"buttons": [{"label": str(i + 1), "cc": 20 + i, "color": "white"} for i in range(10)]}
    if expression is not None:
        page["expression"] = expression
    return {"device": "std10", "pages": [page]}


def drift(pedal):
    """Both readings climb like a floating input charging up; returns the MIDI sent."""
    for raw in range(20000, 40000, 2000):
        pedal["exp1"].set_value(raw)
        pedal["exp2"].set_value(raw)
        pedal["handle_expression"]()
    return pedal.sent()


def test_page_without_expression_block_sends_nothing(boot):
    assert drift(boot(std10())) == []


def test_shipped_config_sends_nothing(boot):
    assert drift(boot(json.loads((FW / "config.json").read_text()))) == []


def test_enabled_input_sends_its_cc(boot):
    pedal = boot(std10({"exp1": {"enabled": False, "cc": 12, "label": "EXP1"},
                        "exp2": {"enabled": True, "cc": 13, "label": "EXP2"}}))
    sent = drift(pedal)
    assert sent and all(s[0].control == 13 for s in sent)
