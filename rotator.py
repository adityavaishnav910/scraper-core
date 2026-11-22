"""Purana bot-rotator hata diya gaya. Ab common/tgshim.py har script ka apna bot lagata hai.
Ye sirf purane import ke liye khali jagah hai."""
import os

CH = os.environ.get("CHANNEL_ID", "")


class Rotator:
    def __init__(self, batch=1):
        self.batch = batch

    def token(self):
        return "dummy"

    def api(self):
        return "https://api.telegram.org/bot" + self.token()

    def advance(self):
        pass

    def unit_done(self):
        pass
