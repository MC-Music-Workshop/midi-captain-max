# Assistant: Describe a Change or a Problem

Tell the Config Editor what you want in plain language and the assistant makes the edit. Or tell it what's wrong and it checks the pedal with you.

> **In alpha and beta builds only.** This page is unlinked from the guide index until the Assistant ships in a stable release.
>
> The assistant runs on your own Anthropic API key, and you pay Anthropic for what it uses. Your config, and what the pedal reports when you ask about a problem, are sent to Anthropic.

## How to use it

1. Click **Assistant** at the top right. A panel opens beside the editor.
2. The first time, paste your Anthropic API key and click **Use this key**. The key is stored in your computer's keychain (macOS Keychain, Windows Credential Manager, or the Linux secret service). **Change API key** removes it.
3. Type what you want and press Enter.

## Changing a config

Open a config first (from a device, a file, or a new one). For example:

- "Switch 3 toggles CC 52 on channel 1, red when on."
- "Make switch 1 on page 2 a momentary note 60."
- "Add a page like page 1 but on channel 3."

When the panel says **Config changed**, look over the edit in the editor, then save as usual (**Save to Device** or **Save to File**).

- **Nothing is saved for you.** The edit shows up as unsaved changes, exactly as if you had typed it. **Undo** reverts it in one step.
- **It asks instead of guessing.** If you name a target such as "Helix FS4" without the CC number and channel, it asks you for them.
- **Invalid changes are not applied.** The edit goes through the same checks as the form; if it fails, the assistant tries to correct it or tells you what is wrong.
- **It can change and add pages, but not delete or reorder them.** Use **Edit Pages** for that.

## Finding a problem

Connect the pedal and describe what happens. You don't need an open config. For example:

- "Switch 2 does nothing in my DAW."
- "The LED on switch 4 doesn't follow Ableton."
- "My pedal doesn't show up."

What it can do:

- **Check the pedal:** firmware version, errors in the saved config, and the pedal's startup log.
- **Listen to the pedal:** the panel says **Listening to the pedal** and for how long. Press the switch, or send the message from your software, during that time. It then sees what the pedal sent and received. Received messages need pedal firmware from the same release as your Config Editor or newer.
- **Restart the pedal:** only after you click **Restart** in the dialog. The pedal sends and receives no MIDI for several seconds, so don't do this during a show.

It can't press switches or see the LEDs and the screen, so it asks you.

**Stop** cancels a request that is taking too long. To check things yourself, see [Troubleshooting](./troubleshooting.md).
