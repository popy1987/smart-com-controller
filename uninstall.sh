#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "请使用 root 执行: sudo ./uninstall.sh"
  exit 1
fi

systemctl stop smart-com-controller >/dev/null 2>&1 || true
systemctl disable smart-com-controller >/dev/null 2>&1 || true
rm -f /etc/systemd/system/smart-com-controller.service
rm -f /usr/local/bin/smart-com-ctl /usr/local/bin/smart-com-gui
rm -f /etc/sudoers.d/smart-com-controller
rm -rf /opt/smart-com-controller
systemctl daemon-reload

echo "已卸载程序和系统服务。"
echo "配置目录 /etc/smart-com-controller 与日志目录 /var/log/smart-com 已保留。"
