# smart-com-controller

本机串口控制服务。继电器口和 UART 日志口可配置、可互换，并提供本机 REST API 与独立 GUI。

## 开发运行

```bash
python -m pip install -r requirements.txt
python -m smart_com_controller.service
python -m smart_com_controller.gui
```

- 服务 API：`http://127.0.0.1:18092`
- GUI：`http://127.0.0.1:18093`
- 开发配置：`runtime/config.json`

## Ubuntu 20.04 安装

```bash
sudo ./install.sh
```

安装后：

```bash
smart-com-ctl status
smart-com-gui
```

详细方案见 `docs/需求与技术方案.md`。
