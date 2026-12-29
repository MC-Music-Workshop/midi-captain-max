//! MIDI Captain configuration types and validation
//!
//! Matches the JSON schema used by the CircuitPython firmware.

use serde::{Deserialize, Serialize};

/// Valid button colors
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum ButtonColor {
    Red,
    Green,
    Blue,
    Yellow,
    Cyan,
    Magenta,
    Orange,
    Purple,
    #[default]
    White,
}

/// Button trigger mode
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum ButtonMode {
    #[default]
    Toggle,
    Momentary,
    Flash,
    Select,
    /// Multi-state cycle with short/long press timing (#48). Carries its message data
    /// inside short[]/long[] KeytimesEntry arrays rather than at the button level.
    Keytimes,
}

/// Color for a keytimes-mode cycle entry. Includes "off" explicitly (LED dark)
/// in addition to the standard ButtonColor palette.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum CycleEntryColor {
    Red,
    Green,
    Blue,
    Yellow,
    Cyan,
    Magenta,
    Orange,
    Purple,
    White,
    Off,
}

/// How a switch's three LEDs move (`LedStyle.animation`).
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum LedAnimation {
    #[default]
    Solid,
    Flash,
    Spin,
    #[serde(rename = "spin_ccw")]
    SpinCcw,
}

/// Per-LED colors and animation for one switch state (`led_on` / `led_off` on a
/// button, `led` on a keytimes entry). Every field is optional; without `pixels`
/// the state's usual color fills all three LEDs.
#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq)]
pub struct LedStyle {
    /// Exactly three colors (one per LED, strip order); length checked by `validate_led_style`.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pixels: Option<Vec<CycleEntryColor>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub animation: Option<LedAnimation>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub speed_ms: Option<u16>,
}

/// Behavior when re-pressing the already-active member of a select group.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum SelectRepress {
    #[default]
    Resend,
    Nothing,
    Deselect,
}

/// LED behavior when button is off
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum OffMode {
    #[default]
    Dim,
    Off,
}

/// Message type for a button
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "snake_case")]
pub enum MessageType {
    #[default]
    Cc,
    Note,
    Pc,
    PcInc,
    PcDec,
    /// Step a shared CC value (keyed by channel + cc) up/down (#11). Fields:
    /// cc, cc_step | cc_slots, cc_min, cc_max, cc_wrap, cc_initial, cc_slot_*.
    CcInc,
    CcDec,
    Hid,
    PageInc,
    PageDec,
    PageJump,
}

/// HID action for a button
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum HidAction {
    #[default]
    Send,
    Press,
    Release,
    Delay,
}

/// HID modifier key
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum HidModifier {
    Ctrl,
    Shift,
    Alt,
    Option,
    Windows,
}

/// Fields of a cc_inc/cc_dec message. Without `cc` it's direction-only (#11): the
/// button-level cc-step fields are used. With `cc`, it steps that CC by itself.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
pub struct CcStepMessage {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub channel: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_step: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_min: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_max: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_wrap: Option<bool>,
}

/// One MIDI/HID message fired from a keytimes-mode cycle entry's down or up slot,
/// or a button's messages_on/messages_off. Discriminated by the `type` field (serde tagged union).
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum KeytimesMessage {
    Cc {
        cc: u8,
        value: u8,
        #[serde(skip_serializing_if = "Option::is_none")]
        channel: Option<u8>,
    },
    Note {
        note: u8,
        velocity: u8,
        #[serde(skip_serializing_if = "Option::is_none")]
        channel: Option<u8>,
    },
    Pc {
        program: u8,
        #[serde(skip_serializing_if = "Option::is_none")]
        channel: Option<u8>,
    },
    PcInc {
        #[serde(skip_serializing_if = "Option::is_none")]
        step: Option<u8>,
        #[serde(skip_serializing_if = "Option::is_none")]
        channel: Option<u8>,
    },
    PcDec {
        #[serde(skip_serializing_if = "Option::is_none")]
        step: Option<u8>,
        #[serde(skip_serializing_if = "Option::is_none")]
        channel: Option<u8>,
    },
    CcInc(CcStepMessage),
    CcDec(CcStepMessage),
    PageInc {
        #[serde(skip_serializing_if = "Option::is_none")]
        page_step: Option<u8>,
    },
    PageDec {
        #[serde(skip_serializing_if = "Option::is_none")]
        page_step: Option<u8>,
    },
    PageJump {
        #[serde(skip_serializing_if = "Option::is_none")]
        page: Option<u8>,
    },
    Hid {
        #[serde(skip_serializing_if = "Option::is_none")]
        action: Option<HidAction>,
        #[serde(skip_serializing_if = "Option::is_none")]
        key: Option<String>,
        #[serde(skip_serializing_if = "Option::is_none")]
        modifier: Option<HidModifier>,
        #[serde(skip_serializing_if = "Option::is_none")]
        delay_ms: Option<u16>,
    },
}

/// One entry in a keytimes-mode cycle (short or long). Optional down/up message
/// arrays plus color/dim/label per entry.
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct KeytimesEntry {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub down: Option<Vec<KeytimesMessage>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub up: Option<Vec<KeytimesMessage>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub color: Option<CycleEntryColor>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dim: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    /// Incoming value on the cycle's short_cc_receive/long_cc_receive CC that
    /// selects this entry (#200). Entries without it can't be reached from MIDI.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rx_value: Option<u8>,
    /// Per-LED colors / animation while this entry owns the LED.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub led: Option<LedStyle>,
}

/// Per-state overrides for keytimes cycling
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct StateOverride {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_on: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_off: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub velocity_on: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub velocity_off: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub program: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pc_step: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub color: Option<ButtonColor>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label: Option<String>,
    // HID override fields
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_action: Option<HidAction>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_key: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_modifier: Option<HidModifier>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_delay_ms: Option<u16>,
}

/// Button configuration
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ButtonConfig {
    pub label: String,
    /// Required on footswitches by the schema; optional on the encoder push (no LED).
    /// Defaults to white, same as the firmware.
    #[serde(default)]
    pub color: ButtonColor,
    #[serde(rename = "type", default, skip_serializing_if = "is_default_message_type")]
    pub message_type: MessageType,
    #[serde(default)]
    pub mode: ButtonMode,
    #[serde(default, skip_serializing_if = "is_default_off_mode")]
    pub off_mode: OffMode,
    /// Distinct off-state color. When set it overrides `off_mode`.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub off_color: Option<ButtonColor>,
    /// Per-LED colors / animation for the on and off states. Ignored by the firmware
    /// on keytimes buttons and cc_inc/cc_dec SLOT buttons.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub led_on: Option<LedStyle>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub led_off: Option<LedStyle>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub channel: Option<u8>,
    // CC fields
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_on: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_off: Option<u8>,
    /// CC this button listens on, when it differs from the one it sends.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_receive: Option<u8>,
    // Note fields
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub velocity_on: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub velocity_off: Option<u8>,
    // PC fields
    #[serde(skip_serializing_if = "Option::is_none")]
    pub program: Option<u8>,
    // PC inc/dec fields
    #[serde(skip_serializing_if = "Option::is_none")]
    pub pc_step: Option<u8>,
    // CC inc/dec fields (#11): type="cc_inc"/"cc_dec", or a keytimes button whose
    // entries fire cc_inc/cc_dec. cc_slots present = SLOT mode (cc_step ignored).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_step: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_slots: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_min: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_max: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_wrap: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_initial: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_slot_colors: Option<Vec<ButtonColor>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cc_slot_names: Option<Vec<String>>,
    // Page-switch trigger fields (type="page_inc"/"page_dec"/"page_jump")
    #[serde(skip_serializing_if = "Option::is_none")]
    pub page_step: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub page: Option<u8>,
    // PC flash feedback (all PC types)
    #[serde(skip_serializing_if = "Option::is_none")]
    pub flash_ms: Option<u16>,
    // Select-mode (radio-group) fields, used when mode == "select" (PC and CC only)
    #[serde(skip_serializing_if = "Option::is_none")]
    pub select_group: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub select_repress: Option<SelectRepress>,
    // Keytimes cycling
    #[serde(skip_serializing_if = "Option::is_none")]
    pub keytimes: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub states: Option<Vec<StateOverride>>,
    // HID fields (type="hid")
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_action: Option<HidAction>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_key: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_modifier: Option<HidModifier>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hid_delay_ms: Option<u16>,
    // Extra messages sent after the button's own on/off message (non-keytimes modes)
    #[serde(skip_serializing_if = "Option::is_none")]
    pub messages_on: Option<Vec<KeytimesMessage>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub messages_off: Option<Vec<KeytimesMessage>>,
    // Keytimes-mode fields (#48) — only meaningful when mode == "keytimes"
    #[serde(skip_serializing_if = "Option::is_none")]
    pub short: Option<Vec<KeytimesEntry>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub long: Option<Vec<KeytimesEntry>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub long_press_threshold_ms: Option<u16>,
    // #157: latch the long color over short as a status indicator instead of the
    // default last-press-wins. Only meaningful when mode == "keytimes".
    #[serde(skip_serializing_if = "Option::is_none")]
    pub long_overlay: Option<bool>,
    // #200: CCs the short/long cycles listen on; an incoming value matching an
    // entry's rx_value moves the cycle there. Only meaningful when mode == "keytimes".
    #[serde(skip_serializing_if = "Option::is_none")]
    pub short_cc_receive: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub long_cc_receive: Option<u8>,
}

fn is_default_off_mode(mode: &OffMode) -> bool {
    *mode == OffMode::Dim
}

fn is_default_message_type(t: &MessageType) -> bool {
    *t == MessageType::Cc
}

/// Encoder push button: a full button (every ButtonConfig field) without an LED.
/// Label up to 8 chars, color optional; validated by `validate_button` like a footswitch.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EncoderPush {
    pub enabled: bool,
    #[serde(flatten)]
    pub button: ButtonConfig,
}

/// Rotary encoder configuration (STD10 only)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EncoderConfig {
    pub enabled: bool,
    pub cc: u8,
    pub label: String,
    #[serde(default)]
    pub min: u8,
    #[serde(default = "default_max")]
    pub max: u8,
    #[serde(default = "default_initial")]
    pub initial: u8,
    pub steps: Option<u8>,
    pub push: Option<EncoderPush>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub channel: Option<u8>,
}

fn default_max() -> u8 {
    127
}
fn default_initial() -> u8 {
    64
}

/// Expression pedal polarity
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
#[serde(rename_all = "lowercase")]
pub enum Polarity {
    #[default]
    Normal,
    Inverted,
}

/// Expression pedal configuration
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExpressionConfig {
    pub enabled: bool,
    pub cc: u8,
    pub label: String,
    #[serde(default)]
    pub min: u8,
    #[serde(default = "default_max")]
    pub max: u8,
    #[serde(default)]
    pub polarity: Polarity,
    #[serde(default = "default_threshold")]
    pub threshold: u8,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub channel: Option<u8>,
}

fn default_threshold() -> u8 {
    2
}

/// Expression pedals container
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExpressionPedals {
    pub exp1: ExpressionConfig,
    pub exp2: ExpressionConfig,
}

/// Device type
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "lowercase")]
pub enum DeviceType {
    #[default]
    Std10,
    Mini6,
    Nano4,
    Duo2,
    One1,
}

impl DeviceType {
    /// All supported device types, in a stable order.
    pub const ALL: &'static [DeviceType] = &[
        DeviceType::Std10,
        DeviceType::Mini6,
        DeviceType::Nano4,
        DeviceType::Duo2,
        DeviceType::One1,
    ];

    /// Parse the lowercase wire-format name used in `config.json`.
    /// Returns `None` for unknown device names — callers decide how strict to be.
    pub fn from_name(s: &str) -> Option<Self> {
        match s {
            "std10" => Some(DeviceType::Std10),
            "mini6" => Some(DeviceType::Mini6),
            "nano4" => Some(DeviceType::Nano4),
            "duo2" => Some(DeviceType::Duo2),
            "one1" => Some(DeviceType::One1),
            _ => None,
        }
    }

    /// Footswitches on this model: every page carries exactly this many buttons.
    pub fn button_count(self) -> usize {
        match self {
            DeviceType::Std10 => 10,
            DeviceType::Mini6 => 6,
            DeviceType::Nano4 => 4,
            DeviceType::Duo2 => 2,
            DeviceType::One1 => 1,
        }
    }
}

/// Display settings: text sizes and the button label off-state style
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DisplayConfig {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub button_text_size: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub status_text_size: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub expression_text_size: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub label_off_mode: Option<String>,
}

/// Jump slot: incoming CC value is the absolute target page index (0-based), clamped
/// to range.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PageControlJump {
    pub cc: u8,
}

/// Inc/dec slot: fires only when the incoming value equals `value` (a trigger gate,
/// not a page number); moves the active page by page_step and wraps.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PageControlStep {
    pub cc: u8,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub value: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub page_step: Option<u8>,
}

/// MIDI-IN CC page control (device-level, #15 P3b): let an inbound Control Change
/// switch the active page. Checked jump -> inc -> dec, first match wins.
/// `channel: None` means any channel.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PageControl {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enabled: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub channel: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub jump: Option<PageControlJump>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub inc: Option<PageControlStep>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dec: Option<PageControlStep>,
}

/// One page (bank): a full control-surface snapshot. The device renders one
/// page at a time. Buttons are required; encoder/expression are per-page and
/// STD10-only. `global_channel`/`display` are optional per-page overrides,
/// carried but inert until a later phase wires their resolution.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Page {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    pub buttons: Vec<ButtonConfig>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub encoder: Option<EncoderConfig>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub expression: Option<ExpressionPedals>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub global_channel: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub display: Option<DisplayConfig>,
}

/// Complete MIDI Captain configuration
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MidiCaptainConfig {
    /// The config's name and its own version, both typed by the user. Editor-only.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub version: Option<String>,
    #[serde(default)]
    pub device: DeviceType,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub global_channel: Option<u8>,
    /// Custom USB volume label (max 11 chars, alphanumeric + underscore).
    /// Applied by boot.py via storage.remount() when the drive is enabled.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub usb_drive_name: Option<String>,
    /// Development mode: when true the USB drive always mounts on boot without
    /// needing to hold Switch 1.  Defaults to false (performance mode).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dev_mode: Option<bool>,
    /// MIDI Thru: USB input -> 5-pin DIN output (cross-thru). Default: true.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_thru_usb_to_din: Option<bool>,
    /// MIDI Thru: 5-pin DIN input -> USB output (cross-thru). Default: true.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_thru_din_to_usb: Option<bool>,
    /// MIDI Thru: 5-pin DIN input -> 5-pin DIN output (classic MIDI THRU
    /// pass-through for daisy-chaining controllers downstream). Default: true.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_thru_din_to_din: Option<bool>,
    /// MIDI Thru: USB input -> USB output (host loopback). Default: false —
    /// enabling can cause duplicate notes or feedback when the DAW also has
    /// MIDI echo enabled.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_thru_usb_to_usb: Option<bool>,
    /// MIDI routing: this pedal's own messages -> USB output. Default: true.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_local_to_usb: Option<bool>,
    /// MIDI routing: this pedal's own messages -> 5-pin DIN output. Default:
    /// true. Turn off on the device that closes a MIDI ring, so its own
    /// messages don't travel the ring and reach the host twice.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_local_to_din: Option<bool>,
    /// MIDI routing: act on messages received on USB (button matching,
    /// select-group tracking). Default: true; false = forward-only input.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_usb_to_local: Option<bool>,
    /// MIDI routing: act on messages received on the 5-pin DIN input. Default:
    /// true; false = forward-only input, which stops the ring-closing device
    /// acting twice on a message the host already sent it over USB.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub midi_din_to_local: Option<bool>,
    /// Pages (banks). Each page is a full control-surface snapshot. Required;
    /// the migration converter guarantees at least one page for legacy configs.
    pub pages: Vec<Page>,
    /// Index of the page rendered at boot (0-based). Clamped to a valid index;
    /// out-of-range values never crash the device.
    #[serde(default)]
    pub active_page: u8,
    /// Device-wide default display settings (per-page override lives on Page).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub display: Option<DisplayConfig>,
    /// Global default long-press threshold in milliseconds for keytimes-mode buttons (#48).
    /// Per-button overrides allowed via ButtonConfig.long_press_threshold_ms.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub long_press_threshold_ms: Option<u16>,
    /// MIDI-IN CC page control (#15 P3b): let an inbound Control Change switch the
    /// active page. Absent or enabled=false means no inbound CC affects pages.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub page_control: Option<PageControl>,
}

impl MidiCaptainConfig {
    /// Validate the configuration
    pub fn validate(&self) -> Result<(), Vec<String>> {
        let mut errors = Vec::new();

        for (label, value, max) in [("name", &self.name, 40), ("version", &self.version, 16)] {
            if value.as_ref().is_some_and(|v| v.chars().count() > max) {
                errors.push(format!("Config {label} exceeds {max} characters"));
            }
        }

        // Validate global channel (0-15 internally, display as 1-16)
        if let Some(ch) = self.global_channel {
            if ch > 15 {
                errors.push(format!("Global channel value {} is invalid (must be 1-16, stored as 0-15)", ch + 1));
            }
        }

        // Validate global long-press threshold (50-5000ms per schema)
        if let Some(ms) = self.long_press_threshold_ms {
            if !(50..=5000).contains(&ms) {
                errors.push(format!("Global long_press_threshold_ms {} out of range (50-5000)", ms));
            }
        }

        // Pages count: 1-20. The lower bound is guaranteed by the migration
        // converter for legacy configs; the cap of 20 is a RAM-validated limit
        // for the RP2040 (single-file config must fit alongside MIDI buffers).
        if self.pages.is_empty() {
            errors.push("Config must contain at least one page".to_string());
        }
        if self.pages.len() > 20 {
            errors.push(format!("Too many pages: {} (max 20)", self.pages.len()));
        }

        // active_page must reference a real page.
        if !self.pages.is_empty() && (self.active_page as usize) >= self.pages.len() {
            errors.push(format!(
                "active_page {} out of range (0-{})",
                self.active_page,
                self.pages.len() - 1
            ));
        }

        // Expected button count per device — checked per page.
        let expected_buttons = self.device.button_count();

        for (p, page) in self.pages.iter().enumerate() {
            // Page-prefix for every message so errors point at the right bank.
            let pfx = format!("Page {}, ", p + 1);

            // Page name: editor-facing metadata; schema caps it at 24 chars.
            // chars().count() matches JSON Schema maxLength (code points, not bytes).
            if let Some(ref name) = page.name {
                if name.chars().count() > 24 {
                    errors.push(format!("{}page name '{}' exceeds 24 chars", pfx, name));
                }
            }

            // Per-page MIDI channel override (0-15 internally, displayed 1-16).
            // Absent = inherit the device-wide default (firmware resolves this, P2).
            if let Some(ch) = page.global_channel {
                if ch > 15 {
                    errors.push(format!("{}page channel value {} is invalid (must be 1-16, stored as 0-15)", pfx, ch + 1));
                }
            }

            if page.buttons.len() != expected_buttons {
                errors.push(format!(
                    "{}expected {} buttons for {:?}, found {}",
                    pfx, expected_buttons, self.device, page.buttons.len()
                ));
            }

            // Validate CC numbers (0-127) and button-specific fields
            for (i, button) in page.buttons.iter().enumerate() {
                validate_button(button, &format!("{}Button {}", pfx, i + 1), 6, self.pages.len(), &mut errors);
            }

            // Validate per-page encoder if present
            if let Some(ref enc) = page.encoder {
                // Only STD10 supports encoder
                if self.device != DeviceType::Std10 {
                    errors.push(format!("{}{:?} does not support encoder", pfx, self.device));
                }
                if enc.cc > 127 {
                    errors.push(format!("{}Encoder CC {} exceeds 127", pfx, enc.cc));
                }
                if enc.label.chars().count() > 8 {
                    errors.push(format!("{}Encoder label '{}' exceeds 8 chars", pfx, enc.label));
                }
                if enc.max < enc.min {
                    errors.push(format!("{}Encoder max ({}) must be >= min ({})", pfx, enc.max, enc.min));
                }
                if enc.initial < enc.min || enc.initial > enc.max {
                    errors.push(format!("{}Encoder initial ({}) must be between min ({}) and max ({})", pfx, enc.initial, enc.min, enc.max));
                }
                if let Some(ch) = enc.channel {
                    if ch > 15 {
                        errors.push(format!("{}Encoder channel {} is invalid (must be 1-16)", pfx, ch + 1));
                    }
                }
                // A disabled push is ignored by the firmware, so it can't block a save
                // (the editor doesn't validate it either).
                if let Some(push) = enc.push.as_ref().filter(|p| p.enabled) {
                    validate_button(&push.button, &format!("{}Encoder push", pfx), 8, self.pages.len(), &mut errors);
                }
            }

            // Validate per-page expression pedals if present
            if let Some(ref exp) = page.expression {
                // Only STD10 supports expression pedals
                if self.device != DeviceType::Std10 {
                    errors.push(format!("{}{:?} does not support expression pedals", pfx, self.device));
                }
                if exp.exp1.cc > 127 {
                    errors.push(format!("{}EXP1 CC {} exceeds 127", pfx, exp.exp1.cc));
                }
                if exp.exp1.label.chars().count() > 8 {
                    errors.push(format!("{}EXP1 label '{}' exceeds 8 chars", pfx, exp.exp1.label));
                }
                if exp.exp1.max < exp.exp1.min {
                    errors.push(format!("{}EXP1 max ({}) must be >= min ({})", pfx, exp.exp1.max, exp.exp1.min));
                }
                if let Some(ch) = exp.exp1.channel {
                    if ch > 15 {
                        errors.push(format!("{}EXP1 channel {} is invalid (must be 1-16)", pfx, ch + 1));
                    }
                }
                if exp.exp2.cc > 127 {
                    errors.push(format!("{}EXP2 CC {} exceeds 127", pfx, exp.exp2.cc));
                }
                if exp.exp2.label.chars().count() > 8 {
                    errors.push(format!("{}EXP2 label '{}' exceeds 8 chars", pfx, exp.exp2.label));
                }
                if exp.exp2.max < exp.exp2.min {
                    errors.push(format!("{}EXP2 max ({}) must be >= min ({})", pfx, exp.exp2.max, exp.exp2.min));
                }
                if let Some(ch) = exp.exp2.channel {
                    if ch > 15 {
                        errors.push(format!("{}EXP2 channel {} is invalid (must be 1-16)", pfx, ch + 1));
                    }
                }
            }
        }

        // MIDI-IN CC page control (#15 P3b).
        if let Some(ref pc) = self.page_control {
            if let Some(ch) = pc.channel {
                if ch > 15 {
                    errors.push(format!("page_control channel {} is invalid (must be 1-16)", ch + 1));
                }
            }
            if let Some(ref jump) = pc.jump {
                if jump.cc > 127 {
                    errors.push(format!("page_control.jump CC {} exceeds 127", jump.cc));
                }
            }
            if let Some(ref inc) = pc.inc {
                if inc.cc > 127 {
                    errors.push(format!("page_control.inc CC {} exceeds 127", inc.cc));
                }
                if let Some(val) = inc.value {
                    if val > 127 {
                        errors.push(format!("page_control.inc value {} exceeds 127", val));
                    }
                }
                if let Some(step) = inc.page_step {
                    if step < 1 {
                        errors.push(format!("page_control.inc page_step {} must be >= 1", step));
                    }
                }
            }
            if let Some(ref dec) = pc.dec {
                if dec.cc > 127 {
                    errors.push(format!("page_control.dec CC {} exceeds 127", dec.cc));
                }
                if let Some(val) = dec.value {
                    if val > 127 {
                        errors.push(format!("page_control.dec value {} exceeds 127", val));
                    }
                }
                if let Some(step) = dec.page_step {
                    if step < 1 {
                        errors.push(format!("page_control.dec page_step {} must be >= 1", step));
                    }
                }
            }
        }

        if errors.is_empty() {
            Ok(())
        } else {
            Err(errors)
        }
    }
}

/// Migrate a raw config `Value` to the canonical pages-only shape, in place.
///
/// This is the single legacy-aware chokepoint on the editor read path. It runs on
/// a `serde_json::Value` (not the typed struct) because legacy JSON has no `pages`
/// key — which is required — and so would fail to deserialize into `MidiCaptainConfig`.
///
/// Idempotent: an already-paged config is returned unchanged, minus any stray
/// legacy top-level `buttons`/`encoder`/`expression` (closes the ambiguous
/// "both shapes present" case). Clamps `active_page` into range either way.
pub fn migrate_to_pages(mut value: serde_json::Value) -> serde_json::Value {
    let obj = match value.as_object_mut() {
        Some(obj) => obj,
        // Non-object: leave it; downstream typed deserialization reports the error.
        None => return value,
    };

    if obj.contains_key("pages") {
        // Already canonical — drop any stray legacy top-level keys.
        obj.remove("buttons");
        obj.remove("encoder");
        obj.remove("expression");
    } else {
        // Legacy flat config — wrap buttons/encoder/expression into one page.
        let mut page = serde_json::Map::new();
        page.insert(
            "buttons".to_string(),
            obj.remove("buttons").unwrap_or_else(|| serde_json::Value::Array(Vec::new())),
        );
        if let Some(encoder) = obj.remove("encoder") {
            page.insert("encoder".to_string(), encoder);
        }
        if let Some(expression) = obj.remove("expression") {
            page.insert("expression".to_string(), expression);
        }
        obj.insert(
            "pages".to_string(),
            serde_json::Value::Array(vec![serde_json::Value::Object(page)]),
        );
    }

    // Clamp active_page into range (default 0 when absent).
    let pages_len = obj
        .get("pages")
        .and_then(|v| v.as_array())
        .map(|a| a.len())
        .unwrap_or(0);
    let max_idx = pages_len.saturating_sub(1) as u64;
    let active = obj.get("active_page").and_then(|v| v.as_u64()).unwrap_or(0);
    obj.insert("active_page".to_string(), serde_json::Value::from(active.min(max_idx)));

    value
}

/// Validate one button's fields. `name` prefixes every message (e.g. "Page 1, Button 3"
/// or "Page 1, Encoder push"); `label_max` is 6 for footswitches, 8 for the encoder push.
fn validate_button(button: &ButtonConfig, name: &str, label_max: usize, page_count: usize, errors: &mut Vec<String>) {
    if let Some(cc) = button.cc {
        if cc > 127 {
            errors.push(format!("{} CC {} exceeds 127", name, cc));
        }
    }
    // Characters, not bytes (`len()`), to match the schema's maxLength and the editor:
    // "ÉCHO-MIX" is 8 chars but 9 bytes.
    if button.label.chars().count() > label_max {
        errors.push(format!("{} label '{}' exceeds {} chars", name, button.label, label_max));
    }
    if let Some(ch) = button.channel {
        if ch > 15 {
            errors.push(format!("{} channel {} is invalid (must be 1-16)", name, ch + 1));
        }
    }
    if let Some(val) = button.cc_on {
        if val > 127 {
            errors.push(format!("{} cc_on {} exceeds 127", name, val));
        }
    }
    if let Some(val) = button.cc_off {
        if val > 127 {
            errors.push(format!("{} cc_off {} exceeds 127", name, val));
        }
    }
    for (field, val) in [
        ("cc_receive", button.cc_receive),
        ("short_cc_receive", button.short_cc_receive),
        ("long_cc_receive", button.long_cc_receive),
    ] {
        if let Some(v) = val {
            if v > 127 {
                errors.push(format!("{} {} {} exceeds 127", name, field, v));
            }
        }
    }
    for (cycle, entries) in [("short", &button.short), ("long", &button.long)] {
        for (e, entry) in entries.iter().flatten().enumerate() {
            if let Some(v) = entry.rx_value {
                if v > 127 {
                    errors.push(format!("{} {} entry {} rx_value {} exceeds 127", name, cycle, e + 1, v));
                }
            }
            if let Some(ref led) = entry.led {
                validate_led_style(led, &format!("{} {} entry {} led", name, cycle, e + 1), errors);
            }
        }
    }
    if let Some(ref led) = button.led_on {
        validate_led_style(led, &format!("{} led_on", name), errors);
    }
    if let Some(ref led) = button.led_off {
        validate_led_style(led, &format!("{} led_off", name), errors);
    }
    if let Some(ms) = button.flash_ms {
        if !(50..=5000).contains(&ms) {
            errors.push(format!("{} flash_ms {} out of range (50-5000)", name, ms));
        }
    }
    if let Some(ms) = button.long_press_threshold_ms {
        if !(50..=5000).contains(&ms) {
            errors.push(format!("{} long_press_threshold_ms {} out of range (50-5000)", name, ms));
        }
    }
    // Page-switch trigger fields (#15 P4b). Type-gated: a stale page/page_step
    // left behind by an editor type switch must not block save. The firmware
    // clamps a bad jump target; the editor fails loud (P1 asymmetry rule).
    if matches!(button.message_type, MessageType::PageInc | MessageType::PageDec) {
        if let Some(step) = button.page_step {
            if step < 1 {
                errors.push(format!("{} page_step must be >= 1", name));
            }
        }
    }
    if matches!(button.message_type, MessageType::PageJump) {
        if let Some(pg) = button.page {
            if (pg as usize) >= page_count {
                errors.push(format!(
                    "{} page {} out of range (0-{})",
                    name, pg, page_count.saturating_sub(1)
                ));
            }
        }
    }
    // cc_inc/cc_dec fields (#11). Type-gated like the page fields: a
    // plain cc_inc/cc_dec button, or a keytimes button that carries the
    // cc-step fields because one of its entries fires cc_inc/cc_dec.
    let is_cc_step = matches!(button.message_type, MessageType::CcInc | MessageType::CcDec)
        || (button.mode == ButtonMode::Keytimes
            && (button.cc_step.is_some() || button.cc_slots.is_some()));
    if is_cc_step {
        if let Some(step) = button.cc_step {
            if !(1..=127).contains(&step) {
                errors.push(format!("{} cc_step {} out of range (1-127)", name, step));
            }
        }
        if let Some(slots) = button.cc_slots {
            if !(2..=16).contains(&slots) {
                errors.push(format!("{} cc_slots {} out of range (2-16)", name, slots));
            }
        }
        let lo = button.cc_min.unwrap_or(0);
        let hi = button.cc_max.unwrap_or(127);
        if lo > 127 {
            errors.push(format!("{} cc_min {} exceeds 127", name, lo));
        }
        if hi > 127 {
            errors.push(format!("{} cc_max {} exceeds 127", name, hi));
        }
        if lo >= hi {
            errors.push(format!("{} cc_min ({}) must be less than cc_max ({})", name, lo, hi));
        }
        if let Some(init) = button.cc_initial {
            if init < lo || init > hi {
                errors.push(format!("{} cc_initial {} must be within cc_min..cc_max ({}-{})", name, init, lo, hi));
            }
        }
        if let Some(ref names) = button.cc_slot_names {
            for (s, slot_name) in names.iter().enumerate() {
                if slot_name.chars().count() > 6 {
                    errors.push(format!("{} slot {} name '{}' exceeds 6 chars", name, s + 1, slot_name));
                }
            }
        }
    }
    // mode='keytimes' carries its cycle data in short[]/long[]; the legacy
    // keytimes/states fields are meaningless there and forbidden by the editor.
    // Other modes still accept them with a runtime deprecation warning from the firmware.
    if button.mode == ButtonMode::Keytimes {
        if button.keytimes.is_some() {
            errors.push(format!("{} 'keytimes' field is not allowed on mode='keytimes' (use short[]/long[])", name));
        }
        if button.states.is_some() {
            errors.push(format!("{} 'states' field is not allowed on mode='keytimes' (use short[]/long[])", name));
        }
    }
}

/// Schema constraints serde can't express: `pixels` has exactly 3 entries and
/// `speed_ms` is 50-5000. `name` is the full prefix, e.g. "Page 1, Button 3 led_on".
fn validate_led_style(led: &LedStyle, name: &str, errors: &mut Vec<String>) {
    if let Some(ref pixels) = led.pixels {
        if pixels.len() != 3 {
            errors.push(format!("{} pixels must have exactly 3 colors (got {})", name, pixels.len()));
        }
    }
    if let Some(ms) = led.speed_ms {
        if !(50..=5000).contains(&ms) {
            errors.push(format!("{} speed_ms {} out of range (50-5000)", name, ms));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Parse a (possibly legacy-shaped) config JSON the way the editor read path
    /// does: migrate to the pages-only shape at the `Value` level, then deserialize.
    /// Lets the legacy `{"buttons":[...]}` test literals keep working AND exercises
    /// `migrate_to_pages` on every roundtrip test.
    fn parse_migrated(json: &str) -> MidiCaptainConfig {
        let value: serde_json::Value = serde_json::from_str(json).unwrap();
        serde_json::from_value(migrate_to_pages(value)).unwrap()
    }

    #[test]
    fn test_deserialize_std10_config() {
        let json = r#"{
            "buttons": [
                {"label": "TSC", "cc": 20, "color": "green"}
            ],
            "encoder": {
                "enabled": true,
                "cc": 11,
                "label": "ENC",
                "min": 0,
                "max": 127,
                "initial": 64,
                "steps": null,
                "push": {
                    "enabled": true,
                    "cc": 14,
                    "label": "PUSH",
                    "mode": "momentary"
                }
            }
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.pages[0].buttons.len(), 1);
        assert!(config.pages[0].encoder.is_some());
    }

    #[test]
    fn test_deserialize_mini6_config() {
        let json = r#"{
            "device": "mini6",
            "buttons": [
                {"label": "BOOM", "cc": 20, "color": "green"}
            ]
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.device, DeviceType::Mini6);
        assert!(config.pages[0].encoder.is_none());
    }

    #[test]
    fn test_deserialize_duo2_config() {
        let json = r#"{
            "device": "duo2",
            "buttons": [
                {"label": "BTN1", "cc": 20, "color": "green"},
                {"label": "BTN2", "cc": 21, "color": "blue"}
            ]
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.device, DeviceType::Duo2);
        assert_eq!(config.pages[0].buttons.len(), 2);
        assert!(config.validate().is_ok());
    }

    #[test]
    fn test_deserialize_one1_config() {
        let json = r#"{
            "device": "one1",
            "buttons": [
                {"label": "BTN1", "cc": 20, "color": "green"}
            ]
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.device, DeviceType::One1);
        assert_eq!(config.pages[0].buttons.len(), 1);
        assert!(config.validate().is_ok());
    }

    /// Round-trip: fields present in input JSON must survive serialize → deserialize.
    /// This class of test would have caught the missing-field bug (serde silently drops
    /// unknown fields during deserialization, so re-serializing strips them).
    #[test]
    fn test_roundtrip_note_button() {
        let json = r#"{
            "buttons": [
                {"label": "NOTE", "type": "note", "note": 60, "velocity_on": 100, "velocity_off": 0, "color": "blue", "mode": "momentary"}
            ]
        }"#;

        let config = parse_migrated(json);
        let btn = &config.pages[0].buttons[0];
        assert_eq!(btn.message_type, MessageType::Note);
        assert_eq!(btn.note, Some(60));
        assert_eq!(btn.velocity_on, Some(100));
        assert_eq!(btn.velocity_off, Some(0));

        // Re-serialize and re-parse to confirm round-trip (already paged — no migration)
        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        let btn2 = &config2.pages[0].buttons[0];
        assert_eq!(btn2.message_type, MessageType::Note);
        assert_eq!(btn2.note, Some(60));
        assert_eq!(btn2.velocity_on, Some(100));
    }

    #[test]
    fn test_roundtrip_pc_button() {
        let json = r#"{
            "buttons": [
                {"label": "PC", "type": "pc", "program": 42, "color": "red"}
            ]
        }"#;

        let config = parse_migrated(json);
        let btn = &config.pages[0].buttons[0];
        assert_eq!(btn.message_type, MessageType::Pc);
        assert_eq!(btn.program, Some(42));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.pages[0].buttons[0].program, Some(42));
    }

    #[test]
    fn test_roundtrip_pc_inc_dec_buttons() {
        let json = r#"{
            "buttons": [
                {"label": "UP", "type": "pc_inc", "pc_step": 5, "color": "green"},
                {"label": "DN", "type": "pc_dec", "pc_step": 2, "color": "red"}
            ]
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.pages[0].buttons[0].message_type, MessageType::PcInc);
        assert_eq!(config.pages[0].buttons[0].pc_step, Some(5));
        assert_eq!(config.pages[0].buttons[1].message_type, MessageType::PcDec);
        assert_eq!(config.pages[0].buttons[1].pc_step, Some(2));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.pages[0].buttons[0].pc_step, Some(5));
        assert_eq!(config2.pages[0].buttons[1].pc_step, Some(2));
    }

    #[test]
    fn test_roundtrip_keytimes_and_states() {
        let json = r#"{
            "buttons": [
                {
                    "label": "CYCLE",
                    "type": "cc",
                    "cc": 20,
                    "color": "white",
                    "keytimes": 3,
                    "states": [
                        {"cc": 1, "cc_on": 127, "label": "ONE"},
                        {"cc": 2, "color": "red"},
                        {"cc": 3, "cc_off": 64}
                    ]
                }
            ]
        }"#;

        let config = parse_migrated(json);
        let btn = &config.pages[0].buttons[0];
        assert_eq!(btn.keytimes, Some(3));
        let states = btn.states.as_ref().unwrap();
        assert_eq!(states.len(), 3);
        assert_eq!(states[0].cc, Some(1));
        assert_eq!(states[0].label.as_deref(), Some("ONE"));
        assert_eq!(states[1].color, Some(ButtonColor::Red));
        assert_eq!(states[2].cc_off, Some(64));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        let states2 = config2.pages[0].buttons[0].states.as_ref().unwrap();
        assert_eq!(states2[0].cc, Some(1));
        assert_eq!(states2[1].color, Some(ButtonColor::Red));
    }

    #[test]
    fn test_roundtrip_display_config() {
        let json = r#"{
            "buttons": [],
            "display": {
                "button_text_size": "large",
                "status_text_size": "small"
            }
        }"#;

        let config = parse_migrated(json);
        let display = config.display.as_ref().unwrap();
        assert_eq!(display.button_text_size.as_deref(), Some("large"));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(
            config2.display.as_ref().unwrap().button_text_size.as_deref(),
            Some("large")
        );
    }

    #[test]
    fn test_roundtrip_usb_drive_name() {
        let json = r#"{
            "buttons": [],
            "usb_drive_name": "MYCAPTAIN"
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.usb_drive_name.as_deref(), Some("MYCAPTAIN"));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.usb_drive_name.as_deref(), Some("MYCAPTAIN"));
    }

    #[test]
    fn test_roundtrip_dev_mode() {
        let json = r#"{
            "buttons": [],
            "dev_mode": true
        }"#;

        let config = parse_migrated(json);
        assert_eq!(config.dev_mode, Some(true));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.dev_mode, Some(true));
    }

    #[test]
    fn test_roundtrip_midi_thru_usb_to_din() {
        let json = r#"{ "buttons": [], "midi_thru_usb_to_din": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_thru_usb_to_din, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_thru_usb_to_din, Some(false));
    }

    #[test]
    fn test_roundtrip_midi_thru_din_to_usb() {
        let json = r#"{ "buttons": [], "midi_thru_din_to_usb": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_thru_din_to_usb, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_thru_din_to_usb, Some(false));
    }

    #[test]
    fn test_roundtrip_midi_thru_din_to_din() {
        let json = r#"{ "buttons": [], "midi_thru_din_to_din": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_thru_din_to_din, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_thru_din_to_din, Some(false));
    }

    #[test]
    fn test_roundtrip_midi_thru_usb_to_usb() {
        let json = r#"{ "buttons": [], "midi_thru_usb_to_usb": true }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_thru_usb_to_usb, Some(true));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_thru_usb_to_usb, Some(true));
    }

    #[test]
    fn test_roundtrip_midi_local_to_usb() {
        let json = r#"{ "buttons": [], "midi_local_to_usb": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_local_to_usb, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_local_to_usb, Some(false));
    }

    #[test]
    fn test_roundtrip_midi_local_to_din() {
        let json = r#"{ "buttons": [], "midi_local_to_din": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_local_to_din, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_local_to_din, Some(false));
    }

    #[test]
    fn test_roundtrip_midi_usb_to_local() {
        let json = r#"{ "buttons": [], "midi_usb_to_local": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_usb_to_local, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_usb_to_local, Some(false));
    }

    #[test]
    fn test_roundtrip_midi_din_to_local() {
        let json = r#"{ "buttons": [], "midi_din_to_local": false }"#;
        let config = parse_migrated(json);
        assert_eq!(config.midi_din_to_local, Some(false));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.midi_din_to_local, Some(false));
    }

    // --- Pages migration / shape tests (#15) ---

    #[test]
    fn test_migrate_legacy_wraps_into_one_page() {
        let json = r#"{
            "device": "std10",
            "buttons": [{"label": "B1", "cc": 20, "color": "red"}],
            "encoder": {"enabled": true, "cc": 11, "label": "ENC"},
            "usb_drive_name": "MYDRIVE"
        }"#;
        let config = parse_migrated(json);
        assert_eq!(config.pages.len(), 1);
        assert_eq!(config.active_page, 0);
        assert_eq!(config.pages[0].buttons.len(), 1);
        assert!(config.pages[0].encoder.is_some());
        // Device-wide key stays at top level.
        assert_eq!(config.usb_drive_name.as_deref(), Some("MYDRIVE"));
    }

    #[test]
    fn test_migrate_is_idempotent() {
        let json = r#"{
            "device": "std10",
            "buttons": [{"label": "B1", "cc": 20, "color": "red"}],
            "encoder": {"enabled": true, "cc": 11, "label": "ENC"}
        }"#;
        let once = migrate_to_pages(serde_json::from_str(json).unwrap());
        let twice = migrate_to_pages(once.clone());
        assert_eq!(once, twice, "migrate_to_pages must be idempotent");
    }

    #[test]
    fn test_migrate_strips_stray_legacy_keys_when_paged() {
        // Hand-edited config with BOTH pages and a stray top-level buttons array.
        let json = r#"{
            "device": "std10",
            "buttons": [{"label": "STALE", "cc": 99, "color": "red"}],
            "pages": [{"buttons": [{"label": "REAL", "cc": 20, "color": "green"}]}],
            "active_page": 0
        }"#;
        let value = migrate_to_pages(serde_json::from_str(json).unwrap());
        let obj = value.as_object().unwrap();
        assert!(!obj.contains_key("buttons"), "stray top-level buttons must be dropped");
        let config: MidiCaptainConfig = serde_json::from_value(value).unwrap();
        assert_eq!(config.pages[0].buttons[0].label, "REAL");
    }

    #[test]
    fn test_migrate_clamps_out_of_range_active_page() {
        let json = r#"{
            "device": "std10",
            "pages": [{"buttons": []}],
            "active_page": 7
        }"#;
        let config = parse_migrated(json);
        assert_eq!(config.active_page, 0, "active_page clamped to last valid index");
    }

    #[test]
    fn test_validate_rejects_out_of_range_active_page() {
        let mut cfg = _std10_minimal();
        cfg.active_page = 3;
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("active_page 3 out of range")));
    }

    /// Round-trip every shipped firmware config file: parse → serialize → parse,
    /// asserting that no fields present in the original JSON are dropped during
    /// the trip through MidiCaptainConfig. This catches the "Rust struct missing
    /// a field" bug for every config file at once, instead of needing a new
    /// per-feature test for each addition.
    #[test]
    fn test_roundtrip_all_shipped_configs() {
        use std::fs;
        use std::path::PathBuf;

        let manifest_dir = env!("CARGO_MANIFEST_DIR");
        let firmware_dev = PathBuf::from(manifest_dir)
            .join("..")
            .join("..")
            .join("firmware")
            .join("dev");

        let entries = fs::read_dir(&firmware_dev)
            .expect("firmware/dev not found");

        let mut checked = 0;
        for entry in entries {
            let path = entry.unwrap().path();
            let name = path.file_name().unwrap().to_string_lossy().to_string();
            if !name.starts_with("config") || !name.ends_with(".json") {
                continue;
            }

            let source = fs::read_to_string(&path)
                .unwrap_or_else(|e| panic!("read {}: {}", name, e));

            let original: serde_json::Value = serde_json::from_str(&source)
                .unwrap_or_else(|e| panic!("parse {} as Value: {}", name, e));

            let typed: MidiCaptainConfig = serde_json::from_str(&source)
                .unwrap_or_else(|e| panic!("parse {} as MidiCaptainConfig: {}", name, e));

            let reserialized = serde_json::to_value(&typed)
                .unwrap_or_else(|e| panic!("serialize {}: {}", name, e));

            assert_no_keys_dropped(&original, &reserialized, &name, "");
            checked += 1;
        }
        assert!(checked > 0, "expected to check at least one config file");
    }

    /// Fields that are intentionally stripped on serialize when they match
    /// their default value. (key_name, default_value_when_dropped)
    // --- #216: schema/struct drift ---
    // The shipped configs only exercise the fields they happen to use, so a schema
    // field missing from these structs slipped through once (#215: keytimes host
    // sync was dropped on every editor save). This builds a config that sets every
    // property the schema defines, at every level, and round-trips it.

    /// Sample values for a schema node: one per `oneOf` branch, otherwise one.
    /// Enums and booleans avoid the declared default so `skip_serializing_if`
    /// can't hide a missing field behind a default.
    fn schema_samples(node: &serde_json::Value, defs: &serde_json::Value) -> Vec<serde_json::Value> {
        use serde_json::{json, Value};
        if let Some(r) = node.get("$ref").and_then(Value::as_str) {
            // JSON pointer, so deep refs like EncoderPush's
            // "#/definitions/ButtonConfig/properties/type" resolve too.
            let target = defs.pointer(r.trim_start_matches("#/definitions")).unwrap_or_else(|| panic!("unresolved $ref {r}"));
            return schema_samples(target, defs);
        }
        if let Some(c) = node.get("const") {
            return vec![c.clone()];
        }
        let default = node.get("default");
        if let Some(Value::Array(members)) = node.get("enum") {
            let pick = members.iter().find(|m| Some(*m) != default).unwrap_or(&members[0]);
            return vec![pick.clone()];
        }
        if let Some(Value::Array(branches)) = node.get("oneOf") {
            return branches
                .iter()
                .map(|b| {
                    let mut obj = schema_sample_object(node, defs);
                    obj.extend(schema_sample_object(b, defs));
                    Value::Object(obj)
                })
                .collect();
        }
        // ["integer", "null"] → integer
        let ty = match node.get("type") {
            Some(Value::Array(ts)) => ts.iter().find(|t| *t != "null").and_then(Value::as_str),
            Some(t) => t.as_str(),
            None => None,
        };
        let v = match ty {
            Some("object") => Value::Object(schema_sample_object(node, defs)),
            Some("array") => Value::Array(node.get("items").map(|i| schema_samples(i, defs)).unwrap_or_default()),
            Some("boolean") => json!(!default.and_then(Value::as_bool).unwrap_or(false)),
            Some("integer") => {
                let min = node.get("minimum").and_then(Value::as_i64).unwrap_or(0);
                let max = node.get("maximum").and_then(Value::as_i64).unwrap_or(i64::MAX);
                let avoid_default = default.and_then(Value::as_i64) == Some(min) && min < max;
                json!(if avoid_default { min + 1 } else { min })
            }
            Some("string") => json!("X"),
            _ => panic!("schema node with unhandled type: {node}"),
        };
        vec![v]
    }

    fn schema_sample_object(
        node: &serde_json::Value,
        defs: &serde_json::Value,
    ) -> serde_json::Map<String, serde_json::Value> {
        let mut obj = serde_json::Map::new();
        if let Some(serde_json::Value::Object(props)) = node.get("properties") {
            for (k, p) in props {
                obj.insert(k.clone(), schema_samples(p, defs).swap_remove(0));
            }
        }
        obj
    }

    #[test]
    fn test_every_schema_field_survives_round_trip() {
        let schema: serde_json::Value =
            serde_json::from_str(include_str!("../../../config.schema.json")).unwrap();
        let sample = schema_samples(&schema, &schema["definitions"]).swap_remove(0);
        let typed: MidiCaptainConfig = serde_json::from_value(sample.clone()).unwrap_or_else(|e| {
            panic!("a config setting every schema field doesn't parse as MidiCaptainConfig: {e}\n{sample:#}")
        });
        let reserialized = serde_json::to_value(&typed).unwrap();
        assert_no_keys_dropped(&sample, &reserialized, "schema sample", "");
    }

    const ALLOWED_DEFAULT_DROPS: &[(&str, &str)] = &[
        ("type", "cc"),
        ("off_mode", "dim"),
    ];

    fn is_allowed_default_drop(key: &str, value: &serde_json::Value) -> bool {
        ALLOWED_DEFAULT_DROPS
            .iter()
            .any(|(k, v)| *k == key && value.as_str() == Some(*v))
    }

    /// Recursively assert every key in `original` exists in `reserialized` with
    /// an equal value. Extra keys in `reserialized` are tolerated (Rust may emit
    /// fields the JSON didn't have, e.g., from defaults). Known default-value
    /// drops (see ALLOWED_DEFAULT_DROPS) are also tolerated.
    fn assert_no_keys_dropped(
        original: &serde_json::Value,
        reserialized: &serde_json::Value,
        file: &str,
        path: &str,
    ) {
        match original {
            serde_json::Value::Object(orig_map) => {
                let reser_map = reserialized.as_object().unwrap_or_else(|| {
                    panic!("{}{}: expected object, got {:?}", file, path, reserialized)
                });
                for (k, v) in orig_map {
                    let child_path = format!("{}.{}", path, k);
                    let reser_v = match reser_map.get(k) {
                        Some(v) => v,
                        None => {
                            if is_allowed_default_drop(k, v) {
                                continue;
                            }
                            panic!(
                                "{}{}: field '{}' (value: {}) was silently dropped during round-trip — Rust struct likely missing this field",
                                file, path, k, v
                            );
                        }
                    };
                    assert_no_keys_dropped(v, reser_v, file, &child_path);
                }
            }
            serde_json::Value::Array(orig_arr) => {
                let reser_arr = reserialized.as_array().unwrap_or_else(|| {
                    panic!("{}{}: expected array, got {:?}", file, path, reserialized)
                });
                assert_eq!(
                    orig_arr.len(),
                    reser_arr.len(),
                    "{}{}: array length changed",
                    file, path
                );
                for (i, (a, b)) in orig_arr.iter().zip(reser_arr.iter()).enumerate() {
                    let child_path = format!("{}[{}]", path, i);
                    assert_no_keys_dropped(a, b, file, &child_path);
                }
            }
            _ => {
                assert_eq!(
                    original, reserialized,
                    "{}{}: value changed during round-trip",
                    file, path
                );
            }
        }
    }

    // --- Validation tests for keytimes-mode and long_press_threshold_ms (#48 review fixes) ---

    fn _mk_buttons(n: usize) -> Vec<ButtonConfig> {
        let mut buttons = Vec::new();
        for i in 0..n {
            buttons.push(ButtonConfig {
                label: format!("B{}", i + 1),
                color: ButtonColor::Red,
                message_type: MessageType::Cc,
                mode: ButtonMode::Toggle,
                off_mode: OffMode::Dim, off_color: None, led_on: None, led_off: None,
                channel: None, cc: Some(20 + i as u8), cc_on: None, cc_off: None, cc_receive: None,
                note: None, velocity_on: None, velocity_off: None,
                program: None, pc_step: None, page_step: None, page: None, flash_ms: None,
                cc_step: None, cc_slots: None, cc_min: None, cc_max: None, cc_wrap: None,
                cc_initial: None, cc_slot_colors: None, cc_slot_names: None,
                select_group: None, select_repress: None,
                keytimes: None, states: None,
                hid_action: None, hid_key: None, hid_modifier: None, hid_delay_ms: None,
                messages_on: None, messages_off: None,
                short: None, long: None, long_press_threshold_ms: None,
                long_overlay: None,
                short_cc_receive: None,
                long_cc_receive: None,
            });
        }
        buttons
    }

    fn _std10_minimal() -> MidiCaptainConfig {
        MidiCaptainConfig {
            name: None, version: None,
            device: DeviceType::Std10, global_channel: None, usb_drive_name: None,
            dev_mode: None, midi_thru_usb_to_din: None, midi_thru_din_to_usb: None,
            midi_thru_din_to_din: None, midi_thru_usb_to_usb: None,
            midi_local_to_usb: None, midi_local_to_din: None,
            midi_usb_to_local: None, midi_din_to_local: None,
            pages: vec![Page {
                name: None,
                buttons: _mk_buttons(10),
                encoder: None,
                expression: None,
                global_channel: None,
                display: None,
            }],
            active_page: 0,
            display: None,
            long_press_threshold_ms: None,
            page_control: None,
        }
    }

    #[test]
    fn test_validate_config_name_and_version_length() {
        let mut cfg = _std10_minimal();
        cfg.name = Some("é".repeat(40));
        cfg.version = Some("1".repeat(16));
        assert!(cfg.validate().is_ok());
        cfg.name = Some("n".repeat(41));
        cfg.version = Some("1".repeat(17));
        assert_eq!(cfg.validate().unwrap_err().len(), 2);
    }

    #[test]
    fn test_validate_global_long_press_threshold_ms_in_range() {
        let mut cfg = _std10_minimal();
        cfg.long_press_threshold_ms = Some(500);
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn test_validate_global_long_press_threshold_ms_below_range() {
        let mut cfg = _std10_minimal();
        cfg.long_press_threshold_ms = Some(49);
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("Global long_press_threshold_ms 49")));
    }

    #[test]
    fn test_validate_global_long_press_threshold_ms_above_range() {
        let mut cfg = _std10_minimal();
        cfg.long_press_threshold_ms = Some(5001);
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("Global long_press_threshold_ms 5001")));
    }

    #[test]
    fn test_validate_per_button_long_press_threshold_ms_out_of_range() {
        let mut cfg = _std10_minimal();
        cfg.pages[0].buttons[0].long_press_threshold_ms = Some(10);
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("Page 1, Button 1 long_press_threshold_ms 10")));
    }

    #[test]
    fn test_validate_per_button_long_press_threshold_ms_in_range() {
        let mut cfg = _std10_minimal();
        cfg.pages[0].buttons[0].long_press_threshold_ms = Some(750);
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn test_validate_keytimes_field_rejected_on_keytimes_mode() {
        let mut cfg = _std10_minimal();
        cfg.pages[0].buttons[0].mode = ButtonMode::Keytimes;
        cfg.pages[0].buttons[0].keytimes = Some(3);
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("Page 1, Button 1 'keytimes' field is not allowed on mode='keytimes'")));
    }

    #[test]
    fn test_validate_states_field_rejected_on_keytimes_mode() {
        let mut cfg = _std10_minimal();
        cfg.pages[0].buttons[0].mode = ButtonMode::Keytimes;
        cfg.pages[0].buttons[0].states = Some(Vec::new());
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("Page 1, Button 1 'states' field is not allowed on mode='keytimes'")));
    }

    #[test]
    fn test_validate_keytimes_field_allowed_on_toggle_mode() {
        // Legacy field still accepted on non-keytimes modes (firmware emits deprecation warning).
        let mut cfg = _std10_minimal();
        cfg.pages[0].buttons[0].mode = ButtonMode::Toggle;
        cfg.pages[0].buttons[0].keytimes = Some(3);
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn test_dev_mode_defaults_absent_when_false() {
        // When dev_mode is false (or absent), it should not appear in serialised output
        // (skip_serializing_if = "Option::is_none" only omits None, so explicit false
        // WILL be serialised; this test documents that behaviour so we notice if it
        // changes unintentionally).
        let config = parse_migrated(r#"{ "buttons": [] }"#);
        assert_eq!(config.dev_mode, None);

        let reserialized = serde_json::to_string(&config).unwrap();
        assert!(!reserialized.contains("dev_mode"));
    }

    // --- Page-switch trigger types (#15 P3) ---

    #[test]
    fn test_deserialize_page_switch_button_types() {
        let json = r#"{
            "buttons": [
                {"label": "NEXT", "color": "blue", "type": "page_inc", "page_step": 1},
                {"label": "PREV", "color": "blue", "type": "page_dec"},
                {"label": "HOME", "color": "green", "type": "page_jump", "page": 0}
            ]
        }"#;
        let config = parse_migrated(json);
        let btns = &config.pages[0].buttons;
        assert_eq!(btns[0].message_type, MessageType::PageInc);
        assert_eq!(btns[0].page_step, Some(1));
        assert_eq!(btns[1].message_type, MessageType::PageDec);
        assert_eq!(btns[2].message_type, MessageType::PageJump);
        assert_eq!(btns[2].page, Some(0));
    }

    #[test]
    fn test_deserialize_page_switch_in_keytimes_long() {
        // OEM gesture: page_inc in a keytimes button's long[] cycle entry. Must deserialize.
        let json = r#"{
            "buttons": [
                {"label": "NAV", "color": "blue", "mode": "keytimes",
                 "long": [{"down": [{"type": "page_inc", "page_step": 1}]}]}
            ]
        }"#;
        let config = parse_migrated(json);
        let long = config.pages[0].buttons[0].long.as_ref().unwrap();
        let msg = &long[0].down.as_ref().unwrap()[0];
        assert!(matches!(msg, KeytimesMessage::PageInc { page_step: Some(1) }));
    }

    #[test]
    fn test_page_switch_button_validates_ok() {
        let mut cfg = _std10_minimal();
        cfg.pages[0].buttons[0].message_type = MessageType::PageInc;
        cfg.pages[0].buttons[0].page_step = Some(1);
        assert!(cfg.validate().is_ok());
    }

    // --- page_control (MIDI-IN CC page control, #15 P3b) ---

    #[test]
    fn test_page_control_roundtrips() {
        let json = r#"{
            "buttons": [],
            "page_control": {
                "enabled": true,
                "channel": 2,
                "jump": {"cc": 20},
                "inc": {"cc": 21, "value": 127, "page_step": 1},
                "dec": {"cc": 22, "value": 0, "page_step": 2}
            }
        }"#;
        let config = parse_migrated(json);
        let pc = config.page_control.as_ref().unwrap();
        assert_eq!(pc.enabled, Some(true));
        assert_eq!(pc.channel, Some(2));
        assert_eq!(pc.jump.as_ref().unwrap().cc, 20);
        assert_eq!(pc.inc.as_ref().unwrap().cc, 21);
        assert_eq!(pc.inc.as_ref().unwrap().value, Some(127));
        assert_eq!(pc.dec.as_ref().unwrap().page_step, Some(2));

        let reserialized = serde_json::to_string(&config).unwrap();
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.page_control.as_ref().unwrap().jump.as_ref().unwrap().cc, 20);
    }

    #[test]
    fn test_page_control_valid_block_validates_ok() {
        let mut cfg = _std10_minimal();
        cfg.page_control = Some(PageControl {
            enabled: Some(true),
            channel: Some(2),
            jump: Some(PageControlJump { cc: 20 }),
            inc: Some(PageControlStep { cc: 21, value: Some(127), page_step: Some(1) }),
            dec: Some(PageControlStep { cc: 22, value: Some(0), page_step: Some(1) }),
        });
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn test_page_control_absent_validates_ok() {
        let cfg = _std10_minimal();
        assert!(cfg.page_control.is_none());
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn test_page_control_rejects_out_of_range_channel() {
        let mut cfg = _std10_minimal();
        cfg.page_control = Some(PageControl {
            enabled: None, channel: Some(16), jump: None, inc: None, dec: None,
        });
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("page_control channel 17")));
    }

    #[test]
    fn test_page_control_rejects_out_of_range_jump_cc() {
        let mut cfg = _std10_minimal();
        cfg.page_control = Some(PageControl {
            enabled: None, channel: None,
            jump: Some(PageControlJump { cc: 200 }),
            inc: None, dec: None,
        });
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("page_control.jump CC 200")));
    }

    #[test]
    fn test_page_control_rejects_out_of_range_inc_value_and_page_step() {
        let mut cfg = _std10_minimal();
        cfg.page_control = Some(PageControl {
            enabled: None, channel: None, jump: None,
            inc: Some(PageControlStep { cc: 21, value: Some(200), page_step: Some(0) }),
            dec: None,
        });
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("page_control.inc value 200")));
        assert!(err.iter().any(|e| e.contains("page_control.inc page_step 0")));
    }

    #[test]
    fn test_page_control_rejects_out_of_range_dec_cc() {
        let mut cfg = _std10_minimal();
        cfg.page_control = Some(PageControl {
            enabled: None, channel: None, jump: None, inc: None,
            dec: Some(PageControlStep { cc: 128, value: None, page_step: None }),
        });
        let err = cfg.validate().unwrap_err();
        assert!(err.iter().any(|e| e.contains("page_control.dec CC 128")));
    }

    #[test]
    fn test_validate_rejects_long_page_name() {
        // 25 chars — one over the schema's maxLength of 24.
        let json = r#"{
            "device": "one1",
            "pages": [{
                "name": "ABCDEFGHIJKLMNOPQRSTUVWXY",
                "buttons": [{"label": "B1", "cc": 20, "color": "green"}]
            }],
            "active_page": 0
        }"#;

        let config = parse_migrated(json);
        let errors = config.validate().unwrap_err();
        assert!(
            errors.iter().any(|e| e.contains("Page 1") && e.contains("exceeds 24 chars")),
            "expected page-name error, got: {errors:?}"
        );
    }

    #[test]
    fn test_validate_rejects_zero_page_step() {
        let json = r#"{
            "device": "one1",
            "pages": [{
                "buttons": [{"label": "PG", "color": "green", "type": "page_inc", "page_step": 0}]
            }],
            "active_page": 0
        }"#;

        let config = parse_migrated(json);
        let errors = config.validate().unwrap_err();
        assert!(
            errors.iter().any(|e| e.contains("Page 1") && e.contains("page_step")),
            "expected page_step error, got: {errors:?}"
        );
    }

    #[test]
    fn test_validate_rejects_page_jump_target_out_of_range() {
        // One page, so target index 1 does not exist.
        let json = r#"{
            "device": "one1",
            "pages": [{
                "buttons": [{"label": "PG", "color": "green", "type": "page_jump", "page": 1}]
            }],
            "active_page": 0
        }"#;

        let config = parse_migrated(json);
        let errors = config.validate().unwrap_err();
        assert!(
            errors.iter().any(|e| e.contains("Page 1") && e.contains("out of range (0-0)")),
            "expected page-target error, got: {errors:?}"
        );
    }

    #[test]
    fn test_validate_ignores_stale_page_fields_on_other_types() {
        // Type-gated: a stale `page` left behind by an editor type switch must not
        // block save (no input is rendered for it on a cc button).
        let json = r#"{
            "device": "one1",
            "pages": [{
                "buttons": [{"label": "OK", "cc": 20, "color": "green", "page": 99, "page_step": 0}]
            }],
            "active_page": 0
        }"#;

        assert!(parse_migrated(json).validate().is_ok());
    }

    #[test]
    fn rejects_per_page_global_channel_over_15() {
        // one1 = 1 button/page keeps every other check green.
        let json = r#"{
            "device": "one1",
            "pages": [{ "global_channel": 16, "buttons": [{"label": "B0", "cc": 20, "color": "green"}] }]
        }"#;
        let cfg = parse_migrated(json);
        let errs = cfg.validate().unwrap_err();
        assert!(errs.iter().any(|e| e.contains("page channel") && e.contains("Page 1")),
            "expected a Page 1 channel error, got {errs:?}");
    }

    #[test]
    fn accepts_per_page_global_channel_in_range() {
        let json = r#"{
            "device": "one1",
            "pages": [{ "global_channel": 15, "buttons": [{"label": "B0", "cc": 20, "color": "green"}] }]
        }"#;
        assert!(parse_migrated(json).validate().is_ok());
    }

    // --- cc_inc / cc_dec (#11) ---

    #[test]
    fn test_roundtrip_cc_inc_dec_buttons() {
        let json = r#"{
            "buttons": [
                {"label": "VOL+", "type": "cc_inc", "cc": 7, "cc_step": 5, "cc_min": 10, "cc_max": 100,
                 "cc_wrap": false, "cc_initial": 50, "flash_ms": 300, "color": "green"},
                {"label": "AMP", "type": "cc_dec", "cc": 30, "cc_slots": 4,
                 "cc_slot_colors": ["red", "green"], "cc_slot_names": ["MARSH", "FENDER"], "color": "white"}
            ]
        }"#;

        let config = parse_migrated(json);
        let b0 = &config.pages[0].buttons[0];
        assert_eq!(b0.message_type, MessageType::CcInc);
        assert_eq!(b0.cc, Some(7));
        assert_eq!(b0.cc_step, Some(5));
        assert_eq!(b0.cc_min, Some(10));
        assert_eq!(b0.cc_max, Some(100));
        assert_eq!(b0.cc_wrap, Some(false));
        assert_eq!(b0.cc_initial, Some(50));
        let b1 = &config.pages[0].buttons[1];
        assert_eq!(b1.message_type, MessageType::CcDec);
        assert_eq!(b1.cc_slots, Some(4));
        assert_eq!(b1.cc_slot_colors.as_ref().unwrap(), &vec![ButtonColor::Red, ButtonColor::Green]);
        assert_eq!(b1.cc_slot_names.as_ref().unwrap(), &vec!["MARSH".to_string(), "FENDER".to_string()]);

        let reserialized = serde_json::to_string(&config).unwrap();
        assert!(reserialized.contains("\"cc_inc\""));
        let config2: MidiCaptainConfig = serde_json::from_str(&reserialized).unwrap();
        assert_eq!(config2.pages[0].buttons[0].cc_step, Some(5));
        assert_eq!(config2.pages[0].buttons[0].cc_wrap, Some(false));
        assert_eq!(config2.pages[0].buttons[1].cc_slot_names.as_ref().unwrap().len(), 2);
        assert!(config2.validate().is_ok() || config2.validate().unwrap_err().iter().all(|e| e.contains("expected 10 buttons")));
    }

    #[test]
    fn test_deserialize_cc_step_in_keytimes_entries() {
        // Direction-only entries; cc-step fields ride on the button.
        let json = r#"{
            "buttons": [
                {"label": "AMP", "color": "white", "mode": "keytimes", "cc": 30, "cc_slots": 4,
                 "short": [{"down": [{"type": "cc_inc"}]}],
                 "long":  [{"down": [{"type": "cc_dec"}]}]}
            ]
        }"#;
        let config = parse_migrated(json);
        let btn = &config.pages[0].buttons[0];
        assert_eq!(btn.cc_slots, Some(4));
        let short_msg = &btn.short.as_ref().unwrap()[0].down.as_ref().unwrap()[0];
        let long_msg = &btn.long.as_ref().unwrap()[0].down.as_ref().unwrap()[0];
        assert!(matches!(short_msg, KeytimesMessage::CcInc(CcStepMessage { cc: None, .. })));
        assert!(matches!(long_msg, KeytimesMessage::CcDec(CcStepMessage { cc: None, .. })));
        let reserialized = serde_json::to_string(&config).unwrap();
        assert!(reserialized.contains(r#"{"type":"cc_inc"}"#));
    }

    #[test]
    fn test_validate_cc_step_fields_out_of_range() {
        let json = r#"{
            "device": "one1",
            "pages": [{"buttons": [
                {"label": "X", "color": "green", "type": "cc_inc", "cc_step": 0, "cc_slots": 17,
                 "cc_min": 100, "cc_max": 50, "cc_initial": 60, "cc_slot_names": ["TOOLONG"]}
            ]}],
            "active_page": 0
        }"#;
        let errs = parse_migrated(json).validate().unwrap_err();
        assert!(errs.iter().any(|e| e.contains("cc_step")), "{errs:?}");
        assert!(errs.iter().any(|e| e.contains("cc_slots")), "{errs:?}");
        assert!(errs.iter().any(|e| e.contains("cc_min") && e.contains("less than")), "{errs:?}");
        assert!(errs.iter().any(|e| e.contains("cc_initial")), "{errs:?}");
        assert!(errs.iter().any(|e| e.contains("exceeds 6 chars")), "{errs:?}");
    }

    #[test]
    fn test_encoder_push_is_a_button() {
        let json = r#"{
            "device": "std10",
            "pages": [{"buttons": [
                {"label": "1", "color": "white"}, {"label": "2", "color": "white"},
                {"label": "3", "color": "white"}, {"label": "4", "color": "white"},
                {"label": "5", "color": "white"}, {"label": "6", "color": "white"},
                {"label": "7", "color": "white"}, {"label": "8", "color": "white"},
                {"label": "9", "color": "white"}, {"label": "10", "color": "white"}],
              "encoder": {"enabled": true, "cc": 11, "label": "ENC",
                "push": {"enabled": true, "label": "TAPTEMPO", "type": "cc_inc", "cc": 14,
                         "cc_slots": 4, "messages_on": [{"type": "pc", "program": 3}]}}}],
            "active_page": 0
        }"#;
        let config = parse_migrated(json);
        let push = config.pages[0].encoder.as_ref().unwrap().push.as_ref().unwrap();
        assert!(push.enabled);
        assert_eq!(push.button.message_type, MessageType::CcInc);
        assert_eq!(push.button.cc_slots, Some(4));
        assert_eq!(push.button.messages_on.as_ref().map(|m| m.len()), Some(1));
        config.validate().unwrap(); // 8-char label and no color are fine on the push

        // Length counts characters, not UTF-8 bytes: 8 chars / 9 bytes is fine.
        parse_migrated(&json.replace("TAPTEMPO", "ÉCHO-MIX")).validate().unwrap();

        let bad = json.replace(r#""cc_slots": 4"#, r#""cc_slots": 17"#).replace("TAPTEMPO", "TOOLONGXX");
        let errs = parse_migrated(&bad).validate().unwrap_err();
        assert!(errs.iter().any(|e| e.contains("Encoder push cc_slots 17")), "{errs:?}");
        assert!(errs.iter().any(|e| e.contains("Encoder push label") && e.contains("8 chars")), "{errs:?}");

        // A disabled push is ignored by the firmware, so it doesn't block a save.
        let disabled = bad.replace(r#""push": {"enabled": true"#, r#""push": {"enabled": false"#);
        parse_migrated(&disabled).validate().unwrap();

        // Slot-name errors name the button, not the slot (the loop var used to shadow it).
        let slot = json.replace(r#""cc_slots": 4,"#, r#""cc_slots": 2, "cc_slot_names": ["LONGNAME", ""],"#);
        let errs = parse_migrated(&slot).validate().unwrap_err();
        assert!(errs.iter().any(|e| e == "Page 1, Encoder push slot 1 name 'LONGNAME' exceeds 6 chars"), "{errs:?}");
    }

    #[test]
    fn test_validate_cc_step_keytimes_button_gated_on_fields() {
        // A keytimes button carrying cc-step fields is checked like a cc_inc button.
        let json = r#"{
            "device": "one1",
            "pages": [{"buttons": [
                {"label": "X", "color": "green", "mode": "keytimes", "cc": 30, "cc_slots": 1,
                 "short": [{"down": [{"type": "cc_inc"}]}]}
            ]}],
            "active_page": 0
        }"#;
        let errs = parse_migrated(json).validate().unwrap_err();
        assert!(errs.iter().any(|e| e.contains("cc_slots")), "{errs:?}");
    }

    #[test]
    fn test_validate_ignores_stale_cc_step_fields_on_other_types() {
        // Type-gated: leftovers from an editor type switch must not block save.
        let json = r#"{
            "device": "one1",
            "pages": [{"buttons": [
                {"label": "OK", "cc": 20, "color": "green", "cc_step": 0, "cc_slots": 99, "cc_min": 100, "cc_max": 5}
            ]}],
            "active_page": 0
        }"#;
        assert!(parse_migrated(json).validate().is_ok());
    }

    // --- Per-LED styles (led_on / led_off / keytimes entry led) ---

    #[test]
    fn test_led_style_roundtrips() {
        let json = r#"{
            "device": "one1",
            "pages": [{"buttons": [
                {"label": "X", "color": "green", "cc": 20,
                 "led_on": {"pixels": ["red", "off", "white"], "animation": "spin", "speed_ms": 120},
                 "led_off": {"animation": "spin_ccw"}}
            ]}],
            "active_page": 0
        }"#;
        let config = parse_migrated(json);
        let b = &config.pages[0].buttons[0];
        let on = b.led_on.as_ref().unwrap();
        assert_eq!(on.pixels, Some(vec![CycleEntryColor::Red, CycleEntryColor::Off, CycleEntryColor::White]));
        assert_eq!(on.animation, Some(LedAnimation::Spin));
        assert_eq!(on.speed_ms, Some(120));
        assert_eq!(b.led_off.as_ref().unwrap().pixels, None);
        config.validate().unwrap();
        let out = serde_json::to_value(&config).unwrap();
        assert_eq!(out["pages"][0]["buttons"][0]["led_off"], serde_json::json!({"animation": "spin_ccw"}));
        assert!(out["pages"][0]["buttons"][0]["led_on"]["pixels"].is_array());
    }

    #[test]
    fn test_led_style_rejects_bad_animation_and_color() {
        let base = r#"{"device": "one1", "pages": [{"buttons": [
            {"label": "X", "color": "green", "led_on": LED}]}], "active_page": 0}"#;
        let parse = |led: &str| {
            let v = migrate_to_pages(serde_json::from_str(&base.replace("LED", led)).unwrap());
            serde_json::from_value::<MidiCaptainConfig>(v)
        };
        assert!(parse(r#"{"animation": "pulse"}"#).is_err());
        assert!(parse(r#"{"pixels": ["red", "pink", "blue"]}"#).is_err());
    }

    #[test]
    fn test_validate_led_style_ranges() {
        let json = r#"{
            "device": "one1",
            "pages": [{"buttons": [
                {"label": "X", "color": "green", "cc": 20,
                 "led_on": {"pixels": ["red", "blue"], "animation": "flash", "speed_ms": 49},
                 "led_off": {"pixels": ["red", "blue", "green", "white"], "speed_ms": 5001}},
                {"label": "Y", "color": "green", "mode": "keytimes",
                 "short": [{"led": {"pixels": ["red"]}}, {"led": {"speed_ms": 6000}}]}
            ]}],
            "active_page": 0
        }"#;
        let mut v: serde_json::Value = serde_json::from_str(json).unwrap();
        v["device"] = serde_json::json!("duo2");
        let errs = parse_migrated(&v.to_string()).validate().unwrap_err();
        assert!(errs.iter().any(|e| e == "Page 1, Button 1 led_on pixels must have exactly 3 colors (got 2)"), "{errs:?}");
        assert!(errs.iter().any(|e| e == "Page 1, Button 1 led_on speed_ms 49 out of range (50-5000)"), "{errs:?}");
        assert!(errs.iter().any(|e| e == "Page 1, Button 1 led_off pixels must have exactly 3 colors (got 4)"), "{errs:?}");
        assert!(errs.iter().any(|e| e == "Page 1, Button 1 led_off speed_ms 5001 out of range (50-5000)"), "{errs:?}");
        assert!(errs.iter().any(|e| e == "Page 1, Button 2 short entry 1 led pixels must have exactly 3 colors (got 1)"), "{errs:?}");
        assert!(errs.iter().any(|e| e == "Page 1, Button 2 short entry 2 led speed_ms 6000 out of range (50-5000)"), "{errs:?}");

        // Boundaries are accepted.
        let ok = r#"{"device": "one1", "pages": [{"buttons": [
            {"label": "X", "color": "green", "led_on": {"speed_ms": 50}, "led_off": {"speed_ms": 5000}}]}],
            "active_page": 0}"#;
        parse_migrated(ok).validate().unwrap();
    }
}
