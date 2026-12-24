#!/usr/bin/env bash
# Cài Threads Auto lên Ubuntu (Oracle Cloud Always Free hoặc VPS Ubuntu bất kỳ).
# Chạy: bash deploy/install.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8000}"
SERVICE_NAME="threads-auto"

echo "==> Cài gói hệ thống..."
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip curl

echo "==> Tạo môi trường Python..."
cd "$APP_DIR"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
pip install -U pip
pip install -r requirements.txt

echo "==> Cài Chromium cho Playwright..."
playwright install chromium --with-deps || playwright install chromium

echo "==> Cài dịch vụ systemd..."
sudo cp "deploy/threads-auto.service" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo sed -i "s|__USER__|$(whoami)|g; s|__APP_DIR__|${APP_DIR}|g" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo systemctl daemon-reload
sudo systemctl enable --now "${SERVICE_NAME}"

echo "==> Mở cổng ${PORT} (iptables + ufw nếu có)..."
if command -v iptables >/dev/null 2>&1; then
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport "${PORT}" -j ACCEPT 2>/dev/null || true
  if command -v netfilter-persistent >/dev/null 2>&1; then
    sudo netfilter-persistent save 2>/dev/null || true
  fi
fi
if command -v ufw >/dev/null 2>&1; then
  sudo ufw allow "${PORT}/tcp" 2>/dev/null || true
fi

sleep 2
echo
echo "==> Đã cài xong. Trạng thái dịch vụ:"
sudo systemctl --no-pager --lines=0 status "${SERVICE_NAME}" || true
echo
echo "==> Mật khẩu dashboard (lưu trong ${APP_DIR}/data/admin_password.txt):"
cat "${APP_DIR}/data/admin_password.txt" 2>/dev/null || echo "(chưa sinh — xem log dịch vụ)"
echo
IP="$(curl -s -4 --max-time 5 https://api.ipify.org || true)"
echo "==> Mở trên trình duyệt: http://${IP:-<IP-máy-chủ>}:${PORT}"
