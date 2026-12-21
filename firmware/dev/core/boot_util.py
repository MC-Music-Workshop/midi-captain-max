"""
Boot-time helper for boot.py: the USB drive label.

The storage module is passed in so tests can drive this with a plain fake.
"""


def apply_drive_label(storage, name):
    """Write `name` to the FAT volume label if it differs. Returns True if written.

    `name` None means the label isn't configured: leave it alone. The label
    lives in the filesystem, so it survives resets and power cycles, and a
    normal boot (label already matches) never writes flash.

    CircuitPython can only write the filesystem while the USB host can't, so
    this remounts read-write, sets the label, and always remounts read-only
    again (host writable) — a failure must never leave the editor unable to
    save. Never raises.
    """
    if name is None:
        return False
    try:
        mount = storage.getmount("/")
        if mount.label == name:
            return False
        storage.remount("/", readonly=False)
        try:
            mount.label = name
        finally:
            storage.remount("/", readonly=True)
        return True
    except Exception as e:
        print(f"⚠️  Drive label warning: {e}")
        return False
