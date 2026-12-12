#!/usr/bin/env python3
"""udise.py (patch_udise.py pehle se lagaa hona chahiye): har candidate icon ko 10s ki jagah
25s ka wait do -- site slow hai, purana code bhi ~30s deta tha."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "udise.py"
s = open(path, encoding="utf-8").read()
OLD = "def open_student_detail(driver, row, per_try=10):"
NEW = "def open_student_detail(driver, row, per_try=25):"
if s.count(OLD) == 0 and s.count(NEW) == 1:
    print("Pehle se lagaa hua hai."); sys.exit(0)
if s.count(OLD) != 1:
    print("RUK GAYA: hissa %d baar mila (1 hona chahiye)" % s.count(OLD)); sys.exit(1)
open(path, "w", encoding="utf-8").write(s.replace(OLD, NEW))
print("udise.py me per_try 10s -> 25s badla.")
