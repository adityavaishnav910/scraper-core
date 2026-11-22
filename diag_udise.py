import os, subprocess, tempfile, shutil, requests

def sh(c):
    try:
        r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=60)
        return (r.stdout + r.stderr).strip()
    except Exception as e:
        return f"cmd fail: {e}"

print("== VERSIONS ==")
for c in ["which google-chrome chromium-browser chromium chromedriver",
          "google-chrome --version", "chromedriver --version",
          "python3 --version", "pip show selenium | head -2",
          "free -m", "df -h /dev/shm /tmp", "nproc",
          "env | grep -i chrome"]:
    print("$", c)
    print(sh(c))

print("\n== ENV CHECK (sirf length) ==")
for k in sorted(os.environ):
    if k.startswith(("UDISE_", "BOT", "DB_BOT", "OWNER", "CHANNEL")):
        print(k, "len=", len(os.environ[k]))

print("\n== UDISE SITE REACHABLE? ==")
for u in ["https://auth.udiseplus.gov.in", "https://udiseplus.gov.in"]:
    try:
        r = requests.get(u, timeout=25)
        print(u, "status", r.status_code)
    except Exception as e:
        print(u, "FAIL", type(e).__name__, str(e)[:200])

print("\n== CHROME START TESTS ==")
from selenium import webdriver
from selenium.webdriver.chrome.service import Service

CB = shutil.which("google-chrome") or shutil.which("chromium-browser") or shutil.which("chromium")
CD = shutil.which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver"
BASE = ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
        "--disable-gpu", "--in-process-gpu", "--window-size=1280,1000"]

def attempt(name, flags, profile=True, service=True):
    o = webdriver.ChromeOptions()
    o.binary_location = CB
    for f in flags:
        o.add_argument(f)
    if profile:
        o.add_argument("--user-data-dir=" + tempfile.mkdtemp(prefix="d_"))
    try:
        d = webdriver.Chrome(service=Service(CD), options=o) if service else webdriver.Chrome(options=o)
        d.set_page_load_timeout(40)
        try:
            d.get("https://auth.udiseplus.gov.in")
            print(name, "OK title=", d.title[:60])
        except Exception as e:
            print(name, "OK-start but page FAIL", type(e).__name__, str(e)[:200])
        d.quit()
    except Exception as e:
        print(name, "FAIL", type(e).__name__, str(e)[:1200])

attempt("A exact-udise-options", BASE)
attempt("B no in-process-gpu", [f for f in BASE if f != "--in-process-gpu"])
attempt("C no user-data-dir", BASE, profile=False)
attempt("D minimal headless=new", ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage"], profile=False)
attempt("E old --headless", ["--headless", "--no-sandbox", "--disable-dev-shm-usage"], profile=False)
attempt("F selenium-manager driver", ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage"], profile=False, service=False)

print("\n== TELEGRAM CHECK ==")
def tg(label, tok_key, chat_key):
    tok = os.environ.get(tok_key, "")
    chat = os.environ.get(chat_key, "")
    if not tok:
        print(label, "TOKEN KHALI"); return
    try:
        r = requests.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=20).json()
        res = r.get("result", {})
        print(label, "| bot:", res.get("first_name"), "@" + str(res.get("username")), "| ok:", r.get("ok"))
    except Exception as e:
        print(label, "getMe FAIL", type(e).__name__); return
    if not chat:
        print("   chat id KHALI"); return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": f"DIAG test: {label}"}, timeout=20).json()
        c = r.get("result", {}).get("chat", {})
        print("   send ok:", r.get("ok"), "| chat:", c.get("title") or c.get("first_name"), c.get("type"), "|", r.get("description", ""))
    except Exception as e:
        print("   send FAIL", type(e).__name__)

tg("UDISE bot", "UDISE_BOT_TOKEN", "UDISE_CHAT_ID")
tg("DB bot", "DB_BOT_TOKEN", "OWNER_CHAT_ID")
for i in range(1, 10):
    tg(f"BOT{i}", f"BOT{i}_TOKEN", "CHANNEL_ID")
print("\n== DIAG DONE ==")
