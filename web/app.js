const state = {
  config: null,
  ports: [],
  serviceUp: false,
};

function $(id) {
  return document.getElementById(id);
}

function setMessage(id, text, kind) {
  const node = $(id);
  node.textContent = text || "";
  node.className = "message" + (kind ? " " + kind : "");
}

function setStatus(id, text, kind) {
  const node = $(id);
  node.className = "status" + (kind ? " " + kind : "");
  node.querySelector("span:last-child").textContent = text;
}

function formatLabel(port) {
  return String(port.bytesize) + port.parity + String(port.stopbits);
}

function parseFormat(value) {
  return {
    bytesize: Number(value[0]),
    parity: value[1],
    stopbits: Number(value[2]),
  };
}

function portByRole(role) {
  return (state.config.ports || []).find((item) => item.role === role);
}

function portMeta(device) {
  const found = state.ports.find((item) => item.device === device);
  if (!found) {
    return device ? "当前未在系统串口列表中发现该设备" : "";
  }
  const bits = [
    found.product || found.description || "未报告产品名",
    found.vid && found.pid ? "VID:PID " + found.vid + ":" + found.pid : "",
    found.serial_number ? "序列号 " + found.serial_number : "无序列号",
    found.location ? "路径 " + found.location : "",
  ].filter(Boolean);
  return bits.join("  ·  ");
}

function fillPortSelect(select, selected) {
  const devices = state.ports.map((item) => item.device);
  if (selected && !devices.includes(selected)) {
    devices.unshift(selected);
  }
  select.innerHTML = "";
  devices.forEach((device) => {
    const option = document.createElement("option");
    option.value = device;
    option.textContent = device;
    select.appendChild(option);
  });
  if (selected) {
    select.value = selected;
  }
}

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || "请求失败");
  }
  return data;
}

function renderBootstrap(data) {
  state.config = data.config;
  state.ports = data.ports || [];
  state.serviceUp = Boolean(data.service && data.service.api_reachable);

  const serviceState = (data.service && data.service.state) || "stopped";
  if (serviceState === "running" && state.serviceUp) {
    setStatus("service-status", "运行中", "ok");
  } else if (serviceState === "failed") {
    setStatus("service-status", "启动失败", "bad");
  } else if (serviceState === "starting") {
    setStatus("service-status", "正在启动", "warn");
  } else {
    setStatus("service-status", "已停止", "bad");
  }

  $("http-port").value = state.config.http.port;

  const relay = portByRole("relay") || {};
  const loggerPort = portByRole("uart_log") || {};
  fillPortSelect($("relay-device"), relay.device || "");
  fillPortSelect($("log-device"), loggerPort.device || "");
  $("relay-baud").value = relay.baudrate || 9600;
  $("log-baud").value = loggerPort.baudrate || 115200;
  $("relay-format").value = formatLabel({
    bytesize: relay.bytesize || 8,
    parity: relay.parity || "N",
    stopbits: relay.stopbits || 1,
  });
  $("log-format").value = formatLabel({
    bytesize: loggerPort.bytesize || 8,
    parity: loggerPort.parity || "N",
    stopbits: loggerPort.stopbits || 1,
  });
  $("relay-channels").value = state.config.relay.channel_count || 1;
  $("retain-days").value = String(state.config.logger.retain_days);
  $("relay-meta").textContent = portMeta($("relay-device").value);
  $("log-meta").textContent = portMeta($("log-device").value);

  const relayActions = ["btn-no", "btn-nc", "btn-query", "btn-log-switch", "btn-log-default"];
  relayActions.forEach((id) => {
    $(id).disabled = !state.serviceUp;
  });

  if (!state.serviceUp) {
    setStatus("relay-status", "服务未运行", "warn");
    setStatus("log-status", "服务未运行", "warn");
    $("log-current").value = state.config.logger.mode === "custom"
      ? state.config.logger.custom_path
      : (state.config.logger.directory + "/YYYY-MM-DD.log");
    return;
  }

  const status = data.status || {};
  const relayStatus = status.relay || {};
  const logStatus = status.uart_log || {};
  setStatus(
    "relay-status",
    relayStatus.connected ? "已连接" : "未连接",
    relayStatus.connected ? "ok" : "bad"
  );
  setStatus(
    "log-status",
    logStatus.connected ? "已连接" : "未连接",
    logStatus.connected ? "ok" : "bad"
  );
  $("log-current").value = (status.logger && status.logger.path) || "";
}

async function refresh(full) {
  const data = await request("/api/gui/bootstrap");
  if (full || !state.config) {
    renderBootstrap(data);
    return;
  }
  state.ports = data.ports || state.ports;
  state.serviceUp = Boolean(data.service && data.service.api_reachable);
  const serviceState = (data.service && data.service.state) || "stopped";
  if (serviceState === "running" && state.serviceUp) {
    setStatus("service-status", "运行中", "ok");
  } else if (serviceState === "failed") {
    setStatus("service-status", "启动失败", "bad");
  } else if (serviceState === "starting") {
    setStatus("service-status", "正在启动", "warn");
  } else {
    setStatus("service-status", "已停止", "bad");
  }
  ["btn-no", "btn-nc", "btn-query", "btn-log-switch", "btn-log-default"].forEach((id) => {
    $(id).disabled = !state.serviceUp;
  });
  if (!state.serviceUp) {
    setStatus("relay-status", "服务未运行", "warn");
    setStatus("log-status", "服务未运行", "warn");
    return;
  }
  const status = data.status || {};
  const relayStatus = status.relay || {};
  const logStatus = status.uart_log || {};
  setStatus("relay-status", relayStatus.connected ? "已连接" : "未连接", relayStatus.connected ? "ok" : "bad");
  setStatus("log-status", logStatus.connected ? "已连接" : "未连接", logStatus.connected ? "ok" : "bad");
  $("log-current").value = (status.logger && status.logger.path) || $("log-current").value;
}

function collectConfig() {
  const relayFormat = parseFormat($("relay-format").value);
  const logFormat = parseFormat($("log-format").value);
  const relayDevice = $("relay-device").value;
  const logDevice = $("log-device").value;
  if (relayDevice && relayDevice === logDevice) {
    throw new Error("同一个串口不能同时用于继电器和 UART 日志接收");
  }
  const config = JSON.parse(JSON.stringify(state.config));
  config.http.port = Number($("http-port").value);
  config.ports = [
    {
      id: "port-a",
      device: relayDevice,
      role: "relay",
      baudrate: Number($("relay-baud").value),
      ...relayFormat,
    },
    {
      id: "port-b",
      device: logDevice,
      role: "uart_log",
      baudrate: Number($("log-baud").value),
      ...logFormat,
    },
  ];
  config.relay.channel_count = Number($("relay-channels").value);
  config.logger.retain_days = Number($("retain-days").value);
  return config;
}

async function saveConfig() {
  const config = collectConfig();
  const result = await request("/api/config", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ config }),
  });
  if (result.saved_offline) {
    setMessage("page-message", "配置已保存。服务启动后生效。", "ok");
  } else if (result.restart_required) {
    setMessage("page-message", "配置已保存。API 端口变更需要重启服务。", "ok");
  } else {
    setMessage("page-message", "配置已保存。", "ok");
  }
  await refresh(true);
}

async function controlService(action) {
  setMessage("page-message", "正在执行...", "");
  await request("/api/gui/service/" + action, { method: "POST" });
  await refresh(true);
  setMessage("page-message", "服务操作已完成。", "ok");
}

async function relayAction(action) {
  const channel = Number($("relay-channel").value);
  const path = action === "query"
    ? "/api/relay/channels/" + channel
    : "/api/relay/channels/" + channel + "/" + action;
  const options = action === "query" ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  };
  const result = await request(path, options);
  const detail = result.state
    ? "当前状态 " + result.state
    : (result.feedback === false ? "命令已发送" : "操作完成");
  setMessage("relay-message", detail, "ok");
  await refresh(false);
}

async function switchLog(path) {
  await request("/api/logger/file", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
  setMessage("log-message", "UART日志文件已切换。", "ok");
  await refresh(false);
}

async function restoreLog() {
  await request("/api/logger/file/default", { method: "POST" });
  setMessage("log-message", "已恢复默认 UART日期文件。", "ok");
  await refresh(false);
}

function recordButton(name) {
  fetch("/api/gui/ops", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ button: name }),
  }).catch(() => {});
}

function bind() {
  $("btn-service-logs").addEventListener("click", () => recordButton("本服务日志"));
  $("btn-help").addEventListener("click", () => recordButton("帮助"));
  $("btn-uart-live").addEventListener("click", () => recordButton("查看 UART 实时内容"));
  $("relay-device").addEventListener("change", () => {
    $("relay-meta").textContent = portMeta($("relay-device").value);
  });
  $("log-device").addEventListener("change", () => {
    $("log-meta").textContent = portMeta($("log-device").value);
  });
  $("btn-save").addEventListener("click", () => {
    recordButton("保存配置");
    saveConfig().catch((err) => setMessage("page-message", err.message, "error"));
  });
  $("btn-start").addEventListener("click", () => {
    recordButton("开启服务");
    controlService("start").catch((err) => setMessage("page-message", err.message, "error"));
  });
  $("btn-stop").addEventListener("click", () => {
    recordButton("关闭服务");
    controlService("stop").catch((err) => setMessage("page-message", err.message, "error"));
  });
  $("btn-restart").addEventListener("click", () => {
    recordButton("重启服务");
    controlService("restart").catch((err) => setMessage("page-message", err.message, "error"));
  });
  $("btn-no").addEventListener("click", () => {
    recordButton("NO");
    relayAction("no").catch((err) => setMessage("relay-message", err.message, "error"));
  });
  $("btn-nc").addEventListener("click", () => {
    recordButton("NC");
    relayAction("nc").catch((err) => setMessage("relay-message", err.message, "error"));
  });
  $("btn-query").addEventListener("click", () => {
    recordButton("查询");
    relayAction("query").catch((err) => setMessage("relay-message", err.message, "error"));
  });
  $("btn-log-switch").addEventListener("click", () => {
    recordButton("切换 UART日志文件");
    switchLog($("log-path").value.trim()).catch((err) => setMessage("log-message", err.message, "error"));
  });
  $("btn-log-default").addEventListener("click", () => {
    recordButton("恢复默认 UART日期文件");
    restoreLog().catch((err) => setMessage("log-message", err.message, "error"));
  });
}

bind();
refresh(true).catch((err) => setMessage("page-message", err.message, "error"));
setInterval(() => {
  refresh(false).catch(() => {});
}, 3000);
