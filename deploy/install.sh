#!/usr/bin/env bash
# Installs or updates SalonSphere on a fresh Ubuntu 24.04 server.
#
#   sudo bash deploy/install.sh book.example.com      first installation
#   sudo bash deploy/install.sh                       update, keeping settings and data
#
# Safe to run again. Settings are in /etc/salonsphere/settings.env.
set -Eeuo pipefail
export PATH=/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin
umask 022

SOURCE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
HOME_DIR=/opt/salonsphere
SETTINGS=/etc/salonsphere/settings.env
PYTHON=/usr/bin/python3.12

say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nSTOPPED: %s\n' "$*" >&2; exit 1; }
trap 'printf "\nSTOPPED at line %s. Fix the error above and run this again. Your data has not been removed.\n" "$LINENO" >&2' ERR
as_app() { runuser -u salonsphere -- env HOME="$HOME_DIR/cache" "$@"; }
as_postgres() { (cd / && runuser -u postgres -- "$@"); }

[[ $EUID -eq 0 ]] || fail "Run this with sudo."
. /etc/os-release
[[ ${ID:-} == ubuntu && ${VERSION_ID:-} == 24.04 ]] || fail "This installer is for Ubuntu 24.04. This server has ${PRETTY_NAME:-another system}."

DOMAIN=${1:-}
if [[ -z $DOMAIN && -f $SETTINGS ]]; then
    DOMAIN=$(sed -n 's#^PUBLIC_URL=https://##p' "$SETTINGS" | tail -n 1)
fi
DOMAIN=${DOMAIN,,}
[[ $DOMAIN =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]$ ]] || fail "Give your web address without https://, for example: sudo bash deploy/install.sh book.example.com"

say "Installing system software"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq --no-install-recommends postgresql python3.12-venv nodejs npm caddy rsync nano ca-certificates

ADDRESS=$(getent ahostsv4 "$DOMAIN" | awk 'NR==1 {print $1}' || true)
if [[ -z $ADDRESS ]]; then
    echo "WARNING: $DOMAIN does not point to any server yet. HTTPS starts working after you add the DNS record."
elif ! hostname -I | tr ' ' '\n' | grep -qxF "$ADDRESS"; then
    echo "NOTE: $DOMAIN points to $ADDRESS. Check that this is the public address of this server."
fi

say "Preparing folders and the database"
id salonsphere &>/dev/null || useradd --system --home-dir "$HOME_DIR" --shell /usr/sbin/nologin salonsphere
install -d -m 755 "$HOME_DIR" "$HOME_DIR/app" /etc/salonsphere
install -d -m 750 -o salonsphere -g salonsphere "$HOME_DIR/cache" "$HOME_DIR/build"
install -d -m 700 /var/backups/salonsphere
systemctl enable --now postgresql

if [[ ! -f $SETTINGS ]]; then
    DB_PASSWORD=$(openssl rand -hex 24)
    if [[ $(as_postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname = 'salonsphere'") != 1 ]]; then
        as_postgres psql -qc "CREATE ROLE salonsphere LOGIN"
    fi
    # Through standard input, so the password is not visible in the process list.
    as_postgres psql -q <<<"ALTER ROLE salonsphere PASSWORD '$DB_PASSWORD'"
    (umask 077; cat >"$SETTINGS.new" <<EOF
DATABASE_URL=postgresql+psycopg://salonsphere:$DB_PASSWORD@localhost:5432/salonsphere
JWT_SECRET=$(openssl rand -hex 32)
PUBLIC_URL=https://$DOMAIN
CORS_ORIGINS=https://$DOMAIN
COOKIE_SECURE=true
# Set to true to let owners sign up on the website. Set up email first, so their address is confirmed.
ALLOW_REGISTRATION=false
API_DOCS=false

# Email. After changing this file run: sudo salonsphere restart
SMTP_HOST=
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
EOF
    )
    chown root:salonsphere "$SETTINGS.new" && chmod 640 "$SETTINGS.new" && mv "$SETTINGS.new" "$SETTINGS"
else
    sed -i "s#^PUBLIC_URL=.*#PUBLIC_URL=https://$DOMAIN#; s#^CORS_ORIGINS=.*#CORS_ORIGINS=https://$DOMAIN#" "$SETTINGS"
    chown root:salonsphere "$SETTINGS" && chmod 640 "$SETTINGS"
fi
# Settings that came with later versions.
(umask 077
    grep -q '^ENVIRONMENT=' "$SETTINGS" || printf '\n# Refuses to start with unsafe settings.\nENVIRONMENT=production\n' >>"$SETTINGS"
    grep -q '^APP_NAME=' "$SETTINGS" || printf '# The product name. After changing it, run the installer again.\nAPP_NAME=SalonSphere\n' >>"$SETTINGS"
    grep -q '^CONTACT_EMAIL=' "$SETTINGS" || printf '# The contact form on the front page.\nCONTACT_EMAIL=salirazakazmi@gmail.com\nCONTACT_WHATSAPP=+923002490022\n' >>"$SETTINGS"
    grep -q '^DATA_KEY=' "$SETTINGS" || printf '# Encrypts saved WhatsApp tokens. Keep it.\nDATA_KEY=%s\n' "$(openssl rand -hex 32)" >>"$SETTINGS"
    grep -q '^WHATSAPP_APP_SECRET=' "$SETTINGS" || printf '# Only if all salons share one Meta app. See docs/WHATSAPP.md.\nWHATSAPP_APP_SECRET=\n' >>"$SETTINGS")
if [[ $(as_postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = 'salonsphere'") != 1 ]]; then
    as_postgres createdb -O salonsphere salonsphere
fi

say "Building the web pages"
rsync -a --delete --exclude node_modules --exclude dist --chown=salonsphere:salonsphere "$SOURCE/frontend/" "$HOME_DIR/build/"
# An empty VITE_API_URL makes the pages use their own address, and Caddy passes /api on.
(cd "$HOME_DIR/build" && as_app npm ci --no-fund --no-audit && as_app env VITE_API_URL= APP_NAME="$(sed -n 's/^APP_NAME=//p' "$SETTINGS" | tail -n 1)" npm run build)

say "Installing the backend"
[[ -x $HOME_DIR/venv/bin/python ]] || "$PYTHON" -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/python" -m pip install -q --disable-pip-version-check -r "$SOURCE/backend/requirements.txt"

# Checked before the running version is stopped.
(cd "$SOURCE/backend" && PYTHONDONTWRITEBYTECODE=1 "$HOME_DIR/venv/bin/python" -c '
import sys
from app.config import Settings, production_problems
problems = production_problems(Settings(_env_file=sys.argv[1]))
print("\n".join(f"- {text}" for text in problems))
sys.exit(bool(problems))' "$SETTINGS") || fail "Correct the settings above in $SETTINGS, then run this again. The running version was not stopped."

install -m 755 "$SOURCE/deploy/salonsphere" /usr/local/bin/salonsphere
if [[ -f $HOME_DIR/app/backend/alembic.ini ]]; then
    say "Backing up before the update"
    /usr/local/bin/salonsphere backup
fi
systemctl stop salonsphere 2>/dev/null || true
rsync -a --delete --exclude __pycache__ --exclude .venv --chown=root:root "$SOURCE/backend/" "$HOME_DIR/app/backend/"
rsync -a --delete --chown=root:root "$HOME_DIR/build/dist/" "$HOME_DIR/web/"
chmod -R a+rX "$HOME_DIR/app" "$HOME_DIR/web"
ln -sfn "$SETTINGS" "$HOME_DIR/app/.env"
(cd "$HOME_DIR/app/backend" && as_app env PYTHONDONTWRITEBYTECODE=1 "$HOME_DIR/venv/bin/python" -m alembic upgrade head)

say "Starting services"
install -m 644 "$SOURCE"/deploy/salonsphere.service "$SOURCE"/deploy/salonsphere-backup.service "$SOURCE"/deploy/salonsphere-backup.timer /etc/systemd/system/
if [[ -f /etc/caddy/Caddyfile ]] && ! grep -q "Written by SalonSphere" /etc/caddy/Caddyfile; then
    cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.before-salonsphere"
fi
sed "s/__DOMAIN__/$DOMAIN/" "$SOURCE/deploy/Caddyfile" >/etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1 || fail "The Caddy settings are not valid. Run: caddy validate --config /etc/caddy/Caddyfile"
systemctl daemon-reload
systemctl enable salonsphere salonsphere-backup.timer caddy
systemctl restart salonsphere salonsphere-backup.timer caddy

for _ in $(seq 30); do
    if "$PYTHON" -c "import urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:8000/health/ready', timeout=2)" 2>/dev/null; then
        say "SalonSphere is running at https://$DOMAIN"
        echo "First time? Create your salon with:  sudo salonsphere create-salon"
        echo "Other commands:                      sudo salonsphere help"
        exit 0
    fi
    sleep 1
done
fail "The backend did not start. See: sudo salonsphere logs"
