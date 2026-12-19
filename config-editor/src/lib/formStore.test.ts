import { describe, it, expect, vi } from 'vitest';
import { get } from 'svelte/store';
import { formState, loadConfig, normalizeConfig, setActivePage, isDirty, canUndo, undo, currentPage, addPage, duplicatePage, deletePage, movePage, updatePageField, PAGE_CAP, addPageFromTemplate, markSaved, updateField, addMessage, removeMessage, setMessageType, addKeytimesEntry, removeKeytimesEntry, syncButtonStates, selectGroupNames, normalizeLedStyle, updateExpressionField, DEFAULT_EXPRESSION } from './formStore';
import type { MidiCaptainConfig, DeviceType, Page } from './types';

// Minimal valid config: one1 = 1 button per page, so validation stays green.
export function makeConfig(pageCount = 2, device: DeviceType = 'one1'): MidiCaptainConfig {
  const pages = Array.from({ length: pageCount }, (_, i) => ({
    name: `P${i}`,
    buttons: [{ label: `B${i}`, cc: 20 + i, color: 'green' as const }],
  }));
  return { device, active_page: 0, pages };
}

describe('page __uiId stamping', () => {
  it('loadConfig stamps a distinct __uiId on every page', () => {
    loadConfig(makeConfig(2));
    const pages = get(formState).config.pages as Page[];
    expect(typeof pages[0].__uiId).toBe('number');
    expect(typeof pages[1].__uiId).toBe('number');
    expect(pages[0].__uiId).not.toBe(pages[1].__uiId);
  });

  it('normalizeConfig strips page __uiIds from save output', () => {
    loadConfig(makeConfig(1));
    const out = normalizeConfig(get(formState).config);
    expect('__uiId' in out.pages[0]).toBe(false);
  });
});

describe('setActivePage', () => {
  it('switches the rendered page and marks dirty (D2)', () => {
    loadConfig(makeConfig(3));
    setActivePage(2);
    expect(get(formState).config.active_page).toBe(2);
    expect(get(currentPage).name).toBe('P2');
    expect(get(isDirty)).toBe(true);
  });

  it('clamps out-of-range indices', () => {
    loadConfig(makeConfig(3));
    setActivePage(99);
    expect(get(formState).config.active_page).toBe(2);
    setActivePage(-5);
    expect(get(formState).config.active_page).toBe(0);
  });

  it('no-ops when selecting the already-active page', () => {
    loadConfig(makeConfig(2));
    setActivePage(0);
    expect(get(isDirty)).toBe(false);
    expect(get(canUndo)).toBe(false);
  });

  it('is a single undo checkpoint', () => {
    loadConfig(makeConfig(2));
    setActivePage(1);
    expect(get(canUndo)).toBe(true);
    undo();
    expect(get(formState).config.active_page).toBe(0);
  });
});

describe('addPage', () => {
  it('appends a device-sized page and switches to it', () => {
    loadConfig(makeConfig(1)); // one1 → 1 button per page
    addPage();
    const cfg = get(formState).config;
    expect(cfg.pages).toHaveLength(2);
    expect(cfg.active_page).toBe(1);
    expect(cfg.pages[1].buttons).toHaveLength(1);
    expect(get(isDirty)).toBe(true);
  });

  it('no-ops at the 20-page cap', () => {
    loadConfig(makeConfig(20));
    addPage();
    expect(get(formState).config.pages).toHaveLength(20);
    expect(get(isDirty)).toBe(false);
  });

  it('is undoable', () => {
    loadConfig(makeConfig(1));
    addPage();
    undo();
    expect(get(formState).config.pages).toHaveLength(1);
  });
});

describe('updateExpressionField', () => {
  it('writes the block, off by default, on the first edit of a page without one (#160)', () => {
    loadConfig(makeConfig(2, 'std10'));
    updateExpressionField('exp2', 'enabled', true);
    const pages = get(formState).config.pages;
    expect(pages[0].expression).toEqual({ ...DEFAULT_EXPRESSION, exp2: { ...DEFAULT_EXPRESSION.exp2, enabled: true } });
    expect(DEFAULT_EXPRESSION.exp1.enabled).toBe(false);
    expect(DEFAULT_EXPRESSION.exp2.enabled).toBe(false);
    expect(pages[1].expression).toBeUndefined();
  });

  it('edits one field of an existing block', () => {
    const cfg = makeConfig(1, 'std10');
    cfg.pages[0].expression = structuredClone(DEFAULT_EXPRESSION);
    loadConfig(cfg);
    updateExpressionField('exp1', 'cc', 7);
    const exp = get(formState).config.pages[0].expression!;
    expect(exp.exp1.cc).toBe(7);
    expect(exp.exp2).toEqual(DEFAULT_EXPRESSION.exp2);
  });
});

describe('duplicatePage', () => {
  it('inserts a deep copy after the source and switches to it', () => {
    loadConfig(makeConfig(2));
    duplicatePage(0);
    const cfg = get(formState).config;
    expect(cfg.pages).toHaveLength(3);
    expect(cfg.pages[1].name).toBe('P0');
    expect(cfg.active_page).toBe(1);
    // Deep copy: editing the duplicate must not touch the source.
    cfg.pages[1].buttons[0].label = 'EDIT';
    expect(cfg.pages[0].buttons[0].label).toBe('B0');
  });

  it('gives the duplicate a fresh __uiId (no shared {#each} keys)', () => {
    loadConfig(makeConfig(1));
    duplicatePage(0);
    const pages = get(formState).config.pages as Page[];
    expect(typeof pages[1].__uiId).toBe('number');
    expect(pages[1].__uiId).not.toBe(pages[0].__uiId);
  });

  it('no-ops at the cap', () => {
    loadConfig(makeConfig(20));
    duplicatePage(0);
    expect(get(formState).config.pages).toHaveLength(20);
    expect(get(isDirty)).toBe(false);
  });
});

describe('deletePage', () => {
  it('refuses to delete the last page (D3)', () => {
    loadConfig(makeConfig(1));
    deletePage(0);
    expect(get(formState).config.pages).toHaveLength(1);
    expect(get(isDirty)).toBe(false);
  });

  it('re-clamps active_page when deleting the active last page', () => {
    loadConfig(makeConfig(3));
    setActivePage(2);
    deletePage(2);
    const cfg = get(formState).config;
    expect(cfg.pages).toHaveLength(2);
    expect(cfg.active_page).toBe(1);
  });

  it('keeps the active page stable when deleting an earlier page', () => {
    loadConfig(makeConfig(3));
    setActivePage(2);
    deletePage(0);
    expect(get(formState).config.active_page).toBe(1);
    expect(get(currentPage).name).toBe('P2');
  });
});

describe('movePage', () => {
  it('reorders pages', () => {
    loadConfig(makeConfig(3));
    movePage(0, 2);
    expect(get(formState).config.pages.map(p => p.name)).toEqual(['P1', 'P2', 'P0']);
  });

  it('active_page follows the moved page', () => {
    loadConfig(makeConfig(3)); // active = 0 (P0)
    movePage(0, 2);
    expect(get(formState).config.active_page).toBe(2);
    expect(get(currentPage).name).toBe('P0');
  });

  it('active_page follows when another page moves across it', () => {
    loadConfig(makeConfig(3));
    setActivePage(1); // P1
    movePage(2, 0);   // P2 jumps to front; P1 shifts right
    expect(get(currentPage).name).toBe('P1');
    expect(get(formState).config.active_page).toBe(2);
  });

  it('no-ops on invalid indices', () => {
    loadConfig(makeConfig(2));
    movePage(0, 5);
    expect(get(isDirty)).toBe(false);
  });
});

describe('updatePageField (D6)', () => {
  it('writes to the active page only', () => {
    loadConfig(makeConfig(2));
    setActivePage(1);
    updatePageField('name', 'Solo');
    const cfg = get(formState).config;
    expect(cfg.pages[1].name).toBe('Solo');
    expect(cfg.pages[0].name).toBe('P0');
    expect(get(isDirty)).toBe(true);
  });
});

describe('normalizeConfig page fields', () => {
  it('strips empty page names from save output', () => {
    loadConfig(makeConfig(1));
    updatePageField('name', '');
    const out = normalizeConfig(get(formState).config);
    expect('name' in out.pages[0]).toBe(false);
  });

  it('normalizeConfig drops a per-page global_channel that was cleared to undefined', () => {
    const cfg = {
      device: 'one1', active_page: 0,
      pages: [{ name: 'Home', global_channel: undefined, buttons: [{ label: 'B0', cc: 20, color: 'green' }] }],
    } as never;
    const out = normalizeConfig(cfg);
    expect('global_channel' in out.pages[0]).toBe(false);
  });
});

describe('addPageFromTemplate (P4d)', () => {
  it('inserts the page after the active page, stamps a fresh __uiId, and switches to it', () => {
    // Seed a 1-page one1 config via the same load path the other CRUD tests use.
    loadConfig({ device: 'one1', active_page: 0,
      pages: [{ name: 'Home', buttons: [{ label: 'B0', cc: 20, color: 'green' }] }] } as never);
    addPageFromTemplate({ name: 'Tmpl', buttons: [{ label: 'T0', cc: 30, color: 'red' }] });
    const cfg = get(formState).config;
    expect(cfg.pages).toHaveLength(2);
    expect(cfg.pages[1].name).toBe('Tmpl');
    expect(cfg.active_page).toBe(1);
    expect(typeof (cfg.pages[1] as any).__uiId).toBe('number');
  });

  it('is a no-op at the 20-page cap', () => {
    const pages = Array.from({ length: PAGE_CAP }, (_, i) =>
      ({ name: `P${i}`, buttons: [{ label: 'B', cc: 20, color: 'green' }] }));
    loadConfig({ device: 'one1', active_page: 0, pages } as never);
    addPageFromTemplate({ buttons: [{ label: 'X', cc: 1, color: 'green' }] });
    expect(get(formState).config.pages).toHaveLength(PAGE_CAP);
  });
});

describe('cc_inc / cc_dec normalization (#11)', () => {
  function withButton(btn: Record<string, unknown>): MidiCaptainConfig {
    return {
      device: 'one1', active_page: 0,
      pages: [{ buttons: [{ label: 'X', color: 'green', ...btn } as never] }],
    };
  }

  it('STEP mode keeps cc/step/range/wrap/initial and flash_ms, drops slot tables', () => {
    loadConfig(withButton({
      type: 'cc_inc', cc: 7, cc_step: 5, cc_min: 10, cc_max: 100, cc_wrap: false, cc_initial: 50,
      flash_ms: 300, cc_slot_colors: ['red'], cc_slot_names: ['A'], cc_on: 127, cc_off: 0,
    }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out).toEqual({
      label: 'X', color: 'green', type: 'cc_inc', cc: 7, cc_step: 5, cc_min: 10, cc_max: 100,
      cc_wrap: false, cc_initial: 50, flash_ms: 300,
    });
  });

  it('SLOT mode keeps cc_slots + tables and drops cc_step and flash_ms', () => {
    loadConfig(withButton({
      type: 'cc_dec', cc: 30, cc_slots: 3, cc_step: 9, flash_ms: 300,
      cc_slot_colors: ['red', 'green', 'blue'], cc_slot_names: ['A', '', 'C'],
    }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.cc_slots).toBe(3);
    expect(out.cc_step).toBeUndefined();
    expect(out.flash_ms).toBeUndefined();
    expect(out.cc_slot_colors).toEqual(['red', 'green', 'blue']);
    expect(out.cc_slot_names).toEqual(['A', '', 'C']);
  });

  it('drops an all-empty cc_slot_names array', () => {
    loadConfig(withButton({ type: 'cc_inc', cc: 30, cc_slots: 2, cc_slot_names: ['', ''] }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.cc_slot_names).toBeUndefined();
  });

  it('keytimes button keeps the shared cc-step fields when an entry fires cc_inc', () => {
    loadConfig(withButton({
      mode: 'keytimes', cc: 30, cc_slots: 4, cc_slot_colors: ['red', 'green', 'blue', 'yellow'],
      short: [{ down: [{ type: 'cc_inc' }] }], long: [{ down: [{ type: 'cc_dec' }] }],
    }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.cc).toBe(30);
    expect(out.cc_slots).toBe(4);
    expect(out.cc_slot_colors).toHaveLength(4);
    expect(out.short?.[0].down?.[0]).toEqual({ type: 'cc_inc' });
  });

  it('keytimes button without cc_inc/cc_dec entries strips stale cc-step fields', () => {
    loadConfig(withButton({
      mode: 'keytimes', cc: 30, cc_slots: 4, cc_step: 2,
      short: [{ down: [{ type: 'cc', cc: 20, value: 127 }] }],
    }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.cc).toBeUndefined();
    expect(out.cc_slots).toBeUndefined();
    expect(out.cc_step).toBeUndefined();
  });

  it('plain cc button strips stale cc-step fields left by a type switch', () => {
    loadConfig(withButton({ type: 'cc', cc: 20, cc_step: 5, cc_slots: 4, cc_min: 1, cc_wrap: false }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out).toEqual({ label: 'X', color: 'green', type: 'cc', cc: 20 });
  });
});

describe('markSaved', () => {
  it('clears isDirty, keeps undo history, and later edits set it again', () => {
    loadConfig(makeConfig(1));
    updateField('buttons[0].label', 'EDIT');
    expect(get(isDirty)).toBe(true);
    markSaved(); // saves before the debounced history push has landed
    expect(get(isDirty)).toBe(false);
    expect(get(canUndo)).toBe(true);
    updateField('buttons[0].label', 'EDIT2');
    expect(get(isDirty)).toBe(true);
  });

  it('undo back to the saved state is clean; undo past it is dirty', () => {
    vi.useFakeTimers();
    try {
      loadConfig(makeConfig(1));
      updateField('buttons[0].label', 'ONE');
      vi.advanceTimersByTime(600);
      markSaved();
      updateField('buttons[0].label', 'TWO');
      vi.advanceTimersByTime(600);
      expect(get(isDirty)).toBe(true);
      undo(); // back to the saved state
      expect(get(isDirty)).toBe(false);
      undo(); // before the saved state
      expect(get(isDirty)).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('keytimes host sync normalization (#200)', () => {
  function withButton(btn: Record<string, unknown>): MidiCaptainConfig {
    return {
      device: 'one1', active_page: 0,
      pages: [{ buttons: [{ label: 'X', color: 'green', ...btn } as never] }],
    };
  }

  it('keytimes button keeps listen CCs and receive values', () => {
    loadConfig(withButton({
      mode: 'keytimes', short_cc_receive: 20, long_cc_receive: 21,
      short: [{ rx_value: 0, color: 'red' }], long: [{ rx_value: 127 }],
    }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.short_cc_receive).toBe(20);
    expect(out.long_cc_receive).toBe(21);
    expect(out.short?.[0].rx_value).toBe(0);
    expect(out.long?.[0].rx_value).toBe(127);
  });

  it('a non-keytimes button drops leftover listen CCs', () => {
    loadConfig(withButton({ mode: 'toggle', cc: 20, short_cc_receive: 20, long_cc_receive: 21 }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.short_cc_receive).toBeUndefined();
    expect(out.long_cc_receive).toBeUndefined();
  });
});

describe('extra messages (messages_on / messages_off)', () => {
  function withButton(btn: Record<string, unknown>): MidiCaptainConfig {
    return {
      device: 'one1', active_page: 0,
      pages: [{ buttons: [{ label: 'X', color: 'green', ...btn } as never] }],
    };
  }
  const button = () => get(formState).config.pages[0].buttons[0];

  it('addMessage / setMessageType / removeMessage edit a button-level list', () => {
    loadConfig(withButton({ cc: 20 }));
    addMessage('buttons[0]', 'messages_on');
    addMessage('buttons[0]', 'messages_on', 'pc');
    expect(button().messages_on?.map(m => m.type)).toEqual(['cc', 'pc']);
    setMessageType('buttons[0]', 'messages_on', 0, 'note');
    expect(button().messages_on?.[0]).toMatchObject({ type: 'note', note: 60 });
    removeMessage('buttons[0]', 'messages_on', 0);
    removeMessage('buttons[0]', 'messages_on', 0);
    expect(button().messages_on).toBeUndefined();
  });

  it('setMessageType can seed starting fields (a CC+ extra starts with its own CC)', () => {
    loadConfig(withButton({ cc: 20, messages_on: [{ type: 'pc', program: 1 }] }));
    const uiId = (button().messages_on?.[0] as { __uiId?: number }).__uiId;
    setMessageType('buttons[0]', 'messages_on', 0, 'cc_inc', { cc: 20 });
    expect(button().messages_on?.[0]).toEqual({ type: 'cc_inc', cc: 20, __uiId: uiId });
  });

  it('setMessageType keeps UI ids unique (no each_key_duplicate in MessageList)', () => {
    loadConfig(withButton({ mode: 'momentary', messages_on: [
      { type: 'cc', cc: 1, value: 1 }, { type: 'cc', cc: 2, value: 1 }, { type: 'cc', cc: 3, value: 1 }] }));
    setMessageType('buttons[0]', 'messages_on', 2, 'note');
    const ids = (button().messages_on ?? []).map(m => (m as { __uiId?: number }).__uiId);
    expect(ids.every(id => typeof id === 'number')).toBe(true);
    expect(new Set(ids).size).toBe(3);
  });

  it('a new page on an STD10 gets the default encoder and push', () => {
    loadConfig({ device: 'std10', active_page: 0, pages: [{ buttons: Array.from({ length: 10 }, (_, i) => ({ label: String(i + 1), cc: 20 + i, color: 'white' as const })) }] });
    addPage();
    const page = get(formState).config.pages[1];
    expect(page.encoder?.push).toMatchObject({ enabled: true, cc: 14, label: 'PUSH', mode: 'momentary' });
  });

  it('the same helpers edit a keytimes entry slot', () => {
    loadConfig(withButton({ mode: 'keytimes', short: [{}] }));
    addMessage('buttons[0]', 'short[0].down', 'pc');
    expect(button().short?.[0].down?.[0]).toMatchObject({ type: 'pc', program: 0 });
  });

  it('save keeps messages_on and messages_off on a toggle, without UI ids', () => {
    loadConfig(withButton({ cc: 20, messages_on: [{ type: 'pc', program: 1 }], messages_off: [{ type: 'pc', program: 2 }] }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.messages_on).toEqual([{ type: 'pc', program: 1 }]);
    expect(out.messages_off).toEqual([{ type: 'pc', program: 2 }]);
  });

  it('save drops messages_off on a button that never turns off', () => {
    loadConfig(withButton({ type: 'pc', program: 1, messages_on: [{ type: 'pc', program: 1 }], messages_off: [{ type: 'pc', program: 2 }] }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.messages_on).toHaveLength(1);
    expect(out.messages_off).toBeUndefined();
  });

  it('save drops both lists on a keytimes button', () => {
    loadConfig(withButton({ mode: 'keytimes', short: [{ down: [{ type: 'cc', cc: 20, value: 127 }] }],
                            messages_on: [{ type: 'pc', program: 1 }], messages_off: [{ type: 'pc', program: 2 }] }));
    const out = normalizeConfig(get(formState).config).pages[0].buttons[0];
    expect(out.messages_on).toBeUndefined();
    expect(out.messages_off).toBeUndefined();
  });
});

describe('encoder push uses the button helpers', () => {
  function withPush(push: Record<string, unknown>): MidiCaptainConfig {
    return {
      device: 'std10', active_page: 0,
      pages: [{ buttons: [{ label: 'B', cc: 20, color: 'green' }],
        encoder: { enabled: true, cc: 11, label: 'ENC', push: { enabled: true, label: 'PUSH', ...push } as never } }],
    };
  }
  const push = () => get(formState).config.pages[0].encoder!.push!;

  it('loading does not write a mode or mark dirty', () => {
    loadConfig(withPush({ cc: 14 }));
    expect(push().mode).toBeUndefined();
    expect(get(isDirty)).toBe(false);
  });

  it('addMessage / setMessageType / removeMessage edit the push lists', () => {
    loadConfig(withPush({ cc: 14 }));
    addMessage('encoder.push', 'messages_on');
    addMessage('encoder.push', 'messages_on', 'pc');
    expect(push().messages_on?.map(m => m.type)).toEqual(['cc', 'pc']);
    setMessageType('encoder.push', 'messages_on', 0, 'note');
    expect(push().messages_on?.[0]).toMatchObject({ type: 'note', note: 60 });
    removeMessage('encoder.push', 'messages_on', 0);
    removeMessage('encoder.push', 'messages_on', 0);
    expect(push().messages_on).toBeUndefined();
    expect(get(formState).config.pages[0].buttons[0].messages_on).toBeUndefined();
  });

  it('keytimes entries and their slots work on the push', () => {
    loadConfig(withPush({ mode: 'keytimes' }));
    addKeytimesEntry('encoder.push', 'short');
    addMessage('encoder.push', 'short[0].down', 'pc');
    expect(push().short?.[0].down?.[0]).toMatchObject({ type: 'pc', program: 0 });
    removeKeytimesEntry('encoder.push', 'short', 0);
    expect(push().short).toBeUndefined();
  });

  it('syncButtonStates sizes the push states', () => {
    loadConfig(withPush({ cc: 14 }));
    syncButtonStates('encoder.push', 3);
    expect(push().keytimes).toBe(3);
    expect(push().states).toHaveLength(3);
  });

  it('suggests the push select_group', () => {
    loadConfig(withPush({ mode: 'select', select_group: 'amp' }));
    expect(get(selectGroupNames)).toEqual(['amp']);
  });

  it('normalizeConfig strips type-irrelevant push fields and keeps enabled + label', () => {
    loadConfig(withPush({ type: 'pc', program: 3, cc: 14, cc_on: 127, note: 60,
                          messages_on: [{ type: 'pc', program: 1 }] }));
    const out = normalizeConfig(get(formState).config).pages[0].encoder!.push!;
    expect(out).toEqual({ enabled: true, label: 'PUSH', type: 'pc', program: 3,
                          messages_on: [{ type: 'pc', program: 1 }] });
  });

  it('normalizeConfig keeps a disabled push disabled', () => {
    loadConfig(withPush({ enabled: false, cc: 14 }));
    const out = normalizeConfig(get(formState).config).pages[0].encoder!.push!;
    expect(out).toEqual({ enabled: false, label: 'PUSH', cc: 14 });
  });
});

describe('per-LED style normalization (led_on / led_off / entry led)', () => {
  function withButton(btn: Record<string, unknown>): MidiCaptainConfig {
    return {
      device: 'one1', active_page: 0,
      pages: [{ buttons: [{ label: 'X', color: 'green', ...btn } as never] }],
    };
  }
  const normalized = () => normalizeConfig(get(formState).config).pages[0].buttons[0];

  it('normalizeLedStyle drops solid, solid speed, and all-default styles', () => {
    expect(normalizeLedStyle(undefined)).toBeUndefined();
    expect(normalizeLedStyle({})).toBeUndefined();
    expect(normalizeLedStyle({ animation: 'solid', speed_ms: 300 })).toBeUndefined();
    expect(normalizeLedStyle({ pixels: ['red', 'off', 'blue'], animation: 'solid', speed_ms: 300 }))
      .toEqual({ pixels: ['red', 'off', 'blue'] });
    expect(normalizeLedStyle({ animation: 'spin', speed_ms: 300 })).toEqual({ animation: 'spin', speed_ms: 300 });
    expect(normalizeLedStyle({ animation: 'spin_ccw', speed_ms: 300 })).toEqual({ animation: 'spin_ccw', speed_ms: 300 });
    expect(normalizeLedStyle({ animation: 'flash' })).toEqual({ animation: 'flash' });
  });

  it('keeps led_on/led_off on a plain button, cleaned', () => {
    loadConfig(withButton({
      cc: 20,
      led_on: { pixels: ['red', 'white', 'green'], animation: 'solid', speed_ms: 100 },
      led_off: { animation: 'flash', speed_ms: 400 },
    }));
    const out = normalized();
    expect(out.led_on).toEqual({ pixels: ['red', 'white', 'green'] });
    expect(out.led_off).toEqual({ animation: 'flash', speed_ms: 400 });
  });

  it('drops empty styles', () => {
    loadConfig(withButton({ cc: 20, led_on: {}, led_off: { animation: 'solid' } }));
    const out = normalized();
    expect('led_on' in out).toBe(false);
    expect('led_off' in out).toBe(false);
  });

  it('strips led_on/led_off on keytimes buttons and keeps a cleaned entry led', () => {
    loadConfig(withButton({
      mode: 'keytimes', led_on: { animation: 'flash' }, led_off: { animation: 'spin' },
      short: [{ color: 'red', led: { animation: 'spin', speed_ms: 120 } }, { led: { animation: 'solid', speed_ms: 9 } }],
      long: [{ led: { pixels: ['red', 'red', 'off'], animation: 'solid' } }],
    }));
    const out = normalized();
    expect(out.led_on).toBeUndefined();
    expect(out.led_off).toBeUndefined();
    expect(out.short?.[0].led).toEqual({ animation: 'spin', speed_ms: 120 });
    expect(out.short?.[1] && 'led' in out.short[1]).toBe(false);
    expect(out.long?.[0].led).toEqual({ pixels: ['red', 'red', 'off'] });
  });

  it('strips led_on/led_off on CC+/CC- slot buttons but keeps them in step mode', () => {
    loadConfig(withButton({ type: 'cc_inc', cc: 20, cc_slots: 4, led_on: { animation: 'flash' }, led_off: { animation: 'spin' } }));
    let out = normalized();
    expect(out.led_on).toBeUndefined();
    expect(out.led_off).toBeUndefined();

    loadConfig(withButton({ type: 'cc_dec', cc: 20, led_on: { animation: 'flash' } }));
    out = normalized();
    expect(out.led_on).toEqual({ animation: 'flash' });
  });
});
