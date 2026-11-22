#!/usr/bin/env python3
"""cgbse: captcha ka manual intezaar 600s -> 45s (env CGBSE_MANUAL_WAIT), reply na aaye to STOP nahi, roll aage."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "cgbse_marksheet-4.py"
s = open(path, encoding="utf-8").read()
if "CGBSE_MANUAL_WAIT" in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)
E = [("CAPTCHA_WAIT_SECONDS = 600", 'CAPTCHA_WAIT_SECONDS = int(os.environ.get("CGBSE_MANUAL_WAIT", "45"))'),
('''                if not captcha_text:
                    print(f"    [STOP] Captcha reply nahi aaya ({roll}, {year})")
                    tg_send_message(f"Roll {roll}: captcha reply nahi aaya, script ruk gayi. "
                                    f"Dobara chalao to yahin se aage badhegi.")
                    return "STOP"
''', '''                if not captcha_text:
                    print(f"    [SKIP] Captcha reply nahi aaya ({roll}, {year}) -- aage badhte hain, last-pass me dobara")
                    clean = False
                    break
''')]
for o, n in E:
    if s.count(o) != 1:
        print("RUK GAYA: hissa %d baar mila:\n%s" % (s.count(o), o[:120])); sys.exit(1)
    s = s.replace(o, n)
open(path, "w", encoding="utf-8").write(s)
print("cgbse me 2 badlav lag gaye.")
