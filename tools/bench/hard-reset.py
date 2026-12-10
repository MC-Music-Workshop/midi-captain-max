"""Hard-reset a pedal over its serial REPL (like a power cycle: boot.py runs again), wait for
it to come back, then soft-reload once to capture the firmware's boot log. Prints PASS if the boot log has no Traceback, Error or CONFIG WARN.

Usage: python3 tools/bench/hard-reset.py <serial-port> <volume-path>
"""
import importlib.util
import os
import select
import sys
import time

port, volume = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("lc", os.path.join(os.path.dirname(os.path.abspath(__file__)), "led-cam.py"))
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)


def wait(cond, what, timeout):
  end = time.time() + timeout
  while not cond():
    if time.time() > end:
      sys.exit(f"FAIL timed out waiting for {what}")
    time.sleep(0.25)


repl = lc.Repl(port)
try:
  os.write(repl.fd, b"import microcontroller; microcontroller.reset()\r")
  time.sleep(0.5)
  os.close(repl.fd)
except OSError:
  pass  # the port vanishes mid-write when the reset lands
t0 = time.time()
wait(lambda: not os.path.exists(port), f"{port} to drop off USB", 15)
wait(lambda: os.path.exists(port), f"{port} to come back", 40)
wait(lambda: os.path.exists(os.path.join(volume, "boot_out.txt")), f"{volume} to remount", 40)
print(f"back after {time.time() - t0:.1f} s")
time.sleep(3.0)  # let code.py finish booting before interrupting it

# Soft reload and read the boot log (output printed before a console attaches is lost).
repl = lc.Repl(port)
os.write(repl.fd, b"\x04")
buf, end = b"", time.time() + 12
while time.time() < end:
  if select.select([repl.fd], [], [], 0.2)[0]:
    buf += os.read(repl.fd, 4096)
os.close(repl.fd)
text = buf.decode(errors="replace").replace("\r", "")
print(text.strip())
print("---")
print("boot_out.txt:", open(os.path.join(volume, "boot_out.txt")).read().strip().replace("\n", " | "))
bad = [w for w in ("Traceback", "Error", "CONFIG WARN") if w in text]
print("FAIL boot log has: " + ", ".join(bad) if bad else "PASS boot log clean")
