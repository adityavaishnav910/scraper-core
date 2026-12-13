#!/usr/bin/env python3
"""
runner_main.py - GitHub Actions par ek GROUP ke saare scripts chalata hai.

GROUP env se tay hota hai (main / bh_a / bh_b), config.json me har script ka "group" likha hai.
 * crash par script khud dobara (backoff ke saath) + MyDatabase bot par error
 * har SYNC_EVERY sec me data/ aur state/ private repo me commit+push (6 ghante ke restart ke baad progress na khoye)
 * kaam poora hone par script state/<NAME>.done banati hai -> dobara nahi chalti
 * group ki saari scripts done -> state/alldone_<GROUP>.txt, runner band, chain nahi chalega
 * MyDatabase bot ke commands sirf main group sunta hai (ek bot ko ek hi poller chahiye), sirf OWNER ke
 * MODE=test: sirf 15 minute chalta hai (live test)
"""
import hashlib
import json
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time
import traceback

import requests

from common import notify, priority
from common.shard import shard_of
priority.STATE = str(pathlib.Path(__file__).resolve().parent / "state")

ROOT = pathlib.Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
GROUP = os.environ.get("GROUP", "main").strip() or "main"
TEST = os.environ.get("MODE", "run").strip().lower() == "test"
RUN_SECONDS = 900 if TEST else int(os.environ.get("RUN_SECONDS", "20400"))
SYNC_EVERY = int(CFG.get("sync_every_seconds", 600))
OWNER = str(os.environ.get("OWNER_CHAT_ID", "")).strip()
DB_TOKEN = os.environ.get("DB_BOT_TOKEN", "").strip()
START = time.time()
DEADLINE = START + RUN_SECONDS
QUIT = threading.Event()
GIT_LOCK = threading.Lock()
LOGS = ROOT / "logs"
STATE = ROOT / "state"
PAUSE_FILE = STATE / ("paused_%s.json" % GROUP)
for _d in ("logs", "data", "state"):
    (ROOT / _d).mkdir(exist_ok=True)


def tag():
    return "[%s%s]" % (GROUP, " TEST" if TEST else "")


# ----------------------------------------------------------------- jobs
class Job:
    def __init__(self, c):
        self.name = c["name"]
        self.file = c["file"]
        self.interval = int(c.get("interval_seconds", 300))
        self.extra_env = {str(k): str(v) for k, v in (c.get("env") or {}).items()}
        self.report_only = bool(c.get("report_only"))
        self.proc = None
        self.paused = False
        self.fails = 0
        self.runs = 0
        self.next_start = 0.0
        self.last_start = 0.0
        self.last_err = 0.0
        self.last_rc = None
        self.exit_seen = True
        self.hash = self.filehash()

    def path(self):
        return ROOT / self.file

    def filehash(self):
        try:
            return hashlib.md5(self.path().read_bytes()).hexdigest()
        except Exception:
            return None

    def log_path(self):
        return LOGS / ("%s.log" % self.name)

    def done_path(self):
        return STATE / ("%s.done" % self.name)

    def is_done(self):
        return self.done_path().exists()

    def sent_count(self):
        try:
            with open(STATE / ("sent_%s.txt" % self.name), encoding="utf-8") as f:
                return sum(1 for _ in f)
        except Exception:
            return 0

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        lp = self.log_path()
        if lp.exists() and lp.stat().st_size > 5000000:
            lp.write_text("")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONPATH=str(ROOT),
                   JOB_NAME=self.name, DATA_DIR=str(ROOT / "data"),
                   STATE_DIR=str(STATE), GROUP=GROUP)
        env.update(self.extra_env)
        self.hash = self.filehash()
        with open(lp, "ab") as out:
            self.proc = subprocess.Popen(
                [sys.executable, "-u", str(self.path())], cwd=str(ROOT), env=env,
                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        self.runs += 1
        self.last_start = time.time()
        self.exit_seen = False

    def stop(self, wait=15):
        self.exit_seen = True  # jaan-boojh ke roka hai, crash nahi
        if not self.running():
            return
        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except Exception:
            pass
        t = time.time()
        while self.running() and time.time() - t < wait:
            time.sleep(0.5)
        if self.running():
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except Exception:
                pass

    def tail(self, n=25, maxc=3500):
        try:
            lines = self.log_path().read_text(errors="replace").splitlines()
            return "\n".join(lines[-n:])[-maxc:]
        except Exception:
            return "(log nahi mila)"


JOBS = {c["name"]: Job(c) for c in CFG["scripts"] if c.get("group", "main") == GROUP}
# saare groups ki jobs (naam -> config): /logs aur /find doosre group ki job ke liye bhi chalte hain
ALL = {c["name"]: c for c in CFG["scripts"] if not c.get("report_only")}


def save_paused():
    try:
        PAUSE_FILE.write_text(json.dumps([j.name for j in JOBS.values() if j.paused]))
    except Exception:
        pass


def load_paused():
    try:
        for n in json.loads(PAUSE_FILE.read_text()):
            if n in JOBS:
                JOBS[n].paused = True
    except Exception:
        pass


def all_done():
    live = [j for j in JOBS.values() if not j.paused and not j.report_only]
    return bool(live) and all(j.is_done() for j in live)


def tick():
    now = time.time()
    for j in JOBS.values():
        if j.paused:
            continue
        if j.proc is not None and not j.running() and not j.exit_seen:
            j.exit_seen = True
            rc = j.proc.returncode
            j.last_rc = rc
            if rc == 0:
                j.fails = 0
                j.next_start = now + j.interval
            else:
                j.fails += 1
                j.next_start = now + min(30 * 2 ** (j.fails - 1), 300)
                if now - j.last_err > 600:  # 10 min me ek hi error msg
                    j.last_err = now
                    notify.error(j.name, "Script crash (exit %s), fail #%d\n\n%s"
                                 % (rc, j.fails, j.tail()))
        if j.is_done():
            continue
        if not j.running() and now >= j.next_start:
            try:
                j.start()
            except Exception:
                j.next_start = now + 300
                notify.error(j.name, "Start nahi hua:\n" + traceback.format_exc()[-1500:])


# ----------------------------------------------------------------- git sync
def git(*a):
    return subprocess.run(["git"] + list(a), cwd=str(ROOT), capture_output=True,
                          text=True, timeout=180)


def fmt_secs(s):
    s = int(s)
    return "%dh %02dm" % (s // 3600, (s % 3600) // 60)


def status_text():
    lines = ["%s Uptime %s | is run me bacha %s" % (
        tag(), fmt_secs(time.time() - START), fmt_secs(max(0, DEADLINE - time.time())))]
    for j in JOBS.values():
        if j.is_done():
            st = "DONE (kaam poora)"
        elif j.paused:
            st = "PAUSED"
        elif j.running():
            st = "running (%s se)" % fmt_secs(time.time() - j.last_start)
        else:
            st = "ruka (last exit %s)" % j.last_rc
        lines.append("- %s: %s | runs %d | bheje %d" % (j.name, st, j.runs, j.sent_count()))
    return "\n".join(lines)


def write_status_files():
    try:
        (STATE / ("status_%s.txt" % GROUP)).write_text(
            "%s\n(at %s)" % (status_text(), time.strftime("%d-%m %H:%M UTC", time.gmtime())),
            encoding="utf-8")
        stamp = time.strftime("%d-%m %H:%M UTC", time.gmtime())
        for j in JOBS.values():  # doosre group ka /logs yahi file padhta hai
            if not j.report_only:
                (STATE / ("logtail_%s.txt" % j.name)).write_text(
                    "(log at %s)\n%s" % (stamp, j.tail(60)), encoding="utf-8")
        flag = STATE / ("alldone_%s.txt" % GROUP)
        if all_done():
            flag.write_text("done\n")
        elif flag.exists():
            flag.unlink()
    except Exception:
        pass


BIG_FILE_LIMIT = 45 * 1024 * 1024   # GitHub ka hard limit 100MB hai, isse pehle hi rok do


def exclude_big_files():
    """data/ aur state/ me jo bhi file bahut badi ho gayi ho (students_data.xlsx,
    students_id_cards.pdf waghera) use git se hamesha ke liye bahar rakho -- aisi
    files Telegram se already deliver ho rahi hain, repo me inki zaroorat nahi,
    aur GitHub >100MB push reject kar deta hai (GH001)."""
    try:
        gi = ROOT / ".gitignore"
        existing = gi.read_text(encoding="utf-8") if gi.exists() else ""
        lines = existing.splitlines()
        changed = False
        for d in ("data", "state"):
            base = ROOT / d
            if not base.exists():
                continue
            for p in base.rglob("*"):
                if not p.is_file():
                    continue
                try:
                    if p.stat().st_size <= BIG_FILE_LIMIT:
                        continue
                except Exception:
                    continue
                rel = str(p.relative_to(ROOT))
                if rel not in lines:
                    lines.append(rel)
                    changed = True
                if git("ls-files", "--error-unmatch", rel).returncode == 0:
                    git("rm", "--cached", "-q", rel)
                    changed = True
        if changed:
            gi.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        notify.error("runner", "exclude_big_files error:\n" + traceback.format_exc()[-1000:])


def recover_big_file_push():
    """Jab push baar baar GH001 (>100MB) ki wajah se fail ho raha ho: jo local
    commit(s) me bada blob ban gaya use discard karo -- DISK PAR DATA/STATE
    FILES BILKUL WAISI HI RAHENGI (soft reset sirf git history/index ghumata
    hai, working tree nahi chhuta), fir turant naya chota commit bana do."""
    br = (git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main")
    if git("fetch", "--quiet", "origin", br).returncode != 0:
        return False
    exclude_big_files()
    if git("reset", "--soft", "origin/%s" % br).returncode != 0:
        return False
    git("add", "-A")
    if git("diff", "--cached", "--quiet").returncode != 0:
        git("commit", "-m", "auto: recover (badi file nikali) %s" % GROUP)
    return True


def sync(reason="auto", add_all=False):
    """data/state (ya add_all=True ho to sab) commit -> pull --rebase -> push. Local data kabhi reset nahi hota."""
    if not (ROOT / ".git").exists():
        return "git repo nahi hai"
    with GIT_LOCK:
        try:
            write_status_files()
            git("config", "user.name", "runner-bot")
            git("config", "user.email", "runner-bot@users.noreply.github.com")
            exclude_big_files()
            git("add", "-A") if add_all else git("add", "-A", "state")   # "data" hata diya -- output kabhi git me nahi
            if git("diff", "--cached", "--quiet").returncode != 0:
                git("commit", "-m", "auto: %s %s" % (GROUP, reason))
            for attempt in range(5):
                r = git("pull", "--rebase", "--autostash", "-X", "theirs")
                if r.returncode != 0:
                    git("rebase", "--abort")
                    r = git("pull", "--no-rebase", "--no-edit", "-X", "theirs")
                    if r.returncode != 0:
                        # modify/delete jaise conflict (-X theirs inhe nahi sulajhata): jo tree me hai wahi rakho
                        git("add", "-A")
                        c = git("commit", "--no-edit")
                        if c.returncode != 0:
                            git("merge", "--abort")
                            notify.error("runner", "git pull fail (local data safe):\n"
                                         + (r.stderr or r.stdout)[-1200:])
                            return "pull fail (local safe)"
                p = git("push")
                if p.returncode == 0:
                    return "ok"
                errtext = (p.stderr or p.stdout or "")
                if ("GH001" in errtext or "exceeds" in errtext or "too large" in errtext.lower()) \
                        and recover_big_file_push():
                    continue
                time.sleep(3 + attempt * 2)
            notify.error("runner", "git push fail:\n" + (p.stderr or p.stdout)[-1200:])
            return "push fail"
        except Exception:
            notify.error("runner", "sync error:\n" + traceback.format_exc()[-1500:])
            return "error"


def restart_changed():
    """Jis script ki file badli ho use restart karo."""
    names = []
    for j in JOBS.values():
        if j.filehash() != j.hash:
            names.append(j.name)
            j.stop()
            j.next_start = 0
    return names


def fast_pull():
    """Doosre runner ne /find queue likhi ho to use turant (1 min me) utha lo.
    Poora pull nahi, sirf is group ki jobs ki priority_*.txt file, aur sirf tab jab remote me
    local ki saari lines maujood hon (taaki naya likha hua kabhi mit na jaye)."""
    if not (ROOT / ".git").exists():
        return
    with GIT_LOCK:
        try:
            if git("fetch", "--quiet", "origin").returncode != 0:
                return
            br = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or "main"
            for j in JOBS.values():
                if j.report_only:
                    continue
                rel = "state/priority_%s.txt" % j.name
                r = git("show", "origin/%s:%s" % (br, rel))
                if r.returncode != 0:
                    continue
                p = ROOT / rel
                cur = p.read_text(encoding="utf-8") if p.exists() else ""
                if r.stdout != cur and set(cur.splitlines()) <= set(r.stdout.splitlines()):
                    p.write_text(r.stdout, encoding="utf-8")
        except Exception:
            pass


# ----------------------------------------------------------------- telegram controller (sirf main group)
def safe_path(rel):
    p = (ROOT / rel).resolve()
    if ROOT not in p.parents:
        return None
    if ".git" in p.relative_to(ROOT).parts:
        return None
    # /put se khud controller/config overwrite na ho (self-modification
    # risk agar kabhi OWNER ka Telegram account compromise ho jaaye)
    rp = p.relative_to(ROOT)
    if rp == pathlib.Path("runner_main.py") or rp == pathlib.Path("config.json"):
        return None
    return p


HELP = """Commands (sirf aap use kar sakte ho):
/status - sab groups ki halat
/logs NAME [N] - script ke aakhri N log line (kisi bhi group ki script; doosre group ka log ~10 min purana ho sakta hai)
/find JOB VALUE [VALUE...] - us script se ye value(s) PEHLE karwao, fir wo apna normal kaam kare
   (JOB: udise, cgbse, dpvcollage, cspdcl, bhuiyan). Poori list: file bhejo, caption me /find JOB
/find - ab tak ki queue dekho
/pause NAME|all , /resume NAME|all , /restart NAME|all (main group)
/pull - GitHub se naya code kheench ke badle hue script restart
/ls [folder] , /get PATH
/put PATH - file/document bhejte waqt caption me likho (repo me save+commit)
/reboot - main group ka runner restart"""


def reply(t):
    notify.db_send(t)


def download_doc(doc):
    r = requests.get("https://api.telegram.org/bot%s/getFile" % DB_TOKEN,
                     params={"file_id": doc["file_id"]}, timeout=30).json()
    fp = r["result"]["file_path"]
    return requests.get("https://api.telegram.org/file/bot%s/%s" % (DB_TOKEN, fp),
                        timeout=120).content


def do_find(m, args):
    """/find JOB VALUE... ya file(caption: /find JOB) -> priority queue, fir turant push."""
    if not args:
        lines = []
        for name in ALL:
            pend = priority.pending(name)
            if pend:
                lines.append("%s: %d baaki (pehle: %s)" % (name, len(pend), pend[0][1]))
        return reply("Queue khali hai.\nUse: /find cgbse 1223012345" if not lines else "\n".join(lines))
    jobname = args[0].lower()
    vals = [v for a in args[1:] for v in a.replace(",", " ").split()]
    doc = m.get("document")
    if doc:
        if doc.get("file_size", 0) > 5000000:
            return reply("List file 5MB se badi hai.")
        raw = download_doc(doc).decode("utf-8", errors="replace")
        vals += [l.strip() for l in raw.replace(",", "\n").splitlines() if l.strip()]
    if not vals:
        return reply("Value batao: /find %s <value>  ya file bhejo (caption /find %s)" % (jobname, jobname))
    vals = list(dict.fromkeys(vals))[:20000]
    target = {}
    if jobname == "bhuiyan":
        for v in vals:
            target.setdefault("bhuiyan_%d" % shard_of(v, 6), []).append(v)
    elif jobname in ALL:
        target[jobname] = vals
    else:
        return reply("Job nahi mila: %s\nChoose: udise, cgbse, dpvcollage, cspdcl, bhuiyan (ya bhuiyan_1..6)"
                     % jobname)
    for name, vs in target.items():
        priority.add(name, vs)
    res = sync("find %s" % jobname, add_all=False)
    parts = ["%s: %d value" % (n, len(v)) for n, v in target.items()]
    reply("Priority queue me daala -> %s\ngit: %s\nScript ~1-2 min me ise sabse pehle uthayegi; "
          "result usi job ke bot (DM) aur channel par aayega." % (", ".join(parts), res))


def do_put(m, args):
    doc = m.get("document")
    if not doc:
        return reply("File ke saath bhejo. Caption: /put data/roll.txt")
    rel = args[0] if args else doc.get("file_name", "")
    p = safe_path(rel)
    if not rel or p is None:
        return reply("Galat path: %s" % rel)
    if doc.get("file_size", 0) > 19000000:
        return reply("File 20MB se badi hai.")
    data = download_doc(doc)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    res = sync("put %s" % rel, add_all=True)
    restarted = []
    for j in JOBS.values():
        if (ROOT / j.file).resolve() == p:
            j.stop()
            j.next_start = 0
            restarted.append(j.name)
    reply("Saved %s (%d bytes). git: %s%s" % (
        rel, len(data), res, (" | restart: " + ", ".join(restarted)) if restarted else ""))


def all_status():
    out = [status_text()]
    for f in sorted(STATE.glob("status_*.txt")):
        if f.name != "status_%s.txt" % GROUP:
            try:
                out.append(f.read_text(encoding="utf-8"))
            except Exception:
                pass
    return "\n\n".join(out)


def handle(m):
    uid = str((m.get("from") or {}).get("id", ""))
    if not OWNER or uid != OWNER:
        return
    text = (m.get("text") or m.get("caption") or "").strip()
    if not text.startswith("/"):
        return
    parts = text.split()
    cmd = parts[0].split("@")[0].lower()
    args = parts[1:]

    def pick():
        if not args:
            return []
        if args[0].lower() == "all":
            return list(JOBS.values())
        return [JOBS[a] for a in args[:1] if a in JOBS]

    if cmd in ("/start", "/help"):
        reply(HELP)
    elif cmd == "/status":
        sync("status")
        reply(all_status())
    elif cmd == "/logs":
        name = args[0] if args else ""
        n = int(args[1]) if len(args) > 1 and args[1].isdigit() else 30
        if name in JOBS and not JOBS[name].report_only:
            reply(JOBS[name].tail(n) or "(khali)")
        elif name in ALL:  # doosre group ki job: uska runner har ~10 min me log commit karta hai
            sync("logs")
            f = STATE / ("logtail_%s.txt" % name)
            if not f.exists():
                return reply("%s ka log abhi commit nahi hua (har ~10 min me aata hai)." % name)
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            reply("\n".join(lines[:1] + lines[1:][-n:])[-3500:])
        else:
            reply("Naam batao: " + ", ".join(ALL))
    elif cmd in ("/pause", "/resume"):
        js = pick()
        if not js:
            return reply("Naam batao ya all: " + ", ".join(JOBS))
        for j in js:
            if cmd == "/pause":
                j.paused = True
                j.stop()
            else:
                j.paused = False
                j.next_start = 0
                j.done_path().unlink(missing_ok=True)
        save_paused()
        sync("paused-state")
        reply("%s: %s" % (cmd[1:], ", ".join(j.name for j in js)))
    elif cmd == "/restart":
        js = pick()
        if not js:
            return reply("Naam batao ya all: " + ", ".join(JOBS))
        sync("before restart")
        for j in js:
            j.stop()
            j.paused = False
            j.next_start = 0
            j.done_path().unlink(missing_ok=True)
        reply("restart: " + ", ".join(j.name for j in js))
    elif cmd == "/pull":
        res = sync("manual pull")
        ch = restart_changed()
        reply("pull: %s | restart: %s" % (res, ", ".join(ch) or "koi nahi"))
    elif cmd == "/ls":
        p = safe_path(args[0] if args else ".")
        if p is None or not p.is_dir():
            return reply("Folder nahi mila")
        names = sorted(x.name + ("/" if x.is_dir() else "") for x in p.iterdir()
                       if x.name not in (".git", "__pycache__"))
        reply("\n".join(names[:80]) or "(khali)")
    elif cmd == "/get":
        p = safe_path(args[0]) if args else None
        if p is None or not p.is_file():
            return reply("File nahi mili")
        notify.db_send_file(str(p), p.name)
    elif cmd == "/put":
        do_put(m, args)
    elif cmd == "/find":
        do_find(m, args)
    elif cmd == "/reboot":
        reply("Reboot: progress save karke naya run shuru kar raha hoon...")
        QUIT.set()
    else:
        reply("Ye command nahi pata. /help dekho.")


def poll_loop():
    if not DB_TOKEN or GROUP != "main" or TEST:
        return
    offset = None
    while not QUIT.is_set():
        try:
            r = requests.get("https://api.telegram.org/bot%s/getUpdates" % DB_TOKEN,
                             params={"timeout": 25, "offset": offset,
                                     "allowed_updates": json.dumps(["message"])},
                             timeout=40).json()
            ups = r.get("result", [])
            if ups:
                offset = ups[-1]["update_id"] + 1
                # pehle "dekh liya" confirm karo, warna reboot-loop ban sakta hai
                requests.get("https://api.telegram.org/bot%s/getUpdates" % DB_TOKEN,
                             params={"timeout": 0, "offset": offset}, timeout=20)
                for u in ups:
                    try:
                        handle(u.get("message") or {})
                    except Exception:
                        notify.error("controller", traceback.format_exc()[-1500:])
        except Exception:
            time.sleep(5)


# ----------------------------------------------------------------- selftest
def selftest():
    res = []
    names = ["UDISE_BOT_TOKEN", "CGBSE_OLD_BOT_TOKEN", "CGBSE_NEW_BOT_TOKEN",
             "CSPDCL10_BOT_TOKEN", "CSPDCL7_BOT_TOKEN", "DPV_BOT_TOKEN",
             "BHUNAKSHA_BOT_TOKEN"] + \
            ["BHUIYAN%d_BOT_TOKEN" % i for i in range(1, 7)] + \
            ["BHUIYAN_DIST%d_BOT_TOKEN" % i for i in range(1, 12)] + \
            ["ISTIHAR_BOT_TOKEN"]
    for n in names:
        t = os.environ.get(n, "").strip()
        if not t:
            res.append("%s: nahi mila" % n)
            continue
        ok, j = notify._call(t, "sendMessage", {
            "chat_id": os.environ.get("CHANNEL_ID", ""), "text": "Test message - %s" % n})
        res.append("%s: %s" % (n, "OK" if ok else "FAIL " + str(j)[:100]))
        if OWNER:
            ok2, j2 = notify._call(t, "sendMessage", {"chat_id": OWNER, "text": "DM test - %s" % n})
            res.append("  DM %s: %s" % (n, "OK" if ok2 else "BAND - is bot ko /start karo (%s)" % str(j2)[:60]))
    for u in CFG.get("nettest_urls", []):
        t0 = time.time()
        try:
            r = requests.get(u, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
            res.append("NET %s -> %s (%.1fs)" % (u, r.status_code, time.time() - t0))
        except Exception as e:
            res.append("NET %s -> FAIL %s" % (u, str(e)[:80]))
    missing = [n for n in ("DB_BOT_TOKEN", "OWNER_CHAT_ID", "CHANNEL_ID") if not os.environ.get(n)]
    if missing:
        res.append("Vault me kami: " + ", ".join(missing))
    notify.db_send("SELFTEST %s:\n%s" % (tag(), "\n".join(res)))


# ----------------------------------------------------------------- main
def main():
    if os.environ.get("SELFTEST", "").lower() == "true":
        return selftest()
    load_paused()
    notify.db_send("%s Runner chalu. %d scripts. Ye run ~%s chalega.\n\n%s"
                   % (tag(), len(JOBS), fmt_secs(RUN_SECONDS), status_text()))
    threading.Thread(target=poll_loop, daemon=True).start()
    last_sync = last_report = last_fast = time.time()
    while not QUIT.is_set() and time.time() < DEADLINE:
        try:
            tick()
            if all_done():
                break
            if time.time() - last_sync > SYNC_EVERY:
                last_sync = time.time()
                sync("periodic")
                restart_changed()
            if time.time() - last_fast > 60:
                last_fast = time.time()
                fast_pull()
            if time.time() - last_report > 3600:
                last_report = time.time()
                notify.db_send(status_text())
        except Exception:
            notify.error("runner", traceback.format_exc()[-1500:])
        QUIT.wait(5)
    QUIT.set()
    for j in JOBS.values():
        j.stop()
    res = sync("final")
    if all_done():
        notify.db_send("%s Is group ka SAARA kaam poora ho gaya. Ab ye group dobara nahi chalega.\n\n%s"
                       % (tag(), status_text()))
    else:
        notify.db_send("%s Runner is run ko band kar raha hoon (git: %s)%s" % (
            tag(), res, "" if TEST else ". Agla run ~1 min me shuru hoga."))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        notify.error("runner", "Runner crash:\n" + traceback.format_exc()[-2500:])
        raise
