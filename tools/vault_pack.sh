#!/data/data/com.termux/files/usr/bin/bash
# Termux par chalao: secrets.env (plain) se vault.enc (encrypted) banata hai.
# secrets.env KABHI commit mat karo -- isi liye .gitignore me hai.
set -euo pipefail
cd "$(dirname "$0")/.."
test -f secrets.env || { echo "Pehle secrets.env banao (secrets.env.example dekho)."; exit 1; }
test -n "${VAULT_KEY:-}" || { echo "VAULT_KEY env set karo (wahi jo GitHub secret me daaloge)."; exit 1; }
openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -in secrets.env -k "$VAULT_KEY" -out vault.enc
echo "vault.enc bana. Isse commit karo, secrets.env ko NAHI."
