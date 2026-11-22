import re
_ocr = None
def read_captcha(path):
    global _ocr
    try:
        if _ocr is None:
            import ddddocr
            _ocr = ddddocr.DdddOcr(show_ad=False)
        raw = open(path, "rb").read()
        out = _ocr.classification(raw)
        out = re.sub(r"[^0-9A-Za-z]", "", out or "")
        print(f"    [DDDD] read: {out}", flush=True)
        return out if 4 <= len(out) <= 8 else None
    except Exception as e:
        print(f"    [DDDD] error: {type(e).__name__}", flush=True)
        return None
