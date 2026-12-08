import { writable, derived, get } from 'svelte/store';
import type { MidiCaptainConfig, ButtonConfig, ButtonLike, EncoderConfig, EncoderPush, ExpressionPedals, DeviceType, KeytimesEntry, KeytimesMessage, LedStyle, MessageType, Page } from './types';
import { validateConfig, keytimesUsesCcStep, buttonTurnsOff, ledStylesIgnored } from './validation';

interface FormState {
  config: MidiCaptainConfig;
  history: MidiCaptainConfig[];
  historyIndex: number;
  validationErrors: Map<string, string>;
  isDirty: boolean;
  // History index matching what was last loaded/saved; -1 once history trimming
  // drops it. Undo/redo back onto it is clean, anywhere else is dirty.
  savedIndex: number;
  // Per-page button tails / encoders stashed when shrinking to a smaller device,
  // so switching back restores them. Indexed by page.
  _hiddenButtons?: ButtonConfig[][];
  _hiddenEncoder?: (EncoderConfig | undefined)[];
}

const HISTORY_LIMIT = 50;
const DEBOUNCE_MS = 500;

// Initialize with first checkpoint. Canonical pages-only shape: one empty page.
const initialConfig: MidiCaptainConfig = {
  device: 'std10',
  active_page: 0,
  pages: [{ buttons: [] }],
};

// --- Active-page indirection (#15) ---
//
// The editor renders one page at a time. These helpers are the single place that
// resolves "the active page", so the rest of the store (and every component path)
// stays page-agnostic. When page-switching UI lands (P4), only `active_page`
// changes — every read/write here follows automatically.

function activePageIndex(cfg: MidiCaptainConfig): number {
  const len = cfg.pages?.length ?? 0;
  if (len === 0) return 0;
  const ap = cfg.active_page ?? 0;
  return Math.max(0, Math.min(len - 1, ap));
}

function activePage(cfg: MidiCaptainConfig): Page {
  return cfg.pages[activePageIndex(cfg)];
}

// Every button-shaped object on a page: the footswitches, then the encoder push.
function pageButtons(page: Page): ButtonLike[] {
  return page.encoder?.push ? [...page.buttons, page.encoder.push] : page.buttons;
}

// Paths whose first segment is page-scoped control-surface data get prefixed with
// the active page; device-wide paths (display, global_channel, usb_drive_name,
// midi_thru_*, dev_mode, long_press_threshold_ms) pass through unchanged.
const PAGE_SCOPED_PATH = /^(buttons|encoder|expression)(\.|\[|$)/;

function pageScopedPath(cfg: MidiCaptainConfig, path: string): string {
  if (!PAGE_SCOPED_PATH.test(path)) return path;
  return `pages[${activePageIndex(cfg)}].${path}`;
}

const initialState: FormState = {
  config: initialConfig,
  history: [initialConfig],  // Start with checkpoint
  historyIndex: 0,           // At first checkpoint
  validationErrors: new Map(),
  isDirty: false,
  savedIndex: 0,
};

const formState = writable<FormState>(initialState);

export { formState };
export const config = derived(formState, $state => $state.config);
// The page the editor is currently rendering. Components read page-scoped data
// (buttons/encoder/expression) from here rather than reaching into $config.
export const currentPage = derived(formState, $state => activePage($state.config));
export const isDirty = derived(formState, $state => $state.isDirty);
export const validationErrors = derived(formState, $state => $state.validationErrors);
export const canUndo = derived(formState, $state => $state.historyIndex > 0);
export const canRedo = derived(formState, $state =>
  $state.historyIndex < $state.history.length - 1
);

// Distinct, sorted list of select_group names already used in the config.
// Powers the autocomplete in ButtonRow's Select-Group input so users can pick
// an existing group rather than retype (and risk typos). Includes groups from
// buttons that aren't currently mode==select, since the form preserves the
// value across mode flips and we want it to remain suggestable.
export const selectGroupNames = derived(formState, $state => {
  const groups = new Set<string>();
  // Select groups are per-page; the editor only renders the active page, so
  // suggest groups from that page.
  const page = activePage($state.config);
  for (const btn of [...page.buttons, page.encoder?.push]) {
    if (btn?.select_group) {
      groups.add(btn.select_group);
    }
  }
  return Array.from(groups).sort();
});

let debounceTimer: ReturnType<typeof setTimeout> | null = null;

// Ephemeral UI-only ids attached to KeytimesEntry/KeytimesMessage objects so
// Svelte {#each} blocks can key by stable identity across structuredClone edits.
// Stripped from any config written to disk (see normalizeConfig).
let _uiIdCounter = 0;
function _nextUiId(): number {
  return ++_uiIdCounter;
}

// Walk a config and assign `__uiId` to any page / keytimes entry / message that lacks one.
// Mutates in place; safe to call on a freshly structuredCloned config.
function _attachUiIds(cfg: MidiCaptainConfig): void {
  const attach = (items: unknown) => {
    if (!Array.isArray(items)) return;
    for (const item of items as Array<Record<string, unknown>>) {
      if (typeof item.__uiId !== 'number') item.__uiId = _nextUiId();
    }
  };
  for (const page of cfg.pages ?? []) {
    if (typeof (page as Page).__uiId !== 'number') (page as Page).__uiId = _nextUiId();
    for (const btn of pageButtons(page)) {
      attach(btn.messages_on);
      attach(btn.messages_off);
      for (const cycle of ['short', 'long'] as const) {
        const entries = btn[cycle];
        attach(entries);
        for (const entry of entries ?? []) {
          attach(entry.down);
          attach(entry.up);
        }
      }
    }
  }
}

export function loadConfig(newConfig: MidiCaptainConfig) {
  // Ensure display always exists so DisplaySection can traverse into it.
  // Guarantee at least one page and clamp active_page so the pages[active]
  // paths that updateField builds are always traversable.
  const pages = newConfig.pages?.length ? newConfig.pages : [{ buttons: [] }];
  const active_page = Math.max(0, Math.min(pages.length - 1, newConfig.active_page ?? 0));
  const config = { ...newConfig, pages, active_page, display: newConfig.display ?? {} };
  const cloned = structuredClone(config);
  _attachUiIds(cloned);
  formState.update(_state => ({
    config: cloned,
    history: [structuredClone(cloned)],
    historyIndex: 0,
    validationErrors: new Map(),
    isDirty: false,
    savedIndex: 0,
  }));
}

/** Mark the current edits as saved (clears the dirty flag, keeps undo history). */
export function markSaved() {
  // Land any debounced edit in history first, so the saved checkpoint includes it
  // and the pending push can't flip the flag back to dirty.
  if (debounceTimer) {
    clearTimeout(debounceTimer);
    debounceTimer = null;
    formState.update(state => pushHistory(state));
  }
  formState.update(state => ({ ...state, isDirty: false, savedIndex: state.historyIndex }));
}

function pushHistory(state: FormState): FormState {
  // Clear any future history if we're not at the end
  const newHistory = state.history.slice(0, state.historyIndex + 1);
  
  // Add current config to history
  newHistory.push(structuredClone(state.config));
  
  // Limit history size
  let savedIndex = state.savedIndex;
  if (newHistory.length > HISTORY_LIMIT) {
    newHistory.shift();
    savedIndex -= 1;
  }
  // A saved checkpoint that was in the discarded redo tail is gone.
  if (savedIndex > state.historyIndex) savedIndex = -1;

  return {
    ...state,
    savedIndex,
    history: newHistory,
    historyIndex: newHistory.length - 1,
    isDirty: true,
  };
}

export function undo() {
  formState.update(state => {
    if (state.historyIndex <= 0) return state;
    
    const newIndex = state.historyIndex - 1;
    return {
      ...state,
      config: structuredClone(state.history[newIndex]),
      historyIndex: newIndex,
      isDirty: newIndex !== state.savedIndex,
    };
  });
}

export function redo() {
  formState.update(state => {
    if (state.historyIndex >= state.history.length - 1) return state;
    
    const newIndex = state.historyIndex + 1;
    return {
      ...state,
      config: structuredClone(state.history[newIndex]),
      historyIndex: newIndex,
      isDirty: newIndex !== state.savedIndex,
    };
  });
}

function setNestedValue(obj: any, path: string, value: any) {
  const parts = path.split('.');
  let current = obj;
  
  for (let i = 0; i < parts.length - 1; i++) {
    const part = parts[i];
    const arrayMatch = part.match(/(\w+)\[(\d+)\]/);
    
    if (arrayMatch) {
      const [, key, index] = arrayMatch;
      const idx = parseInt(index);
      
      // Check array exists and is valid
      if (!current[key]) {
        throw new Error(`Invalid path "${path}": ${key} does not exist`);
      }
      if (!Array.isArray(current[key])) {
        throw new Error(`Invalid path "${path}": ${key} is not an array`);
      }
      if (idx < 0 || idx >= current[key].length) {
        throw new Error(`Invalid path "${path}": index ${idx} out of bounds for ${key} (length ${current[key].length})`);
      }
      
      current = current[key][idx];
    } else {
      // Check object property exists
      if (current[part] === undefined || current[part] === null) {
        throw new Error(`Invalid path "${path}": ${part} does not exist`);
      }
      current = current[part];
    }
  }
  
  // Same checks for the last part
  const lastPart = parts[parts.length - 1];
  const arrayMatch = lastPart.match(/(\w+)\[(\d+)\]/);
  
  if (arrayMatch) {
    const [, key, index] = arrayMatch;
    const idx = parseInt(index);
    
    if (!current[key]) {
      throw new Error(`Invalid path "${path}": ${key} does not exist`);
    }
    if (!Array.isArray(current[key])) {
      throw new Error(`Invalid path "${path}": ${key} is not an array`);
    }
    if (idx < 0 || idx >= current[key].length) {
      throw new Error(`Invalid path "${path}": index ${idx} out of bounds for ${key} (length ${current[key].length})`);
    }
    
    current[key][idx] = value;
  } else {
    current[lastPart] = value;
  }
}

// Shared write path: set an absolute config path, validate, debounce a history
// checkpoint. updateField routes control-surface paths through the active-page
// regex; updatePageField prefixes explicitly (D6 — see PAGE_SCOPED_PATH note).
function _updateAtPath(absolutePath: string, value: any) {
  if (debounceTimer) {
    clearTimeout(debounceTimer);
  }

  formState.update(state => {
    const newConfig = structuredClone(state.config);
    setNestedValue(newConfig, absolutePath, value);

    return {
      ...state,
      config: newConfig,
      isDirty: true,
    };
  });

  validate();

  debounceTimer = setTimeout(() => {
    formState.update(state => pushHistory(state));
  }, DEBOUNCE_MS);
}

export function updateField(path: string, value: any) {
  const cfg = get(formState).config;
  _updateAtPath(pageScopedPath(cfg, path), value);
}

// Explicit per-page write (D6): always targets the active page, regardless of
// field name. Used by per-page UI (name; display override/global_channel in P4c).
export function updatePageField(path: string, value: any) {
  const cfg = get(formState).config;
  _updateAtPath(`pages[${activePageIndex(cfg)}].${path}`, value);
}

// --- Keytimes-entry and message-list helpers ---
//
// These wrap formState updates that change the *structure* of a button: keytimes
// cycle entries, and message lists (a keytimes entry's down/up, or a button's
// messages_on/messages_off). For leaf-value edits (color, dim, label, individual
// message fields), use updateField() with a dotted path.

function _defaultMessage(type: MessageType): KeytimesMessage {
  switch (type) {
    case 'cc':     return { type: 'cc', cc: 20, value: 127 };
    case 'note':   return { type: 'note', note: 60, velocity: 127 };
    case 'pc':     return { type: 'pc', program: 0 };
    case 'pc_inc': return { type: 'pc_inc', step: 1 };
    case 'pc_dec': return { type: 'pc_dec', step: 1 };
    // Direction-only (#11): cc/range/slots live on the button (see CC_STEP_FIELDS).
    case 'cc_inc': return { type: 'cc_inc' };
    case 'cc_dec': return { type: 'cc_dec' };
    case 'hid':    return { type: 'hid', action: 'send' };
    case 'page_inc': return { type: 'page_inc', page_step: 1 };
    case 'page_dec': return { type: 'page_dec', page_step: 1 };
    case 'page_jump': return { type: 'page_jump', page: 0 };
  }
}

// Walk a dotted path with [n] indexes ("short[2].down", "encoder.push") from obj.
// Undefined when any step is missing.
function _walk(obj: unknown, path: string): any {
  let cur: any = obj;
  for (const part of path.split('.')) {
    const m = part.match(/^(\w+)\[(\d+)\]$/);
    cur = m ? cur?.[m[1]]?.[parseInt(m[2])] : cur?.[part];
    if (cur === undefined || cur === null) return undefined;
  }
  return cur;
}

// buttonPath is page-relative: "buttons[3]" for a footswitch, "encoder.push" for
// the STD10 encoder push (which takes every button field).
function _updateButton(buttonPath: string, mutate: (btn: ButtonLike) => void) {
  formState.update(state => {
    const newConfig = structuredClone(state.config);
    const btn = _walk(activePage(newConfig), buttonPath) as ButtonLike | undefined;
    if (!btn) return state;
    mutate(btn);
    return { ...state, config: newConfig, isDirty: true };
  });
  validate();
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => formState.update(state => pushHistory(state)), DEBOUNCE_MS);
}

export function addKeytimesEntry(buttonPath: string, cycle: 'short' | 'long') {
  _updateButton(buttonPath, btn => {
    const arr = (btn[cycle] ?? []) as KeytimesEntry[];
    arr.push({ __uiId: _nextUiId() } as KeytimesEntry);
    btn[cycle] = arr;
  });
}

export function removeKeytimesEntry(buttonPath: string, cycle: 'short' | 'long', entryIndex: number) {
  _updateButton(buttonPath, btn => {
    const arr = btn[cycle];
    if (!Array.isArray(arr)) return;
    arr.splice(entryIndex, 1);
    if (arr.length === 0) {
      delete btn[cycle];
    } else {
      btn[cycle] = arr;
    }
  });
}

// Resolve a button-relative message-list path ("messages_on", "short[2].down") to
// the object holding the list and the list's key on it. Null when the holder is missing.
function _messageList(btn: ButtonLike, listPath: string): { holder: Record<string, unknown>; key: string } | null {
  const parts = listPath.split('.');
  const key = parts.pop()!;
  const holder = parts.length ? _walk(btn, parts.join('.')) : btn;
  return holder ? { holder, key } : null;
}

export function addMessage(buttonPath: string, listPath: string, msgType: MessageType = 'cc') {
  _updateButton(buttonPath, btn => {
    const list = _messageList(btn, listPath);
    if (!list) return;
    const messages = (list.holder[list.key] ?? []) as KeytimesMessage[];
    messages.push({ ..._defaultMessage(msgType), __uiId: _nextUiId() } as KeytimesMessage);
    list.holder[list.key] = messages;
  });
}

export function removeMessage(buttonPath: string, listPath: string, msgIndex: number) {
  _updateButton(buttonPath, btn => {
    const list = _messageList(btn, listPath);
    const messages = list?.holder[list.key];
    if (!list || !Array.isArray(messages)) return;
    messages.splice(msgIndex, 1);
    if (messages.length === 0) delete list.holder[list.key];
  });
}

export function setMessageType(buttonPath: string, listPath: string, msgIndex: number, newType: MessageType,
                               fields?: Record<string, unknown>) {
  // Replace the whole message with a default of the new type (plus any starting
  // fields), since type-specific fields don't overlap across types
  // (cc/value vs note/velocity vs program vs step vs key).
  _updateButton(buttonPath, btn => {
    const list = _messageList(btn, listPath);
    const messages = list?.holder[list.key];
    if (!Array.isArray(messages) || !messages[msgIndex]) return;
    // Keep the UI id so MessageList's keyed {#each} doesn't fall back to the index
    // (which can collide with another message's id: each_key_duplicate).
    const uiId = (messages[msgIndex] as { __uiId?: number }).__uiId;
    messages[msgIndex] = { ..._defaultMessage(newType), ...fields, __uiId: uiId ?? _nextUiId() } as KeytimesMessage;
  });
}

export function syncButtonStates(buttonPath: string, keytimes: number) {
  if (debounceTimer) {
    clearTimeout(debounceTimer);
    debounceTimer = null;
  }

  formState.update(state => {
    const newConfig = structuredClone(state.config);
    const btn = _walk(activePage(newConfig), buttonPath) as ButtonLike | undefined;
    if (!btn) return state;

    if (keytimes <= 1) {
      delete btn.keytimes;
      delete btn.states;
    } else {
      btn.keytimes = keytimes;
      const current = btn.states ?? [];
      if (current.length < keytimes) {
        while (current.length < keytimes) current.push({});
      } else if (current.length > keytimes) {
        current.length = keytimes;
      }
      btn.states = current;
    }

    return { ...state, config: newConfig, isDirty: true };
  });

  validate();
  formState.update(state => pushHistory(state));
}

function createDefaultButton(index: number): ButtonConfig {
  return {
    label: `BTN${index}`,
    cc: 20 + index,
    color: 'white',
    off_mode: 'dim',
  };
}

function createDefaultButtons(startIndex: number, endIndex: number): ButtonConfig[] {
  const defaults: ButtonConfig[] = [];
  for (let i = startIndex; i <= endIndex; i++) {
    defaults.push(createDefaultButton(i));
  }
  return defaults;
}

// Slice/pad a button array to exactly `count` entries.
function padButtons(buttons: ButtonConfig[], count: number): ButtonConfig[] {
  const out = buttons.slice(0, count);
  while (out.length < count) out.push(createDefaultButton(out.length));
  return out;
}

// Button count per device type
const DEVICE_BUTTON_COUNT: Record<DeviceType, number> = {
  one1: 1,
  duo2: 2,
  nano4: 4,
  mini6: 6,
  std10: 10,
};

// Whether a device supports encoder
const DEVICE_HAS_ENCODER: Record<DeviceType, boolean> = {
  one1: false,
  duo2: false,
  nano4: false,
  mini6: false,
  std10: true,
};

// Whether a device supports expression pedals
export const DEVICE_HAS_EXPRESSION: Record<DeviceType, boolean> = {
  one1: false,
  duo2: false,
  nano4: false,
  mini6: false,
  std10: true,
};

// Whether a device has a TFT display (for display settings)
export const DEVICE_HAS_TFT: Record<DeviceType, boolean> = {
  one1: false,
  duo2: false,
  nano4: true,
  mini6: true,
  std10: true,
};

export function setDevice(deviceType: DeviceType) {
  formState.update(state => {
    const currentDevice = state.config.device;
    const targetCount = DEVICE_BUTTON_COUNT[deviceType];
    const hasEncoder = DEVICE_HAS_ENCODER[deviceType];

    // Same device: no-op
    if (deviceType === currentDevice) {
      return state;
    }

    const newState = { ...state };
    // Device button count and encoder support apply to EVERY page — a config has
    // one device, so all pages share the same control-surface shape.
    const pages = structuredClone(state.config.pages);

    // First-time initialization (no current device set): just size each page.
    if (!currentDevice) {
      for (const page of pages) {
        page.buttons = padButtons(page.buttons, targetCount);
        if (!hasEncoder && page.encoder) page.encoder = { ...page.encoder, enabled: false };
      }
      newState.config = { ...state.config, device: deviceType, pages };
      return pushHistory(newState);
    }

    const currentCount = DEVICE_BUTTON_COUNT[currentDevice];

    if (targetCount < currentCount) {
      // Shrinking: stash each page's truncated tail + encoder so switching back restores them.
      const hiddenButtons: ButtonConfig[][] = [];
      const hiddenEncoder: (EncoderConfig | undefined)[] = [];
      pages.forEach((page, i) => {
        hiddenButtons[i] = page.buttons.slice(targetCount);
        hiddenEncoder[i] = DEVICE_HAS_ENCODER[currentDevice] ? structuredClone(page.encoder) : undefined;
        page.buttons = page.buttons.slice(0, targetCount);
        if (!hasEncoder && page.encoder) page.encoder = { ...page.encoder, enabled: false };
      });
      newState._hiddenButtons = hiddenButtons;
      newState._hiddenEncoder = hiddenEncoder;
    } else {
      // Growing: restore stashed tails (per page) or pad with defaults.
      pages.forEach((page, i) => {
        const base = padButtons(page.buttons, currentCount);
        const extra = state._hiddenButtons?.[i] ?? createDefaultButtons(currentCount, targetCount - 1);
        page.buttons = [...base, ...extra].slice(0, targetCount);
        if (hasEncoder) {
          page.encoder = state._hiddenEncoder?.[i] ?? page.encoder;
        }
      });
      delete newState._hiddenButtons;
      delete newState._hiddenEncoder;
    }

    newState.config = { ...state.config, device: deviceType, pages };
    return pushHistory(newState);
  });
}

// --- Page CRUD helpers (#15 P4a) ---
//
// Each helper is one immediate history checkpoint (like syncButtonStates), so
// undo/redo steps page-wise. A pending debounced field-edit checkpoint is
// folded into the CRUD checkpoint (its config state is included in the push).
// `mutate` returns false to abort (no state change, no dirty, no history).

export const PAGE_CAP = 20;

function _commitConfigMutation(mutate: (cfg: MidiCaptainConfig) => boolean | void) {
  if (debounceTimer) {
    clearTimeout(debounceTimer);
    debounceTimer = null;
  }
  formState.update(state => {
    const newConfig = structuredClone(state.config);
    if (mutate(newConfig) === false) return state;
    _attachUiIds(newConfig);
    return pushHistory({ ...state, config: newConfig });
  });
  validate();
}

/** Replace the whole config as one undo step: the assistant's edits (#230). */
export function replaceConfig(next: MidiCaptainConfig) {
  _commitConfigMutation(cfg => {
    const target = cfg as unknown as Record<string, unknown>;
    for (const key of Object.keys(target)) delete target[key];
    Object.assign(target, structuredClone(next));
    // Same guarantees loadConfig gives the form: display exists, active_page is in range.
    cfg.display ??= {};
    cfg.active_page = Math.max(0, Math.min(cfg.pages.length - 1, cfg.active_page ?? 0));
  });
}

export function setActivePage(index: number) {
  _commitConfigMutation(cfg => {
    const clamped = Math.max(0, Math.min((cfg.pages?.length ?? 1) - 1, index));
    if (clamped === (cfg.active_page ?? 0)) return false;
    cfg.active_page = clamped;
  });
}

// The firmware's defaults for a page with no encoder block (code.py switch_page).
const DEFAULT_ENCODER: EncoderConfig = {
  enabled: true, cc: 11, label: 'ENC', min: 0, max: 127, initial: 64,
  push: { enabled: true, cc: 14, label: 'PUSH', mode: 'momentary' },
};

// The firmware's defaults for a page with no expression block (code.py switch_page):
// both off, since an empty jack floats and would send a stream of CCs (#160).
export const DEFAULT_EXPRESSION: ExpressionPedals = {
  exp1: { enabled: false, cc: 12, label: 'EXP1', min: 0, max: 127, polarity: 'normal', threshold: 2 },
  exp2: { enabled: false, cc: 13, label: 'EXP2', min: 0, max: 127, polarity: 'normal', threshold: 2 },
};

// Edit one expression pedal field on the active page. A page without the block
// shows DEFAULT_EXPRESSION; its first edit writes the block, starting from those.
export function updateExpressionField(pedal: 'exp1' | 'exp2', field: string, value: any) {
  if (get(currentPage).expression) {
    updateField(`expression.${pedal}.${field}`, value);
    return;
  }
  const block = structuredClone(DEFAULT_EXPRESSION);
  (block[pedal] as Record<string, any>)[field] = value;
  updateField('expression', block);
}

export function addPage() {
  _commitConfigMutation(cfg => {
    if (cfg.pages.length >= PAGE_CAP) return false;
    // Size the new page to the device (reuse the setDevice sizing table);
    // fall back to the active page's shape if device is somehow unset.
    const count = cfg.device
      ? DEVICE_BUTTON_COUNT[cfg.device]
      : activePage(cfg).buttons.length;
    const page: Page = { buttons: createDefaultButtons(0, count - 1) };
    // Same defaults the firmware uses for a page without an encoder block.
    if (cfg.device && DEVICE_HAS_ENCODER[cfg.device]) page.encoder = structuredClone(DEFAULT_ENCODER);
    cfg.pages.push(page);
    cfg.active_page = cfg.pages.length - 1;
  });
}

export function duplicatePage(index: number) {
  _commitConfigMutation(cfg => {
    if (cfg.pages.length >= PAGE_CAP) return false;
    const src = cfg.pages[index];
    if (!src) return false;
    const clone = structuredClone(src);
    // The clone carries the source's __uiIds (page + nested keytimes) — strip
    // them so _attachUiIds stamps a fresh identity for every level.
    _stripUiIds(clone);
    cfg.pages.splice(index + 1, 0, clone);
    cfg.active_page = index + 1;
  });
}

// Insert an imported template page after the active page and switch to it.
// The value comes from import_page_template (already device-validated in Rust);
// __uiIds are stripped then re-stamped by _commitConfigMutation, same as duplicate.
export function addPageFromTemplate(page: unknown) {
  _commitConfigMutation(cfg => {
    if (cfg.pages.length >= PAGE_CAP) return false;
    const clone = structuredClone(page) as Page;
    _stripUiIds(clone);
    const at = activePageIndex(cfg) + 1;
    cfg.pages.splice(at, 0, clone);
    cfg.active_page = at;
  });
}

// A __uiId-stripped deep clone of the active page, for export as a template.
export function activePageForExport(): Page {
  const cfg = get(formState).config;
  const clone = structuredClone(cfg.pages[activePageIndex(cfg)]);
  _stripUiIds(clone);
  return clone;
}

export function deletePage(index: number) {
  _commitConfigMutation(cfg => {
    if (cfg.pages.length <= 1) return false; // D3: never produce an unsaveable config
    if (!cfg.pages[index]) return false;
    cfg.pages.splice(index, 1);
    const ap = cfg.active_page ?? 0;
    cfg.active_page = Math.min(ap > index ? ap - 1 : ap, cfg.pages.length - 1);
  });
}

export function movePage(from: number, to: number) {
  _commitConfigMutation(cfg => {
    const len = cfg.pages.length;
    if (from === to || from < 0 || to < 0 || from >= len || to >= len) return false;
    // Track the active page by object identity so it survives the reorder.
    const activeObj = cfg.pages[activePageIndex(cfg)];
    const [moved] = cfg.pages.splice(from, 1);
    cfg.pages.splice(to, 0, moved);
    cfg.active_page = cfg.pages.indexOf(activeObj);
  });
}

// The cc-step field subset of a button, cleaned for save: SLOT mode (cc_slots set)
// drops cc_step; STEP mode drops cc_slots and the slot tables; an all-empty
// cc_slot_names array is dropped.
function ccStepFields(btn: ButtonLike): Partial<ButtonLike> {
  const { cc, cc_step, cc_slots, cc_min, cc_max, cc_wrap, cc_initial, cc_slot_colors, cc_slot_names } = btn;
  const slotMode = cc_slots !== undefined;
  const names = cc_slot_names?.some(n => n !== '') ? cc_slot_names : undefined;
  return {
    ...(cc !== undefined && { cc }),
    ...(!slotMode && cc_step !== undefined && { cc_step }),
    ...(slotMode && { cc_slots }),
    ...(cc_min !== undefined && { cc_min }),
    ...(cc_max !== undefined && { cc_max }),
    ...(cc_wrap !== undefined && { cc_wrap }),
    ...(cc_initial !== undefined && { cc_initial }),
    ...(slotMode && cc_slot_colors !== undefined && { cc_slot_colors }),
    ...(slotMode && names !== undefined && { cc_slot_names: names }),
  };
}

// Save shape of a LedStyle: 'solid' is the default animation and speed_ms only
// applies to moving animations, so both drop; an all-default style drops entirely.
export function normalizeLedStyle(style: LedStyle | undefined): LedStyle | undefined {
  if (!style) return undefined;
  const moving = style.animation !== undefined && style.animation !== 'solid';
  const out: LedStyle = {
    ...(style.pixels !== undefined && { pixels: style.pixels }),
    ...(moving && { animation: style.animation }),
    ...(moving && style.speed_ms !== undefined && { speed_ms: style.speed_ms }),
  };
  return Object.keys(out).length > 0 ? out : undefined;
}

// Per-LED styles: led_on/led_off go where the firmware ignores them (keytimes
// and CC+/CC- SLOT buttons, see ledStylesIgnored); keytimes entries keep a
// normalized `led`. Runs on the type-normalized button, keeping key order.
function normalizeButtonLeds(btn: ButtonLike): ButtonLike {
  const out: ButtonLike = { ...btn };
  const ignored = ledStylesIgnored(btn);
  for (const field of ['led_on', 'led_off'] as const) {
    if (!(field in out)) continue;
    const style = ignored ? undefined : normalizeLedStyle(out[field]);
    if (style) out[field] = style;
    else delete out[field];
  }
  if (btn.mode === 'keytimes') {
    for (const cycle of ['short', 'long'] as const) {
      const entries = out[cycle];
      if (!entries) continue;
      out[cycle] = entries.map((entry) => {
        if (!('led' in entry)) return entry;
        const e = { ...entry };
        const style = normalizeLedStyle(e.led);
        if (style) e.led = style;
        else delete e.led;
        return e;
      });
    }
  }
  return out;
}

function normalizeButton(btn: ButtonLike): ButtonLike {
  return normalizeButtonLeds(normalizeButtonFields(btn));
}

// Strip type-specific fields that don't belong to the button's current type.
// Prevents stale cc/note/program/etc. from accumulating in the saved JSON when
// the user switches a button's type.
function normalizeButtonFields(btn: ButtonLike): ButtonLike {
  // mode: "keytimes" carries its message data inside short[]/long[] entries,
  // not at the top of the button. Strip all legacy per-type fields here so
  // serialized JSON stays clean if the user toggled the button through other
  // modes before settling on keytimes. Exception (#11): cc_inc/cc_dec entries
  // are direction-only, so their cc-step fields stay on the button.
  if (btn.mode === 'keytimes') {
    const { cc, cc_on, cc_off, note, velocity_on, velocity_off, program, pc_step, flash_ms,
            cc_step, cc_slots, cc_min, cc_max, cc_wrap, cc_initial, cc_slot_colors, cc_slot_names,
            hid_action, hid_key, hid_modifier, hid_delay_ms, messages_on, messages_off,
            select_group, select_repress, keytimes, states, type, ...common } = btn;
    return {
      ...common,
      ...(keytimesUsesCcStep(btn) && ccStepFields(btn)),
      ...(btn.short !== undefined && { short: btn.short }),
      ...(btn.long !== undefined && { long: btn.long }),
      ...(btn.long_press_threshold_ms !== undefined && { long_press_threshold_ms: btn.long_press_threshold_ms }),
    };
  }

  // Non-keytimes modes: keytimes/states are deprecated but still functional in v2.0.
  // Strip the new-mode-only fields (short/long/long_press_threshold_ms and the
  // host-sync listen CCs) if they leaked in, and messages_off when the button
  // never turns off (the form keeps it across a mode flip, like select_group).
  const { short: _short, long: _long, long_press_threshold_ms: _lpt,
          short_cc_receive: _scr, long_cc_receive: _lcr, messages_off, ...rest } = btn;
  const btnWithoutKeytimesFields: ButtonLike = {
    ...rest,
    ...(messages_off !== undefined && buttonTurnsOff(btn) && { messages_off }),
  };
  const type = btnWithoutKeytimesFields.type ?? 'cc';
  const { cc, cc_on, cc_off, note, velocity_on, velocity_off, program, pc_step, flash_ms,
          cc_step, cc_slots, cc_min, cc_max, cc_wrap, cc_initial, cc_slot_colors, cc_slot_names,
          hid_action, hid_key, hid_modifier, hid_delay_ms,
          select_group, select_repress, ...common } = btnWithoutKeytimesFields;

  // Select mode (radio-group) is valid only on PC and CC. select_group/select_repress
  // are stripped on serialize when mode != 'select' so the JSON stays clean even if
  // the form preserved them across mode flips.
  const isSelectMode = common.mode === 'select';
  const selectFields = isSelectMode ? {
    ...(select_group !== undefined && { select_group }),
    ...(select_repress !== undefined && { select_repress }),
  } : {};

  switch (type) {
    case 'cc':
      return {
        ...common,
        ...(cc !== undefined && { cc }),
        ...(cc_on !== undefined && { cc_on }),
        ...(cc_off !== undefined && { cc_off }),
        ...selectFields,
      };
    case 'note':
      return {
        ...common,
        ...(note !== undefined && { note }),
        ...(velocity_on !== undefined && { velocity_on }),
        ...(velocity_off !== undefined && { velocity_off }),
      };
    case 'pc': {
      const pcFlashMode = common.mode === undefined || common.mode === 'flash';
      return {
        ...common,
        ...(program !== undefined && { program }),
        ...(pcFlashMode && flash_ms !== undefined && { flash_ms }),
        ...selectFields,
      };
    }
    case 'pc_inc':
    case 'pc_dec': {
      const pcFlashMode = common.mode === undefined || common.mode === 'flash';
      return {
        ...common,
        ...(pc_step !== undefined && { pc_step }),
        ...(pcFlashMode && flash_ms !== undefined && { flash_ms }),
      };
    }
    case 'cc_inc':
    case 'cc_dec':
      // flash_ms only matters in STEP mode (the LED flashes per press); SLOT mode stays lit.
      return {
        ...common,
        ...ccStepFields(btn),
        ...(cc_slots === undefined && flash_ms !== undefined && { flash_ms }),
      };
    case 'hid':
      return {
        ...common,
        ...(hid_action !== undefined && { hid_action }),
        ...(hid_key !== undefined && { hid_key }),
        ...(hid_modifier !== undefined && { hid_modifier }),
        ...(hid_delay_ms !== undefined && { hid_delay_ms }),
      };
    default:
      return btn;
  }
}

// Recursively strip ephemeral `__uiId` markers from a deep-cloned config so they
// never reach the on-disk JSON. Operates on the input in place.
function _stripUiIds(value: unknown): void {
  if (Array.isArray(value)) {
    for (const v of value) _stripUiIds(v);
  } else if (value && typeof value === 'object') {
    delete (value as Record<string, unknown>).__uiId;
    for (const v of Object.values(value)) _stripUiIds(v);
  }
}

export function normalizeConfig(cfg: MidiCaptainConfig): MidiCaptainConfig {
  // Deep clone so the ephemeral `__uiId` strip below (and any other mutations)
  // don't reach back into the live store.
  const cloned = structuredClone(cfg);
  // Normalize each page's buttons; strip empty per-page display overrides.
  const normalized: MidiCaptainConfig = {
    ...cloned,
    pages: cloned.pages.map(page => {
      const p: Page = { ...page, buttons: page.buttons.map(b => normalizeButton(b) as ButtonConfig) };
      // The push normalizes like a footswitch; `enabled` is push-only, so it
      // rides around normalizeButton.
      if (p.encoder?.push) {
        const { enabled, ...push } = p.encoder.push;
        p.encoder = { ...p.encoder, push: { enabled, ...normalizeButton(push) } as EncoderPush };
      }
      if (p.display && Object.values(p.display).every(v => v === undefined)) {
        delete p.display;
      }
      if (p.name === '') {
        delete p.name;
      }
      if (p.global_channel === undefined) {
        delete p.global_channel;
      }
      return p;
    }),
  };
  // Strip device-wide display if no fields were set (avoids writing `"display": {}`)
  if (normalized.display && Object.values(normalized.display).every(v => v === undefined)) {
    delete normalized.display;
  }
  // Drop UI-only stable-key markers attached to keytimes entries/messages.
  _stripUiIds(normalized);
  return normalized;
}

export function validate() {
  const state = get(formState);
  const result = validateConfig(state.config);
  
  formState.update(s => ({
    ...s,
    validationErrors: result.errors,
  }));
  
  return result.isValid;
}
