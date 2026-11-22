"""Script ne poora kaam kar liya -> state/<JOB>.done bana do (runner use dobara nahi chalayega)."""
import os


def mark(job=None):
    j = job or os.environ.get("JOB_NAME", "")
    if not j:
        return False
    d = os.environ.get("STATE_DIR", "state")
    try:
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "%s.done" % j), "w") as f:
            f.write("done\n")
        return True
    except Exception:
        return False
