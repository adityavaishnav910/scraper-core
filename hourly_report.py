import os, sys, json, time, requests
F = "/tmp/bot_stats.jsonl"
START = time.time()
NAMES = [("bhuiyan", "Bhuiyan"), ("cgbse", "CGBSE"), ("cspdcl", "CSPDCL"),
         ("dpvcollage", "DPV"), ("udise_captcha", "UDISE captcha")]
def read():
    out = []
    try:
        for l in open(F, encoding="utf-8"):
            try: out.append(json.loads(l))
            except Exception: pass
    except FileNotFoundError:
        pass
    return out
def report():
    ev, now = read(), time.time()
    hrs = max((now - START) / 3600, 1)
    lines = ["📊 Hourly report (pichla 1 ghanta)"]
    for k, lab in NAMES:
        allk = [e for e in ev if e["n"] == k]
        h = [e for e in allk if now - e["t"] <= 3600]
        ok = sum(1 for e in h if e["ok"]); bad = len(h) - ok
        avg = sum(1 for e in allk if e["ok"]) / hrs
        lines.append(f"{lab}: ✅ {ok} gaye | ❌ {bad} fail | avg {avg:.1f}/ghanta")
    return "\n".join(lines)
def send(txt):
    t, o = os.environ.get("DB_BOT_TOKEN", "").strip(), os.environ.get("OWNER_CHAT_ID", "").strip()
    if t and o:
        requests.post(f"https://api.telegram.org/bot{t}/sendMessage", data={"chat_id": o, "text": txt}, timeout=30)
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "once":
        send(report()); sys.exit(0)
    while True:
        time.sleep(3600)
        try: send(report())
        except Exception as e: print("report fail:", e, flush=True)
