#!/usr/bin/env python3
"""dpvcollage.py: total==0 ho to 'poora' mat maano, jobdone mat lagao."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "dpvcollage.py"
s = open(path, encoding="utf-8").read()
if "DPV koi credential" in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)
OLD = '''    tg_notify(f"DPV pipeline poora ho gaya.\\nTotal time: {fmt_duration(total_time)}\\nStudents: {total}")
    import common.jobdone
    common.jobdone.mark()
'''
NEW = '''    if total == 0:
        tg_notify("DPV: koi credential nahi mila (credentials_clean.txt khaali/chhoti), "
                   "kaam 'poora' mark NAHI kiya -- agla run dobara try karega.")
    else:
        tg_notify(f"DPV pipeline poora ho gaya.\\nTotal time: {fmt_duration(total_time)}\\nStudents: {total}")
        import common.jobdone
        common.jobdone.mark()
'''
if s.count(OLD) != 1:
    print("RUK GAYA: hissa %d baar mila" % s.count(OLD)); sys.exit(1)
open(path, "w", encoding="utf-8").write(s.replace(OLD, NEW))
print("dpvcollage.py me 1 badlav laga.")
