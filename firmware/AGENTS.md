# Firmware Agent Instructions

## CircuitPython Practices

Target **CircuitPython 7.x** (7.3.1 verified on devices). Board identifies as `raspberry_pi_pico` (RP2040 MCU).

- USB CDC disconnects on reset — use auto-reconnect serial workflows
- `boot.py` uses GP1 as a mode pin (GP11 on DUO2/ONE1); readable at boot, usable as switch afterward
- Autoreload typically disabled for performance; enable temporarily for rapid iteration
- For mpy-cross, use Adafruit's CircuitPython builds, NOT MicroPython pip packages

### Version Compatibility

| Feature | CP 7.x | CP 8.x+ |
|---------|--------|---------|
| Disable autoreload | `supervisor.disable_autoreload()` | `supervisor.runtime.autoreload = False` |

**TODO**: When upgrading to CP 8.x+, update `boot.py` to use `supervisor.runtime.autoreload = False`.

### Bundle libs are `.mpy` v5 (CP 7-compatible)

`firmware/dev/lib/` ships `.mpy` files in format v5, loadable by CP 7.x. To verify before adding a new lib: `xxd <file>.mpy | head -1` — the second byte is the format version (`05` = v5 = CP 7.x; `06` = v6 = CP 8.x+, will fail on CP 7).

### Never mix `.py` source over the bundled `.mpy` libs

`firmware/dev/lib/` ships pre-compiled `.mpy` v5 libraries; the deploy scripts copy them straight to the device. Don't drop `.py` source for the same module alongside (e.g. via `circup install --py`). With both forms in `/lib`, CP's resolution is version-dependent and the `.py` source often pulls in modules the runtime doesn't have (e.g. `busdisplay` is CP 9-only) — this bricked a real CP 7.3.1 NANO4. When refreshing the bundle (maintainer task), pull `.mpy` only.

### `lib/` is the single source of truth for on-device libraries

End-users must NOT need Python, pip, or `circup` to deploy this firmware. `firmware/dev/lib/` ships pre-compiled `.mpy` v5 libraries directly in the release zip; `tools/deploy.{sh,ps1,bat}` only copy files — they do not fetch.

Dead-code lesson (issue #140, PR #145): the deploy scripts carried a `circup` install path for ~3 months *after* the libs were bundled (`250e8b6` Feb 2026 → removed in `087a150` May 2026). It silently required Python on every Windows user's machine until one without Python reported it. Before adding any "fetch X at deploy time" step in the future, first ask whether the artifact can be bundled in `ci.yml`'s `zip -j` step instead.

The Tauri GUI installer (`config-editor/src-tauri/src/installer.rs`) already takes the bundled-libs path. Keep `deploy.{sh,ps1}` aligned with it.

### Automating CircuitPython REPL via serial

Used by the GUI installer's pre-flight halt + post-install soft-reboot, and by `restart_device`:

- **Ctrl-C halts `code.py`** and prints "Press any key to enter the REPL". CP _consumes_ the next inbound byte as that keypress. Always send a sacrificial CRLF after Ctrl-C before real commands — otherwise the first byte of your command gets eaten.
- **REPL is line-mode**: only executes a buffered line on CRLF (`\r\n`). Always end commands with `\r\n`.
- **Multi-line `try`/`except` doesn't paste cleanly** — use single-line semicolon-joined statements.
- **Soft reboot = Ctrl-D** after Ctrl-C. Re-runs `code.py` (not `boot.py`, which runs only on a hard reset), also re-enables autoreload.
- **REPL after Ctrl-C is a clean-slate namespace** — NOT `code.py`'s globals. Functions like `switch_page` are not directly accessible. To test code.py functions from REPL: `exec(open("code.py").read())` — re-runs all init in REPL's `__main__`, then all code.py names are in scope. Hardware reinit is safe (USB HID/MIDI wrapped in try/except). Verified CP 7.3.1 on RP2040.

### CP 7.x Syntax Restrictions (CRITICAL)

These pass `py_compile` and `pytest` on desktop Python but **crash on device boot** with `SyntaxError`:

| Banned Construct | Example | Use Instead |
|------------------|---------|-------------|
| Dict unpacking in literals | `{**cfg, "key": val}` | Manual loop: `for k,v in d.items(): r[k] = v` |
| Walrus operator | `if (n := len(x)) > 0:` | Separate assignment |
| `match`/`case` | `match x: case 1:` | `if`/`elif` |
| f-string conversion specifiers | `f"{x!r}"`, `f"{x!s}"`, `f"{x!a}"` | Plain string concat with explicit `str(x)` or pre-quoted text |
| Adjacent f-string concat across lines | `print(\n  f"a={a} "\n  f"b={b}"\n)` | One f-string, or `+` between them |

**CI enforces this** via two steps in `ci.yml`:
- "CircuitPython 7.x compatibility guard" greps for the banned constructs above.
- "CircuitPython parse check (all .py files)" runs every `firmware/dev/*.py` through `mpy-cross` to catch anything the grep guard misses (including `code.py` and `boot.py`, which ship as `.py` and otherwise never see the CP parser in CI).

**On-device recovery**: if a `SyntaxError` still ships (e.g. a user edits `code.py` directly via USB drive), `boot.py` compile-checks `code.py` and, on failure, leaves USB drive enabled and blinks **red SOS** (`... --- ...`) on NeoPixel 0 forever. Source error prints to serial. User edits the file via the mounted drive and power-cycles. This does not run if `boot.py` itself has the syntax error — that case requires a reflash.

The compile-check only runs when the previous boot didn't complete (gated by a one-byte `microcontroller.nvm[0]` crash flag: `boot.py` sets it to `1` on entry, `code.py` clears it to `0` just before the main loop). Healthy boots skip the compile entirely. Any reboot path that didn't reach `code.py`'s main loop — `SyntaxError`, runtime exception during init, hardware fault — triggers diagnosis on the next boot.

### Missing `str` Methods in CP 7.x

These work on desktop Python and pass all tests, but raise `AttributeError` at runtime on device:

| Missing method | Use Instead |
|----------------|-------------|
| `str.isalnum()` | `('A' <= c <= 'Z') or ('0' <= c <= '9')` (after `.upper()`) |
| `str.isalpha()` | `'A' <= c <= 'Z'` (after `.upper()`) |
| `str.isdigit()` | `'0' <= c <= '9'` |
| `bytes.hex()` | `" ".join("%02x" % b for b in data)` |

Especially dangerous in `boot.py` where `except Exception: pass` swallows the error silently.

### Barrel Imports

Keep `__init__.py` files minimal (no re-exports). If `__init__.py` imports a submodule, CircuitPython parses it eagerly — a single syntax error in any submodule prevents the whole package from importing.

---

## Hardware Reference

Hardware pin mappings are also documented in [docs/hardware-reference.md](../docs/hardware-reference.md).
For reverse engineering history, see [docs/midicaptain_reverse_engineering_handoff.md](../docs/midicaptain_reverse_engineering_handoff.md).

### STD10 (10-switch)
- 30 NeoPixels (10 switches × 3 LEDs) on GP7
- 11 switch inputs (10 footswitches + encoder push)
- Rotary encoder on GP2/GP3
- Expression pedal inputs on A1/A2
- ST7789 240×240 display

### Mini6 (6-switch)
- 18 NeoPixels (6 switches × 3 LEDs) on GP7
- 6 switch inputs including unusual pins (`board.LED`, `board.VBUS_SENSE`)
- ST7789 240×240 display (same params as STD10)
- No encoder or expression inputs

### NANO4 (4-switch)
- 12 NeoPixels (4 switches × 3 LEDs) on GP7
- 4 switch inputs: GP1, `board.LED` (GP25), GP9, GP10
- 2×2 grid layout: TL, TR, BL, BR
- ST7789 240×240 display
- No encoder or expression inputs

### DUO2 (2-switch)
- 6 NeoPixels (2 switches × 3 LEDs) on GP7
- 2 switch inputs: GP11 (KEY0, bottom), GP9 (KEY1, top)
- 4 DIP switches on GP0–GP3 for mode/page selection
- **No ST7789 display.** Instead a 3-digit 7-segment LCD driven via UART (GP4 TX, GP5 RX, 9600 baud) using a proprietary frame protocol: `[0xA5, seg1, seg2, seg3, 0x5A]` sent 3× with 40ms inter-frame delay. The main loop sends the copies (`service_seg_display()`, like the OEM's `DP_SEND1..3` states): sleeping between them froze the pedal ~130 ms on every status update, switches unread. See `firmware/dev/devices/duo2.py` for the encoding.
- The LCD stays blank while the pedal sits idle, even when it's powered and running normally. It only shows a value after a press or other activity. A dark DUO (blank LCD, and LEDs off with `off_mode: off`) is not evidence that it's off or hung.
- No encoder or expression inputs

### ONE1 (1-switch)
- 3 NeoPixels (1 switch × 3 LEDs) on GP7
- 1 switch input: GP11 (KEY0)
- 2 DIP switches on GP2–GP3 for mode/page selection
- Same UART segmented LCD as DUO2 (GP4/GP5, 9600 baud, identical 5-byte frame protocol), and likewise blank while idle
- No encoder or expression inputs

### 5-pin DIN MIDI

- **TX pin**: `board.GP16`, **RX pin**: `board.GP17`, **baud**: `31250`, **timeout**: `0` (non-blocking — `adafruit_midi.receive()` calls `uart.read(64)`, which with the OEM `0.003` blocked 3 ms on every idle poll; `adafruit_midi` buffers partial messages itself)
- Use `receiver_buffer_size=512` (the OEM value): at 31,250 baud a 64-byte buffer fills in ~20 ms of continuous traffic, shorter than one button repaint, and DIN can't make the sender wait, so the overflow is lost (ADR 0001). Wrap init in `try/except` — if UART unavailable, firmware must still boot (`midi_serial = None`)
- **Channel API gotcha**: `midi.send(ControlChange(cc, val, channel=X))` does **NOT** work — the library ignores `msg.channel`. Channel must be passed to `send()`: `midi.send(ControlChange(cc, val), channel=X)`. This caused issue #95 where all output was stuck on channel 1.
- **`in_channel`**: both USB and serial MIDI objects should use `in_channel=None` (receive all channels)
- Both `handle_midi()` reads USB and DIN ports; USB→DIN and DIN→USB forwarding happens there
- **RX throughput is a hard budget.** `handle_midi()` drains up to `MIDI_RX_BATCH` (32) messages per port per main-loop pass — one-per-pass made each message pay for a full switch scan + display pass (~10 ms on a Mini6), and Visibox in omni mode (every LED change on all 16 channels, full-state resend every ~300 ms) built a multi-second backlog that replayed stale LED states. Three more rules keep per-message cost at ~3 ms (adafruit_midi parsing alone is ~1.2 ms on the RP2040): the DIN UART is non-blocking (`timeout=0`, see above), per-message `[MIDI RX ...]` prints are gated behind `MIDI_RX_LOG = False` (each print costs ~4 ms over USB CDC), and note RX skips the repaint when the button is already in the requested state (`find_note_rx_target` in `core/midi_rx.py`). Host on/off feedback for a switch (CC or note) doesn't touch the status line either: the LED and screen tile already show it, and with the line redrawn too, each such message cost ~50 ms on a v1.17.0 STD10, so a 10-switch preset recall left the switches unread for half a second. Measured on the bench for #250: a status-line redraw costs ~30 ms on an STD10, the switch's LED and tile ~12 ms. In `dev_mode`, the main loop prints `[MIDI RX] N msgs/s, avg X us/msg` once a second — use it to check headroom against a chatty host.
- `_process_midi_msg` is source-agnostic; CC RX button matching lives in `core/midi_rx.py` (`find_cc_rx_action`, unit-tested in `tests/test_midi_rx.py`) — side effects stay in `code.py`. NoteOn/Off and PC are also handled.
- **CC RX matching rules** (#155/#163): select-mode buttons activate only on an exact `cc_on` match; several select buttons may share one CC number and differ by `cc_on` (Helix snapshots). Once a select button claims a CC, non-select buttons on that CC are shielded from RX. Non-select buttons match `cc_on`/`cc_off` exactly, with a `>63` fallback for other values — so with a custom `cc_on=10`, an incoming 80 still turns the button ON via the fallback (deliberate: generic hosts sending 0/127 keep working), and `cc_off > 63` turns OFF on exact match where pre-#155 firmware turned ON. `cc_on == cc_off` leaves the off-branch dead (`cc_on` wins; boot-time `[CONFIG WARN]`).
- **Message-type registration gotcha**: `adafruit_midi` only parses message types whose module has been imported — each module self-registers on import. Any other type comes back from `receive()` as a `MIDIUnknownEvent` with its data bytes dropped, and re-sending it fails, so the thru matrix silently drops it. SysEx (and later pitch bend, aftertouch, clock and MTC, #258) went missing from thru this way. `code.py` now imports every type shipped in `lib/adafruit_midi/` (registration side-effect only; not dispatched locally), and `tests/test_midi_type_registration.py` fails if a shipped type isn't imported. The `lib/` `.mpy` shipping the type is necessary but not sufficient — the import is what registers it.
- SysEx longer than `in_buf_size` (DIN: 64) is truncated/dropped on receive.

### Device Auto-Detection

Two-tier detection (config first, then hardware probe):
1. **Config-based**: reads `"device"` field from `/config.json`
2. **Hardware probe fallback**: checks STD10-exclusive switch pins (GP0/GP18/GP19/GP20) — if 3+ read HIGH with pull-ups, it's STD10; otherwise Mini6. Cannot distinguish Mini6, NANO4, DUO2, or ONE1 by probe alone.

Always include `"device"` in `config.json` for NANO4, DUO2, and ONE1.

### Adding a New Device Variant — Checklist

When adding a new device, update ALL of these (copy-paste between variants is the #1 source of bugs):

1. `firmware/dev/devices/{device}.py` — pin definitions, LED count, `switch_to_led()`, and `LED_RING` if each switch's three LEDs are chained counter-clockwise (the DUO2/ONE1 family; the STD10/Mini6/NANO4 family uses the clockwise default in `code.py`)
2. `firmware/dev/config-{device}.json` — template config
3. `firmware/dev/code.py` — device detection allow-list + module import block
4. `firmware/dev/boot.py` — boot switch pin if different from GP1
5. `config-editor/src-tauri/src/config.rs` — `DeviceType` enum + button count match + validation
6. `config-editor/src-tauri/src/device.rs` — `is_midi_captain_config` (goes through `DeviceType::from_name`, so step 5 covers it; add a test)
7. `config-editor/src/lib/types.ts` — `DeviceType` union
8. `config-editor/src/lib/formStore.ts` — all 4 device maps
9. `config-editor/src/lib/validation.ts` — device-specific constraints
10. `config-editor/src/lib/components/DeviceSection.svelte` — dropdown option + help text
11. `config-editor/src/lib/components/ButtonsSection.svelte` — `DEVICE_BUTTON_NAMES`
12. `tools/deploy.sh` — `VALID_DEVICES`, config scan loop, config selection, fallback deploy
13. `tools/deploy.ps1` — `ValidateSet`, config scan, config selection (must stay at parity with `.sh`)
14. `.github/workflows/ci.yml` — mpy-cross compilation loop
15. `docs/hardware-reference.md` — full hardware section
16. `AGENTS.md` (root) — device lists
17. Rust + `device.rs` tests — deserialization and `is_midi_captain_config` tests

**Tip:** `grep -r "duo2"` across the repo to catch any additional references.

### Reverse Engineering New Variants

See [docs/midicaptain_reverse_engineering_handoff.md](../docs/midicaptain_reverse_engineering_handoff.md) for the proven probe sequence. Scripts go in `firmware/dev/experiments/` and get deployed as `code.py` on the device.

---

## Firmware Patterns

### Main Loop Structure

```python
while True:
    handle_midi()       # RX: USB + DIN; thru forwarding; update LED state
    handle_switches()   # TX: scan footswitches, dispatch MIDI on change
    flush_cc_step_updates()  # deferred LED/status repaints for cc_inc/cc_dec (#11)
    update_pc_flash_timers()
    update_led_animations()  # advance flash/spin LED styles; no-op when none run
    if HAS_ENCODER:
        handle_encoder()
    if HAS_EXPRESSION:
        handle_expression()
```

No sleep — runs as fast as possible. Timing-sensitive code must use `time.monotonic()`.

**Keep `label.text =` off deep call chains (pystack).** CircuitPython's Python stack is small, and setting a displayio label's text can descend ~6 more frames into `adafruit_display_text` → `adafruit_bitmap_font/pcf.py::load_glyphs` when the text contains a glyph not yet cached. Doing that from the bottom of the keytimes dispatch chain (`handle_switches` → `dispatch_keytimes_events` → lambda → `_dispatch_message` → handler → repaint → `set_button_state`) raised `RuntimeError: pystack exhausted` on a real STD10 — on the *second* press, once a slot name needed a letter the button label hadn't already loaded (#11). Pattern: handlers send MIDI inline but queue display/LED work (`pending_cc_step_updates`, drained by `flush_cc_step_updates()` in the main loop), so the repaint starts from the same shallow depth as `update_pc_flash_timers()`. Same shape as the deferred `pending_page_target` switch.

### STD10 Encoder Push = Logical Button `BUTTON_COUNT + 1`

The encoder push is a full button with no LED: `encoder.push` takes every `ButtonConfig` field (schema refs them) plus `enabled`. `validate_encoder_push()` (`core/config.py`) runs it through `validate_button`, keeping only the legacy push defaults (CC 14, label `PUSH` up to 8 chars, a CC push without `mode` is `momentary`, and a CC push whose mode a footswitch would reject, or `flash`, stays `momentary` like the pre-button push). A disabled push is ignored by the firmware and by Rust validation. `switch_page()` appends it to `buttons[]` at index `BUTTON_COUNT` when enabled, and `handle_switches()` maps switch 0 to `btn_num = BUTTON_COUNT + 1`, so press dispatch, `messages_on`/`messages_off`, keytimes, select groups, CC+/CC- shared values and MIDI RX sync all treat it like a footswitch. `set_button_state()` and `_render_keytimes_led()` already return for `idx >= BUTTON_COUNT`, which is what makes it LED-less (a future virtual on-screen LED would hook in there). Per-button arrays (`button_states`, `keytimes_states`, flash timers) are sized to `len(buttons)` / `BUTTON_SLOTS`, not `BUTTON_COUNT`. `boot.py`'s HID scan and `_config_glyphs()` (font preload) include the push. `tests/test_code_encoder_push.py` boots the real `code.py` on desktop mocks (up to the main loop) and drives switch 0: reuse its `boot` fixture for other `handle_switches()` tests.

### MIDI Output Pattern

All outgoing MIDI goes through `midi_send(msg)` which writes to both USB and 5-pin DIN simultaneously. Never call `midi.send()` directly — always use `midi_send()`.

`handle_midi()` is split into:
- `_process_midi_msg(msg, source)` — updates LED/button state from any received message (source-agnostic)
- `handle_midi()` — reads USB and DIN ports, calls `_process_midi_msg`, handles thru forwarding

### Button Dispatch (in `handle_switches`)

`dispatch_button(btn_num, pressed, btn_config, btn_state, channel)` branches on `message_type`:
- `"cc"` + toggle/momentary → sends CC with `cc_on`/`cc_off` values
- `"cc"` + select → calls `handle_cc_select_press`: sends `cc_on` (or `cc_off` on self-deselect), calls `update_select_group`
- `"note"` + toggle/momentary → sends NoteOn/NoteOff
- `"pc"` + pressed only → sends ProgramChange, calls `flash_pc_button`
- `"pc"` + select → calls `handle_pc_select_press`: sends PC, calls `update_select_group`
- `"pc_inc"` / `"pc_dec"` + pressed only → increments/decrements `pc_values[channel]`, sends PC, flashes
- `"cc_inc"` / `"cc_dec"` + pressed only → calls `send_cc_step`: steps the shared `cc_values[(channel, cc)]`, sends CC, refreshes every button on that key (see CC Inc/Dec below)
- `"page_inc"` / `"page_dec"` / `"page_jump"` + pressed only → sets `pending_page_target` (see Page Switching below)
- `"hid"` + pressed only → calls `dispatch_hid(...)`, flashes LED

`pc_values` is a 16-element array (one per MIDI channel), shared across all pc_inc/dec buttons.

Keytimes (legacy, deprecated): `btn_state.advance_keytime()` is called before reading `state_cfg`, so per-state overrides are applied from `btn_config["states"][keytime_index]` via `get_button_state_config()`. **Deprecated in v2.0 (warning at boot); removed in v3.0** — see `mode: "keytimes"` below for the replacement.

### Mode `"keytimes"` (#48, v2.0)

The `mode: "keytimes"` dispatch path is a parallel branch in `handle_switches()` separate from the legacy `dispatch_button` logic. It owns its own per-button state in `keytimes_states[]` (parallel array to `button_states[]`, holds `KeytimesButtonState` or `None`).

Per-loop flow for a keytimes-mode button:
1. `state.tracker.update(sw.pressed, time.monotonic())` returns timing events (`short_down`/`short_up`/`long_down`/`long_up`)
2. `dispatch_keytimes_events(events, state, btn_config, callback, callback_args)` — pure function in `core/button.py`, calls `callback(msg, *callback_args)` for each Message to dispatch, updates state's inherited color/dim/label, advances cycles on press-end. `code.py` passes `_dispatch_message` and `(default_channel, btn_num)` directly — not a lambda adapter — to keep one frame off the pystack (see "Keep `label.text =` off deep call chains")
3. `_dispatch_message(msg, default_channel, btn_num)` routes by `msg["type"]` to ControlChange/ProgramChange/NoteOn/NoteOff/dispatch_hid
4. `_render_keytimes_led(btn_num, state, btn_config)` resolves the LED via `resolve_keytimes_led()` (`core/led_style.py`, adds entry LED styles, see LED Styles below) and the label color via `resolve_keytimes_render_color()` (in `core/colors.py`), which wraps `compute_keytimes_led_color()`'s two-layer rule (short.color == "off" kills; else long.color if set; else short.color; else off)

Cycle state lives in RAM only — resets on power cycle / config reload. Per-page persistence (when #15 lands) keys the state table on `(page_id, button_idx)`.

### CC+/CC- messages with their own CC

A `cc_inc`/`cc_dec` Message with a `cc` steps that CC by itself. `_validate_message` runs it through `_validate_cc_step_fields` (STEP only: `cc_slots`/`cc_initial` are dropped) and fills `channel` from the owning button, so the result uses cc_inc button field names and `_dispatch_message` hands the message itself to `send_cc_step()`. It shares the `cc_values` table key `(channel, cc)` with any cc_inc/cc_dec button on that CC, and the deferred repaint refreshes those buttons. Without a `cc` it's direction-only and uses the button-level fields; only those count for `_uses_cc_step`.

### Extra messages on the other modes (`messages_on` / `messages_off`)

Non-keytimes buttons can list extra Messages (same shape and validator, `_validate_message`, as keytimes entries; a `cc_inc`/`cc_dec` without its own `cc` is dropped). Each legacy branch of `handle_switches()` sets a local `extra` to `True` (button turned on / pressed), `False` (turned off / released) or leaves `None`, and one `_send_extra_messages(btn_config, extra, channel, btn_num)` after the type chain sends the matching list through `_dispatch_message`. Select branches `continue` early, so they call it directly with the select handler's return value (`handle_cc_select_press` returns `False` on a self-deselect). Called from `handle_switches` level, not inside the handlers, so the stack under `_dispatch_message` is no deeper than the keytimes path. Where the off list fires is mirrored in the editor's `buttonTurnsOff()` (`config-editor/src/lib/validation.ts`).

See [docs/plans/2026-05-13-issue-48-press-timings.md](../docs/plans/2026-05-13-issue-48-press-timings.md) for the full design and rationale.

**Color vs. press length (#157):** by default the keytimes LED color is gated on `state.last_fired` — the most recently fired timing class (short/long) owns both the LED and the label color, so the two never disagree (the label already worked this way after #143). This deliberately flipped the original behavior, where long color composited *persistently* over short, leaving a long press's color stuck across every later short press (the #157 bug — color stuck while the label flipped back). The old persistent-composition behavior is preserved as an opt-in per-button `long_overlay: true`, for using the long color as a mode indicator (e.g. a shimmer-on color riding over a reverb short cycle). `long_overlay` only bypasses the `last_fired` gate — even with it on, a short `"off"` entry is still a kill-switch that turns the LED off, and short presses still send their messages.

**Host sync (#200):** `short_cc_receive`/`long_cc_receive` plus per-entry `rx_value` let the host move a cycle. `find_cc_rx_action` returns `("keytimes", i, {"press", "entry"})`; the RX branch in `_process_midi_msg` calls `PressCycle.sync_to(entry)`, applies the entry's render state via `apply_keytimes_entry_render` (shared with press dispatch), sets `last_fired`, and repaints. It never sends the entry's messages. **`PressCycle.index` is the *next* entry to fire, not the current one**, so `sync_to` lands one past the matched entry; setting `index = entry` made the next press resend the host's entry (a dead press, caught on the NANO4 bench).

### Page Switching Triggers (#15 P3)

Three message types change the active page, usable as a whole-button `type` **and** inside a keytimes `short[]`/`long[]` entry (OEM gesture: `page_inc` in the rightmost button's `long[]`):

- `page_inc` — `{type:"page_inc", page_step?:1}` → wrap-advance by `page_step` (past last → 0).
- `page_dec` — `{type:"page_dec", page_step?:1}` → wrap-retreat by `page_step` (past first → last).
- `page_jump` — `{type:"page_jump", page:N}` → clamp to absolute page index `N`.

Pure index math lives in `core/config.py::resolve_page_target(current, num_pages, action, amount)` (`"inc"`/`"dec"` wrap via Python modulo; `"jump"` clamps). Unit-tested; the dispatch wiring is the only on-device part.

**Deferred-switch invariant:** triggers never call `switch_page()` inline — they set the `pending_page_target` global (a page **index** int, distinct from the `active_page` global which is the page **dict**). `handle_switches()` drains it **once after** its scan loop, because `switch_page()` rebuilds `buttons[]`/`button_states[]`/`keytimes_states[]` and swapping them mid-iteration would corrupt the loop. Both dispatch sites (`_dispatch_message` and the legacy branch in `handle_switches`) declare `global pending_page_target` and read the current index via `config.get("active_page", 0)`.

**Held-across-page rule:** when the drain switches pages, every switch still held is flagged in `held_across_page[]`, and `handle_switches()` skips it (calling `changed()` only to keep `Switch.last_state` in step) until it's released. `Switch` state isn't per-page, so before this the release of a page-changing press ran through the *new* page's button at that position: a momentary CC sent its OFF without its ON, a keytimes button fired its short entry, and a switch held across a keytimes long-press `page_inc` read as a fresh press. A different switch held through a page change (e.g. a MIDI-in `page_control` jump) is ignored the same way; its old page's OFF isn't sent. Tests: `tests/test_code_page_switch.py`.

Modes (`toggle`/`momentary`/`flash`) are accepted on page buttons but cosmetically irrelevant — `switch_page()` repaints every button immediately, so the trigger button shows whatever the *new* page defines for its position (build matching nav buttons on every page for a stable UI). `select` mode stays restricted to `pc`/`cc`, so page types are naturally excluded.

### MIDI-IN CC Page Control (#15 P3b)

Device-level `page_control` block lets an inbound MIDI Control Change switch the active page — the last page-switch trigger the issue names, alongside on-device buttons above. Structured `jump`/`inc`/`dec` slots (fixed 3-slot shape):

```json
"page_control": {
  "enabled": true,
  "channel": null,
  "jump": { "cc": 20 },
  "inc":  { "cc": 21, "value": 127, "page_step": 1 },
  "dec":  { "cc": 22, "value": 127, "page_step": 1 }
}
```

- `jump` — incoming CC **value** is the absolute target page index (0-based), clamped to range.
- `inc`/`dec` — value is a **trigger gate** (default 127), not a page number; fires only when the incoming value equals it. Moves by `page_step`, wraps. A shared `cc` with distinct gates (`inc{cc:21,value:127}` + `dec{cc:21,value:0}`) drives both directions off one CC (encoder-style).
- `channel: null` (or omitted) = any channel; int = that channel only.
- Precedence: checked `jump` → `inc` → `dec`, first match wins.

`core/config.py::resolve_page_control(pc, cc, value, channel, current, num_pages)` is the pure helper (unit-tested); it delegates the actual index math to `resolve_page_target`. Wiring lives at the top of `_process_midi_msg`'s `ControlChange` branch in `code.py`, **before** the button-match loop: a matching page_control CC sets `pending_page_target` (same deferred-switch invariant as button triggers) and **returns** — it short-circuits button-CC processing entirely, never falling through to also match a button. MIDI THRU is unaffected: `handle_midi()` forwards the raw CC downstream regardless of what `_process_midi_msg` did with it.

Same-page guard: jumping/stepping to the *current* page skips setting `pending_page_target` (avoids wiping latch/keytimes state via a no-op `switch_page()`), but still `return`s — a matched page CC is a dedicated input either way, never also processed as a button CC.

Loader sanitize (`core/config.py::validate_config`): malformed `channel` **disables the whole block** (fail-closed — coercing to None would widen matching to every channel); a slot's malformed `cc` **drops that slot** (never clamped — a wrong CC number is wrong behavior, not degraded behavior); `value`/`page_step` clamp to range like other MIDI byte fields.

Editor form widget is deferred to P4 (schema + generated types + firmware + validation ship in P3b).

### CC Inc/Dec — shared-value stepper (#11)

`type: "cc_inc"` / `"cc_dec"` step a **shared CC value** instead of sending a fixed `cc_on`/`cc_off`. The value lives in `cc_values`, a dict keyed `(channel, cc)`: every cc_inc/cc_dec button on **any page** with the same channel+cc moves and shows the same value, and `switch_page()` does not reset it (same as `pc_values`). It is seeded lazily by the first button that touches the key (`cc_initial`, else `cc_min`). Pure math lives in `core/cc_step.py` (unit-tested in `tests/test_cc_step.py`); `code.py` owns the dict, MIDI, LEDs and display.

Two value modes, chosen by the button config — exactly one of `cc_step` / `cc_slots` survives `validate_button`, and that's what `cc_step.py` keys off:
- **STEP** (`cc_slots` absent): `value += cc_step` (1-127, default 1) per press. LED flashes on every press (`flash_ms`, via `flash_pc_button`); at rest it follows `off_mode`. Status line `TX CC7=64`.
- **SLOT** (`cc_slots` 2-16): `cc_min..cc_max` is split into equal slots; each press moves one slot and sends the value in the **middle** of the destination slot (integer math: `lo + ((2i+1)*span) // (2*slots)`), so the host can't miss the slot's range. LED stays lit at the slot's `cc_slot_colors[i]` (falls back to button color); the box label shows `cc_slot_names[i]` when set. Status line shows the slot name, else `TX <label> n/N`; `update_status(text, number=n)` makes the DUO2/ONE1 segment display show the slot number `n`, not the `N` that `_extract_last_number` would pick.

Boundary rule (both modes): `cc_wrap` (default true) lands **on** the opposite bound (125 + 5 → `cc_min`, not modulo); wrap off clamps at the bound and sends it. `cc_min >= cc_max` is rejected at load (falls back to 0..127 with a `[CONFIG WARN]`).

`mode` is coerced to `"flash"` for cc_inc/cc_dec (toggle/momentary/select don't apply); `keytimes` is the only other family. In **keytimes**, a `{type: "cc_inc"|"cc_dec"}` entry is direction-only — `cc`, `channel`, range, STEP/SLOT and the slot tables are configured once on the button and `_validate_keytimes_button` copies them on when any entry uses cc_inc/cc_dec (`is_cc_step_button()` detects a keytimes button by those fields). In SLOT mode the slot table owns the LED and label for every press length (`_render_keytimes_led` short-circuits to `set_button_state`); in STEP mode the normal keytimes entry colors rule — there is no flash on a keytimes button.

**MIDI RX:** `find_cc_rx_action` returns `("cc_step", i)` for the first cc-step button on `(cc, channel)` — no value gate, and the cc-step check runs before the select/shield logic. `_process_midi_msg` clamps the value into `cc_min..cc_max`, stores it, and only if the value (STEP) or slot (SLOT) actually changed, queues a repaint. LED-and-state-only, no echo.

**Repaints are deferred.** Both the press path (`send_cc_step`) and RX append `(btn_config, value, "TX"|"RX")` to `pending_cc_step_updates`; `flush_cc_step_updates()` in the main loop then updates the status line and calls `_refresh_cc_step_buttons(key)`, which repaints every button on the key (STEP flashes, SLOT recolors). MIDI still goes out immediately. This is a pystack constraint, not a style choice — see "Keep `label.text =` off deep call chains" under Main Loop Structure. Don't put a plain `cc` button on the same `(cc, channel)` as a cc-step button — the stepper claims it.

### PC Button LED Modes

PC buttons support four LED modes (`mode` field); MIDI is always sent on press regardless:
- **`flash`** (default): brief LED pulse. Uses `flash_pc_button()` + `pc_flash_timers[]`. Duration configurable via `flash_ms` (default 200ms, range 50–5000).
- **`toggle`**: latching — `btn_state.state` flips on press, LED persists until next press.
- **`momentary`**: LED on while held, cleared on release.
- **`select`**: radio-group exclusivity (see Select Mode below).

Flash timers store **expiry time** as `time.monotonic() + flash_ms / 1000.0` (not loop-tick counting — the main loop has no sleep so tick count is unreliable).

### LED Styles: per-LED colors and animations

Each switch drives three NeoPixels. A `LedStyle` (`pixels`: three color names incl. `"off"`, `animation`: `solid`/`flash`/`spin`, `speed_ms` 50–5000, default 250) can sit on a button as `led_on` / `led_off` or on a keytimes entry as `led`. `validate_led_style()` (`core/config.py`) cleans one and returns `None` for anything that would render like no style (no pixels and solid), so `btn.get("led_on")` being truthy means "this button has a style". `validate_button` drops both styles on SLOT-mode `cc_inc`/`cc_dec` (the slot table owns the LED); keytimes buttons never get them (entries own the LED).

Resolution is pure, in `core/led_style.py`: `resolve_button_led(btn_config, on, color_rgb)` and `resolve_keytimes_led(...)` return `(pattern, animation, speed_ms)`, where pattern is three RGB tuples. Rules: without `pixels`, the state's usual color fills all three LEDs. The off state uses `led_off.pixels`, else `off_color`, else `off_mode` applied to `led_on.pixels` (dimmed multi-color) or to `color`. Keytimes keeps the `resolve_keytimes_render_color` layer rules (last-fired gating, `long_overlay`, short `"off"` kill switch), and an entry whose `led` has pixels counts as setting a color. Entry `dim` dims the pixels.

`code.py`: `set_button_state()` and `_render_keytimes_led()` both end in `paint_led(led_idx, pattern, animation, speed_ms)`, which builds the frames (`style_frames`) and stores running animations in `led_anims[led_idx] = [frames, speed_ms, start, shown_frame]`. `update_led_animations()` runs every main-loop pass: it computes each running animation's frame from `time.monotonic()` and writes pixels only for switches whose frame changed, then one `pixels.show()`. Idle cost is one loop over `BUTTON_COUNT` `None`s. A repaint with identical frames keeps the running phase (a chatty host resending "on" doesn't freeze a flash in its on phase) but still rewrites the current frame, because the boot splash `pixels.fill()` paints over everything. The TFT tile is not animated: it keeps following `color`. When the #208 render step lands, `update_led_animations()` belongs inside it.

Tests: `tests/test_led_style.py` (pure module + validator), `tests/test_code_led_style.py` (real `code.py` on the harness; `Pedal.loop()` calls `update_led_animations()`, so `advance()` steps animations). Example: `config-example-led-styles.json`.

### Select Mode (Radio Group)

Select-mode buttons enforce mutual exclusivity within a named group: pressing one activates it and deactivates all sibling buttons sharing the same `select_group`. Valid only on `pc` and `cc` types; multi-keytime configs are rejected by the validator (forced single-keytime). See [docs/plans/2026-05-07-issue-43-select-mode.md](../docs/plans/2026-05-07-issue-43-select-mode.md) and Issue #43.

**Config fields:**
- `mode: "select"` — opt in.
- `select_group: string` — required, non-empty. Buttons sharing this string form one radio group.
- `select_repress: "resend" | "nothing" | "deselect"` — what happens when re-pressing the already-active member. Default `"resend"`. `"deselect"` is CC-only in firmware (PC value is preserved at config level but no-oped, gated on #47).

**Helper:** `update_select_group(active_btn_num, group)` iterates `buttons`, sets `state` and LED for each member of the group (active button on, siblings off via each button's own `off_mode`). Writes only LEDs and `button_states` — never sends MIDI, so it's safe to call from RX paths without feedback risk.

**Press handlers:** `handle_pc_select_press` and `handle_cc_select_press` send the on-message and call `update_select_group`. Repress dispatches on `select_repress`. CC `deselect` sends `cc_off` and clears the active button without re-running group exclusivity (so the group is left with no active member).

**MIDI RX:** `_process_midi_msg` matches incoming PC by `(channel, program)` and CC by `(channel, cc, value == cc_on)` to a select-mode button and calls `update_select_group` (LED-only, no MIDI echo). `select_repress` is intentionally **not** consulted on RX — it governs local-press behavior only. RX is idempotent LED-and-state-only, which avoids feedback loops with hosts that echo their own messages.

**Press-timing (#125):** `select` and `keytimes` are intentionally **separate, mutually-exclusive mode families** — a button is one or the other, no `short[]`/`long[]` on select and no `select_group` on keytimes. Decided flat for simplicity; hybrid + per-entry alternatives are documented (with the four open state-machine questions) in [docs/plans/2026-06-19-issue-125-select-presstiming-decision.md](../docs/plans/2026-06-19-issue-125-select-presstiming-decision.md) for a future revisit.

**Deferred to #47** (multi-message-per-press): off-message on sibling deactivation; PC `deselect` repress firmware behavior.

**Future page handling:** when pages land, page-restore must repaint LEDs from `button_states[i].state` for select-mode buttons — do NOT reinit from config defaults, or latched group state is lost.

### HID Button Type

USB HID (keyboard + mouse) via the `"hid"` message type:

- `firmware/dev/core/hid.py`: `KEY_TABLE`, `MODIFIER_TABLE`, `dispatch_hid(keyboard, mouse, action, key, modifier, delay_ms)`
- Mouse button bitmasks (0x01, 0x02, 0x04) are **hardcoded** in `hid.py` — do not import from `adafruit_hid.mouse` in the hot dispatch path (CP 7.x does a filesystem scan per import call)
- **USB HID is always on.** CircuitPython 7.x on the RP2040 enables keyboard, mouse and consumer control by default (`CIRCUITPY_USB_HID_ENABLED_DEFAULT` is on with 5+ USB endpoint pairs; the RP2040 has 8), and `boot.py` never calls `usb_hid.disable()`. When a button on any page has `"type": "hid"`, `boot.py`'s `usb_hid.enable((KEYBOARD, MOUSE))` only narrows that set. So HID in `messages_on`/`messages_off` and keytimes entries works without a Type HID button, and HID changes take effect on the editor's soft restart, no power cycle
- Making HID opt-in (`usb_hid.disable()` when unused) would add a power-cycle step whenever the first HID send is added or the last removed, because `boot.py` runs only on a hard reset and the editor's restart is a soft reload (Ctrl-D). Considered and rejected for that reason (PR #233)

**HID config fields** (on ButtonConfig and StateOverride):
- `hid_action`: "send" | "press" | "release" | "delay" (default: "send")
- `hid_key`: OEM key name string, e.g. "A", "F1", "Space", "Mouse_L", "all"
- `hid_modifier`: "ctrl" | "shift" | "alt" | "option" | "windows" (optional)
- `hid_delay_ms`: 1-5000 ms (only used when action="delay")

### Config Loading (`firmware/dev/core/config.py`)

- `get_display_config(config)` — returns display settings with defaults (`"medium"` for all sizes, `"dim"` for `label_off_mode`)
- `get_usb_drive_name(config)` — validated USB volume label; defaults to `"MIDICAPTAIN"`. For display only: `boot.py` writes the label from `get_explicit_usb_drive_name(config)`, which returns `None` (leave the label alone) instead of a default
- `get_dev_mode(config)` — `bool(config.get("dev_mode", False))`, always safe to call
- `validate_usb_drive_name(name)` — enforces FAT32 label rules: uppercase, alphanumeric + underscore, max 11 chars
- `STATE_OVERRIDE_FIELDS` — fields that can be overridden per keytime state (see source for full list)
- Default button: `{"label": str(i+1), "cc": 20+i, "color": "white"}`

### USB Drive Behaviour (`boot.py`)

`storage.disable_usb_drive()` must be called **before** any `storage.remount()` call:

```python
dev_mode    = get_dev_mode(cfg)
switch_held = not switch_1.value   # GP1, pull-up: LOW = pressed
enable_usb_drive = dev_mode or switch_held

if not enable_usb_drive:
    storage.disable_usb_drive()    # MUST be first

if enable_usb_drive:
    apply_drive_label(storage, usb_drive_name)   # core/boot_util.py
```

Two separate `if` blocks (not `if/else`) make the ordering constraint explicit — `disable` always appears above `remount`.

**Drive label (#41).** CP 7.x has no `storage.remount(label=...)`; that call raised `TypeError`, which `boot.py` swallowed, so the drive was never renamed. `apply_drive_label` sets `storage.getmount("/").label` instead: remount read-write (CircuitPython can write, the USB host can't), set the label, and remount read-only in a `finally` so the host always gets write access back. It writes only when the label differs, so a normal boot never touches flash, and it never raises. The label lives in the FAT filesystem, so it survives resets and power cycles. Only a hard reset runs `boot.py`, so a new name applies at the next power-on that shows the drive, not on the editor's soft restart.

**Only an explicit name renames.** `boot.py` uses `get_explicit_usb_drive_name(cfg)`, not `get_usb_drive_name`: `None` (no `usb_drive_name`, nothing valid left after sanitizing, or no readable config) leaves the label alone. Falling back to `MIDICAPTAIN` would rename every `CIRCUITPY` drive on upgrade, rename drives the user named in Finder, and rename a drive whose config.json is broken. In practice most configs do name it: the shipped templates (`config*.json`, copied by the installer and **New Config…**) set `"usb_drive_name": "MIDICAPTAIN"`, so the first boot after this firmware lands renames a `CIRCUITPY` drive, or a Finder-renamed one, to `MIDICAPTAIN`. The way out is the editor (see config-editor/AGENTS.md "Device Watcher"): it finds any CircuitPython drive, warns when a save will rename one, and **Keep** sets the field to the drive's current name.

`boot.py` manually inserts `/core` via `sys.path.insert(0, "/core")` to import `config.py`. If config loading fails, a bare `except Exception` swallows it and safe defaults are used.

---

## Display & Fonts

**Display**: ST7789, 240×240px.

| File | Size | Used as |
|------|------|---------|
| `terminalio.FONT` (built-in) | ~8px | `"small"` |
| `PTSans-Regular-20.pcf` | 20px | `"medium"` |
| `PTSans-Bold-60.pcf` | 60px | `"large"` |
| `PTSans-NarrowBold-54.pcf` | 54px | unused — candidate for future use |

**Glyphs are preloaded at boot.** `preload_glyphs()` in `code.py` calls `font.load_glyphs()` on every PCF font with `_config_glyphs(config)` — every character any label on any page can show (button labels, `cc_slot_names`, keytimes entry labels, expression labels) plus `STATUS_GLYPHS`, the fixed alphabet of `update_status()`'s f-strings. After that, `label.text =` is a cache hit: no flash read on first display of a character (a visible hitch mid-performance) and no 6-frame descent into `pcf.py::load_glyphs` from whatever call depth set the text (the #11 pystack crash). If you add a new word to an `update_status()` string, add its letters to `STATUS_GLYPHS`; a missing glyph still renders, it just falls back to the lazy load. `load_font()` also caches by file path (`_FONT_CACHE`), so button/status/expression sizes that share a PCF share one font object and one glyph cache.

**Font overflow**: The `"large"` font (60px bold) overflows the status line for strings longer than ~5 chars. A dynamic font-switching approach (fall back to medium when text exceeds `DISPLAY_WIDTH - 4`) is the proper fix — pending completion in `set_status_text()`.

---

## Testing (Firmware)

### On-Device Testing
- Copy code to MIDICAPTAIN volume, observe behavior via serial console
- Use `screen` with auto-reconnect loop. See `docs/screen-cheatsheet.md` for usage tips.
- Experiments in `firmware/dev/experiments/` for isolated testing

### USB Drive / Boot Mode Hardware Tests
When changing `boot.py`, `usb_drive_name`, or `dev_mode`, verify on physical hardware:
1. **Performance mode** (default): power on without Switch 1 → no USB drive appears
2. **Update mode**: hold Switch 1 while powering on → drive mounts with configured name
3. **Dev mode** (`dev_mode: true`): drive always mounts on boot without switch press
4. **Custom name**: set `usb_drive_name`, power-cycle with Switch 1 → drive appears with that name
5. **Validation**: lowercase, special chars, >11 chars → verify auto-correction; a name with nothing valid left (`"!!!"`) leaves the label unchanged
6. **Config failure**: corrupt `config.json` → device still boots, drive label unchanged, drive still writable from the computer
7. **No name set**: remove `usb_drive_name` from a drive named in Finder → name unchanged after power-cycling with Switch 1
8. **Editor rename**: change USB Drive Name in the editor, Save to Device, power-cycle with Switch 1 → drive comes back under the new name, and the editor detects it without an app restart

### Desktop Tests (pytest)
- `tests/` with CircuitPython hardware mocks in `tests/mocks/`
- Run: `python3 -m pytest tests/` from repo root
- **Runtime tests of `code.py`**: the `boot` fixture (`tests/firmware_harness.py`) runs the real `code.py` up to its main loop on desktop mocks and lets a test press switches and read MIDI, LEDs and serial. Use it for anything in `handle_switches()` / `_process_midi_msg()` / page switching. See [`tests/AGENTS.md`](../tests/AGENTS.md).
- **Wokwi** (real CircuitPython 7.3.3, simulated): `./emulator/run-scenario.sh emulator/scenarios/<name>`; see [`emulator/README.md`](../emulator/README.md).
