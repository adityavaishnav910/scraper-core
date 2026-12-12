# scraper-core

Automation scripts jo mere personal government-portal accounts/records query karke
result Telegram par deliver karte hain. Yahan 7 scripts hain, saath me ek shared
controller (`runner_main.py`) jo GitHub Actions ya Termux par inhe chalata hai.

## Structure

- `udise.py`, `cgbse_marksheet-4.py`, `dpvcollage.py`, `cspdcl_bp-1.py`,
  `bhuiyan_master.py`, `bhunaksha_scraper.py` — asli scraper scripts
- `common/` — shared helper package (Telegram notify, priority-queue, sharding)
- `botstats.py`, `rotator.py`, `captcha_ocr.py`, `ddd_ocr.py` — chhote helper modules
- `data/` — input lists (roll numbers, khasra numbers waghera)
- `state/` — runtime progress/state files (auto-generated, git me auto-sync hoti hai)
- `tools/` — vault encrypt/decrypt scripts; `tools/archive/` purane one-off patches
- `config.json` — kaun sa script kis group me, kitni der me chalega
- `runner_main.py` — GitHub Actions entrypoint; sabhi scripts manage karta hai,
  auto-restart/backoff, Telegram se control (`/status`, `/logs`, `/find`,
  `/pause`, `/resume`, `/restart`, `/pull`, `/put`, `/get`, `/ls`)

## Chalane ka tareeka

GitHub Actions (`scraper-runner` repo) is repo ko checkout karke
`python runner_main.py` chalata hai, `GROUP` env se tay hota hai konsa set
chalega (`main` / `bh_a` / `bh_b` / `bhunaksha`).

Manually (Termux) kisi ek script ko test karne ke liye, seedha us file ko
isi folder se chalao, jaise `python3 udise.py` — koi extra setup nahi chahiye.

## Secrets

Sabhi bot tokens/credentials GitHub Secrets (`scraper-runner` repo) me hain,
is repo me kabhi commit nahi hote. `data/` me sirf non-sensitive candidate
lists hain (student/record ID guesses), koi actual personal data commit
nahi hota.
