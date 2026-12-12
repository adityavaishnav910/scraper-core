#!/usr/bin/env python3
"""udise.py: row ka detail page kholne ke liye ek-ek icon try karo + fail par row ka HTML Telegram bhejo."""
import sys
path = sys.argv[1] if len(sys.argv) > 1 else "udise.py"
s = open(path, encoding="utf-8").read()
if "def open_student_detail" in s:
    print("Pehle se lagaa hua hai."); sys.exit(0)

HELPER = '''def _dump_row(driver, row):
    """Pehle 3 fail par row ka HTML channel par bhejo (asli wajah dekhne ke liye)."""
    n = getattr(_dump_row, "n", 0)
    if n >= 3:
        return
    _dump_row.n = n + 1
    try:
        html = row.get_attribute("outerHTML")[:3000]
        requests.post(f"{TG_API}/sendMessage", data={
            "chat_id": CHANNEL_ID,
            "text": "UDISE row HTML (debug)\\nURL: ..." + driver.current_url[-80:] + "\\n" + html}, timeout=30)
    except Exception:
        pass

def open_student_detail(driver, row, per_try=10):
    """Row ke last cell ke har clickable ko (aakhri se pehle tak) dabake dekho ki 'General Information'
    khula ya nahi; nahi to agla. Sab fail ho to False."""
    xp = (".//td[last()]//a | .//td[last()]//button | .//td[last()]//i | "
          ".//td[last()]//img | .//td[last()]//*[@onclick]")
    cands = row.find_elements(By.XPATH, xp)[::-1] + row.find_elements(By.XPATH, ".//td//a | .//td//button")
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

'''
OLD = '''        icon = row.find_element(By.XPATH, ".//td[last()]//a | .//td[last()]//button | .//td[last()]//i")
        click_el(driver, icon)
        wait.until(EC.presence_of_element_located((By.XPATH, "//*[contains(text(),'General Information')]")))
        time.sleep(1)
'''
NEW = '''        if not open_student_detail(driver, row):
            raise TimeoutException("detail page nahi khula (sab icon try kiye)")
        time.sleep(1)
'''
DEF = "def process_one_student_row(driver, wait, row_index, class_name, section_name):"
for t in (OLD, DEF):
    if s.count(t) != 1:
        print("RUK GAYA: hissa %d baar mila:\n%s" % (s.count(t), t[:120])); sys.exit(1)
s = s.replace(OLD, NEW).replace(DEF, HELPER + DEF)
open(path, "w", encoding="utf-8").write(s)
print("udise.py me 2 badlav lag gaye.")
