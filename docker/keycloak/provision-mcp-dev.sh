#!/usr/bin/env bash
# Run inside the Keycloak container with the realm JSON on stdin.
set -euo pipefail

config=$(mktemp)
trap 'rm -f -- "$config"' EXIT

kc() {
  /opt/keycloak/bin/kcadm.sh "$@" --config "$config"
}

kc config credentials --server http://localhost:8080 --realm master \
  --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD"

if kc get realms/mcp-dev --fields realm >/dev/null 2>&1; then
  echo 'Keycloak realm mcp-dev already exists.'
else
  kc create realms -f -
fi
