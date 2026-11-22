#!/usr/bin/env python3
import os, time, requests, shutil

TEST_BOT_TOKEN = os.environ.get("TEST_BOT_TOKEN", "")
TEST_CHAT_ID   = os.environ.get("TEST_CHAT_ID", os.environ.get("CHANNEL_ID", ""))
DB_BOT_TOKEN   = os.environ.get("DB_BOT_TOKEN", "")
OWNER_CHAT_ID  = os.environ.get("OWNER_CHAT_ID", "")
TEST_BP        = os.environ.get("TEST_BP", "1003504514")  # screenshot wala sample number

URL = "https://web.cspdcl.co.in/#/dashboard"
CHROMIUM_BIN = shutil.which("google-chrome") or shutil.which("chromium-browser") or shutil.which("chromium")
CHROMEDRIVER = shutil.which("chromedriver") or "/usr/local/share/chromedriver-linux64/chromedriver"

CARD_XPATH   = "//a[contains(@class,'payment-card')][.//h6[contains(.,'RTGS')]]"
INPUT_CSS    = "input[placeholder*='7 or 10']"
SUBMIT_XPATH = "//button[normalize-space()='Submit']"
MODAL_CSS    = ".modal-content, .modal-dialog, [role='dialog']"

def tg_photo(path, caption):
    if not TEST_BOT_TOKEN:
        print("[SKIP] TEST_BOT_TOKEN nahi diya, screenshot bhej nahi sakta:", caption)
        return
    try:
        with open(path, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{TEST_BOT_TOKEN}/sendPhoto",
                               data={"chat_id": TEST_CHAT_ID, "caption": caption},
                               files={"photo": f}, timeout=60)
        print("[TG]", caption, "->", r.status_code, r.text[:200])
    except Exception as e:
        print("[TG ERROR]", e)

def tg_error(step, e):
    text = f"[CSPDCL TEST ERROR]\nStep: {step}\n{type(e).__name__}: {str(e)[:300]}"
    print(text)
    if DB_BOT_TOKEN and OWNER_CHAT_ID:
        try:
            requests.post(f"https://api.telegram.org/bot{DB_BOT_TOKEN}/sendMessage",
                           data={"chat_id": OWNER_CHAT_ID, "text": text}, timeout=20)
        except Exception as e2:
            print("[DB TG ERROR]", e2)

def shot(d, path, label):
    try:
        d.save_screenshot(path)
        tg_photo(path, label)
    except Exception as e:
        tg_error(f"screenshot:{label}", e)

def main():
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC

    o = webdriver.ChromeOptions()
    o.binary_location = CHROMIUM_BIN
    for a in ["--no-sandbox", "--disable-dev-shm-usage", "--headless=new",
              "--disable-gpu", "--window-size=1280,1800"]:
        o.add_argument(a)
    d = webdriver.Chrome(service=Service(CHROMEDRIVER), options=o)
    wait = WebDriverWait(d, 25)

    try:
        # STEP 1: page load
        d.get(URL)
        time.sleep(2)
        shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step1_loaded.png", "STEP 1: Page load hua")

        # STEP 2: popup close try
        try:
            for sel in ["button.btn-close", "[aria-label='Close']", ".modal .close", "button.close"]:
                els = d.find_elements(By.CSS_SELECTOR, sel)
                for e in els:
                    if e.is_displayed():
                        e.click()
                        time.sleep(1)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step2_popup_closed.png", "STEP 2: Popup close try ke baad")
        except Exception as e:
            tg_error("popup_close", e)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step2_popup_closed.png", "STEP 2 (error ke baad bhi): popup close attempt")

        # STEP 3: find RTGS card
        try:
            card = wait.until(EC.presence_of_element_located((By.XPATH, CARD_XPATH)))
            d.execute_script("arguments[0].scrollIntoView({block:'center'});", card)
            time.sleep(1)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step3_card_found.png", "STEP 3: RTGS/NEFT card mil gaya + scroll")
        except Exception as e:
            tg_error("find_card (CARD_XPATH)", e)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step3_card_notfound.png", "STEP 3 FAIL: card nahi mila, current page")
            return

        # STEP 4: click card, open modal
        try:
            card.click()
            box = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, INPUT_CSS)))
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step4_modal_open.png", "STEP 4: Modal khula, BP input dikh raha hai")
        except Exception as e:
            tg_error("open_modal (INPUT_CSS)", e)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step4_modal_fail.png", "STEP 4 FAIL: modal/input nahi mila")
            return

        # STEP 5: enter BP + submit
        try:
            box.clear()
            box.send_keys(TEST_BP)
            btn = d.find_element(By.XPATH, SUBMIT_XPATH)
            btn.click()
            time.sleep(3)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step5_result.png", f"STEP 5: BP {TEST_BP} submit ke baad result")
        except Exception as e:
            tg_error("submit (SUBMIT_XPATH)", e)
            shot(d, "/data/data/com.termux/files/home/cspdcl_test_shots/step5_fail.png", "STEP 5 FAIL: submit nahi hua")
            return

        print("[DONE] Saare steps complete ho gaye, screenshots bhej diye.")
    except Exception as e:
        tg_error("main (unexpected)", e)
    finally:
        d.quit()

if __name__ == "__main__":
    main()
