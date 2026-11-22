#!/usr/bin/env python3
"""cgbse: check_result() ke NOT_FOUND ko OCR-shayad-galat na maano, turant maano."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "cgbse_marksheet-4.py"
s = open(path, encoding="utf-8").read()
if "outcome == \"NOT_FOUND\" and " in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)
OLD = '''                if source == "ocr":
                    # Site galat captcha aur "record nahi" dono par ek jaisa message dikha sakti hai,
                    # isliye script ke padhe captcha par NOT FOUND maan lena sahi nahi.
                    # Refresh Image dabakar naya captcha padhte hain; OCR_MAX_TRIES ke baad aap type karoge.
                    ocr_fails += 1'''
NEW = '''                if source == "ocr" and outcome == "CAPTCHA_WRONG":
                    # Sirf jab site ne saaf "captcha wrong" bola ho tabhi OCR par shaq karo.
                    # NOT_FOUND seedha neeche [NOT FOUND] me chala jaata hai (loop nahi).
                    ocr_fails += 1'''
if s.count(OLD) != 1:
    print("RUK GAYA: hissa %d baar mila" % s.count(OLD)); sys.exit(1)
open(path, "w", encoding="utf-8").write(s.replace(OLD, NEW))
print("cgbse_marksheet-4.py me 1 badlav laga.")
