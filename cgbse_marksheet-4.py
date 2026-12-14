#!/usr/bin/env python3
import sys as _sy, os as _os
_sy.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import botstats as _st
"""
CGBSE MARKSHEET DOWNLOADER (family use only) -- v7

v6 se kya badla:
 1. YEARS: pehle sirf ["2022","2024","2026"] try hote the. Ab CURRENT YEAR se
    shuru hokar 2000 tak ULTA (descending) saare saal try hote hain -- jaise
    abhi 2026 hai to 2026, 2025, 2024, 2023, ... 2000 tak, khud-ba-khud (saal
    badalne par code me kuch badalna nahi padega, current year system clock
    se liya jaata hai).
 2. CAPTCHA TRIES PER YEAR: 3 se ghatakar 2 kar diya (MAX_CAPTCHA_TRIES=2) --
    speed ke liye, kyunki ab saalon ki list bhi badi ho gayi hai.
 3. ROLL-NUMBER LIST: bahut badi roll_numbers.txt file ho (jaise hazaro
    entries) to poori file line-by-line process karne ki jagah pehle binary
    -search se pata lagaya jaata hai ki list me kahan tak "registered" roll
    number hain (shuru + aakhri + unka center check karke, jis aadhe me
    record milta hai usi me aage bisect) -- phir sirf us range tak hi
    processing hoti hai. Chhoti list (<=20 roll) ke liye ye skip ho jaata
    hai, sab normal tareeke se process hote hain.
 4. SPEED + TIME TRACKING: har roll/saal ka time second/minute/hour teeno
    me track hota hai, average + estimated remaining time print hota hai.
 5. RETRY: pehle se 3-try captcha system tha hi; ab उसके saath "last pass"
    bhi hai -- jin roll numbers ka status poori list ke end tak bhi "RETRY"
    (error/captcha problem) raha unka ek final attempt sabse last me hota hai.
 6. 2 Telegram bot-token slot reserve (future 10-bot / 24x7 setup ke liye).
"""
import os, re, time, subprocess, threading, datetime
import common.tgshim  # noqa
import requests
from selenium.common.exceptions import StaleElementReferenceException

# ====================================================
# SETTINGS
# ====================================================
DOWNLOAD_DIR   = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + ""

# ---------------------------------------------------------------
# MULTI-BOT SLOTS (future 10-bot / 24x7 Oracle setup ke liye jagah)
# ---------------------------------------------------------------
BOT_SLOT_1 = __import__("os").environ.get("BOT1_TOKEN", "dummy")
BOT_SLOT_2 = ""   # doosra reserve bot

BOT_TOKEN   = ""      # ya Download/bot_token.txt mein rakho
CHANNEL_ID  = "-1003928893886"                  # aapka private channel

_tf = os.path.join(DOWNLOAD_DIR, "bot_token.txt")
if BOT_TOKEN.startswith("PASTE") and os.path.exists(_tf):
    BOT_TOKEN = open(_tf).read().strip()
BOT_TOKEN = (__import__("os").environ.get("CGBSE_BOT_TOKEN", "").strip() or BOT_TOKEN)

ROLL_FILE      = os.path.join(DOWNLOAD_DIR, "roll_numbers.txt")
PROGRESS_FILE  = os.path.join(DOWNLOAD_DIR, "cgbse_progress_highschool.txt")
SHOTS_DIR      = os.path.join(DOWNLOAD_DIR, "cgbse_results")
TIME_LOG       = os.path.join(DOWNLOAD_DIR, "cgbse_time_log.txt")

# v7: current saal se 2000 tak ULTA (descending) -- har saal badalne par
# khud-ba-khud update ho jaata hai, kuch hardcode nahi karna padta.
_CURRENT_YEAR = datetime.datetime.now().year
YEARS_TO_TRY = [str(y) for y in range(_CURRENT_YEAR, 1999, -1)]
COURSE_NAME  = "High School"
HOME_URL     = "https://cgbse.nic.in/"
FALLBACK_URL = "https://abhilekh.cgbse.nic.in/counter/"

CHROMIUM_BIN = (__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium-browser") or __import__("shutil").which("chromium"))
CHROMEDRIVER = (__import__("shutil").which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver")

CAPTCHA_WAIT_SECONDS = int(os.environ.get("CGBSE_MANUAL_WAIT", "45"))
MAX_CAPTCHA_TRIES    = 5
OCR_MAX_TRIES        = 3      # script itni baar khud captcha padhegi (har baar Refresh Image), phir aapse maangegi
MAX_NET_RETRIES      = 10
MAX_ERROR_SHOTS      = 3
MAX_NOTFOUND_SHOTS   = 3
SMART_FILTER_MIN_ROLLS = 10**12   # bandh: malik ka niyam hai "koi bhi roll chhutna nahi chahiye"

WRONG_CAPTCHA_WORDS = ["invalid", "incorrect", "wrong", "mismatch", "galat", "does not match"]
NET_ERROR_WORDS = ["net::ERR", "ERR_NAME_NOT_RESOLVED", "ERR_INTERNET_DISCONNECTED",
                   "ERR_CONNECTION", "ERR_TIMED_OUT", "ERR_NETWORK", "Timed out receiving"]

os.makedirs(SHOTS_DIR, exist_ok=True)
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"

def bot_token_for_year(year):
    """CGBSE 2-bot split: 2015 tak = CGBSE_OLD_BOT_TOKEN, 2015 ke baad = CGBSE_NEW_BOT_TOKEN."""
    try:
        y = int(str(year))
    except Exception:
        y = None
    old_tok = os.environ.get("CGBSE_OLD_BOT_TOKEN", "").strip()
    new_tok = os.environ.get("CGBSE_NEW_BOT_TOKEN", "").strip()
    if y is not None and y <= 2015 and old_tok:
        return old_tok
    if new_tok:
        return new_tok
    return BOT_TOKEN


def tg_api_for_year(year):
    return f"https://api.telegram.org/bot{bot_token_for_year(year)}"

import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
from rotator import Rotator
ROT = Rotator(10)


_error_shots_sent = 0
_notfound_shots_sent = 0
_search_url = None
PREFERRED_YEAR = None


class FatalSetupError(Exception):
    """Aisi galti jisme aage badhna bekaar hai (jaise course ka naam dropdown mein nahi)"""


# ====================================================
# INTERNET
# ====================================================
def internet_ok():
    try:
        requests.get("https://api.telegram.org", timeout=6)
        return True
    except Exception:
        return False

def wait_for_internet():
    if internet_ok():
        return
    print("    [NET] Internet nahi hai -- wapas aane ka wait kar rahe hain...")
    waited = 0
    while not internet_ok():
        time.sleep(5)
        waited += 5
        if waited % 30 == 0:
            print(f"    [NET] ab bhi internet nahi ({waited} sec se)...")
    print("    [NET] Internet wapas aa gaya, aage badhte hain")
    time.sleep(2)

def is_network_error(e):
    text = f"{type(e).__name__} {e}"
    return any(k in text for k in NET_ERROR_WORDS)

# ====================================================
# TELEGRAM
# ====================================================
DB_BOT_TOKEN  = __import__("os").environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID = __import__("os").environ.get("OWNER_CHAT_ID", "")
DB_API        = f"https://api.telegram.org/bot{DB_BOT_TOKEN}"

def tg_send_message(text, retries=3):
    """Text status/error -- channel par NAHI (channel sirf files). Apne bot
    ko DM hota hai, aur ek copy DB/owner bot ko bhi (consolidated feed)."""
    _st.ev("cgbse", text, "msg")
    ok = False
    for _ in range(retries):
        try:
            r = requests.post(f"{TG_API}/sendMessage",
                              data={"chat_id": OWNER_CHAT_ID or CHANNEL_ID, "text": text}, timeout=30).json()
            if r.get("ok"):
                ok = True
                break
            print(f"    [TG ERROR] send_message: {r.get('description')}")
        except Exception as e:
            print(f"    [TG ERROR] send_message: {type(e).__name__}")
        wait_for_internet()
        time.sleep(2)
    if DB_BOT_TOKEN and OWNER_CHAT_ID:
        try:
            requests.post(f"{DB_API}/sendMessage",
                          data={"chat_id": OWNER_CHAT_ID, "text": text}, timeout=30)
        except Exception as e:
            print(f"    [TG ERROR] db send_message: {type(e).__name__}")
    return ok

def tg_send_photo(path, caption="", retries=5, year=None):
    _st.ev("cgbse", caption, "file")
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = requests.post(f"{tg_api_for_year(year)}/sendPhoto",
                                  data={"chat_id": CHANNEL_ID, "caption": caption},
                                  files={"photo": f}, timeout=60).json()
            if r.get("ok"):
                return True
            print(f"    [TG ERROR] send_photo: {r.get('description')}")
        except Exception as e:
            print(f"    [TG ERROR] send_photo: {type(e).__name__}")
        wait_for_internet()
        time.sleep(2)
    return False

def tg_send_document(path, caption="", retries=3, year=None):
    _st.ev("cgbse", caption, "file")
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = requests.post(f"{tg_api_for_year(year)}/sendDocument",
                                  data={"chat_id": CHANNEL_ID, "caption": caption},
                                  files={"document": f}, timeout=60).json()
            if r.get("ok"):
                pass  # rotator hata diya
                return True
        except Exception as e:
            print(f"    [TG ERROR] send_document: {type(e).__name__}")
        wait_for_internet()
        time.sleep(2)
    return False

def tg_get_last_update_id():
    for _ in range(5):
        try:
            r = requests.get(f"{TG_API}/getUpdates",
                             params={"offset": -1, "timeout": 0}, timeout=15).json()
            if r.get("ok"):
                res = r.get("result", [])
                return res[-1]["update_id"] if res else 0
        except Exception:
            pass
        wait_for_internet()
        time.sleep(2)
    return 0

def tg_wait_for_reply(after_update_id, timeout=CAPTCHA_WAIT_SECONDS):
    start = time.time()
    last_id = after_update_id
    while time.time() - start < timeout:
        try:
            r = requests.get(f"{TG_API}/getUpdates",
                             params={"offset": last_id + 1, "timeout": 20},
                             timeout=30).json()
            if not r.get("ok"):
                print(f"    [TG ERROR] getUpdates: {r.get('description')}")
                time.sleep(3)
                continue
            for upd in r.get("result", []):
                last_id = upd["update_id"]
                post = upd.get("channel_post") or upd.get("message")
                if not post:
                    continue
                if str(post.get("chat", {}).get("id", "")) != str(CHANNEL_ID):
                    continue
                text = post.get("text", "").strip()
                if text:
                    return text, last_id
        except Exception as e:
            print(f"    [TG ERROR] getUpdates: {type(e).__name__}")
            time.sleep(3)
    return None, last_id

# ====================================================
# PROGRESS
# ====================================================
def load_progress():
    done = {}
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, "r") as f:
            for line in f:
                line = line.strip()
                if not line or ":" not in line:
                    continue
                roll, status = line.split(":", 1)
                done[roll.strip()] = status.strip()
    return done

def last_found_year(done):
    year = None
    for status in done.values():
        if status.startswith("FOUND_"):
            year = status.split("_", 1)[1]
    return year

def save_progress(roll, status):
    with open(PROGRESS_FILE, "a") as f:
        f.write(f"{roll}:{status}\n")

# ====================================================
# TIME TRACKING (sec / min / hour)
# ====================================================
def fmt_duration(seconds):
    seconds = max(0, seconds)
    return f"{seconds:.1f}s / {seconds/60:.2f}min / {seconds/3600:.3f}hr"

class Timer:
    def __init__(self):
        self.start_t = time.time()
        self.items = []   # (roll, seconds)

    def record(self, roll, seconds):
        self.items.append((roll, seconds))
        with open(TIME_LOG, "a") as f:
            f.write(f"{roll}: {fmt_duration(seconds)}\n")

    def summary(self, total_expected=None):
        elapsed = time.time() - self.start_t
        done = len(self.items)
        avg = (sum(s for _, s in self.items) / done) if done else 0
        mx = max((s for _, s in self.items), default=0)
        out = (f"Elapsed: {fmt_duration(elapsed)} | Done: {done} | "
               f"Avg/roll: {fmt_duration(avg)} | Max/roll: {fmt_duration(mx)}")
        if total_expected:
            eta = max(0, total_expected - done) * avg
            out += f" | ETA: {fmt_duration(eta)}"
        return out

# ====================================================
# SMART SEARCH FOR BIG roll_numbers.txt FILES
# ====================================================
def find_last_valid_boundary(check_fn, low, high):
    """Binary-search se bade range me aakhri 'valid/registered' index dhundo:
    pehle low, phir high, phir dono ke beech ka center check karo -- jis
    aadhe me valid milta hai usi aadhe ko aage bisect karte jao, jab tak
    range 1 tak simat na jaaye. ~log2(n) checks me hi list ka asli end mil
    jaata hai, chahe list 20 numbers ki ho ya 1 crore ki."""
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

# ====================================================
# BROWSER
# ====================================================
def make_driver():
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    options = webdriver.ChromeOptions()
    options.binary_location = CHROMIUM_BIN
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1280,1800")
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-extensions")
    options.add_argument("--remote-debugging-port=9222")
    options.page_load_strategy = "eager"      # saari bhaari images ka intezaar nahi -> tez
    driver = webdriver.Chrome(service=Service(CHROMEDRIVER), options=options)
    driver.set_page_load_timeout(60)
    return driver

def report_error(driver, roll, year, e):
    global _error_shots_sent
    msg = f"{type(e).__name__}: {str(e).strip()[:300]}"
    try:
        url = driver.current_url
    except Exception:
        url = "?"
    print(f"    [ERROR] {roll} / {year}: {msg}\n             URL: {url}")
    if _error_shots_sent < MAX_ERROR_SHOTS:
        p = os.path.join(SHOTS_DIR, f"_error_{roll}_{year}.png")
        try:
            driver.save_screenshot(p)
            tg_send_photo(p, caption=f"ERROR {roll}/{year}\n{msg}\n{url}", year=year)
            _error_shots_sent += 1
        except Exception:
            pass
        finally:
            try: os.remove(p)
            except Exception: pass

_LINKS_JS = """return Array.from(document.querySelectorAll('a')).map(a => ({
    href: a.href || '',
    text: (a.innerText || a.textContent || '').trim(),
    title: a.title || '',
    imgs: Array.from(a.querySelectorAll('img')).map(i => (i.alt||'')+' '+(i.title||'')+' '+(i.src||'')).join(' ')
}));"""

def find_search_href(driver):
    import unicodedata
    anchors = driver.execute_script(_LINKS_JS)
    fallback = None
    for a in anchors:
        if not a["href"].startswith("http"):
            continue
        if "abhilekh" in a["href"].lower():
            return a["href"], anchors
        blob = unicodedata.normalize("NFC", " ".join([a["text"], a["title"], a["imgs"]])).lower()
        if ("प्रतिपर्ण" in blob or "pratipar" in blob) and not fallback:
            fallback = a["href"]
    return fallback, anchors

def open_search_panel(driver, wait):
    global _search_url
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC

    if not _search_url:
        _search_url = FALLBACK_URL
    if False:
        try:
            driver.get(HOME_URL)
            time.sleep(3)
            href, anchors = find_search_href(driver)
        except Exception as e:
            print(f"    [WARN] {HOME_URL} nahi khula ({str(e)[:80]}), FALLBACK use kar rahe hain")
            href, anchors = None, []
        if not href:
            if anchors:
                dump = os.path.join(SHOTS_DIR, "_links_dump.txt")
                with open(dump, "w", encoding="utf-8") as f:
                    for a in anchors[:400]:
                        f.write(f"{a['href']} | {a['text'][:60]} | {a['title'][:60]} | {a['imgs'][:120]}\n")
                tg_send_document(dump, caption="Home page par link nahi mila -- ye saare links ki list hai")
            href = FALLBACK_URL
            print(f"    [WARN] link nahi mila, seedha {FALLBACK_URL} khol rahe hain")
        else:
            print(f"    [LINK] {href}")
        _search_url = href

    last_err = None
    from selenium.webdriver.support.ui import WebDriverWait
    long_wait = WebDriverWait(driver, 30)
    for attempt in range(4):
        try:
            driver.get(_search_url)
            long_wait.until(EC.presence_of_element_located((By.XPATH, "//select")))
            time.sleep(0.3)
            return
        except Exception as e:
            last_err = e
            print(f"    [RETRY] search panel attempt {attempt+1}/4 fail: {str(e)[:100]}")
            time.sleep(4 * (attempt + 1))
            if attempt >= 1:
                try:
                    driver.get(FALLBACK_URL)
                    time.sleep(3)
                    _search_url = FALLBACK_URL
                except Exception:
                    pass
    raise last_err

def pick_option(select_el, wanted):
    """Dropdown mein wanted dhundh kar chunta hai. Return (chuna hua text ya None, sabhi options)"""
    from selenium.webdriver.support.ui import Select
    sel = Select(select_el)
    texts = [o.text.strip() for o in sel.options]
    w = wanted.strip().lower()
    for i, t in enumerate(texts):                 # pehle bilkul same naam
        if t.lower() == w:
            sel.select_by_index(i)
            return t, texts
    for i, t in enumerate(texts):                 # phir jisme wanted likha ho
        if w in t.lower():
            sel.select_by_index(i)
            return t, texts
    return None, texts

def select_course_and_year(driver, wait, year):
    """True = dono chun liye gaye, False = ye saal dropdown mein hai hi nahi"""
    from selenium.webdriver.common.by import By
    selects = driver.find_elements(By.TAG_NAME, "select")
    chosen, opts = pick_option(selects[0], COURSE_NAME)          # [ADJUST] index
    if not chosen:
        msg = (f"Course '{COURSE_NAME}' dropdown mein nahi mila.\n"
               f"Site ke options: {opts}\n"
               f"Script mein COURSE_NAME inmein se kisi ek jaisa karo.")
        print(f"    [SETUP] {msg}")
        tg_send_message(msg)
        raise FatalSetupError(msg)
    time.sleep(0.5)

    selects = driver.find_elements(By.TAG_NAME, "select")
    ychosen, yopts = pick_option(selects[1], year)                # [ADJUST] index
    if not ychosen:
        print(f"    [SKIP] {year} is course ke dropdown mein nahi hai. Options: {yopts}")
        return False
    time.sleep(0.3)
    return True

def enter_roll_number(driver, roll):
    from selenium.webdriver.common.by import By
    inputs = driver.find_elements(By.XPATH, "//input[@type='text']")
    box = inputs[0]                                            # [ADJUST]
    box.clear()
    box.send_keys(roll)

def bg_message(text):
    """Telegram text background mein bhejo, taaki script ko intezaar na karna pade"""
    threading.Thread(target=tg_send_message, args=(text, 1), daemon=True).start()

def ocr_available():
    import shutil
    return shutil.which("tesseract") is not None

def captcha_loaded(driver, img):
    """Captcha image poori load hone tak ruko (page 'eager' mode mein hai)"""
    end = time.time() + 10
    while time.time() < end:
        try:
            if driver.execute_script(
                    "return arguments[0].complete && arguments[0].naturalWidth > 0;", img):
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False

def refresh_for_retry(driver, roll, year):
    """Popup band karo. Agar course/saal/roll bhare hue hain to sirf 'Refresh Image' dabao.
    True = isi page par aage badho (sirf captcha dobara bharna hai). False = page poora dobara kholna padega."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import Select
    try:
        for b in driver.find_elements(
                By.XPATH, "//button[normalize-space()='OK'] | //*[contains(@class,'swal2-confirm')] "
                          "| //*[contains(@class,'confirm')]"):
            if b.is_displayed():
                b.click()
                time.sleep(0.3)
                break

        selects = driver.find_elements(By.TAG_NAME, "select")
        inputs = driver.find_elements(By.XPATH, "//input[@type='text']")
        if not (COURSE_NAME.lower() in Select(selects[0]).first_selected_option.text.lower()
                and Select(selects[1]).first_selected_option.text.strip() == year
                and (inputs[0].get_attribute("value") or "").strip() == roll):
            return False                      # form khali ho gaya -- poora dobara bharna hoga

        img = driver.find_element(
            By.XPATH, "//a[contains(text(),'Refresh Image')]/preceding::img[1]")
        old_src = img.get_attribute("src")
        link = driver.find_element(By.XPATH, "//a[contains(text(),'Refresh Image')]")
        driver.execute_script("arguments[0].click();", link)

        end = time.time() + 4
        while time.time() < end:              # nayi image aane tak ruko
            time.sleep(0.2)
            if img.get_attribute("src") != old_src:
                return True
        return False                          # image badli nahi -- safe tareeka: page dobara kholo
    except Exception:
        return False

def ocr_guess(path):
    try:
        import sys as _s, os as _o
        _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
        from captcha_ocr import read_captcha
        r = read_captcha(path)
        if r and len(r) == 6:
            return r
    except Exception as _e:
        print(f"    [OCR-HEX] error: {type(_e).__name__}", flush=True)
    return _ocr_guess_old(path)

def _ocr_guess_old(path):
    """Captcha image ko tesseract se padhne ki koshish. Na ho paye to None (tab sirf image jaati hai).
    Termux mein ek baar:  pkg install tesseract   (pip ki zaroorat nahi)"""
    import shutil
    from collections import Counter
    from concurrent.futures import ThreadPoolExecutor
    if not shutil.which("tesseract"):
        print("    [OCR] tesseract install nahi hai -> pkg install tesseract")
        return None
    try:
        from PIL import Image, ImageOps
    except Exception:
        print("    [OCR] Pillow nahi hai -> pkg install python-pillow  (iske bina captcha saaf nahi hota)")
        return None

    resample = getattr(Image, "Resampling", Image).BICUBIC
    thresholds = (95, 105, 115, 125)      # alag-alag darje par saaf karke 4 baar padhte hain, jo zyada baar aaye wahi lete hain

    def read_one(t):
        b = g.point(lambda p: 255 if p > t else 0)          # dotted background hata, sirf kala text rakho
        b = ImageOps.expand(b, border=30, fill=255)         # tesseract ko kinara chahiye
        tmp = f"{path}.ocr{t}.png"
        b.save(tmp)
        try:
            out = subprocess.run(
                ["tesseract", tmp, "stdout", "--psm", "7", "--oem", "1",
                 "-c", "tessedit_char_whitelist=0123456789ABCDEF"],
                capture_output=True, text=True, timeout=30).stdout
        finally:
            try: os.remove(tmp)
            except Exception: pass
        return re.sub(r"[^0-9A-F]", "", out.upper())

    try:
        g = Image.open(path).convert("L")
        g = g.resize((g.width * 4, g.height * 4), resample)
        with ThreadPoolExecutor(max_workers=4) as ex:
            reads = list(ex.map(read_one, thresholds))
    except Exception as e:
        print(f"    [OCR] error: {type(e).__name__}: {e}")
        return None

    print(f"    [OCR] reads: {reads}")
    six = [r for r in reads if len(r) == 6]
    if not six:
        return None
    return Counter(six).most_common(1)[0][0]

def send_captcha_and_get_reply(driver, roll, year, attempt, force_manual=False):
    """Returns (captcha_text, source). source = "ocr" (script ne khud padha) ya "human" (aapne type kiya)"""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    CAPTCHA_XPATH = "//a[contains(text(),'Refresh Image')]/preceding::img[1]"
    # Page load hote hi turant captcha image dhoondhne ki koshish karte the --
    # agar image thodi slow render ho (site halki slow ho) to turant
    # NoSuchElementException aa jaata tha. Ab max 10 sec wait karte hain.
    try:
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.XPATH, CAPTCHA_XPATH)))
        captcha_img = driver.find_element(By.XPATH, CAPTCHA_XPATH)
    except Exception as _dbg_e:
        print("    [DEBUG-CAPTCHA] CAPTCHA_XPATH nahi mila:", type(_dbg_e).__name__)
        try:
            imgs = driver.execute_script(
                "return Array.from(document.querySelectorAll('img')).map(i => i.src);")
            print("    [DEBUG-CAPTCHA] saare <img> src:", imgs)
        except Exception as _e2:
            print("    [DEBUG-CAPTCHA] img list error:", _e2)
        try:
            links = driver.execute_script(
                "return Array.from(document.querySelectorAll('a')).map(a => (a.innerText||a.textContent||'').trim()).filter(t => t.length);")
            print("    [DEBUG-CAPTCHA] saare <a> text:", links)
        except Exception as _e3:
            print("    [DEBUG-CAPTCHA] link list error:", _e3)
        try:
            p = os.path.join(SHOTS_DIR, f"_debugcap_{roll}_{year}.png")
            driver.save_screenshot(p)
            tg_send_photo(p, caption="DEBUG captcha page", year=year)
            os.remove(p)
        except Exception as _e4:
            print("    [DEBUG-CAPTCHA] screenshot error:", _e4)
        raise
    shot = os.path.join(SHOTS_DIR, f"_captcha_{roll}_{year}.png")
    captcha_loaded(driver, captcha_img)
    captcha_img.screenshot(shot)

    if ocr_available() and not force_manual:
        guess = ocr_guess(shot)
        try: os.remove(shot)
        except Exception: pass
        if not guess:
            return "", "ocr_unreadable"
        print(f"    [OCR] captcha khud padha: {guess}")
        # channel par sirf text, background mein bheja jaata hai (script ko rokta nahi)
        bg_message(f"Captcha (auto): {guess}  | Roll {roll} | {year}")
        return guess, "ocr"

    # aapko type karna hai: image bhejo aur reply ka intezaar karo
    last_id = tg_get_last_update_id()
    cap = (f"Roll {roll} | Year {year} | try {attempt}/{MAX_CAPTCHA_TRIES}\n"
           f"Captcha reply karo (seedha channel mein type karo):")
    if not tg_send_photo(shot, caption=cap, year=year):
        raise ConnectionError("net::ERR_TELEGRAM_SEND_FAILED")
    try: os.remove(shot)
    except Exception: pass

    print(f"    [WAIT] Captcha bheja ({roll}, {year}, try {attempt}) -- channel mein reply karo...")
    text, _ = tg_wait_for_reply(last_id)
    if text:
        text = re.sub(r'[^A-Za-z0-9]', '', text).upper()
    return text, "human"

def save_result_image(driver, roll, year):
    """Poora result page 2x sharpness par, faltu safed kinara hatakar, JPEG q92 (chhota size, saaf text)"""
    import base64, io
    base = os.path.join(SHOTS_DIR, f"{roll}_{year}")
    png_bytes = None
    try:
        dims = driver.execute_script(
            "return [Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),"
            "Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)];")
        w, h = int(dims[0]), min(int(dims[1]), 8000)
        res = driver.execute_cdp_cmd("Page.captureScreenshot", {
            "format": "png", "captureBeyondViewport": True,
            "clip": {"x": 0, "y": 0, "width": w, "height": h, "scale": 2}})
        png_bytes = base64.b64decode(res["data"])
    except Exception:
        png_bytes = None
    if png_bytes is None:
        p = base + ".png"
        driver.save_screenshot(p)
        return p
    try:
        from PIL import Image, ImageChops
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        box = ImageChops.difference(img, Image.new("RGB", img.size, (255, 255, 255))).getbbox()
        if box:
            pad = 20
            img = img.crop((max(box[0] - pad, 0), max(box[1] - pad, 0),
                            min(box[2] + pad, img.width), min(box[3] + pad, img.height)))
        p = base + ".jpg"
        img.save(p, "JPEG", quality=92, optimize=True, subsampling=0)
        return p
    except Exception:
        p = base + ".png"
        with open(p, "wb") as f:
            f.write(png_bytes)
        return p

def fill_captcha_and_search(driver, captcha_text):
    from selenium.webdriver.common.by import By
    inputs = driver.find_elements(By.XPATH, "//input[@type='text']")
    box = inputs[1]                                            # [ADJUST]
    box.clear()
    box.send_keys(captcha_text)
    driver.find_element(
        By.XPATH, "//input[@value='Search'] | //button[contains(text(),'Search')]").click()
    time.sleep(0.5)

def classify_text(text):
    low = text.lower()
    return "CAPTCHA_WRONG" if any(w in low for w in WRONG_CAPTCHA_WORDS) else "NOT_FOUND"

def check_result(driver):
    """Returns FOUND / CAPTCHA_WRONG / NOT_FOUND"""
    from selenium.webdriver.common.by import By
    from selenium.common.exceptions import NoAlertPresentException
    end = time.time() + 15
    while time.time() < end:
        try:
            alert = driver.switch_to.alert
            txt = alert.text
            alert.accept()
            print(f"    [ALERT] {txt}")
            return classify_text(txt)
        except NoAlertPresentException:
            pass
        if driver.find_elements(By.XPATH, "//*[contains(text(),'VERIFIED')]"):
            return "FOUND"
        # site ka popup: "No record found. Please fill all details correctly."
        if driver.find_elements(By.XPATH, "//*[contains(text(),'No record found')]"):
            return "NOT_FOUND"
        time.sleep(0.3)
    try:
        body = driver.find_element(By.TAG_NAME, "body").text
    except Exception:
        body = ""
    return classify_text(body)

def send_notfound_screenshot(driver, roll, year):
    global _notfound_shots_sent
    if _notfound_shots_sent >= MAX_NOTFOUND_SHOTS:
        return
    p = os.path.join(SHOTS_DIR, f"_notfound_{roll}_{year}.png")
    try:
        driver.save_screenshot(p)
        tg_send_photo(p, caption=f"NOT FOUND page: {roll} / {year}", year=year)
        _notfound_shots_sent += 1
    except Exception:
        pass
    finally:
        try: os.remove(p)
        except Exception: pass

def probe_roll_registered(driver, wait, roll):
    """Halka probe: sirf sabse naye saal se, 1 captcha try se pata lagata hai
    ki ye roll number system me 'registered' hai ya nahi.
    FOUND ya NOT_FOUND dono ka matlab hai roll registered hai (result mila
    -- chahe pass ho ya record na mile, site ne roll ko valid माना).
    Exception/captcha na padh paana/reply na aana = registered nahi maana
    jaata hai (list ke us hisse ko bisection me skip kar sakte hain)."""
    year = YEARS_TO_TRY[0]
    try:
        open_search_panel(driver, wait)
        if not select_course_and_year(driver, wait, year):
            return False
        enter_roll_number(driver, roll)
        captcha_text, source = send_captcha_and_get_reply(driver, roll, year, 1, force_manual=False)
        if source == "ocr_unreadable" or not captcha_text:
            return False
        fill_captcha_and_search(driver, captcha_text)
        outcome = check_result(driver)
        return outcome in ("FOUND", "NOT_FOUND")
    except FatalSetupError:
        raise
    except Exception:
        return False

def smart_filter_roll_list(driver, wait, rolls):
    """Badi roll_numbers.txt file ho to pura list ek-ek karke check karne ki
    jagah, binary-search se pata lagao list me kahan tak registered roll
    number hain, aur sirf us range tak hi process karo. Chhoti list
    (<= SMART_FILTER_MIN_ROLLS) ya already-resumed run ke liye ye skip ho
    jaata hai -- purane jaisa sab kuch normal process hota hai."""
    if len(rolls) <= SMART_FILTER_MIN_ROLLS:
        return rolls
    print(f"[SMART FILTER] {len(rolls)} roll numbers -- binary search se asli range dhundh rahe hain...")
    boundary = find_last_valid_boundary(
        lambda idx: probe_roll_registered(driver, wait, rolls[idx]), 0, len(rolls) - 1)
    if boundary is None:
        print("[SMART FILTER] Pehla roll number hi registered nahi mila -- poori list normal try hogi.")
        return rolls
    print(f"[SMART FILTER] Registered rolls sirf index 0..{boundary} tak mile "
          f"({boundary+1}/{len(rolls)}). Baaki {len(rolls)-boundary-1} skip kiye.")
    bg_message(f"Smart filter: {boundary+1}/{len(rolls)} roll numbers hi registered mile, "
               f"baaki process nahi honge.")
    return rolls[:boundary + 1]

# ====================================================
# MAIN LOGIC
# ====================================================
from common import cgbse_plan, priority

def years_in_order(roll=None):
    # prefix ka saal pata ho to sirf wahi saal (common/cgbse_plan.py)
    return cgbse_plan.years_for(roll, YEARS_TO_TRY, PREFERRED_YEAR)

def process_one(driver, wait, roll):
    """Returns DONE / RETRY / STOP"""
    global PREFERRED_YEAR
    clean = True

    for year in years_in_order(roll):
        print(f"  Roll {roll} -> Year {year} try kar rahe hain...")
        year_done = False
        attempt = 1
        net_retries = 0
        stale_retries = 0
        force_manual = False
        ocr_fails = 0
        reuse_page = False        # True = form bhara hua hai, sirf Refresh Image dabaya gaya

        while attempt <= MAX_CAPTCHA_TRIES:
            try:
                if not reuse_page:
                    open_search_panel(driver, wait)
                    if not select_course_and_year(driver, wait, year):
                        year_done = True          # ye saal site par hai hi nahi
                        break
                    enter_roll_number(driver, roll)
                reuse_page = False

                captcha_text, source = send_captcha_and_get_reply(
                    driver, roll, year, attempt, force_manual)

                if source == "ocr_unreadable":
                    # script captcha padh nahi payi -> bina search kiye Refresh Image
                    ocr_fails += 1
                    print(f"    [OCR] captcha padha nahi gaya ({ocr_fails}/{OCR_MAX_TRIES}) -- refresh")
                    if ocr_fails >= OCR_MAX_TRIES:
                        force_manual = True
                    reuse_page = refresh_for_retry(driver, roll, year)
                    continue

                if not captcha_text:
                    print(f"    [SKIP] Captcha reply nahi aaya ({roll}, {year}) -- aage badhte hain, last-pass me dobara")
                    clean = False
                    break

                fill_captcha_and_search(driver, captcha_text)
                outcome = check_result(driver)

                if outcome == "FOUND":
                    shot = save_result_image(driver, roll, year)
                    cap = f"Result mil gaya!\nRoll: {roll}\nYear: {year}"
                    if not tg_send_document(shot, caption=cap, year=year):   # document = Telegram compress nahi karta
                        tg_send_photo(shot, caption=cap, year=year)
                    try: os.remove(shot)
                    except Exception: pass
                    print(f"    [FOUND] {roll} -> {year}")
                    save_progress(roll, f"FOUND_{year}")
                    PREFERRED_YEAR = year
                    cgbse_plan.learn(roll, year)
                    return "DONE"

                if source == "ocr" and outcome == "CAPTCHA_WRONG":
                    # Sirf jab site ne saaf "captcha wrong" bola ho tabhi OCR par shaq karo.
                    # NOT_FOUND seedha neeche [NOT FOUND] me chala jaata hai (loop nahi).
                    ocr_fails += 1
                    print(f"    [OCR GALAT?] {captcha_text} se result nahi aaya "
                          f"({ocr_fails}/{OCR_MAX_TRIES}) -- Refresh Image dabakar dobara")
                    if ocr_fails >= OCR_MAX_TRIES:
                        force_manual = True
                        bg_message(f"Error: {OCR_MAX_TRIES} baar script ka padha captcha galat nikla "
                                   f"(ya is saal mein record nahi). Roll {roll} / {year}: "
                                   f"ab aap captcha type karke bhejo.")
                    else:
                        bg_message(f"Captcha {captcha_text} galat nikla, Refresh Image dabakar "
                                   f"dobara try ({ocr_fails}/{OCR_MAX_TRIES})")
                    reuse_page = refresh_for_retry(driver, roll, year)
                    continue          # attempt number nahi badhta

                if outcome == "CAPTCHA_WRONG":
                    print(f"    [CAPTCHA GALAT] dobara try ({attempt}/{MAX_CAPTCHA_TRIES})")
                    attempt += 1
                    reuse_page = refresh_for_retry(driver, roll, year)
                    continue

                print(f"    [NOT FOUND] {roll} -> {year} mein record nahi mila")
                send_notfound_screenshot(driver, roll, year)
                year_done = True
                break

            except FatalSetupError:
                raise
            except StaleElementReferenceException as e:
                # Option A: stale element = DOM beech me badal gaya tha (page
                # reload ho raha tha) -- bas thoda ruk kar wahi step turant
                # dobara try karo, poora year abandon mat karo.
                reuse_page = False
                stale_retries += 1
                if stale_retries <= 3:
                    print(f"    [STALE] element stale mila -- dobara try "
                          f"({stale_retries}/3)")
                    time.sleep(2)
                    continue
                # Option B: 3 baar ke baad bhi stale -- normal error-handling
                report_error(driver, roll, year, e)
                clean = False
                break
            except Exception as e:
                reuse_page = False       # kuch toota hai -- page poora dobara kholenge
                if is_network_error(e) and net_retries < MAX_NET_RETRIES:
                    net_retries += 1
                    print(f"    [NET] network problem -- internet check karke wahi step dobara "
                          f"({net_retries}/{MAX_NET_RETRIES})")
                    wait_for_internet()
                    continue
                report_error(driver, roll, year, e)
                clean = False
                break

        if not year_done:
            clean = False

    if clean:
        print(f"  [DONE] {roll} -- kisi bhi year mein result nahi mila")
        save_progress(roll, "NOT_FOUND_ANY_YEAR")
        tg_send_message(f"Roll {roll}: 2022/2024/2026 kisi mein bhi result nahi mila.")
        return "DONE"

    print(f"  [UNSURE] {roll} -- error/captcha problem aayi, progress save NAHI kiya (dobara try hoga)")
    return "RETRY"

def main():
    global PREFERRED_YEAR
    if BOT_TOKEN.startswith("PASTE"):
        print("Pehle token do: Download/bot_token.txt mein poora token likho, phir chalao.")
        return
    if not os.path.exists(ROLL_FILE):
        print(f"Roll numbers wali file nahi mili: {ROLL_FILE}")
        return

    with open(ROLL_FILE, "r") as f:
        all_rolls = [l.strip() for l in f if l.strip()]

    done = load_progress()
    PREFERRED_YEAR = last_found_year(done)
    pending = [r for r in all_rolls if r not in done]
    print(f"Course: {COURSE_NAME}")
    print(f"Years order: {YEARS_TO_TRY[0]} -> {YEARS_TO_TRY[-1]} ({len(YEARS_TO_TRY)} years, {MAX_CAPTCHA_TRIES} try/year)")
    print(f"Total rolls: {len(all_rolls)} | Pehle se done: {len(done)} | Baaki: {len(pending)}")
    if not pending:
        print("Sab roll numbers already process ho chuke hain.")
        return

    wait_for_internet()

    from selenium.webdriver.support.ui import WebDriverWait
    driver = make_driver()
    wait = WebDriverWait(driver, 30)
    timer = Timer()
    retry_queue = []   # rolls jinka status is run me RETRY raha (error/captcha problem)
    try:
        pending = smart_filter_roll_list(driver, wait, pending)

        plan = cgbse_plan.Plan(all_rolls, done, notify=tg_send_message)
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

        i = 0
        while True:
            pri = priority.pending(JN)
            if pri:
                tok, val = pri[0]
                print(f"\n=== /find : {val} (pichhle 5 + agle 5) ===")
                _find(val)
                priority.done(JN, tok)
                continue
            roll = plan.next_roll()
            if roll is None:
                break
            i += 1
            print(f"\n=== {i} : {roll} (baaki list: {len(pending)}) ===")
            t0 = time.time()
            try:
                result = _one(roll)
                timer.record(roll, time.time() - t0)
                if result == "STOP":
                    break
                if result == "RETRY":
                    retry_queue.append(roll)
            except FatalSetupError:
                print("\nSetup galti -- script ruk gayi. Upar ka message padho.")
                break
            if i % 10 == 0:
                print(f"[TIME] {timer.summary(len(pending))}")

        # ---- FINAL LAST-RESORT PASS (jo RETRY status me reh gaye) ----
        if retry_queue:
            print(f"\n[LAST PASS] {len(retry_queue)} roll numbers ka final attempt...")
            tg_send_message(f"Last-pass: {len(retry_queue)} roll number dobara final try ho rahe hain.")
            still_unsure = []
            for roll in retry_queue:
                try:
                    if process_one(driver, wait, roll) != "DONE":
                        still_unsure.append(roll)
                except FatalSetupError:
                    break
            if still_unsure:
                tg_send_message("In roll numbers me baar-baar dikkat aa rahi hai: " + ", ".join(still_unsure))

        print("\n" + timer.summary(len(pending)))
        tg_send_message("Saare roll numbers ho gaye.\n" + timer.summary(len(pending)))
    finally:
        driver.quit()
        still_done = load_progress()
        if cgbse_plan.PLAN_FINISHED or not [r for r in all_rolls if r not in still_done]:
            import common.jobdone
            common.jobdone.mark()
        print("\nKhatam. cgbse_progress_highschool.txt mein status dekh sakte ho.")

if __name__ == "__main__":
    main()
