#!/bin/bash
# Allow public HTTP to nginx (port 80) on superkino-rd.
# Required: host iptables had DROP/REJECT for tcp/80 (legacy CF-WHITELIST / fail2ban).
# Run on VPS as root: sudo bash deploy/nginx/iptables-superkino-http.sh

set -euo pipefail
COMMENT="superkino-public-http"
if iptables -C INPUT -p tcp --dport 80 -j ACCEPT -m comment --comment "$COMMENT" 2>/dev/null; then
  echo "Rule already present"
else
  iptables -I INPUT 22 -p tcp --dport 80 -j ACCEPT -m comment --comment "$COMMENT"
  echo "Inserted ACCEPT tcp/80"
fi
if command -v netfilter-persistent >/dev/null; then
  netfilter-persistent save
fi
