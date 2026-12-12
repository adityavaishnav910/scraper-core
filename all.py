#!/usr/bin/env python3
"""
all.py -- sabhi 6 scraper scripts ko ek sath background me chalata hai,
har ek ka apna-alag log file banata hai. Chalane se pehle
`source ~/.scraper_env` zaroor karo taaki sab tokens inherit ho jayein.
"""
import os, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(os.environ.get("DATA_DIR", os.path.expanduser("~/storage/shared/Download")), "logs")
os.makedirs(LOG_DIR, exist_ok=True)

SCRIPTS = [
    "udise.py",
    "cgbse_marksheet-4.py",
    "dpvcollage.py",
    "cspdcl_bp-1.py",
    "bhuiyan_master.py",
    "bhunaksha_scraper.py",
]

procs = []
for script in SCRIPTS:
    path = os.path.join(BASE, script)
    if not os.path.exists(path):
        print(f"[SKIP] {script} nahi mila yahan: {path}")
        continue
    name = os.path.splitext(script)[0]
    log_path = os.path.join(LOG_DIR, f"{name}.log")
    log_f = open(log_path, "w")
    p = subprocess.Popen(
        [sys.executable, "-u", path],
        stdout=log_f, stderr=subprocess.STDOUT,
        cwd=BASE, env=os.environ.copy(),
    )
    procs.append((name, p, log_path))
    print(f"[START] {name} -> PID {p.pid} -> log: {log_path}")

print("\nSabhi scripts background me chal rahe hain.")
print("Check karne ke liye: tail -f <log_path>  ya  ps aux | grep python3")
print("Rokne ke liye:       kill <PID>")

try:
    while True:
        time.sleep(30)
        alive = [name for name, p, _ in procs if p.poll() is None]
        done = [(name, p.returncode) for name, p, _ in procs if p.poll() is not None]
        if done:
            for name, code in done:
                print(f"[EXIT] {name} -> exit code {code}")
            procs = [(n, p, l) for n, p, l in procs if p.poll() is None]
        if not procs:
            print("Sabhi scripts khatam ho gaye.")
            break
except KeyboardInterrupt:
    print("\n[Ctrl+C] -- sabhi chal rahe scripts background me chalte rahenge (ye monitor bas ruk gaya).")
