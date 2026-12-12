#!/usr/bin/env python3
"""bhuiyan_master.py: NoSuchWindowException ko fatal maano (crash+restart se sahi Chrome milta hai),
aur deliver() me file-gayab-hone (race) par crash na ho, saaf FAIL ho."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "bhuiyan_master.py"
s = open(path, encoding="utf-8").read()
if "NoSuchWindowException" in s and "file gayab ho gayi" in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)

EDITS = []

EDITS.append(('''    return n in ("MaxRetryError", "NewConnectionError", "InvalidSessionIdException", "ProtocolError") \\
        or "invalid session id" in t or "Max retries" in t or "disconnected" in t''',
'''    return n in ("MaxRetryError", "NewConnectionError", "InvalidSessionIdException", "ProtocolError",
                 "NoSuchWindowException") \\
        or "invalid session id" in t or "Max retries" in t or "disconnected" in t or "no such window" in t'''))

EDITS.append(('''def deliver(path, fname_base, cap, on_ok=None):
    """File ko queue mein daalta hai (upload alag thread). Same content ho to skip."""
    ext = os.path.splitext(path)[1] or ".pdf"
    h = hashlib.md5(open(path, "rb").read()).hexdigest()
    if h in SENT_HASHES:
        print("      duplicate file -> skip")
        os.remove(path)
        return "DUP"
    SENT_HASHES.add(h)
    dest = os.path.join(SEND_DIR, f"{time.time_ns()}{ext}")
    shutil.move(path, dest)
    SENDQ.put((dest, fname_base + ext, cap, on_ok))
    return "SENT"''',
'''def deliver(path, fname_base, cap, on_ok=None):
    """File ko queue mein daalta hai (upload alag thread). Same content ho to skip.
    Kabhi-kabhi file download/rename ke turant baad gayab mil jaati hai (race) --
    ab crash hone ki jagah thoda ruk ke dobara dekhte hain, tab bhi na mile to FAIL."""
    ext = os.path.splitext(path)[1] or ".pdf"
    for _ in range(3):
        if os.path.exists(path):
            break
        time.sleep(0.4)
    else:
        print(f"      [deliver] file gayab ho gayi (race): {path}")
        return "FAIL"
    try:
        h = hashlib.md5(open(path, "rb").read()).hexdigest()
    except FileNotFoundError:
        print(f"      [deliver] file gayab ho gayi (race): {path}")
        return "FAIL"
    if h in SENT_HASHES:
        print("      duplicate file -> skip")
        os.remove(path)
        return "DUP"
    SENT_HASHES.add(h)
    dest = os.path.join(SEND_DIR, f"{time.time_ns()}{ext}")
    try:
        shutil.move(path, dest)
    except FileNotFoundError:
        SENT_HASHES.discard(h)
        print(f"      [deliver] move se theek pehle file gayab ho gayi: {path}")
        return "FAIL"
    SENDQ.put((dest, fname_base + ext, cap, on_ok))
    return "SENT"'''))

for old, new in EDITS:
    n = s.count(old)
    if n != 1:
        print("RUK GAYA: hissa %d baar mila (1 hona chahiye):\n%s" % (n, old[:160]))
        sys.exit(1)
    s = s.replace(old, new)
open(path, "w", encoding="utf-8").write(s)
print("bhuiyan_master.py me %d badlav lag gaye." % len(EDITS))
