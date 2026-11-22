import re, subprocess, shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

HEX = "0123456789ABCDEF"
FIX = {"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "Z": "2", "G": "6", "T": "7"}

def _clean(s):
    s = re.sub(r"[^0-9A-Za-z]", "", s or "").upper()
    return "".join(FIX.get(c, c) for c in s if FIX.get(c, c) in HEX)

def read_captcha(path, length=6):
    if not shutil.which("tesseract"):
        return None
    try:
        from PIL import Image, ImageOps, ImageFilter
        g = Image.open(path).convert("L")
        g = g.resize((g.width * 3, g.height * 3), Image.BICUBIC)
    except Exception:
        return None
    jobs = [(t, p) for t in (90, 110, 130, 150) for p in (7, 8)]
    def one(j):
        t, p = j
        try:
            b = g.point(lambda v: 255 if v > t else 0).filter(ImageFilter.MedianFilter(3))
            b = ImageOps.expand(b, border=30, fill=255)
            tmp = f"{path}.h{t}_{p}.png"
            b.save(tmp)
            out = subprocess.run(
                ["tesseract", tmp, "stdout", "--psm", str(p), "--oem", "1",
                 "-c", "tessedit_char_whitelist=" + HEX], capture_output=True, text=True, timeout=30).stdout
            return _clean(out)
        except Exception:
            return ""
    with ThreadPoolExecutor(max_workers=4) as ex:
        reads = [r for r in ex.map(one, jobs) if len(r) == length]
    print(f"    [OCR-HEX] reads: {reads}", flush=True)
    if len(reads) < 3:
        return None
    return "".join(Counter(r[i] for r in reads).most_common(1)[0][0] for i in range(length))
