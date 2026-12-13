import sys as _sy, os as _os
_sy.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import botstats as _st
# ===================== udise.py v3 (multi-school + OCR captcha + timing + retry) =====================
"""
v2 -> v3 me kya badla:
 1. MULTI-SCHOOL: ek hi script ab SCHOOLS list me diye gaye kai schools ko
    baari-baari se process karta hai. Abhi 1 school ke credentials hai, 2 aur
    naye slot khali reserve kiye hain (future me aur bhi slot add karna ho to
    bas SCHOOLS list me ek aur dict jodna hai, code me kahin badlav nahi).
 2. CAPTCHA: pehle terminal me type karna padta tha (headless mode me). Ab
    CGBSE_MARKSHEET.PY jaisa OCR-first system hai -- script khud tesseract se
    captcha padhne ki 3 koshish karti hai; nahi pad payi to wahi Telegram
    channel par photo bhejkar reply ka wait karti hai (CGBSE wale jaisa hi
    bot/channel flow).
 3. TIME TRACKING: har school, har class-section aur har student row ka time
    second/minute/hour teeno me track + print hota hai, saath me average aur
    estimated remaining time.
 4. RETRY: har student row par 3 try; teeno fail ho to turant skip nahi --
    "last pass" list me daal dete hain aur us school ka poora extraction
    khatam hone ke baad un sab rows ka ek final attempt hota hai.
 5. BADE NUMBER-LIST FILES KE LIYE SMART SEARCH: find_last_valid_boundary()
    naam ka ek reusable helper diya gaya hai (binary-search tarika: pehle
    shuru/aakhri/center check karo, jis aadhe me valid milta hai usi me
    bisect karte jao) -- jab bhi UDISE me future me kisi bade number-list
    file (jaise bahut saare UDISE/school codes) par search karni ho, isi
    function ko use karna; CGBSE marksheet aur Bhuiyan master scripts me yahi
    tarika roll-number/khasra list par pehle se laaga hua hai.
 6. 2 Telegram bot-token slot reserve kiye hain (future 10-bot / 24x7 Oracle
    setup ke liye).
"""
import os, re, sys, time, shutil, subprocess, getpass, threading
import common.tgshim  # noqa
import requests

HOME = os.path.expanduser("~")

# ---------------------- SETUP (GitHub Actions only) ----------------------
import shutil, subprocess, sys

def bootstrap():
    """Sirf GitHub Actions (Ubuntu) check karta hai -- chrome/chromedriver/tesseract
    workflow ke install-step me pehle se aa chuke hone chahiye."""
    chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium-browser") or shutil.which("chromium")
    driver = shutil.which("chromedriver")
    if not chrome:
        raise SystemExit("[SETUP FAIL] chrome/chromium nahi mila.")
    if not driver:
        raise SystemExit("[SETUP FAIL] chromedriver nahi mila. Workflow me install step add karo.")
    if not shutil.which("tesseract"):
        raise SystemExit("[SETUP FAIL] tesseract nahi mila.")
    print(f"[SETUP] OK -- chrome={chrome} chromedriver={driver}")

bootstrap()

# ---------------------- MAIN SCRIPT ----------------------
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

# =====================================================
# MULTI-SCHOOL SETTINGS
# Password code mein mat likho: ya to export UDISE_USER_1/UDISE_PASS_1 karo,
# ya yahan seedha type karo. Naya school add karna ho to bas neeche list me
# ek aur dict jodo -- "username" khali rakho to wo school automatically
# skip ho jayega (jab tak credentials na do).
# =====================================================
SCHOOLS = []
_school_re = re.compile(r'^UDISE_USER_(\d+)$')
_nums = sorted(int(m.group(1)) for k in os.environ if (m := _school_re.match(k)))
if not _nums and os.environ.get("UDISE_USER"):
    _nums = [1]

ACADEMIC_YEARS = ["2025-26", "2026-27"]  # dono saal process honge, har school ke liye

for _n in _nums:
    _u = os.environ.get(f"UDISE_USER_{_n}") or (os.environ.get("UDISE_USER") if _n == 1 else "") or ""
    _p = os.environ.get(f"UDISE_PASS_{_n}") or (os.environ.get("UDISE_PASS") if _n == 1 else "") or ""
    for _y in ACADEMIC_YEARS:
        SCHOOLS.append({
            "label": f"School {_n} ({_y})",
            "username": _u,
            "password": _p,
            "academic_year": _y,
            "output_suffix": f"school{_n}_{_y}",
        })

CHROMIUM_BIN = (__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium-browser") or __import__("shutil").which("chromium"))
CHROMEDRIVER = (__import__("shutil").which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver")

HEADLESS = True

AUTH_HOST = "auth.udiseplus.gov.in"
LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

_OUT_DIR = os.environ.get("DATA_DIR") or (f"{HOME}/storage/shared/Download" if os.path.isdir(f"{HOME}/storage/shared/Download") else HOME)
os.makedirs(_OUT_DIR, exist_ok=True)

# Ye 4 globals har school shuru hone par set_school_context() se bharte hain
USERNAME = PASSWORD = ACADEMIC_YEAR = OUTPUT_EXCEL = CAPTCHA_IMG = None
all_students_data = []


def set_school_context(school):
    """Current school ke credentials/output-paths globals me set karo."""
    global USERNAME, PASSWORD, ACADEMIC_YEAR, OUTPUT_EXCEL, CAPTCHA_IMG, all_students_data
    USERNAME = school["username"]
    PASSWORD = school["password"]
    ACADEMIC_YEAR = school["academic_year"]
    OUTPUT_EXCEL = f"{_OUT_DIR}/udise_all_students_{school['output_suffix']}.xlsx"
    CAPTCHA_IMG = f"{_OUT_DIR}/udise_captcha_{school['output_suffix']}.png"
    all_students_data = []


# =====================================================
# MULTI-BOT SLOTS (future 10-bot / 24x7 Oracle setup ke liye jagah)
# =====================================================
BOT_TOKEN  = os.environ.get("UDISE_BOT_TOKEN", "dummy")
CHANNEL_ID = os.environ.get("UDISE_CHAT_ID", "")
TG_API     = f"https://api.telegram.org/bot{BOT_TOKEN}"

DB_BOT_TOKEN  = os.environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "")
DB_API        = f"https://api.telegram.org/bot{DB_BOT_TOKEN}"
CAPTCHA_WAIT_SECONDS = 600

def db_error(text, retries=3):
    """Sirf errors DB/owner bot ko jaate hain."""
    if not DB_BOT_TOKEN or not OWNER_CHAT_ID:
        print("[DB] DB_BOT_TOKEN/OWNER_CHAT_ID set nahi, error sirf print ho raha hai:", text[:200])
        return False
    for _ in range(retries):
        try:
            r = requests.post(f"{DB_API}/sendMessage",
                              data={"chat_id": OWNER_CHAT_ID, "text": text}, timeout=30).json()
            if r.get("ok"):
                return True
        except Exception as e:
            print(f"    [DB ERROR] {type(e).__name__}")
        time.sleep(2)
    return False


# =====================================================
# TELEGRAM (CGBSE_MARKSHEET.PY jaisa hi flow)
# =====================================================
def internet_ok():
    try:
        requests.get("https://api.telegram.org", timeout=6)
        return True
    except Exception:
        return False

def wait_for_internet():
    if internet_ok():
        return
    print("    [NET] Internet nahi hai -- wait kar rahe hain...")
    while not internet_ok():
        time.sleep(5)
    time.sleep(2)

def tg_send_message(text, retries=3):
    for _ in range(retries):
        try:
            r = requests.post(f"{TG_API}/sendMessage",
                              data={"chat_id": CHANNEL_ID, "text": text}, timeout=30).json()
            if r.get("ok"):
                return True
        except Exception as e:
            print(f"    [TG ERROR] send_message: {type(e).__name__}")
        wait_for_internet()
        time.sleep(2)
    return False

def tg_send_photo(path, caption="", retries=5):
    _st.ev("udise_captcha", caption, "file")
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = requests.post(f"{TG_API}/sendPhoto",
                                  data={"chat_id": CHANNEL_ID, "caption": caption},
                                  files={"photo": f}, timeout=60).json()
            if r.get("ok"):
                return True
            print(f"    [TG] send_photo fail: {str(r.get('description'))[:150]}")
        except Exception as e:
            print(f"    [TG ERROR] send_photo: {type(e).__name__}")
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
                time.sleep(3)
                continue
            for upd in r.get("result", []):
                last_id = upd["update_id"]
                post = upd.get("channel_post") or upd.get("message")
                if not post or str(post.get("chat", {}).get("id", "")) != str(CHANNEL_ID):
                    continue
                text = post.get("text", "").strip()
                if text:
                    return text, last_id
        except Exception:
            time.sleep(3)
    return None, last_id

def bg_message(text):
    """Telegram text background mein bhejo, script ko rokta nahi."""
    threading.Thread(target=tg_send_message, args=(text, 1), daemon=True).start()


# =====================================================
# TIME TRACKING (sec / min / hour)
# =====================================================
def fmt_duration(seconds):
    seconds = max(0, seconds)
    return f"{seconds:.1f}s / {seconds/60:.2f}min / {seconds/3600:.3f}hr"

class Timer:
    def __init__(self):
        self.start_t = time.time()
        self.items = []   # (label, seconds)

    def record(self, label, seconds):
        self.items.append((label, seconds))

    def summary(self, total_expected=None):
        elapsed = time.time() - self.start_t
        done = len(self.items)
        avg = (sum(s for _, s in self.items) / done) if done else 0
        mx = max((s for _, s in self.items), default=0)
        out = (f"Elapsed: {fmt_duration(elapsed)} | Items done: {done} | "
               f"Avg/item: {fmt_duration(avg)} | Max/item: {fmt_duration(mx)}")
        if total_expected:
            eta = max(0, total_expected - done) * avg
            out += f" | ETA: {fmt_duration(eta)}"
        return out


# =====================================================
# SMART SEARCH FOR BIG NUMBER-LIST FILES (reusable helper)
# =====================================================
def find_last_valid_boundary(check_fn, low, high):
    """
    Bahut bade range (jaise 1 se 1 crore) me "aakhri valid" number dhundhne ka
    tarika, binary-search se:
      1. pehle 'low' (shuru) check karo -- agar wahi invalid hai to kuch nahi
         milega (None return).
      2. 'high' (aakhri) check karo -- agar wo bhi valid hai to poora range
         valid hai, seedha 'high' return.
      3. dono ke beech ka center check karo. Jis aadhe (left/right) me valid
         milta hai usi aadhe ko aage bisect karte jao, jab tak range 1 tak
         simat na jaaye.
    Isse chaahe list me 10 hazaar number ho ya 1 crore, hamesha ~log2(n)
    checks (bahut kam) me hi sabse aakhri valid number mil jaata hai.
    check_fn(number) -> True (mila/valid) / False (nahi mila/invalid)
    """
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

def make_driver():
    import tempfile
    profile = tempfile.mkdtemp(prefix="udise_chrome_")

    options = webdriver.ChromeOptions()
    options.binary_location = CHROMIUM_BIN
    if HEADLESS:
        options.add_argument("--headless=new")
        print("[MODE] Headless -- CAPTCHA image file se dikhegi, terminal mein type karna hai.")
    else:
        print("[MODE] Visible browser (DISPLAY mila) -- CAPTCHA browser mein khud bharo.")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1280,1000")
    options.add_argument(f"--user-data-dir={profile}")
    try:
        return webdriver.Chrome(service=Service(CHROMEDRIVER), options=options)
    except Exception as _e:
        import subprocess as _sp
        try:
            _cv = _sp.run([CHROMIUM_BIN, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
            _dv = _sp.run([CHROMEDRIVER, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
        except Exception as _e2:
            _cv = _dv = f"version check fail: {_e2}"
        _mem = _sp.run("free -m | head -2; df -h /dev/shm | tail -1", shell=True, capture_output=True, text=True).stdout
        db_error(f"UDISE Chrome start fail\nchrome: {_cv}\ndriver: {_dv}\n{_mem}\nerr: {str(_e)[:600]}")
        raise


# ---------------------- HELPERS ----------------------
def save_debug(driver, tag="udise_debug"):
    try:
        png = f"{_OUT_DIR}/{tag}.png"
        html = f"{_OUT_DIR}/{tag}.html"
        driver.save_screenshot(png)
        with open(html, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print(f"[DEBUG] URL   : {driver.current_url}")
        print(f"[DEBUG] Title : {driver.title}")
        print(f"[DEBUG] Screenshot: {png}")
        print(f"[DEBUG] HTML      : {html}")
    except Exception as e:
        print("[DEBUG] debug save fail:", e)

def visible_texts(driver, limit=80):
    js = r"""
    const out = [], seen = new Set();
    document.querySelectorAll('a,button,li,span,div,p,h1,h2,h3,h4,h5,label,[role=button],[role=menuitem]').forEach(e => {
        if (!(e.offsetWidth || e.offsetHeight)) return;
        if (e.children.length > 2) return;
        const t = (e.innerText || '').trim().replace(/\s+/g, ' ');
        if (t && t.length <= 60 && !seen.has(t)) { seen.add(t); out.push(t); }
    });
    return out;
    """
    try:
        return driver.execute_script(js)[:limit]
    except Exception:
        return []

def print_visible_texts(driver):
    texts = visible_texts(driver)
    print("\n[DEBUG] Is page par ye text dikh rahe hain:")
    for t in texts:
        print("   -", t)
    print()

def describe_selects(driver):
    """Page ke saare <select> ki detail (debug ke liye)."""
    js = r"""
    return [...document.querySelectorAll('select')].map(s => ({
        vis: !!(s.offsetWidth || s.offsetHeight),
        id: s.id, name: s.name,
        fcn: s.getAttribute('formcontrolname') || '',
        opts: [...s.options].slice(0, 6).map(o => o.text.trim())
    }));
    """
    try:
        data = driver.execute_script(js)
    except Exception as e:
        print("[DEBUG] select info fail:", e)
        return
    print("\n[DEBUG] Page ke <select> elements:")
    if not data:
        print("   (koi <select> hai hi nahi -- shayad custom dropdown hai)")
    for d in data:
        print("   -", d)
    print()

def switch_to_latest_tab(driver):
    try:
        if len(driver.window_handles) > 1:
            driver.switch_to.window(driver.window_handles[-1])
    except Exception:
        pass

def find_by_text(driver, text):
    t = text.lower()
    cond = f"contains(translate(normalize-space(string(.)),'{UPPER}','{LOWER}'),'{t}')"
    xp = f"//*[{cond}][not(.//*[{cond}])]"
    try:
        return [e for e in driver.find_elements(By.XPATH, xp) if e.is_displayed()]
    except Exception:
        return []

def click_el(driver, el):
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        time.sleep(0.5)
        el.click()
    except Exception:
        driver.execute_script("arguments[0].click();", el)

def click_any_text(driver, variants, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        for v in variants:
            els = find_by_text(driver, v)
            if els:
                try:
                    click_el(driver, els[0])
                    return v
                except Exception:
                    continue
        time.sleep(1)
    return None

def find_exact(driver, text):
    """Jiska poora text bilkul 'text' ho (case-insensitive) wo visible element."""
    js = r"""
    const t = arguments[0];
    for (const e of document.querySelectorAll('a,li,span,button')) {
        if (!(e.offsetWidth || e.offsetHeight)) continue;
        const x = (e.innerText || '').trim().replace(/\s+/g, ' ').toLowerCase();
        if (x === t) return e;
    }
    return null;
    """
    try:
        return driver.execute_script(js, text.strip().lower())
    except Exception:
        return None

def click_exact_text(driver, text, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        el = find_exact(driver, text)
        if el is not None:
            try:
                click_el(driver, el)
                return True
            except Exception:
                pass
        time.sleep(1)
    return False

def click_card_go(driver, title, timeout=60):
    js = """
    let el = arguments[0];
    for (let i = 0; i < 8 && el; i++) {
        el = el.parentElement;
        if (!el) break;
        const cands = el.querySelectorAll('button,a,[role=button]');
        for (const c of cands) {
            if ((c.innerText || '').trim().toLowerCase() === 'go') return c;
        }
    }
    return null;
    """
    end = time.time() + timeout
    while time.time() < end:
        for el in find_by_text(driver, title):
            try:
                btn = driver.execute_script(js, el)
                if btn:
                    click_el(driver, btn)
                    return True
            except Exception:
                continue
        time.sleep(1)
    return False

# ---------------------- POPUP CLOSE (NAYA) ----------------------
_CLOSE_JS = r"""
let closed = 0;
document.querySelectorAll('.modal').forEach(m => {
    const st = getComputedStyle(m);
    if (st.display === 'none' || !(m.offsetWidth || m.offsetHeight)) return;
    for (const b of m.querySelectorAll('button')) {
        const t = (b.innerText || '').trim().toLowerCase();
        if (t === 'close' || b.classList.contains('btn-close')) { b.click(); closed++; break; }
    }
});
return closed;
"""

def close_popups(driver, rounds=5):
    """'School Information' jaise saare khule popup (modal) band karo."""
    total = 0
    for _ in range(rounds):
        try:
            n = driver.execute_script(_CLOSE_JS)
        except Exception:
            n = 0
        if not n:
            break
        total += n
        time.sleep(1)
    if total:
        print(f"[POPUP] {total} popup band kiya.")
    return total

# ---------------------- SELECT (DROPDOWN) FINDERS ----------------------
_FIND_SELECT_JS = r"""
const kind = arguments[0];
const sels = [...document.querySelectorAll('select')].filter(s => s.offsetWidth || s.offsetHeight);
const attr = s => ((s.getAttribute('formcontrolname') || '') + ' ' + (s.name || '') + ' ' + (s.id || '')).toLowerCase();
for (const s of sels) if (attr(s).includes(kind)) return s;
for (const l of document.querySelectorAll('label')) {
    if ((l.innerText || '').trim().toLowerCase().includes(kind)) {
        if (l.control && l.control.tagName === 'SELECT') return l.control;
        for (const s of sels) {
            if (l.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING) return s;
        }
    }
}
return null;
"""

def find_select(driver, kind):
    try:
        return driver.execute_script(_FIND_SELECT_JS, kind)
    except Exception:
        return None

def class_select_present(driver):
    return find_select(driver, "class") is not None

def real_options(sel_el):
    out = []
    for o in Select(sel_el).options:
        t = o.text.strip()
        if t and not t.lower().startswith(("select", "--", "choose")):
            out.append(t)
    return out

def selected_text(driver, kind):
    el = find_select(driver, kind)
    if el is None:
        return None
    try:
        return Select(el).first_selected_option.text.strip()
    except Exception:
        return None

def select_option(driver, kind, text):
    el = find_select(driver, kind)
    if el is None:
        return False
    Select(el).select_by_visible_text(text)
    return True

def ensure_selection(driver, class_name, section_name):
    """Student se wapas aane ke baad Class/Section reset ho gaye ho to dobara chuno."""
    changed = False
    if selected_text(driver, "class") != class_name:
        if select_option(driver, "class", class_name):
            changed = True
            time.sleep(2)
    if find_select(driver, "section") is not None and selected_text(driver, "section") != section_name:
        if select_option(driver, "section", section_name):
            changed = True
            time.sleep(2)
    if changed:
        print(f"    [RESELECT] {class_name}-{section_name} dobara chuna.")

# ---------------------- LOGIN ----------------------
def logged_in(driver, timeout):
    end = time.time() + timeout
    while time.time() < end:
        try:
            url = driver.current_url
            if ("sdms.udiseplus.gov.in" in url and AUTH_HOST not in url and "/login" not in url):
                return True
            if driver.find_elements(By.XPATH, "//*[contains(text(),'Welcome')]"):
                return True
        except Exception:
            pass
        time.sleep(1)
    return False

def wait_for_auth_page(driver, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if AUTH_HOST in driver.current_url:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False

def open_login_page(driver):
    for url in ["https://sdms.udiseplus.gov.in/one-view/dashboard",
                "https://sdms.udiseplus.gov.in/"]:
        print(f"[LOGIN] Khol raha hu: {url}")
        driver.get(url)
        if wait_for_auth_page(driver):
            print("[LOGIN] Login page mil gaya.")
            return True
        print(f"[LOGIN] Abhi URL: {driver.current_url}")

    print("[LOGIN] Home page par Login button dhundh raha hu...")
    driver.get("https://udiseplus.gov.in/#/en/home")
    time.sleep(6)
    xp = ("//*[self::a or self::button or self::span or self::li]"
          f"[contains(translate(normalize-space(.),'{UPPER}','{LOWER}'),'login') or "
          f"contains(translate(normalize-space(.),'{UPPER}','{LOWER}'),'sign in')]")
    for _round in range(2):
        for el in driver.find_elements(By.XPATH, xp):
            try:
                if not el.is_displayed() or len(el.text.strip()) > 30:
                    continue
                el.click()
                time.sleep(3)
                if len(driver.window_handles) > 1:
                    driver.switch_to.window(driver.window_handles[-1])
                if wait_for_auth_page(driver, 10):
                    print("[LOGIN] Login page mil gaya.")
                    return True
            except Exception:
                continue
    return False

def find_login_fields(driver, timeout=90):
    def low(attr):
        return f"translate(@{attr},'{UPPER}','{LOWER}')"

    user_xpath = (
        "//input[(not(@type) or @type='text' or @type='email' or @type='number' or @type='tel')"
        f" and not(contains({low('placeholder')},'captcha'))"
        f" and not(contains({low('name')},'captcha'))"
        f" and not(contains({low('id')},'captcha'))"
        f" and not(contains({low('formcontrolname')},'captcha'))]"
    )
    pass_xpath = "//input[@type='password']"

    end = time.time() + timeout
    while time.time() < end:
        users = [e for e in driver.find_elements(By.XPATH, user_xpath) if e.is_displayed()]
        pws = [e for e in driver.find_elements(By.XPATH, pass_xpath) if e.is_displayed()]
        if users and pws:
            return users[0], pws[0]
        time.sleep(2)
    return None, None

def ocr_available():
    return shutil.which("tesseract") is not None

def ocr_guess_captcha(path):
    try:
        import sys as _s, os as _o
        _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
        from ddd_ocr import read_captcha
        r = read_captcha(path)
        if r:
            return r
    except Exception as _e:
        print(f"    [DDDD] import error: {type(_e).__name__}", flush=True)
    return _ocr_guess_old(path)

def _ocr_guess_old(path):
    """CGBSE_MARKSHEET.PY jaisa hi multi-threshold OCR -- alag darjon par
    saaf karke padhta hai, jo reading sabse zyada baar aaye wahi leta hai.
    OCR fail/unavailable ho to None (phir Telegram fallback hota hai)."""
    from collections import Counter
    from concurrent.futures import ThreadPoolExecutor
    if not ocr_available():
        return None
    try:
        from PIL import Image, ImageOps
    except Exception:
        return None

    from PIL import ImageFilter
    resample = getattr(Image, "Resampling", Image).BICUBIC
    thresholds = (85, 95, 105, 115, 125, 135, 145)
    psm_modes = (7, 8)
    jobs = [(t, p) for t in thresholds for p in psm_modes]

    def read_one(job):
        t, p = job
        b = g.point(lambda v: 255 if v > t else 0)
        b = b.filter(ImageFilter.MedianFilter(3))
        b = ImageOps.expand(b, border=30, fill=255)
        tmp = f"{path}.ocr{t}_{p}.png"
        b.save(tmp)
        out = subprocess.run(
            ["tesseract", tmp, "stdout", "--psm", str(p), "--oem", "1",
             "-c", "tessedit_char_whitelist=0123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz"],
            capture_output=True, text=True, timeout=30).stdout
        try:
            os.remove(tmp)
        except Exception:
            pass
        return re.sub(r"[^0-9A-Za-z]", "", out)

    try:
        g = Image.open(path).convert("L")
        g = g.resize((g.width * 4, g.height * 4), resample)
        with ThreadPoolExecutor(max_workers=6) as ex:
            reads = [r for r in ex.map(read_one, jobs) if r]
    except Exception as e:
        print(f"    [OCR] error: {type(e).__name__}: {e}")
        return None

    print(f"    [OCR] reads: {reads}")
    if not reads:
        return None
    # sabse common length wale reads lo, phir HAR position par alag vote
    # (poori-string match ke bajaye -- ek single read 100% sahi na ho
    # tab bhi position-wise majority se sahi jawab ban sakta hai)
    from collections import Counter as _C
    lens = _C(len(r) for r in reads)
    best_len = lens.most_common(1)[0][0]
    same_len = [r for r in reads if len(r) == best_len]
    result = "".join(_C(chars).most_common(1)[0][0] for chars in zip(*same_len))
    print(f"    [OCR] position-vote result: {result}")
    return result

def save_captcha_image(driver):
    from selenium.webdriver.common.by import By
    best = None
    try:
        for im in driver.find_elements(By.TAG_NAME, "img"):
            try:
                if not im.is_displayed():
                    continue
                w, h = im.size["width"], im.size["height"]
                if 60 <= w <= 400 and 20 <= h <= 150:
                    meta = ((im.get_attribute("src") or "")[:80] + (im.get_attribute("id") or "")
                            + (im.get_attribute("class") or "") + (im.get_attribute("alt") or "")).lower()
                    score = 2 if "captcha" in meta else 1
                    if best is None or score > best[0]:
                        best = (score, im, w, h)
            except Exception:
                continue
        if best:
            best[1].screenshot(CAPTCHA_IMG)
            print(f"    [CAPTCHA] element crop liya {best[2]}x{best[3]} score={best[0]}")
            return True
    except Exception as e:
        print(f"    [CAPTCHA] crop error: {type(e).__name__}")
    driver.save_screenshot(CAPTCHA_IMG)
    print("    [CAPTCHA] element nahi mila, poora page liya")
    return False

def headless_captcha_login(driver):
    """v3: CGBSE_MARKSHEET.PY jaisa OCR-first + Telegram-fallback captcha.
    1. Pehle script khud tesseract se 3 baar tak captcha padhne ki koshish
       karti hai (har fail par naya screenshot).
    2. OCR 3 baar me bhi nahi pad paayi (ya tesseract/Pillow missing) to
       usi Telegram channel par captcha ki photo bhejkar reply ka wait
       karti hai -- aap seedha channel mein type karke reply karo."""
    from selenium.webdriver.common.by import By
    OCR_MAX_TRIES = 5
    ocr_fails = 0
    for attempt in range(1, 4):
        time.sleep(2)
        save_captcha_image(driver)

        captcha = None
        # OCR hamesha KUCH na kuch guess de deti hai (kabhi bhi None nahi),
        # isliye purana Telegram-fallback kabhi trigger hi nahi hota tha.
        # Fix: aakhri (3rd) attempt guaranteed Telegram human-reply se.
        force_human = (attempt == 3)
        if not force_human and ocr_fails < OCR_MAX_TRIES:
            guess = ocr_guess_captcha(CAPTCHA_IMG)
            if guess:
                print(f"    [OCR] captcha khud padha: {guess}")
                bg_message(f"UDISE captcha (auto): {guess} | {USERNAME}")
                captcha = guess
            else:
                ocr_fails += 1
                print(f"    [OCR] padh nahi paaya ({ocr_fails}/{OCR_MAX_TRIES})")
        elif force_human:
            print("    [FORCE] aakhri attempt -- Telegram se poochte hain (OCR skip)")

        if captcha is None:
            # Telegram fallback -- wahi channel, photo bhejo reply ka wait karo
            last_id = tg_get_last_update_id()
            cap = f"UDISE login captcha | {USERNAME} | try {attempt}/3\nReply karo (seedha channel mein type karo):"
            tg_send_photo(CAPTCHA_IMG, caption=cap)
            print(f"    [WAIT] Captcha Telegram par bheja, channel mein reply ka wait...")
            text, _ = tg_wait_for_reply(last_id)
            if not text:
                print(f"    [!] Captcha reply nahi aaya (attempt {attempt}/3)")
                continue
            captcha = re.sub(r'[^A-Za-z0-9]', '', text).strip()

        box = driver.find_element(By.XPATH, f"//input[contains(translate(@placeholder,'{UPPER}','{LOWER}'),'captcha')]")
        box.clear()
        box.send_keys(captcha)
        driver.find_element(By.XPATH, "//button[contains(.,'Sign In') or contains(.,'Login')]").click()

        if logged_in(driver, 20):
            return True
        print(f"[!] Login nahi hua (attempt {attempt}/3). CAPTCHA galat ho sakta hai, naya screenshot le raha hu...")
        try:
            u, p = find_login_fields(driver, timeout=10)
            if u and p:
                u.clear(); u.send_keys(USERNAME)
                p.clear(); p.send_keys(PASSWORD)
        except Exception:
            pass
    return False

def login(driver):
    if not open_login_page(driver):
        print("\n[!] Login page tak nahi pahunch paya.")
        save_debug(driver)
        db_error(f"UDISE {USERNAME}: Login page tak nahi pahunch paya.")
        raise RuntimeError("Upar wali [DEBUG] lines mujhe bhejo.")

    try:
        WebDriverWait(driver, 60).until(
            lambda d: d.execute_script("return document.readyState") == "complete")
    except TimeoutException:
        pass
    time.sleep(4)

    user_box, pass_box = find_login_fields(driver)
    if not user_box or not pass_box:
        print("\n[!] Login ke boxes nahi mile.")
        save_debug(driver)
        db_error(f"UDISE {USERNAME}: Login ke boxes nahi mile.")
        raise RuntimeError("Upar wali [DEBUG] lines mujhe bhejo.")

    user_box.clear()
    user_box.send_keys(USERNAME)
    pass_box.clear()
    pass_box.send_keys(PASSWORD)

    if HEADLESS:
        ok = headless_captcha_login(driver)
    else:
        print("\n>>> Ab CAPTCHA khud bharo browser mein, aur 'Sign In' khud dabao.")
        print(">>> Script apne aap detect kar lega jab login ho jayega (max 5 min wait)...\n")
        ok = logged_in(driver, 300)

    if not ok:
        save_debug(driver, "udise_login_fail")
        db_error(f"UDISE {USERNAME}: Login fail ho gaya (captcha/credentials check karo).")
        raise RuntimeError("Login fail ho gaya. Dobara try karo.")
    print("Login ho gaya! Dashboard load ho raha hai...\n")
    time.sleep(6)
    close_popups(driver)

# ---------------------- NAVIGATION ----------------------
def go_to_students_list(driver, wait):
    # ---- Click 1: Students Module card ka 'Go'
    print("[NAV 1/3] 'Students Module' card ka 'Go' button dabaa raha hu...")
    if not click_card_go(driver, "students module", 60):
        raise RuntimeError("Students Module ka 'Go' button nahi mila.")
    time.sleep(6)
    switch_to_latest_tab(driver)
    print(f"[NAV 1/3] Ho gaya. URL: {driver.current_url}")

    # ---- Click 2: 'Go to 2026-27'
    print(f"[NAV 2/3] 'Go to {ACADEMIC_YEAR}' dabaa raha hu...")
    got = click_any_text(driver, [f"go to {ACADEMIC_YEAR}"], 40)
    if not got:
        raise RuntimeError(f"'Go to {ACADEMIC_YEAR}' nahi mila.")
    time.sleep(6)
    switch_to_latest_tab(driver)
    print(f"[NAV 2/3] Ho gaya. URL: {driver.current_url}")

    # Dashboard par 'School Information' popup aata hai -- band karo
    time.sleep(2)
    close_popups(driver)

    # ---- Click 3: List of All Students -> Active Students
    print("[NAV 3/3] 'Active Students' dhundh raha hu...")
    if not find_exact(driver, "Active Students"):
        # submenu band hai, to pehle parent menu kholo
        print("[NAV 3/3] Submenu band hai, 'List of All Students' khol raha hu...")
        if not click_exact_text(driver, "List of All Students", 40):
            raise RuntimeError("'List of All Students' left menu mein nahi mila.")
        time.sleep(2)
        close_popups(driver)

    if not click_exact_text(driver, "Active Students", 20):
        raise RuntimeError("'Active Students' submenu nahi mila.")
    print("[NAV 3/3] 'Active Students' click ho gaya, Class dropdown ka wait...")

    end = time.time() + 30
    while time.time() < end and not class_select_present(driver):
        close_popups(driver, rounds=1)
        time.sleep(1)

    switch_to_latest_tab(driver)
    if not class_select_present(driver):
        describe_selects(driver)
        print_visible_texts(driver)
        raise RuntimeError("Active Students page par Class dropdown nahi mila (upar [DEBUG] dekho).")
    print(f"[NAV] Students list page ready. URL: {driver.current_url}\n")

# ---------------------- DATA EXTRACTION ----------------------
def extract_kv_table(driver):
    data = {}
    rows = driver.find_elements(By.XPATH, "//table//tr")
    for row in rows:
        cells = row.find_elements(By.TAG_NAME, "td")
        if len(cells) >= 2:
            label = cells[-2].text.strip()
            value = cells[-1].text.strip()
            if label:
                data[label] = value
    return data

def extract_table_headers(driver):
    """'List of All Students' table ke column headers (Option A: naya inline tarika)."""
    try:
        head_rows = driver.find_elements(By.XPATH, "//table//thead//tr")
        if not head_rows:
            return []
        cells = head_rows[-1].find_elements(By.XPATH, "./th | ./td")
        return [c.text.strip() or f"col_{i}" for i, c in enumerate(cells)]
    except Exception:
        return []

def extract_row_data_inline(row, headers):
    """Row ke <td> cells header names se map karo -- click/popup ki zaroorat nahi
    (UDISE+ ka 'List of All Students' page ab poori detail usi table me deta hai)."""
    try:
        cells = row.find_elements(By.TAG_NAME, "td")
    except Exception:
        return {}
    data = {}
    for i, c in enumerate(cells):
        key = headers[i] if i < len(headers) else f"col_{i}"
        try:
            data[key] = c.text.strip()
        except Exception:
            data[key] = ""
    return data

def extract_table_headers(driver):
    """'List of All Students' table ke column headers (Option A: naya inline tarika)."""
    try:
        head_rows = driver.find_elements(By.XPATH, "//table//thead//tr")
        if not head_rows:
            return []
        cells = head_rows[-1].find_elements(By.XPATH, "./th | ./td")
        return [c.text.strip() or f"col_{i}" for i, c in enumerate(cells)]
    except Exception:
        return []

def extract_row_data_inline(row, headers):
    """Row ke <td> cells header names se map karo -- click/popup ki zaroorat nahi
    (UDISE+ ka 'List of All Students' page ab poori detail usi table me deta hai)."""
    try:
        cells = row.find_elements(By.TAG_NAME, "td")
    except Exception:
        return {}
    data = {}
    for i, c in enumerate(cells):
        key = headers[i] if i < len(headers) else f"col_{i}"
        try:
            data[key] = c.text.strip()
        except Exception:
            data[key] = ""
    return data

def _dump_row(driver, row):
    """Pehle 3 fail par row ki SCREENSHOT DB/owner bot ko bhejo (channel par nahi, text nahi)."""
    n = getattr(_dump_row, "n", 0)
    if n >= 3:
        return
    _dump_row.n = n + 1
    try:
        _p = f"{_OUT_DIR}/udise_diag_{n}.png"
        driver.save_screenshot(_p)
    except Exception as e:
        print(f"    [UDISE-DIAG] screenshot nahi le paye: {type(e).__name__}: {str(e)[:120]}")
        return
    caption = "UDISE row-detail stuck (debug)\nURL: ..." + driver.current_url[-80:]
    sent = False
    # Option A: DB/owner bot ko bhejo
    if DB_BOT_TOKEN and OWNER_CHAT_ID:
        try:
            with open(_p, "rb") as _f:
                r = requests.post(f"{DB_API}/sendPhoto",
                                  data={"chat_id": OWNER_CHAT_ID, "caption": caption},
                                  files={"photo": _f}, timeout=60).json()
            sent = bool(r.get("ok"))
        except Exception:
            sent = False
    # Option B: DB bot na ho/fail ho to apne bot ke DM me (channel me nahi)
    if not sent:
        try:
            with open(_p, "rb") as _f:
                requests.post(f"{TG_API}/sendPhoto",
                              data={"chat_id": OWNER_CHAT_ID or CHANNEL_ID, "caption": caption},
                              files={"photo": _f}, timeout=60)
        except Exception:
            pass
    print(f"    [UDISE-DIAG] debug screenshot bheja (DB bot={'ok' if sent else 'fallback'})")

def open_student_detail(driver, row, per_try=25):
    """Row ke last cell ke har clickable ko (aakhri se pehle tak) dabake dekho ki 'General Information'
    khula ya nahi; nahi to agla. Sab fail ho to False."""
    xp = (".//td[last()]//a | .//td[last()]//button | .//td[last()]//i | "
          ".//td[last()]//img | .//td[last()]//*[@onclick]")
    cands = row.find_elements(By.XPATH, xp)[::-1] + row.find_elements(By.XPATH, ".//td//a | .//td//button")
    print(f"    [UDISE-DIAG] row me {len(cands)} clickable candidate mile")
    try:
        base = driver.current_window_handle
        base_n = len(driver.window_handles)
    except Exception:
        base, base_n = None, 1
    seen = set()
    for el in cands:
        if el.id in seen:
            continue
        seen.add(el.id)
        try:
            click_el(driver, el)
        except Exception:
            continue
        try:
            if len(driver.window_handles) > base_n:
                switch_to_latest_tab(driver)
            WebDriverWait(driver, per_try).until(
                EC.presence_of_element_located((By.XPATH, "//*[contains(text(),'General Information')]")))
            return True
        except Exception:
            try:
                if base and len(driver.window_handles) > base_n:
                    driver.close()
                    driver.switch_to.window(base)
            except Exception:
                pass
    _dump_row(driver, row)
    return False

def process_one_student_row(driver, wait, row_index, class_name, section_name, headers=None):
    try:
        rows = driver.find_elements(By.XPATH, "//table//tbody/tr")
        if row_index >= len(rows):
            # v9.2: list abhi choti dikh rahi ho sakti hai (lazy-load/pagination
            # poori load nahi hui) -- chup-chaap False dene se pehle scroll+wait
            # karke ek baar aur try karo.
            try:
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            except Exception:
                pass
            time.sleep(1.5)
            rows = driver.find_elements(By.XPATH, "//table//tbody/tr")
        if row_index >= len(rows):
            print(f"    [SKIP] Row {row_index+1}: table me sirf {len(rows)} rows hain "
                  f"(scroll+wait ke baad bhi) -- last-pass me dobara try hoga")
            return False
        row = rows[row_index]
        name_cell_text = row.text.strip()[:60]

        # Option A (primary): row ka data seedha table se nikaalo -- koi click/popup
        # zaroori nahi (isi wajah se pehle hamesha timeout hota tha).
        student_data = extract_row_data_inline(row, headers or [])
        has_real_data = any(v for k, v in student_data.items() if k not in ("Class", "Section"))

        if not has_real_data:
            # Option B (fallback): purana click-into-detail tarika.
            if not open_student_detail(driver, row):
                raise TimeoutException("na inline data mila na detail page khula")
            time.sleep(1)
            student_data = extract_kv_table(driver)
            try:
                driver.find_element(By.XPATH, "//*[contains(text(),'Back to Student Dashboard')]").click()
            except NoSuchElementException:
                driver.back()
            time.sleep(2)
            close_popups(driver, rounds=2)

        student_data['Class'] = class_name
        student_data['Section'] = section_name
        student_data['_row_snippet'] = name_cell_text
        all_students_data.append(student_data)
        print(f"    [{class_name}-{section_name}] Row {row_index+1}: {name_cell_text[:30]} -- saved")
        return True
    except Exception as e:
        try:
            _u = driver.current_url[-90:]
        except Exception:
            _u = "driver dead"
        print(f"    [ERROR] Row {row_index}: {type(e).__name__} | url=...{_u} | {str(e)[:120]}")
        _n = getattr(process_one_student_row, "shots", 0)
        if _n < 3:
            process_one_student_row.shots = _n + 1
            try:
                _p = f"{_OUT_DIR}/udise_rowfail_{_n}.png"
                driver.save_screenshot(_p)
                caption = f"UDISE row fail {class_name}-{section_name} row {row_index+1}: {type(e).__name__} | tabs={len(driver.window_handles)}"
                sent = False
                # Option A: error screenshot DB/owner bot ko -- channel par error nahi jana chahiye
                if DB_BOT_TOKEN and OWNER_CHAT_ID:
                    try:
                        with open(_p, "rb") as _f:
                            r = requests.post(f"{DB_API}/sendPhoto",
                                              data={"chat_id": OWNER_CHAT_ID, "caption": caption},
                                              files={"photo": _f}, timeout=60).json()
                        sent = bool(r.get("ok"))
                    except Exception:
                        sent = False
                # Option B: DB bot na ho/fail ho to apne bot ke DM me (channel me nahi)
                if not sent:
                    try:
                        with open(_p, "rb") as _f:
                            requests.post(f"{TG_API}/sendPhoto",
                                          data={"chat_id": OWNER_CHAT_ID or CHANNEL_ID, "caption": caption},
                                          files={"photo": _f}, timeout=60)
                    except Exception:
                        pass
            except Exception:
                pass
        try:
            driver.back()
            time.sleep(2)
        except Exception:
            pass
        return False

def process_one_row_with_retry(driver, wait, idx, class_name, section_name, timer, headers=None, max_tries=5):
    """Har row par 3 try. 3 ke baad bhi fail ho to False (caller last-pass
    queue me daal dega), lekin yahin pe ruk kar time waste nahi karta."""
    t0 = time.time()
    for attempt in range(1, max_tries + 1):
        ensure_selection(driver, class_name, section_name)
        ok = process_one_student_row(driver, wait, idx, class_name, section_name, headers)
        if ok:
            timer.record(f"{class_name}-{section_name}-row{idx}", time.time() - t0)
            return True
        print(f"    [RETRY] {class_name}-{section_name} row {idx+1}: try {attempt}/{max_tries} fail")
    timer.record(f"{class_name}-{section_name}-row{idx}", time.time() - t0)
    return False

def process_current_class_section(driver, wait, class_name, section_name, timer, last_pass_queue):
    try:
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, "//table//tbody/tr")))
    except TimeoutException:
        print(f"  [{class_name}-{section_name}] Koi student nahi mila / khali section.")
        return

    rows = driver.find_elements(By.XPATH, "//table//tbody/tr")
    total = len(rows)
    if total == 1 and re.search(r"no (data|record)", rows[0].text.lower()):
        print(f"  [{class_name}-{section_name}] Khali section, skip.")
        return
    print(f"  [{class_name}-{section_name}] Total students: {total}")

    headers = extract_table_headers(driver)

    def _row_worker(idx):
        ok = process_one_row_with_retry(driver, wait, idx, class_name, section_name, timer, headers)
        if not ok:
            last_pass_queue.append((class_name, section_name, idx))
        if (idx + 1) % 10 == 0 or idx + 1 == total:
            print(f"    [TIME] {timer.summary(total)}")
        return ok

    retry_then_sample(list(range(total)), _row_worker)

def save_to_excel(data_list):
    import openpyxl
    if not data_list:
        return
    all_keys = []
    for d in data_list:
        for k in d.keys():
            if k not in all_keys:
                all_keys.append(k)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(all_keys)
    for d in data_list:
        ws.append([d.get(k, "") for k in all_keys])
    wb.save(OUTPUT_EXCEL)
    print(f"    [SAVED] Excel updated: {len(data_list)} rows so far -> {OUTPUT_EXCEL}")

def run_for_school(school):
    set_school_context(school)
    print(f"\n{'='*60}\n[SCHOOL] {school['label']} (UDISE: {USERNAME})\n{'='*60}")
    timer = Timer()
    last_pass_queue = []   # (class_name, section_name, row_index) jo 3 try me fail hue
    driver = make_driver()
    wait = WebDriverWait(driver, 40)

    try:
        login(driver)
        go_to_students_list(driver, wait)

        class_el = find_select(driver, "class")
        class_options = real_options(class_el)
        print(f"Classes mile: {class_options}\n")

        for class_name in class_options:
            select_option(driver, "class", class_name)
            time.sleep(2)

            sec_el = find_select(driver, "section")
            section_options = real_options(sec_el) if sec_el is not None else ["A"]
            print(f"Class {class_name} -> Sections: {section_options}")

            for section_name in section_options:
                try:
                    if find_select(driver, "section") is not None:
                        select_option(driver, "section", section_name)
                    time.sleep(2)
                except Exception as e:
                    print(f"  [SKIP] Section {section_name}: {e}")
                    continue

                process_current_class_section(driver, wait, class_name, section_name, timer, last_pass_queue)
                save_to_excel(all_students_data)

        # ---- FINAL LAST-RESORT PASS (3-try ke baad bhi fail hue rows) ----
        if last_pass_queue:
            print(f"\n[LAST PASS] {school['label']}: {len(last_pass_queue)} rows ka final attempt...")
            still_failed = []
            for class_name, section_name, idx in last_pass_queue:
                try:
                    select_option(driver, "class", class_name)
                    time.sleep(2)
                    if find_select(driver, "section") is not None:
                        select_option(driver, "section", section_name)
                        time.sleep(2)
                    ok = process_one_student_row(driver, wait, idx, class_name, section_name, extract_table_headers(driver))
                except Exception:
                    ok = False
                if not ok:
                    still_failed.append(f"{class_name}-{section_name}-row{idx+1}")
            if still_failed:
                db_error(f"UDISE {school['label']}: in rows me baar-baar dikkat ({len(still_failed)}): "
                           + ", ".join(still_failed[:30]))
            save_to_excel(all_students_data)

    except Exception as e:
        print(f"\n[!] ERROR: {type(e).__name__}: {str(e)[:300]}")
        save_debug(driver, f"udise_error_{school['output_suffix']}")
        print_visible_texts(driver)
        db_error(f"UDISE {school['label']}: ERROR -- {type(e).__name__}: {str(e)[:200]}")
        raise
    finally:
        save_to_excel(all_students_data)
        driver.quit()
        print(f"\n[{school['label']}] Final total students saved: {len(all_students_data)}")
        print(f"[{school['label']}] {timer.summary()}")

def retry_then_sample(items, worker, max_seq_retries=5, sample_size=10):
    """
    items: list of cheezein
    worker(item) -> True (ho gaya) / False (fail)
    Same point par max_seq_retries baar lagatar fail ho to sample_size
    random items test karo. Sample me bhi sab fail -> site down/blocked
    maan ke process rok do. Kam se kam ek sample pass -> normal resume.
    """
    import random
    i = 0
    fail_streak = 0
    n = len(items)
    while i < n:
        ok = False
        try:
            ok = worker(items[i])
        except Exception as e:
            print(f"[retry_then_sample] item {items[i]} error: {type(e).__name__}: {e}")
        if ok:
            fail_streak = 0
            i += 1
            continue
        fail_streak += 1
        if fail_streak < max_seq_retries:
            time.sleep(2)
            continue
        print(f"[retry_then_sample] {max_seq_retries}x fail -> {sample_size} random sample test")
        pool = items[i:] if len(items[i:]) > sample_size else items
        sample = random.sample(pool, min(sample_size, len(pool)))
        sample_ok = sum(1 for s in sample if _safe_worker(worker, s))
        if sample_ok == 0:
            print("[retry_then_sample] sample me bhi kuch nahi mila -> ruk rahe hain (site down/blocked)")
            return False
        fail_streak = 0
        i += 1
    return True


def _safe_worker(worker, item):
    try:
        return worker(item)
    except Exception:
        return False


def main():
    active_schools = [s for s in SCHOOLS if s.get("username")]
    if not active_schools:
        print("Koi school configure nahi hai. SCHOOLS list me kam se kam ek ke username/password daalo.")
        return
    print(f"Total schools configured aur active: {len(active_schools)} / {len(SCHOOLS)} slots")
    for school in active_schools:
        try:
            run_for_school(school)
        except Exception as e:
            print(f"[!] {school['label']} fail ho gaya ({type(e).__name__}), agle school par badhte hain...")
            db_error(f"UDISE {school['label']}: fail ho gaya ({type(e).__name__}): {str(e)[:300]}")
            continue
    print("\nSaare schools process ho gaye.")
    import common.jobdone
    common.jobdone.mark()

if __name__ == "__main__":
    main()
