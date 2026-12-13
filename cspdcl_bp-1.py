#!/usr/bin/env python3
import sys as _sy, os as _os
_sy.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import botstats as _st
"""
CSPDCL RTGS/NEFT BP Number checker -> Telegram screenshot   -- v2 (fast)
Flow: web.cspdcl.co.in -> scroll -> "RTGS/NEFT Payment" card click -> BP number daalo
      -> Submit -> modal ka screenshot Telegram channel par -> Close -> agla BP number
BP numbers: Download/bp_numbers.txt (ek line = ek number, 7 ya 10 digit)
Resume: Download/cspdcl_progress.txt

v2 me kya badla (purana logic/selectors bilkul same rakhe gaye hain):
 1. SPEED: images disable (modal sirf text hai, image load ki zaroorat nahi),
    page_load_strategy already "eager" tha, extra chrome flags (background
    throttling off/extensions off) jo Chromium ko halka karte hain, aur
    blind time.sleep() values ghatkar jahan possible tha wahan condition-wait
    use kiya (poll chhota, overall wait zyada efficient).
 2. TIME TRACKING: har BP number par kitna time laga aur total/average/max
   time -- sab seconds + minutes + hours teeno me PROGRESS line ke saath aur
   end-of-run summary me print + Telegram par bhejta hai.
 3. RETRY SYSTEM (ek jaisa sabhi 5 scripts me): har BP par 3 try. 3 try ke
    baad bhi fail ho to turant skip NAHI karte -- use "last-pass queue" me
    daal dete hain aur baaki saare BP numbers nipta ke sabse last me un
    saare failed numbers ko ek final attempt dete hain.
 4. IMAGE QUALITY: screenshot ab 2x device-scale-factor par liya jaata hai
    (sharper/zoom-in karne par bhi clear), window height bhi pehle jaisa
    hi dynamically modal ki height ke hisaab se badhta hai.
 5. MULTI-BOT READY: do alag Telegram bot token slots reserved (abhi dono
    khali/same rakhe ja sakte hain -- Termux me single bot hi chalega,
    lekin Oracle/24x7 setup me is script ko 2 bots me baatne ke liye jagah
    pehle se rakh di gayi hai).
"""
import os, time, requests
import common.tgshim  # noqa

DOWNLOAD_DIR = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + ""

# ---------------------------------------------------------------
# MULTI-BOT SLOTS (future 10-bot / 24x7 Oracle setup ke liye jagah)
# Abhi dono slot khali hain to niche wala fallback bot_token.txt
# use hota hai -- jab aap bot banao, bas yahan token daal dena,
# baaki code me kuch badalne ki zaroorat nahi.
# ---------------------------------------------------------------
CSPDCL10_BOT_TOKEN = os.environ.get("CSPDCL10_BOT_TOKEN", "")
CSPDCL7_BOT_TOKEN  = os.environ.get("CSPDCL7_BOT_TOKEN", "")
BOT_TOKEN  = CSPDCL10_BOT_TOKEN or CSPDCL7_BOT_TOKEN or "dummy"  # default -- asli per-number split agle patch me TG_API call-sites par


def tg_api_for_account(acc_no):
    """CSPDCL digit-split: 10-digit account number = apna bot, 7-digit = dusra bot."""
    digits = len(str(acc_no).strip())
    tok = CSPDCL10_BOT_TOKEN if digits >= 10 else CSPDCL7_BOT_TOKEN
    tok = tok or BOT_TOKEN
    return f"https://api.telegram.org/bot{tok}"
CHANNEL_ID = "-1003928893886"

BP_FILE       = os.path.join(DOWNLOAD_DIR, "bp_numbers.txt")
PROGRESS_FILE = os.path.join(DOWNLOAD_DIR, "cspdcl_progress.txt")
SHOTS_DIR     = os.path.join(DOWNLOAD_DIR, "cspdcl_results")
TIME_LOG      = os.path.join(DOWNLOAD_DIR, "cspdcl_time_log.txt")
os.makedirs(SHOTS_DIR, exist_ok=True)

URL          = "https://web.cspdcl.co.in/"
CHROMIUM_BIN = (__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium-browser") or __import__("shutil").which("chromium"))
CHROMEDRIVER = (__import__("shutil").which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver")
TG_API       = f"https://api.telegram.org/bot{BOT_TOKEN}"
import sys as _s, os as _o
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
from rotator import Rotator
ROT = Rotator(10)


INDIA_PROXY = __import__("os").environ.get("INDIA_PROXY", "").strip()   # jaise http://1.2.3.4:8080 ya socks5://1.2.3.4:1080
MAX_TRIES_PER_BP = 5

# Site ke selectors (snapshot se liye) -- UNCHANGED
CARD_XPATH   = "//a[contains(@class,'payment-card')][.//h6[contains(.,'RTGS')]]"
INPUT_CSS    = "input[placeholder*='7 or 10']"
SUBMIT_XPATH = "//button[normalize-space()='Submit']"
CLOSE_XPATH  = "//button[normalize-space()='Close']"
MODAL_CSS    = ".modal-content, .modal-dialog, [role='dialog']"


# =====================================================
# TIME HELPERS (sec / min / hour -- teeno dikhane ke liye)
# =====================================================
def fmt_duration(seconds):
    seconds = max(0, seconds)
    h = seconds / 3600
    m = seconds / 60
    return f"{seconds:.1f}s / {m:.2f}min / {h:.3f}hr"


class Timer:
    """Pura run + har BP ka time record karta hai, aur max/avg nikalta hai."""
    def __init__(self):
        self.run_start = time.time()
        self.per_bp = []   # list of (bp, seconds)

    def start_bp(self):
        return time.time()

    def end_bp(self, bp, t0):
        dt = time.time() - t0
        self.per_bp.append((bp, dt))
        return dt

    def summary(self, total_count):
        elapsed = time.time() - self.run_start
        done = len(self.per_bp)
        avg = (sum(d for _, d in self.per_bp) / done) if done else 0
        mx = max((d for _, d in self.per_bp), default=0)
        remaining = total_count - done
        eta = remaining * avg
        return (
            f"Time so far: {fmt_duration(elapsed)}\n"
            f"Per-BP avg: {fmt_duration(avg)} | Max seen: {fmt_duration(mx)}\n"
            f"Estimated remaining ({remaining} left): {fmt_duration(eta)}"
        )

    def log_line(self, bp, dt, status):
        line = f"{bp}: {dt:.1f}s ({fmt_duration(dt)}) -> {status}\n"
        with open(TIME_LOG, "a") as f:
            f.write(line)


# ---------- Telegram ----------
def tg_photo(path, caption, retries=5, bp=None):
    _st.ev("cspdcl", caption, "file")
    api = tg_api_for_account(bp) if bp is not None else TG_API
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = requests.post(f"{api}/sendPhoto",
                                  data={"chat_id": CHANNEL_ID, "caption": caption},
                                  files={"photo": f}, timeout=60).json()
            if r.get("ok"):
                return True
            print("   [TG]", r.get("description"))
        except Exception as e:
            print("   [TG]", type(e).__name__)
        time.sleep(3)
    return False

def site_reachable():
    px = {"http": INDIA_PROXY, "https": INDIA_PROXY} if INDIA_PROXY else None
    for i in range(3):
        try:
            r = requests.get(URL, timeout=25, proxies=px, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code < 500:
                return True
        except Exception as e:
            print(f"   [NET try {i+1}/3] {type(e).__name__}")
        time.sleep(4)
    return False

DB_BOT_TOKEN  = os.environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "")
DB_API        = f"https://api.telegram.org/bot{DB_BOT_TOKEN}"

def tg_msg(text):
    """Text status/error -- channel par NAHI (channel sirf files). Apne bot
    ko DM hota hai, aur ek copy DB/owner bot ko bhi (consolidated feed)."""
    _st.ev("cspdcl", text, "msg")
    try:
        requests.post(f"{TG_API}/sendMessage",
                      data={"chat_id": OWNER_CHAT_ID or CHANNEL_ID, "text": text}, timeout=30)
    except Exception:
        pass
    if DB_BOT_TOKEN and OWNER_CHAT_ID:
        try:
            requests.post(f"{DB_API}/sendMessage",
                          data={"chat_id": OWNER_CHAT_ID, "text": text}, timeout=30)
        except Exception:
            pass


# ---------- Progress ----------
def load_done():
    if not os.path.exists(PROGRESS_FILE):
        return set()
    return {l.split(":")[0].strip() for l in open(PROGRESS_FILE) if ":" in l}

def save_done(bp, status):
    with open(PROGRESS_FILE, "a") as f:
        f.write(f"{bp}:{status}\n")


# ---------- Browser ----------
def make_driver():
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    o = webdriver.ChromeOptions()
    o.binary_location = CHROMIUM_BIN
    if INDIA_PROXY:
        o.add_argument(f"--proxy-server={INDIA_PROXY}")
    for a in [
        "--no-sandbox", "--disable-dev-shm-usage", "--headless=new",
        "--disable-gpu", "--window-size=1280,1800",
        "--remote-debugging-port=9223",
        # ---- v2 speed flags ----
        "--blink-settings=imagesEnabled=false",   # modal text-based hai, images ki zaroorat nahi
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
        "--disable-default-apps",
        "--disable-sync",
        "--metrics-recording-only",
        "--mute-audio",
        "--no-first-run",
        "--force-device-scale-factor=2",          # v2 image quality: sharper screenshot
    ]:
        o.add_argument(a)
    o.page_load_strategy = "eager"
    d = webdriver.Chrome(service=Service(CHROMEDRIVER), options=o)
    d.set_page_load_timeout(60)
    return d

def js_click(d, el):
    d.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    time.sleep(0.2)   # v2: 0.4 -> 0.2 (render ke liye itna kaafi hai)
    try:
        el.click()
    except Exception:
        d.execute_script("arguments[0].click();", el)

def open_modal(d, wait):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    d.get(URL)
    try:
        from selenium.webdriver.common.by import By
        for sel in ["button.btn-close", "[aria-label='Close']", ".modal .close", "button.close"]:
            els = d.find_elements(By.CSS_SELECTOR, sel)
            for e in els:
                if e.is_displayed():
                    e.click()
                    time.sleep(0.5)
    except Exception:
        pass
    # neeche scroll karke "Bill Payment Services" wala card dhundo
    card = wait.until(EC.presence_of_element_located((By.XPATH, CARD_XPATH)))
    js_click(d, card)
    return wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, INPUT_CSS)))

def modal_text(d):
    from selenium.webdriver.common.by import By
    try:
        els = [e for e in d.find_elements(By.CSS_SELECTOR, MODAL_CSS) if e.is_displayed()]
        return els[-1].text if els else ""
    except Exception:
        return ""

def wait_result(d, before, timeout=20):
    """Submit ke baad modal ka text badalne + stable hone tak ruko"""
    end = time.time() + timeout
    last, stable_since = None, time.time()
    while time.time() < end:
        t = modal_text(d)
        if t != before and t.strip():
            if t == last:
                if time.time() - stable_since > 1.0:   # v2: 1.5 -> 1.0
                    return t
            else:
                last, stable_since = t, time.time()
        time.sleep(0.2)   # v2: 0.3 -> 0.2 poll
    return modal_text(d)

def shot_modal(d, path):
    from selenium.webdriver.common.by import By
    try:
        els = [e for e in d.find_elements(By.CSS_SELECTOR, MODAL_CSS) if e.is_displayed()]
        if els:
            d.execute_script("arguments[0].scrollIntoView({block:'start'});", els[-1])
            h = d.execute_script("return arguments[0].scrollHeight;", els[-1])
            d.set_window_size(1280, max(1800, int(h) + 300))
            time.sleep(0.4)   # v2: 0.5 -> 0.4
            els[-1].screenshot(path)
            return
    except Exception:
        pass
    d.save_screenshot(path)

def process(d, wait, bp):
    from selenium.webdriver.common.by import By
    box = open_modal(d, wait)
    time.sleep(0.3)   # v2: 0.5 -> 0.3
    box.clear()
    box.send_keys(bp)
    before = modal_text(d)
    btn = d.find_element(By.XPATH, SUBMIT_XPATH)
    js_click(d, btn)
    text = wait_result(d, before)
    path = os.path.join(SHOTS_DIR, f"{bp}.png")
    shot_modal(d, path)
    ok = tg_photo(path, f"BP {bp}", bp=bp)
    if ok:
        try:
            os.remove(path)
        except Exception:
            pass
    try:
        js_click(d, d.find_element(By.XPATH, CLOSE_XPATH))
    except Exception:
        pass
    status = "FOUND" if "Registration Details" in text else "OTHER"
    return ok, status, text


def run_one_bp(d, wait, bp, timer, max_tries=MAX_TRIES_PER_BP):
    """3 try karta hai; return (success, status). Timing bhi record karta hai."""
    t0 = timer.start_bp()
    for attempt in range(1, max_tries + 1):
        try:
            ok, status, text = process(d, wait, bp)
            if ok:
                dt = timer.end_bp(bp, t0)
                save_done(bp, status)
                timer.log_line(bp, dt, status)
                print(f"   {status} -> Telegram par bheja ({fmt_duration(dt)})")
                return True, status
            print(f"   [try {attempt}/{max_tries}] Telegram upload fail, dobara...")
        except Exception as e:
            print(f"   [ERROR try {attempt}/{max_tries}] {type(e).__name__}: {str(e)[:150]}")
            time.sleep(4)
    dt = timer.end_bp(bp, t0)
    timer.log_line(bp, dt, "FAILED_3_TRY")
    return False, "FAILED_3_TRY"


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


def iter_bp_chunks(done, chunk_size):
    """BP_FILE (1.1 crore lines) ko ek saath memory mein load karne ke
    bajaye chunks mein padhte hain -- low-RAM phone (Termux) par crash na
    ho. Ek waqt par sirf ek chunk hi RAM mein rehta hai."""
    chunk = []
    with open(BP_FILE) as f:
        for line in f:
            bp = line.strip()
            if not bp or bp in done:
                continue
            chunk.append(bp)
            if len(chunk) >= chunk_size:
                yield chunk
                chunk = []
    if chunk:
        yield chunk


def main():
    import datetime
    if not os.path.exists(BP_FILE) or os.path.getsize(BP_FILE) < 1000:
        print("[GEN] BP list file-based nahi mili, 1.1 crore numbers generate kar rahe hain...")
        with open(BP_FILE, "w") as f:
            for i in range(1000000):
                f.write(f"1223{str(i).zfill(6)}\n")
            for i in range(10000000):
                f.write(f"{str(i).zfill(7)}\n")
        print("[GEN] Done: 1,10,00,000 BP numbers likhi gayi.")

    done = load_done()
    CHUNK_SIZE = int(os.environ.get("CSPDCL_CHUNK_SIZE", "2000"))
    print(f"[CHUNK] {CHUNK_SIZE} BP ke chunks mein process hoga (chalu RAM bachane ke liye)")

    if not site_reachable():
        where = "INDIA_PROXY ke saath" if INDIA_PROXY else "bina INDIA_PROXY ke"
        msg = (f"CSPDCL site {where} nahi khul rahi (shayad India ke bahar ka IP block hai). "
               "GitHub secret INDIA_PROXY me Indian proxy daalo, ya ye bot Termux (phone) par chalao.")
        print(msg); tg_msg(msg)
        raise SystemExit(2)

    from selenium.webdriver.support.ui import WebDriverWait
    d = make_driver()
    wait = WebDriverWait(d, 25)
    timer = Timer()
    last_pass_queue = []   # 3-try ke baad bhi fail -> yahan daalo, sabse last me ek aur try
    BP_COUNT = [0]
    RESTART_EVERY = int(os.environ.get("CSPDCL_RESTART_EVERY", "250"))
    processed_any = False

    def _maybe_restart():
        nonlocal d, wait
        if BP_COUNT[0] and BP_COUNT[0] % RESTART_EVERY == 0:
            print(f"    [RESTART] {RESTART_EVERY} BP ho gaye -- Chrome memory bachane "
                  f"ke liye naya browser shuru kar rahe hain")
            try:
                d.quit()
            except Exception:
                pass
            d = make_driver()
            wait = WebDriverWait(d, 25)

    try:
        for chunk in iter_bp_chunks(done, CHUNK_SIZE):
            processed_any = True
            total_todo = len(chunk)
            print(f"\n[CHUNK] naya batch: {total_todo} BP numbers")

            def _bp_worker(entry):
                idx, bp = entry
                print(f"[{idx}/{total_todo}] {bp}")
                ok, status = run_one_bp(d, wait, bp, timer)
                if not ok:
                    last_pass_queue.append(bp)
                BP_COUNT[0] += 1
                _maybe_restart()
                if idx % 10 == 0 or idx == total_todo:
                    print(timer.summary(total_todo))
                return ok

            site_down = retry_then_sample(list(enumerate(chunk, 1)), _bp_worker) is False
            if site_down:
                tg_msg("CSPDCL: site down/blocked detect hua, ye run yahin rok rahe hain (agla scheduled run dobara try karega).")
                return

        if not processed_any:
            import common.jobdone
            common.jobdone.mark()
            return

        # ---- FINAL LAST-RESORT PASS ----
        if last_pass_queue:
            print(f"\n[LAST PASS] {len(last_pass_queue)} BP numbers ka final attempt...")
            tg_msg(f"Last-pass: {len(last_pass_queue)} BP number dobara final try ho rahe hain.")
            still_failed = []
            for bp in last_pass_queue:
                ok, status = run_one_bp(d, wait, bp, timer, max_tries=1)
                if not ok:
                    still_failed.append(bp)
            if still_failed:
                tg_msg("In BP numbers me baar baar dikkat aa rahi hai (skip): " + ", ".join(still_failed))

        print("\n" + timer.summary(BP_COUNT[0]))
        tg_msg("Saare BP numbers ho gaye.\n" + timer.summary(BP_COUNT[0]))
        print("Pura ho gaya.")
        remaining = any(True for _ in iter_bp_chunks(load_done(), 1))
        if not remaining:
            import common.jobdone
            common.jobdone.mark()
    finally:
        try:
            d.quit()
        except Exception:
            pass

if __name__ == "__main__":
    main()
