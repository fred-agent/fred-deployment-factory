#!/usr/bin/env bash
set -euo pipefail
umask 077

state="$(cd -- "$(dirname -- "$0")/.." && pwd)/.mock-mcp-oauth"
mkdir -p -- "$state"
scratch=$(mktemp -d "$state/.prepare.XXXXXX")
trap 'rm -rf -- "$scratch"' EXIT

if ! openssl x509 -in "$state/server.pem" -checkend 3600 -noout >/dev/null 2>&1; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
    -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
    -keyout "$scratch/key.pem" -out "$scratch/cert.pem" 2>"$scratch/openssl.log" ||
    { cat "$scratch/openssl.log" >&2; exit 1; }
  cat "$scratch/cert.pem" "$scratch/key.pem" > "$scratch/server.pem"
  mv -- "$scratch/server.pem" "$state/server.pem"
fi
openssl x509 -in "$state/server.pem" -out "$scratch/server.crt"
mv -- "$scratch/server.crt" "$state/server.crt"

if [[ ! -s "$state/fernet.key" ]]; then
  openssl rand -base64 32 | tr '/+' '_-' > "$scratch/fernet.key"
  mv -- "$scratch/fernet.key" "$state/fernet.key"
fi

system_ca=${SSL_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}
if [[ "$system_ca" == "$state/ca-bundle.pem" || ! -r "$system_ca" ]]; then
  system_ca=/etc/ssl/certs/ca-certificates.crt
  [[ -r "$system_ca" ]] || system_ca=/etc/ssl/cert.pem
fi
{
  if [[ -r "$system_ca" ]]; then
    cat "$system_ca"
    printf '\n'
  fi
  cat "$state/server.crt"
} > "$scratch/ca-bundle.pem"
mv -- "$scratch/ca-bundle.pem" "$state/ca-bundle.pem"

{
  printf 'export SSL_CERT_FILE=%q\n' "$state/ca-bundle.pem"
  printf 'export FRED_MCP_OAUTH_ENCRYPTION_KEY=%q\n' "$(<"$state/fernet.key")"
} > "$scratch/fred.env"
mv -- "$scratch/fred.env" "$state/fred.env"
