---
title: MIDI Captain MAX v1.15 Preview
date: 2026-11-06
summary: Configs without a pedal attached, multiple messages on every button, keytimes that follow the host, and Homebrew installs.
---

# MIDI Captain MAX v1.15 Preview

MCM v1.15.0 is coming out soon! Another HUGE set of enhancements and features:

## What's New

- Load, edit, and save configs with no device attached ([#36](https://github.com/MC-Music-Workshop/midi-captain-max/issues/36))
- Multiple messages on every button mode, not just Keytimes ([#220](https://github.com/MC-Music-Workshop/midi-captain-max/pull/220))
- Keytimes buttons can follow the host: `short_cc_receive` / `long_cc_receive` + per-entry `rx_value` ([#200](https://github.com/MC-Music-Workshop/midi-captain-max/issues/200))
- CC+/CC- messages can step their own CC ([#222](https://github.com/MC-Music-Workshop/midi-captain-max/pull/222))
- STD10: Encoder button now works exactly like any other button (minus the LEDs of course) ([#223](https://github.com/MC-Music-Workshop/midi-captain-max/pull/223))
- Keytimes host sync in the editor ([#216](https://github.com/MC-Music-Workshop/midi-captain-max/issues/216), [#211](https://github.com/MC-Music-Workshop/midi-captain-max/issues/211))
- Install the Config Editor with Homebrew, including a beta channel ([#218](https://github.com/MC-Music-Workshop/midi-captain-max/pull/218))

## Fixes and Tech Debt

- Editor saves no longer delete fields ([#215](https://github.com/MC-Music-Workshop/midi-captain-max/issues/215))
- Fix MIDI RX backlog under chatty hosts (Visibox omni mode) ([#206](https://github.com/MC-Music-Workshop/midi-captain-max/pull/206))
- Hardware bench suite as a release step: DIN receive count and serial stall tests with a PASS/FAIL table (`tools/bench/`) ([#213](https://github.com/MC-Music-Workshop/midi-captain-max/pull/213))
- Stop DIN MIDI dropping messages during repaints: DIN receive buffer 64 → 512 bytes ([#212](https://github.com/MC-Music-Workshop/midi-captain-max/pull/212))

## Coming Soon

- Check for updates in the GUI!
- Check for GUI-Firmware version sync!
- MIDI Learn! (Configure your Captain to your existing DAW/host setup!)
- Device Renaming via the GUI!

## Support MCM

MCM is still free, plus a new way to support it.

Grab it from GitHub, Homebrew, or Gumroad at $0.

If you've gotten value out of it and want to chip in, the Gumroad page now has optional tiers:

- Fan ($5): a little thank-you for the work
- Supporter ($25): directly funds new MCM features and hardware support. Supporter tiers help fund things like MIDI Learn and the GUI update checker above.

Same firmware no matter what you pick. Zero pressure, and huge thanks to everyone here who's tested, reported bugs, and shared configs.

Support on Gumroad: [mcguitarworkshop.gumroad.com/l/midi-captain-max](https://mcguitarworkshop.gumroad.com/l/midi-captain-max)

Prefer a one-off tip? You can also use Buy Me A Coffee: [buymeacoffee.com/mcmusicworkshop](https://buymeacoffee.com/mcmusicworkshop)
