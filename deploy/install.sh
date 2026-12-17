#!/usr/bin/env bash
# Ubuntu 24.04, systemd, Caddy installed on the host. One dedicated HTTPS hostname.
set -Eeuo pipefail
export LC_ALL=C.UTF-8
cd "$(dirname "$(realpath "$0")")/.."
domain="${1:-}"
fail(){ printf 'Ошибка: %s\n' "$*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Запустите установку от root.'
[[ $domain =~ ^([a-z0-9][a-z0-9-]*\.)+[a-z0-9][a-z0-9-]*$ && ${#domain} -le 253 ]] || fail 'Укажите отдельное доменное имя без https:// и пути.'
config=/etc/caddy/Caddyfile
site=/etc/caddy/wabco-reports.caddy
home=/opt/wabco-reports
etc=/etc/wabco-reports
unit=/etc/systemd/system/wabco-reports.service
imp="import $site"
[[ -s $config && ! -L $config ]] || fail "Проверьте $config. Файл должен быть обычным."
systemctl is-active --quiet caddy || fail 'Служба caddy не запущена.'
command -v caddy >/dev/null
command -v ss >/dev/null
exec 8>/run/lock/wabco-reports.lock
flock -n 8 || fail 'Установка уже выполняется.'
if [[ -e "$site" ]] && ! grep -Fxq '# Managed by WabcoReports' "$site"; then fail "$site уже занят."; fi
if [[ -e "$unit" ]] && ! grep -Fq 'Description=WabcoReports PDF service' "$unit"; then fail "Файл службы $unit занят."; fi
if [[ -e "$home/current" && ! -L "$home/current" ]]; then fail "$home/current уже занят."; fi
if [[ ! -e "$site" ]] && grep -Fq "$domain" "$config"; then fail "Проверьте существующую запись $domain в $config."; fi
if ! systemctl is-active --quiet wabco-reports && [[ -n "$(ss -Hltn 'sport = :18082')" ]]; then fail 'Порт 18082 уже занят.'; fi
if [[ -f "$etc/service.env" ]] && ! grep -Fxq "WABCO_ORIGIN=https://$domain" "$etc/service.env"; then fail 'Домен не совпадает с текущей установкой. Проверьте /etc/wabco-reports/service.env.'; fi
printf 'Проверка DNS для %s\n' "$domain"
getent ahosts "$domain" | awk '!seen[$1]++{print $1}' || fail 'Домен пока не разрешается в DNS. Настройте DNS и повторите.'
caddy validate --config "$config" --adapter caddyfile
if ! /usr/bin/python3 -c 'import uvicorn,reportlab' 2>/dev/null || ! command -v pdftotext >/dev/null || ! command -v curl >/dev/null; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3 python3-reportlab python3-uvicorn poppler-utils curl
fi
/usr/bin/python3 -c 'import sys; assert sys.version_info>=(3,10); import uvicorn, reportlab'
/usr/bin/python3 -B -m unittest discover -s tests -p 'test_*.py'
if ! id -u wabco-reports >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin wabco-reports
fi
install -d -o root -g wabco-reports -m 0750 "$etc"
install -d -m 0755 "$home" "$home/releases"
install -d -m 0700 /var/backups/wabco-reports
backup=$(mktemp -d /var/backups/wabco-reports/install.XXXXXXXX)
echo "Копия конфигурации для отката: $backup"
cp -p "$config" "$backup/Caddyfile"
for old in "$site" "$unit" "$etc/service.env"; do
    if [[ -e "$old" ]]; then cp -p "$old" "$backup/"; fi
done
readlink "$home/current" > "$backup/previous" || true
systemctl is-enabled --quiet wabco-reports 2>/dev/null && touch "$backup/enabled"
systemctl is-active --quiet wabco-reports 2>/dev/null && touch "$backup/running"
rev=$(mktemp -d "$home/releases/app.XXXXXXXX")
chmod 0755 "$rev"
install -d -m 0755 "$rev/static" "$rev/fonts"
install -m 0644 web.py worker.py report.py odr.py manage.py "$rev/"
install -m 0644 static/* "$rev/static/"
install -m 0644 fonts/* "$rev/fonts/"
if [[ ! -f "$etc/users.json" ]]; then
    [[ -t 0 ]] || fail 'Для задания пароля откройте интерактивный терминал.'
    /usr/bin/python3 -B "$rev/manage.py" set admin
fi
runuser -u wabco-reports -- /usr/bin/python3 -B "$rev/manage.py" list >/dev/null
install -m 0700 deploy/rollback.sh "$backup/rollback.sh"
rollback(){
    trap - ERR INT TERM
    echo 'Установка не завершена. Восстанавливаю предыдущую конфигурацию.' >&2
    bash "$backup/rollback.sh" || echo "Проверьте конфигурацию в $backup" >&2
    exit 1
}
trap rollback ERR INT TERM
printf 'WABCO_ORIGIN=https://%s\n' "$domain" > "$etc/service.env"
chmod 0640 "$etc/service.env"
ln -s "$rev" "$rev.next"
mv -Tf "$rev.next" "$home/current"
install -m 0644 deploy/wabco-reports.service "$unit"
systemctl daemon-reload
systemctl enable wabco-reports
systemctl restart wabco-reports
ok=0
for n in {1..20}; do
    if curl --noproxy '*' -fsS --max-time 2 -H "Host: $domain" http://127.0.0.1:18082/api/session 2>/dev/null | grep -q '"user": null'; then ok=1;break;fi
    sleep 1
done
if (( ! ok )); then echo 'Не удалось запустить WabcoReports.' >&2; rollback; fi
sed "s/@DOMAIN@/$domain/g" deploy/site.caddy > "$site"
chmod 0644 "$site"
if ! grep -Fxq "$imp" "$config"; then printf '\n%s\n' "$imp" >> "$config";fi
caddy validate --config "$config" --adapter caddyfile
systemctl reload caddy
trap - ERR INT TERM
echo "Служба запущена. Откат сразу после установки: bash $backup/rollback.sh"
echo "Вход: https://$domain/   Логин первой установки: admin"
for n in {1..12}; do
    if curl --noproxy '*' --resolve "$domain:443:127.0.0.1" --max-time 4 -fsS "https://$domain/api/session" 2>/dev/null | grep -q '"user": null'; then
        echo 'HTTPS и форма входа отвечают.';exit 0
    fi
    sleep 2
done
echo 'Служба работает локально, но HTTPS пока не подтверждён. Проверьте DNS и журнал Caddy.' >&2
echo "curl -fsS https://$domain/api/session" >&2
echo 'journalctl -u caddy -n 30 --no-pager' >&2
exit 2
