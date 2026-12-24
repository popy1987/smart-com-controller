#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "请使用 root 执行: sudo ./install.sh"
  exit 1
fi

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
INSTALL_DIR=/opt/smart-com-controller
CONFIG_DIR=/etc/smart-com-controller
LOG_DIR=/var/log/smart-com
RUNTIME_DIR=/var/lib/smart-com-controller
TARGET_USER=${SUDO_USER:-}

echo "安装依赖..."
apt-get update
apt-get install -y python3 python3-serial

if ! id smartcom >/dev/null 2>&1; then
  useradd --system --home "$RUNTIME_DIR" --shell /usr/sbin/nologin smartcom
fi
usermod -aG dialout smartcom

mkdir -p "$INSTALL_DIR" "$CONFIG_DIR" "$LOG_DIR" "$RUNTIME_DIR" "$RUNTIME_DIR/service-logs"
rm -rf "$INSTALL_DIR/smart_com_controller" "$INSTALL_DIR/web"
cp -R "$ROOT_DIR/smart_com_controller" "$INSTALL_DIR/"
cp -R "$ROOT_DIR/web" "$INSTALL_DIR/"

if [ ! -f "$CONFIG_DIR/config.json" ]; then
  SMART_COM_CONFIG="$CONFIG_DIR/config.json" PYTHONPATH="$INSTALL_DIR" python3 - <<'PY'
from smart_com_controller.config import default_config, save_config
save_config(default_config())
PY
fi

chown -R smartcom:smartcom "$LOG_DIR" "$RUNTIME_DIR"
chmod 775 "$RUNTIME_DIR" "$RUNTIME_DIR/service-logs"
chown -R smartcom:smartcom "$CONFIG_DIR"
chmod 775 "$CONFIG_DIR"
chmod 664 "$CONFIG_DIR/config.json"

install -m 644 "$ROOT_DIR/packaging/smart-com-controller.service" /etc/systemd/system/smart-com-controller.service
install -m 755 "$ROOT_DIR/packaging/smart-com-ctl" /usr/local/bin/smart-com-ctl
install -m 755 "$ROOT_DIR/packaging/smart-com-gui" /usr/local/bin/smart-com-gui

if [ -n "$TARGET_USER" ] && id "$TARGET_USER" >/dev/null 2>&1; then
  usermod -aG dialout "$TARGET_USER"
  usermod -aG smartcom "$TARGET_USER"
  SUDOERS_FILE=/etc/sudoers.d/smart-com-controller
  cat > "$SUDOERS_FILE" <<EOF
$TARGET_USER ALL=NOPASSWD: /bin/systemctl start smart-com-controller, /bin/systemctl stop smart-com-controller, /bin/systemctl restart smart-com-controller, /bin/systemctl status smart-com-controller, /bin/systemctl is-active smart-com-controller
EOF
  chmod 440 "$SUDOERS_FILE"
fi

systemctl daemon-reload
systemctl enable smart-com-controller
systemctl restart smart-com-controller

echo "安装完成。"
echo "服务 API: http://127.0.0.1:18092"
echo "启动 GUI: smart-com-gui"
echo "控制服务: smart-com-ctl status"
if [ -n "$TARGET_USER" ]; then
  echo "用户 $TARGET_USER 已加入 dialout 和 smartcom 组。若当前会话仍无法打开串口或启动 GUI 写配置，请重新登录。"
fi
