#!/usr/bin/env bash
# Instalator izolowanego skanera Perelki v3 na serwerze Linux (Ubuntu/Debian).
# Uruchom jako root: sudo bash scripts/install_linux_server.sh
set -euo pipefail

USER_NAME="perelki"
HOME_DIR="/home/${USER_NAME}"
REPO_DIR="${HOME_DIR}/perelki"
REPO_URL="https://github.com/bezsnu1/perelki.git"

if [ "$(id -u)" -ne 0 ]; then
  echo "Uruchom jako root (sudo)." >&2
  exit 1
fi

apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git

if ! id -u "${USER_NAME}" >/dev/null 2>&1; then
  useradd -m -s /bin/bash "${USER_NAME}"
fi
chmod 700 "${HOME_DIR}"

if [ ! -d "${REPO_DIR}/.git" ]; then
  su - "${USER_NAME}" -c "git clone '${REPO_URL}' '${REPO_DIR}'"
else
  su - "${USER_NAME}" -c "cd '${REPO_DIR}' && git pull --rebase"
fi

su - "${USER_NAME}" -c "cd '${REPO_DIR}' && python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt"

if [ ! -f "${REPO_DIR}/.env" ]; then
  cat > "${REPO_DIR}/.env" <<'EOF'
# Wpisz tokeny (plik ma uprawnienia 600, nie trafia do gita):
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_CHAT_ID=
EOF
  chown "${USER_NAME}:${USER_NAME}" "${REPO_DIR}/.env"
  chmod 600 "${REPO_DIR}/.env"
fi

# 1. Pelny skan co godzine (minuta :25, Europe/Warsaw)
cat > /etc/systemd/system/perelki-full.service <<EOF
[Unit]
Description=Perelki v3 - pelny skan sklepow PL+UE
After=network-online.target

[Service]
Type=oneshot
User=${USER_NAME}
WorkingDirectory=${REPO_DIR}
Environment=PERELKI_DEPLOY_DIR=${REPO_DIR}
ExecStart=${REPO_DIR}/.venv/bin/python ${REPO_DIR}/scripts/sync_tandem.py
Nice=19
CPUQuota=100%
MemoryMax=512M
IOSchedulingClass=idle
EOF

cat > /etc/systemd/system/perelki-full.timer <<EOF
[Unit]
Description=Perelki v3 - pelny skan co godzine

[Timer]
OnCalendar=*-*-* *:25:00 Europe/Warsaw
Persistent=true

[Install]
WantedBy=timers.target
EOF

# 2. Szybki skan bledow cenowych co 10 minut (tylko Shopify/JSON, ~10 sekund)
cat > /etc/systemd/system/perelki-fast.service <<EOF
[Unit]
Description=Perelki v3 - szybki skan bledow cenowych (--fast)
After=network-online.target

[Service]
Type=oneshot
User=${USER_NAME}
WorkingDirectory=${REPO_DIR}
Environment=PERELKI_DEPLOY_DIR=${REPO_DIR}
ExecStart=${REPO_DIR}/.venv/bin/python ${REPO_DIR}/scripts/run_local.py --once --fast
Nice=19
CPUQuota=100%
MemoryMax=384M
IOSchedulingClass=idle
EOF

cat > /etc/systemd/system/perelki-fast.timer <<EOF
[Unit]
Description=Perelki v3 - szybki skan co 10 minut

[Timer]
OnCalendar=*:0/10
Persistent=false

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now perelki-full.timer perelki-fast.timer
echo "Gotowe. Aktywne timery:"
systemctl list-timers --all | grep perelki || true
