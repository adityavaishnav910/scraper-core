import os, json, time
F = "/tmp/bot_stats.jsonl"
BAD = ("❌", "⚠️", "FAIL", "fail", "nahi mila", "NOT FOUND", "ERROR", "error", "crash", "dikkat")
def ev(name, text="", kind="msg"):
    try:
        bad = any(b in (text or "") for b in BAD)
        if kind == "msg" and not bad:
            return
        with open(F, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "n": name, "ok": not bad}) + "\n")
    except Exception:
        pass
