# Installing MIDI Captain MAX

How to install or update MIDI Captain MAX firmware on your PaintAudio MIDI Captain. Once MIDI Captain MAX is installed, all future updates happen inside the Config Editor — no scripts, no manual file copying.

## First: Back Up!

*Before doing any of this, if you haven't already, please back up your existing config and firmware to a safe place* for recovery or to revert to OEM firmware:

1. Mount the device to your computer. You may have to hold down Button 1 / KEY0 to force it to mount.
2. Copy all contents of the device to a safe place on your computer.

## What to Download

Everything is on the [latest release](https://github.com/MC-Music-Workshop/midi-captain-max/releases/latest) page. Download either:

- The Config Editor installer for your OS: `.dmg` for macOS, `.exe` or `.msi` for Windows, `.AppImage` (portable) or `.deb` (Debian/Ubuntu) for Linux. **The Config Editor includes the bundled firmware, so you don't need to download it separately**, or
- The `MIDI-Captain-MAX-<version>-complete.zip` package if you want the GUI and the firmware as separate packages.<br>For example, if you prefer the deploy script, or are on an unsupported OS, this package includes everything you need. (The GUI still includes the bundled firmware; the zip is just for convenience if you want to use the deploy script instead of the GUI installer.)

### macOS: Install with Homebrew

If you use [Homebrew](https://brew.sh), you can install the Config Editor without visiting the release page:

```bash
brew install --cask mc-music-workshop/tap/midi-captain-max
```

Get new versions with `brew upgrade --cask midi-captain-max`. This cask only carries stable releases.

To try betas and release candidates, install the beta cask instead. It gets every beta, release candidate and stable release (never alphas), so it also picks up the stable release once that ships:

```bash
brew install --cask mc-music-workshop/tap/midi-captain-max@beta
```

The two casks can't be installed together. To switch, uninstall one first: `brew uninstall --cask midi-captain-max` (or `midi-captain-max@beta`), then install the other.

#### Already Installed from the Download?

If you already installed the Config Editor from a `.dmg`, Homebrew refuses to install over it. Add `--adopt` so Homebrew takes over your existing copy instead:

```bash
brew install --cask --adopt mc-music-workshop/tap/midi-captain-max
```

(Use `midi-captain-max@beta` instead if you want the beta cask.)

Adopting only works when your installed version matches the cask's version. If it doesn't, Homebrew stops with a "bundle version" error. When that happens, use `--force` instead to replace your copy with the cask's version:

```bash
brew install --cask --force mc-music-workshop/tap/midi-captain-max
```

Either way, your settings, saved configs and templates are kept. From then on, `brew upgrade` keeps the app up to date.

### Updating the Config Editor

The Config Editor checks for a newer version each time it starts. When one is out, a banner at the top of the window says so; click **Update & Restart** and the app downloads the new version, installs it and reopens. Your settings, saved configs and templates are kept. **Later** hides the banner until the next start, and **Check for Updates** (next to the version number at the top) checks again whenever you like.

![Banner at the top of the Config Editor: "Config Editor v1.16.0 is available (you have v1.15.0)", with Update & Restart and Later buttons](./img/installation/app-update.png)

**Beta updates** (next to **Check for Updates**) chooses what you're offered: off, stable releases only; on, newer betas, release candidates and stable releases too. It starts on if you installed a beta and off if you installed a stable release, and updating keeps your choice, so a beta tester who updates to a stable release still gets the next beta. An alpha with **Beta updates** on is offered every newer release. This works the same however you installed the app, including with Homebrew: `brew upgrade` and the in-app update install the same file.

After updating the app, connect your pedal: if its firmware is now older than the app's, update the firmware too (see below).

## Updating an Existing MIDI Captain MAX Install

1. Connect your MIDI Captain via USB and power it on.
   - The device may mount as `CIRCUITPY`, `MIDICAPTAIN`, or the name you gave it in the Config Editor's **USB Drive Name** field.
   - If no drive appears, hold switch 1 / KEY0 while plugging in USB.
2. Install and open the MIDI Captain MAX Config Editor.
3. Scroll to the **Firmware Installation** section at the bottom of the app window.
4. Click **Install Firmware**.

By default, the installer preserves your existing `config.json`. Enable **Reset config.json to bundled defaults** only if you want to overwrite your current settings with the default template.

The app will copy the firmware, reload the device, and update it in place.

### When the Pedal Is Behind the Config Editor

Each Config Editor release ships with matching firmware. When you connect a pedal running older firmware, a notice at the top of the window says so, for example "Pedal firmware v1.14.0 is older than this editor (v1.15.0)". Until you update, settings for newer features can save without error and still do nothing on the pedal.

![Notice at the top of the Config Editor: "Pedal firmware v1.14.0 is older than this editor (v1.15.0)", with Update Firmware and Dismiss buttons](./img/installation/firmware-notice.png)

Click **Update Firmware** on the notice to run the same install as the **Firmware Installation** section; your `config.json` is kept. **Dismiss** hides the notice for that pedal and version. Saving to an out-of-date pedal also reminds you in the status bar.

A pedal running *newer* firmware than the Config Editor (for example after a development deploy) gets no notice.

### If Your Pedal's Drive Changes Name

The pedal names its USB drive after the **USB Drive Name** field in **Device Settings** each time it starts up with its drive showing. Earlier firmware never renamed the drive, so what happens the first time a pedal starts up after updating depends on that pedal's history, and we can't predict it for every pedal. A drive still called `CIRCUITPY` will usually become `MIDICAPTAIN`, the name new configs start with. A drive you renamed in Finder or File Explorer may go back to whatever **USB Drive Name** says.

Whatever happens, this always gets you the name you want:

1. Connect the pedal and open the Config Editor. It finds the pedal whatever its drive is called. If no drive appears, hold switch 1 / KEY0 while you turn the pedal on.
2. In **Device Settings**, set **USB Drive Name** to the name you want. When the name there would rename the drive, the editor says so and offers **Keep** with the drive's current name.
3. Click **Save to Device**.
4. Turn the pedal off, then on again with its drive showing: hold switch 1 / KEY0, or turn on **Development Mode** first.

If the editor finds the pedal but can't read its settings, click **New Config…**, choose the model, set **USB Drive Name**, and click **Save to Device**.

To keep a name you set in Finder or File Explorer, leave **USB Drive Name** blank: the pedal then never renames its drive.

## First Run of the Config Editor

The first time you use the page-template feature (**Edit Pages… → Save as template… / Add from template…**), the editor creates `Documents/MIDICaptainMAX/templates` for your saved page templates. The save dialog and the template picker both point here by default.

Templates are plain JSON files, one page each — feel free to back them up, rename them in Finder/Explorer, or share them with other MIDI Captain users.

Saved configs work the same way: **Save to File…** and **Load from File…** point at `Documents/MIDICaptainMAX/configs`, which the editor creates the first time it needs it. See [Saving and Loading Configs](./configs.md).

## First Run on OEM Firmware

If your MIDI Captain is still running the factory Paint Audio firmware, the Config Editor may show `OEM (no VERSION.txt file)`.

The deploy script is no longer required — the entire first install can be done from the Config Editor. The installer only needs to know your device type, and you tell it that by saving a config from the editor first:

1. Hold Button 1 / KEY0 while plugging in USB to enter the OEM USB settings mode. A `MIDICAPTAIN` drive should appear.
2. Open the Config Editor and select the device. Since there's no MAX `config.json` on the drive yet, the editor opens with nothing loaded: click **New Config…** and pick your model.
3. Click **Save to Device**. Because the drive has no config to say what model it is, the editor asks you to confirm the model first.
4. Scroll to the **Firmware Installation** section and click **Install Firmware**. For a first install, enable **Reset config.json to bundled defaults** so you start from the full default template for your device.
   - If the button blocks with a CircuitPython version error, see the next section, then come back.

### If the Config Editor shows a CircuitPython version error (2026-batch devices)

If the Config Editor refuses to install with a CircuitPython version error, your device is running a newer CircuitPython than this firmware supports — typical for 2026-batch Captains, which ship with CP 9.2.7. MIDI Captain MAX currently targets **CP 7.3.1**: the bundled libraries are mpy format v5 and `boot.py` uses CP 7-only APIs, so CP 8.0 and later silently break it. See [#2](https://github.com/MC-Music-Workshop/midi-captain-max/issues/2) for the planned CP 9/10 migration and [#132](https://github.com/MC-Music-Workshop/midi-captain-max/issues/132) for background.

Fix this first:

1. In the **Firmware Installation** section, open **Advanced / Recovery**.
2. Click **Reflash CircuitPython 7.3.1**. The editor sends a command over serial, reboots the device into its RP2040 bootloader, copies the bundled `.uf2`, and waits for `CIRCUITPY` to remount — no physical button hold needed.
3. Once `CIRCUITPY` remounts, continue with the first-install steps above (the device is already mounted; skip step 1).

**Manual fallback** — only if the GUI's automatic bootloader entry fails (device too broken to honour REPL commands, no CDC serial available): follow the [manual bootloader entry guide](https://github.com/MC-Music-Workshop/midi-captain-max/blob/main/docs/recovery-bootloader-entry.md) to reach the `RPI-RP2` bootloader drive, then copy the CP 7.3.1 `.uf2` from the `-complete.zip` release asset onto it. The device reboots into `CIRCUITPY` automatically.

> ⚠️ **Switch 1 / KEY0 does not enter the RP2040 bootloader.** It only makes the running firmware expose the USB drive. To reach `RPI-RP2`, use the Config Editor's reflash button or the recovery guide above.

### Deploy script (alternative)

Prefer the command line, or on an OS the GUI doesn't support? The deploy script still performs a full first install:

1. Hold Button 1 / KEY0 while plugging in USB to enter the OEM USB settings mode. A `MIDICAPTAIN` drive should appear.
2. Download and extract `MIDI-Captain-MAX-<version>-complete.zip` from the [latest release](https://github.com/MC-Music-Workshop/midi-captain-max/releases/latest).
3. Run the included deploy script once with your device type:
   <br>_NOTE: only enter the desired device type, not the full list of options.
   <br>For example, if you have a Nano 4, run `./deploy.sh --device nano4`_.
   - macOS / Linux: `./deploy.sh --device std10|mini6|nano4|duo2|one1`
   - Windows PowerShell: `.\deploy.ps1 -Device std10|mini6|nano4|duo2|one1`
   - Windows cmd (if PowerShell blocks unsigned scripts): `deploy.bat -Device std10|mini6|nano4|duo2|one1` — invokes `deploy.ps1` with a per-process `ExecutionPolicy Bypass`; does not change any system policy.
4. Reconnect the device and open the MIDI Captain MAX Config Editor.
5. From then on, use the **Firmware Installation** section in the app for future updates.

## Recovery

If anything goes wrong, it is fully recoverable:

1. Mount the device (hold Button 1 / KEY0 while plugging in if needed).
2. Erase the contents.
3. Restore your backup, or re-run the first-install steps above.
