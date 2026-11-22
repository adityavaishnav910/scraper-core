#!/usr/bin/env python3
"""cgbse_marksheet-4.py (patch_cgbse.py pehle se lagaa hona chahiye): har N rolls baad Chrome
restart karo, taaki ek lambi run (lakhon captcha) me memory na badhti rahe (exit -9 / OOM se bachao)."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "cgbse_marksheet-4.py"
s = open(path, encoding="utf-8").read()
if "CGBSE_RESTART_EVERY" in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)
if "plan = cgbse_plan.Plan" not in s:
    print("RUK GAYA: patch_cgbse.py pehle lagao (block-plan wala), uske baad ye."); sys.exit(1)

OLD1 = '''        plan = cgbse_plan.Plan(all_rolls, done, notify=tg_send_message)
        JN = os.environ.get("JOB_NAME", "cgbse")

        def _one(r):
            res = process_one(driver, wait, r)
            plan.report(r, res)
            return res

        def _find(center):
            # /find: roll + pichhle 5 + agle 5 (record milta rahe to aage badhte raho)
            if _one(center) == "STOP":
                return
            for step in (-1, 1):
                miss, k = 0, 1
                while miss < 5:
                    n = int(center) + step * k
                    k += 1
                    if n < 0:
                        break
                    r = str(n).zfill(len(center))
                    if _one(r) == "STOP":
                        return
                    miss = 0 if r in cgbse_plan.FOUND else miss + 1
'''
NEW1 = '''        plan = cgbse_plan.Plan(all_rolls, done, notify=tg_send_message)
        JN = os.environ.get("JOB_NAME", "cgbse")
        ROLL_COUNT = [0]
        RESTART_EVERY = int(os.environ.get("CGBSE_RESTART_EVERY", "250"))

        def _maybe_restart():
            nonlocal driver, wait
            if ROLL_COUNT[0] and ROLL_COUNT[0] % RESTART_EVERY == 0:
                print(f"    [RESTART] {RESTART_EVERY} rolls ho gaye -- Chrome memory bachane "
                      f"ke liye naya browser shuru kar rahe hain")
                try:
                    driver.quit()
                except Exception:
                    pass
                driver = make_driver()
                wait = WebDriverWait(driver, 30)

        def _one(r):
            res = process_one(driver, wait, r)
            plan.report(r, res)
            ROLL_COUNT[0] += 1
            _maybe_restart()
            return res

        def _find(center):
            # /find: roll + pichhle 5 + agle 5 (record milta rahe to aage badhte raho)
            if _one(center) == "STOP":
                return
            for step in (-1, 1):
                miss, k = 0, 1
                while miss < 5:
                    n = int(center) + step * k
                    k += 1
                    if n < 0:
                        break
                    r = str(n).zfill(len(center))
                    if _one(r) == "STOP":
                        return
                    miss = 0 if r in cgbse_plan.FOUND else miss + 1
'''

OLD2 = '''            t0 = time.time()
            try:
                result = process_one(driver, wait, roll)
                timer.record(roll, time.time() - t0)
                plan.report(roll, result)
                if result == "STOP":
                    break'''
NEW2 = '''            t0 = time.time()
            try:
                result = _one(roll)
                timer.record(roll, time.time() - t0)
                if result == "STOP":
                    break'''

for old, new in ((OLD1, NEW1), (OLD2, NEW2)):
    n = s.count(old)
    if n != 1:
        print("RUK GAYA: hissa %d baar mila (1 hona chahiye):\n%s" % (n, old[:140]))
        sys.exit(1)
    s = s.replace(old, new)
open(path, "w", encoding="utf-8").write(s)
print("cgbse_marksheet-4.py me 2 badlav lag gaye (har %s rolls baad Chrome restart)." % "CGBSE_RESTART_EVERY")
