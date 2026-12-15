#!/usr/bin/env python3
import sys as _sy, os as _os
_sy.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import botstats as _st
"""
CG BHUIYAN MASTER (v8)
  python bhuiyan_master.py B probe | B test | B     (Section B)
  python bhuiyan_master.py A probe | A test | A     (Section A)
  python bhuiyan_master.py                          (A + B)
Probe output: Download/bhuiyan_debug/probe_log.txt

v7 -> v8 me kya badla:
 1. PURA CHHATTISGARH: jila -> tehsil -> gram, ek-ek karke apne aap (A aur B dono).
    Config me "" khali chhodo to us level par sab kuch chalega.
 2. MESSAGE (terminal + Telegram dono): gram poora, tehsil poori, jila poora, sab poora.
 3. TIME: har gram / tehsil / jila ka time sec/min/hr me, average per gram, kul chala hua time.
 4. FAIL GRAM: jis gram me dikkat aaye use chhod do, aage badho. Sabse LAST me
    (poori list khatam hone ke baad) sirf wahi bache hue gram ek final attempt me.
 5. PROGRESS: GRAMDONE / TEHSILDONE / DISTDONE keys. Dobara chalane par poore ho chuke skip.
"""
import os, re, sys, time, glob, shutil, socket, hashlib, base64, tempfile, subprocess
import common.tgshim  # noqa
import traceback, queue, threading
import requests
from selenium.common.exceptions import StaleElementReferenceException

DOWNLOAD_DIR = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + ""

# ---------------------------------------------------------------
# MULTI-BOT SLOTS (future 10-bot / 24x7 Oracle setup ke liye jagah)
# ---------------------------------------------------------------
BOT_SLOT_1 = __import__("os").environ.get("BOT1_TOKEN", "dummy")
BOT_SLOT_2 = ""   # doosra reserve bot

_btf2 = os.path.join(DOWNLOAD_DIR, "bot_token.txt")
BOT_TOKEN    = BOT_SLOT_1 or (open(_btf2).read().strip() if os.path.exists(_btf2) else "dummy")
CHANNEL_ID   = "-1003928893886"
ISTIHAR_BOT_TOKEN = os.environ.get("ISTIHAR_BOT_TOKEN", "")   # Section B PDFs/screenshots SIRF isi bot ko

# Section A: 11 bots, 3 jile/bot (11*3=33, CG ke saare jile). Site se jo order
# aaye usi hisaab se index-wise baant dete hain -- koi fixed jila-naam-list
# nahi chahiye.
DIST_BOT_TOKENS = [os.environ.get(f"BHUIYAN_DIST{i}_BOT_TOKEN", "") for i in range(1, 12)]
CUR_DISTRICT_INDEX = [0]   # walk() update karta hai; list isliye taaki closures se mutate ho sake

def dist_api():
    """Current jile (CUR_DISTRICT_INDEX) ke hisaab se 11 bots me se sahi ek."""
    if not any(DIST_BOT_TOKENS):
        return None
    idx = (CUR_DISTRICT_INDEX[0] // 3) % len(DIST_BOT_TOKENS)
    tok = DIST_BOT_TOKENS[idx]
    return f"https://api.telegram.org/bot{tok}" if tok else None
SMART_FILTER_MIN_BASES = 10**12   # bandh: malik ka niyam hai "koi bhi base chhutna nahi chahiye"

# ---- Section A (khasra) ----
# "" = us level par sab kuch (jila "" => sare jile, tehsil "" => jile ki sari tehsil, gram "" => sare gram)
A_DISTRICT = "बिलासपुर"
A_TEHSIL   = ""
A_GRAM     = ""
KHASRA_LIST_FILE = os.path.join(DOWNLOAD_DIR, "khasra_list.txt")   # sabke liye common list
KHASRA_DIR = os.path.join(DOWNLOAD_DIR, "khasra_lists")            # gram-wise: jila_tehsil_gram.txt
os.makedirs(KHASRA_DIR, exist_ok=True)
CUR_A = {"d": "", "t": "", "g": ""}   # abhi kaun sa gram chal raha hai

# ---- Section B (notice/ishtehar) ----
B_DISTRICT  = ""              # "" = Chhattisgarh ke sare jile
B_TEHSIL    = ""              # "" = jile ki sari tehsil
B_GRAM      = ""              # "" = tehsil ke sare gram
B_GRAM_CODE = "078000018"     # B_GRAM set ho aur option me ye code ho to pehle ise dhundhega
B_ANCHOR    = "बिलासपुर"       # sirf district dropdown pehchanne ke liye, ise mat badlo

URL_A = "https://revenue.cg.nic.in/bhuiyanuser/User/Selection_Report_For_KhasraDetail.aspx"
URL_B = "https://revenue.cg.nic.in/bhuiyanreport/User/PropertyRegistration_Status_NoticeAdvertisement.aspx"

CHROMIUM_BIN = (__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium-browser") or __import__("shutil").which("chromium"))
CHROMEDRIVER = (__import__("shutil").which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver")

TMP_SHOTS  = os.path.join(DOWNLOAD_DIR, "bhuiyan_results")
_SH_SFX    = ("_shard" + os.environ["BHUIYAN_SHARD"]) if os.environ.get("BHUIYAN_SHARD") else ""
PDF_DIR    = os.path.join(DOWNLOAD_DIR, "bhuiyan_pdfs" + _SH_SFX)
SEND_DIR   = os.path.join(DOWNLOAD_DIR, "bhuiyan_sendq" + _SH_SFX)
DEBUG_DIR  = os.path.join(DOWNLOAD_DIR, "bhuiyan_debug")
_SHARD_SUFFIX = "_shard" + os.environ["BHUIYAN_SHARD"] if os.environ.get("BHUIYAN_SHARD") else ""
PROGRESS_A = os.path.join(DOWNLOAD_DIR, f"bhuiyan_progress_A{_SHARD_SUFFIX}.txt")
PROGRESS_B = os.path.join(DOWNLOAD_DIR, f"bhuiyan_progress_B{_SHARD_SUFFIX}.txt")
PROBE_FILE = os.path.join(DEBUG_DIR, "probe_log.txt")
for _d in (TMP_SHOTS, PDF_DIR, SEND_DIR, DEBUG_DIR):
    os.makedirs(_d, exist_ok=True)

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
MODE = "run"          # run / probe / test

A_ITEMS = [
    ("उड़ान खसरा", "Udaan Khasra"),
    ("नक्शा", "Naksha"),
    ("href:KhasraLogReport_citizen", "LOG Report"),
    ("href:CspdclDetailsDisplay", "Bijli Connection"),
    ("खतौनी-BI", "B1 Khatauni BI"),
    ("खण्ड-1", "B2 Khand-1"),
    ("(फसल विवरण)", "Fasal Vivran"),
    ("(पूर्व वर्ष फसल विवरण)", "Purv Varsh Fasal"),
    ("संपत्ति कर", "Sampatti Kar"),
    ("पंजीयन ब्योरे", "Panjiyan"),
]
ONLY = [x.strip() for x in os.environ.get("ONLY", "").split(",") if x.strip()]
A_ITEMS = [x for x in A_ITEMS if not ONLY or x[1] in ONLY]
NO_RECORD_WORDS = ["Data Not Found", "No Record", "रिकार्ड मौजूद नहीं", "प्राप्त नहीं हुआ",
                   "रिकॉर्ड नहीं", "डाटा उपलब्ध नहीं", "कोई रिकॉर्ड"]
VIEW_XP = ("//*[self::input or self::button or self::a]"
           "[contains(@value,'विवरण देखें') or contains(text(),'विवरण देखें')]")

SENT_HASHES, DEBUG_DONE = set(), set()
LAST_ALERT = ""


DEAD = False
DIED_COUNT = 0

def browser_died_flag():
    global DIED_COUNT
    c = DIED_COUNT
    DIED_COUNT = 0
    return c >= 2

def where(e):
    try:
        fr = traceback.extract_tb(e.__traceback__)[-1]
        return f"{type(e).__name__} @ {fr.name}:{fr.lineno}"
    except Exception:
        return type(e).__name__

def note_err(e):
    global DIED_COUNT
    try:
        if is_dead(e):
            DIED_COUNT += 1
    except Exception:
        pass

def plog(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    with open(PROBE_FILE, "a", encoding="utf-8") as f:
        f.write(s + "\n")


# ---------------- TIME TRACKING (sec / min / hour) ----------------
def fmt_duration(seconds):
    seconds = max(0, seconds)
    return f"{seconds:.1f}s / {seconds/60:.2f}min / {seconds/3600:.3f}hr"

class Timer:
    def __init__(self):
        self.start_t = time.time()
        self.items = []

    def record(self, label, seconds):
        self.items.append((label, seconds))

    def summary(self, total_expected=None):
        elapsed = time.time() - self.start_t
        done = len(self.items)
        avg = (sum(s for _, s in self.items) / done) if done else 0
        mx = max((s for _, s in self.items), default=0)
        out = (f"Elapsed: {fmt_duration(elapsed)} | Done: {done} | "
               f"Avg/item: {fmt_duration(avg)} | Max/item: {fmt_duration(mx)}")
        if total_expected:
            eta = max(0, total_expected - done) * avg
            out += f" | ETA: {fmt_duration(eta)}"
        return out


# ---------------- SMART SEARCH FOR BIG LIST FILES ----------------
def find_last_valid_boundary(check_fn, low, high):
    """Binary-search se bade range me aakhri 'valid/registered' index dhundo:
    pehle low, phir high, phir dono ke beech ka center check karo -- jis
    aadhe me valid milta hai usi aadhe ko aage bisect karte jao, jab tak
    range 1 tak simat na jaaye."""
    if not check_fn(low):
        return None
    if check_fn(high):
        return high
    lo, hi = low, high
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if check_fn(mid):
            lo = mid
        else:
            hi = mid
    return lo


# ---------------- TELEGRAM ----------------
import sys as _s, os as _o, re as _re
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
# purana Rotator hamesha "dummy" token deta tha (dead stub, kabhi kaam
# nahi karta tha) -- ab seedha asli BOT_TOKEN (TG_API) use karte hain,
# jaisa baaki scripts (cgbse/cspdcl/dpv) mein already hai.
def _api_for(txt):
    return TG_API

DB_BOT_TOKEN  = os.environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "")
DB_API        = f"https://api.telegram.org/bot{DB_BOT_TOKEN}"

def tg_msg(text, retries=3):
    """Text status/error -- channel par NAHI (channel sirf files). Apne
    (rotator) bot ko DM hota hai (tgshim route karta hai), aur ek copy
    DB/owner bot ko bhi (consolidated feed)."""
    _st.ev("bhuiyan", text, "msg")
    if ONLY and text.startswith("Khasra ") and "Report IDs" in text:
        return True
    ok = False
    for _ in range(retries):
        try:
            r = requests.post(f"{_api_for(text)}/sendMessage",
                              data={"chat_id": OWNER_CHAT_ID or CHANNEL_ID, "text": text[:4000]}, timeout=30).json()
            if r.get("ok"):
                ok = True
                break
        except Exception as e:
            print("   [TG msg]", type(e).__name__)
        time.sleep(2)
    if DB_BOT_TOKEN and OWNER_CHAT_ID:
        try:
            requests.post(f"{DB_API}/sendMessage",
                          data={"chat_id": OWNER_CHAT_ID, "text": text[:4000]}, timeout=30)
        except Exception as e:
            print("   [TG msg DB]", type(e).__name__)
    return ok

def tg_photo(path, caption="", retries=4):
    _st.ev("bhuiyan", caption, "file")
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = requests.post(f"{_api_for(caption)}/sendPhoto",
                                  data={"chat_id": CHANNEL_ID, "caption": caption[:1024]},
                                  files={"photo": f}, timeout=60).json()
            if r.get("ok"):
                return True
            print("   [TG photo]", r.get("description"))
        except Exception as e:
            print("   [TG photo]", type(e).__name__)
        time.sleep(3)
    return False

def tg_doc(path, caption="", fname=None, retries=4, bot=None):
    _st.ev("bhuiyan", caption, "file")
    fname = fname or os.path.basename(path)
    if bot == "istihar" and ISTIHAR_BOT_TOKEN:
        api = f"https://api.telegram.org/bot{ISTIHAR_BOT_TOKEN}"
    else:
        api = dist_api() or _api_for(caption)   # Section A: district-wise 11-bot routing, fallback purana rotator
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = requests.post(f"{api}/sendDocument",
                                  data={"chat_id": CHANNEL_ID, "caption": caption[:1024]},
                                  files={"document": (fname, f)}, timeout=120).json()
            if r.get("ok"):
                return True
            print("   [TG doc]", r.get("description"))
        except Exception as e:
            print("   [TG doc]", type(e).__name__)
        time.sleep(3)
    return False

# Upload alag thread mein: browser ruke bina agla download chalta rehta hai
SENDQ = queue.Queue()

def _sender():
    while True:
        path, fname, cap, on_ok, bot = SENDQ.get()
        try:
            ok = tg_doc(path, cap, fname=fname, bot=bot)
            if ok:
                if on_ok:
                    on_ok()
            else:
                tg_msg(f"⚠️ Upload FAIL: {fname}")
        except Exception as e:
            print("   [sender]", where(e))
        finally:
            try:
                os.remove(path)
            except Exception:
                pass
            SENDQ.task_done()

threading.Thread(target=_sender, daemon=True).start()


# ---------------- PROGRESS ----------------
def load_done(path):
    if MODE == "test" or not os.path.exists(path):
        return set()
    out = set()
    for l in open(path, encoding="utf-8"):
        if not l.strip():
            continue
        parts = l.rstrip("\n").split("\t")
        if len(parts) > 1 and parts[1].startswith("PARTIAL"):
            continue
        out.add(parts[0])
    return out

def save_done(path, key, status=""):
    if MODE == "test":
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{key}\t{status}\n")


# ---------------- BROWSER ----------------
def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p

def kill_old():
    os.system("pkill -f 'bhuiyan_prof_%s_' >/dev/null 2>&1" % os.environ.get("BHUIYAN_SHARD", "0"))
    time.sleep(1)

def versions_ok():
    try:
        cv = subprocess.check_output([CHROMIUM_BIN, "--version"], text=True, timeout=30)
        dv = subprocess.check_output([CHROMEDRIVER, "--version"], text=True, timeout=30)
        cm = re.search(r"(\d+)\.\d+\.\d+\.\d+", cv).group(1)
        dm = re.search(r"(\d+)\.\d+\.\d+\.\d+", dv).group(1)
        print(f"Chromium {cm} | ChromeDriver {dm}")
        if cm != dm:
            msg = f"Version mismatch: Chromium {cm} vs ChromeDriver {dm}. pkg upgrade chromium chromedriver chalao."
            print(msg)
            tg_msg(msg)
            return False
    except Exception as e:
        print("[version check]", type(e).__name__, "- aage badh rahe hain")
    return True

def clear_dirs():
    for dd in (PDF_DIR, SEND_DIR):
        for f in glob.glob(os.path.join(dd, "*")):
            try:
                os.remove(f)
            except Exception:
                pass

def make_driver():
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    kill_old()
    clear_dirs()
    profile = tempfile.mkdtemp(prefix="bhuiyan_prof_%s_" % os.environ.get("BHUIYAN_SHARD", "0"))
    o = webdriver.ChromeOptions()
    o.binary_location = CHROMIUM_BIN
    for a in ["--no-sandbox", "--disable-dev-shm-usage", "--headless=new", "--disable-gpu",
              "--window-size=1280,2200", f"--remote-debugging-port={free_port()}",
              f"--user-data-dir={profile}"]:
        o.add_argument(a)
    o.page_load_strategy = "eager"
    o.set_capability("unhandledPromptBehavior", "ignore")
    o.add_experimental_option("prefs", {
        "download.default_directory": PDF_DIR,
        "download.prompt_for_download": False,
        "plugins.always_open_pdf_externally": True,
    })
    d = webdriver.Chrome(service=Service(CHROMEDRIVER), options=o)
    d.set_page_load_timeout(60)
    d._profile_dir = profile
    try:
        d.execute_cdp_cmd("Page.setDownloadBehavior", {"behavior": "allow", "downloadPath": PDF_DIR})
    except Exception:
        pass
    return d

def is_dead(e):
    n = type(e).__name__
    t = str(e)
    return n in ("MaxRetryError", "NewConnectionError", "InvalidSessionIdException", "ProtocolError",
                 "NoSuchWindowException") \
        or "invalid session id" in t or "Max retries" in t or "disconnected" in t or "no such window" in t

def revive(d):
    """Purane driver ko band karke naya banao. d ki jagah naya driver return."""
    try:
        quit_driver(d)
    except Exception:
        pass
    time.sleep(3)
    nd = make_driver()
    print("      [revive] naya Chrome shuru")
    return nd

def quit_driver(d):
    try:
        d.quit()
    except Exception:
        pass
    try:
        _p = d.service.process
        if _p and _p.poll() is None:
            _p.kill()
    except Exception:
        pass
    shutil.rmtree(getattr(d, "_profile_dir", ""), ignore_errors=True)

def dismiss_alert(d):
    global LAST_ALERT
    try:
        a = d.switch_to.alert
        LAST_ALERT = a.text
        a.accept()
        return True
    except Exception:
        return False

def cleanup_windows(d, main):
    for _ in range(3):
        try:
            for h in list(d.window_handles):
                if h != main:
                    try:
                        d.switch_to.window(h)
                        dismiss_alert(d)
                        d.close()
                    except Exception:
                        dismiss_alert(d)
            d.switch_to.window(main)
            dismiss_alert(d)
            return
        except Exception:
            dismiss_alert(d)
            time.sleep(0.5)

def js_click(d, el):
    from selenium.common.exceptions import UnexpectedAlertPresentException
    try:
        d.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        time.sleep(0.3)
        try:
            el.click()
        except StaleElementReferenceException:
            raise
        except UnexpectedAlertPresentException:
            return
        except Exception:
            d.execute_script("arguments[0].click();", el)
    except UnexpectedAlertPresentException:
        return

def click_xpath(d, xp, tries=4):
    from selenium.webdriver.common.by import By
    last = None
    for _ in range(tries):
        try:
            els = [e for e in d.find_elements(By.XPATH, xp) if e.is_displayed()]
            if not els:
                time.sleep(1)
                continue
            js_click(d, els[0])
            return True
        except StaleElementReferenceException as e:
            last = e
            time.sleep(1)
    if last:
        raise last
    return False

def select_dd(d, getter, wanted, tries=15):
    """Dropdown chuno (wanted = text ya text ki list). Har try mein element fresh."""
    from selenium.webdriver.support.ui import Select
    cands = [wanted] if isinstance(wanted, str) else list(wanted)
    cands = [c.strip() for c in cands if c and c.strip()]
    texts = []
    for _ in range(tries):
        try:
            sel = Select(getter())
            texts = [o.text.strip() for o in sel.options]
            idx = None
            for c in cands:
                idx = next((i for i, t in enumerate(texts) if t == c), None)
                if idx is None:
                    idx = next((i for i, t in enumerate(texts) if c in t), None)
                if idx is not None:
                    break
            if idx is not None:
                sel.select_by_index(idx)
                time.sleep(2.5)
                return texts[idx], texts
        except (StaleElementReferenceException, IndexError, StopIteration):
            pass
        time.sleep(1)
    return None, texts

def cur_files():
    return set(glob.glob(os.path.join(PDF_DIR, "*")))

def wait_fresh_download(before, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        new = [f for f in cur_files() - before if not f.endswith((".crdownload", ".tmp"))]
        if new:
            time.sleep(0.3)
            return new[0]
        time.sleep(0.25)
    return None

def body_text(d):
    from selenium.webdriver.common.by import By
    try:
        return d.find_element(By.TAG_NAME, "body").text
    except Exception:
        return ""

def has_no_record(text):
    return any(w in text for w in NO_RECORD_WORDS)

def dump_debug(d, tag):
    if tag in DEBUG_DONE:
        return
    DEBUG_DONE.add(tag)
    try:
        p = os.path.join(DEBUG_DIR, re.sub(r"[^\w\-]", "_", tag) + ".html")
        open(p, "w", encoding="utf-8").write(d.page_source)
        print(f"      [debug] HTML dump: {p}")
    except Exception:
        pass

def shot_fallback(d, base_name, cap, bot=None):
    p = os.path.join(TMP_SHOTS, base_name + ".png")
    try:
        h = d.execute_script("return document.body.scrollHeight;")
        d.set_window_size(1280, max(1200, min(int(h), 6000)))
        time.sleep(0.4)
        d.save_screenshot(p)
        ok = tg_doc(p, cap, bot=bot)
    finally:
        try:
            os.remove(p)
        except Exception:
            pass
    return ok

def safe(s):
    return re.sub(r"[^\w\-]", "_", s.replace("/", "-"))

def deliver(path, fname_base, cap, on_ok=None, bot=None):
    """File ko queue mein daalta hai (upload alag thread). Same content ho to skip.
    Kabhi-kabhi file download/rename ke turant baad gayab mil jaati hai (race) --
    ab crash hone ki jagah thoda ruk ke dobara dekhte hain, tab bhi na mile to FAIL."""
    ext = os.path.splitext(path)[1] or ".pdf"
    for _ in range(3):
        if os.path.exists(path):
            break
        time.sleep(0.4)
    else:
        print(f"      [deliver] file gayab ho gayi (race): {path}")
        return "FAIL"
    try:
        h = hashlib.md5(open(path, "rb").read()).hexdigest()
    except FileNotFoundError:
        print(f"      [deliver] file gayab ho gayi (race): {path}")
        return "FAIL"
    if h in SENT_HASHES:
        print("      duplicate file -> skip")
        os.remove(path)
        return "DUP"
    SENT_HASHES.add(h)
    dest = os.path.join(SEND_DIR, f"{time.time_ns()}{ext}")
    try:
        shutil.move(path, dest)
    except FileNotFoundError:
        SENT_HASHES.discard(h)
        print(f"      [deliver] move se theek pehle file gayab ho gayi: {path}")
        return "FAIL"
    SENDQ.put((dest, fname_base + ext, cap, on_ok, bot))
    return "SENT"

def print_to_pdf(d, fname_base):
    r = d.execute_cdp_cmd("Page.printToPDF", {"printBackground": True, "preferCSSPageSize": True})
    p = os.path.join(PDF_DIR, fname_base + "_print.pdf")
    with open(p, "wb") as f:
        f.write(base64.b64decode(r["data"]))
    return p

def wait_outcome(d, before, tabs, timeout=12):
    global LAST_ALERT
    end = time.time() + timeout
    while time.time() < end:
        try:
            a = d.switch_to.alert
            LAST_ALERT = a.text
            a.accept()
            return "alert", LAST_ALERT
        except Exception:
            pass
        new = [f for f in cur_files() - before if not f.endswith((".crdownload", ".tmp"))]
        if new:
            time.sleep(0.3)
            return "file", new[0]
        try:
            if len(d.window_handles) > len(tabs):
                return "tab", [h for h in d.window_handles if h not in tabs][0]
        except Exception:
            pass
        time.sleep(0.2)
    return None, None

def handle_tab(d, label, fname_base, cap, before, on_ok=None, bot=None):
    from selenium.webdriver.common.by import By
    time.sleep(3)
    if has_no_record(body_text(d)):
        return "NORECORD"
    if label == "LOG Report":
        try:
            n = d.execute_script("""
var c=document.querySelectorAll('.accordion-collapse');
c.forEach(function(e){e.classList.add('show');e.style.height='auto';});
document.querySelectorAll('.accordion-button').forEach(function(b){b.classList.remove('collapsed');});
return c.length;""")
            print("      [LOG] patti kholi:", n)
            time.sleep(2)
            dismiss_alert(d)
            r = deliver(print_to_pdf(d, fname_base), fname_base, cap, on_ok, bot=bot)
            shot_fallback(d, fname_base + "_shot", cap + " (screenshot)", bot=bot)
            return r
        except Exception as e:
            print("      [LOG print]", where(e))
    if label == "Naksha":
        try:
            end0 = time.time() + 20
            while time.time() < end0 and d.current_url in ("about:blank", ""):
                time.sleep(0.5)
            xp = ("//*[self::a or self::button or self::input]"
                  "[contains(normalize-space(.),'Download Report') or contains(@value,'Download Report')]")
            btn = []
            end = time.time() + 25
            while time.time() < end and not btn:
                btn = [e for e in d.find_elements(By.XPATH, xp) if e.is_displayed()]
                if not btn:
                    time.sleep(1)
            if btn:
                js_click(d, btn[0])
                f = wait_fresh_download(before, 40)
                if f:
                    return deliver(f, fname_base, cap, on_ok, bot=bot)
            else:
                dump_debug(d, "naksha_tab")
                plog("naksha url:", d.current_url, "| title:", d.title, "| len:", len(d.page_source))
        except Exception as e:
            print("      [Naksha]", where(e))
    f = wait_fresh_download(before, 3)
    if f:
        return deliver(f, fname_base, cap, on_ok, bot=bot)
    return "SENT" if shot_fallback(d, fname_base, cap + " (screenshot)", bot=bot) else "FAIL"

def _after_click_inner(d, before, tabs, label, fname_base, cap, main, extra=None, on_ok=None, bot=None):
    """Return: SENT / DUP / NORECORD / FAIL"""
    kind, val = wait_outcome(d, before, tabs, 12)
    if kind is None and extra:
        kind, val = extra()
    if kind == "alert":
        print(f"      [{label}] alert: {val}")
        return "NORECORD"
    if kind == "file":
        return deliver(val, fname_base, cap, on_ok, bot=bot)
    if kind == "tab":
        try:
            d.switch_to.window(val)
        except Exception:
            f = wait_fresh_download(before, 10)
            d.switch_to.window(main)
            return deliver(f, fname_base, cap, on_ok, bot=bot) if f else "FAIL"
        try:
            return handle_tab(d, label, fname_base, cap, before, on_ok, bot=bot)
        finally:
            try:
                d.close()
            except Exception:
                pass
            d.switch_to.window(main)
    if has_no_record(body_text(d)):
        return "NORECORD"
    dump_debug(d, f"{label}_nothing")
    return "FAIL"


def after_click(*a, **k):
    d = a[0]
    main = a[6]
    try:
        return _after_click_inner(*a, **k)
    except Exception as e:
        if type(e).__name__ == "UnexpectedAlertPresentException":
            dismiss_alert(d)
            cleanup_windows(d, main)
            print("      [alert pakda]", LAST_ALERT)
            return "NORECORD"
        raise


# ================= COMMON: message + jila/tehsil/gram ghumane wala =================
def announce(text):
    """Terminal + Telegram dono par."""
    bar = "=" * 60
    print(f"\n{bar}\n{text}\n{bar}\n")
    tg_msg(text)

def listing(fn, label, *a):
    """List laane me 3 try. Chrome mara ho to error upar jaane do (run_section restart karega)."""
    for t in range(1, 4):
        try:
            return fn(*a)
        except Exception as e:
            note_err(e)
            if is_dead(e):
                raise
            print(f"   [list] {label} try {t}/3: {where(e)}")
            time.sleep(3)
    tg_msg(f"[list] list nahi mili: {label}")
    return []

def with_retries(tag, kp, timer, max_tries, fn):
    """True = gram saaf poora. Chrome mara ho to error upar jaata hai (run_section restart karega)."""
    for attempt in range(1, max_tries + 1):
        SENT_HASHES.clear()
        t0 = time.time()
        try:
            ok = fn()
            timer.record(kp, time.time() - t0)
            SENDQ.join()          # upload poore hone ke baad hi "gram poora" kahenge
            return ok is not False
        except Exception as e:
            note_err(e)
            timer.record(kp, time.time() - t0)
            print(f"   [{tag} ERROR try {attempt}/{max_tries}] {kp}: {where(e)} {str(e)[:100]}")
            if is_dead(e):
                raise
            if attempt == max_tries:
                tg_msg(f"[{tag}] {kp} error ({max_tries} try fail): {where(e)}")
                return False
            time.sleep(3)
    return False

def walk(tag, cfg, fd, ft, fg, do_gram, path, done):
    """Jila -> Tehsil -> Gram. Har level poora hone par terminal + Telegram message + time.
    Jis gram me dikkat aaye use chhod kar aage badhta hai; sabse last me wahi bache gram ek final try."""
    cd, ct, cg = cfg
    run_t0 = time.time()
    vtimes = []                 # poore hue gram ka time (sec)
    deferred = []               # fail gram: (dist, teh, gram)
    pending_t = {}              # adhoori tehsil: (dist, teh) -> (t_start, gram_count, [fail gram])
    dist_tehsils = {}           # dist -> tehsil list
    dist_stats = {}             # dist -> (t_start, gram_total)
    incomplete_d = []           # adhoore jile

    def mark(key):
        save_done(path, key, "OK")
        done.add(key)

    def time_block(sec):
        vtimes.append(sec)
        avg = sum(vtimes) / len(vtimes)
        return (f"समय (इस गाँव का): {fmt_duration(sec)}\n"
                f"औसत/गाँव: {fmt_duration(avg)} | अधिकतम: {fmt_duration(max(vtimes))}\n"
                f"अब तक कुल चला: {fmt_duration(time.time() - run_t0)} | गाँव पूरे: {len(vtimes)}")

    def gram_done_msg(g, teh, dist, gi, total, t_g, nxt, late=False):
        head = "✅ [%s] गाँव पूरा%s: %s (%s, %s)" % (tag, " (आख़िरी प्रयास में)" if late else "", g, teh, dist)
        if gi and total:
            head += f" — {gi}/{total}"
        announce(head + "\n" + time_block(time.time() - t_g) + "\n"
                 + (f"➡️ अब अगले गाँव पर: {nxt}" if nxt else "➡️ यह तहसील का आख़िरी गाँव था"))

    from common.shard import prio
    districts = listing(fd, "districts")
    if cd:
        districts = prio(districts, [cd])
    # Option A: districts list khali aayi (site load fail, 3/3 try) -- ye
    # "sab poora hua" nahi hai. False return karo taaki jobdone.mark() na ho
    # aur agle run me dobara try ho.
    if not districts:
        announce(f"❌ [{tag}] जिला सूची नहीं मिली (site load fail, 3/3 try) -- yah run fail maana jayega, dobara try hoga.")
        return False
    announce(f"🚀 [{tag}] शुरू: {len(districts)} जिला")
    for di, dist in enumerate(districts, 1):
        CUR_DISTRICT_INDEX[0] = di - 1
        if f"{dist}|DISTDONE" in done:
            continue
        t_d, dist_ok, dist_grams = time.time(), True, 0
        tehsils = listing(ft, dist, dist)
        if ct and dist == cd:
            tehsils = prio(tehsils, [ct])
        dist_tehsils[dist] = tehsils
        print(f"[{tag}] {dist}: {len(tehsils)} तहसील")
        if not tehsils:
            dist_ok = False
        for ti, teh in enumerate(tehsils, 1):
            tkey = f"{dist}/{teh}|TEHSILDONE"
            if tkey in done:
                continue
            t_t = time.time()
            grams = listing(fg, f"{dist}/{teh}", dist, teh)
            if cg and dist == cd and teh == ct:
                grams = prio(grams, [cg])
            print(f"[{tag}] {dist}/{teh}: {len(grams)} गाँव")
            if not grams:
                dist_ok = False
                announce(f"⚠️ [{tag}] तहसील अधूरी: {teh} ({dist}) — गाँव की सूची नहीं मिली, दोबारा चलाएँ")
                continue
            failed = []
            for gi, g in enumerate(grams, 1):
                gkey = f"{dist}/{teh}/{g}|GRAMDONE"
                if gkey in done:
                    continue
                t_g = time.time()
                print(f"[{tag}] गाँव {gi}/{len(grams)}: {dist}/{teh}/{g}")
                if do_gram(dist, teh, g):
                    mark(gkey)
                    gram_done_msg(g, teh, dist, gi, len(grams), t_g, grams[gi] if gi < len(grams) else None)
                else:
                    failed.append(g)
                    deferred.append((dist, teh, g))
                    print(f"[{tag}] ⚠️ {g} में दिक्कत ({fmt_duration(time.time() - t_g)}) — छोड़ा, आख़िर में फिर होगा")
                if MODE == "test":
                    return
            dist_grams += len(grams)
            if failed:
                dist_ok = False
                pending_t[(dist, teh)] = (t_t, len(grams), failed)
                announce(f"⚠️ [{tag}] तहसील अभी अधूरी: {teh} ({dist}) — {ti}/{len(tehsils)}\n"
                         f"{len(failed)} गाँव छोड़े गए (दिक्कत): {', '.join(failed[:20])}\n"
                         f"तहसील का समय अब तक: {fmt_duration(time.time() - t_t)}\n"
                         f"➡️ ये गाँव सबसे आख़िर में दोबारा होंगे। अभी आगे बढ़ रहे हैं।")
            else:
                mark(tkey)
                nt = tehsils[ti] if ti < len(tehsils) else None
                announce(f"🏛️ [{tag}] तहसील पूरी: {teh} ({dist}) — {ti}/{len(tehsils)}\n"
                         f"गाँव: {len(grams)} | समय: {fmt_duration(time.time() - t_t)}\n"
                         + (f"➡️ अब अगली तहसील: {nt}" if nt else "➡️ यह जिले की आख़िरी तहसील थी"))
        dist_stats[dist] = (t_d, dist_grams)
        if dist_ok:
            mark(f"{dist}|DISTDONE")
            nd = districts[di] if di < len(districts) else None
            announce(f"🏙️ [{tag}] जिला पूरा: {dist} — {di}/{len(districts)}\n"
                     f"तहसील: {len(tehsils)} | गाँव: {dist_grams} | समय: {fmt_duration(time.time() - t_d)}\n"
                     f"अब तक कुल चला: {fmt_duration(time.time() - run_t0)}\n"
                     + (f"➡️ अब अगला जिला: {nd}" if nd else "➡️ यह आख़िरी जिला था"))
        else:
            incomplete_d.append(dist)
            announce(f"⚠️ [{tag}] जिला अभी अधूरा: {dist} — कुछ गाँव/तहसील बाक़ी हैं, आख़िरी प्रयास में फिर होंगे")

    # ---------- FINAL LAST PASS: जो गाँव छूट गए थे ----------
    still = []
    if deferred:
        announce(f"🔁 [{tag}] आख़िरी प्रयास: {len(deferred)} गाँव जिनमें पहले दिक्कत आई थी")
        for k, (dist, teh, g) in enumerate(deferred, 1):
            try:
                CUR_DISTRICT_INDEX[0] = districts.index(dist)
            except ValueError:
                pass
            t_g = time.time()
            print(f"[{tag}] [LAST {k}/{len(deferred)}] {dist}/{teh}/{g}")
            if do_gram(dist, teh, g):
                mark(f"{dist}/{teh}/{g}|GRAMDONE")
                gram_done_msg(g, teh, dist, k, len(deferred), t_g, None, late=True)
            else:
                still.append((dist, teh, g))
        # अब जो तहसील पूरी हो गई उन्हें बंद करो
        for (dist, teh), (t_t, n, fl) in pending_t.items():
            if not any(s[0] == dist and s[1] == teh for s in still):
                mark(f"{dist}/{teh}|TEHSILDONE")
                announce(f"🏛️ [{tag}] तहसील पूरी (आख़िरी प्रयास के बाद): {teh} ({dist})\n"
                         f"गाँव: {n} | समय: {fmt_duration(time.time() - t_t)}")
        for dist in incomplete_d:
            if all(f"{dist}/{t}|TEHSILDONE" in done for t in dist_tehsils.get(dist, [])) and dist_tehsils.get(dist):
                mark(f"{dist}|DISTDONE")
                t_d, gn = dist_stats.get(dist, (run_t0, 0))
                announce(f"🏙️ [{tag}] जिला पूरा (आख़िरी प्रयास के बाद): {dist}\n"
                         f"गाँव: {gn} | समय: {fmt_duration(time.time() - t_d)}")

    avg = (sum(vtimes) / len(vtimes)) if vtimes else 0
    summ = (f"गाँव पूरे: {len(vtimes)} | औसत/गाँव: {fmt_duration(avg)}\n"
            f"कुल समय: {fmt_duration(time.time() - run_t0)}")
    if still:
        names = ", ".join(f"{t}/{g}" for _, t, g in still[:30])
        announce(f"🏁 [{tag}] खत्म, पर {len(still)} गाँव में अभी भी दिक्कत: {names}\n"
                 f"{summ}\nदोबारा चलाने पर सिर्फ़ यही गाँव फिर होंगे।")
        return False
    # Option B: safety net -- agar kisi aur wajah se bhi ek bhi gaanv process
    # nahi hua (vtimes khaali), to bhi "poora" mat maano.
    if not vtimes and not dist_tehsils:
        announce(f"⚠️ [{tag}] kuch bhi process nahi hua -- 'poora' nahi maana jayega.")
        return False
    announce(f"🎉 [{tag}] सब पूरा हो गया।\n{summ}")
    return True


# ---------------- SECTION A ----------------
JS_SUGG = ("return Array.from(document.querySelectorAll('ul.ui-autocomplete li'))"
           ".filter(function(e){return e.offsetParent!==null;})"
           ".map(function(e){return e.textContent.trim();}).filter(Boolean);")
JS_PICK = ("var w=arguments[0];var l=document.querySelectorAll('ul.ui-autocomplete li');"
           "for(var i=0;i<l.length;i++){if(l[i].offsetParent!==null&&l[i].textContent.trim()===w){"
           "var t=l[i].querySelector('a,div')||l[i];t.click();return true;}}return false;")

def get_khasra_box(d):
    from selenium.webdriver.common.by import By
    for _ in range(5):
        try:
            inputs = [e for e in d.find_elements(By.XPATH, "//input[@type='text']") if e.is_displayed()]
            if inputs:
                return inputs[-1]
        except StaleElementReferenceException:
            pass
        time.sleep(1)
    raise RuntimeError("khasra box nahi mila")

def autocomplete_list(d, timeout=6):
    end = time.time() + timeout
    while time.time() < end:
        items = d.execute_script(JS_SUGG)
        if items:
            time.sleep(0.6)
            return list(dict.fromkeys(d.execute_script(JS_SUGG)))
        time.sleep(0.3)
    return []

def only_sub_numbers(items, base):
    return list(dict.fromkeys([s for s in items if s == base or s.startswith(base + "/")]))

def setup_a_fast(d, timeout_s=12):
    """setup_a jaisa hi, lekin probe_base_registered ke liye -- sirf 1 koshish,
    chhota timeout (12 sec, 60 nahi), retry-sleep nahi. Maksad: agar site slow/
    down ho to turant pata chal jaaye (fail-fast), har probe 60-180 sec na le --
    warna smart-scan ek gram mein hi aadha ghanta tak fasa reh sakta hai."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait as _W
    d.get(URL_A)
    _W(d, timeout_s).until(EC.presence_of_element_located((By.ID, "ddlDist")))
    return True

def probe_base_registered(d, wait, base):
    """Halka check: ye base khasra number system me registered hai ya nahi.
    setup_a (60 sec x 3 try) ki jagah setup_a_fast (12 sec x 1 try) use karte
    hain -- ye sirf ek quick existence-check hai, poora reliable fetch nahi,
    isliye fail-fast theek hai (galat "nahi mila" lagne par bhi seq/sample
    logic aage khud sambhal leta hai)."""
    try:
        setup_a_fast(d)
        box = get_khasra_box(d)
        box.clear()
        box.send_keys(base)
        subs = only_sub_numbers(autocomplete_list(d), base)
        return bool(subs)
    except Exception as e:
        if is_dead(e):
            raise
        return False


def smart_scan_bases(d, wait, bases, extra_seq=5, sample_size=10):
    """Sequential scan karte hain jab tak registered base milte rahein.
    extra_seq lagatar miss hone par sample_size random bases test karo --
    wahan bhi sab miss to is gram mein baaki sab skip (agle gram/tehsil/
    jila par shift hoga). Beech mein kahin mila to phir se sequential scan.
    Return: (confirmed_bases, skipped_count)."""
    import random
    n = len(bases)
    confirmed = []
    i = 0
    miss_streak = 0
    skipped_count = 0
    checked = set()
    while i < n:
        base = bases[i]
        checked.add(base)
        if probe_base_registered(d, wait, base):
            confirmed.append(base)
            miss_streak = 0
            i += 1
            continue
        miss_streak += 1
        i += 1
        if miss_streak < extra_seq:
            continue
        pool = [b for b in bases[i:] if b not in checked]
        if not pool:
            break
        sample = random.sample(pool, min(sample_size, len(pool)))
        hit = False
        for b in sample:
            checked.add(b)
            if probe_base_registered(d, wait, b):
                confirmed.append(b)
                hit = True
        if not hit:
            skipped_count += n - len(checked)
            break
        miss_streak = 0
    return confirmed, skipped_count

def type_and_pick(d, base, sub):
    from selenium.webdriver.common.keys import Keys
    for _ in range(3):
        try:
            box = get_khasra_box(d)
            box.clear()
            box.send_keys(base)
            autocomplete_list(d)
            if d.execute_script(JS_PICK, sub):
                time.sleep(0.8)
                if get_khasra_box(d).get_attribute("value").strip() == sub:
                    return True
            items = autocomplete_list(d, 4)
            if sub in items:
                box = get_khasra_box(d)
                for _ in range(items.index(sub) + 1):
                    box.send_keys(Keys.ARROW_DOWN)
                box.send_keys(Keys.ENTER)
                time.sleep(1)
                if get_khasra_box(d).get_attribute("value").strip() == sub:
                    return True
        except StaleElementReferenceException:
            time.sleep(1)
        except Exception as e:
            print("      [pick]", where(e))
            if is_dead(e):
                raise
            time.sleep(1)
    return False

def setup_a(d, wait):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait as _W
    for _try in range(3):
        try:
            d.get(URL_A)
            _W(d, 60).until(EC.presence_of_element_located((By.ID, "ddlDist")))
            break
        except Exception as e:
            print("      [setup_a] page nahi khula, retry", _try + 1, type(e).__name__)
            if _try == 2 or is_dead(e):
                raise
            time.sleep(5)
    time.sleep(1)
    for el_id, want, label in [("ddlDist", CUR_A["d"], "District"), ("ddlTehsil", CUR_A["t"], "Tehsil"),
                               ("ddlGram", CUR_A["g"], "Gram")]:
        ch, opts = select_dd(d, lambda i=el_id: d.find_element(By.ID, i), want)
        if not ch:
            tg_msg(f"[A] {label} '{want}' nahi mila. Options: {opts}")
            return False
    return True

def open_khasra(d, wait, base, sub):
    if not setup_a(d, wait):
        return False
    if not type_and_pick(d, base, sub):
        return False
    time.sleep(0.5)
    click_xpath(d, VIEW_XP)
    wait.until(lambda x: "सामान्य जानकारी" in x.page_source)
    time.sleep(1.5)
    return True

def find_links(d, key):
    from selenium.webdriver.common.by import By
    if key.startswith("href:"):
        spec, _, n = key[5:].partition("#")
        xp = f"//a[contains(@href,\"{spec}\")]"
        allx = d.find_elements(By.XPATH, xp)
        ls = [l for l in allx if l.is_displayed()] or allx
        return ls[int(n):int(n) + 1] if n else ls
    xp = f"//tr[td[contains(normalize-space(.),'{key}')] and not(.//tr)]//a"
    return [l for l in d.find_elements(By.XPATH, xp) if l.is_displayed()]

def panjiyan_extra(d, before, tabs):
    from selenium.webdriver.common.by import By
    time.sleep(1.5)
    radios = [r for r in d.find_elements(By.XPATH, "//input[@type='radio']") if r.is_displayed()]
    if len(radios) < 2:
        dump_debug(d, "panjiyan_noradio")
        return None, None
    js_click(d, radios[1])
    time.sleep(1)
    xp = ("//*[self::input[@type='submit' or @type='button'] or self::button or self::a]"
          "[contains(@value,'देखें') or contains(normalize-space(.),'देखें') "
          "or contains(@value,'खोज') or contains(normalize-space(.),'खोज')]")
    if not click_xpath(d, xp, tries=2):
        dump_debug(d, "panjiyan_nobutton")
    return wait_outcome(d, before, tabs, 15)

def _fetch_item_inner(d, key, name, sub, main):
    links = []
    for _ in range(8):
        dismiss_alert(d)
        try:
            links = find_links(d, key)
        except Exception:
            links = []
        if links:
            break
        time.sleep(1)
    if not links:
        print(f"      [{name}] link nahi -> skip")
        return "SKIP"
    if name == "Udaan Khasra":
        tg_msg(f"ℹ️ Khasra {sub}: Udaan Khasra ka link mila (❌ nahi). Download dhundhne ki koshish.")
    before, tabs = cur_files(), list(d.window_handles)
    js_click(d, links[0])
    extra = (lambda: panjiyan_extra(d, before, tabs)) if name == "Panjiyan" else None
    st = after_click(d, before, tabs, name, f"khasra_{safe(sub)}_{safe(name)}",
                     f"Khasra {sub} - {name}", main, extra)
    print(f"      [{name}] {st}")
    if st == "NORECORD":
        tg_msg(f"❌ Khasra {sub} - {name}: record nahi mila" + (f" ({LAST_ALERT})" if LAST_ALERT else ""))
    elif st == "FAIL":
        tg_msg(f"⚠️ Khasra {sub} - {name}: download FAIL")
    return st

TIMES = {}

def fetch_item(d, key, name, sub, main):
    t0 = time.time()
    try:
        return _fetch_item_inner(d, key, name, sub, main)
    finally:
        sec = time.time() - t0
        TIMES.setdefault(name, []).append(sec)
        print(f"      [{name}] time: {sec:.1f} sec")

def time_summary():
    if not TIMES:
        return ""
    lines = ["Time report (har item):"]
    tot = 0.0
    for name, v in TIMES.items():
        tot += sum(v)
        lines.append(f"{name}: {sum(v)/len(v):.1f} sec (kul {sum(v):.0f} sec, {len(v)} baar)")
    lines.append(f"Sab item ka jod: {fmt_duration(tot)}")
    return "\n".join(lines)

def link_info(e):
    try:
        return (e.text.strip()[:30], (e.get_attribute("href") or "")[:70],
                (e.get_attribute("onclick") or "")[:70])
    except Exception:
        return ("?", "", "")

def first_khasra_base():
    for f in [KHASRA_LIST_FILE] + glob.glob(os.path.join(KHASRA_DIR, "*.txt")):
        if os.path.exists(f):
            for l in open(f, encoding="utf-8"):
                if l.strip():
                    return l.strip()
    return None

def probe_a(d):
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.common.by import By
    open(PROBE_FILE, "w").close()
    wait = WebDriverWait(d, 25)
    base = first_khasra_base()
    if not base:
        plog("koi khasra list nahi mili")
        return
    plog("== A PROBE, base:", base, "| gram:", CUR_A)
    if not setup_a(d, wait):
        plog("dropdown fail")
        return
    box = get_khasra_box(d)
    box.clear()
    box.send_keys(base)
    raw = autocomplete_list(d)
    subs = only_sub_numbers(raw, base)
    plog("raw suggestions:", len(raw), "| filtered:", subs)
    if not subs:
        dump_debug(d, "A_nosubs")
        return
    plog("open_khasra:", open_khasra(d, wait, base, subs[0]), "sub:", subs[0])
    plog("IDs:", re.findall(r"20\d{10,18}", body_text(d)))
    for key, name in A_ITEMS:
        ls = find_links(d, key)
        plog(f"[{name}] links={len(ls)}", [link_info(l) for l in ls[:2]])
    plog("-- sab anchors --")
    for a in d.find_elements(By.TAG_NAME, "a")[:80]:
        t = link_info(a)
        if t[0] or t[1]:
            plog(t)
    dump_debug(d, "A_result")
    plog("probe khatam. File:", PROBE_FILE)


# ---- Section A: jila / tehsil / gram ki soochiyan ----
def a_opts(d, el_id):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import Select
    for _ in range(10):
        try:
            out = [o.text.strip() for o in Select(d.find_element(By.ID, el_id)).options
                   if o.get_attribute("value") not in ("", "0", "-1")
                   and o.text.strip() and not o.text.strip().startswith("-")]
            if out:
                return out
        except StaleElementReferenceException:
            pass
        time.sleep(1)
    return []

def a_open(d):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait as _W
    d.get(URL_A)
    _W(d, 60).until(EC.presence_of_element_located((By.ID, "ddlDist")))
    time.sleep(1)

def a_districts(d):
    a_open(d)
    return a_opts(d, "ddlDist")

def a_tehsils(d, dist):
    from selenium.webdriver.common.by import By
    a_open(d)
    ch, _ = select_dd(d, lambda: d.find_element(By.ID, "ddlDist"), dist)
    return a_opts(d, "ddlTehsil") if ch else []

def a_grams(d, dist, teh):
    from selenium.webdriver.common.by import By
    a_open(d)
    ch, _ = select_dd(d, lambda: d.find_element(By.ID, "ddlDist"), dist)
    if not ch:
        return []
    ch, _ = select_dd(d, lambda: d.find_element(By.ID, "ddlTehsil"), teh)
    return a_opts(d, "ddlGram") if ch else []

def a_list_path(dist, teh, gram):
    p = os.path.join(KHASRA_DIR, f"{safe(dist)}_{safe(teh)}_{safe(gram)}.txt")
    return p if os.path.exists(p) else KHASRA_LIST_FILE


def a_process_gram(d, wait, dist, teh, gram, done):
    """Ek gram ki poori khasra list. True = sab theek."""
    CUR_A.update(d=dist, t=teh, g=gram)
    TIMES.clear()
    kp = f"{dist}/{teh}/{gram}"
    lf = a_list_path(dist, teh, gram)
    if not os.path.exists(lf):
        tg_msg(f"[A] {kp}: khasra list nahi mili, skip")
        return True
    bases = list(dict.fromkeys(l.strip() for l in open(lf, encoding="utf-8") if l.strip()))

    _shard = int(os.environ.get("BHUIYAN_SHARD", "0") or 0)
    _shards = int(os.environ.get("BHUIYAN_SHARDS", "6") or 6)
    if _shard:
        from common.shard import filter_bases
        bases = filter_bases(bases, _shard, _shards)

    if MODE == "test":
        bases = bases[:1]
    else:
        SCAN_EXTRA_SEQ = int(os.environ.get("BHUIYAN_SCAN_EXTRA_SEQ", "5"))
        SCAN_SAMPLE_SIZE = int(os.environ.get("BHUIYAN_SCAN_SAMPLE_SIZE", "10"))
        if len(bases) > SCAN_SAMPLE_SIZE:
            print(f"[A] [SMART SCAN] {kp}: {len(bases)} base -- pehle registered base "
                  f"dhoondh rahe hain (seq +{SCAN_EXTRA_SEQ} -> sample {SCAN_SAMPLE_SIZE})...")
            confirmed, skipped = smart_scan_bases(
                d, wait, bases, extra_seq=SCAN_EXTRA_SEQ, sample_size=SCAN_SAMPLE_SIZE)
            print(f"[A] [SMART SCAN] {len(confirmed)}/{len(bases)} base registered mile "
                  f"({skipped} skip kiye -- lagatar {SCAN_EXTRA_SEQ}+sample {SCAN_SAMPLE_SIZE} sab khaali)")
            bases = confirmed

    print(f"[A] {kp}: base {len(bases)}")
    timer = Timer()

    def mk(key, status):
        save_done(PROGRESS_A, key, status)
        if not status.startswith("PARTIAL"):
            done.add(key)

    def process_one_base(base):
        if f"{kp}|{base}|ALL" in done:
            return True
        try:
            if not setup_a(d, wait):
                return False
            box = get_khasra_box(d)
            box.clear()
            box.send_keys(base)
            subs = only_sub_numbers(autocomplete_list(d), base) or [base]
        except Exception as e:
            note_err(e)
            print(f"   [A ERROR] {base} suggestions: {where(e)}")
            if is_dead(e):
                raise
            tg_msg(f"[A] {kp} base {base} suggestions error: {where(e)}")
            return False
        if MODE == "test":
            subs = subs[:1]
        print(f"[A] base {base} -> {subs}")

        all_ok = True
        for sub in subs:
            sub_key = f"{kp}|{base}|{sub}"
            if sub_key in done:
                continue
            print(f"      -> {sub}")
            SENT_HASHES.clear()
            t_sub = time.time()
            try:
                if not open_khasra(d, wait, base, sub):
                    print(f"      [A] {sub} khul nahi paya, skip")
                    tg_msg(f"[A] {kp}: {sub} khul nahi paya")
                    all_ok = False
                    continue
                main = d.current_window_handle
                ids = list(dict.fromkeys(re.findall(r"20\d{10,18}", body_text(d))))
                tg_msg(f"Khasra {sub} ({gram})\nReport IDs: {', '.join(ids) if ids else 'nahi mile'}")
                try:
                    shot_fallback(d, f"khasra_{safe(sub)}_mainpage", f"Khasra {sub} - poora page (screenshot)")
                except Exception as e:
                    print("      [mainpage shot]", where(e))
                failed = []
                for key, name in A_ITEMS:
                    try:
                        dismiss_alert(d)
                        if "सामान्य जानकारी" not in d.page_source:
                            if not open_khasra(d, wait, base, sub):
                                failed.append("reopen")
                                break
                            main = d.current_window_handle
                        st0 = fetch_item(d, key, name, sub, main)
                        if st0 == "SKIP" and name != "Udaan Khasra":
                            dump_debug(d, "nolink_" + safe(name))
                            plog("nolink", name, d.current_url, len(d.window_handles))
                            if open_khasra(d, wait, base, sub):
                                main = d.current_window_handle
                                st0 = fetch_item(d, key, name, sub, main)
                        if st0 == "FAIL":
                            failed.append(name)
                    except Exception as e:
                        note_err(e)
                        print(f"      [{name}] error: {where(e)}")
                        failed.append(name)
                        tg_msg(f"⚠️ Khasra {sub} - {name}: {where(e)}")
                        if is_dead(e):
                            raise
                        try:
                            for h in d.window_handles:
                                if h != main:
                                    d.switch_to.window(h)
                                    d.close()
                            d.switch_to.window(main)
                        except Exception:
                            pass
                    time.sleep(1)
                mk(sub_key, ("PARTIAL:" + ",".join(failed)) if failed else "OK")
                print(f"      [TIME] khasra {sub}: {fmt_duration(time.time() - t_sub)}")
                if failed:
                    all_ok = False
            except Exception as e:
                note_err(e)
                print(f"   [A ERROR] {sub}: {where(e)}")
                if is_dead(e):
                    raise
                tg_msg(f"[A] khasra {sub} error: {where(e)}")
                all_ok = False
        if all_ok:
            mk(f"{kp}|{base}|ALL", "ALL_DONE")
        return all_ok

    def process_with_retry(base, max_tries):
        for attempt in range(1, max_tries + 1):
            t0 = time.time()
            ok = process_one_base(base)
            timer.record(base, time.time() - t0)
            if ok:
                return True
            if attempt < max_tries:
                print(f"[A] [RETRY] {base}: try {attempt}/{max_tries} adhoora, dobara...")
                time.sleep(3)
        return False

    # base-level: fail base ko chhodo, poori list ke baad ek last pass
    last_pass = []
    for bi, base in enumerate(bases, 1):
        print(f"[A] [{bi}/{len(bases)}] {base}")
        if not process_with_retry(base, 5):
            last_pass.append(base)
            print(f"[A] ⚠️ base {base} adhoora, chhod diya -- last me dobara")
        if bi % 10 == 0 or bi == len(bases):
            print(f"   [TIME] {timer.summary(len(bases))}")

    still_failed = []
    if last_pass:
        print(f"\n[A LAST PASS] {kp}: {len(last_pass)} base ka final attempt...")
        still_failed = [b for b in last_pass if not process_with_retry(b, 1)]
        if still_failed:
            tg_msg(f"[A] {kp}: in base me baar-baar dikkat (skip): " + ", ".join(still_failed[:50]))
    print(f"[A] [TIME] {kp}: {timer.summary(len(bases))}")
    ts = time_summary()
    if ts:
        print(ts)
    return not still_failed


def section_a(d):
    from selenium.webdriver.support.ui import WebDriverWait
    if not os.path.exists(KHASRA_LIST_FILE) and not glob.glob(os.path.join(KHASRA_DIR, "*.txt")):
        print("[A] koi khasra list nahi mili, SECTION A skip.")
        return
    if MODE == "probe":
        CUR_A.update(d=A_DISTRICT or "बिलासपुर", t=A_TEHSIL or "सकरी", g=A_GRAM or "भकुर्रा नव")
        return probe_a(d)
    wait = WebDriverWait(d, 25)
    done = load_done(PROGRESS_A)
    timer = Timer()

    def do_gram(dist, teh, g):
        return with_retries("A", f"{dist}/{teh}/{g}", timer, 1,
                            lambda: a_process_gram(d, wait, dist, teh, g, done))

    ok = walk("A", (A_DISTRICT, A_TEHSIL, A_GRAM),
              lambda: a_districts(d), lambda dist: a_tehsils(d, dist),
              lambda dist, teh: a_grams(d, dist, teh),
              do_gram, PROGRESS_A, done)
    SENDQ.join()
    print(timer.summary())
    return ok


# ---------------- SECTION B ----------------
# Sab kuch JS se (ek call mein) -> stale element ka sawaal hi nahi
JS_ROWS_DEF = r"""
function isLink(e){return ((e.textContent||'').indexOf('देखे')>=0)||((e.value||'').indexOf('देखे')>=0);}
var rows=Array.from(document.querySelectorAll('tr')).filter(function(tr){
  if(tr.querySelector('tr')) return false;
  return Array.from(tr.querySelectorAll('a,input')).some(isLink);});
function linksOf(tr){return Array.from(tr.querySelectorAll('a,input')).filter(isLink);}
"""
JS_ROWS = JS_ROWS_DEF + r"""
return rows.map(function(tr,i){
  var c=tr.children, txt=tr.textContent.replace(/\s+/g,' '), m=txt.match(/[A-Z]{2}\d{12,}/);
  var heads=linksOf(tr).map(function(l){
    try{var td=l.closest('td');return l.closest('table').rows[0].cells[td.cellIndex].textContent.trim();}
    catch(e){return '';}});
  return {i:i, khasra:(c.length>1?c[1].textContent.trim():''), reg:(m?m[0]:''), heads:heads};
});"""
JS_CLICK = JS_ROWS_DEF + ("var tr=rows[arguments[0]]; if(!tr) return false; var l=linksOf(tr)[arguments[1]]; "
                          "if(!l) return false; l.scrollIntoView({block:'center'}); l.click(); return true;")
JS_COUNT = JS_ROWS_DEF + "return rows.length;"
JS_MARK  = JS_ROWS_DEF + "if(rows.length) rows[0].setAttribute('data-old','1'); return rows.length;"
JS_FRESH = JS_ROWS_DEF + "return rows.length ? (rows[0].getAttribute('data-old') ? 1 : 2) : 0;"
JS_SELIDX = ("var s=document.querySelectorAll('select');for(var i=0;i<s.length;i++)"
             "{if(s[i].textContent.indexOf(arguments[0])>=0)return i;}return null;")
JS_OPTS = ("var s=document.querySelectorAll('select')[arguments[0]]; if(!s) return [];"
           "return Array.from(s.options).filter(function(o){var v=o.value,t=o.text.trim();"
           "return t&&t.indexOf('-')!==0&&v!==''&&v!=='0'&&v!=='-1';}).map(function(o){return o.text.trim();});")
JS_SEARCH = r"""
var ys=null,sel=document.querySelectorAll('select');
for(var i=0;i<sel.length;i++){if(arguments[0]&&sel[i].textContent.indexOf(arguments[0])>=0){ys=sel[i];break;}}
var cands=Array.from(document.querySelectorAll('input[type=image],input[type=submit],input[type=button],button,a,i,span,img'));
function sig(e){var c=(e.className&&e.className.baseVal!==undefined)?e.className.baseVal:e.className;
 return (c+' '+(e.id||'')+' '+(e.getAttribute('src')||'')+' '+(e.getAttribute('title')||'')+' '+(e.getAttribute('alt')||'')+' '+(e.getAttribute('value')||'')+' '+(e.name||'')).toLowerCase();}
function after(e){return !ys||(ys.compareDocumentPosition(e)&4);}
var hit=cands.filter(function(e){return e.offsetParent!==null&&after(e)&&/search|khoj|find/.test(sig(e));});
if(!hit.length){hit=cands.filter(function(e){return e.offsetParent!==null&&after(e)&&(e.tagName=='INPUT'||e.tagName=='BUTTON')&&(e.textContent||'').indexOf('देखे')<0;});}
if(!hit.length) return false;
var t=hit[0].closest('a,button,input')||hit[0]; t.click(); return sig(t);
"""

def b_select_index(d, tries=6):
    for _ in range(tries):
        try:
            idx = d.execute_script(JS_SELIDX, B_ANCHOR)
            if idx is not None:
                return idx
        except Exception as e:
            if is_dead(e):
                raise
        time.sleep(1)
    return None

def select_options_at(d, idx):
    for _ in range(10):
        try:
            opts = d.execute_script(JS_OPTS, idx)
            if opts:
                return opts
        except Exception as e:
            if is_dead(e):
                raise
        time.sleep(1)
    return []

def year_select(d, label):
    from selenium.webdriver.common.by import By
    idx = d.execute_script(JS_SELIDX, label)
    if idx is None:
        raise IndexError("year select nahi")
    return d.find_elements(By.XPATH, "//select")[idx]

def click_search(d, year_label):
    try:
        r = d.execute_script(JS_SEARCH, year_label)
        if r:
            return True
    except Exception as e:
        if is_dead(e):
            raise
    try:
        return click_xpath(d, "//button[contains(@class,'search') or .//i[contains(@class,'fa-search')]]", tries=1)
    except Exception as e:
        if is_dead(e):
            raise
        return False

def wait_rows(d, timeout=40, fresh=False):
    """Result rows ka intezaar. fresh=True: purani table ke jagah nayi aane tak."""
    global LAST_ALERT
    end = time.time() + timeout
    zero_since = None
    while time.time() < end:
        try:
            a = d.switch_to.alert
            LAST_ALERT = a.text
            a.accept()
            return 0
        except Exception:
            pass
        try:
            st = d.execute_script(JS_FRESH if fresh else JS_COUNT)
        except Exception as e:
            if is_dead(e):
                raise
            st = 0
        ready = (st == 2) if fresh else (st > 0)
        if ready:
            time.sleep(0.5)
            return d.execute_script(JS_COUNT)
        if st == 0:
            zero_since = zero_since or time.time()
            if time.time() - zero_since > 12 or has_no_record(body_text(d)):
                return 0
        else:
            zero_since = None
        time.sleep(0.4)
    return d.execute_script(JS_COUNT) if fresh else 0

def setup_search(d, wait, district, tehsil, gram_wants, year_label):
    """Fresh page, 3 dropdown, saal, search. Return (rows, year_ok)."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    d.get(URL_B)
    wait.until(EC.presence_of_element_located((By.XPATH, "//select")))
    time.sleep(1)
    di = b_select_index(d)
    if di is None:
        dump_debug(d, "B_nodistrict")
        raise RuntimeError("district dropdown nahi mila")
    for off, val in enumerate([district, tehsil, gram_wants]):
        ch, _ = select_dd(d, lambda o=off: d.find_elements(By.XPATH, "//select")[di + o], val)
        if not ch:
            raise RuntimeError(f"{val} dropdown mein nahi mila")
    year_ok = True
    if year_label:
        ch, _ = select_dd(d, lambda: year_select(d, year_label), year_label, tries=6)
        year_ok = bool(ch)
    if not click_search(d, year_label):
        dump_debug(d, "B_nosearch")
    return wait_rows(d), year_ok

def switch_year(d, year_label):
    """Page dobara kholne ke bina doosra saal chuno + search."""
    d.execute_script(JS_MARK)
    ch, _ = select_dd(d, lambda: year_select(d, year_label), year_label, tries=6)
    if not ch:
        return None
    if not click_search(d, year_label):
        dump_debug(d, "B_nosearch2")
    return wait_rows(d, fresh=True)

def head_label(h, j):
    if "नोटिस" in h:
        return "Notice"
    if "इश्त" in h:
        return "Ishtehar"
    return {0: "Notice", 1: "Ishtehar"}.get(j, f"Link{j+1}")

def process_gram(d, wait, district, tehsil, gram_wants, gram, done):
    """Ek gram ke dono saal. True = sab theek (fail 0)."""
    kp = f"{district}/{tehsil}/{gram}"   # alag-alag jilon ke same naam wale gram na takrayein
    plan = ["चालू वर्ष", "पूर्व वर्ष"]
    n, ok = setup_search(d, wait, district, tehsil, gram_wants, plan[0])
    if not ok:
        print("      [B] saal wala dropdown nahi mila, bina saal ke chala rahe hain")
        dump_debug(d, "B_noyear")
        plan = [None]
        n, _ = setup_search(d, wait, district, tehsil, gram_wants, None)
    main = d.window_handles[0]
    stats = {"sent": 0, "dup": 0, "norec": 0, "fail": 0}

    for yi, yl in enumerate(plan):
        if yi > 0:
            n = switch_year(d, yl)
            if n is None:
                n, _ = setup_search(d, wait, district, tehsil, gram_wants, yl)
        yname = yl or "sab"
        info = d.execute_script(JS_ROWS) if n else []
        print(f"      [{yname}] {gram}: {len(info)} row")
        if not info:
            continue

        # ek registration (case) ke saare rows ka PDF same hota hai -> ek hi baar download
        first, khasras = {}, {}
        for row in info:
            reg = row["reg"] or f"{yname}-row{row['i']}"
            khasras.setdefault(reg, []).append(row["khasra"])
            first.setdefault(reg, row)
        todo = []
        for reg, row in first.items():
            for j, h in enumerate(row["heads"]):
                label = head_label(h, j)
                key = f"{kp}|{reg}|{label}"
                if key in done:
                    stats["dup"] += 1
                    continue
                todo.append((row["i"], j, label, key, reg))
        if MODE == "test":
            todo = todo[:3]
        print(f"      [{yname}] {len(first)} alag case, {len(todo)} PDF baaki")

        for r, j, label, key, reg in todo:
            t_pdf = time.time()
            try:
                before, tabs = cur_files(), list(d.window_handles)
                if not d.execute_script(JS_CLICK, r, j):
                    n2, _ = setup_search(d, wait, district, tehsil, gram_wants, yl)
                    if not d.execute_script(JS_CLICK, r, j):
                        stats["fail"] += 1
                        continue
                ks = ", ".join(dict.fromkeys(khasras[reg]))
                cap = f"{gram} | {yname} | Khasra {ks} | {label}\nReg: {reg}"
                st = after_click(d, before, tabs, f"B_{label}", f"{label}_{reg}", cap, main,
                                 on_ok=(lambda k=key: save_done(PROGRESS_B, k, "OK")), bot="istihar")
                print(f"      [B] {reg} {label}: {st} | time {time.time() - t_pdf:.1f}s")
                if st in ("SENT", "DUP"):
                    done.add(key)
                    stats["sent" if st == "SENT" else "dup"] += 1
                elif st == "NORECORD":
                    stats["norec"] += 1
                    tg_msg(f"❌ {cap}: record nahi mila" + (f" ({LAST_ALERT})" if LAST_ALERT else ""))
                else:
                    stats["fail"] += 1
                    tg_msg(f"⚠️ {cap}: download FAIL")
            except Exception as e:
                note_err(e)
                stats["fail"] += 1
                print(f"      [B] {reg} {label} error: {where(e)}")
                if is_dead(e):
                    raise
                tg_msg(f"⚠️ {kp} {reg} {label}: {where(e)}")
                try:
                    for h in d.window_handles:
                        if h != main:
                            d.switch_to.window(h)
                            d.close()
                    d.switch_to.window(main)
                except Exception:
                    pass
    if stats["sent"] or stats["fail"] or stats["norec"]:   # hazaron gram me spam na ho
        msg = (f"[B] {kp}: bheje {stats['sent']} | pehle se/duplicate {stats['dup']} | "
               f"record nahi {stats['norec']} | fail {stats['fail']}")
        print(msg)
        tg_msg(msg)
    else:
        print(f"      [B] {gram}: koi record nahi")
    return stats["fail"] == 0


# ---- Section B: jila / tehsil / gram ki soochiyan ----
def b_open(d, wait):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    d.get(URL_B)
    wait.until(EC.presence_of_element_located((By.XPATH, "//select")))
    time.sleep(1)
    di = b_select_index(d)
    if di is None:
        raise RuntimeError("district dropdown nahi mila")
    return di

def b_districts(d, wait):
    di = b_open(d, wait)
    return select_options_at(d, di)

def b_tehsils(d, wait, district):
    from selenium.webdriver.common.by import By
    di = b_open(d, wait)
    ch, _ = select_dd(d, lambda: d.find_elements(By.XPATH, "//select")[di], district)
    return select_options_at(d, di + 1) if ch else []

def b_grams(d, wait, district, tehsil):
    from selenium.webdriver.common.by import By
    di = b_open(d, wait)
    ch, _ = select_dd(d, lambda: d.find_elements(By.XPATH, "//select")[di], district)
    if not ch:
        return []
    ch, _ = select_dd(d, lambda: d.find_elements(By.XPATH, "//select")[di + 1], tehsil)
    return select_options_at(d, di + 2) if ch else []

def probe_b(d):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import Select, WebDriverWait
    open(PROBE_FILE, "w").close()
    wait = WebDriverWait(d, 25)
    d.get(URL_B)
    wait.until(EC.presence_of_element_located((By.XPATH, "//select")))
    time.sleep(2)
    dump_debug(d, "B_page")
    plog("== B PROBE")
    for i, s in enumerate(d.find_elements(By.XPATH, "//select")):
        opts = [o.text.strip() for o in Select(s).options]
        plog(f"select[{i}] id={s.get_attribute('id')} n={len(opts)} first={opts[:4]}")
    di = b_select_index(d)
    plog("district select index:", di)
    if di is None:
        return
    wants = [B_DISTRICT or B_ANCHOR, B_TEHSIL or "सकरी", [B_GRAM_CODE, B_GRAM or "भकुर्रा नव"]]
    for off, val in enumerate(wants):
        ch, opts = select_dd(d, lambda o=off: d.find_elements(By.XPATH, "//select")[di + o], val)
        plog(f"dropdown {off} chuna:", ch, "| options:", len(opts))
        if not ch:
            plog("   options:", opts[:15])
            return
    ch, _ = select_dd(d, lambda: year_select(d, "चालू वर्ष"), "चालू वर्ष", tries=4)
    plog("year select:", ch)
    plog("search click:", d.execute_script(JS_SEARCH, "चालू वर्ष"))
    n = wait_rows(d)
    plog("rows with देखे:", n, "| alert:", LAST_ALERT)
    info = d.execute_script(JS_ROWS) if n else []
    for row in info[:6]:
        plog("  ", row)
    plog("alag reg:", len({r['reg'] for r in info}))
    dump_debug(d, "B_result")
    plog("probe khatam. File:", PROBE_FILE)

def section_b(d):
    from selenium.webdriver.support.ui import WebDriverWait
    if MODE == "probe":
        return probe_b(d)
    wait = WebDriverWait(d, 25)
    done = load_done(PROGRESS_B)
    timer = Timer()

    def do_gram(dist, teh, g):
        wants = [B_GRAM_CODE, g] if (B_GRAM and B_GRAM_CODE and g == B_GRAM) else g
        return with_retries("B", f"{dist}/{teh}/{g}", timer, 2,
                            lambda: process_gram(d, wait, dist, teh, wants, g, done))

    ok = walk("B", (B_DISTRICT, B_TEHSIL, B_GRAM),
              lambda: b_districts(d, wait), lambda dist: b_tehsils(d, wait, dist),
              lambda dist, teh: b_grams(d, wait, dist, teh),
              do_gram, PROGRESS_B, done)
    SENDQ.join()
    print(timer.summary())
    return ok


# ---------------- MAIN ----------------
RESTARTS = 4

def run_section(name, fn):
    global DEAD
    result = False
    for attempt in range(1, RESTARTS + 1):
        d = None
        DEAD = False
        try:
            d = make_driver()
            print(f"===== SECTION {name} ({MODE}) | koshish {attempt}/{RESTARTS} =====")
            result = fn(d)
        except Exception as e:
            print(f"[{name} CRASH] {where(e)}: {str(e)[:300]}")
            if is_dead(e):
                DEAD = True
            elif MODE != "probe":
                tg_msg(f"[{name}] section crash: {where(e)}")
        finally:
            try:
                SENDQ.join()
            except Exception:
                pass
            if d:
                quit_driver(d)
        if not DEAD and not browser_died_flag():
            return result
        print(f"[{name}] Chrome mar gaya, 20 sec baad naya Chrome ke saath dobara (progress se aage)")
        time.sleep(20)
    tg_msg(f"[{name}] {RESTARTS} baar koshish ke baad bhi poora nahi hua. Net check karke dobara chalao.")
    return False


def main():
    global MODE
    arg = sys.argv[1].upper().strip(":") if len(sys.argv) > 1 else "AB"
    if len(sys.argv) > 2 and sys.argv[2].lower() in ("probe", "test"):
        MODE = sys.argv[2].lower()
    if arg in ("PROBE", "TEST"):
        MODE, arg = arg.lower(), "AB"
    sharded = bool(os.environ.get("BHUIYAN_SHARD"))
    if sharded and "B" in arg:
        # Section B base-number se nahi bantta -- sharded chalane se 6 baar
        # same notice chala jaata (duplicate). Jab tak B ka bantwara tay na ho, skip.
        arg = arg.replace("B", "")
    if not versions_ok():
        return
    ok_a = ok_b = True
    if "A" in arg:
        ok_a = run_section("A", section_a)
    if "B" in arg:
        ok_b = run_section("B", section_b)
    if MODE == "run":
        tg_msg("Script khatam ho gaya.")
        if ok_a and ok_b:
            import common.jobdone
            common.jobdone.mark()
    print("Sab ho gaya.")

if __name__ == "__main__":
    main()
