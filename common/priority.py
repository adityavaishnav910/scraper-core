"""
common/priority.py - MyDatabase bot ke /find command ka "pehle ye dekho" queue.

Bot me:   /find cgbse 1223012345            (ek value)
          /find cgbse 111 222 333           (kai values)
          file bhejo, caption: /find udise  (file ki har line ek value)

Queue file : state/priority_<job>.txt        (sirf /find likhta hai, append-only)
Done file  : state/priority_done_<job>.txt   (sirf script likhti hai, append-only)
Dono alag file hain, isliye alag-alag runner par chalne par git conflict nahi banta.

Script me aise use karo (apne loop ke har item/batch se pehle):

    from common import priority
    for tok, val in priority.pending(JOB):
        process_one(val)              # script ka apna wahi function jo ek item karta hai
        priority.done(JOB, tok)       # tabhi, jab kaam ho gaya
"""
import os
import time

STATE = os.environ.get("STATE_DIR", "state")
_seq = [0]


def _q(job):
    return os.path.join(STATE, "priority_%s.txt" % job)


def _d(job):
    return os.path.join(STATE, "priority_done_%s.txt" % job)


def _lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [l.rstrip("\n") for l in f if l.strip()]
    except Exception:
        return []


def add(job, values):
    """Queue me values jodo (runner ka /find use karta hai). Kitne jude, wo wapas."""
    os.makedirs(STATE, exist_ok=True)
    n = 0
    with open(_q(job), "a", encoding="utf-8") as f:
        for v in values:
            v = str(v).strip()
            if not v:
                continue
            _seq[0] += 1
            f.write("%d%03d|%s\n" % (int(time.time()), _seq[0] % 1000, v))
            n += 1
    return n


def pending(job):
    """[(token, value), ...] jo abhi baaki hain, kram me."""
    done = set(_lines(_d(job)))
    out, seen = [], set()
    for line in _lines(_q(job)):
        if line in done:
            continue
        tok, _, val = line.partition("|")
        if not val or val in seen:
            continue
        seen.add(val)
        out.append((line, val))
    return out


def done(job, token):
    """Is item ka kaam ho gaya."""
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(_d(job), "a", encoding="utf-8") as f:
            f.write(token + "\n")
        return True
    except Exception:
        return False
