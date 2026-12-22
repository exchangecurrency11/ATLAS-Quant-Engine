"""Do rounded/double tops and bottoms help, alone or next to V4? Research only."""
import json
import time

import run
from combos import SPLIT, history, line, pick, setups
from engine import F, FEE, H, Engine, average_true_range
from patterns import signals


def main():
    now, rows, combo = int(time.time()), [], []
    for sym in run.ASSETS:
        e = Engine(sym, history(sym, now), 0)
        first = max(249, (e.start - e.f[0]["t"]) // F - 1)
        found = signals(e, first)
        for z in found:
            i, s, k = z["i"], z["s"], (z["t"] - e.h[0]["t"]) // H
            if k >= len(e.h):
                continue
            entry = e.h[k]["o"]
            stop = z["extreme"] - s * .1 * average_true_range(e.f, i)
            risk = s * (entry - stop)
            daily = e.higher(z["t"])[0]["bias"]
            base = {"known": z["t"], "t": e.h[k]["t"], "asset": sym, "name": z["name"],
                    "ok": {"daily": daily == s, "notAgainst": daily != -s},
                    "side": "LONG" if s == 1 else "SHORT"}
            if k + 24 <= len(e.h):
                base["move24"] = s * (e.h[k + 23]["c"] / entry - 1) * 100
            if .001 <= risk / entry <= .08:
                r = e.exit({"s": s, "entry": entry, "stop": stop, "risk": risk,
                            "target": entry + 3 * s * risk}, k)
                if r:
                    base.update(r, stress=r["net"] - 2 * (.0025 - FEE) * entry / risk)
            rows.append(base)
        for x in setups(e):
            i = (x["known"] - e.f[0]["t"]) // F - 1
            s = e.bos(i)[1]
            near = [z for z in found if 0 <= i - z["i"] <= 12]
            x["ok"]["withPattern"] = any(z["s"] == s for z in near)
            x["ok"]["againstPattern"] = any(z["s"] == -s for z in near)
            combo.append(x)

    def cut(v):
        return [line([r for r in v if r["t"] < SPLIT]), line([r for r in v if r["t"] >= SPLIT])]
    for name in ("ROUNDED_BOTTOM", "ROUNDED_TOP", "DOUBLE_BOTTOM", "DOUBLE_TOP"):
        x = [r for r in rows if r["name"] == name]
        for label, need in (("hepsi", ()), ("gunluk ters degil", ("notAgainst",)), ("gunluk ayni", ("daily",))):
            y = [r for r in x if all(r["ok"][k] for k in need)]
            m = [r["move24"] for r in y if "move24" in r]
            t = [r for s in run.ASSETS for r in pick([q for q in y if "net" in q and q["asset"] == s], ())]
            print("PAT", name, label, "signals", len(y), "24h dogru%", round(100 * sum(v > 0 for v in m) / len(m)) if m else None,
                  "ort%", round(sum(m) / len(m), 2) if m else None, json.dumps(cut(t)))
    base = [r for r in combo if all(r["ok"][k] for k in ("daily", "volume4H", "momentum4H"))]
    for label, test in (("hepsi", lambda r: True), ("ayni yonde olusum", lambda r: r["ok"]["withPattern"]),
                        ("olusum yok", lambda r: not r["ok"]["withPattern"] and not r["ok"]["againstPattern"]),
                        ("ters olusum", lambda r: r["ok"]["againstPattern"])):
        for g, src in (("filtreli BOS", base), ("tum BOS", combo)):
            v = [r for s in run.ASSETS for r in pick([q for q in src if q["asset"] == s and test(q)], ())]
            print("MIX", g, "|", label, json.dumps(cut(v)))


if __name__ == "__main__":
    main()
