#!/usr/bin/env bash
# GitHub Actions ke andar chalta hai: vault.enc -> env vars (export) + log-mask.
set -euo pipefail
cd "$(dirname "$0")/.."
test -f vault.enc || { echo "vault.enc nahi mila"; exit 1; }
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in vault.enc -k "$VAULT_KEY" -out /tmp/vault.env
while IFS='=' read -r k v; do
  [ -z "$k" ] && continue
  case "$k" in \#*) continue ;; esac
  echo "::add-mask::$v"
  echo "$k=$v" >> "$GITHUB_ENV"
done < /tmp/vault.env
rm -f /tmp/vault.env
echo "Vault khula aur env/mask ho gaya."
