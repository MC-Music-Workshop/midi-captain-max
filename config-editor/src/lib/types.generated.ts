/* eslint-disable */
/**
 * AUTO-GENERATED from config.schema.json — do not edit manually.
 * Run: npm run generate:types
 */

/**
 * Color for a keytimes cycle entry. 'off' explicitly means LED dark; missing ('(inherit)' in the editor) means no override — the LED falls back to the button-level 'color' field for this entry.
 */
export type CycleEntryColor =
  | "red"
  | "green"
  | "blue"
  | "yellow"
  | "cyan"
  | "magenta"
  | "orange"
  | "purple"
  | "white"
  | "off";
export type ButtonColor = "red" | "green" | "blue" | "yellow" | "cyan" | "magenta" | "orange" | "purple" | "white";
/**
 * SLOT mode: LED color per slot (index 0 = first slot). Slots without an entry use the button's color. The LED stays lit at the current slot's color.
 */
export type CcSlotColors = ButtonColor[];
/**
 * SLOT mode: display name per slot (index 0 = first slot), max 6 chars. Slots without a name display '<label> n/N' on the status line and keep the button label.
 */
export type CcSlotNames = string[];
/**
 * Standard MIDI byte value (0-127).
 */
export type MidiByte = number;
/**
 * 'send' = press+release, 'press' = hold key, 'release' = release key(s), 'delay' = pause execution.
 */
export type HidAction = "send" | "press" | "release" | "delay";
/**
 * Modifier key held during the HID action. 'option' is macOS Alt; 'windows' is the Windows/Meta key.
 */
export type HidModifier = "ctrl" | "shift" | "alt" | "option" | "windows";
/**
 * DEPRECATED on toggle/momentary/flash/select modes (firmware accepts with a deprecation warning at boot; will be removed in v3.0). Forbidden on mode='keytimes' — use short[]/long[] arrays instead.
 */
export type States = StateOverride[];
/**
 * One MIDI/HID message fired from a keytimes-mode cycle entry's down or up slot. Discriminated by 'type'.
 */
export type KeytimesMessage =
  | {
      type: "cc";
      cc: MidiByte;
      value: MidiByte;
      channel?: MidiChannel;
    }
  | {
      type: "note";
      note: MidiByte;
      velocity: MidiByte;
      channel?: MidiChannel;
    }
  | {
      type: "pc";
      program: MidiByte;
      channel?: MidiChannel;
    }
  | {
      type: "pc_inc" | "pc_dec";
      step?: number;
      channel?: MidiChannel;
    }
  | {
      type: "cc_inc" | "cc_dec";
      /**
       * Standard MIDI byte value (0-127).
       */
      cc?: number;
      /**
       * MIDI channel. Stored as 0-15, displayed as 1-16 in UI.
       */
      channel?: number;
      /**
       * Only with cc. How much the value moves per message.
       */
      cc_step?: number;
      /**
       * Standard MIDI byte value (0-127).
       */
      cc_min?: number;
      /**
       * Standard MIDI byte value (0-127).
       */
      cc_max?: number;
      /**
       * Only with cc. Past a bound, wrap to the other one (true) or stay at it (false).
       */
      cc_wrap?: boolean;
    }
  | {
      type: "page_inc" | "page_dec";
      /**
       * Number of pages to advance (page_inc) or retreat (page_dec). Wraps at the ends.
       */
      page_step?: number;
    }
  | {
      type: "page_jump";
      /**
       * Absolute target page index (0-based). Clamped to a valid page.
       */
      page?: number;
    }
  | {
      type: "hid";
      action?: HidAction;
      /**
       * HID key name (see hid_key field on ButtonConfig for valid values).
       */
      key?: string;
      modifier?: HidModifier;
      delay_ms?: number;
    };
/**
 * MIDI channel. Stored as 0-15, displayed as 1-16 in UI.
 */
export type MidiChannel = number;
/**
 * Extra messages sent right after the button's own message when it turns on: every press for flash/select/page/cc_inc/cc_dec buttons, the press that turns a toggle on, the press of a momentary. Same message shape as a keytimes entry's down/up; a cc_inc/cc_dec here must set its own cc. Ignored on mode='keytimes' — put messages in the cycle entries.
 */
export type MessagesOn = KeytimesMessage[];
/**
 * Extra messages sent right after the button's own message when it turns off: the press that turns a toggle off, or the release of a momentary. Not used by flash/select/page/cc_inc/cc_dec buttons, or by HID momentary (those never turn off). Same message shape as messages_on.
 */
export type MessagesOff = KeytimesMessage[];
/**
 * Short-press cycle entries. Only valid when mode='keytimes'. Each entry can fire messages on down (short_down event), up (short_up event), and carries optional color/dim/label.
 */
export type Short = KeytimesEntry[];
/**
 * Long-press cycle entries. Only valid when mode='keytimes'. Independent counter from short. Each entry can fire messages on down (long_down event, when threshold reached) and up (long_up event, on release after threshold).
 */
export type Long = KeytimesEntry[];

/**
 * Configuration for Paint Audio MIDI Captain MAX custom firmware. This schema is the single source of truth for the config format — TypeScript types are generated from it, Rust structs are validated against it, and Python firmware uses it as reference. Note: the title field drives the generated TypeScript interface name, so keep it short and stable.
 */
export interface MIDICaptainConfig {
  /**
   * The config's name, for the editor and config file. Stays with the config when its file is renamed or it's saved to a device. Not used by the firmware.
   */
  name?: string;
  /**
   * The config's own version, as typed by the user ("3", "1.2"). Not the firmware or editor version. Not used by the firmware.
   */
  version?: string;
  /**
   * Device model. Determines button count and feature availability (encoder/expression are STD10-only).
   */
  device?: "std10" | "mini6" | "nano4" | "duo2" | "one1";
  /**
   * Default MIDI channel for all components. Stored as 0-15, displayed as 1-16 in UI.
   */
  global_channel?: number;
  /**
   * USB drive volume label. FAT32 compatible: uppercase alphanumeric + underscore, max 11 chars.
   */
  usb_drive_name?: string;
  /**
   * When true, USB drive mounts on every boot. When false (default), requires holding Switch 1 during boot.
   */
  dev_mode?: boolean;
  /**
   * Ordered list of pages (banks). Each page is a full control-surface snapshot (buttons + optional encoder/expression). The device renders one page at a time; switch the active page on-device or via the editor. Must contain 1-20 pages — the lower bound and the RAM-validated cap of 20 are enforced by the firmware/editor validators (not as schema minItems/maxItems, which would generate an unwieldy tuple type).
   */
  pages: Page[];
  /**
   * Index of the page rendered at boot (0-based). Clamped to a valid index at load time; out-of-range values do not crash the device.
   */
  active_page?: number;
  display?: DisplayConfig1;
  /**
   * Global default long-press threshold in milliseconds for keytimes-mode buttons. Per-button overrides allowed via the button's long_press_threshold_ms field.
   */
  long_press_threshold_ms?: number;
  /**
   * MIDI Thru: forward messages received on USB MIDI to the 5-pin DIN output (cross-thru). Default true.
   */
  midi_thru_usb_to_din?: boolean;
  /**
   * MIDI Thru: forward messages received on the 5-pin DIN MIDI input to the USB MIDI output (cross-thru). Default true.
   */
  midi_thru_din_to_usb?: boolean;
  /**
   * MIDI Thru: forward messages received on the 5-pin DIN input to the 5-pin DIN output (classic MIDI THRU pass-through, for daisy-chaining controllers downstream). Default true.
   */
  midi_thru_din_to_din?: boolean;
  /**
   * MIDI Thru: echo messages received on USB MIDI back to the USB output (host loopback). Default false; enabling can cause duplicate notes or feedback when the DAW has MIDI echo enabled.
   */
  midi_thru_usb_to_usb?: boolean;
  /**
   * MIDI routing: send this pedal's own button/encoder/expression messages to the USB MIDI output. Default true.
   */
  midi_local_to_usb?: boolean;
  /**
   * MIDI routing: send this pedal's own button/encoder/expression messages to the 5-pin DIN output. Default true. Turn off on the device that closes a MIDI ring, so its own messages don't travel the ring and arrive back at its own input as duplicates.
   */
  midi_local_to_din?: boolean;
  /**
   * MIDI routing: act on messages received on USB MIDI (button matching, select-group tracking). Default true; turning it off makes the USB input forward-only.
   */
  midi_usb_to_local?: boolean;
  /**
   * MIDI routing: act on messages received on the 5-pin DIN input (button matching, select-group tracking). Default true; turning it off makes the DIN input forward-only, which prevents double-processing on the device that closes a MIDI ring.
   */
  midi_din_to_local?: boolean;
  page_control?: PageControl;
}
/**
 * One page (bank): a full control-surface snapshot. The device renders one page at a time.
 */
export interface Page {
  /**
   * Optional human-readable page label for the editor and config file. Not shown on the device LCD; not used by firmware routing.
   */
  name?: string;
  /**
   * Button configurations for this page. Array length must match device type: std10=10, mini6=6, nano4=4, duo2=2, one1=1.
   */
  buttons: ButtonConfig[];
  encoder?: EncoderConfig;
  expression?: ExpressionPedals;
  /**
   * MIDI channel. Stored as 0-15, displayed as 1-16 in UI.
   */
  global_channel?: number;
  display?: DisplayConfig;
}
export interface ButtonConfig {
  /**
   * Display label. Max 6 chars, alphanumeric + space + hyphen.
   */
  label: string;
  /**
   * LED color for this button.
   */
  color: "red" | "green" | "blue" | "yellow" | "cyan" | "magenta" | "orange" | "purple" | "white";
  /**
   * MIDI message type. Determines which fields apply. Default: 'cc'.
   */
  type?:
    | "cc"
    | "note"
    | "pc"
    | "pc_inc"
    | "pc_dec"
    | "cc_inc"
    | "cc_dec"
    | "hid"
    | "page_inc"
    | "page_dec"
    | "page_jump";
  /**
   * Button behavior. 'toggle' = latching LED on/off, 'momentary' = LED on while held, 'flash' = brief LED flash on press (PC types only, default for PC types), 'select' = radio-group exclusivity (PC and CC only, requires select_group). Default for CC/Note/HID: 'toggle'.
   */
  mode?: "toggle" | "momentary" | "flash" | "select" | "keytimes";
  /**
   * Radio-group identifier. Required when mode='select'. Pressing a select-mode button activates it and deactivates all sibling buttons sharing the same select_group. PC and CC types only.
   */
  select_group?: string;
  /**
   * Behavior when re-pressing the already-active select-group member. Default: 'resend'.
   */
  select_repress?: "resend" | "nothing" | "deselect";
  /**
   * LED behavior when button is off. Default: 'dim'.
   */
  off_mode?: "dim" | "off";
  /**
   * Distinct LED color for the off state (e.g. green when on, blue when off). Overrides off_mode: when set, the off state renders this color at full brightness instead of a dimmed/extinguished 'color'. Omit for the off_mode behavior. Ignored on mode='keytimes' buttons — their cycle entries own the LED.
   */
  off_color?: "red" | "green" | "blue" | "yellow" | "cyan" | "magenta" | "orange" | "purple" | "white";
  led_on?: LedOn;
  led_off?: LedOff;
  /**
   * Per-button MIDI channel override. Inherits global_channel if omitted.
   */
  channel?: number;
  /**
   * CC number. Used when type='cc', 'cc_inc' or 'cc_dec' (and by keytimes-mode buttons whose entries fire cc_inc/cc_dec). Default: 20 + button index.
   */
  cc?: number;
  /**
   * STEP mode: how much the shared CC value moves per press. Used when type='cc_inc' or 'cc_dec' and cc_slots is absent. Default: 1.
   */
  cc_step?: number;
  /**
   * SLOT mode: divide cc_min..cc_max into this many equal slots; each press moves one slot and sends the value in the middle of the slot. Present = SLOT mode (cc_step is ignored). Absent = STEP mode. Used when type='cc_inc' or 'cc_dec'.
   */
  cc_slots?: number;
  /**
   * Lower bound of the shared CC value range. Used when type='cc_inc' or 'cc_dec'. Default: 0. Must be < cc_max.
   */
  cc_min?: number;
  /**
   * Upper bound of the shared CC value range. Used when type='cc_inc' or 'cc_dec'. Default: 127. Must be > cc_min.
   */
  cc_max?: number;
  /**
   * When true (default), stepping past cc_max lands on cc_min and stepping below cc_min lands on cc_max. When false, the value clamps at the bound and that bound is sent. Used when type='cc_inc' or 'cc_dec'.
   */
  cc_wrap?: boolean;
  /**
   * Starting value of the shared CC value at boot (before any press or incoming CC). Must be within cc_min..cc_max. Default: cc_min. Used when type='cc_inc' or 'cc_dec'.
   */
  cc_initial?: number;
  cc_slot_colors?: CcSlotColors;
  cc_slot_names?: CcSlotNames;
  /**
   * CC value sent when button is pressed (ON). Default: 127.
   */
  cc_on?: number;
  /**
   * CC value sent when button is released (OFF). Default: 0.
   */
  cc_off?: number;
  /**
   * CC number this button LISTENS on, when it differs from the one it sends. Use when the host exposes a command input and a separate state output (e.g. a looper's play/stop trigger vs. its is-playing indicator): the button sends on 'cc' and takes its LED/state from this CC instead. Setting it makes the LED host-owned — local presses still send MIDI but no longer repaint the LED, so foot and host can't fight over it. Matched on the button's 'channel', against the same cc_on/cc_off values. type='cc' only; not available on cc_inc/cc_dec (their shared value is keyed by 'cc'). For mode='keytimes' use short_cc_receive / long_cc_receive.
   */
  cc_receive?: number;
  /**
   * MIDI note number. Used when type='note'. Default: 60 (Middle C).
   */
  note?: number;
  /**
   * Note velocity when pressed. Used when type='note'. Default: 127.
   */
  velocity_on?: number;
  /**
   * Note velocity when released (Note Off). Used when type='note'. Default: 0.
   */
  velocity_off?: number;
  /**
   * Program number. Used when type='pc'. Default: 0.
   */
  program?: number;
  /**
   * Step size for program change increment/decrement. Used when type='pc_inc' or 'pc_dec'.
   */
  pc_step?: number;
  /**
   * Number of pages to advance/retreat. Used when type='page_inc' or 'page_dec'. Wraps at the ends.
   */
  page_step?: number;
  /**
   * Absolute target page index (0-based). Used when type='page_jump'. Clamped to a valid page.
   */
  page?: number;
  /**
   * LED flash duration in milliseconds. Used when type is PC and mode is 'flash', and by cc_inc/cc_dec in STEP mode (the LED flashes on every press).
   */
  flash_ms?: number;
  /**
   * DEPRECATED on toggle/momentary/flash/select modes (firmware accepts with a deprecation warning at boot; will be removed in v3.0). Forbidden on mode='keytimes' — use short[]/long[] arrays instead.
   */
  keytimes?: number;
  states?: States;
  messages_on?: MessagesOn;
  messages_off?: MessagesOff;
  short?: Short;
  long?: Long;
  /**
   * Standard MIDI byte value (0-127).
   */
  short_cc_receive?: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  long_cc_receive?: number;
  /**
   * Per-button long-press threshold override in milliseconds. Only meaningful when mode='keytimes'. Falls back to top-level long_press_threshold_ms (default 500).
   */
  long_press_threshold_ms?: number;
  /**
   * Only meaningful when mode='keytimes'. When true, the long-press color is used instead of the short-press color; short presses still send their messages as expected (a short 'off' step still turns the LED off). Default false: last-press-wins, so the LED color follows whichever timing class fired most recently (matches the label rule, #157).
   */
  long_overlay?: boolean;
  /**
   * 'send' = press+release, 'press' = hold key, 'release' = release key(s), 'delay' = pause execution.
   */
  hid_action?: "send" | "press" | "release" | "delay";
  /**
   * Key name for HID action. Used when type='hid'. Valid values: A-Z, 0-9, F1-F12, Mouse_L, Mouse_R, Space, Esc, Caps, Right, Left, Up, Down, End, Del, PageUp, PageDown, Enter, Pause, Table, BackSpace, Home, Ins, PrintS, all (for release-all).
   */
  hid_key?: string;
  /**
   * Modifier key held during the HID action. 'option' is macOS Alt; 'windows' is the Windows/Meta key.
   */
  hid_modifier?: "ctrl" | "shift" | "alt" | "option" | "windows";
  /**
   * Delay duration in milliseconds. Used when type='hid' and hid_action='delay'.
   */
  hid_delay_ms?: number;
}
/**
 * Per-LED colors and animation for the on state (including a flash-mode press). Without pixels, all three LEDs show 'color'. Ignored on mode='keytimes' buttons (use each entry's 'led') and on cc_inc/cc_dec SLOT buttons (the slot colors own the LED).
 */
export interface LedOn {
  /**
   * Color of each of the switch's three LEDs, in strip order (e.g. ["red", "white", "green"]). 'off' leaves that LED dark. Rendered at full brightness.
   *
   * @minItems 3
   * @maxItems 3
   */
  pixels?: [CycleEntryColor, CycleEntryColor, CycleEntryColor];
  /**
   * Animation for this state. Default: 'solid'.
   */
  animation?: "solid" | "flash" | "spin" | "spin_ccw";
  /**
   * Animation step in milliseconds: the on (and off) time for 'flash', the time per position for 'spin'. Ignored for 'solid'. Default: 250.
   */
  speed_ms?: number;
}
/**
 * Per-LED colors and animation for the off state. Pixels render at full brightness and replace off_color / off_mode. Without pixels, the usual off look is used: off_color, else led_on's pixels (or 'color') dimmed or extinguished per off_mode. Same exclusions as led_on.
 */
export interface LedOff {
  /**
   * Color of each of the switch's three LEDs, in strip order (e.g. ["red", "white", "green"]). 'off' leaves that LED dark. Rendered at full brightness.
   *
   * @minItems 3
   * @maxItems 3
   */
  pixels?: [CycleEntryColor, CycleEntryColor, CycleEntryColor];
  /**
   * Animation for this state. Default: 'solid'.
   */
  animation?: "solid" | "flash" | "spin" | "spin_ccw";
  /**
   * Animation step in milliseconds: the on (and off) time for 'flash', the time per position for 'spin'. Ignored for 'solid'. Default: 250.
   */
  speed_ms?: number;
}
/**
 * Per-state overrides applied when cycling through keytimes. All fields optional — only specified fields override the base button config.
 */
export interface StateOverride {
  cc?: MidiByte;
  cc_on?: MidiByte;
  cc_off?: MidiByte;
  note?: MidiByte;
  velocity_on?: MidiByte;
  velocity_off?: MidiByte;
  program?: MidiByte;
  pc_step?: number;
  color?: ButtonColor;
  label?: string;
  hid_action?: HidAction;
  /**
   * Key name override for this keytime state.
   */
  hid_key?: string;
  hid_modifier?: HidModifier;
  hid_delay_ms?: number;
}
/**
 * One entry in a keytimes-mode cycle (short or long). Optional down/up message arrays plus color/dim/label per entry.
 */
export interface KeytimesEntry {
  /**
   * Messages fired when this entry's down event triggers (short_down for short cycle, long_down for long cycle). Strict array; any number of messages, sent in order.
   */
  down?: KeytimesMessage[];
  /**
   * Messages fired when this entry's up event triggers (short_up for short cycle, long_up for long cycle). Strict array; see down.
   */
  up?: KeytimesMessage[];
  /**
   * Color for a keytimes cycle entry. 'off' explicitly means LED dark; missing ('(inherit)' in the editor) means no override — the LED falls back to the button-level 'color' field for this entry.
   */
  color?: "red" | "green" | "blue" | "yellow" | "cyan" | "magenta" | "orange" | "purple" | "white" | "off";
  /**
   * When true, the resolved color is rendered at reduced brightness (15% of full via dim_color()).
   */
  dim?: boolean;
  /**
   * Optional display label override for this cycle position. Missing or empty inherits the button-level label.
   */
  label?: string;
  /**
   * Standard MIDI byte value (0-127).
   */
  rx_value?: number;
  led?: LedStyle;
}
/**
 * Per-LED colors and animation while this entry owns the LED. Follows the same short/long precedence as 'color' (an entry with pixels counts as setting a color). 'dim' applies to the pixels too. A short entry whose color is 'off' still turns the LEDs off.
 */
export interface LedStyle {
  /**
   * Color of each of the switch's three LEDs, in strip order (e.g. ["red", "white", "green"]). 'off' leaves that LED dark. Rendered at full brightness.
   *
   * @minItems 3
   * @maxItems 3
   */
  pixels?: [CycleEntryColor, CycleEntryColor, CycleEntryColor];
  /**
   * Animation for this state. Default: 'solid'.
   */
  animation?: "solid" | "flash" | "spin" | "spin_ccw";
  /**
   * Animation step in milliseconds: the on (and off) time for 'flash', the time per position for 'spin'. Ignored for 'solid'. Default: 250.
   */
  speed_ms?: number;
}
/**
 * Per-page rotary encoder configuration. Only supported on STD10.
 */
export interface EncoderConfig {
  /**
   * Enable/disable rotary encoder.
   */
  enabled: boolean;
  /**
   * Standard MIDI byte value (0-127).
   */
  cc: number;
  /**
   * Display label. Max 8 chars.
   */
  label: string;
  /**
   * Standard MIDI byte value (0-127).
   */
  min?: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  max?: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  initial?: number;
  /**
   * Number of discrete steps. null = continuous rotation.
   */
  steps?: number | null;
  /**
   * MIDI channel. Stored as 0-15, displayed as 1-16 in UI.
   */
  channel?: number;
  push?: EncoderPush;
}
/**
 * Encoder push button configuration.
 */
export interface EncoderPush {
  /**
   * Enable/disable encoder push button.
   */
  enabled: boolean;
  /**
   * Name for the push button. Max 8 chars.
   */
  label: string;
  /**
   * Optional: the push has no LED. Kept for parity with ButtonConfig.
   */
  color?: "red" | "green" | "blue" | "yellow" | "cyan" | "magenta" | "orange" | "purple" | "white";
  /**
   * Same as a button's mode, except a CC push (type 'cc' or no type) defaults to 'momentary'.
   */
  mode?: "toggle" | "momentary" | "flash" | "select" | "keytimes";
  /**
   * MIDI message type. Determines which fields apply. Default: 'cc'.
   */
  type?:
    | "cc"
    | "note"
    | "pc"
    | "pc_inc"
    | "pc_dec"
    | "cc_inc"
    | "cc_dec"
    | "hid"
    | "page_inc"
    | "page_dec"
    | "page_jump";
  /**
   * Radio-group identifier. Required when mode='select'. Pressing a select-mode button activates it and deactivates all sibling buttons sharing the same select_group. PC and CC types only.
   */
  select_group?: string;
  /**
   * Behavior when re-pressing the already-active select-group member. Default: 'resend'.
   */
  select_repress?: "resend" | "nothing" | "deselect";
  /**
   * LED behavior when button is off. Default: 'dim'.
   */
  off_mode?: "dim" | "off";
  /**
   * Distinct LED color for the off state (e.g. green when on, blue when off). Overrides off_mode: when set, the off state renders this color at full brightness instead of a dimmed/extinguished 'color'. Omit for the off_mode behavior. Ignored on mode='keytimes' buttons — their cycle entries own the LED.
   */
  off_color?: "red" | "green" | "blue" | "yellow" | "cyan" | "magenta" | "orange" | "purple" | "white";
  led_on?: LedOn;
  led_off?: LedOff;
  /**
   * Per-button MIDI channel override. Inherits global_channel if omitted.
   */
  channel?: number;
  /**
   * CC number. Used when type='cc', 'cc_inc' or 'cc_dec' (and by keytimes-mode buttons whose entries fire cc_inc/cc_dec). Default: 20 + button index.
   */
  cc?: number;
  /**
   * STEP mode: how much the shared CC value moves per press. Used when type='cc_inc' or 'cc_dec' and cc_slots is absent. Default: 1.
   */
  cc_step?: number;
  /**
   * SLOT mode: divide cc_min..cc_max into this many equal slots; each press moves one slot and sends the value in the middle of the slot. Present = SLOT mode (cc_step is ignored). Absent = STEP mode. Used when type='cc_inc' or 'cc_dec'.
   */
  cc_slots?: number;
  /**
   * Lower bound of the shared CC value range. Used when type='cc_inc' or 'cc_dec'. Default: 0. Must be < cc_max.
   */
  cc_min?: number;
  /**
   * Upper bound of the shared CC value range. Used when type='cc_inc' or 'cc_dec'. Default: 127. Must be > cc_min.
   */
  cc_max?: number;
  /**
   * When true (default), stepping past cc_max lands on cc_min and stepping below cc_min lands on cc_max. When false, the value clamps at the bound and that bound is sent. Used when type='cc_inc' or 'cc_dec'.
   */
  cc_wrap?: boolean;
  /**
   * Starting value of the shared CC value at boot (before any press or incoming CC). Must be within cc_min..cc_max. Default: cc_min. Used when type='cc_inc' or 'cc_dec'.
   */
  cc_initial?: number;
  cc_slot_colors?: CcSlotColors;
  cc_slot_names?: CcSlotNames;
  /**
   * CC value sent when button is pressed (ON). Default: 127.
   */
  cc_on?: number;
  /**
   * CC value sent when button is released (OFF). Default: 0.
   */
  cc_off?: number;
  /**
   * CC number this button LISTENS on, when it differs from the one it sends. Use when the host exposes a command input and a separate state output (e.g. a looper's play/stop trigger vs. its is-playing indicator): the button sends on 'cc' and takes its LED/state from this CC instead. Setting it makes the LED host-owned — local presses still send MIDI but no longer repaint the LED, so foot and host can't fight over it. Matched on the button's 'channel', against the same cc_on/cc_off values. type='cc' only; not available on cc_inc/cc_dec (their shared value is keyed by 'cc'). For mode='keytimes' use short_cc_receive / long_cc_receive.
   */
  cc_receive?: number;
  /**
   * MIDI note number. Used when type='note'. Default: 60 (Middle C).
   */
  note?: number;
  /**
   * Note velocity when pressed. Used when type='note'. Default: 127.
   */
  velocity_on?: number;
  /**
   * Note velocity when released (Note Off). Used when type='note'. Default: 0.
   */
  velocity_off?: number;
  /**
   * Program number. Used when type='pc'. Default: 0.
   */
  program?: number;
  /**
   * Step size for program change increment/decrement. Used when type='pc_inc' or 'pc_dec'.
   */
  pc_step?: number;
  /**
   * Number of pages to advance/retreat. Used when type='page_inc' or 'page_dec'. Wraps at the ends.
   */
  page_step?: number;
  /**
   * Absolute target page index (0-based). Used when type='page_jump'. Clamped to a valid page.
   */
  page?: number;
  /**
   * LED flash duration in milliseconds. Used when type is PC and mode is 'flash', and by cc_inc/cc_dec in STEP mode (the LED flashes on every press).
   */
  flash_ms?: number;
  /**
   * DEPRECATED on toggle/momentary/flash/select modes (firmware accepts with a deprecation warning at boot; will be removed in v3.0). Forbidden on mode='keytimes' — use short[]/long[] arrays instead.
   */
  keytimes?: number;
  states?: States;
  messages_on?: MessagesOn;
  messages_off?: MessagesOff;
  short?: Short;
  long?: Long;
  /**
   * Standard MIDI byte value (0-127).
   */
  short_cc_receive?: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  long_cc_receive?: number;
  /**
   * Per-button long-press threshold override in milliseconds. Only meaningful when mode='keytimes'. Falls back to top-level long_press_threshold_ms (default 500).
   */
  long_press_threshold_ms?: number;
  /**
   * Only meaningful when mode='keytimes'. When true, the long-press color is used instead of the short-press color; short presses still send their messages as expected (a short 'off' step still turns the LED off). Default false: last-press-wins, so the LED color follows whichever timing class fired most recently (matches the label rule, #157).
   */
  long_overlay?: boolean;
  /**
   * 'send' = press+release, 'press' = hold key, 'release' = release key(s), 'delay' = pause execution.
   */
  hid_action?: "send" | "press" | "release" | "delay";
  /**
   * Key name for HID action. Used when type='hid'. Valid values: A-Z, 0-9, F1-F12, Mouse_L, Mouse_R, Space, Esc, Caps, Right, Left, Up, Down, End, Del, PageUp, PageDown, Enter, Pause, Table, BackSpace, Home, Ins, PrintS, all (for release-all).
   */
  hid_key?: string;
  /**
   * Modifier key held during the HID action. 'option' is macOS Alt; 'windows' is the Windows/Meta key.
   */
  hid_modifier?: "ctrl" | "shift" | "alt" | "option" | "windows";
  /**
   * Delay duration in milliseconds. Used when type='hid' and hid_action='delay'.
   */
  hid_delay_ms?: number;
}
/**
 * Per-page expression pedal configurations. Only supported on STD10.
 */
export interface ExpressionPedals {
  exp1: ExpressionConfig;
  exp2: ExpressionConfig;
}
export interface ExpressionConfig {
  /**
   * Enable/disable this expression pedal. Off when a page has no expression block: an empty jack floats and would send a stream of CCs (#160).
   */
  enabled: boolean;
  /**
   * Standard MIDI byte value (0-127).
   */
  cc: number;
  /**
   * Display label. Max 8 chars.
   */
  label: string;
  /**
   * Standard MIDI byte value (0-127).
   */
  min?: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  max?: number;
  /**
   * Sweep direction. Default: 'normal'.
   */
  polarity?: "normal" | "inverted";
  /**
   * Standard MIDI byte value (0-127).
   */
  threshold?: number;
  /**
   * MIDI channel. Stored as 0-15, displayed as 1-16 in UI.
   */
  channel?: number;
}
/**
 * Optional per-page override of the device-wide display settings. Resolution lands in a later phase; carried but inert for now.
 */
export interface DisplayConfig {
  /**
   * Button label text size.
   */
  button_text_size?: "small" | "medium" | "large";
  /**
   * Status display text size.
   */
  status_text_size?: "small" | "medium" | "large";
  /**
   * Expression pedal text size.
   */
  expression_text_size?: "small" | "medium" | "large";
  /**
   * How a button's screen label shows its off state. 'dim' = dimmed label, 'none' = label always lit (never changes with state), 'invert' = on shows dark text on a filled box, off shows the plain lit label.
   */
  label_off_mode?: "dim" | "none" | "invert";
}
/**
 * Display and text rendering settings.
 */
export interface DisplayConfig1 {
  /**
   * Button label text size.
   */
  button_text_size?: "small" | "medium" | "large";
  /**
   * Status display text size.
   */
  status_text_size?: "small" | "medium" | "large";
  /**
   * Expression pedal text size.
   */
  expression_text_size?: "small" | "medium" | "large";
  /**
   * How a button's screen label shows its off state. 'dim' = dimmed label, 'none' = label always lit (never changes with state), 'invert' = on shows dark text on a filled box, off shows the plain lit label.
   */
  label_off_mode?: "dim" | "none" | "invert";
}
/**
 * Device-level: let an inbound MIDI Control Change switch the active page (jump/inc/dec). Absent or enabled=false means no inbound CC affects pages.
 */
export interface PageControl {
  /**
   * Enable/disable the whole block.
   */
  enabled?: boolean;
  /**
   * MIDI channel filter shared by all 3 slots. null = any channel; int = that channel only.
   */
  channel?: number | null;
  jump?: PageControlJump;
  inc?: PageControlStep;
  dec?: PageControlStep1;
}
/**
 * Absolute page jump slot. Omitted = disabled.
 */
export interface PageControlJump {
  /**
   * Standard MIDI byte value (0-127).
   */
  cc: number;
}
/**
 * Page advance (wrap) slot. Omitted = disabled.
 */
export interface PageControlStep {
  /**
   * Standard MIDI byte value (0-127).
   */
  cc: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  value?: number;
  /**
   * Number of pages to advance/retreat. Wraps at the ends.
   */
  page_step?: number;
}
/**
 * Page retreat (wrap) slot. Omitted = disabled.
 */
export interface PageControlStep1 {
  /**
   * Standard MIDI byte value (0-127).
   */
  cc: number;
  /**
   * Standard MIDI byte value (0-127).
   */
  value?: number;
  /**
   * Number of pages to advance/retreat. Wraps at the ends.
   */
  page_step?: number;
}
