<script lang="ts">
  import Accordion from './Accordion.svelte';
  import { config, setDevice, updateField } from '$lib/formStore';
  import { devices, selectedDevice } from '$lib/stores';
  import { pendingDriveRename } from '$lib/validation';
  import type { DeviceType } from '$lib/types';
  
  function handleDeviceChange(e: Event) {
    const target = e.target as HTMLSelectElement;
    setDevice(target.value as DeviceType);
  }
  
  function handleGlobalChannelChange(e: Event) {
    const target = e.target as HTMLInputElement;
    const value = parseInt(target.value);
    // Clamp to valid MIDI channel range (1-16), store as 0-15
    const clamped = Math.max(1, Math.min(16, value));
    updateField('global_channel', clamped - 1);
  }

  function handleUsbDriveNameChange(e: Event) {
    const target = e.target as HTMLInputElement;
    const raw = target.value.toUpperCase().replace(/[^A-Z0-9_]/g, '');
    target.value = raw;
    updateField('usb_drive_name', raw || undefined);
  }

  function handleDevModeChange(e: Event) {
    const target = e.target as HTMLInputElement;
    updateField('dev_mode', target.checked);
  }
  
  // Display channel as 1-16 (stored internally as 0-15)
  let globalChannel = $derived(($config.global_channel ?? 0) + 1);
  let devMode = $derived($config.dev_mode ?? false);
  let usbDriveName = $derived($config.usb_drive_name ?? '');

  // The connected pedal's drive, and what this name does to it at its next
  // start-up. Keep sets the field to the drive's current name, the one-click
  // way out of a rename nobody wanted.
  let drive = $derived(
    $selectedDevice && $devices.some(d => d.path === $selectedDevice!.path) ? $selectedDevice : null
  );
  let rename = $derived(drive ? pendingDriveRename($config.usb_drive_name, drive.name) : null);

  function keepDriveName() {
    if (rename?.current) updateField('usb_drive_name', rename.current);
  }

</script>

<Accordion title="Device Settings">
  <div class="device-section">
    <div class="field-group">
      <label for="device-type">Device Type:</label>
      <select 
        id="device-type"
        class="select"
        value={$config.device}
        onchange={handleDeviceChange}
      >
        <option value="std10">STD10 (10 buttons)</option>
        <option value="mini6">Mini6 (6 buttons)</option>
        <option value="nano4">NANO4 (4 buttons)</option>
        <option value="duo2">DUO2 (2 buttons)</option>
        <option value="one1">ONE (1 button)</option>
      </select>

      <p class="help-text">
        {#if $config.device === 'one1'}
          ONE supports 1 button only. No encoder, expression pedals, or display.
        {:else if $config.device === 'duo2'}
          DUO2 supports 2 buttons only. No encoder, expression pedals, or display.
        {:else if $config.device === 'nano4'}
          NANO4 supports 4 buttons only. Encoder and expression pedals are not available.
        {:else if $config.device === 'mini6'}
          Mini6 supports 6 buttons only. Encoder and expression pedals are not available.
        {:else}
          STD10 supports 10 buttons, encoder, and expression pedals.
        {/if}
      </p>
    </div>
    
    <div class="field-group">
      <label for="global-channel">Global MIDI Channel:</label>
      <div class="channel-input-group">
        <input 
          id="global-channel"
          type="number"
          class="input-number"
          value={globalChannel}
          onblur={handleGlobalChannelChange}
          min="1"
          max="16"
        />
      </div>
      <p class="help-text">
        Default MIDI channel for all buttons (1-16).
        Individual buttons can override this setting.
      </p>
    </div>

    <div class="field-group">
      <label for="usb-drive-name">USB Drive Name:</label>
      <input
        id="usb-drive-name"
        type="text"
        class="usb-drive-name-input"
        value={usbDriveName}
        onblur={handleUsbDriveNameChange}
        maxlength="11"
        placeholder="Keep current name"
      />
      <p class="help-text">
        The name the pedal's drive shows on your computer (up to 11 letters, numbers or underscores).
        The new name shows the next time you power on the pedal with its drive showing.
        Leave blank to keep the drive's current name. Clearing it doesn't rename the drive back.
      </p>
      {#if drive && rename}
        <div class="rename-notice" role="status">
          The pedal's drive is called <strong>{drive.name}</strong> now. With this name, it becomes
          <strong>{rename.to}</strong> the next time the pedal starts up with its drive showing.
          {#if rename.current}
            <button type="button" onclick={keepDriveName}>Keep {rename.current}</button>
          {/if}
        </div>
      {/if}
    </div>

    <div class="field-group">
      <div class="checkbox-row">
        <input
          id="dev-mode"
          type="checkbox"
          checked={devMode}
          onchange={handleDevModeChange}
        />
        <label for="dev-mode">Development Mode</label>
      </div>
      <p class="help-text">
        {#if devMode}
          <strong>Development mode:</strong> USB drive always mounts on boot.
          Convenient for iterating on firmware, but not recommended for live use.
        {:else}
          <strong>Performance mode (default):</strong> USB drive is hidden on boot.
          Hold Switch 1 while powering on to temporarily enable it for file updates.
        {/if}
      </p>
      <p class="help-text">
        Changes take effect the next time you power on the pedal. Restarting from the editor doesn't apply them.
      </p>
    </div>
  </div>
</Accordion>

<style>
  .device-section {
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }
  
  .field-group {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }
  
  label {
    font-weight: 500;
  }
  
  .select {
    padding: 0.5rem;
    border: 1px solid var(--border-color, #ccc);
    border-radius: 4px;
    font-size: 0.875rem;
    background: var(--bg-primary, white);
    color: var(--text-primary, inherit);
    max-width: 250px;
  }
  
  .input-number {
    width: 80px;
    padding: 0.5rem;
    border: 1px solid var(--border-color, #ccc);
    border-radius: 4px;
    font-size: 0.875rem;
  }

  .usb-drive-name-input {
    padding: 0.5rem;
    border: 1px solid var(--border-color, #ccc);
    border-radius: 4px;
    font-size: 0.875rem;
    font-family: monospace;
    max-width: 150px;
    text-transform: uppercase;
  }

  .channel-input-group {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .checkbox-row {
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }

  .checkbox-row input[type="checkbox"] {
    width: 16px;
    height: 16px;
    cursor: pointer;
  }

  .checkbox-row label {
    cursor: pointer;
    font-weight: 500;
  }
  
  .help-text {
    font-size: 0.875rem;
    color: var(--text-secondary, #666);
    margin: 0;
  }

  .rename-notice {
    border: 1px solid #c89200;
    background: #fff7e0;
    color: #5a4400;
    padding: 0.6rem 0.8rem;
    border-radius: 4px;
    font-size: 0.875rem;
    line-height: 1.4;
  }

  .rename-notice button {
    margin-left: 0.5rem;
  }
</style>
