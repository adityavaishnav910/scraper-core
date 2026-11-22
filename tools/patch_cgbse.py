#!/usr/bin/env python3
"""cgbse_marksheet-4.py me block-plan jodta hai. Har badlav ka text bilkul match hona chahiye,
warna kuch bhi likhe bina ruk jaata hai. Dobara chalane par 'pehle se lagaa hai' bata deta hai."""
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "cgbse_marksheet-4.py"
s = open(path, encoding="utf-8").read()
if "cgbse_plan" in s:
    print("Pehle se lagaa hua hai, kuch nahi badla.")
    sys.exit(0)

EDITS = []

EDITS.append(('''def years_in_order():
    if PREFERRED_YEAR in YEARS_TO_TRY:
        return [PREFERRED_YEAR] + [y for y in YEARS_TO_TRY if y != PREFERRED_YEAR]
    return list(YEARS_TO_TRY)
''', '''from common import cgbse_plan, priority

def years_in_order(roll=None):
    # prefix ka saal pata ho to sirf wahi saal (common/cgbse_plan.py)
    return cgbse_plan.years_for(roll, YEARS_TO_TRY, PREFERRED_YEAR)
'''))

EDITS.append(('''    for year in years_in_order():
        print(f"  Roll {roll} -> Year {year} try kar rahe hain...")''',
'''    for year in years_in_order(roll):
        print(f"  Roll {roll} -> Year {year} try kar rahe hain...")'''))

EDITS.append(('''                    PREFERRED_YEAR = year
                    return "DONE"''', '''                    PREFERRED_YEAR = year
                    cgbse_plan.learn(roll, year)
                    return "DONE"'''))

EDITS.append(('''        for i, roll in enumerate(pending, 1):
            print(f"\\n=== {i}/{len(pending)} : {roll} ===")
            t0 = time.time()
            try:
                result = process_one(driver, wait, roll)
                timer.record(roll, time.time() - t0)
                if result == "STOP":
                    break''', '''        plan = cgbse_plan.Plan(all_rolls, done, notify=tg_send_message)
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

        i = 0
        while True:
            pri = priority.pending(JN)
            if pri:
                tok, val = pri[0]
                print(f"\\n=== /find : {val} (pichhle 5 + agle 5) ===")
                _find(val)
                priority.done(JN, tok)
                continue
            roll = plan.next_roll()
            if roll is None:
                break
            i += 1
            print(f"\\n=== {i} : {roll} (baaki list: {len(pending)}) ===")
            t0 = time.time()
            try:
                result = process_one(driver, wait, roll)
                timer.record(roll, time.time() - t0)
                plan.report(roll, result)
                if result == "STOP":
                    break'''))

EDITS.append(('''            if i % 10 == 0 or i == len(pending):
                print(f"[TIME] {timer.summary(len(pending))}")

        # ---- FINAL LAST-RESORT PASS''', '''            if i % 10 == 0:
                print(f"[TIME] {timer.summary(len(pending))}")

        # ---- FINAL LAST-RESORT PASS'''))

EDITS.append(('''        if not [r for r in all_rolls if r not in still_done]:
            import common.jobdone''', '''        if cgbse_plan.PLAN_FINISHED or not [r for r in all_rolls if r not in still_done]:
            import common.jobdone'''))

for old, new in EDITS:
    n = s.count(old)
    if n != 1:
        print("RUK GAYA: ye hissa file me %d baar mila (1 hona chahiye):\n%s" % (n, old[:160]))
        sys.exit(1)
    s = s.replace(old, new)
open(path, "w", encoding="utf-8").write(s)
print("cgbse_marksheet-4.py me %d badlav lag gaye." % len(EDITS))
