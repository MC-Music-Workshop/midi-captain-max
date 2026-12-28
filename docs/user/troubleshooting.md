# Troubleshooting

Find your symptom, then work through its checks in order.

## The pedal doesn't show up in the Config Editor

1. **Show the drive.** In normal use the pedal hides its USB drive, and the editor needs it. Hold switch 1 / KEY0 while you plug in USB or power on. To show it at every power-on, turn on **Development Mode** in **Device Settings**.
2. **Check the cable.** Some USB cables only charge. Try one that you know carries data.
3. **Look for a banner in the editor.**
   - "Possible PaintAudio OEM FW5 device": the editor sees a pedal without a drive. If the pedal already runs MIDI Captain MAX, don't migrate it: that erases its config. Do step 1 instead. The banner is for pedals that still run the factory firmware 5 or later.
   - "RPI-RP2 bootloader detected": the pedal is waiting for CircuitPython. The banner offers to install it. Install the firmware after that.

## A change has no effect on the pedal

1. **Was it saved to the pedal?** A **●** in the header means there are unsaved edits. **Save to File** doesn't change the pedal; **Save to Device** does.
2. **Did the pedal restart?** It reads its config only when it starts. Use **Save to Device & Restart**, or power it off and on.
3. **Is the button on the active page?** Only that page's buttons work.
4. **Is the pedal's firmware older than the editor?** The editor shows a notice. New settings do nothing on older firmware. Click **Update Firmware**.

## A switch does nothing in my software or gear

1. **Is the pedal sending?** On a pedal with a screen, press the switch and look for a line such as `TX CC20=127`. If it shows, the pedal is sending, and the problem is further along.
2. **Is the route on?** In **MIDI Routing**, **pedal → USB** feeds your computer and **pedal → DIN** feeds the 5-pin output. See [MIDI Routing Matrix](./midi-thru.md).
3. **Is the pedal turned on as a MIDI input in your software?** On Windows the port can be named "CircuitPython Audio" or "usb_midi.ports".
4. **Do the channel and number match?** The other end must listen on the button's channel, or on all channels. The editor counts channels from 1; some software counts from 0.

## An LED doesn't follow the host

1. **Does the message match the button?** Type, number and channel must all match, and the button must be on the active page.
2. **Is the route on?** In **MIDI Routing**, check **USB → pedal** or **DIN → pedal**.
3. **Is it a Select button?** It lights only when the value is exactly its ON Value.
4. **Does it have a Listen CC?** Then it follows that CC, not the one it sends.
5. **Do two buttons share the CC and channel?** The first one in the list gets the message.

See [Inbound MIDI](./inbound-midi.md) for the full rules.

## The pedal sends messages that nobody asked for

- **Expression messages with no pedal plugged in:** an empty jack picks up noise. Turn that input off in **Expression Pedals**.
- **Doubled or stuck notes:** turn off **USB → USB** in **MIDI Routing**, or turn off MIDI thru in your software. With several pedals in a ring, see [the ring settings](./midi-thru.md#scenario-a-ring-of-captains).

## 5-pin MIDI messages go missing

5-pin MIDI has no way to make the sender wait, so a long burst can overflow the pedal. Update the firmware: v1.15.0 made the buffer 8 times larger. For heavy feedback from a host, use USB.

## The screen shows an error, or a red LED blinks

- **`KeyboardInterrupt` after Restart Device:** the firmware stopped and didn't start again. Power the pedal off and on. This was reported on Windows with Config Editor v1.18.1 and older.
- **An error at start, after you added pages or LED animations:** the config can be too large for the pedal's memory. Two STD10 users saw this at 8 pages or more. Remove a page, save, and power off and on.
- **The first LED blinks red (three short, three long, three short):** a firmware file is damaged. The pedal shows its drive by itself. Install the firmware again; your config is kept.

## Still stuck

[Open an issue](https://github.com/MC-Music-Workshop/midi-captain-max/issues/new) with your pedal model, firmware version and config file (**Save to File…**), what you did, what you expected and what happened. A photo of the screen helps if it shows an error.
