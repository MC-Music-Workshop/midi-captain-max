"""Background image (#244): code.py shows /background.bmp when the pedal has one."""

import builtins

import pytest

CFG = {"device": "mini6", "pages": [{"buttons": [{"label": str(i), "cc": 20 + i} for i in range(6)]}]}


def _serve_background(monkeypatch, result):
    """Make open("/background.bmp") return `result`, or raise it."""
    real_open = builtins.open

    def fake_open(path, *a, **kw):
        if path == "/background.bmp":
            if isinstance(result, Exception):
                raise result
            return result
        return real_open(path, *a, **kw)

    monkeypatch.setattr(builtins, "open", fake_open)


def _boot_with(boot, monkeypatch, result):
    # boot() patches open() itself, so wrap its patch from inside the boot:
    # setattr order means ours must go on last, right before code.py runs.
    from tests import firmware_harness
    real_modules = firmware_harness._midi_modules

    def hook():
        _serve_background(monkeypatch, result)
        return real_modules()

    monkeypatch.setattr(firmware_harness, "_midi_modules", hook)
    return boot(CFG)


def test_no_image_boots_without_a_background(boot):
    pedal = boot(CFG)
    assert "Background" not in pedal.serial()
    pedal["displayio"].OnDiskBitmap.assert_not_called()


def test_image_is_the_bottom_layer(boot, monkeypatch):
    image = object()
    pedal = _boot_with(boot, monkeypatch, image)
    dio = pedal["displayio"]
    dio.OnDiskBitmap.assert_called_once_with(image)
    # The first TileGrid built (and appended) is the image, under every button box.
    first = dio.TileGrid.call_args_list[0]
    assert first.args == (dio.OnDiskBitmap.return_value,)
    assert "Background image loaded" in pedal.serial()


@pytest.mark.parametrize("error", [ValueError("Invalid BMP file"), MemoryError("no room")])
def test_unusable_image_never_stops_the_boot(boot, monkeypatch, error):
    pedal = _boot_with(boot, monkeypatch, error)
    assert "Background image skipped" in pedal.serial()
    pedal.tap(1)
    assert pedal.sent()
