#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
test -s Caddyfile && test -f previous || { echo 'Запустите копию rollback.sh из выбранной резервной директории.'; exit 1; }
home=/opt/wabco-reports
unit=/etc/systemd/system/wabco-reports.service
site=/etc/caddy/wabco-reports.caddy
env=/etc/wabco-reports/service.env
systemctl stop wabco-reports 2>/dev/null || true
if [[ ! -e enabled ]]; then systemctl disable wabco-reports 2>/dev/null || true;fi
cp -p Caddyfile /etc/caddy/Caddyfile
for path in "$site" "$unit" "$env"; do
    base=$(basename "$path")
    if [[ -f "$base" ]]; then cp -p "$base" "$path"; else rm -f "$path"; fi
done
if [[ -s previous ]]; then ln -sfnT "$(cat previous)" "$home/current"; elif [[ -L "$home/current" ]]; then unlink "$home/current"; fi
systemctl daemon-reload
if [[ -f enabled ]]; then systemctl enable wabco-reports; fi
if [[ -f running ]]; then systemctl start wabco-reports; fi
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && systemctl reload caddy
