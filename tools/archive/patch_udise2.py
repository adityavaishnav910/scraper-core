#!/usr/bin/env python3
"""udise.py (patch_udise.py pehle se lagaa hona chahiye): /logs me seedha dikhe ki har row par
kitne candidate (icon) mile aur debug-dump kaamyab hua ya kis wajah se fail hua -- Telegram ki
delivery par bharosa kiye bina turant pata chal jaaye."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "udise.py"
s = open(path, encoding="utf-8").read()
if "[UDISE-DIAG]" in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)
if "def open_student_detail" not in s:
    print("RUK GAYA: patch_udise.py pehle lagao, uske baad ye."); sys.exit(1)

OLD1 = '''    try:
        html = row.get_attribute("outerHTML")[:3000]
        requests.post(f"{TG_API}/sendMessage", data={
            "chat_id": CHANNEL_ID,
            "text": "UDISE row HTML (debug)\\nURL: ..." + driver.current_url[-80:] + "\\n" + html}, timeout=30)
    except Exception:
        pass'''
NEW1 = '''    try:
        html = row.get_attribute("outerHTML")[:3000]
    except Exception as e:
        print(f"    [UDISE-DIAG] row HTML padh nahi paye: {type(e).__name__}: {str(e)[:120]}")
        return
    try:
        r = requests.post(f"{TG_API}/sendMessage", data={
            "chat_id": CHANNEL_ID,
            "text": "UDISE row HTML (debug)\\nURL: ..." + driver.current_url[-80:] + "\\n" + html}, timeout=30)
        print(f"    [UDISE-DIAG] debug dump bheja, telegram status: {getattr(r, 'status_code', '?')}")
    except Exception as e:
        print(f"    [UDISE-DIAG] debug dump bhejne me fail: {type(e).__name__}: {str(e)[:120]}")'''

OLD2 = '''    cands = row.find_elements(By.XPATH, xp)[::-1] + row.find_elements(By.XPATH, ".//td//a | .//td//button")'''
NEW2 = '''    cands = row.find_elements(By.XPATH, xp)[::-1] + row.find_elements(By.XPATH, ".//td//a | .//td//button")
    print(f"    [UDISE-DIAG] row me {len(cands)} clickable candidate mile")'''

for old, new in ((OLD1, NEW1), (OLD2, NEW2)):
    n = s.count(old)
    if n != 1:
        print("RUK GAYA: hissa %d baar mila (1 hona chahiye):\n%s" % (n, old[:140]))
        sys.exit(1)
    s = s.replace(old, new)
open(path, "w", encoding="utf-8").write(s)
print("udise.py me 2 diagnostic badlav lag gaye.")
