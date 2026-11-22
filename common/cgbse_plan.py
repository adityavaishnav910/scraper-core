"""
common/cgbse_plan.py - CGBSE ke 10 lakh roll numbers ko "block-wise probing" se tez karna.

Soch (malik ka tareeka):
  * roll = 4 digit prefix (jaise 1223) + baaki 6 digit. Har prefix ka ek hi saal hota hai (1223 -> 2022).
    Ek baar roll FOUND ho gaya to us prefix ke baaki saare rolls par SIRF wahi saal try hota hai
    (26 saal x 3 captcha ki jagah 1 saal x 3 captcha).
  * baaki 6 digit ko blocks me todte hain: 10 block (1 lakh) -> 100 block (10 hazaar) -> 1000 block (hazaar)
    -> 1000 block (hazaar). Har block me kuch roll (SAMPLES, default 5) check hote hain.
    Jis block me koi FOUND mila wahi "zinda" hai aur use agle chhote level me todte hain;
    sabse chhote (1000 wale) zinda block ka har roll check hota hai (kuch chhutta nahi).
  * jis block ke SAMPLES sab "nahi mila" ho wo "mara hua" -- use chhod dete hain,
    par sab kuch ke baad ek baar naye samples se dobara chance dete hain, aur list Telegram par bhejte hain.
  * sab kuch state/ ki progress file se nikalta hai, isliye 6 ghante ke restart ke baad wahi se aage badhta hai.
"""
import bisect
import json
import os
from collections import deque

STATE = os.environ.get("STATE_DIR", "state")
PREFIX_LEN = 4
HINTS = {"1223": "2022"}        # malik ne bataya: pehle yahi saal try karo (jab tak asli FOUND na mile)
SEEDS = ["1223124980"]          # pakka maujood roll -- sabse pehle yahi check hota hai
SAMPLES = int(os.environ.get("CGBSE_PROBE_SAMPLES", "5"))
LEAF_DIGITS = int(os.environ.get("CGBSE_LEAF_DIGITS", "3"))   # 3 => 1000 roll ka sabse chhota block
ALL_YEARS = os.environ.get("CGBSE_ALL_YEARS", "") == "1"      # 1 => saal wali shortcut band

FOUND = set()                   # is run me jin rolls ka result mila
PLAN_FINISHED = False
_MAP_PATH = os.path.join(STATE, "cgbse_prefix_year.json")
BLOCKS_PATH = os.path.join(STATE, "cgbse_blocks.json")


def _load_map():
    try:
        with open(_MAP_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


_MAP = _load_map()


def learn(roll, year):
    """Roll FOUND hua: prefix -> saal yaad rakho."""
    FOUND.add(str(roll))
    p = str(roll)[:PREFIX_LEN]
    if _MAP.get(p) == str(year):
        return
    _MAP[p] = str(year)
    try:
        os.makedirs(STATE, exist_ok=True)
        tmp = _MAP_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_MAP, f, indent=1, sort_keys=True)
        os.replace(tmp, _MAP_PATH)
    except Exception:
        pass


def years_for(roll, all_years, preferred=None):
    """Is roll ke liye saal ka kram. Prefix ka saal pata ho to sirf wahi."""
    all_years = list(all_years)
    if roll is None or ALL_YEARS:
        first = preferred if preferred in all_years else None
    else:
        p = str(roll)[:PREFIX_LEN]
        y = _MAP.get(p)
        if y in all_years:
            return [y]
        h = HINTS.get(p)
        first = h if h in all_years else (preferred if preferred in all_years else None)
    return ([first] + [x for x in all_years if x != first]) if first else all_years


class Plan:
    def __init__(self, all_rolls, done, notify=None, samples=SAMPLES, leaf_digits=LEAF_DIGITS):
        self.rolls = sorted(set(str(r) for r in all_rolls))
        self.rollset = set(self.rolls)
        self.st = dict(done) if isinstance(done, dict) else {str(r): "" for r in done}
        self.notify = notify
        self.samples = samples
        self.queue = deque()
        self.yielded = set()
        self.phase = "seeds"
        self.active = []
        self.scan_blocks = []
        self.dead, self.unres, self.scanned = [], [], []
        self.second_done = False
        self.second_list = []
        self.finished = False
        lens = {len(r) for r in self.rolls}
        self.plain = (len(lens) != 1) or not self.rolls
        if not self.plain:
            n = lens.pop()
            common = os.path.commonprefix([self.rolls[0], self.rolls[-1]])
            self.leaf_len = max(len(common) + 1, n - leaf_digits)

    # ------------------------------------------------------------ helpers
    def _range(self, prefix):
        return (bisect.bisect_left(self.rolls, prefix),
                bisect.bisect_left(self.rolls, prefix + "~"))

    def _stats(self, prefix):
        lo, hi = self._range(prefix)
        hit = obs = 0
        for r in self.rolls[lo:hi]:
            s = self.st.get(r)
            if s is None:
                continue
            obs += 1
            if str(s).startswith("FOUND"):
                hit += 1
        return lo, hi, hit, obs

    def _pick(self, lo, hi, need, salt):
        n = hi - lo
        if n <= 0 or need <= 0:
            return []
        off = (sum(ord(c) for c in salt) % 997) / 997.0
        out, tries, j = [], 0, 0
        while len(out) < need and tries < 40 + 10 * need:
            tries += 1
            if j == 0:
                idx = 0
            elif j == 1:
                idx = n - 1
            else:
                idx = int(((j * 0.6180339887498949 + off) % 1.0) * n)
            j += 1
            r = self.rolls[lo + min(idx, n - 1)]
            if r in self.st or r in self.yielded or r in out:
                continue
            out.append(r)
        return out

    def _children(self, prefix):
        out = []
        for d in "0123456789":
            lo, hi = self._range(prefix + d)
            if hi > lo:
                out.append(prefix + d)
        return out

    def _expand(self, alive):
        """zinda blocks -> (chhote blocks jo probe honge, leaf blocks jo poore scan honge)"""
        nxt, leaves = [], []
        for p in alive:
            if len(p) >= self.leaf_len:
                leaves.append(p)
            else:
                nxt += self._children(p)
        return nxt, leaves

    # ------------------------------------------------------------ state machine
    def _advance(self):
        while not self.queue:
            ph = self.phase
            if ph == "seeds":
                for r in SEEDS:
                    if r in self.rollset and r not in self.st:
                        self.queue.append(r)
                if self.plain:
                    self.queue.extend(r for r in self.rolls if r not in self.st)
                    self.phase = "end"
                else:
                    self.active = self._children(os.path.commonprefix([self.rolls[0], self.rolls[-1]]))
                    self.phase = "issue"
            elif ph == "issue":
                for p in self.active:
                    lo, hi, hit, obs = self._stats(p)
                    if hit or obs >= self.samples:
                        continue
                    self.queue.extend(self._pick(lo, hi, self.samples - obs, p))
                self.phase = "eval"
            elif ph == "eval":
                alive = []
                for p in self.active:
                    lo, hi, hit, obs = self._stats(p)
                    if hit:
                        alive.append(p)
                    elif obs >= self.samples or hi - lo <= obs:
                        self.dead.append(p)
                    else:
                        self.unres.append(p)
                self.active, leaves = self._expand(alive)
                self.scan_blocks += leaves
                self.phase = "issue" if self.active else "scan"
            elif ph == "scan":
                for p in self.scan_blocks:
                    lo, hi = self._range(p)
                    self.scanned.append(p)
                    self.queue.extend(r for r in self.rolls[lo:hi]
                                      if r not in self.st and r not in self.yielded)
                self.scan_blocks = []
                self.phase = "second"
            elif ph == "second":
                if self.second_done or not (self.dead or self.unres):
                    self.phase = "end"
                    continue
                self.second_done = True
                self.second_list = list(self.dead) + list(self.unres)
                self.dead, self.unres = [], []
                for p in self.second_list:
                    lo, hi, hit, obs = self._stats(p)
                    self.queue.extend(self._pick(lo, hi, self.samples, p + "#2"))
                self.phase = "second_eval"
            elif ph == "second_eval":
                revived, still = [], []
                for p in self.second_list:
                    lo, hi, hit, obs = self._stats(p)
                    (revived if hit else still).append(p)
                for p in still:
                    lo, hi, hit, obs = self._stats(p)
                    (self.dead if obs >= self.samples or hi - lo <= obs else self.unres).append(p)
                self.active, leaves = self._expand(revived)
                self.scan_blocks += leaves
                self.phase = "issue" if self.active else "scan"
            elif ph == "end":
                self._finish()
                return

    def _finish(self):
        global PLAN_FINISHED
        if self.finished:
            return
        self.finished = True
        PLAN_FINISHED = True
        txt = self.summary()
        print("[PLAN] " + txt.replace("\n", "\n[PLAN] "))
        try:
            os.makedirs(STATE, exist_ok=True)
            with open(BLOCKS_PATH, "w", encoding="utf-8") as f:
                json.dump({"dead": self.dead, "unresolved": self.unres, "scanned": self.scanned},
                          f, indent=1)
        except Exception:
            pass
        if self.notify:
            try:
                self.notify(txt)
            except Exception:
                pass

    # ------------------------------------------------------------ public
    def next_roll(self):
        while True:
            if not self.queue:
                self._advance()
            if not self.queue:
                return None
            r = self.queue.popleft()
            if r in self.st or r in self.yielded:
                continue
            self.yielded.add(r)
            return r

    def report(self, roll, result):
        """result = process_one ka natija (DONE / RETRY / STOP)."""
        if result != "DONE":
            return
        self.st[roll] = "FOUND_" if roll in FOUND else "NOT_FOUND_ANY_YEAR"

    def summary(self):
        def size(p):
            lo, hi = self._range(p)
            return hi - lo
        dead_rolls = sum(size(p) for p in self.dead)
        unres_rolls = sum(size(p) for p in self.unres)
        found = sum(1 for s in self.st.values() if str(s).startswith("FOUND"))
        lines = ["CGBSE block-plan poora: FOUND %d roll | poore scan hue %d chhote block" % (found, len(self.scanned)),
                 "Chhode gaye (sab samples me nahi mila): %d block = %d roll" % (len(self.dead), dead_rolls)]
        if self.unres:
            lines.append("Faisla nahi ho paya (captcha/error): %d block = %d roll" % (len(self.unres), unres_rolls))
        lines.append("List: state/cgbse_blocks.json")
        return "\n".join(lines)
