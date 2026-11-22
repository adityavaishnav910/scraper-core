"""
common/notify.py  -  Telegram helper (sab 5 scripts yahi use karenge)

send_result(text, name="udise")   -> 5 bots me ek-ek karke ghoom ke CHANNEL me bhejta hai
send_file(path, caption, name)    -> file/photo-document bhejta hai (same rotation)
error(name, text)                 -> MyDatabase bot ke through OWNER ko error bhejta hai
db_send(text)                     -> MyDatabase bot se OWNER ko normal message

Tokens/IDs code me nahi likhne. Ye GitHub Secrets se environment me aate hain:
BOT1_TOKEN ... BOT5_TOKEN, CHANNEL_ID, DB_BOT_TOKEN, OWNER_CHAT_ID
"""
import hashlib
import os
import threading
import time

import requests

API = "https://api.telegram.org/bot{}/{}"
_lock = threading.Lock()
_counter = {}


def _tokens():
    out = []
    for i in range(1, 6):
        t = os.environ.get("BOT%d_TOKEN" % i, "").strip()
        if t:
            out.append(t)
    return out


def _call(token, method, data=None, file_path=None, file_field="document", tries=3):
    """Telegram API call. (ok, json) lautata hai. Kabhi exception nahi uthata."""
    j = {}
    for _ in range(tries):
        try:
            if file_path:
                with open(file_path, "rb") as fh:
                    r = requests.post(API.format(token, method), data=data,
                                      files={file_field: fh}, timeout=120)
            else:
                r = requests.post(API.format(token, method), data=data, timeout=60)
            j = r.json()
            if j.get("ok"):
                return True, j
            if j.get("error_code") == 429:  # bahut tez bhej rahe the
                wait = j.get("parameters", {}).get("retry_after", 5)
                time.sleep(min(int(wait), 60) + 1)
                continue
            return False, j
        except Exception as e:  # network error
            j = {"error": str(e)[:200]}
            time.sleep(2)
    return False, j


def _chunks(text, n=4000):
    text = str(text)
    return [text[i:i + n] for i in range(0, len(text), n)] or [""]


def _start_index(name, total):
    with _lock:
        i = _counter.get(name)
        if i is None:  # har script alag bot se shuru kare
            i = int(hashlib.md5(name.encode()).hexdigest(), 16) % total
        _counter[name] = i + 1
        return i


def send_result(text, name="default"):
    """Result channel me bhejo. Bot 1->2->3->4->5->1 ... ghoomta rahega."""
    toks = _tokens()
    chat = os.environ.get("CHANNEL_ID", "").strip()
    if not toks or not chat:
        error(name, "send_result fail: BOT tokens ya CHANNEL_ID secret nahi mila")
        return False
    ok_all = True
    for part in _chunks(text):
        start = _start_index(name, len(toks))
        sent, last = False, {}
        for k in range(len(toks)):  # ek bot fail ho to agla try
            ok, last = _call(toks[(start + k) % len(toks)], "sendMessage",
                             {"chat_id": chat, "text": part})
            if ok:
                sent = True
                break
        if not sent:
            ok_all = False
            error(name, "Channel me message nahi gaya: %s" % str(last)[:300])
    return ok_all


def send_file(path, caption="", name="default"):
    toks = _tokens()
    chat = os.environ.get("CHANNEL_ID", "").strip()
    if not toks or not chat:
        error(name, "send_file fail: BOT tokens ya CHANNEL_ID secret nahi mila")
        return False
    start = _start_index(name, len(toks))
    last = {}
    for k in range(len(toks)):
        ok, last = _call(toks[(start + k) % len(toks)], "sendDocument",
                         {"chat_id": chat, "caption": str(caption)[:1000]},
                         file_path=path)
        if ok:
            return True
    error(name, "File channel me nahi gayi: %s" % str(last)[:300])
    return False


def db_send(text, chat_id=None):
    """MyDatabase bot se OWNER ko message."""
    tok = os.environ.get("DB_BOT_TOKEN", "").strip()
    chat = chat_id or os.environ.get("OWNER_CHAT_ID", "").strip()
    if not tok or not chat:
        return False
    ok_all = True
    for part in _chunks(text):
        ok, _ = _call(tok, "sendMessage", {"chat_id": chat, "text": part})
        ok_all = ok_all and ok
    return ok_all


def db_send_file(path, caption="", chat_id=None):
    tok = os.environ.get("DB_BOT_TOKEN", "").strip()
    chat = chat_id or os.environ.get("OWNER_CHAT_ID", "").strip()
    if not tok or not chat:
        return False
    ok, _ = _call(tok, "sendDocument", {"chat_id": chat, "caption": str(caption)[:1000]},
                  file_path=path)
    return ok


def error(name, text):
    """Error MyDatabase bot par. Ye function kabhi crash nahi karta."""
    try:
        return db_send("⚠️ [%s]\n%s" % (name, str(text)[-3500:]))
    except Exception:
        return False
