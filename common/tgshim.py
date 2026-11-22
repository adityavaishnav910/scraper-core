"""
common/tgshim.py - Telegram router (har script ka apna bot) + duplicate roak + "pehle bot DM, phir channel".

import hote hi requests.post/get ko badal deta hai:
  * har script (JOB_NAME) ka apna bot token use hota hai -- script ka token ignore
  * har message PEHLE OWNER_CHAT_ID (bot ka DM) par, FIR CHANNEL_ID par jaata hai
      - DM tabhi jaata hai jab aapne us bot par kam se kam ek baar /start dabaya ho
        (Telegram ka niyam: bot khud se kisi user ko pehla message nahi bhej sakta)
      - DM fail (403 / chat not found) ho to channel ka message KABHI nahi rukta
      - TG_DM_FIRST=0 set karo to DM band, sirf channel
  * ek hi message dobara nahi jaata (state/sent_<JOB>.txt)
      - channel ki key purani jaisi hi hai (purane ledger se duplicate nahi banega)
      - DM ki key alag ("|dm" ke saath), isliye DM ya channel me se jo fail hua sirf wahi dobara jaata hai
  * Telegram limits: ek chat me ~1 msg/sec, group/channel me 20 msg/min => har chat ke liye alag GAP (3.2s)
  * 429 par retry_after tak ruk kar dobara
  * getUpdates asli jaata hai (captcha ka jawab pahunchta hai), bas token sahi bot ka lagta hai
"""
import hashlib
import os
import re
import threading
import time

import requests

_op, _og = requests.post, requests.get
_RX = re.compile(r"https://api\.telegram\.org/bot([^/]+)/(\w+)")
_SEND = ("sendMessage", "sendPhoto", "sendDocument")
_plock = threading.Lock()
_last = {}  # chat -> aakhri slot ka time
_dm_dead_until = [0.0]
_warned = set()
JOB = os.environ.get("JOB_NAME", "").strip()
STATE = os.environ.get("STATE_DIR", "state")
GAP = float(os.environ.get("TG_MIN_INTERVAL", "3.2"))
DM_ON = os.environ.get("TG_DM_FIRST", "1").strip() != "0"
DM_RETRY_AFTER = 1800  # DM band mila to itni der (sec) baad dobara koshish


def job_token(job=None):
    """JOB_NAME -> uska bot token. Na mile to None (tab asli token chalega)."""
    j = (job if job is not None else JOB) or ""
    m = re.match(r"^bhuiyan_(\d+)$", j)
    if m:
        name = "BHUIYAN%s_BOT_TOKEN" % m.group(1)
    else:
        name = {"udise": "UDISE_BOT_TOKEN", "cgbse": "CGBSE_BOT_TOKEN",
                "cspdcl": "CSPDCL_BOT_TOKEN", "dpvcollage": "DPV_BOT_TOKEN"}.get(j)
    return (os.environ.get(name, "").strip() or None) if name else None


class _Ok:
    status_code = 200
    text = '{"ok":true,"result":{"message_id":0}}'

    def json(self):
        return {"ok": True, "result": {"message_id": 0}}


class _Fail:
    status_code = 599
    text = '{"ok":false,"description":"tgshim: network fail after retries"}'

    def json(self):
        return {"ok": False, "description": "tgshim: network fail after retries"}


class Ledger:
    def __init__(self, path):
        self.path, self.seen, self.lk = path, set(), threading.Lock()
        try:
            with open(path, encoding="utf-8") as f:
                self.seen = {l.strip() for l in f if l.strip()}
        except Exception:
            pass

    def has(self, k):
        with self.lk:
            return k in self.seen

    def add(self, k):
        with self.lk:
            if k in self.seen:
                return
            self.seen.add(k)
            try:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(k + "\n")
            except Exception:
                pass


LEDGER = Ledger(os.path.join(STATE, "sent_%s.txt" % (JOB or "x")))


def _file_hash(files):
    h = hashlib.sha1()
    try:
        for k in sorted(files or {}):
            v = files[k]
            f = v[1] if isinstance(v, (tuple, list)) else v
            pos = f.tell()
            h.update(f.read())
            f.seek(pos)
    except Exception:
        pass
    return h.hexdigest()


def _key(method, kw):
    d = kw.get("data") or kw.get("params") or kw.get("json") or {}
    txt = str(d.get("text") or d.get("caption") or "")
    raw = "%s|%s|%s" % (method, txt, _file_hash(kw.get("files")))
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:16]


def _pace(chat):
    """Har chat ka apna gap. Slot lock ke andar tay hota hai, neend lock ke bahar (doosri chat na ruke)."""
    with _plock:
        now = time.time()
        slot = max(now, _last.get(chat, 0.0) + GAP)
        _last[chat] = slot
    w = slot - now
    if w > 0:
        time.sleep(w)


def _rewind(files):
    try:
        for v in (files or {}).values():
            (v[1] if isinstance(v, (tuple, list)) else v).seek(0)
    except Exception:
        pass


def _explicit_dest_tokens():
    """Istihar bot + 11 Bhuiyan district-bots -- inka token kabhi shard-bot se
    overwrite NAHI hona chahiye (bilkul DB_BOT_TOKEN jaisa special-case)."""
    toks = {os.environ.get("ISTIHAR_BOT_TOKEN", "").strip()}
    toks.update(os.environ.get("BHUIYAN_DIST%d_BOT_TOKEN" % i, "").strip() for i in range(1, 12))
    toks.discard("")
    return toks


def _route(url):
    """(naya_url, dest_kind) -- dest_kind: "db" / "explicit" (Istihar/district) / None (shard bot)."""
    m = _RX.match(str(url))
    if not m:
        return None, None
    tok = m.group(1)
    db = os.environ.get("DB_BOT_TOKEN", "").strip()
    if db and tok == db:
        return str(url), "db"
    if tok in _explicit_dest_tokens():
        return str(url), "explicit"
    mine = job_token()
    if mine and tok != mine:
        return _RX.sub(lambda mm: "https://api.telegram.org/bot%s/%s" % (mine, mm.group(2)),
                       str(url), 1), None
    return str(url), None


def _with_chat(kw, chat):
    kw = dict(kw)
    for key in ("data", "params", "json"):
        d = kw.get(key)
        if isinstance(d, dict) and "chat_id" in d:
            d = dict(d)
            d["chat_id"] = chat
            kw[key] = d
    return kw


def _warn(tag, msg):
    if tag not in _warned:
        _warned.add(tag)
        print("[tgshim] %s" % msg)


def _dm_blocked(r):
    """Kya ye DM jawab 'bot ko /start nahi mila / block hai' jaisa hai?"""
    try:
        if r.status_code == 403:
            return True
        if r.status_code == 400 and "chat not found" in str(r.text).lower():
            return True
    except Exception:
        pass
    return False


def _send_one(url, a, kw, label, chat, key):
    """Ek jagah (dm/ch) bhejo: 5 koshish, 429 par ruko. Response wapas."""
    if chat is not None:
        kw = _with_chat(kw, chat)
    pace_chat = chat if chat is not None else "orig"
    last = None
    for _ in range(5):
        _pace(pace_chat)
        _rewind(kw.get("files"))
        try:
            r = _op(url, *a, **kw)
        except Exception as e:
            print("[tgshim] network error (%s), retry: %s" % (label, type(e).__name__))
            time.sleep(4)
            continue
        last = r
        if r.status_code == 429:
            try:
                wait = int((r.json().get("parameters") or {}).get("retry_after", 5))
            except Exception:
                wait = 5
            time.sleep(min(wait, 60) + 1)
            continue
        if label == "dm" and _dm_blocked(r):
            _dm_dead_until[0] = time.time() + DM_RETRY_AFTER
            _warn("dm403", "DM band: is bot par owner ne /start nahi dabaya (ya block hai). "
                           "Channel par bhejna jaari. 30 min baad DM dobara try hoga.")
            return r
        try:
            if r.status_code == 200 and r.json().get("ok"):
                LEDGER.add(key)
        except Exception:
            pass
        return r
    return last or _Fail()


def post(url, *a, **kw):
    m = _RX.match(str(url))
    if not m or m.group(2) not in _SEND:
        return _op(url, *a, **kw)
    method = m.group(2)
    u2, dest = _route(url)
    if dest in ("db", "explicit"):
        # DB bot ya Istihar/district bot -- seedha apni jagah, na DM duplicate
        # na regular CHANNEL_ID me duplicate.
        return _op(u2, *a, **kw)

    chan = os.environ.get("CHANNEL_ID", "").strip()
    owner = os.environ.get("OWNER_CHAT_ID", "").strip()
    k = _key(method, kw)
    ch_key = k              # purani key: purane ledger se duplicate nahi banega
    dm_key = k + "|dm"

    if LEDGER.has(ch_key):  # channel par pehle ja chuka (DM ke zamaane se pehle ka bhi) -> kuch nahi
        return _Ok()

    # 1) pehle bot ka apna DM (status/error dono)
    r_dm = None
    if (DM_ON and owner and owner != chan and time.time() >= _dm_dead_until[0]
            and not LEDGER.has(dm_key)):
        r_dm = _send_one(u2, a, kw, "dm", owner, dm_key)

    # 2) CHANNEL -- sirf files (document/photo) jaate hain, text (sendMessage)
    # KABHI channel par nahi jaata (chahe caller ne CHANNEL_ID bheja ho).
    if method == "sendMessage":
        LEDGER.add(ch_key)
        return r_dm or _Ok()

    r = _send_one(u2, a, kw, "ch", chan or None, ch_key)
    return r


def get(url, *a, **kw):
    m = _RX.match(str(url))
    if m:
        u2, _ = _route(url)
        return _og(u2 or url, *a, **kw)
    return _og(url, *a, **kw)


requests.post = post
requests.get = get
