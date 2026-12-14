#!/usr/bin/env python3
"""
bhunaksha_scraper.py -- BhuNaksha (Chhattisgarh land map) scraper v1
District -> Tehsil -> RI -> Village cascading selects, map load, zoom-to-fit,
HD canvas image export, grid-click plot discovery (Plot Info panel), sab
kuch BHUNAKSHA_BOT_TOKEN (+ DB_BOT_TOKEN fallback-copy) ko bhejta hai.

STATUS: v1 -- LIVE SITE KE AGAINST ABHI TEST NAHI HUA. Chalane ke baad jo
bhi error/selector-mismatch aaye, wahi output bhej dena -- usi hisaab se
patch karenge, guess nahi karenge.

Known assumptions jo verify karni hain pehle run me:
 1. bhunaksha_villages.json me district/tehsil/ri/village ke naam EXACT
    waise hi likhne honge jaise dropdown me dikhte hain (number-prefix
    sahit, jaise "57 कबीरधाम") -- warna select_by_visible_text fail hoga.
 2. zoom_to_fit() me `window.map` global variable hone ka guess hai -- agar
    site aisa expose nahi karti, wo hissa silently skip hoga aur sirf
    zoom-out-button fallback chalega (kam accurate ho sakta hai).
 3. Plot Info text se khasra-number nikalne ka regex "खसरा नंबर : X"
    pattern follow karta hai (jaisa screenshot me dikha tha).
"""
import os, re, sys, time, json
import requests

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait, Select
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.chrome.options import Options
    from selenium.common.exceptions import TimeoutException, NoSuchElementException
    from selenium.webdriver.common.action_chains import ActionChains
except ImportError:
    print("[FATAL] selenium install nahi hai: pip install selenium --break-system-packages")
    sys.exit(1)

# ---------------------------------------------------------------
# SETTINGS
# ---------------------------------------------------------------
DATA_DIR = os.environ.get("DATA_DIR") or "/data/data/com.termux/files/home/storage/shared/Download"
OUT_DIR = os.path.join(DATA_DIR, "bhunaksha_maps")
os.makedirs(OUT_DIR, exist_ok=True)

BASE_URL = "https://bhunaksha.cg.nic.in/"

BOT_TOKEN = os.environ.get("BHUNAKSHA_BOT_TOKEN", "")
DB_BOT_TOKEN = os.environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "")
CHANNEL_ID = os.environ.get("CHANNEL_ID", "")

CHROMIUM_BIN = (__import__("shutil").which("google-chrome") or __import__("shutil").which("chromium-browser") or __import__("shutil").which("chromium"))
CHROMEDRIVER = (__import__("shutil").which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver")

MAX_SEQ_RETRIES = 5
SAMPLE_SIZE = 10
GRID_STEP_PX = int(os.environ.get("BHUNAKSHA_GRID_STEP", "18"))
# Coarse scan step = GRID_STEP_PX * COARSE_FACTOR. Pehle isi bade step se
# scan karte hain -- jahan aas-paas ke coarse points same khasra dein, wahan
# andar fine-scan nahi karte (ek hi plot hai, waqt bachta hai). Jahan boundary
# lage (alag khasra ya khali mila) wahi block fine GRID_STEP_PX se scan hota hai.
COARSE_FACTOR = int(os.environ.get("BHUNAKSHA_COARSE_FACTOR", "4"))
STATE_DIR = os.environ.get("STATE_DIR", "state")
DONE_FILE = os.path.join(STATE_DIR, "bhunaksha_done.txt")


# ---------------------------------------------------------------
# Telegram helpers (sabhi scripts ka common pattern)
# ---------------------------------------------------------------
def _tg_post(token, method, data=None, files=None, timeout=60):
    if not token:
        return {"ok": False, "description": "no token"}
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/{method}",
                           data=data, files=files, timeout=timeout)
        return r.json()
    except Exception as e:
        return {"ok": False, "description": f"{type(e).__name__}: {e}"}


def tg_send_text(text, also_db=True):
    chat = OWNER_CHAT_ID or CHANNEL_ID
    ok = False
    for _ in range(3):
        r = _tg_post(BOT_TOKEN, "sendMessage", {"chat_id": chat, "text": text[:4000]})
        if r.get("ok"):
            ok = True
            break
        time.sleep(2)
    if also_db and DB_BOT_TOKEN:
        _tg_post(DB_BOT_TOKEN, "sendMessage", {"chat_id": OWNER_CHAT_ID or chat, "text": text[:4000]})
    return ok


def tg_send_photo(path, caption="", retries=3):
    chat = OWNER_CHAT_ID or CHANNEL_ID
    ok = False
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = _tg_post(BOT_TOKEN, "sendPhoto", {"chat_id": chat, "caption": caption[:1024]},
                             files={"photo": f})
            if r.get("ok"):
                ok = True
                break
        except Exception:
            pass
        time.sleep(2)
    if DB_BOT_TOKEN:
        try:
            with open(path, "rb") as f:
                _tg_post(DB_BOT_TOKEN, "sendPhoto", {"chat_id": OWNER_CHAT_ID, "caption": caption[:1024]},
                          files={"photo": f})
        except Exception:
            pass
    return ok


def tg_send_document(path, caption="", retries=3):
    """Photo ki tarah Telegram ise compress nahi karta -- HD/zoomable rehta hai."""
    chat = OWNER_CHAT_ID or CHANNEL_ID
    ok = False
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                r = _tg_post(BOT_TOKEN, "sendDocument", {"chat_id": chat, "caption": caption[:1024]},
                             files={"document": f})
            if r.get("ok"):
                ok = True
                break
        except Exception:
            pass
        time.sleep(2)
    if DB_BOT_TOKEN:
        try:
            with open(path, "rb") as f:
                _tg_post(DB_BOT_TOKEN, "sendDocument", {"chat_id": OWNER_CHAT_ID, "caption": caption[:1024]},
                          files={"document": f})
        except Exception:
            pass
    return ok


def tg_send_error_shot(driver, note):
    """Error ke waqt screenshot leke DB bot ko bhejna (har script ka common rule)."""
    try:
        shot = os.path.join(OUT_DIR, f"_err_{int(time.time())}.png")
        driver.save_screenshot(shot)
        if DB_BOT_TOKEN:
            with open(shot, "rb") as f:
                _tg_post(DB_BOT_TOKEN, "sendPhoto", {"chat_id": OWNER_CHAT_ID, "caption": note[:1024]},
                          files={"photo": f})
        os.remove(shot)
    except Exception:
        pass
    tg_send_text(f"[BhuNaksha ERROR] {note}")


# ---------------------------------------------------------------
# retry_then_sample -- user ka global rule (sabhi scripts me retrofit hoga)
# ---------------------------------------------------------------
def retry_then_sample(items, worker, max_seq_retries=MAX_SEQ_RETRIES, sample_size=SAMPLE_SIZE):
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


# ---------------------------------------------------------------
# Selenium driver + page helpers
# ---------------------------------------------------------------
def make_driver():
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=4200,4200")
    if CHROMIUM_BIN:
        opts.binary_location = CHROMIUM_BIN
    opts.add_argument("--use-gl=angle")
    opts.add_argument("--use-angle=swiftshader")
    opts.add_argument("--enable-unsafe-swiftshader")
    opts.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    service = webdriver.chrome.service.Service(CHROMEDRIVER)
    return webdriver.Chrome(service=service, options=opts)


def set_hd_mode(driver, width=2200, height=2200, scale=3):
    """Sirf capture ke thodi der pehle high-DPI -- baaki normal interactions
    scale 1 par hi hote hain, taaki dropdown-select tootey nahi."""
    try:
        driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height,
            "deviceScaleFactor": scale, "mobile": False,
        })
        time.sleep(1)
        return True
    except Exception as e:
        print(f"[set_hd_mode] fail: {type(e).__name__}: {e}")
        return False


def clear_hd_mode(driver):
    try:
        driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
    except Exception:
        pass


def wait_canvas_not_blank(driver, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        blank = driver.execute_script("""
            var c = document.querySelector('#map canvas');
            if (!c) return true;
            var ctx = c.getContext('2d');
            var data = ctx.getImageData(0,0,c.width,c.height).data;
            for (var i=0;i<data.length;i+=4) { if (data[i+3]!==0) return false; }
            return true;
        """)
        if not blank:
            return True
        time.sleep(1)
    return False


def wait_options_loaded(driver, select_id, min_count=1, timeout=20):
    WebDriverWait(driver, timeout).until(
        lambda d: len(Select(d.find_element(By.ID, select_id)).options) > min_count
    )


def select_cascading(driver, district, tehsil, ri, village):
    driver.get(BASE_URL)
    WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.ID, "level_1")))
    Select(driver.find_element(By.ID, "level_1")).select_by_visible_text(district)
    wait_options_loaded(driver, "level_2")
    Select(driver.find_element(By.ID, "level_2")).select_by_visible_text(tehsil)
    wait_options_loaded(driver, "level_3")
    Select(driver.find_element(By.ID, "level_3")).select_by_visible_text(ri)
    wait_options_loaded(driver, "level_4")
    Select(driver.find_element(By.ID, "level_4")).select_by_visible_text(village)
    time.sleep(2)


def wait_attribution_stable(driver, timeout=25):
    """Site ka apna JS cascading-select ke beech-beech me bhi loadMap()
    chala deta hai (adhoori selection ke sath) -- #attribution tabhi sahi
    bharta hai jab FINAL (village) wala loadMap() safal hota hai. Seedha
    blank-check karne se pehle #attribution text 2 baar stable (same)
    aane ka wait karna, warna galat/intermediate state par screenshot
    le lete hain."""
    end = time.time() + timeout
    last = None
    stable_count = 0
    while time.time() < end:
        try:
            txt = driver.execute_script(
                "return document.getElementById('attribution') ? "
                "document.getElementById('attribution').innerText : '';"
            )
        except Exception:
            txt = ""
        if txt and txt.strip():
            if txt == last:
                stable_count += 1
                if stable_count >= 2:
                    return True
            else:
                stable_count = 0
            last = txt
        time.sleep(1)
    return False


def wait_map_rendered(driver, timeout=25):
    """#map ke ANDAR jitne bhi <canvas> hain (OpenLayers har layer ka alag
    canvas banata hai) -- jab tak KOI BHI ek canvas me non-transparent
    pixel na aa jaye wait karo. Sirf pehla canvas check karna galat/khali
    canvas pakad sakta hai."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            any_painted = driver.execute_script("""
                var canvases = document.querySelectorAll('#map canvas');
                for (var k = 0; k < canvases.length; k++) {
                    var c = canvases[k];
                    if (!c.width || !c.height) continue;
                    try {
                        var ctx = c.getContext('2d');
                        var data = ctx.getImageData(0, 0, c.width, c.height).data;
                        for (var i = 0; i < data.length; i += 4) {
                            if (data[i+3] !== 0) return true;
                        }
                    } catch (e) { /* tainted canvas -- skip */ }
                }
                return false;
            """)
        except Exception:
            any_painted = False
        if any_painted:
            return True
        time.sleep(1)
    return False


def ensure_map_visible(driver):
    """Kabhi seedha map aa jaata hai, kabhi sidebar 'image' icon click karna padta hai."""
    try:
        WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.CSS_SELECTOR, "#map canvas")))
        for _ in range(10):
            blank = driver.execute_script("""
                var c = document.querySelector('#map canvas');
                if (!c) return true;
                var ctx = c.getContext('2d');
                var data = ctx.getImageData(0,0,c.width,c.height).data;
                for (var i=0;i<data.length;i+=4) { if (data[i+3]!==0) return false; }
                return true;
            """)
            if not blank:
                return True
            time.sleep(1)
    except TimeoutException:
        pass
    try:
        icons = driver.find_elements(By.CSS_SELECTOR, "#sidebar .sidebar-tabs a")
        for ic in icons:
            html = ic.get_attribute("innerHTML") or ""
            if "fa-photo" in html or "fa-image" in html:
                ic.click()
                time.sleep(2)
                return True
    except Exception:
        pass
    return False


def zoom_to_fit(driver):
    """Village poori screen me fit ho jaye. (assumption: window.map global --
    agar nahi mila to zoom-out buttons fallback)."""
    try:
        driver.execute_script("""
            if (typeof window.map !== 'undefined' && window.map.getView) {
                var view = window.map.getView();
                var layers = window.map.getLayers().getArray();
                for (var i=0;i<layers.length;i++){
                    var src = layers[i].getSource && layers[i].getSource();
                    if (src && src.getExtent) {
                        var ext = src.getExtent();
                        if (ext) { view.fit(ext, {size: window.map.getSize(), padding:[20,20,20,20]}); break; }
                    }
                }
            }
        """)
        time.sleep(1)
    except Exception:
        pass
    # zoom-out button fallback filhaal hata diya -- isi se blank-map
    # aa raha tha (zyada zoom-out ho ke view data-extent se bahar chala
    # jaata tha). Site ka default zoom (village-select ke baad) hi use
    # karenge abhi.
    pass


def capture_hd_canvas(driver, out_path):
    """#map div ka screenshot -- OL kai canvas banata hai (har layer ka alag),
    galat/khali canvas pakadne ke bajaye poora composite jo screen par dikh
    raha hai wahi capture karo."""
    try:
        el = driver.find_element(By.ID, "map")
        return bool(el.screenshot(out_path))
    except Exception as e:
        print(f"[capture_hd_canvas] fail: {type(e).__name__}: {e}")
        return False


def read_plot_info(driver):
    try:
        el = driver.find_element(By.ID, "plotInfoPop")
        txt = el.text.strip()
        if txt and txt != "Info":
            return txt
    except NoSuchElementException:
        pass
    return None


def discover_plots_by_grid(driver, grid_step=GRID_STEP_PX, coarse_factor=COARSE_FACTOR):
    """Coarse-to-fine scan: pehle bade (coarse) step se click karo. Jahan
    aas-paas ke coarse points same khasra dein (matlab ek hi bade plot ke
    andar hain), wahan andar fine-scan nahi karte -- time bachta hai. Jahan
    koi boundary lage (padosi coarse point alag khasra ya khali mila), sirf
    wahi chhota block fine grid_step se dobara scan hota hai.
    Trade-off: agar ek bahut chhota plot poore ke poore ek coarse block ke
    andar chhup gaya aur uske charo aas-paas ke coarse points sab same bade
    plot ka khasra de dein, to wo chhota plot miss ho sakta hai (bilkul usi
    tarah jaise Bhuiyan ke smart-scan mein sample na milne par skip hota hai).
    Agar aisa laga ki plots chhoot rahe hain, BHUNAKSHA_COARSE_FACTOR ko 1
    set karke (ya kam karke) purana (poora exhaustive) tarika wapas mil jaata hai."""
    seen_khasra = set()
    results = []
    canvas = driver.find_element(By.CSS_SELECTOR, "#map canvas")
    w = canvas.size["width"]
    h = canvas.size["height"]

    def click_and_read(x, y):
        for jitter in [(0, 0), (5, 0), (-5, 0), (0, 5), (0, -5)]:
            try:
                ActionChains(driver).move_to_element_with_offset(
                    canvas, x - w // 2 + jitter[0], y - h // 2 + jitter[1]
                ).click().perform()
                time.sleep(0.4)
                info = read_plot_info(driver)
                if info:
                    m = re.search(r"खसरा\s*नंबर\s*[:：]\s*([^\n]+)", info)
                    khasra = m.group(1).strip() if m else None
                    return khasra, info
            except Exception:
                continue
        return None, None

    def record(khasra, info, x, y):
        if khasra and khasra not in seen_khasra:
            seen_khasra.add(khasra)
            results.append({"khasra": khasra, "info": info, "x": x, "y": y})

    coarse_step = max(grid_step * max(coarse_factor, 1), grid_step)
    coarse_cache = {}

    def coarse_at(x, y):
        if x < 0 or y < 0 or x >= w or y >= h:
            return None
        key = (x, y)
        if key in coarse_cache:
            return coarse_cache[key]
        khasra, info = click_and_read(x, y)
        coarse_cache[key] = khasra
        record(khasra, info, x, y)
        return khasra

    if coarse_step <= grid_step:
        for y in range(0, h, grid_step):
            for x in range(0, w, grid_step):
                khasra, info = click_and_read(x, y)
                record(khasra, info, x, y)
        return results

    for cy in range(0, h, coarse_step):
        for cx in range(0, w, coarse_step):
            center = coarse_at(cx, cy)
            right = coarse_at(cx + coarse_step, cy)
            below = coarse_at(cx, cy + coarse_step)
            corner = coarse_at(cx + coarse_step, cy + coarse_step)
            uniform = (center is not None and center == right == below == corner)
            if uniform:
                continue
            for fy in range(cy, min(cy + coarse_step, h), grid_step):
                for fx in range(cx, min(cx + coarse_step, w), grid_step):
                    khasra, info = click_and_read(fx, fy)
                    record(khasra, info, fx, fy)
    return results


def run_village(driver, district, tehsil, ri, village):
    select_cascading(driver, district, tehsil, ri, village)
    if not ensure_map_visible(driver):
        tg_send_error_shot(driver, f"{district}/{tehsil}/{ri}/{village}: map load nahi hua")
        return False
    wait_attribution_stable(driver)
    zoom_to_fit(driver)
    wait_map_rendered(driver, timeout=25)
    try:
        for entry in driver.get_log("browser"):
            print("[BROWSER CONSOLE]", entry.get("level"), entry.get("message"))
    except Exception as e:
        print("[console-log fail]", type(e).__name__, e)

    img_path = os.path.join(OUT_DIR, f"{district}_{tehsil}_{ri}_{village}.png")
    if capture_hd_canvas(driver, img_path):
        cap = f"{district} / {tehsil} / {ri} / {village} -- map"
        tg_send_photo(img_path, caption=cap)
        tg_send_document(img_path, caption=cap + " (HD)")
        try:
            os.remove(img_path)
        except Exception:
            pass

    plots = discover_plots_by_grid(driver)
    tg_send_text(f"{district} / {tehsil} / {ri} / {village}: {len(plots)} khasra mile")
    return True



def load_targets():
    f = os.path.join(DATA_DIR, "bhunaksha_villages.json")
    if os.path.exists(f):
        return json.load(open(f, encoding="utf-8"))
    print(f"[WARN] {f} nahi mili -- khali list se chal raha hai")
    return []


def _village_key(t):
    return f'{t["district"]}|{t["tehsil"]}|{t["ri"]}|{t["village"]}'


def load_done_villages():
    if not os.path.exists(DONE_FILE):
        return set()
    return {l.strip() for l in open(DONE_FILE, encoding="utf-8") if l.strip()}


def save_done_village(t):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(DONE_FILE, "a", encoding="utf-8") as f:
        f.write(_village_key(t) + "\n")


def main():
    targets = load_targets()
    if not targets:
        tg_send_text("[BhuNaksha] bhunaksha_villages.json nahi mila ya khali hai -- kuch process nahi hua")
        return
    done = load_done_villages()
    todo = [t for t in targets if _village_key(t) not in done]
    print(f"Kul {len(targets)} village | ho chuke {len(done)} | baaki {len(todo)}")
    if not todo:
        tg_send_text("[BhuNaksha] saare villages pehle se ho chuke hain.")
        return
    driver = make_driver()

    def worker(t):
        try:
            ok = run_village(driver, t["district"], t["tehsil"], t["ri"], t["village"])
            if ok:
                save_done_village(t)
            return ok
        except Exception as e:
            tg_send_error_shot(driver, f"{t}: {type(e).__name__}: {e}")
            return False

    try:
        retry_then_sample(todo, worker)
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
