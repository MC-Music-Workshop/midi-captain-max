"""
MIDI Captain MAX Custom Firmware - MVP

Config-driven, bidirectional MIDI firmware for Paint Audio MIDI Captain controllers.

Features:
- JSON configuration for button labels, CC numbers, and colors
- Bidirectional MIDI: host controls LED/display state, device sends switch/encoder events
- Toggle mode: local state for instant feedback, host override when it speaks
- Automatic device detection (STD10 vs Mini6 based on hardware probing)

Hardware Variants:
- STD10: 10 switches, encoder, 2 expression inputs, ST7789 display, 30 NeoPixels
- Mini6: 6 switches, ST7789 display, 18 NeoPixels
- NANO4: 4 switches, ST7789 display, 12 NeoPixels
- DUO2: 2 switches, segmented LCD (no display support), 6 NeoPixels
- ONE1: 1 switch, segmented LCD (no display support), 3 NeoPixels

Author: Max Cascone (based on work by Helmut Keller)
Date: 2026-01-27
"""

print("\n=== MIDI CAPTAIN MAX ===\n")

import board
import neopixel
import time
import digitalio
import usb_cdc
import usb_midi
import busio
import rotaryio
import json
from analogio import AnalogIn
import adafruit_midi
from adafruit_midi.control_change import ControlChange
from adafruit_midi.program_change import ProgramChange
from adafruit_midi.note_on import NoteOn
from adafruit_midi.note_off import NoteOff
# Imported only to register these message types so receive() parses them and
# MIDI thru can forward them (#258); not dispatched locally. An unregistered
# type is dropped by every thru route.
from adafruit_midi.system_exclusive import SystemExclusive
from adafruit_midi.pitch_bend import PitchBend
from adafruit_midi.channel_pressure import ChannelPressure
from adafruit_midi.polyphonic_key_pressure import PolyphonicKeyPressure
from adafruit_midi.timing_clock import TimingClock
from adafruit_midi.start import Start
from adafruit_midi.stop import Stop
from adafruit_midi.midi_continue import Continue
from adafruit_midi.mtc_quarter_frame import MtcQuarterFrame

# Import core modules (testable logic)
from core.colors import COLORS, get_color, dim_color, rgb_to_hex, get_off_color, compute_keytimes_led_color, resolve_keytimes_render_color
from core.config import (
    load_config as _load_config_from_file,
    validate_config,
    validate_encoder_push,
    get_active_page,
    resolve_page_target,
    resolve_page_control,
    get_display_config,
    get_button_state_config,
    get_long_press_threshold_ms,
    get_midi_thru_usb_to_din,
    get_midi_thru_din_to_usb,
    get_midi_thru_din_to_din,
    get_midi_thru_usb_to_usb,
    get_midi_local_to_usb,
    get_midi_local_to_din,
    get_midi_usb_to_local,
    get_midi_din_to_local,
    get_dev_mode,
)
from core.button import Switch, ButtonState, KeytimesButtonState, dispatch_keytimes_events, apply_keytimes_entry_render
from core.display_model import build_screen, button_visual, keytimes_visual
from core.led_style import style_frames, frame_index, resolve_button_led, resolve_keytimes_led
from core.encoder import EncoderState
from core.midi_rx import find_cc_rx_action, find_note_rx_target
from core.cc_step import (
    is_cc_step_button, cc_step_key, cc_step_initial, cc_step_clamp, cc_step_next,
    cc_slot_index, cc_slot_color, cc_slot_name, cc_slot_text,
)
from core.hid import dispatch_hid

# =============================================================================
# Font Size Configuration
# =============================================================================
#
# Maps descriptive size names to font files and approximate heights.
# - "small": terminalio.FONT (built-in, ~8px) - compact button labels
# - "medium": PTSans-Regular-20.pcf (~20px) - readable status text
# - "large": PTSans-Bold-60.pcf (~60px) - large, bold display
#
FONT_SIZE_MAP = {
    "small": ("terminalio", 8),
    "medium": ("/fonts/PTSans-Regular-20.pcf", 20),
    "large": ("/fonts/PTSans-Bold-60.pcf", 60),
}

# =============================================================================
# Device Detection
# =============================================================================
#
# Two-tier detection strategy:
#   1. Config-based: read "device" field from /config.json (most reliable)
#   2. Hardware probe: check STD10-exclusive switch pins GP0/GP18/GP19/GP20
#
# The old approach (probing board.LED / board.VBUS_SENSE for Mini6) was broken
# because GP25 (board.LED) is also a switch pin on STD10, so both devices
# passed the probe and everything was detected as Mini6.
#
# Config loading priority:
#   1. /config.json if present (user customization - always wins)
#   2. /config-{device}.json (device-specific defaults)
#   3. Built-in fallback defaults
#
# =============================================================================


def _read_device_from_config():
    """Quick config.json read for just the device field.

    Returns "one1", "duo2", "nano4", "mini6", "std10", or None if not found/invalid.
    """
    try:
        with open("/config.json", "r") as f:
            device = json.load(f).get("device")
            if device in ("one1", "duo2", "nano4", "mini6", "std10"):
                return device
    except Exception:
        pass
    return None


def _probe_hardware():
    """Detect device type by probing STD10-exclusive switch pins.

    STD10 has physical switches on GP0 (encoder push), GP18 (switch D),
    GP19 (switch Up), GP20 (switch Down). Mini6 does not use these pins.
    With internal pull-ups, connected switches read HIGH when open.

    Returns "std10" if 3+ of 4 pins read HIGH, otherwise "mini6".
    """
    probe_pins = [board.GP0, board.GP18, board.GP19, board.GP20]
    count = 0
    for pin in probe_pins:
        try:
            t = digitalio.DigitalInOut(pin)
            t.direction = digitalio.Direction.INPUT
            t.pull = digitalio.Pull.UP
            if t.value:
                count += 1
            t.deinit()
        except Exception:
            pass
    return "std10" if count >= 3 else "mini6"


def detect_device_type():
    """Auto-detect device type.

    Priority:
      1. Explicit "device" field in /config.json
      2. Hardware pin probing (STD10-exclusive pins)
    """
    device = _read_device_from_config()
    if device:
        print(f"Device type from config: {device}")
        return device

    device = _probe_hardware()
    print(f"Device type from hardware probe: {device}")
    return device


# Detect device first, before loading any config
DETECTED_DEVICE = detect_device_type()
print(f"Hardware detected: {DETECTED_DEVICE}")

# A switch's three pixels in clockwise order around its ring. The STD10/Mini6/
# NANO4 family is wired clockwise; the DUO2/ONE1 family overrides it.
LED_RING = (0, 1, 2)

# Now load appropriate device module
if DETECTED_DEVICE == "one1":
    from devices.one1 import (
        LED_PIN, LED_COUNT, LED_RING, SWITCH_PINS, switch_to_led,
        ENCODER_A_PIN, ENCODER_B_PIN, EXP1_PIN, EXP2_PIN, BATTERY_PIN,
        SEG_DISPLAY_TX_PIN, SEG_DISPLAY_RX_PIN, SEG_DISPLAY_BAUDRATE,
        SEG_DISPLAY_HEADER, SEG_DISPLAY_FOOTER,
        SEG_DISPLAY_DELAY_MS, SEG_DISPLAY_REPEATS
    )
    TFT_DC_PIN = None
    BUTTON_COUNT = 1
    HAS_ENCODER = False
    HAS_EXPRESSION = False
elif DETECTED_DEVICE == "duo2":
    from devices.duo2 import (
        LED_PIN, LED_COUNT, LED_RING, SWITCH_PINS, switch_to_led,
        ENCODER_A_PIN, ENCODER_B_PIN, EXP1_PIN, EXP2_PIN, BATTERY_PIN,
        SEG_DISPLAY_TX_PIN, SEG_DISPLAY_RX_PIN, SEG_DISPLAY_BAUDRATE,
        SEG_DISPLAY_HEADER, SEG_DISPLAY_FOOTER,
        SEG_DISPLAY_DELAY_MS, SEG_DISPLAY_REPEATS
    )
    TFT_DC_PIN = None
    BUTTON_COUNT = 2
    HAS_ENCODER = False
    HAS_EXPRESSION = False
elif DETECTED_DEVICE == "nano4":
    from devices.nano4 import (
        LED_PIN, LED_COUNT, SWITCH_PINS, switch_to_led,
        TFT_DC_PIN, TFT_CS_PIN, TFT_SCK_PIN, TFT_MOSI_PIN,
        DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_ROWSTART, DISPLAY_ROTATION,
        ENCODER_A_PIN, ENCODER_B_PIN, EXP1_PIN, EXP2_PIN, BATTERY_PIN
    )
    SEG_DISPLAY_TX_PIN = None
    BUTTON_COUNT = 4
    HAS_ENCODER = False
    HAS_EXPRESSION = False
elif DETECTED_DEVICE == "mini6":
    from devices.mini6 import (
        LED_PIN, LED_COUNT, SWITCH_PINS, switch_to_led,
        TFT_DC_PIN, TFT_CS_PIN, TFT_SCK_PIN, TFT_MOSI_PIN,
        DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_ROWSTART, DISPLAY_ROTATION,
        ENCODER_A_PIN, ENCODER_B_PIN, EXP1_PIN, EXP2_PIN, BATTERY_PIN
    )
    SEG_DISPLAY_TX_PIN = None
    BUTTON_COUNT = 6
    HAS_ENCODER = False
    HAS_EXPRESSION = False
else:
    # Default to STD10
    from devices.std10 import (
        LED_PIN, LED_COUNT, SWITCH_PINS, switch_to_led,
        TFT_DC_PIN, TFT_CS_PIN, TFT_SCK_PIN, TFT_MOSI_PIN,
        DISPLAY_WIDTH, DISPLAY_HEIGHT, DISPLAY_ROWSTART, DISPLAY_ROTATION,
        ENCODER_A_PIN, ENCODER_B_PIN, EXP1_PIN, EXP2_PIN, BATTERY_PIN
    )
    SEG_DISPLAY_TX_PIN = None
    BUTTON_COUNT = 10
    HAS_ENCODER = True
    HAS_EXPRESSION = True

# Derive display type flags from hardware constants
HAS_TFT = TFT_DC_PIN is not None
HAS_SEG_DISPLAY = SEG_DISPLAY_TX_PIN is not None

DEVICE_TYPE = DETECTED_DEVICE  # For compatibility

# =============================================================================
# Version
# =============================================================================


def _read_version():
    try:
        with open("/VERSION.txt", "r") as f:
            return f.read().strip()
    except Exception:
        return "dev"


VERSION = _read_version()
print(f"Version: {VERSION}")

# =============================================================================
# Color Palette - imported from core/colors.py
# =============================================================================
# COLORS, get_color, dim_color, rgb_to_hex, get_off_color imported at top

# =============================================================================
# Configuration
# =============================================================================


def load_config():
    """Load button configuration from JSON file.

    Priority:
      1. /config.json (user customization - always wins)
      2. /config-{device}.json (device-specific defaults)
      3. Built-in fallback defaults
    """
    # Try user config. _load_config_from_file normalizes to the pages shape, so
    # "did we load a real config" is "does the active page have buttons".
    cfg = _load_config_from_file("/config.json", button_count=BUTTON_COUNT)
    if len(get_active_page(cfg).get("buttons", [])) > 0:
        print("Loaded config.json")
        return validate_config(cfg, button_count=BUTTON_COUNT)

    # Try device-specific default
    device_config = f"/config-{DETECTED_DEVICE}.json"
    cfg = _load_config_from_file(device_config, button_count=BUTTON_COUNT)
    if len(get_active_page(cfg).get("buttons", [])) > 0:
        print(f"Loaded {device_config}")
        return validate_config(cfg, button_count=BUTTON_COUNT)

    # Built-in fallback
    print("No config found, using built-in defaults")
    return validate_config({
        "buttons": [
            {"label": str(i + 1), "cc": 20 + i, "color": "white"}
            for i in range(BUTTON_COUNT)
        ]
    }, button_count=BUTTON_COUNT)


config = load_config()
# Per-page state is initialized by switch_page() at boot; placeholders until then.
active_page = {}
buttons = []

# Page-switch trigger target, set by page_inc/page_dec/page_jump message dispatch and
# drained once after handle_switches()'s scan loop — NEVER switch pages mid-iteration,
# since switch_page() swaps buttons[]/button_states[]/keytimes_states[] out from under
# the loop. None = no switch pending. NOTE: this is the page INDEX (int), distinct from
# the `active_page` global above, which holds the active page DICT.
pending_page_target = None

# MIDI Thru routing matrix (read once at boot).
# Cross routes default True; USB->USB defaults False (host loopback risk).
MIDI_THRU_USB_TO_DIN = get_midi_thru_usb_to_din(config)
MIDI_THRU_DIN_TO_USB = get_midi_thru_din_to_usb(config)
MIDI_THRU_DIN_TO_DIN = get_midi_thru_din_to_din(config)
MIDI_THRU_USB_TO_USB = get_midi_thru_usb_to_usb(config)
print(f"MIDI thru: USB->DIN={MIDI_THRU_USB_TO_DIN}, DIN->USB={MIDI_THRU_DIN_TO_USB}, DIN->DIN={MIDI_THRU_DIN_TO_DIN}, USB->USB={MIDI_THRU_USB_TO_USB}")

# Local routing: where this pedal's own messages go, and which inputs it acts on.
# All default True (every port live), matching pre-matrix behaviour.
MIDI_LOCAL_TO_USB = get_midi_local_to_usb(config)
MIDI_LOCAL_TO_DIN = get_midi_local_to_din(config)
MIDI_USB_TO_LOCAL = get_midi_usb_to_local(config)
MIDI_DIN_TO_LOCAL = get_midi_din_to_local(config)
print(f"MIDI local: ->USB={MIDI_LOCAL_TO_USB}, ->DIN={MIDI_LOCAL_TO_DIN}, USB->local={MIDI_USB_TO_LOCAL}, DIN->local={MIDI_DIN_TO_LOCAL}")

# =============================================================================
# Fonts
# =============================================================================


if HAS_TFT:
    import displayio
    from adafruit_display_text import label
    from adafruit_bitmap_font import bitmap_font
    import terminalio
    from adafruit_st7789 import ST7789


# One font object per PCF file. Button/status/expression sizes that share a file
# (the shipped configs use "medium" for all three) share the object and its glyph
# cache instead of holding three copies of the same bitmaps.
_FONT_CACHE = {}


def load_font(size_name):
    """Load a font based on size name, with fallback to terminalio.

    Args:
        size_name: One of "small", "medium", "large"

    Returns:
        Tuple of (font_object, approximate_height_px)
    """
    if size_name not in FONT_SIZE_MAP:
        print(f"Invalid font size '{size_name}', using 'small'")
        size_name = "small"

    font_path, height = FONT_SIZE_MAP[size_name]

    if font_path == "terminalio":
        return terminalio.FONT, height

    if font_path in _FONT_CACHE:
        return _FONT_CACHE[font_path], height

    try:
        loaded_font = bitmap_font.load_font(font_path)
        _FONT_CACHE[font_path] = loaded_font
        print(f"Loaded font: {font_path} (~{height}px)")
        return loaded_font, height
    except Exception as e:
        print(f"Font load failed for '{font_path}': {e}, falling back to terminalio")
        return terminalio.FONT, 8


# Every character update_status() can emit, independent of config: the fixed words
# in its f-strings (TX/RX CC/PC/Note/NoteOff/HID/PAGE/ENC slot, HID action names,
# "Ready", the "---" expression placeholder) plus digits and punctuation.
STATUS_GLYPHS = "0123456789 =/:-TXRCPNoteOnfHIDPAGEslotENCsendpressreleasedelayReady"


def _config_glyphs(cfg):
    """Every character any on-screen label can show for this config, all pages:
    button labels, cc_inc/cc_dec slot names, keytimes entry labels, expression
    labels — plus STATUS_GLYPHS. Returned as one deduplicated string."""
    chars = set(STATUS_GLYPHS)
    for page in cfg.get("pages", []):
        enc = page.get("encoder")
        push = enc.get("push") if isinstance(enc, dict) else None
        for btn in page.get("buttons", []) + ([push] if isinstance(push, dict) else []):
            chars.update(str(btn.get("label", "")))
            for name in btn.get("cc_slot_names", []) or []:
                chars.update(str(name))
            for cycle in ("short", "long"):
                for entry in btn.get(cycle, []) or []:
                    chars.update(str(entry.get("label", "")))
        exp = page.get("expression", {}) or {}
        for k in ("exp1", "exp2"):
            chars.update(str((exp.get(k) or {}).get("label", "")))
    return "".join(sorted(chars))


def preload_glyphs(fonts, text):
    """Load `text`'s glyphs into each PCF font's cache now, at boot.

    Without this, the first time a label shows a new character the label.text
    setter descends ~6 frames into adafruit_bitmap_font's PCF loader (and reads
    flash). From a deep call chain that exhausted the pystack (#11), and on any
    path it is a visible hitch. terminalio.FONT has no load_glyphs — skipped.
    Best-effort: a failure here must never stop the device from booting.
    """
    seen = []
    for font in fonts:
        if font in seen or not hasattr(font, "load_glyphs"):
            continue
        seen.append(font)
        try:
            font.load_glyphs(text)
        except Exception as e:
            print(f"Glyph preload failed: {e}")
    print(f"Preloaded {len(text)} glyphs into {len(seen)} font(s)")


if HAS_TFT:
    # Load display config
    display_config = get_display_config(config)
    button_text_size = display_config["button_text_size"]
    status_text_size = display_config["status_text_size"]
    expression_text_size = display_config["expression_text_size"]

    LABEL_OFF_MODE = display_config["label_off_mode"]

    print(f"Display config: button={button_text_size}, status={status_text_size}, expression={expression_text_size}, label_off={LABEL_OFF_MODE}")

    # Load fonts based on config
    BUTTON_FONT, BUTTON_FONT_HEIGHT = load_font(button_text_size)
    STATUS_FONT, STATUS_FONT_HEIGHT = load_font(status_text_size)
    EXPRESSION_FONT, EXPRESSION_FONT_HEIGHT = load_font(expression_text_size)
    preload_glyphs((BUTTON_FONT, STATUS_FONT, EXPRESSION_FONT), _config_glyphs(config))

# =============================================================================
# Hardware Init
# =============================================================================

# NeoPixels
pixels = neopixel.NeoPixel(LED_PIN, LED_COUNT, brightness=0.3, auto_write=False)

# Display — TFT
if HAS_TFT:
    displayio.release_displays()
    spi = busio.SPI(clock=TFT_SCK_PIN, MOSI=TFT_MOSI_PIN)
    display_bus = displayio.FourWire(spi, command=TFT_DC_PIN, chip_select=TFT_CS_PIN)
    display = ST7789(
        display_bus,
        width=DISPLAY_WIDTH,
        height=DISPLAY_HEIGHT,
        rowstart=DISPLAY_ROWSTART,
        rotation=DISPLAY_ROTATION,
    )

# =============================================================================
# Switch Class - imported from core.button
# =============================================================================
# Switch class imported at top from core.button

# Initialize switches
switches = [Switch(pin) for pin in SWITCH_PINS]
# A switch still held when the page changes belongs to the page it was pressed on.
# handle_switches() ignores it until it's released, so its release (or a fresh-press
# edge seen mid-hold) never fires the new page's button at that position.
held_across_page = [False] * len(switches)
print(f"Initialized {len(switches)} switches")

# Encoder (STD10 only)
if HAS_ENCODER:
    encoder = rotaryio.IncrementalEncoder(ENCODER_A_PIN, ENCODER_B_PIN, divisor=2)
    encoder_last_pos = 0
else:
    encoder = None
    encoder_last_pos = 0

# EncoderState (value/slot logic) built per-page in switch_page(); None until then.
encoder_state = None

# Expression pedals (STD10 only)
if HAS_EXPRESSION:
    exp1 = AnalogIn(EXP1_PIN)
    exp2 = AnalogIn(EXP2_PIN)
    battery = AnalogIn(BATTERY_PIN)
    # Expression pedal calibration (auto-calibrates during use)
    exp1_min, exp1_max = 2048, 63488
    exp2_min, exp2_max = 2048, 63488
    exp1_last, exp2_last = 0, 0
else:
    exp1 = exp2 = battery = None
    exp1_min = exp1_max = exp1_last = 0
    exp2_min = exp2_max = exp2_last = 0

# Battery voltage low-pass filter
vbat_filtered = 0.0
vbat_alpha = 0.01

# =============================================================================
# MIDI Setup
# =============================================================================

midi = adafruit_midi.MIDI(
    midi_in=usb_midi.ports[0],
    midi_out=usb_midi.ports[1],
    in_channel=None,  # receive on all channels; per-button channel filtering done in handle_midi()
    out_channel=0,    # default TX channel (overridden per-message via midi.send(..., channel=X))
    in_buf_size=64,
)
print("USB MIDI initialized")

# 5-pin DIN MIDI via UART (GP16=TX, GP17=RX, 31250 baud)
try:
    # 512 B holds ~160 ms of continuous DIN traffic; DIN has no flow control,
    # so bytes arriving while a repaint blocks the loop are dropped once it fills.
    _uart = busio.UART(tx=board.GP16, rx=board.GP17, baudrate=31250, timeout=0,
                       receiver_buffer_size=512)
    midi_serial = adafruit_midi.MIDI(midi_in=_uart, midi_out=_uart,
                                     in_channel=None, out_channel=0, in_buf_size=64)
    print("5-pin DIN MIDI initialized")
except Exception as e:
    midi_serial = None
    print(f"5-pin DIN MIDI init failed: {e}")


def midi_send(msg, channel=None):
    """Send a MIDI message on this pedal's enabled outputs (USB and/or DIN).

    Both default on. MIDI_LOCAL_TO_DIN is the one to turn off on a device that
    closes a MIDI ring, so its own messages never enter the ring and come back
    around to its own input."""
    if MIDI_LOCAL_TO_USB:
        midi.send(msg, channel=channel)
    if MIDI_LOCAL_TO_DIN and midi_serial is not None:
        midi_serial.send(msg, channel=channel)

# =============================================================================
# USB HID Setup (Keyboard + Mouse)
# =============================================================================
# CircuitPython 7.x on the RP2040 enables keyboard, mouse and consumer control
# HID by default; boot.py only narrows that to keyboard + mouse when a button
# has type="hid". Either way usb_hid.devices is non-empty on the device, so HID
# messages work anywhere in the config, including messages_on/off and keytimes.

hid_keyboard = None
hid_mouse = None

try:
    import usb_hid
    if usb_hid.devices:
        from adafruit_hid.keyboard import Keyboard
        from adafruit_hid.mouse import Mouse
        try:
            hid_keyboard = Keyboard(usb_hid.devices)
            print("USB HID Keyboard initialized")
        except Exception as _e:
            print(f"HID Keyboard init failed: {_e}")
        try:
            hid_mouse = Mouse(usb_hid.devices)
            print("USB HID Mouse initialized")
        except Exception as _e:
            print(f"HID Mouse init failed: {_e}")
except Exception:
    pass  # usb_hid module unavailable (not a CircuitPython device build)

# Encoder/expression config — placeholders; switch_page() sets real values at boot.
enc_config = {}
enc_push_config = {}
CC_ENCODER = 11
ENC_MIN = 0
ENC_MAX = 127
ENC_INITIAL = 64
ENC_ENABLED = False
ENC_CHANNEL = 0
ENC_STEPS = None

exp_config = {}
exp1_config = {"enabled": False, "cc": 12, "label": "EXP1", "min": 0, "max": 127, "polarity": "normal", "threshold": 2}
exp2_config = {"enabled": False, "cc": 13, "label": "EXP2", "min": 0, "max": 127, "polarity": "normal", "threshold": 2}
CC_EXP1 = 12
CC_EXP2 = 13
EXP1_CHANNEL = 0
EXP2_CHANNEL = 0

# =============================================================================
# State
# =============================================================================

# button_states and keytimes_states are placeholders; switch_page() builds real lists at boot.
button_states = []
keytimes_states = []

pc_values = [0] * 16                 # Current PC value per MIDI channel (0-15), shared across all pc_inc/pc_dec buttons
# Shared inc/dec CC values (#11), keyed (channel, cc). Any cc_inc/cc_dec button on any
# page with the same key moves and shows the same value. Lazily seeded from the first
# button that touches a key (cc_initial, else cc_min); NOT reset by switch_page().
cc_values = {}
# Deferred status/LED repaints for inc/dec values: (btn_config, value, "TX"|"RX").
# send_cc_step() and the RX path append here instead of repainting inline, and the
# main loop drains it via flush_cc_step_updates(). Repainting sets label.text, whose
# PCF glyph loader is ~6 frames deep; doing that from the bottom of the keytimes
# dispatch chain (handle_switches -> dispatch_keytimes_events -> lambda ->
# _dispatch_message -> send_cc_step -> refresh -> set_button_state) hit
# "RuntimeError: pystack exhausted" on the first slot name with uncached glyphs.
pending_cc_step_updates = []
# The STD10 encoder push is logical button BUTTON_COUNT + 1: a full button (appended to
# buttons[] by switch_page) with no LED or screen tile — set_button_state() and
# _render_keytimes_led() skip indexes >= BUTTON_COUNT. Per-button arrays size to this.
BUTTON_SLOTS = BUTTON_COUNT + (1 if HAS_ENCODER else 0)
pc_flash_timers = [0.0] * BUTTON_SLOTS  # Expiry time (monotonic) for PC button flash; 0 = inactive
hid_flash_timers = [0.0] * BUTTON_SLOTS  # Same for HID buttons
PC_FLASH_DURATION_MS = 200              # Default PC/HID button flash duration in ms
# Running LED animations (led_on / led_off / keytimes entry led), one slot per
# switch's LED group: [frames, speed_ms, start, shown_frame] or None. Set by
# paint_led(), advanced by update_led_animations() in the main loop.
led_anims = [None] * BUTTON_COUNT


# =============================================================================
# Display Setup
# =============================================================================

button_labels = []
button_boxes = []
status_label = None
exp1_label = None
exp2_label = None

if HAS_TFT:
    main_group = displayio.Group()

    # Background
    bg_bitmap = displayio.Bitmap(240, 240, 1)
    bg_palette = displayio.Palette(1)
    bg_palette[0] = 0x000000
    bg_sprite = displayio.TileGrid(bg_bitmap, pixel_shader=bg_palette, x=0, y=0)
    main_group.append(bg_sprite)

    # Geometry, boot colors, and label text all come from the shared pure
    # screen model (core/display_model.py) — the same model the browser demo
    # and tests consume. This block only turns that model into displayio.
    screen_model = build_screen(
        buttons, BUTTON_COUNT, BUTTON_FONT_HEIGHT, HAS_EXPRESSION,
        exp1_config.get("label", "EXP1"), exp2_config.get("label", "EXP2"),
        LABEL_OFF_MODE)

    for b in screen_model["buttons"]:
        # Create box background with border
        box_bitmap = displayio.Bitmap(b["w"], b["h"], 2)
        box_palette = displayio.Palette(2)
        box_palette[0] = 0x000000
        box_palette[1] = b["box_color"]  # Start in off state

        for bx in range(b["w"]):
            box_bitmap[bx, 0] = 1
            box_bitmap[bx, b["h"] - 1] = 1
        for by in range(b["h"]):
            box_bitmap[0, by] = 1
            box_bitmap[b["w"] - 1, by] = 1

        box_sprite = displayio.TileGrid(box_bitmap, pixel_shader=box_palette, x=b["x"], y=b["y"])
        button_boxes.append((box_sprite, box_palette))
        main_group.append(box_sprite)

        # Label
        lbl = label.Label(
            BUTTON_FONT,
            text=b["text"],
            color=b["label_color"],
            anchor_point=(0.5, 0.5),
            anchored_position=(b["cx"], b["cy"]),
        )
        button_labels.append(lbl)
        main_group.append(lbl)

    # Status area (center)
    _status = screen_model["status"]
    status_label = label.Label(
        STATUS_FONT,
        text=_status["text"],
        color=_status["color"],
        anchor_point=(0.5, 0.5),
        anchored_position=(_status["x"], _status["y"]),
    )
    main_group.append(status_label)

    # Expression pedal display (below status, only if device has expression)
    if HAS_EXPRESSION:
        _exp1, _exp2 = screen_model["expression"]
        exp1_label = label.Label(
            EXPRESSION_FONT,
            text=_exp1["text"],
            color=_exp1["color"],
            anchor_point=(0.5, 0.5),
            anchored_position=(_exp1["x"], _exp1["y"]),
        )
        main_group.append(exp1_label)

        exp2_label = label.Label(
            EXPRESSION_FONT,
            text=_exp2["text"],
            color=_exp2["color"],
            anchor_point=(0.5, 0.5),
            anchored_position=(_exp2["x"], _exp2["y"]),
        )
        main_group.append(exp2_label)

    display.show(main_group)

# Segmented LCD display
if HAS_SEG_DISPLAY:
    _seg_uart = busio.UART(SEG_DISPLAY_TX_PIN, SEG_DISPLAY_RX_PIN,
                           baudrate=SEG_DISPLAY_BAUDRATE, timeout=0.1)
    _SEG_DIGITS = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F]

    # The controller wants each frame SEG_DISPLAY_REPEATS times, SEG_DISPLAY_DELAY_MS
    # apart (the OEM firmware's DP_SEND1..3 states). The main loop sends the copies:
    # sleeping between them froze the pedal ~130 ms per update, switches unread.
    _seg_frame = None
    _seg_left = 0
    _seg_next = 0.0

    def _seg_display_number(n):
        """Show a number (0-999) on the 3-digit 7-segment display. Replaces a frame still being repeated."""
        global _seg_frame, _seg_left
        n = max(0, min(999, int(n)))
        d1 = _SEG_DIGITS[(n // 100) % 10] if n >= 100 else 0x00
        d2 = _SEG_DIGITS[(n // 10) % 10] if n >= 10 else 0x00
        d3 = _SEG_DIGITS[n % 10]
        _seg_frame = bytes([SEG_DISPLAY_HEADER, d1, d2, d3, SEG_DISPLAY_FOOTER])
        _seg_left = SEG_DISPLAY_REPEATS
        service_seg_display()

    def service_seg_display():
        """Send the next copy of the current frame once SEG_DISPLAY_DELAY_MS has passed since the last."""
        global _seg_left, _seg_next
        if _seg_left and time.monotonic() >= _seg_next:
            _seg_uart.write(_seg_frame)
            _seg_left -= 1
            _seg_next = time.monotonic() + SEG_DISPLAY_DELAY_MS / 1000.0

    def _seg_boot_animation():
        """Chase outer segments around all digits, mimicking the power-on LCD dance."""
        # Clockwise: top, top-right, bottom-right, bottom, bottom-left, top-left
        outer_segs = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20]
        for _ in range(3):
            for seg in outer_segs:
                _seg_uart.write(bytes([SEG_DISPLAY_HEADER, seg, seg, seg, SEG_DISPLAY_FOOTER]))
                time.sleep(0.07)
        _seg_uart.write(bytes([SEG_DISPLAY_HEADER, 0x00, 0x00, 0x00, SEG_DISPLAY_FOOTER]))

    print("Seg display initialized (GP4/GP5, 9600 baud)")


# =============================================================================
# Status Display Abstraction
# =============================================================================
# update_status(text, number=None) — single function, defined once per display type.
# TFT: shows text as-is. Seg display: shows `number` if given, else the last
# number in the text. No display: no-op. Call sites just pass a string; pass
# `number` when the text's last number isn't the one to show (e.g. "AMP 2/4").

def _extract_last_number(text):
    """Extract the last integer from a string. Returns None if not found."""
    num_str = ""
    found = None
    for c in text:
        if '0' <= c <= '9':
            num_str += c
        else:
            if num_str:
                found = int(num_str)
                num_str = ""
    if num_str:
        found = int(num_str)
    return found


if HAS_TFT and HAS_SEG_DISPLAY:
    # Both displays (shouldn't happen in practice, but handle it)
    def update_status(text, number=None):
        status_label.text = text
        n = number if number is not None else _extract_last_number(text)
        if n is not None:
            _seg_display_number(n)
elif HAS_TFT:
    def update_status(text, number=None):
        status_label.text = text
elif HAS_SEG_DISPLAY:
    def update_status(text, number=None):
        n = number if number is not None else _extract_last_number(text)
        if n is not None:
            _seg_display_number(n)
else:
    def update_status(text, number=None):
        pass


# =============================================================================
# LED & Display Helpers
# =============================================================================


def set_button_state(switch_idx, on):
    """Update LED and display for a button (1-indexed).
    
    Now uses ButtonState objects and supports keytime colors.
    """
    idx = switch_idx - 1
    if idx < 0 or idx >= BUTTON_COUNT:
        return

    btn_state = button_states[idx]
    btn_config = buttons[idx] if idx < len(buttons) else {"color": "white"}
    
    # Get color for current keytime state
    color_name = get_button_state_config(btn_config, btn_state.get_keytime()).get("color", "white")
    slot_label = None
    if btn_config.get("cc_slots"):
        # SLOT mode cc_inc/cc_dec (#11): the LED stays lit at the current slot's
        # color and the box shows the slot's name (if any). `on` is irrelevant.
        _v = get_cc_step_value(btn_config)
        color_name = cc_slot_color(btn_config, _v)
        slot_label = cc_slot_name(btn_config, _v) or btn_config.get("label", str(idx + 1))
        on = True
    color_rgb = get_color(color_name)
    off_mode = btn_config.get("off_mode", "dim")  # "dim" or "off"
    # A configured off_color owns the off state outright (full brightness),
    # overriding off_mode — that's what makes green-on/blue-off possible.
    off_color = btn_config.get("off_color")

    # Update LED
    led_idx = switch_to_led(switch_idx)
    if led_idx is not None:
        if btn_config.get("led_on") or btn_config.get("led_off"):
            # Per-LED colors / animation (LedStyle). The validator already
            # dropped these for SLOT-mode cc_inc/cc_dec.
            pattern, animation, speed_ms = resolve_button_led(btn_config, on, color_rgb)
        else:
            if on:
                rgb = color_rgb
            elif off_color:
                rgb = get_color(off_color)
            else:
                rgb = get_off_color(color_rgb, off_mode)
            pattern, animation, speed_ms = (rgb, rgb, rgb), "solid", 0
        paint_led(led_idx, pattern, animation, speed_ms)

    # Update display. Pass a config whose color is already resolved to the
    # current keytime state; button_visual() then applies the on/off rule
    # (display.label_off_mode) — the same rule the boot screen used.
    if HAS_TFT and idx < len(button_labels):
        resolved = dict(btn_config)
        resolved["color"] = color_name
        paint_tile(idx, button_visual(resolved, on, LABEL_OFF_MODE), slot_label)


def paint_tile(idx, visual, text):
    """Draw a display_model visual onto screen tile idx (label + box)."""
    if text is not None:
        button_labels[idx].text = text[:6]
    button_labels[idx].color = visual["label_color"]
    _, box_palette = button_boxes[idx]
    box_palette[0] = visual.get("fill_color", 0x000000)
    box_palette[1] = visual["box_color"]


def _write_led_frame(led_idx, frame):
    base = led_idx * 3
    for j in range(3):
        p = base + LED_RING[j]
        if p < LED_COUNT:
            pixels[p] = frame[j]


def paint_led(led_idx, pattern, animation, speed_ms):
    """Show a switch's three-LED pattern and start (or keep) its animation.

    A repaint with the same frames and speed keeps the running animation's
    phase, so a host that resends the same state many times a second doesn't
    restart a flash on every message and freeze it in its on phase. It still
    rewrites the current frame: something else (the boot splash) may have
    painted over these pixels.
    """
    frames = style_frames(pattern, animation)
    frame = frames[0]
    if len(frames) > 1:
        current = led_anims[led_idx]
        if current is not None and current[0] == frames and current[1] == speed_ms:
            frame = frames[current[3]]
        else:
            led_anims[led_idx] = [frames, speed_ms, time.monotonic(), 0]
    else:
        led_anims[led_idx] = None
    _write_led_frame(led_idx, frame)
    pixels.show()


def update_led_animations():
    """Advance running LED animations. Call each main loop; cheap when idle.

    Writes only the switches whose frame changed, then one pixels.show().
    """
    now = time.monotonic()
    changed = False
    for led_idx in range(BUTTON_COUNT):
        anim = led_anims[led_idx]
        if anim is None:
            continue
        i = frame_index(anim[2], now, anim[1], len(anim[0]))
        if i != anim[3]:
            anim[3] = i
            _write_led_frame(led_idx, anim[0][i])
            changed = True
    if changed:
        pixels.show()


def init_leds():
    """Initialize all LEDs to off/dim state."""
    for i in range(1, BUTTON_COUNT + 1):
        set_button_state(i, False)


def clamp_pc_value(value):
    """Clamp PC value to valid MIDI range (0-127)."""
    return max(0, min(127, value))


def flash_pc_button(button_idx, flash_ms=PC_FLASH_DURATION_MS):
    """Light LED briefly for PC button press feedback.

    Args:
        button_idx: 1-indexed button number (matches set_button_state convention)
        flash_ms: flash duration in milliseconds
    """
    set_button_state(button_idx, True)
    pc_flash_timers[button_idx - 1] = time.monotonic() + flash_ms / 1000.0


def update_select_group(active_btn_num, group):
    """Activate one select-mode button and deactivate its group siblings.

    Iterates all buttons; for each select-mode member matching `group`,
    sets state on iff it's the active button. LED follows via set_button_state,
    which respects each button's own off_mode.

    Writes only LED + button_states; never sends MIDI. Safe to call from RX
    paths without infinite-loop risk.

    Args:
        active_btn_num: 1-indexed button number to activate (others in group deactivate)
        group: select_group string identifier; empty string is a no-op
    """
    if not group:
        return
    for i, cfg in enumerate(buttons):
        if cfg.get("mode") == "select" and cfg.get("select_group") == group:
            on = (i + 1) == active_btn_num
            button_states[i].state = on
            set_button_state(i + 1, on)


def switch_page(n):
    """Switch the active page in RAM and re-render everything page-dependent.

    Device never writes config to disk; this only mutates RAM. Reset-on-entry:
    button/keytimes/encoder state rebuild from config defaults (latches/cycles
    are NOT preserved across switches). pc_values[] (patch memory) and cc_values
    (shared inc/dec CC values, #11) are NOT reset.
    """
    global active_page, buttons
    global CC_ENCODER, ENC_MIN, ENC_MAX, ENC_INITIAL
    global ENC_ENABLED, ENC_CHANNEL, ENC_STEPS
    global enc_config, enc_push_config
    global exp_config, exp1_config, exp2_config, CC_EXP1, CC_EXP2, EXP1_CHANNEL, EXP2_CHANNEL
    global button_states, keytimes_states, encoder_state

    config["active_page"] = _clamp_page(n)
    active_page = get_active_page(config)
    # Copy: the encoder push is appended below. Pad so the push always lands at
    # index BUTTON_COUNT (validate_config already pads; this is belt and braces).
    buttons = list(active_page.get("buttons", []))[:BUTTON_COUNT]
    while len(buttons) < BUTTON_COUNT:
        buttons.append({"label": str(len(buttons) + 1), "cc": 20 + len(buttons), "color": "white"})

    _page_channel = active_page.get("global_channel", config.get("global_channel", 0))
    if not isinstance(_page_channel, int) or _page_channel < 0 or _page_channel > 15:
        _page_channel = config.get("global_channel", 0)

    enc_config = active_page.get("encoder", {"enabled": True, "cc": 11, "label": "ENC", "min": 0, "max": 127, "initial": 64})
    # validate_config validated any push the config has; a page without one still
    # gets the default push (CC 14 momentary), same as before.
    enc_push_config = enc_config.get("push")
    if not isinstance(enc_push_config, dict):
        enc_push_config = validate_encoder_push(None, BUTTON_COUNT, _page_channel)
    if HAS_ENCODER and enc_push_config.get("enabled", True):
        buttons.append(enc_push_config)
    CC_ENCODER = enc_config.get("cc", 11)
    ENC_MIN = enc_config.get("min", 0)
    ENC_MAX = enc_config.get("max", 127)
    ENC_INITIAL = enc_config.get("initial", 64)
    ENC_ENABLED = enc_config.get("enabled", True) and HAS_ENCODER
    ENC_CHANNEL = enc_config.get("channel", _page_channel)
    ENC_STEPS = enc_config.get("steps", None)

    # A page without an expression block leaves both inputs off: an empty jack
    # floats and its reading drifts, which would send a stream of CCs (#160).
    exp_config = active_page.get("expression", {})
    exp1_config = exp_config.get("exp1", {"enabled": False, "cc": 12, "label": "EXP1", "min": 0, "max": 127, "polarity": "normal", "threshold": 2})
    exp2_config = exp_config.get("exp2", {"enabled": False, "cc": 13, "label": "EXP2", "min": 0, "max": 127, "polarity": "normal", "threshold": 2})
    CC_EXP1 = exp1_config.get("cc", 12)
    CC_EXP2 = exp2_config.get("cc", 13)
    EXP1_CHANNEL = exp1_config.get("channel", _page_channel)
    EXP2_CHANNEL = exp2_config.get("channel", _page_channel)

    button_states = []
    for i in range(len(buttons)):
        _btn_cfg = buttons[i]
        button_states.append(ButtonState(
            cc=_btn_cfg.get("cc", 0),
            mode=_btn_cfg.get("mode", "toggle"),
            keytimes=_btn_cfg.get("keytimes", 1),
        ))

    keytimes_states = [None] * len(buttons)
    for i in range(len(buttons)):
        _kt_cfg = buttons[i]
        if _kt_cfg.get("mode") == "keytimes":
            _kt_threshold = get_long_press_threshold_ms(config, _kt_cfg)
            keytimes_states[i] = KeytimesButtonState(
                _kt_threshold, len(_kt_cfg.get("short", [])), len(_kt_cfg.get("long", [])))

    for i in range(BUTTON_SLOTS):
        pc_flash_timers[i] = 0.0
        hid_flash_timers[i] = 0.0
    encoder_state = EncoderState(CC_ENCODER, ENC_INITIAL, ENC_STEPS)

    if HAS_TFT:
        for i in range(BUTTON_COUNT):
            _btn_cfg = buttons[i] if i < len(buttons) else {"label": str(i + 1), "color": "white"}
            # Same boot-off state build_screen() renders — shared so a page
            # flip re-labels exactly as the initial screen did.
            paint_tile(i, button_visual(_btn_cfg, False, LABEL_OFF_MODE),
                       _btn_cfg.get("label", str(i + 1)))
        if HAS_EXPRESSION and exp1_label is not None:
            exp1_label.text = exp1_config.get("label", "EXP1") + ": ---"
            exp2_label.text = exp2_config.get("label", "EXP2") + ": ---"

    init_leds()
    # At boot the seg-display animation that follows wipes this; the startup
    # block calls it again afterwards. Page switches land here only.
    show_cc_step_resting_status()


def handle_pc_select_press(btn_num, btn_config, channel):
    """Handle a select-mode PC button activation (local press).

    Sends PC and claims active membership in the select group. Honors
    select_repress for already-active presses.

    PC + select_repress="deselect" is preserved at config level but no-oped
    in firmware (falls through to the resend path here) — gated on #47
    multi-message support landing. Existing configs won't need migration
    once it does. Returns True when the PC was sent, None when suppressed.
    """
    btn_state = button_states[btn_num - 1]
    program = btn_config.get("program", 0)
    group = btn_config.get("select_group", "")
    repress = btn_config.get("select_repress", "resend")

    if btn_state.state and repress == "nothing":
        return None  # already active, suppress repeat

    # Note: PC + active + repress=="deselect" reaches here too (intentional V1 no-op).
    midi_send(ProgramChange(program), channel=channel)
    print(f"[MIDI TX] Ch{channel+1} PC{program} (switch {btn_num}, select)")
    update_status(f"TX PC{program}")
    update_select_group(btn_num, group)
    return True


def handle_cc_select_press(btn_num, btn_config, channel):
    """Handle a select-mode CC button activation (local press).

    Sends CC (cc_on for activate, cc_off for self-deselect) and updates
    select-group LEDs. Honors select_repress for already-active presses.
    Returns True (activated), False (deselected) or None (nothing sent).
    """
    btn_state = button_states[btn_num - 1]
    cc = btn_config.get("cc", 0)
    cc_on = btn_config.get("cc_on", 127)
    cc_off = btn_config.get("cc_off", 0)
    group = btn_config.get("select_group", "")
    repress = btn_config.get("select_repress", "resend")

    if btn_state.state and repress == "nothing":
        return None

    if btn_state.state and repress == "deselect":
        # Self-toggle off: send cc_off, this button off, group has no active member.
        midi_send(ControlChange(cc, cc_off), channel=channel)
        print(f"[MIDI TX] Ch{channel+1} CC{cc}={cc_off} (switch {btn_num}, select deselect)")
        update_status(f"TX CC{cc}={cc_off}")
        btn_state.state = False
        set_button_state(btn_num, False)
        return False

    midi_send(ControlChange(cc, cc_on), channel=channel)
    print(f"[MIDI TX] Ch{channel+1} CC{cc}={cc_on} (switch {btn_num}, select)")
    update_status(f"TX CC{cc}={cc_on}")
    update_select_group(btn_num, group)
    return True


def get_cc_step_value(btn_config):
    """Current shared inc/dec value for a cc_inc/cc_dec button, seeding it on first use."""
    key = cc_step_key(btn_config)
    if key not in cc_values:
        cc_values[key] = cc_step_initial(btn_config)
    return cc_values[key]


def _show_cc_step(btn_config, value, prefix):
    """Status line for a cc_inc/cc_dec value: 'TX CC20=64' in STEP mode, the slot
    name or 'TX AMP 2/4' in SLOT mode (seg display shows the slot number).
    prefix may be "" for the resting display (boot / page switch)."""
    lead = prefix + " " if prefix else ""
    if btn_config.get("cc_slots"):
        update_status(lead + cc_slot_text(btn_config, value),
                      number=cc_slot_index(btn_config, value) + 1)
    else:
        update_status(lead + "CC" + str(btn_config.get("cc", 0)) + "=" + str(value))


def show_cc_step_resting_status():
    """Put the first inc/dec button's current value/slot on the status line.

    Called after boot and after every page switch. On DUO2/ONE1 the segment
    display is the ONLY place a slot is visible, and nothing else writes it until
    a press or an incoming CC — so a freshly booted ONE showed a blank display
    while its LED already had the slot color. First matching button wins when a
    page has several (DUO2 with two slot buttons shows button 1's).
    """
    for cfg in buttons:
        if is_cc_step_button(cfg):
            _show_cc_step(cfg, get_cc_step_value(cfg), "")
            return


def _refresh_cc_step_buttons(key):
    """Re-render every button on the active page sharing inc/dec key (channel, cc).

    Value changed (local press or RX): STEP buttons flash; SLOT buttons repaint
    to the new slot color/name (keytimes buttons too — in SLOT mode the slot
    table owns their LED/label, see _render_keytimes_led). Keytimes buttons in
    STEP mode are left to their entry colors (no flash).

    Main-loop only (via flush_cc_step_updates) — see pending_cc_step_updates.
    """
    for i, cfg in enumerate(buttons):
        if not is_cc_step_button(cfg) or cc_step_key(cfg) != key:
            continue
        if cfg.get("cc_slots"):
            set_button_state(i + 1, True)
        elif cfg.get("mode") != "keytimes":
            flash_pc_button(i + 1, cfg.get("flash_ms", PC_FLASH_DURATION_MS))


def flush_cc_step_updates():
    """Drain pending inc/dec repaints: status line + every button on each key.

    Called once per main-loop iteration so the label.text / glyph-loader call
    chain starts from a shallow stack (same depth as update_pc_flash_timers).
    """
    while pending_cc_step_updates:
        btn_config, value, prefix = pending_cc_step_updates.pop(0)
        _show_cc_step(btn_config, value, prefix)
        _refresh_cc_step_buttons(cc_step_key(btn_config))


def send_cc_step(btn_num, btn_config, direction, origin):
    """Step the shared CC value for a cc_inc/cc_dec button (#11) and send it.

    direction: +1 (cc_inc) or -1 (cc_dec). Uses the button-level cc/channel/range
    fields (shared with a keytimes button's entries — they only pick a direction).
    MIDI goes out immediately; the LED/display repaint is deferred to the main loop.
    """
    key = cc_step_key(btn_config)
    channel, cc = key
    new = cc_step_next(btn_config, get_cc_step_value(btn_config), direction)
    cc_values[key] = new
    midi_send(ControlChange(cc, new), channel=channel)
    print(f"[MIDI TX] Ch{channel+1} CC{cc}={new} (switch {btn_num}, {origin})")
    pending_cc_step_updates.append((btn_config, new, "TX"))


def _expire_flash_timers(timers, now):
    """Turn off LEDs for a single flash-timer array whose expiry has passed."""
    for i in range(BUTTON_SLOTS):
        if timers[i] > 0 and now >= timers[i]:
            timers[i] = 0.0
            set_button_state(i + 1, False)


def update_pc_flash_timers():
    """Turn off LEDs whose flash period has expired. Call each main loop."""
    now = time.monotonic()
    _expire_flash_timers(pc_flash_timers, now)
    _expire_flash_timers(hid_flash_timers, now)


# =============================================================================
# Polling Functions
# =============================================================================


def _process_midi_msg(msg, source="USB"):
    """Process a received MIDI message — update LED/button state."""
    global pending_page_target
    if not msg:
        return

    msg_channel = getattr(msg, 'channel', 0) or 0

    if isinstance(msg, ControlChange):
        cc = msg.control
        val = msg.value
        if MIDI_RX_LOG:
            print(f"[MIDI RX {source}] Ch{msg_channel+1} CC{cc}={val}")

        # MIDI-IN CC page control (#15 P3b): a matching page_control CC short-circuits
        # button-CC processing entirely (MIDI THRU still forwards it downstream).
        tgt = resolve_page_control(
            config.get("page_control"), cc, val, msg_channel,
            config.get("active_page", 0), len(config.get("pages", [])))
        if tgt is not None:
            # Same-page guard: switch_page() has no no-op path — it rebuilds buttons[]
            # and resets latch/keytimes state. Skip the switch when already there, but
            # still return: a matched page CC is a dedicated input either way.
            if tgt != config.get("active_page", 0):
                pending_page_target = tgt
                print(f"[PAGE] CC{cc}={val} -> page {tgt}")
                update_status(f"PAGE {tgt + 1}")
            return

        # Matching rules live in core/midi_rx.py (unit-tested); side effects
        # stay here. update_select_group is LED/state-only, so no MIDI echo
        # and no feedback risk. select_repress is intentionally not consulted
        # on RX — it applies only to local presses; RX is idempotent
        # LED-and-state-only.
        action, i, extra = find_cc_rx_action(buttons, cc, val, msg_channel)
        if action == "cc_step":
            # Inc/dec button (#11): the host sets the shared value. LED/display
            # react only when the value (STEP) or the slot (SLOT) actually changes;
            # LED-and-state-only, no MIDI echo.
            btn_config = buttons[i]
            key = cc_step_key(btn_config)
            old = get_cc_step_value(btn_config)
            new = cc_step_clamp(btn_config, val)
            cc_values[key] = new
            if btn_config.get("cc_slots"):
                changed = cc_slot_index(btn_config, new) != cc_slot_index(btn_config, old)
            else:
                changed = new != old
            if changed:
                pending_cc_step_updates.append((btn_config, new, "RX"))
        elif action == "keytimes":
            # Host-driven cycle sync (#200): move the press cycle to the matched entry
            # and repaint. State/LED-only — the entry's down/up messages are NOT
            # dispatched, so this can't echo back to the host.
            kt_state = keytimes_states[i]
            press = extra["press"]
            cycle = kt_state.short_cycle if press == "short" else kt_state.long_cycle
            cycle.sync_to(extra["entry"])
            apply_keytimes_entry_render(kt_state, press, buttons[i][press][extra["entry"]])
            kt_state.last_fired = press
            _render_keytimes_led(i + 1, kt_state, buttons[i])
        elif action == "select":
            update_select_group(i + 1, buttons[i].get("select_group", ""))
        elif action == "state":
            btn_config = buttons[i]
            cc_on = btn_config.get("cc_on", 127)
            cc_off = btn_config.get("cc_off", 0)
            new_state = button_states[i].on_midi_receive(val, cc_on, cc_off)
            set_button_state(i + 1, new_state)

    elif isinstance(msg, NoteOn):
        note = msg.note
        vel = msg.velocity
        if MIDI_RX_LOG:
            print(f"[MIDI RX {source}] Ch{msg_channel+1} NoteOn{note} vel{vel}")
        i = find_note_rx_target(buttons, button_states, note, vel > 0, msg_channel)
        if i is not None:
            button_states[i].state = vel > 0
            set_button_state(i + 1, vel > 0)

    elif isinstance(msg, NoteOff):
        note = msg.note
        if MIDI_RX_LOG:
            print(f"[MIDI RX {source}] Ch{msg_channel+1} NoteOff{note}")
        i = find_note_rx_target(buttons, button_states, note, False, msg_channel)
        if i is not None:
            button_states[i].state = False
            set_button_state(i + 1, False)

    elif isinstance(msg, ProgramChange):
        program = msg.patch
        if MIDI_RX_LOG:
            print(f"[MIDI RX {source}] Ch{msg_channel+1} PC{program}")
        pc_values[msg_channel] = program
        update_status(f"RX PC{program}")
        # Select-mode: activate the matching select-mode PC button and dim its
        # group siblings. LED/state-only (no MIDI echo), so no feedback risk.
        # select_repress is intentionally not consulted on RX — it applies only
        # to local presses; RX is idempotent LED-and-state-only.
        for i, btn_config in enumerate(buttons):
            if (btn_config.get("type") == "pc" and btn_config.get("mode") == "select"
                    and btn_config.get("program") == program
                    and btn_config.get("channel", 0) == msg_channel):
                update_select_group(i + 1, btn_config.get("select_group", ""))
                break


MIDI_RX_BATCH = 32  # max messages drained per port per main-loop pass
# Per-message RX prints cost several ms each over USB CDC, which caps how many
# messages per second the pedal can absorb. Off until poll_console() turns them on.
MIDI_RX_LOG = False
RX_LOG_SECONDS = 30
_rx_log_until = 0.0
_rx_count = 0     # dev_mode-only throughput stats, reported once a second
_rx_busy_ns = 0


def poll_console():
    """An "r" on the serial console prints received MIDI for RX_LOG_SECONDS.

    The Config Editor's Assistant sends it to see what reaches the pedal (#230).
    It turns itself off, so a closed editor can't leave the prints on. Reads
    usb_cdc.console, not sys.stdin: stdin decodes UTF-8, and one stray high byte
    would block the main loop waiting for the rest of the character.
    """
    global MIDI_RX_LOG, _rx_log_until
    console = usb_cdc.console
    if console is not None and console.in_waiting:
        if console.read(1) == b"r":
            MIDI_RX_LOG = True
            _rx_log_until = time.monotonic() + RX_LOG_SECONDS
            print(f"[RX LOG] on for {RX_LOG_SECONDS} s")
    elif MIDI_RX_LOG and time.monotonic() > _rx_log_until:
        MIDI_RX_LOG = False


def handle_midi():
    """Drain pending MIDI on both ports, up to MIDI_RX_BATCH each per pass.

    One message per pass made the whole main loop (switch scan, display
    refresh) the per-message cost — ~10 ms on a Mini6 — so a host that sends
    in bursts (e.g. Visibox: every note on all 16 channels) built a backlog
    that took seconds to drain and replayed stale LED states. The cap keeps
    a flood from starving the switch scan.
    """
    global _rx_count, _rx_busy_ns
    if not DEV_MODE:
        for _ in range(MIDI_RX_BATCH):
            if not _handle_midi_once():
                break
        return
    # dev_mode: same drain, timed. monotonic_ns() returns a heap-allocated long
    # on CircuitPython, so performance mode skips it entirely.
    t0 = time.monotonic_ns()
    n = 0
    for _ in range(MIDI_RX_BATCH):
        if not _handle_midi_once():
            break
        n += 1
    if n:
        _rx_count += n
        _rx_busy_ns += time.monotonic_ns() - t0


def _handle_midi_once():
    """Receive and handle at most one message per port. True if any arrived."""
    got = False
    # --- USB MIDI in ---
    usb_msg = midi.receive()
    if usb_msg:
        got = True
        if MIDI_USB_TO_LOCAL:
            _process_midi_msg(usb_msg, source="USB")
        # Thru must carry the source channel through explicitly: adafruit_midi's
        # send() falls back to out_channel (0) when channel is None, which would
        # rewrite every forwarded message onto channel 1. Read it before the
        # first send -- send() assigns msg.channel on the message object.
        # System messages (SysEx, clock) have no channel; None is right there.
        usb_ch = getattr(usb_msg, "channel", None)
        # USB -> DIN (cross)
        if MIDI_THRU_USB_TO_DIN and midi_serial is not None:
            try:
                midi_serial.send(usb_msg, channel=usb_ch)
            except Exception:
                pass
        # USB -> USB (loopback to host; opt-in)
        if MIDI_THRU_USB_TO_USB:
            try:
                midi.send(usb_msg, channel=usb_ch)
            except Exception:
                pass

    # --- 5-pin DIN MIDI in ---
    if midi_serial is not None:
        din_msg = midi_serial.receive()
        if din_msg:
            got = True
            if MIDI_DIN_TO_LOCAL:
                _process_midi_msg(din_msg, source="DIN")
            din_ch = getattr(din_msg, "channel", None)
            # DIN -> USB (cross)
            if MIDI_THRU_DIN_TO_USB:
                try:
                    midi.send(din_msg, channel=din_ch)
                except Exception:
                    pass
            # DIN -> DIN (classic MIDI THRU pass-through)
            if MIDI_THRU_DIN_TO_DIN:
                try:
                    midi_serial.send(din_msg, channel=din_ch)
                except Exception:
                    pass
    return got


def _dispatch_message(msg, default_channel, btn_num):
    """Send a single Message dict (keytimes entry, or a button's messages_on/off) to MIDI or HID.

    Routes by msg["type"]. Falls back to default_channel for the button when the
    message itself doesn't specify a channel. Used by handle_switches() via the
    callback passed to dispatch_keytimes_events().
    """
    global pending_page_target
    channel = msg.get("channel", default_channel)
    mtype = msg.get("type", "cc")
    if mtype == "cc":
        cc = msg.get("cc", 0)
        val = msg.get("value", 0)
        midi_send(ControlChange(cc, val), channel=channel)
        print(f"[MIDI TX] Ch{channel+1} CC{cc}={val} (switch {btn_num})")
        update_status(f"TX CC{cc}={val}")
    elif mtype == "note":
        note = msg.get("note", 60)
        vel = msg.get("velocity", 127)
        if vel > 0:
            midi_send(NoteOn(note, vel), channel=channel)
            print(f"[MIDI TX] Ch{channel+1} NoteOn{note} vel{vel} (switch {btn_num})")
        else:
            midi_send(NoteOff(note, 0), channel=channel)
            print(f"[MIDI TX] Ch{channel+1} NoteOff{note} (switch {btn_num})")
        update_status(f"TX Note{note}")
    elif mtype == "pc":
        program = msg.get("program", 0)
        midi_send(ProgramChange(program), channel=channel)
        pc_values[channel] = program
        print(f"[MIDI TX] Ch{channel+1} PC{program} (switch {btn_num})")
        update_status(f"TX PC{program}")
    elif mtype in ("pc_inc", "pc_dec"):
        step = msg.get("step", 1)
        delta = step if mtype == "pc_inc" else -step
        pc_values[channel] = clamp_pc_value(pc_values[channel] + delta)
        midi_send(ProgramChange(pc_values[channel]), channel=channel)
        print(f"[MIDI TX] Ch{channel+1} PC{pc_values[channel]} (switch {btn_num})")
        update_status(f"TX PC{pc_values[channel]}")
    elif mtype in ("cc_inc", "cc_dec"):
        # With its own cc the message carries its own channel/step/range (validated
        # into cc_inc button field names); without one it's direction only and
        # steps the button-level fields (#11).
        step_cfg = msg if "cc" in msg else buttons[btn_num - 1]
        send_cc_step(btn_num, step_cfg, 1 if mtype == "cc_inc" else -1, "msg " + mtype)
    elif mtype in ("page_inc", "page_dec", "page_jump"):
        # Defer the actual switch — set the target; handle_switches() drains it after
        # its scan loop so buttons[]/state arrays aren't swapped mid-iteration.
        if mtype == "page_inc":
            action, amount = "inc", msg.get("page_step", 1)
        elif mtype == "page_dec":
            action, amount = "dec", msg.get("page_step", 1)
        else:
            action, amount = "jump", msg.get("page", 0)
        pending_page_target = resolve_page_target(
            config.get("active_page", 0), len(config.get("pages", [])), action, amount)
        print(f"[PAGE] {mtype} -> page {pending_page_target} (switch {btn_num})")
        update_status(f"PAGE {pending_page_target + 1}")
    elif mtype == "hid":
        action = msg.get("action", "send")
        key = msg.get("key")
        modifier = msg.get("modifier")
        delay_ms = msg.get("delay_ms", 50)
        dispatch_hid(hid_keyboard, hid_mouse, action, key, modifier, delay_ms)
        key_label = key if key else "?"
        print(f"[HID TX] {action} {key_label} (switch {btn_num})")
        update_status(f"HID {action}")


def _send_extra_messages(btn_config, on, channel, btn_num):
    """Send a button's messages_on (on=True) or messages_off (on=False); None sends nothing.

    Called right after the button's own message, so the extras go out in the
    order they're listed, after it.
    """
    if on is None:
        return
    for msg in btn_config.get("messages_on" if on else "messages_off", ()):
        _dispatch_message(msg, channel, btn_num)


def _render_keytimes_led(btn_num, state, btn_config):
    """Update LED + display for a mode: "keytimes" button based on its current state.

    LED, label TEXT, and label COLOR all key off last_fired: only the most recently
    fired timing class owns the render. resolve_keytimes_render_color() suppresses the
    inactive layer so the active class's color wins, then applies the kill-switch /
    precedence / dim / button-fallback rules. This prevents both the stale-label bug
    (#143) and the sticky-color bug (#157), where a long press left its label/color
    stuck on every subsequent short press.

    Label COLOR is the same resolved color recomputed at full brightness (dim
    stripped), with a fallback to the button color so it is never black-on-black (#143).
    """
    idx = btn_num - 1
    if idx < 0 or idx >= BUTTON_COUNT:
        return

    if btn_config.get("cc_slots"):
        # SLOT-mode cc_inc/cc_dec entries (#11): the slot table owns LED color and
        # label for every press length; per-entry color/label do not apply.
        set_button_state(btn_num, True)
        return

    # LED: last_fired gates which layer wins, so a stale long color can't stick (#157),
    # unless long_overlay opts into the latching-modifier behavior (long decorates short).
    # resolve_keytimes_led() applies the same rules plus each entry's LedStyle.
    long_overlay = btn_config.get("long_overlay", False)
    pattern, animation, speed_ms = resolve_keytimes_led(state.last_fired,
                                                        state.short_color, state.short_dim, state.short_led,
                                                        state.long_color, state.long_dim, state.long_led,
                                                        btn_config.get("color"),
                                                        long_overlay)

    led_idx = switch_to_led(btn_num)
    if led_idx is not None:
        paint_led(led_idx, pattern, animation, speed_ms)

    if HAS_TFT and idx < len(button_labels):
        # Label text + colors follow the shared #143/#157 rules in
        # display_model.keytimes_visual(). box_color there is the same
        # rgb_to_hex(rgb) resolved above (same inputs); label_color is the
        # full-brightness resolve with a black->button-color fallback.
        visual = keytimes_visual(state, btn_config)
        paint_tile(idx, visual, visual["text"])


def handle_switches():
    """Handle footswitch presses with keytimes support."""
    global pending_page_target
    # STD10: switch 0 is the encoder push (logical button BUTTON_COUNT + 1, no LED),
    # 1-10 are footswitches. Other devices: indices 0..N-1 are footswitches.
    now = time.monotonic()
    for i in range(len(switches)):
        sw = switches[i]
        if held_across_page[i]:
            # changed() keeps Switch.last_state in step so release isn't seen as an edge later.
            _, pressed = sw.changed()
            if not pressed:
                held_across_page[i] = False
            continue
        if HAS_ENCODER:
            btn_num = i if i else BUTTON_COUNT + 1
        else:
            btn_num = i + 1
        idx = btn_num - 1
        if idx >= len(buttons):
            continue  # encoder push disabled on this page
        btn_config = buttons[idx]

        # Keytimes mode (#48): poll-driven dispatch via PressTracker. Runs every loop iteration
        # so the long-press threshold timer fires even when the switch state is steady.
        if btn_config.get("mode") == "keytimes":
            # Defensive: keytimes_states is sized to len(buttons); idx should already be in range
            # given the switches loop above, but guard explicitly to mirror the buttons[] fallback at L1084.
            if idx >= len(keytimes_states):
                continue
            kt_state = keytimes_states[idx]
            if kt_state is None:
                continue
            events = kt_state.tracker.update(sw.pressed, now)
            if events:
                default_channel = btn_config.get("channel", 0)
                # Pass the handler + its extra args rather than a lambda adapter: one
                # stack frame fewer under every keytimes message (pystack is small).
                dispatch_keytimes_events(
                    events, kt_state, btn_config,
                    _dispatch_message, (default_channel, btn_num)
                )
                _render_keytimes_led(btn_num, kt_state, btn_config)
            continue

        # Legacy modes (toggle/momentary/flash/select): edge-triggered dispatch.
        changed, pressed = sw.changed()

        if changed:
            btn_state = button_states[idx]

            message_type = btn_config.get("type", "cc")
            mode = btn_config.get("mode", "toggle")
            channel = btn_config.get("channel", 0)
            # True/False: send messages_on/messages_off after the button's own message.
            extra = None

            if message_type == "cc":
                if mode == "select":
                    if pressed:
                        _send_extra_messages(btn_config, handle_cc_select_press(btn_num, btn_config, channel),
                                             channel, btn_num)
                    continue
                if pressed:
                    btn_state.advance_keytime()
                state_cfg = get_button_state_config(btn_config, btn_state.get_keytime())
                cc = state_cfg.get("cc", 20 + idx)
                cc_on = state_cfg.get("cc_on", 127)
                cc_off = state_cfg.get("cc_off", 0)
                # cc_receive hands the LED to the host: the press still sends, but
                # only the incoming state CC repaints. Without this the foot and the
                # host fight — momentary would darken the LED on every release even
                # while the host reports the state still on.
                host_led = "cc_receive" in btn_config
                if mode == "momentary":
                    val = cc_on if pressed else cc_off
                    if not host_led:
                        set_button_state(btn_num, pressed)
                    midi_send(ControlChange(cc, val), channel=channel)
                    print(f"[MIDI TX] Ch{channel+1} CC{cc}={val} (switch {btn_num}, momentary)")
                    update_status(f"TX CC{cc}={val}")
                    extra = pressed
                elif pressed:
                    # Keytimes cycling always stays on; standard toggle flips on/off.
                    # The flip still runs under host_led — RX writes the same state,
                    # so the next press sends the opposite of what the host last reported.
                    new_state = True if btn_state.keytimes > 1 else not btn_state.state
                    btn_state.state = new_state
                    if not host_led:
                        set_button_state(btn_num, new_state)
                    val = cc_on if new_state else cc_off
                    midi_send(ControlChange(cc, val), channel=channel)
                    print(f"[MIDI TX] Ch{channel+1} CC{cc}={val} (switch {btn_num}, toggle)")
                    update_status(f"TX CC{cc}={val}")
                    extra = new_state

            elif message_type == "note":
                if pressed:
                    btn_state.advance_keytime()
                state_cfg = get_button_state_config(btn_config, btn_state.get_keytime())
                note = state_cfg.get("note", 60)
                vel_on = state_cfg.get("velocity_on", 127)
                vel_off = state_cfg.get("velocity_off", 0)
                if mode == "momentary":
                    if pressed:
                        midi_send(NoteOn(note, vel_on), channel=channel)
                        btn_state.state = True  # keep in sync: note RX dedupes on it
                        set_button_state(btn_num, True)
                        print(f"[MIDI TX] Ch{channel+1} NoteOn{note} vel{vel_on} (switch {btn_num})")
                        update_status(f"TX Note{note}")
                    else:
                        midi_send(NoteOff(note, vel_off), channel=channel)
                        btn_state.state = False
                        set_button_state(btn_num, False)
                        print(f"[MIDI TX] Ch{channel+1} NoteOff{note} (switch {btn_num})")
                    extra = pressed
                elif pressed:
                    # Keytimes cycling always stays on; standard toggle flips on/off
                    new_state = True if btn_state.keytimes > 1 else not btn_state.state
                    btn_state.state = new_state
                    set_button_state(btn_num, new_state)
                    if new_state:
                        midi_send(NoteOn(note, vel_on), channel=channel)
                        print(f"[MIDI TX] Ch{channel+1} NoteOn{note} vel{vel_on} (switch {btn_num}, toggle on)")
                        update_status(f"TX Note{note} ON")
                    else:
                        midi_send(NoteOff(note, vel_off), channel=channel)
                        print(f"[MIDI TX] Ch{channel+1} NoteOff{note} (switch {btn_num}, toggle off)")
                        update_status(f"TX Note{note} OFF")
                    extra = new_state

            elif message_type == "pc":
                if mode == "select":
                    if pressed:
                        _send_extra_messages(btn_config, handle_pc_select_press(btn_num, btn_config, channel),
                                             channel, btn_num)
                    continue
                if pressed:
                    btn_state.advance_keytime()
                    state_cfg = get_button_state_config(btn_config, btn_state.get_keytime())
                    program = state_cfg.get("program", 0)
                    midi_send(ProgramChange(program), channel=channel)
                    print(f"[MIDI TX] Ch{channel+1} PC{program} (switch {btn_num})")
                    update_status(f"TX PC{program}")
                    if mode == "toggle":
                        new_state = not btn_state.state
                        btn_state.state = new_state
                        set_button_state(btn_num, new_state)
                    elif mode == "momentary":
                        btn_state.state = True
                        set_button_state(btn_num, True)
                    else:  # "flash" (default)
                        flash_pc_button(btn_num, btn_config.get("flash_ms", PC_FLASH_DURATION_MS))
                    extra = btn_state.state if mode == "toggle" else True
                elif mode == "momentary":
                    btn_state.state = False
                    set_button_state(btn_num, False)
                    extra = False

            elif message_type == "pc_inc":
                if pressed:
                    btn_state.advance_keytime()
                    state_cfg = get_button_state_config(btn_config, btn_state.get_keytime())
                    step = state_cfg.get("pc_step", 1)
                    pc_values[channel] = clamp_pc_value(pc_values[channel] + step)
                    midi_send(ProgramChange(pc_values[channel]), channel=channel)
                    print(f"[MIDI TX] Ch{channel+1} PC{pc_values[channel]} (switch {btn_num}, inc)")
                    update_status(f"TX PC{pc_values[channel]}")
                    if mode == "toggle":
                        new_state = not btn_state.state
                        btn_state.state = new_state
                        set_button_state(btn_num, new_state)
                    elif mode == "momentary":
                        btn_state.state = True
                        set_button_state(btn_num, True)
                    else:  # "flash" (default)
                        flash_pc_button(btn_num, btn_config.get("flash_ms", PC_FLASH_DURATION_MS))
                    extra = btn_state.state if mode == "toggle" else True
                elif mode == "momentary":
                    btn_state.state = False
                    set_button_state(btn_num, False)
                    extra = False

            elif message_type == "pc_dec":
                if pressed:
                    btn_state.advance_keytime()
                    state_cfg = get_button_state_config(btn_config, btn_state.get_keytime())
                    step = state_cfg.get("pc_step", 1)
                    pc_values[channel] = clamp_pc_value(pc_values[channel] - step)
                    midi_send(ProgramChange(pc_values[channel]), channel=channel)
                    print(f"[MIDI TX] Ch{channel+1} PC{pc_values[channel]} (switch {btn_num}, dec)")
                    update_status(f"TX PC{pc_values[channel]}")
                    if mode == "toggle":
                        new_state = not btn_state.state
                        btn_state.state = new_state
                        set_button_state(btn_num, new_state)
                    elif mode == "momentary":
                        btn_state.state = True
                        set_button_state(btn_num, True)
                    else:  # "flash" (default)
                        flash_pc_button(btn_num, btn_config.get("flash_ms", PC_FLASH_DURATION_MS))
                    extra = btn_state.state if mode == "toggle" else True
                elif mode == "momentary":
                    btn_state.state = False
                    set_button_state(btn_num, False)
                    extra = False

            elif message_type in ("cc_inc", "cc_dec"):
                # Shared-value stepper (#11). Mode is always "flash" here (validator);
                # STEP flashes via _refresh_cc_step_buttons, SLOT repaints the slot color.
                if pressed:
                    send_cc_step(btn_num, btn_config, 1 if message_type == "cc_inc" else -1, message_type)
                    extra = True

            elif message_type in ("page_inc", "page_dec", "page_jump"):
                if pressed:
                    # Defer the switch; drained after the scan loop (see pending_page_target).
                    if message_type == "page_inc":
                        action, amount = "inc", btn_config.get("page_step", 1)
                    elif message_type == "page_dec":
                        action, amount = "dec", btn_config.get("page_step", 1)
                    else:
                        action, amount = "jump", btn_config.get("page", 0)
                    pending_page_target = resolve_page_target(
                        config.get("active_page", 0), len(config.get("pages", [])), action, amount)
                    print(f"[PAGE] {message_type} -> page {pending_page_target} (switch {btn_num})")
                    update_status(f"PAGE {pending_page_target + 1}")
                    extra = True

            elif message_type == "hid" and pressed:
                btn_state.advance_keytime()
                state_cfg = get_button_state_config(btn_config, btn_state.get_keytime())
                # Resolve effective HID parameters from per-state override or base config.
                # Future: when multi-action-per-press is added, replace these four fields
                # with a hid_sequence list and iterate dispatch_hid() over each item.
                hid_action = state_cfg.get("hid_action") or btn_config.get("hid_action", "send")
                hid_key = state_cfg.get("hid_key") or btn_config.get("hid_key")
                hid_modifier = state_cfg.get("hid_modifier") or btn_config.get("hid_modifier")
                hid_delay_ms = state_cfg.get("hid_delay_ms") or btn_config.get("hid_delay_ms", 50)
                dispatch_hid(hid_keyboard, hid_mouse, hid_action, hid_key, hid_modifier, hid_delay_ms)
                key_label = hid_key if hid_key else "?"
                print(f"[HID TX] {hid_action} {key_label} (switch {btn_num})")
                update_status(f"HID {hid_action}")
                mode = btn_config.get("mode", "momentary")
                if mode == "toggle" and hid_action != "delay":
                    btn_state.state = not btn_state.state
                    set_button_state(btn_num, btn_state.state)
                    extra = btn_state.state
                else:
                    if hid_action != "delay":
                        # Flash LED briefly for press/send/release — delay doesn't need feedback
                        set_button_state(btn_num, True)
                        hid_flash_timers[btn_num - 1] = time.monotonic() + PC_FLASH_DURATION_MS / 1000.0
                    extra = True

            _send_extra_messages(btn_config, extra, channel, btn_num)

    # Drain a pending page switch once, after the scan loop has finished iterating —
    # switch_page() rebuilds buttons[]/button_states[]/keytimes_states[], so doing it
    # inline above would corrupt the loop. Set by page_inc/page_dec/page_jump triggers.
    if pending_page_target is not None:
        switch_page(pending_page_target)
        pending_page_target = None
        for i in range(len(switches)):
            if switches[i].pressed:
                held_across_page[i] = True


def handle_encoder():
    """Handle rotary encoder."""
    global encoder_last_pos

    if not ENC_ENABLED:
        return

    pos = encoder.position
    if pos != encoder_last_pos:
        delta = pos - encoder_last_pos
        encoder_last_pos = pos

        # Value/slot rules live in core/encoder.py (unit-tested); turn() returns
        # the CC to send (or None in stepped mode when the slot is unchanged).
        msg = encoder_state.turn(delta)
        if msg is not None:
            midi_send(ControlChange(msg["cc"], msg["value"]), channel=ENC_CHANNEL)
            if encoder_state.steps:
                print(f"[ENCODER] Ch{ENC_CHANNEL+1} CC{msg['cc']}={msg['value']} (slot)")
                update_status(f"ENC slot {msg['value']}")
            else:
                print(f"[ENCODER] Ch{ENC_CHANNEL+1} CC{msg['cc']}={msg['value']}")
                update_status(f"ENC={msg['value']}")


def handle_expression():
    """Handle expression pedals."""
    global exp1_min, exp1_max, exp1_last
    global exp2_min, exp2_max, exp2_last

    if not HAS_EXPRESSION:
        return

    # Expression 1
    if exp1_config.get("enabled", False) and exp1 is not None:
        raw1 = exp1.value
        exp1_max = max(raw1, exp1_max)
        exp1_min = min(raw1, exp1_min)
        
        if exp1_max > exp1_min:
            # Map to 0-127, then apply config range
            normalized = (raw1 - exp1_min) / (exp1_max - exp1_min)
            if exp1_config.get("polarity", "normal") == "reverse":
                normalized = 1.0 - normalized
            out_min = exp1_config.get("min", 0)
            out_max = exp1_config.get("max", 127)
            val1 = int(out_min + normalized * (out_max - out_min))
            val1 = max(0, min(127, val1))  # Clamp to valid MIDI range
            
            # Hysteresis: only send if change exceeds threshold
            threshold = exp1_config.get("threshold", 2)
            if abs(val1 - exp1_last) >= threshold:
                exp1_last = val1
                midi_send(ControlChange(CC_EXP1, val1), channel=EXP1_CHANNEL)
                lbl = exp1_config.get("label", "EXP1")
                print(f"[{lbl}] Ch{EXP1_CHANNEL+1} CC{CC_EXP1}={val1}")
                # Update display
                if exp1_label:
                    exp1_label.text = f"{lbl}: {val1:3d}"

    # Expression 2
    if exp2_config.get("enabled", False) and exp2 is not None:
        raw2 = exp2.value
        exp2_max = max(raw2, exp2_max)
        exp2_min = min(raw2, exp2_min)
        
        if exp2_max > exp2_min:
            # Map to 0-127, then apply config range
            normalized = (raw2 - exp2_min) / (exp2_max - exp2_min)
            if exp2_config.get("polarity", "normal") == "reverse":
                normalized = 1.0 - normalized
            out_min = exp2_config.get("min", 0)
            out_max = exp2_config.get("max", 127)
            val2 = int(out_min + normalized * (out_max - out_min))
            val2 = max(0, min(127, val2))  # Clamp to valid MIDI range
            
            # Hysteresis: only send if change exceeds threshold
            threshold = exp2_config.get("threshold", 2)
            if abs(val2 - exp2_last) >= threshold:
                exp2_last = val2
                midi_send(ControlChange(CC_EXP2, val2), channel=EXP2_CHANNEL)
                lbl = exp2_config.get("label", "EXP2")
                print(f"[{lbl}] Ch{EXP2_CHANNEL+1} CC{CC_EXP2}={val2}")
                # Update display
                if exp2_label:
                    exp2_label.text = f"{lbl}: {val2:3d}"


# =============================================================================
# Startup
# =============================================================================

def _clamp_page(n):
    pages = config.get("pages", [])
    if not pages:
        return 0
    if not isinstance(n, int) or isinstance(n, bool):
        return 0
    return max(0, min(n, len(pages) - 1))


print("Initializing...")
switch_page(_clamp_page(config.get("active_page", 0)))

# Startup animation
pixels.fill((0, 255, 0))
pixels.show()
if HAS_SEG_DISPLAY:
    _seg_boot_animation()
else:
    time.sleep(0.5)
init_leds()
show_cc_step_resting_status()  # the seg animation just blanked the display (#11)

# Show CC mapping info
if HAS_ENCODER:
    if ENC_STEPS and ENC_STEPS > 1:
        print(f"Encoder: Ch{ENC_CHANNEL+1} CC{CC_ENCODER} ({ENC_STEPS} slots, outputs 0-{ENC_STEPS-1})")
    else:
        print(f"Encoder: Ch{ENC_CHANNEL+1} CC{CC_ENCODER} (range {ENC_MIN}-{ENC_MAX}, init={ENC_INITIAL})")
    print(f"Encoder Push: {enc_push_config.get('type', 'cc')} Ch{enc_push_config.get('channel', 0)+1} ({enc_push_config.get('mode', '')}){'' if enc_push_config.get('enabled', True) else ' disabled'}")
if HAS_EXPRESSION:
    print(f"Expression 1: Ch{EXP1_CHANNEL+1} CC{CC_EXP1}")
    print(f"Expression 2: Ch{EXP2_CHANNEL+1} CC{CC_EXP2}")
for i, btn in enumerate(buttons):
    btn_channel = btn.get("channel", 0)
    print(f"Button {i+1}: Ch{btn_channel+1} CC{btn.get('cc', 20+i)} ({btn.get('label', '')})")

print("\nRunning...")

# Mark this boot as having reached steady state. boot.py reads this NVM
# byte on next power-up; if still 1, the previous boot didn't complete
# and boot.py runs a compile-check to diagnose a SyntaxError brick.
import microcontroller
microcontroller.nvm[0] = 0

# RAM watch (dev_mode only): report free heap after full init, then track the
# reclaimable low-water mark over the session. Useful as the Pages feature (#15)
# grows per-config memory -- compare against pages_ram_probe.py `retained` to see
# how much page headroom remains on real hardware. Performance mode skips it
# entirely (single bool test per loop), so there's no live-playing cost.
import gc

DEV_MODE = get_dev_mode(config)
_ram_low = None
_ram_next_check = 0.0
RAM_CHECK_INTERVAL_S = 2.0
_rx_next_report = 0.0

if DEV_MODE:
    gc.collect()
    _ram_low = gc.mem_free()
    print("free after boot:", _ram_low, "bytes")

# =============================================================================
# Main Loop
# =============================================================================

while True:
    poll_console()
    handle_midi()
    handle_switches()
    flush_cc_step_updates()
    update_pc_flash_timers()
    update_led_animations()
    if HAS_ENCODER:
        handle_encoder()
    if HAS_EXPRESSION:
        handle_expression()
    if HAS_SEG_DISPLAY:
        service_seg_display()
    if DEV_MODE:
        # Throttled reclaimable-RAM sample. gc.collect() first so the reading
        # reflects true free heap (not transient uncollected garbage); only
        # every RAM_CHECK_INTERVAL_S to keep the collect off the hot path.
        _now = time.monotonic()
        if _now >= _ram_next_check:
            _ram_next_check = _now + RAM_CHECK_INTERVAL_S
            gc.collect()
            _free = gc.mem_free()
            if _free < _ram_low:
                _ram_low = _free
                print("ram low-water:", _free, "bytes")
        if _now >= _rx_next_report:
            _rx_next_report = _now + 1.0
            if _rx_count:
                print("[MIDI RX] " + str(_rx_count) + " msgs/s, avg " + str(_rx_busy_ns // _rx_count // 1000) + " us/msg")
                _rx_count = 0
                _rx_busy_ns = 0
