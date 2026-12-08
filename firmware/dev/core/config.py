"""
Configuration loading and validation for MIDI Captain firmware.

Handles JSON config file parsing with fallback defaults.
"""

try:
    import json
except ImportError:
    # CircuitPython has json built-in, but just in case
    json = None

VALID_TYPES = ("cc", "note", "pc", "pc_inc", "pc_dec", "cc_inc", "cc_dec", "hid", "page_inc", "page_dec", "page_jump")
# cc_inc/cc_dec (#11): step a shared CC value. Value math lives in core/cc_step.py.
CC_STEP_TYPES = ("cc_inc", "cc_dec")
CC_SLOTS_MIN = 2
CC_SLOTS_MAX = 16
VALID_MODES = ("toggle", "momentary", "flash", "select", "keytimes")
STATE_OVERRIDE_FIELDS = ("cc", "cc_on", "cc_off", "note", "velocity_on", "velocity_off", "program", "pc_step", "color", "label", "hid_action", "hid_key", "hid_modifier", "hid_delay_ms")

# Default and global-clamping bounds for long-press threshold (used by mode: "keytimes").
LONG_PRESS_THRESHOLD_DEFAULT_MS = 500
LONG_PRESS_THRESHOLD_MIN_MS = 50
LONG_PRESS_THRESHOLD_MAX_MS = 5000

# Valid colors for keytimes-mode cycle entries (button palette plus "off" for explicit LED-dark).
_CYCLE_ENTRY_COLORS = ("red", "green", "blue", "yellow", "cyan", "magenta", "orange", "purple", "white", "off")

# LedStyle animation step bounds (led_on / led_off / keytimes entry led). Mirrors core/led_style.py.
LED_SPEED_MS_DEFAULT = 250
LED_SPEED_MS_MIN = 50
LED_SPEED_MS_MAX = 5000


def load_config(config_path="/config.json", button_count=10):
    """Load button configuration from JSON file.

    The loaded config is normalized to the canonical pages-only shape via
    to_pages() before returning, so the rest of the firmware always sees a
    `pages` array. The on-disk file is never rewritten (CircuitPython cannot
    safely write CIRCUITPY while the USB host has it mounted); the wrap happens
    in RAM on every boot.

    Args:
        config_path: Path to config file (default: /config.json)
        button_count: Number of buttons for fallback defaults

    Returns:
        Configuration dict with a 'pages' array and optional device-wide keys
    """
    if json is None:
        return to_pages(_default_config(button_count))

    try:
        with open(config_path, "r") as f:
            cfg = json.load(f)
            return to_pages(cfg)
    except Exception:
        pass

    return to_pages(_default_config(button_count))


def _default_config(button_count):
    """Generate default configuration (legacy flat shape; wrapped by to_pages)."""
    return {
        "buttons": [
            {"label": str(i + 1), "cc": 20 + i, "color": "white"}
            for i in range(button_count)
        ]
    }


def to_pages(cfg):
    """Normalize a config dict to the canonical pages-only shape, in place.

    Legacy flat configs (top-level buttons/encoder/expression) are wrapped into a
    single page. Already-paged configs are returned unchanged, minus any stray
    legacy top-level keys (closes the ambiguous "both shapes present" case).
    Idempotent: to_pages(to_pages(x)) == to_pages(x).

    This is the only legacy-aware code on the firmware load path; everything
    downstream reads `pages`.
    """
    if not isinstance(cfg, dict):
        return cfg
    if "pages" in cfg:
        for k in ("buttons", "encoder", "expression"):
            if k in cfg:
                del cfg[k]
        if "active_page" not in cfg:
            cfg["active_page"] = 0
        return cfg
    page = {"buttons": cfg.pop("buttons", [])}
    for k in ("encoder", "expression"):
        if k in cfg:
            page[k] = cfg.pop(k)
    cfg["pages"] = [page]
    if "active_page" not in cfg:
        cfg["active_page"] = 0
    return cfg


def get_active_page(cfg):
    """Return the active page dict, clamping active_page to a valid index.

    Never raises: a missing/empty pages list yields an empty page. Clamping is
    silent except for a one-line warning, so an out-of-range index is visible in
    the serial log without crashing a live device.
    """
    pages = cfg.get("pages")
    if not isinstance(pages, list) or len(pages) == 0:
        return {"buttons": []}
    active = cfg.get("active_page", 0)
    # bool is a subclass of int in Python — reject it explicitly so active_page:true
    # doesn't silently select page 1.
    is_int = isinstance(active, int) and not isinstance(active, bool)
    if not is_int or active < 0 or active >= len(pages):
        clamped = max(0, min(len(pages) - 1, active)) if is_int else 0
        print("[CONFIG WARN] active_page " + str(active) + " out of range; using page " + str(clamped))
        active = clamped
    page = pages[active]
    # A non-dict page element (corrupt/hand-edited config) must not crash boot —
    # callers do page.get("buttons"/...). Fall back to an empty page.
    if not isinstance(page, dict):
        print("[CONFIG WARN] page " + str(active) + " is not an object; using empty page")
        return {"buttons": []}
    return page


def resolve_page_target(current, num_pages, action, amount=1):
    """Target page index for a page-switch trigger.

    action: "inc"|"dec"|"jump". inc/dec move by `amount` and WRAP (inc past the
    last page lands on 0; dec past the first lands on the last). jump treats
    `amount` as an absolute index and CLAMPS to range. Always returns a valid
    index, 0 if num_pages <= 1.

    Wrap uses Python modulo, which always returns a non-negative result for a
    positive divisor, so "dec" via `(current - amount) % num_pages` is correct
    even when current - amount is negative.
    """
    if num_pages <= 1:
        return 0
    if action == "inc":
        return (current + amount) % num_pages
    if action == "dec":
        return (current - amount) % num_pages
    # "jump": absolute target, clamp into range.
    return max(0, min(num_pages - 1, amount))


def resolve_page_control(pc, cc, value, channel, current, num_pages):
    """Target page index for an inbound CC under page_control, or None.

    None when page_control is absent/disabled, the channel is filtered out, or no
    slot matches (caller leaves the page unchanged). jump uses `value` as the
    absolute target; inc/dec fire only when value == the slot's gate `value`.
    Checked jump -> inc -> dec; first match wins.
    """
    if not pc or not pc.get("enabled", True):
        return None
    ch = pc.get("channel", None)
    if ch is not None and ch != channel:
        return None
    jump = pc.get("jump")
    if jump and jump.get("cc") == cc:
        return resolve_page_target(current, num_pages, "jump", value)
    inc = pc.get("inc")
    if inc and inc.get("cc") == cc and value == inc.get("value", 127):
        return resolve_page_target(current, num_pages, "inc", inc.get("page_step", 1))
    dec = pc.get("dec")
    if dec and dec.get("cc") == cc and value == dec.get("value", 127):
        return resolve_page_target(current, num_pages, "dec", dec.get("page_step", 1))
    return None


def _sanitize_page_control_slot(slot, is_jump):
    """Sanitize a page_control jump/inc/dec slot.

    Returns a sanitized dict, or None if the slot is missing/not a dict or its `cc`
    is malformed. `cc` is DROPPED (never clamped) on malformed input — a wrong CC
    number is wrong behavior, not degraded behavior. `value`/`page_step` (inc/dec
    only) ARE clamped: same intent, degraded range.
    """
    if not isinstance(slot, dict):
        return None
    cc = slot.get("cc")
    if not isinstance(cc, int) or isinstance(cc, bool) or cc < 0 or cc > 127:
        print("[CONFIG WARN] page_control slot has invalid cc " + str(cc) + "; dropping slot")
        return None
    out = {"cc": cc}
    if is_jump:
        return out
    value = slot.get("value", 127)
    if not isinstance(value, int) or isinstance(value, bool):
        value = 127
    out["value"] = max(0, min(127, value))
    page_step = slot.get("page_step", 1)
    if not isinstance(page_step, int) or isinstance(page_step, bool):
        page_step = 1
    out["page_step"] = max(1, page_step)
    return out


def _sanitize_page_control(pc):
    """Sanitize the device-level page_control block.

    Returns a sanitized dict, or None if absent/not a dict, or `channel` is
    malformed — a malformed channel DISABLES THE WHOLE BLOCK (fail closed):
    coercing a bad channel to None would widen matching from one channel to
    every channel, turning a scoping typo into every CC on every channel
    jumping pages.
    """
    if not isinstance(pc, dict):
        return None
    channel = pc.get("channel", None)
    if channel is not None and (not isinstance(channel, int) or isinstance(channel, bool) or channel < 0 or channel > 15):
        print("[CONFIG WARN] page_control channel " + str(channel) + " invalid; disabling page_control block")
        return None
    enabled = pc.get("enabled", True)
    if not isinstance(enabled, bool):
        enabled = True
    out = {"enabled": enabled, "channel": channel}
    jump = _sanitize_page_control_slot(pc.get("jump"), True)
    if jump is not None:
        out["jump"] = jump
    inc = _sanitize_page_control_slot(pc.get("inc"), False)
    if inc is not None:
        out["inc"] = inc
    dec = _sanitize_page_control_slot(pc.get("dec"), False)
    if dec is not None:
        out["dec"] = dec
    return out


_MIDI_BYTE_FIELDS = ("cc", "cc_on", "cc_off", "note", "velocity_on", "velocity_off", "program")

def _clamp_state_field(field, value):
    """Clamp numeric state override fields to valid MIDI ranges. Non-numeric fields pass through."""
    if field in _MIDI_BYTE_FIELDS:
        if not isinstance(value, int):
            return 0
        return max(0, min(127, value))
    if field == "pc_step":
        if not isinstance(value, int):
            return 1
        return max(1, min(127, value))
    if field == "hid_delay_ms":
        if not isinstance(value, int):
            return 50
        return max(1, min(5000, value))
    return value  # color, label, hid_action, hid_key, hid_modifier — pass through as-is


def _clamp_threshold_ms(value):
    """Clamp a long-press threshold value to schema bounds; non-int returns default."""
    if not isinstance(value, int):
        return LONG_PRESS_THRESHOLD_DEFAULT_MS
    return max(LONG_PRESS_THRESHOLD_MIN_MS, min(LONG_PRESS_THRESHOLD_MAX_MS, value))


def _clamp_midi_byte(value, default=0):
    if not isinstance(value, int):
        return default
    return max(0, min(127, value))


def _is_int(value):
    """int but not bool (bool is an int subclass: `True` would pass isinstance(int))."""
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_cc_step_fields(btn, index, out):
    """Sanitize the cc_inc/cc_dec (#11) fields onto `out`, filling defaults.

    Shared by the plain cc_inc/cc_dec path and by keytimes-mode buttons whose
    entries fire cc_inc/cc_dec — the value range, mode (STEP vs SLOT) and slot
    tables are configured ONCE on the button and shared by every press length.

    SLOT mode is chosen by a valid `cc_slots` (2-16); `cc_step` is then dropped
    so the two never coexist. Either way exactly one of cc_step / cc_slots is
    present on the validated button, which is what core/cc_step.py keys off.
    A min/max pair that leaves fewer than two values falls back to 0..127 with
    a boot warning — a single-value range can't step anywhere.
    """
    out["cc"] = _clamp_midi_byte(btn.get("cc"), default=20 + index)
    lo = _clamp_midi_byte(btn.get("cc_min"), default=0)
    hi = _clamp_midi_byte(btn.get("cc_max"), default=127)
    if hi <= lo:
        print("[CONFIG WARN] Button " + str(index + 1) + " has cc_min " + str(lo) + " >= cc_max " + str(hi) + "; using 0-127")
        lo, hi = 0, 127
    out["cc_min"] = lo
    out["cc_max"] = hi
    wrap = btn.get("cc_wrap", True)
    out["cc_wrap"] = wrap if isinstance(wrap, bool) else True
    initial = btn.get("cc_initial")
    if _is_int(initial) and lo <= initial <= hi:
        out["cc_initial"] = initial
    slots = btn.get("cc_slots")
    if _is_int(slots) and CC_SLOTS_MIN <= slots <= CC_SLOTS_MAX:
        out["cc_slots"] = slots
        colors = btn.get("cc_slot_colors")
        if isinstance(colors, list):
            # Positional: an invalid entry becomes None so later slots keep their index;
            # cc_slot_color() falls back to the button color for None.
            out["cc_slot_colors"] = [
                c.lower() if isinstance(c, str) and c.lower() in _CYCLE_ENTRY_COLORS and c.lower() != "off" else None
                for c in colors[:slots]
            ]
        names = btn.get("cc_slot_names")
        if isinstance(names, list):
            out["cc_slot_names"] = [n[:6] if isinstance(n, str) else "" for n in names[:slots]]
    else:
        step = btn.get("cc_step", 1)
        if not _is_int(step):
            step = 1
        out["cc_step"] = max(1, min(127, step))


def _uses_cc_step(entries):
    """True if any entry's down/up list has a cc_inc/cc_dec that uses the button's
    shared cc-step fields (one without its own cc)."""
    for entry in entries or []:
        for slot in ("down", "up"):
            for msg in entry.get(slot, []) or []:
                if msg.get("type") in CC_STEP_TYPES and "cc" not in msg:
                    return True
    return False


def _validate_message(msg, channel=0, index=0):
    """Validate a single Message object (keytimes entry down/up, or messages_on/off).

    Returns a sanitized dict, or None if msg is not a valid dict.
    Discriminated by 'type'. Unknown/missing type defaults to "cc".
    channel/index are the owning button's: the default channel of a cc_inc/cc_dec
    with its own cc, and the button number in warnings.
    """
    if not isinstance(msg, dict):
        return None
    mtype = msg.get("type")
    if mtype not in VALID_TYPES:
        mtype = "cc"
    out = {"type": mtype}
    if mtype in CC_STEP_TYPES:
        # Without a cc it's direction only (#11): cc/channel/range/slots come from the
        # button-level fields. With one it steps that CC by itself, using the same
        # field names as a cc_inc button so send_cc_step() takes the message as-is
        # (STEP mode only, starting at cc_min). The value is shared with any
        # cc_inc/cc_dec button on the same channel and CC.
        if _is_int(msg.get("cc")):
            src = dict(msg)
            src.pop("cc_slots", None)
            src.pop("cc_initial", None)
            _validate_cc_step_fields(src, index, out)
            ch = msg.get("channel")
            out["channel"] = ch if _is_int(ch) and 0 <= ch <= 15 else channel
        return out
    if "channel" in msg and isinstance(msg["channel"], int) and 0 <= msg["channel"] <= 15:
        out["channel"] = msg["channel"]
    if mtype == "cc":
        out["cc"] = _clamp_midi_byte(msg.get("cc"), default=0)
        out["value"] = _clamp_midi_byte(msg.get("value"), default=127)
    elif mtype == "note":
        out["note"] = _clamp_midi_byte(msg.get("note"), default=60)
        out["velocity"] = _clamp_midi_byte(msg.get("velocity"), default=127)
    elif mtype == "pc":
        out["program"] = _clamp_midi_byte(msg.get("program"), default=0)
    elif mtype in ("pc_inc", "pc_dec"):
        step = msg.get("step", 1)
        if not isinstance(step, int):
            step = 1
        out["step"] = max(1, min(127, step))
    elif mtype in ("page_inc", "page_dec"):
        page_step = msg.get("page_step", 1)
        if not isinstance(page_step, int) or isinstance(page_step, bool):
            page_step = 1
        out["page_step"] = max(1, page_step)
    elif mtype == "page_jump":
        page = msg.get("page", 0)
        if not isinstance(page, int) or isinstance(page, bool):
            page = 0
        out["page"] = max(0, page)
    elif mtype == "hid":
        action = msg.get("action", "send")
        if action not in ("send", "press", "release", "delay"):
            action = "send"
        out["action"] = action
        if "key" in msg and msg["key"] is not None:
            out["key"] = str(msg["key"])
        if msg.get("modifier") in ("ctrl", "shift", "alt", "option", "windows"):
            out["modifier"] = msg["modifier"]
        delay = msg.get("delay_ms")
        if isinstance(delay, int):
            out["delay_ms"] = max(1, min(5000, delay))
    return out


def _validate_message_list(messages, channel=0, index=0):
    """Validate an array of messages. Returns a list (possibly empty)."""
    if not isinstance(messages, list):
        return []
    validated = []
    for msg in messages:
        v = _validate_message(msg, channel, index)
        if v is not None:
            validated.append(v)
    return validated


def validate_led_style(style):
    """Validate a LedStyle (led_on / led_off / keytimes entry led).

    Returns a clean dict, or None when nothing survives or the result would
    render exactly like no style at all (no pixels, solid). Invalid pieces are
    dropped individually: a bad pixels array falls back to the state's color,
    an unknown animation to solid.
    """
    if not isinstance(style, dict):
        return None
    out = {}
    pixels = style.get("pixels")
    if isinstance(pixels, list) and len(pixels) == 3:
        names = [p.lower() for p in pixels if isinstance(p, str) and p.lower() in _CYCLE_ENTRY_COLORS]
        if len(names) == 3:
            out["pixels"] = names
    animation = style.get("animation", "solid")
    if animation in ("flash", "spin", "spin_ccw"):
        out["animation"] = animation
        speed = style.get("speed_ms", LED_SPEED_MS_DEFAULT)
        if not isinstance(speed, int) or isinstance(speed, bool):
            speed = LED_SPEED_MS_DEFAULT
        out["speed_ms"] = max(LED_SPEED_MS_MIN, min(LED_SPEED_MS_MAX, speed))
    return out or None


def _validate_keytimes_entry(entry, channel=0, index=0):
    """Validate one cycle entry inside a keytimes-mode short[] or long[] array."""
    if not isinstance(entry, dict):
        return {}
    out = {}
    if "down" in entry:
        out["down"] = _validate_message_list(entry["down"], channel, index)
    if "up" in entry:
        out["up"] = _validate_message_list(entry["up"], channel, index)
    if "color" in entry:
        color = entry["color"]
        if isinstance(color, str) and color.lower() in _CYCLE_ENTRY_COLORS:
            out["color"] = color.lower()
    if entry.get("dim") is True:
        out["dim"] = True
    if "label" in entry and isinstance(entry["label"], str):
        out["label"] = entry["label"]
    rx_value = entry.get("rx_value")
    if isinstance(rx_value, int) and not isinstance(rx_value, bool):
        out["rx_value"] = max(0, min(127, rx_value))
    led = validate_led_style(entry.get("led"))
    if led:
        out["led"] = led
    return out


def _validate_keytimes_cycle(entries, name="", index=0, channel=0):
    """Validate a list of cycle entries. Returns a list (possibly empty)."""
    if not isinstance(entries, list):
        return []
    validated = [_validate_keytimes_entry(e, channel, index) for e in entries]
    seen = set()
    for e in validated:
        rx = e.get("rx_value")
        if rx is None:
            continue
        if rx in seen:
            print(
                "[CONFIG WARN] Button " + str(index + 1) + " " + name + "[] has more than one entry with "
                "rx_value " + str(rx) + "; the first one wins."
            )
        seen.add(rx)
    return validated


def _validate_keytimes_button(btn, index, default_channel):
    """Dedicated validation path for mode: 'keytimes' buttons.

    Keytimes-mode buttons carry their message data inside per-entry down/up arrays,
    not at the top of the button — so the legacy CC/Note/PC/HID per-button fields
    do not apply here. short[] and long[] are independent cycle arrays.
    """
    label = btn.get("label", str(index + 1))
    color = btn.get("color", "white")
    off_mode = btn.get("off_mode", "dim")
    channel = btn.get("channel", default_channel)

    validated = {
        "label": label,
        "color": color,
        "mode": "keytimes",
        "off_mode": off_mode,
        "channel": channel,
        "type": "cc",  # vestigial; not used by keytimes dispatch but kept for cross-tool consistency
    }

    if "long_press_threshold_ms" in btn:
        validated["long_press_threshold_ms"] = _clamp_threshold_ms(btn.get("long_press_threshold_ms"))

    # #157: latch the long color over short (status-indicator behavior) instead of
    # the default last-press-wins. Persist only when truthy to keep configs clean.
    if btn.get("long_overlay"):
        validated["long_overlay"] = True

    short = btn.get("short")
    if short is not None:
        validated["short"] = _validate_keytimes_cycle(short, "short", index, channel)
    long_ = btn.get("long")
    if long_ is not None:
        validated["long"] = _validate_keytimes_cycle(long_, "long", index, channel)

    # Per-press listen CCs (#200): host state drives the cycle position.
    for press in ("short", "long"):
        rx_cc = btn.get(press + "_cc_receive")
        if isinstance(rx_cc, int) and not isinstance(rx_cc, bool):
            validated[press + "_cc_receive"] = max(0, min(127, rx_cc))

    # cc_inc/cc_dec entries without their own cc (#11) only pick a direction; the CC,
    # range, STEP/SLOT choice and slot tables are button-level and shared by short and long.
    if _uses_cc_step(validated.get("short")) or _uses_cc_step(validated.get("long")):
        _validate_cc_step_fields(btn, index, validated)

    return validated


def validate_button(btn, index=0, global_channel=None):
    """Validate a button config dict, filling in defaults.

    Args:
        btn: Button config dict
        index: Button index (for default CC calculation)
        global_channel: Global MIDI channel (0-15), used if button doesn't specify channel

    Returns:
        Validated button config with all required fields

    Button Types:
        - "cc": Control Change (default)
        - "note": MIDI Note On/Off
        - "pc": Program Change fixed
        - "pc_inc": Program Change increment
        - "pc_dec": Program Change decrement
        - "cc_inc": step a shared CC value up (see core/cc_step.py, #11)
        - "cc_dec": step a shared CC value down
        - "hid": USB HID keyboard/mouse event
    """
    if global_channel is not None:
        default_channel = global_channel
    else:
        default_channel = 0

    # Keytimes: default to 1 (no cycling), clamp to 1-99
    keytimes = btn.get("keytimes", 1)
    if not isinstance(keytimes, int):
        keytimes = 1
    keytimes = max(1, min(99, keytimes))

    # Determine message type, fall back to cc if invalid.
    # For mode "keytimes" this field is ignored — message types live inside each cycle entry's
    # down/up Message objects. Keep parsing for legacy modes where button-level type still applies.
    msg_type = btn.get("type", "cc")
    if msg_type not in VALID_TYPES:
        msg_type = "cc"

    # PC types and cc_inc/cc_dec default to "flash" (brief LED pulse); CC/Note default to "toggle"
    default_mode = "flash" if msg_type in ("pc", "pc_inc", "pc_dec", "cc_inc", "cc_dec") else "toggle"
    raw_mode = btn.get("mode", default_mode)

    # mode: "keytimes" — short-circuit to a dedicated validation path. Other modes follow legacy.
    if raw_mode == "keytimes":
        return _validate_keytimes_button(btn, index, default_channel)

    # cc_inc/cc_dec (#11) have one LED behavior per mode family: STEP flashes on
    # press, SLOT stays lit at the slot color. toggle/momentary/select don't apply.
    if msg_type in CC_STEP_TYPES:
        raw_mode = "flash"

    # "select" (radio-group) is valid only on pc and cc, and only with keytimes==1.
    # Other invalid modes (and select on disallowed types) coerce back to default.
    if raw_mode == "select":
        if msg_type not in ("pc", "cc") or keytimes != 1:
            raw_mode = default_mode
        else:
            # Validate select_group: must be a non-empty string after trimming.
            raw_group = btn.get("select_group")
            if isinstance(raw_group, str):
                raw_group = raw_group.strip()
            else:
                raw_group = ""
            if not raw_group:
                raw_mode = default_mode
    elif raw_mode not in ("toggle", "momentary", "flash"):
        raw_mode = default_mode

    validated = {
        "label": btn.get("label", str(index + 1)),
        "color": btn.get("color", "white"),
        "mode": raw_mode,
        "off_mode": btn.get("off_mode", "dim"),
        "channel": btn.get("channel", default_channel),
        "type": msg_type,
        "keytimes": keytimes,
    }

    # off_color (optional): a distinct full-brightness color for the off state,
    # overriding off_mode. Absent = the off_mode dim/extinguish behavior, so an
    # unrecognized value is dropped rather than defaulted (get_color would
    # render it white, which reads as "on"). "off" is excluded — off_mode
    # already covers an extinguished LED.
    raw_off_color = btn.get("off_color")
    if (isinstance(raw_off_color, str) and raw_off_color.lower() in _CYCLE_ENTRY_COLORS
            and raw_off_color.lower() != "off"):
        validated["off_color"] = raw_off_color.lower()

    # Select-mode fields, only persisted when mode is "select".
    if raw_mode == "select":
        validated["select_group"] = btn.get("select_group", "").strip()
        raw_repress = btn.get("select_repress", "resend")
        if raw_repress not in ("resend", "nothing", "deselect"):
            raw_repress = "resend"
        validated["select_repress"] = raw_repress

    # Type-specific fields
    if msg_type == "cc":
        validated["cc"] = btn.get("cc", 20 + index)
        validated["cc_on"] = btn.get("cc_on", 127)
        validated["cc_off"] = btn.get("cc_off", 0)
        # cc_on is matched before cc_off on RX (ButtonState.on_midi_receive),
        # so equal values leave the off-branch dead: the button could never be
        # driven off by that value. Accept the config (both are valid MIDI
        # bytes) but surface it at boot (#163).
        if validated["cc_on"] == validated["cc_off"]:
            print(
                "[CONFIG WARN] Button " + str(index + 1) + " has cc_on == cc_off (" + str(validated["cc_on"]) + "); "
                "incoming MIDI can never turn this button off — cc_on wins the match."
            )
        # cc_receive: listen on a different CC than the one sent, for hosts that
        # split "command in" from "state out". Persisted only when it actually
        # differs — same-CC is the default behavior and needs no field. Setting
        # it hands the LED to the host (see handle_switches in code.py).
        raw_rx_cc = btn.get("cc_receive")
        if isinstance(raw_rx_cc, int) and not isinstance(raw_rx_cc, bool):
            raw_rx_cc = max(0, min(127, raw_rx_cc))
            if raw_rx_cc != validated["cc"]:
                validated["cc_receive"] = raw_rx_cc
    elif msg_type == "note":
        validated["note"] = btn.get("note", 60)
        validated["velocity_on"] = btn.get("velocity_on", 127)
        validated["velocity_off"] = btn.get("velocity_off", 0)
    elif msg_type == "pc":
        validated["program"] = btn.get("program", 0)
    elif msg_type in ("pc_inc", "pc_dec"):
        validated["pc_step"] = btn.get("pc_step", 1)
    elif msg_type in CC_STEP_TYPES:
        _validate_cc_step_fields(btn, index, validated)
    elif msg_type in ("page_inc", "page_dec"):
        page_step = btn.get("page_step", 1)
        if not isinstance(page_step, int) or isinstance(page_step, bool):
            page_step = 1
        validated["page_step"] = max(1, page_step)
    elif msg_type == "page_jump":
        page = btn.get("page", 0)
        if not isinstance(page, int) or isinstance(page, bool):
            page = 0
        validated["page"] = max(0, page)

    # flash_ms stored for all PC types and cc_inc/cc_dec (used by firmware only when
    # flashing); clamp to schema range 50-5000
    if msg_type in ("pc", "pc_inc", "pc_dec", "cc_inc", "cc_dec"):
        flash_ms = btn.get("flash_ms")
        if isinstance(flash_ms, int):
            validated["flash_ms"] = max(50, min(5000, flash_ms))

    # HID-specific fields
    if msg_type == "hid":
        validated["hid_action"] = btn.get("hid_action", "send")
        if validated["hid_action"] not in ("send", "press", "release", "delay"):
            validated["hid_action"] = "send"
        hid_key = btn.get("hid_key")
        if hid_key is not None:
            validated["hid_key"] = str(hid_key)
        hid_modifier = btn.get("hid_modifier")
        if hid_modifier in ("ctrl", "shift", "alt", "option", "windows"):
            validated["hid_modifier"] = hid_modifier
        hid_delay_ms = btn.get("hid_delay_ms")
        if isinstance(hid_delay_ms, int):
            validated["hid_delay_ms"] = max(1, min(5000, hid_delay_ms))

    # Per-LED colors / animation for the on and off states. A SLOT-mode
    # cc_inc/cc_dec button's slot table owns its LED, so the styles don't apply.
    if not validated.get("cc_slots"):
        for key in ("led_on", "led_off"):
            led = validate_led_style(btn.get(key))
            if led:
                validated[key] = led

    # Extra messages sent alongside the button's own on/off message. Same Message
    # shape as keytimes entries, except a cc_inc/cc_dec needs its own cc: these
    # buttons have no shared cc-step fields for a direction-only one to use.
    for key in ("messages_on", "messages_off"):
        msgs = [m for m in _validate_message_list(btn.get(key), validated["channel"], index)
                if m["type"] not in CC_STEP_TYPES or "cc" in m]
        if msgs:
            validated[key] = msgs

    # For keytimes > 1, validate and pass through states array
    if keytimes > 1:
        states = btn.get("states", [])
        if isinstance(states, list):
            validated_states = []
            for state in states:
                if isinstance(state, dict):
                    validated_state = {}
                    for field in STATE_OVERRIDE_FIELDS:
                        if field in state:
                            validated_state[field] = _clamp_state_field(field, state[field])
                    validated_states.append(validated_state)
            if validated_states:
                validated["states"] = validated_states

    # Deprecation warning: keytimes/states on non-keytimes-mode buttons are functional in v2.0
    # but will be removed in v3.0. Tell the user to migrate to mode: "keytimes".
    # The check happens here (after parsing) so any legacy config that actually uses these
    # fields produces a single warning per button at boot.
    if keytimes > 1 or btn.get("states"):
        _btn_label = validated.get("label", "")
        # CircuitPython 7.x doesn't support !r in f-strings — wrap values in explicit quotes.
        print(
            "[CONFIG WARN] Button " + str(index + 1) + " '" + str(_btn_label) + "' uses keytimes/states on mode='" + str(raw_mode) + "'; "
            "these fields are DEPRECATED and will be removed in v3.0. "
            "Migrate to mode='keytimes' with short[]/long[] arrays. See "
            "docs/plans/2026-05-13-issue-48-press-timings.md."
        )

    return validated


def validate_encoder_push(push, index, channel):
    """Validate an STD10 encoder push: it's a button without an LED, so it goes
    through validate_button (every type, mode, messages_on/off, keytimes, select).

    Only the legacy push defaults differ from a footswitch: CC 14, label "PUSH"
    (max 8 chars, buttons have 6), and a CC push with no mode is momentary.
    `index` is its logical button index (one past the footswitches), which is
    also where code.py puts it in the page's button list.
    """
    src = dict(push) if isinstance(push, dict) else {}
    src.setdefault("cc", 14)
    src.setdefault("label", "PUSH")
    is_cc = src.get("type", "cc") == "cc"
    if "mode" not in src and is_cc:
        src["mode"] = "momentary"
    out = validate_button(src, index, channel)
    # The pre-button push treated every mode but "toggle" as momentary. Keep that for
    # a CC push whose mode a footswitch would reject (falls back to toggle) or "flash".
    if is_cc and out["mode"] in ("toggle", "flash") and src.get("mode") != "toggle":
        out["mode"] = "momentary"
    out["enabled"] = src.get("enabled", True) is not False
    out["label"] = str(src["label"])[:8]
    return out


def validate_config(cfg, button_count=10):
    """Validate entire config, filling in defaults.

    Validates every page's buttons array and returns the canonical pages-only
    shape. global_channel and long_press_threshold_ms are device-wide (top-level).

    Args:
        cfg: Raw config dict (legacy or paged; normalized via to_pages)
        button_count: Expected number of buttons per page

    Returns:
        Validated config with a 'pages' array and device-wide defaults
    """
    cfg = to_pages(cfg)

    # Get global channel (0-15 = MIDI Ch 1-16), default to 0
    global_channel = cfg.get("global_channel", 0)
    # Clamp to valid range
    if not isinstance(global_channel, int) or global_channel < 0 or global_channel > 15:
        global_channel = 0

    # Validate each page's buttons.
    validated_pages = []
    for page in cfg.get("pages", []):
        if not isinstance(page, dict):
            page = {}
        # Per-page global_channel override (button -> page -> device).
        page_channel = page.get("global_channel", global_channel)
        if not isinstance(page_channel, int) or page_channel < 0 or page_channel > 15:
            page_channel = global_channel
        buttons = list(page.get("buttons", []))
        # Extend buttons array if needed
        while len(buttons) < button_count:
            buttons.append({})
        validated_buttons = [
            validate_button(btn, i, page_channel) for i, btn in enumerate(buttons[:button_count])
        ]
        new_page = {}
        for k, v in page.items():
            new_page[k] = v
        new_page["buttons"] = validated_buttons
        enc = page.get("encoder")
        if isinstance(enc, dict) and "push" in enc:
            enc = dict(enc)
            enc["push"] = validate_encoder_push(enc.get("push"), button_count, page_channel)
            new_page["encoder"] = enc
        validated_pages.append(new_page)

    # Top-level long-press threshold (used by keytimes-mode buttons; per-button override allowed).
    raw_threshold = cfg.get("long_press_threshold_ms", LONG_PRESS_THRESHOLD_DEFAULT_MS)
    long_press_threshold_ms = _clamp_threshold_ms(raw_threshold)

    result = {}
    for k, v in cfg.items():
        result[k] = v
    result["pages"] = validated_pages
    result["global_channel"] = global_channel
    result["long_press_threshold_ms"] = long_press_threshold_ms

    if "page_control" in result:
        sanitized_pc = _sanitize_page_control(result.get("page_control"))
        if sanitized_pc is None:
            del result["page_control"]
        else:
            result["page_control"] = sanitized_pc

    return result


def get_long_press_threshold_ms(cfg, btn_config):
    """Resolve the effective long-press threshold for a keytimes-mode button.

    Resolution order: per-button override > top-level config > default (500ms).
    Returns an integer in [LONG_PRESS_THRESHOLD_MIN_MS, LONG_PRESS_THRESHOLD_MAX_MS].
    """
    if "long_press_threshold_ms" in btn_config:
        return _clamp_threshold_ms(btn_config.get("long_press_threshold_ms"))
    if "long_press_threshold_ms" in cfg:
        return _clamp_threshold_ms(cfg.get("long_press_threshold_ms"))
    return LONG_PRESS_THRESHOLD_DEFAULT_MS


def get_button_state_config(btn_config, keytime_index):
    """Get button config merged with per-state overrides for a given keytime position.

    Args:
        btn_config: Validated button config dict
        keytime_index: Current keytime position (1-indexed)

    Returns:
        Dict with base values overridden by per-state values where present.
        Overridable fields: cc, cc_on, cc_off, note, velocity_on, velocity_off, program, pc_step, color, label.
    """
    # Start with base config
    result = {}
    for field in STATE_OVERRIDE_FIELDS:
        if field in btn_config:
            result[field] = btn_config[field]

    # Apply per-state overrides if keytime_index is in range
    states = btn_config.get("states", [])
    if states and 0 < keytime_index <= len(states):
        state = states[keytime_index - 1]
        for field in STATE_OVERRIDE_FIELDS:
            if field in state:
                result[field] = state[field]

    return result


def get_encoder_config(cfg):
    """Extract encoder configuration with defaults.
    
    Args:
        cfg: Full config dict
        
    Returns:
        Encoder config dict
    """
    enc = get_active_page(cfg).get("encoder", {})
    push = enc.get("push", {})
    global_channel = cfg.get("global_channel", 0)
    
    return {
        "enabled": enc.get("enabled", True),
        "cc": enc.get("cc", 11),
        "label": enc.get("label", "ENC"),
        "min": enc.get("min", 0),
        "max": enc.get("max", 127),
        "initial": enc.get("initial", 64),
        "steps": enc.get("steps", None),
        "channel": enc.get("channel", global_channel),
        "push": {
            "enabled": push.get("enabled", True),
            "cc": push.get("cc", 14),
            "label": push.get("label", "PUSH"),
            "mode": push.get("mode", "momentary"),
            "channel": push.get("channel", global_channel),
            "cc_on": push.get("cc_on", 127),
            "cc_off": push.get("cc_off", 0),
        },
    }


def get_expression_config(cfg):
    """Extract expression pedal configuration with defaults.

    Args:
        cfg: Full config dict

    Returns:
        Expression config dict with exp1 and exp2
    """
    exp = get_active_page(cfg).get("expression", {})
    exp1 = exp.get("exp1", {})
    exp2 = exp.get("exp2", {})
    global_channel = cfg.get("global_channel", 0)

    return {
        "exp1": {
            "enabled": exp1.get("enabled", True),
            "cc": exp1.get("cc", 12),
            "label": exp1.get("label", "EXP1"),
            "min": exp1.get("min", 0),
            "max": exp1.get("max", 127),
            "polarity": exp1.get("polarity", "normal"),
            "threshold": exp1.get("threshold", 2),
            "channel": exp1.get("channel", global_channel),
        },
        "exp2": {
            "enabled": exp2.get("enabled", True),
            "cc": exp2.get("cc", 13),
            "label": exp2.get("label", "EXP2"),
            "min": exp2.get("min", 0),
            "max": exp2.get("max", 127),
            "polarity": exp2.get("polarity", "normal"),
            "threshold": exp2.get("threshold", 2),
            "channel": exp2.get("channel", global_channel),
        },
    }


def get_display_config(cfg):
    """Extract display configuration with defaults.

    Args:
        cfg: Full config dict

    Returns:
        Display config dict with text sizes and label_off_mode
    """
    display = cfg.get("display", {})

    # Validate size names
    valid_sizes = ["small", "medium", "large"]
    button_size = display.get("button_text_size", "medium")
    status_size = display.get("status_text_size", "medium")
    expression_size = display.get("expression_text_size", "medium")

    # Fallback to defaults if invalid
    if button_size not in valid_sizes:
        button_size = "medium"
    if status_size not in valid_sizes:
        status_size = "medium"
    if expression_size not in valid_sizes:
        expression_size = "medium"

    label_off_mode = display.get("label_off_mode", "dim")

    return {
        "button_text_size": button_size,
        "status_text_size": status_size,
        "expression_text_size": expression_size,
        "label_off_mode": label_off_mode if label_off_mode in ("none", "invert") else "dim",
    }


def get_midi_thru_usb_to_din(cfg):
    """USB input -> 5-pin DIN output (cross-thru). Default True."""
    return bool(cfg.get("midi_thru_usb_to_din", True))


def get_midi_thru_din_to_usb(cfg):
    """5-pin DIN input -> USB output (cross-thru). Default True."""
    return bool(cfg.get("midi_thru_din_to_usb", True))


def get_midi_thru_din_to_din(cfg):
    """5-pin DIN input -> 5-pin DIN output (classic MIDI THRU pass-through
    for daisy-chaining controllers downstream). Default True (matches OEM)."""
    return bool(cfg.get("midi_thru_din_to_din", True))


def get_midi_thru_usb_to_usb(cfg):
    """USB input -> USB output (loopback to host). Default False — echoing
    back to the host can cause duplicate notes or feedback when the DAW also
    has MIDI echo enabled. Opt-in for niche routing setups."""
    return bool(cfg.get("midi_thru_usb_to_usb", False))


def get_midi_local_to_usb(cfg):
    """This pedal's own messages -> USB output. Default True."""
    return bool(cfg.get("midi_local_to_usb", True))


def get_midi_local_to_din(cfg):
    """This pedal's own messages -> 5-pin DIN output. Default True.

    Turn off on the device that closes a MIDI ring (its DIN out feeds a chain
    that loops back to its own DIN in): otherwise its own messages travel the
    ring and are forwarded to the host a second time by DIN->USB thru."""
    return bool(cfg.get("midi_local_to_din", True))


def get_midi_usb_to_local(cfg):
    """USB input -> this pedal (button matching, select-group tracking).
    Default True; False makes the USB input forward-only."""
    return bool(cfg.get("midi_usb_to_local", True))


def get_midi_din_to_local(cfg):
    """5-pin DIN input -> this pedal (button matching, select-group tracking).
    Default True; False makes the DIN input forward-only, which stops the
    ring-closing device acting twice on a message the host sent it directly."""
    return bool(cfg.get("midi_din_to_local", True))


def get_dev_mode(cfg):
    """Extract development mode setting from config.

    In development mode the USB drive mounts on every boot without needing
    to hold Switch 1.  In performance mode (the default) the drive is hidden
    unless Switch 1 is held during boot.

    Args:
        cfg: Full config dict

    Returns:
        True if development mode is enabled, False otherwise
    """
    return bool(cfg.get("dev_mode", False))


def validate_usb_drive_name(name):
    """Validate USB drive name for FAT32 compatibility.
    
    FAT32 volume labels have strict requirements:
    - Maximum 11 characters
    - Uppercase alphanumeric + underscore only
    - No spaces or special characters
    
    Args:
        name: Proposed drive name string
        
    Returns:
        Valid drive name (sanitized) or "MIDICAPTAIN" if invalid
    """
    if not name or not isinstance(name, str):
        return "MIDICAPTAIN"
    
    # Convert to uppercase and strip whitespace
    name = name.upper().strip()
    
    # Filter to valid characters (alphanumeric + underscore).
    # Avoid str.isalnum() — not available in CircuitPython 7.x.
    # name is already uppercased, so only A-Z, 0-9, and _ are valid.
    name = "".join(c for c in name if ('A' <= c <= 'Z') or ('0' <= c <= '9') or c == '_')
    
    # Truncate to 11 characters
    if len(name) > 11:
        name = name[:11]
    
    # Must have at least 1 character
    if len(name) == 0:
        return "MIDICAPTAIN"
    
    return name


def get_usb_drive_name(cfg):
    """Extract and validate USB drive name from config.
    
    Args:
        cfg: Full config dict
        
    Returns:
        Validated USB drive name string
    """
    name = cfg.get("usb_drive_name", "MIDICAPTAIN")
    return validate_usb_drive_name(name)
