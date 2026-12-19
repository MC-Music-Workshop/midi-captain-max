"""What a show recording (SHOW_REC=DIR show.py) says about the pedals: MIDI-to-LED lag,
burst spread, page-jump time, animation steadiness and the firmware's own [MIDI RX] numbers.
usage: analyze.py DIR/log.json"""
import bisect
import json
import re
import statistics as st
import sys

L = json.load(open(sys.argv[1]))
frames, boxes, sends, scenes, serial = L.get("frames") or [], L["boxes"], L["sends"], L["scenes"], L["serial"]
ts = [f[0] for f in frames]
scene = {m.split(":")[0]: t for t, m in scenes}
T3, TF = scene["scene 3"], scene["finale"]
T2 = scene["scene 2"]


def pct(xs, p):
  xs = sorted(xs)
  return xs[min(len(xs) - 1, int(p / 100 * len(xs)))]


def ms(x):
  return f"{x * 1000:.0f}"


def series(dev, sw):
  idx = [i for i, b in enumerate(boxes) if b[0] == dev and b[1] == sw]
  return [sum(max(f[1][i]) for i in idx) for f in frames]


def per_led(dev, sw):
  idx = [i for i, b in enumerate(boxes) if b[0] == dev and b[1] == sw]
  return [[max(f[1][i]) for i in idx] for f in frames]


def at(t):
  return bisect.bisect_left(ts, t)


def summary(xs):
  return f"n={len(xs)} median {ms(st.median(xs))} ms, 90th {ms(pct(xs, 90))} ms, max {ms(max(xs))} ms"


print(f"frames: {len(frames)} ({len(frames) / (ts[-1] - ts[0]):.1f} fps)" if frames else "no camera frames")

# --- Chase scene: dark <-> lit edges, so each MIDI message's effect is easy to time.
if frames:
  S = {sw: series("std10", sw) for sw in range(1, 11)}
  thr = {}
  for sw in S:
    w = S[sw][at(T3):at(TF)]
    lo, hi = pct(w, 5), pct(w, 95)
    thr[sw] = (lo + hi) / 2 if hi - lo > 30 else None
  single, burst_lat, spreads, orders, skipped = [], [], [], [], 0
  for t, pairs in sends:
    if not (T3 <= t < TF):
      continue
    hits = []
    for cc, v in pairs:
      sw = cc - 39
      if not (1 <= sw <= 10) or thr[sw] is None:
        continue
      on = v == 127
      i = at(t)
      if i >= len(ts) or (S[sw][i] > thr[sw]) == on:
        skipped += 1  # already showing that state when sent
        continue
      j = i
      while j < len(ts) and ts[j] < t + 1.0 and (S[sw][j] > thr[sw]) != on:
        j += 1
      if j < len(ts) and ts[j] < t + 1.0:
        hits.append((sw, ts[j] - t))
    if len(pairs) >= 10:
      burst_lat += [d for _, d in hits]
      if len(hits) >= 8:
        spreads.append(max(d for _, d in hits) - min(d for _, d in hits))
        orders.append([sw for sw, _ in sorted(hits, key=lambda h: h[1])])
    else:
      single += [d for _, d in hits]
  print("\nMIDI message -> LED change (chase scene, camera, +/- one frame):")
  print("  single messages:", summary(single))
  if burst_lat:
    print("  10-switch bursts:", summary(burst_lat))
    print("  burst spread, first to last switch:", ", ".join(ms(s) for s in spreads), "ms")
    print("  burst update order:", orders[:2], "(sent in ring order 1,2,3,4,5,10,9,8,7,6)")
  print("  skipped (already in that state):", skipped)

  # --- Page jumps: how long until the LEDs show the new page.
  tot = [sum(S[sw][k] for sw in S) for k in range(len(frames))]
  print("\nPage jump -> LEDs change:")
  for t, pairs in sends:
    for cc, v in pairs:
      if cc != 60:
        continue
      i0, i1 = at(t - 0.4), at(t)
      if i1 <= i0 or i1 >= len(ts):
        continue
      base = st.mean(tot[i0:i1])
      j = i1
      while j < len(ts) and ts[j] < t + 2 and abs(tot[j] - base) < 0.25 * max(base, 50):
        j += 1
      if j < len(ts) and ts[j] < t + 2:
        print(f"  to page {v + 1}: {ms(ts[j] - t)} ms")
      else:
        print(f"  to page {v + 1}: no clear change within 2 s")

  # --- Animation steps: the white dot circling (page 2, off state, 200 ms per step).
  def steps(sw, t0, t1):
    P = per_led("std10", sw)
    out, last = [], None
    for k in range(at(t0), at(t1)):
      lead = max(range(3), key=lambda n: P[k][n])
      if last is not None and lead != last:
        out.append(ts[k])
      last = lead
    return [b - a for a, b in zip(out, out[1:])]

  first_on = next(t for t, p in sends if t > T2 + 0.7 and any(30 <= cc <= 39 for cc, _ in p))
  quiet, busy = [], []
  for sw in range(1, 11):
    quiet += steps(sw, T2 + 1.0, first_on)
  for sw in (5, 10):  # their columns light last, so they keep circling through the sweep
    busy += steps(sw, first_on, first_on + 1.4)
  print("\nWhite dot step interval (set to 200 ms):")
  if quiet:
    print("  no MIDI arriving:", summary(quiet))
  if busy:
    print("  while other switches change:", summary(busy))

# --- Serial: the firmware's own numbers (dev mode).
print("\nPedal serial output during the show:")
by = {}
for t, port, line in serial:
  by.setdefault(port, []).append((t, line))
for port, lines in sorted(by.items()):
  rx = [(int(m.group(1)), int(m.group(2))) for _, line in lines
        for m in [re.search(r"\[MIDI RX\] (\d+) msgs/s, avg (\d+) us/msg", line)] if m]
  ram = [int(m.group(1)) for _, line in lines for m in [re.search(r"ram low-water: (\d+)", line)] if m]
  other = [line for _, line in lines if line and "[MIDI RX]" not in line and "ram low-water" not in line]
  print(f"  {port}: {len(lines)} lines")
  if rx:
    print(f"    MIDI RX: up to {max(n for n, _ in rx)} msgs/s; avg cost per message: median {st.median(u for _, u in rx)} us, max {max(u for _, u in rx)} us")
  if ram:
    print(f"    RAM low-water: {min(ram)} bytes free")
  for line in other[:12]:
    print("    |", line[:150])
