# Agent Instructions

## Sub-AGENTS Files

For detailed technical context, read the relevant sub-file before working in that area:

- **[firmware/AGENTS.md](firmware/AGENTS.md)** — CircuitPython practices, hardware reference, firmware patterns, CP 7.x restrictions, device variants
- **[config-editor/AGENTS.md](config-editor/AGENTS.md)** — Config editor architecture, schema-driven types, save flow, Tauri/Rust details
- **[.github/AGENTS.md](.github/AGENTS.md)** — CI/CD workflows, versioning, release process, deploy scripts, code signing
- **[tests/AGENTS.md](tests/AGENTS.md)** — test layers, the `code.py` firmware harness (`boot` fixture), Wokwi scenario replay, fixtures

---

## Project Context

This repository creates **custom CircuitPython firmware** for Paint Audio MIDI Captain foot controllers — a generic, config-driven, bidirectional MIDI firmware suitable for diverse performance scenarios.

### Primary Goals
- **Bidirectional MIDI sync** — host controls LEDs/LCD state, device sends switch/encoder events
- **Config-driven mapping** — MIDI assignments and UI layouts live in `config.json`, authored through the Config Editor
- **Multi-device support** — STD10 (10-switch), Mini6 (6-switch), NANO4 (4-switch), DUO2 (2-switch), ONE1 (1-switch)
- **Hybrid state model** — local toggle for instant feedback, host-authoritative when it speaks
- **Rock-solid reliability** — NO unexpected resets during live performance; stability is paramount

### Reliability Philosophy

This is a **live performance tool**. The device must:
- **Never reset unexpectedly** — autoreload is disabled; changes require explicit reload
- **Never crash** — defensive coding, graceful error handling, no unhandled exceptions
- **Never lose state** — if host connection drops, device continues functioning locally
- **Never surprise the performer** — predictable behavior in all scenarios

### The Config Editor Is the Interface

Users configure the device through the Config Editor. Editing `config.json` by hand still works, but we don't expect anyone to do it, so:
- **Every user-facing feature must be reachable in the editor.** A feature that only exists in JSON isn't done.
- **Don't design for hand-editing.** Don't add JSON shorthands, aliases, or "friendlier to type" field shapes when they cost editor or firmware complexity.
- **Write user docs in editor terms** (field labels, modes as the editor names them), not JSON snippets. Field names belong in developer docs.

---

## Code Attribution & Directory Structure

### ⚠️ Original Code Preservation
All code in `firmware/original_helmut/` is authored by **Helmut Keller** and must remain **untouched** with full attribution.

### Development Philosophy
Helmut's code was a starting point, not a constraint. We are free to completely refactor or rewrite any functionality. Build what makes sense for this project.

### Directory Layout

| Path | Purpose |
|------|---------|
| `firmware/original_helmut/` | Helmut Keller's original firmware — **DO NOT MODIFY** |
| `firmware/dev/` | Active development — refactored code goes here |
| `firmware/dev/devices/` | Device abstraction modules (std10, mini6, nano4, duo2, one1) |
| `firmware/dev/experiments/` | Throwaway experiments and proof-of-concepts |
| `firmware/dev/core/` | Core modules (button.py, config.py, colors.py, hid.py) |
| `firmware/dev/fonts/` | PCF display fonts (PTSans variants) |
| `firmware/dev/lib/` | CircuitPython libraries (CP 7.x `.mpy` format) |
| `config-editor/` | Config editor app (Tauri 2 + SvelteKit 5) |
| `tests/` | pytest test suite with CircuitPython hardware mocks |
| `docs/` | Architecture notes, MIDI protocol docs, hardware findings |
| `tools/` | Helper scripts (packaging, validation, deployment) |

New code belongs in `firmware/dev/` or new directories (never in `original_helmut/`).

---

## Key Files

| Path | Purpose |
|------|---------|
| `firmware/dev/code.py` | Unified firmware: config, display, bidirectional MIDI |
| `firmware/dev/boot.py` | Disables autoreload; USB drive gating; custom drive label |
| `firmware/dev/core/config.py` | Config loading, `get_usb_drive_name()`, `validate_usb_drive_name()`, `get_dev_mode()` |
| `firmware/dev/core/boot_util.py` | `apply_drive_label()`: `boot.py` writes the FAT label when `usb_drive_name` is set |
| `firmware/dev/core/hid.py` | HID dispatch: `KEY_TABLE`, `MODIFIER_TABLE`, `dispatch_hid()` |
| `firmware/dev/core/button.py` | `ButtonState`: toggle/momentary mode, keytimes cycling |
| `firmware/dev/core/colors.py` | Color palette and `get_off_color()` |
| `firmware/dev/core/led_style.py` | Pure LED style logic: per-LED patterns, flash/spin frames, on/off and keytimes resolution |
| `firmware/dev/core/display_model.py` | Pure TFT screen model: geometry, button/keytimes visuals — shared by `code.py`, the web demo (MicroPython wasm), and tests |
| `firmware/dev/core/encoder.py` | Pure encoder value/slot logic (`EncoderState.turn()`) — shared by `code.py`, the web demo, and tests |
| `firmware/dev/core/cc_step.py` | Pure `cc_inc`/`cc_dec` value math (#11): step/wrap/clamp, equal-size slots, slot color/name lookup |
| `firmware/dev/devices/{device}.py` | Per-device hardware constants |
| `config.schema.json` | JSON Schema (draft-07) — single source of truth for config format |
| `tools/deploy.sh` | Dev deploy to device (rsync, VERSION.txt, device detection) |
| `docs/hardware-reference.md` | Verified hardware specs, pin mappings |
| `docs/plans/2026-01-23-custom-firmware-design.md` | Full design document |
| `.github/workflows/ci.yml` | CI: lint, syntax check (CP 7.x guards), build firmware zip |
| `.github/workflows/release.yml` | Create GitHub Release on version tag |

---

## Development Practices

### Git Workflow
- **Trunk-based development** — work on `main`, use short-lived feature branches if needed
- Commit frequently with clear, descriptive messages

### Testing

Run all test suites from the repo root:
```bash
./tools/test-all.sh
```

Individual suites:
```bash
python3 -m pytest tests/                         # Python tests
cd config-editor/src-tauri && cargo test         # Rust tests
cd config-editor && npm run check                # TypeScript / Svelte
cd config-editor && npm run generate:types       # regenerate types from schema
```

Firmware runtime (`code.py` press/RX handling) is tested on desktop mocks with the `boot` fixture, and on simulated CircuitPython with Wokwi scenarios (`./emulator/run-scenario.sh emulator/scenarios/<name>`, uses Wokwi cloud minutes). See [`tests/AGENTS.md`](tests/AGENTS.md) and [`emulator/README.md`](emulator/README.md).

Hardware bench tests (real pedal, run before firmware releases): `tools/bench/run.sh`; setup and pass criteria in [`docs/bench-tests.md`](docs/bench-tests.md). LED looks and speeds, and the STD10's screen, are checked through a bench webcam with `tools/bench/led-cam.py`; the `pedal-bench` skill (`.claude/skills/`) has the bench workflow: checking nobody else is using the pedals, test configs and restoring, installing builds and the release, load measurements, and the camera's selftest → recalibrate → watch order.

### Linting

Lint is folded into `./tools/test-all.sh`, which runs `ruff` (Python) and `cargo clippy` (Rust) alongside the test suites. Run that script at the verification checkpoint — once before claiming completion or requesting review, not after every edit.

`pyproject.toml` names the enabled rule set explicitly (`select = ["E4", "E7", "E9", "F"]`) and ignores four rules that flag deliberate codebase patterns (`E402`, `E712`, `F401`, `F403`); see the comments in that file for rationale before adding new exceptions. The explicit `select` is load-bearing: ruff's *default* selection widens between minor releases (0.16 added `I`, `B`, `S`, `BLE`, `UP`, `FURB`, `RUF`), and with the old unpinned `ruff>=0.14.0` that silently turned CI red with 92 findings on code nobody had touched — mostly vendored `lib/adafruit_hid/` and `experiments/`. `requirements-dev.txt` also pins ruff to one minor (`>=0.16.3,<0.17`). Adopting a new rule family is a deliberate edit to `select`, not a side effect of a CI dependency resolve. `cargo clippy` runs warnings-only; the tree is currently clean.

To run lint alone (without the full test suite):
```bash
ruff check firmware/ tests/                                   # Python
cd config-editor/src-tauri && cargo clippy --lib --no-deps    # Rust
```

### Dependencies
- **`requirements-dev.txt`**: CI/dev tools (ruff, pytest)
- **`requirements-circuitpython.txt`**: Maintainer-only list of bundled CircuitPython libs; used to refresh `firmware/dev/lib/` from the Adafruit bundle via `circup install -r`. End-users never need circup — `lib/` ships in the release zip.

---

## Roadmap & Issue Tracking

Track features and bugs via [GitHub Issues](https://github.com/MC-Music-Workshop/midi-captain-max/issues) and [Projects](https://github.com/orgs/MC-Music-Workshop/projects/1/views/1).

### Future Work
- [ ] Separate USB vs DIN MIDI configuration
- [ ] Scripting / MIDI Transform Engine (config-driven rules triggering on incoming MIDI)
- [ ] CI workflow DRY: composite actions for duplicated Node.js setup steps
- [ ] Windows Signing Cert
- [ ] Custom display layouts
- [ ] SysEx protocol documentation
- [x] Keytimes / multi-press cycling, double-press, long-press detection — landed as `mode: "keytimes"` (#48). Legacy `keytimes`/`states` fields on toggle/momentary are deprecated in v2.0 and will be removed in v3.0; the validator prints a boot-time warning.
- [ ] Pages / banks
- [ ] `cc_inc`/`cc_dec` STEP mode: optional snap of incoming CC values to the `cc_step` grid from `cc_min` (today the value is taken as-is and the step is a stride; SLOT mode already snaps). Opt-in per button, low priority — tracked in #193.
- [ ] Firmware press-handler unit tests for select-mode (`handle_pc_select_press`, `handle_cc_select_press`, `update_select_group`, and the RX hooks in `_process_midi_msg`). Validator coverage exists; runtime coverage is partial (`tests/test_code_encoder_push.py` covers select through the encoder push). The `boot` fixture in `tests/firmware_harness.py` makes the rest straightforward.
- [ ] Tighten `pyproject.toml` ruff ignores: `F401` is currently global; should be scoped via `[tool.ruff.lint.per-file-ignores]` so genuinely-unused imports in production code get caught. Test-mock re-exports under `tests/mocks/**` are the legitimate use. Tracked with the wider "which rule families do we adopt" question in #189, which has the measured per-rule counts.
- [x] Encoder-push `mode: "select"` handling: resolved by making the STD10 encoder push a full button without an LED (every `ButtonConfig` field, including `select_group`); see "STD10 Encoder Push" in `firmware/AGENTS.md`.
