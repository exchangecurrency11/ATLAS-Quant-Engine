"""Measure archive vs live differences (read only)."""
import os, time
from pathlib import Path
from run import ASSETS, archive, iso, live
now = int(time.time())
new = live(now, os.environ["COINALYZE_API_KEY"].strip())
for s in ASSETS:
    old = {b["t"]: b for b in archive(s, now, Path(".v4_cache"))[-240:]}
    both = [(old[b["t"]], b) for b in new[s] if b["t"] in old]
    v = sorted(((abs(a["v"] - b["v"]) / a["v"], iso(a["t"]), a["v"], b["v"]) for a, b in both), reverse=True)
    p = sorted(((abs(a[k] - b[k]) / a[k], iso(a["t"]), k) for a, b in both for k in "ohlc"), reverse=True)
    print("DIAG", s, len(both), "vol>1%", sum(x[0] > .01 for x in v), "vol>5%", sum(x[0] > .05 for x in v), v[:4], "price", p[:2])
