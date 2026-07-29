const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const instructionCodes = {
  "普通对话（不传指令）": "",
  "症状自查（zzzc）": "zzzc",
  "用药建议（yyjy）": "yyjy",
  "报告解读（bgjd）": "bgjd",
  "拍皮肤（pf）": "pf",
};

const state = {
  configured: false,
  token: "not_fetched",
  requestStatus: "idle",
  running: false,
  uid: makeId("u_"),
  reqId: makeId("req_"),
  files: [],
  frames: [],
  controller: null,
  activeTurn: null,
  manualJson: false,
  previewTimer: null,
  requestStartedAt: null,
};

const statusCopy = {
  authenticating: ["正在鉴权", "正在获取或复用 accessToken…"],
  requesting: ["正在请求", "已向晓医 V3.5 SSE 接口发起 POST 请求…"],
  streaming: ["正在响应", "正在接收晓医流式返回…"],
};

function makeId(prefix = "") {
  const value =
    globalThis.crypto?.randomUUID?.().replaceAll("-", "") ??
    Math.random().toString(16).slice(2) + Date.now().toString(16);
  return `${prefix}${value.slice(0, 28)}`;
}

function nowLabel() {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(new Date());
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove("visible"), 1600);
}

function setText(selector, value) {
  const element = $(selector);
  if (element) element.textContent = value;
}

function selectedInstruction() {
  return $("#instructionSelect").value;
}

function instructionShort(label = selectedInstruction()) {
  return label.split("（")[0];
}

function collectPayload() {
  return {
    instruction: selectedInstruction(),
    message: $("#messageInput").value,
    uid: $("#anonymousToggle").checked ? "" : $("#uidInput").value.trim(),
    req_id: $("#reqIdInput").value.trim(),
    deep_thinking: $("#deepThinking").checked,
    files: state.files.map((file) => ({ url: file.url, type: file.type })),
  };
}

async function apiJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers ?? {}) },
    ...options,
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
  return body;
}

async function loadConfigStatus() {
  try {
    const config = await apiJson("/api/config/status");
    state.configured = config.configured;
    state.token = config.token;
    state.requestStatus = config.requestStatus ?? "idle";
    if (config.baseUrl && !$("#apiBaseUrlInput").value) {
      $("#apiBaseUrlInput").value = config.baseUrl;
    }
    renderConnection(config);
  } catch (error) {
    state.configured = false;
    renderConnection({ configured: false, missing: [], error: error.message });
  }
  updateSendState();
}

function renderConnection(config = {}) {
  const pill = $("#connectionStatusBtn");
  pill.classList.remove("is-ready", "is-error", "is-busy");
  if (state.running) {
    pill.classList.add("is-busy");
    setText("#connectionLabel", "正在请求");
  } else if (state.configured && state.token !== "invalid") {
    pill.classList.add("is-ready");
    setText(
      "#connectionLabel",
      state.token === "valid" ? "Token 有效" : "API 配置就绪",
    );
  } else {
    pill.classList.add("is-error");
    setText(
      "#connectionLabel",
      state.configured ? "Token 获取失败" : "API 尚未配置",
    );
  }

  setText("#apiStatus", state.configured ? "已配置" : "未配置");
  setText(
    "#tokenStatus",
    state.token === "valid"
      ? "有效"
      : state.token === "fetching"
        ? "获取中"
        : state.token === "invalid"
          ? "获取失败"
          : "尚未获取",
  );
  setText(
    "#wsStatus",
    {
      idle: "空闲",
      authenticating: "鉴权中",
      requesting: "请求中",
      streaming: "流式响应中",
      completed: "已完成",
      cancelled: "已取消",
      error: "错误",
    }[state.requestStatus] ?? state.requestStatus,
  );

  const note = $("#configNote");
  if (state.configured) {
    const source = config.source === "runtime" ? "当前页面提交的内存配置" : "本地 .env";
    note.textContent = `当前使用${source}${config.baseUrl ? `：${config.baseUrl}` : ""}。页面不会显示 secret 或完整 Token。`;
  } else {
    const missing = config.missing?.length ? config.missing.join("、") : "API 配置";
    note.textContent = `请在项目 .env 中配置 ${missing}，保存后刷新本页面。`;
  }
}

function updateIdentity() {
  state.uid = $("#uidInput").value.trim();
  state.reqId = $("#reqIdInput").value.trim();
  const anonymous = $("#anonymousToggle").checked;
  $("#uidInput").disabled = anonymous;
  const visibleUid = anonymous ? "anonymous" : state.uid || "未填写";
  setText("#identityShort", visibleUid.length > 13 ? `${visibleUid.slice(0, 11)}…` : visibleUid);
  setText("#identityUid", visibleUid);
  setText("#identityReqId", state.reqId || "未填写");
}

function regenerateIds() {
  state.uid = makeId("u_");
  state.reqId = makeId("req_");
  $("#uidInput").value = state.uid;
  $("#reqIdInput").value = state.reqId;
  updateIdentity();
  schedulePreview();
}

function detectInstruction(text) {
  if (/皮肤|皮疹|痘|拍照/.test(text)) return "拍皮肤（pf）";
  if (/报告|体检|化验|检查单/.test(text)) return "报告解读（bgjd）";
  if (/药|服用|吃吗|剂量|布洛芬|阿莫西林/.test(text)) return "用药建议（yyjy）";
  if (/头疼|头痛|恶心|发烧|咳嗽|症状|不舒服/.test(text)) return "症状自查（zzzc）";
  return "普通对话（不传指令）";
}

function updateModeSummary(autoDetect = false) {
  const instruction = selectedInstruction();
  setText("#modeName", `${instructionShort(instruction)}${autoDetect ? " · 自动识别" : ""}`);
  setText("#reasoningMode", $("#deepThinking").checked ? "深度思考" : "标准回答");
  if (instructionCodes[instruction] === "pf") {
    if (state.files.length > 1) state.files = state.files.slice(0, 1);
    if (!state.files.length) state.files.push({ url: "", type: "image" });
    state.files[0].type = "image";
  }
  renderFiles();
}

function updateComposer() {
  const input = $("#messageInput");
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 190)}px`;
  setText("#charCount", `${input.value.length} 字`);
  updateSendState();
}

function updateSendState() {
  const hasContent =
    $("#messageInput").value.trim() ||
    state.files.some((file) => file.url.trim());
  $("#sendBtn").disabled = !hasContent || state.running;
}

function renderFiles() {
  const list = $("#fileList");
  list.replaceChildren();
  const isPf = instructionCodes[selectedInstruction()] === "pf";
  state.files.forEach((file, index) => {
    const row = document.createElement("div");
    row.className = "file-row";

    const url = document.createElement("input");
    url.type = "url";
    url.placeholder = "https://example.com/file.pdf";
    url.value = file.url;
    url.setAttribute("aria-label", `文件 ${index + 1} URL`);
    url.addEventListener("input", () => {
      file.url = url.value;
      schedulePreview();
      updateSendState();
    });

    const type = document.createElement("select");
    type.setAttribute("aria-label", `文件 ${index + 1} 类型`);
    [
      ["auto", "自动识别"],
      ["image", "image"],
      ["pdf", "pdf"],
    ].forEach(([value, label]) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      type.append(option);
    });
    type.value = isPf ? "image" : file.type;
    type.disabled = isPf;
    type.addEventListener("change", () => {
      file.type = type.value;
      schedulePreview();
    });

    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.title = "删除文件";
    remove.addEventListener("click", () => {
      state.files.splice(index, 1);
      renderFiles();
      schedulePreview();
      updateSendState();
    });

    row.append(url, type, remove);
    list.append(row);
  });

  $("#addFileBtn").disabled = isPf || state.files.length >= 5;
}

function addFile() {
  if (state.files.length >= 5) return;
  const isPf = instructionCodes[selectedInstruction()] === "pf";
  state.files.push({ url: "", type: isPf ? "image" : "auto" });
  renderFiles();
}

function schedulePreview() {
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(() => refreshPreview(false), 180);
}

async function refreshPreview(force = false) {
  if (state.manualJson && !force) return true;
  const payload = collectPayload();
  try {
    const result = await apiJson("/api/request/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!result.ok) {
      $("#jsonError").textContent = result.error;
      return false;
    }
    $("#jsonEditor").value = JSON.stringify(result.request, null, 2);
    $("#jsonError").textContent = "";
    state.manualJson = false;
    return true;
  } catch (error) {
    $("#jsonError").textContent = `请求预览失败：${error.message}`;
    return false;
  }
}

function parseEditorJson() {
  try {
    const request = JSON.parse($("#jsonEditor").value);
    $("#jsonError").textContent = "";
    return request;
  } catch (error) {
    $("#jsonError").textContent = `JSON 格式错误：${error.message}`;
    openDeveloper("request");
    return null;
  }
}

function openDeveloper(tab = "request") {
  $(".app-shell").classList.add("developer-open");
  switchDeveloperTab(tab);
}

function closeDeveloper() {
  $(".app-shell").classList.remove("developer-open");
}

function switchDeveloperTab(tab) {
  $$(".panel-tabs button").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tab);
  });
  $$(".panel-content").forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.panel === tab);
  });
}

function createMessageTurn(message, instruction) {
  $("#emptyState").hidden = true;
  const turn = document.createElement("article");
  turn.className = "message-turn";

  const user = document.createElement("div");
  user.className = "user-message";
  const meta = document.createElement("div");
  meta.className = "message-meta";
  const code = instructionCodes[instruction];
  meta.textContent = `${instructionShort(instruction)}${code ? ` · ${code}` : ""}`;
  const bubble = document.createElement("div");
  bubble.className = "user-bubble";
  bubble.textContent = message || `已附加 ${state.files.filter((file) => file.url).length} 个文件`;
  user.append(meta, bubble);

  const assistant = document.createElement("div");
  assistant.className = "assistant-message";
  const banner = document.createElement("div");
  banner.className = "stream-banner";
  const indicator = document.createElement("span");
  indicator.className = "stream-indicator";
  const bannerText = document.createElement("div");
  const bannerTitle = document.createElement("strong");
  const bannerDesc = document.createElement("small");
  bannerText.append(bannerTitle, bannerDesc);
  banner.append(indicator, bannerText);

  const reasoningCard = document.createElement("div");
  reasoningCard.className = "reasoning-card";
  reasoningCard.hidden = true;
  const reasoningToggle = document.createElement("button");
  reasoningToggle.className = "reasoning-toggle";
  reasoningToggle.type = "button";
  reasoningToggle.innerHTML = "<span>深度思考</span><span>收起</span>";
  const reasoningContent = document.createElement("div");
  reasoningContent.className = "reasoning-content";
  reasoningToggle.addEventListener("click", () => {
    reasoningContent.hidden = !reasoningContent.hidden;
    reasoningToggle.lastElementChild.textContent = reasoningContent.hidden ? "展开" : "收起";
  });
  reasoningCard.append(reasoningToggle, reasoningContent);

  const answer = document.createElement("div");
  answer.className = "answer-content typing-caret";
  const toolbar = document.createElement("div");
  toolbar.className = "answer-toolbar";
  toolbar.hidden = true;
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = "复制回答";
  copy.addEventListener("click", async () => {
    await navigator.clipboard.writeText(answer.textContent);
    showToast("回答已复制");
  });
  const log = document.createElement("button");
  log.type = "button";
  log.textContent = "查看响应日志";
  log.addEventListener("click", () => openDeveloper("response"));
  const completion = document.createElement("span");
  completion.className = "completion-label";
  toolbar.append(copy, log, completion);

  assistant.append(banner, reasoningCard, answer, toolbar);
  turn.append(user, assistant);
  $("#messageList").append(turn);

  return {
    turn,
    banner,
    bannerTitle,
    bannerDesc,
    reasoningCard,
    reasoningContent,
    answer,
    toolbar,
    log,
    completion,
  };
}

function updateTurnStatus(kind, title, description) {
  const turn = state.activeTurn;
  if (!turn) return;
  turn.banner.hidden = false;
  turn.banner.className = `stream-banner${kind ? ` ${kind}` : ""}`;
  turn.bannerTitle.textContent = title;
  turn.bannerDesc.textContent = description;
}

function renderFrameList() {
  const list = $("#frameList");
  list.replaceChildren();
  setText("#frameBadge", String(state.frames.length));
  if (!state.frames.length) {
    const empty = document.createElement("div");
    empty.className = "panel-empty";
    empty.textContent = "发送请求后，原始 SSE 事件会显示在这里。";
    list.append(empty);
    return;
  }

  [...state.frames].reverse().forEach((entry) => {
    const item = document.createElement("div");
    item.className = "frame-item";
    const summary = document.createElement("button");
    summary.className = "frame-summary";
    summary.type = "button";
    const seq = document.createElement("span");
    seq.className = "frame-seq";
    seq.textContent = `#${entry.seq}`;
    const code = document.createElement("span");
    code.className = "frame-code";
    code.textContent = String(entry.statusCode ?? "—");
    const message = document.createElement("span");
    message.className = "frame-message";
    message.textContent = entry.statusMessage || "响应帧";
    const time = document.createElement("span");
    time.className = "frame-time";
    time.textContent = entry.time;
    const raw = document.createElement("pre");
    raw.className = "frame-json";
    raw.textContent = JSON.stringify(entry.frame, null, 2);
    raw.hidden = true;
    summary.addEventListener("click", () => (raw.hidden = !raw.hidden));
    summary.append(seq, code, message, time);
    item.append(summary, raw);
    list.append(item);
  });
}

function setRunning(running) {
  state.running = running;
  $("#sendBtn").hidden = running;
  $("#stopBtn").hidden = !running;
  $("#messageInput").disabled = running;
  renderConnection();
  updateSendState();
}

async function sendRequest() {
  $("#composerError").textContent = "";
  if (!state.manualJson) {
    const previewOk = await refreshPreview(true);
    if (!previewOk) {
      $("#composerError").textContent = "请求参数无效，请检查开发者视图中的提示。";
      openDeveloper("request");
      return;
    }
  }
  const request = parseEditorJson();
  if (!request) return;

  const message = $("#messageInput").value.trim();
  state.frames = [];
  renderFrameList();
  state.activeTurn = createMessageTurn(message, selectedInstruction());
  state.requestStartedAt = performance.now();
  updateTurnStatus("", "准备请求", "正在连接本地调试服务…");
  setRunning(true);
  $("#messageInput").value = "";
  updateComposer();

  const controller = new AbortController();
  state.controller = controller;
  state.requestStatus = "requesting";
  renderConnection();

  try {
    const response = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request }),
      signal: controller.signal,
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error(detail || `HTTP ${response.status}`);
    }
    if (!response.body) {
      throw new Error("浏览器没有收到可读取的 SSE 响应流。");
    }
    await consumeSSEStream(response, handleStreamMessage, controller.signal);
    if (state.running) {
      failTurn("SSE 连接已结束，但没有收到完成事件。");
    }
  } catch (error) {
    if (error.name !== "AbortError" && state.running) {
      failTurn(`SSE 请求失败：${error.message}`);
    }
  } finally {
    if (state.controller === controller) state.controller = null;
  }
}

function parseSSEBlock(block) {
  const dataLines = [];
  block.split(/\r?\n/).forEach((line) => {
    if (!line || line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") dataLines.push(value);
  });
  if (!dataLines.length) return null;
  return JSON.parse(dataLines.join("\n"));
}

async function consumeSSEStream(response, handler, signal) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
      const { value, done } = await reader.read();
      buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const payload = parseSSEBlock(block);
        if (payload) handler(payload);
      }
      if (done) break;
    }
    if (buffer.trim()) {
      const payload = parseSSEBlock(buffer);
      if (payload) handler(payload);
    }
  } finally {
    reader.releaseLock();
  }
}

function handleStreamMessage(data) {
  if (data.type === "status") {
    state.requestStatus = data.state;
    const [title, description] = statusCopy[data.state] ?? ["处理中", data.state];
    if (data.state === "authenticating") state.token = "fetching";
    if (data.state === "requesting") state.token = "valid";
    updateTurnStatus("", title, description);
    renderConnection();
    return;
  }

  if (data.type === "event") {
    state.requestStatus = "streaming";
    state.frames.push({
      seq: data.seq,
      frame: data.data,
      raw: data.raw,
      statusCode: data.statusCode,
      statusMessage: data.businessType || data.statusMessage || "SSE 事件",
      time: nowLabel(),
    });
    renderFrameList();
    if (state.activeTurn) {
      state.activeTurn.log.textContent = `查看响应日志（${state.frames.length}）`;
      const delta = data.data?.choices?.[0]?.delta;
      if (data.businessType === "TEXT_MESSAGE_CONTENT" && delta?.content) {
        state.activeTurn.answer.textContent += delta.content;
      }
      if (data.businessType === "THINKING_CONTENT" && delta?.reasoningContent) {
        state.activeTurn.reasoningCard.hidden = false;
        state.activeTurn.reasoningContent.textContent += delta.reasoningContent;
      }
      $("#conversation").scrollTop = $("#conversation").scrollHeight;
    }
    renderConnection();
    return;
  }

  if (data.type === "complete") {
    finishTurn(data);
    return;
  }

  if (data.type === "error") {
    failTurn(data.message);
  }
}

function finishTurn(data) {
  if (!state.activeTurn) return;
  const elapsed = ((performance.now() - state.requestStartedAt) / 1000).toFixed(1);
  state.activeTurn.banner.hidden = true;
  state.activeTurn.answer.classList.remove("typing-caret");
  state.activeTurn.answer.textContent = data.answer || state.activeTurn.answer.textContent;
  if (data.reasoning) {
    state.activeTurn.reasoningCard.hidden = false;
    state.activeTurn.reasoningContent.textContent = data.reasoning;
  }
  state.activeTurn.toolbar.hidden = false;
  state.activeTurn.completion.textContent = `已完成 · ${elapsed}s · ${state.frames.length} 个事件`;
  state.requestStatus = "completed";
  setRunning(false);
  state.activeTurn = null;
  regenerateRequestOnly();
}

function failTurn(message) {
  if (!state.activeTurn) return;
  updateTurnStatus("error", "请求失败", message);
  state.activeTurn.answer.classList.remove("typing-caret");
  state.activeTurn.toolbar.hidden = false;
  state.requestStatus = "error";
  setRunning(false);
  state.activeTurn = null;
}

function stopRequest() {
  state.controller?.abort();
  if (state.activeTurn) {
    updateTurnStatus("stopped", "请求已停止", "已保留当前收到的回答和原始 SSE 事件。");
    state.activeTurn.answer.classList.remove("typing-caret");
    state.activeTurn.toolbar.hidden = false;
  }
  state.requestStatus = "cancelled";
  setRunning(false);
  state.activeTurn = null;
}

function regenerateRequestOnly() {
  state.reqId = makeId("req_");
  $("#reqIdInput").value = state.reqId;
  updateIdentity();
  state.manualJson = false;
  schedulePreview();
}

function togglePopover(popover) {
  const shouldOpen = popover.hidden;
  $$(".popover").forEach((item) => (item.hidden = true));
  popover.hidden = !shouldOpen;
}

function bindEvents() {
  $("#messageInput").addEventListener("input", () => {
    updateComposer();
    const detected = detectInstruction($("#messageInput").value);
    if (detected !== selectedInstruction()) {
      $("#instructionSelect").value = detected;
      updateModeSummary(true);
    }
    schedulePreview();
  });
  $("#messageInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!$("#sendBtn").disabled) sendRequest();
    }
  });
  $("#sendBtn").addEventListener("click", sendRequest);
  $("#stopBtn").addEventListener("click", stopRequest);

  $("#settingsBtn").addEventListener("click", () => {
    $("#requestSettings").hidden = !$("#requestSettings").hidden;
  });
  $("#modeSummary").addEventListener("click", () => {
    $("#requestSettings").hidden = false;
  });
  $("#closeSettingsBtn").addEventListener("click", () => {
    $("#requestSettings").hidden = true;
  });
  $("#instructionSelect").addEventListener("change", () => {
    updateModeSummary();
    schedulePreview();
  });
  $("#deepThinking").addEventListener("change", () => {
    updateModeSummary();
    schedulePreview();
  });
  $("#uidInput").addEventListener("input", () => {
    updateIdentity();
    schedulePreview();
  });
  $("#reqIdInput").addEventListener("input", () => {
    updateIdentity();
    schedulePreview();
  });
  $("#anonymousToggle").addEventListener("change", () => {
    updateIdentity();
    schedulePreview();
  });
  $("#regenerateIdsBtn").addEventListener("click", regenerateIds);
  $("#identityRegenerateBtn").addEventListener("click", regenerateIds);
  $("#addFileBtn").addEventListener("click", addFile);

  $$("#quickPrompts button").forEach((button) => {
    button.addEventListener("click", () => {
      $("#messageInput").value = button.dataset.message;
      $("#instructionSelect").value = button.dataset.instruction;
      updateComposer();
      updateModeSummary();
      schedulePreview();
      $("#messageInput").focus();
    });
  });

  $("#developerToggle").addEventListener("click", () => {
    $(".app-shell").classList.toggle("developer-open");
  });
  $("#closeDeveloperBtn").addEventListener("click", closeDeveloper);
  $$(".panel-tabs button").forEach((button) => {
    button.addEventListener("click", () => switchDeveloperTab(button.dataset.tab));
  });

  $("#jsonEditor").addEventListener("input", () => {
    state.manualJson = true;
    $("#jsonError").textContent = "";
  });
  $("#formatJsonBtn").addEventListener("click", () => {
    const value = parseEditorJson();
    if (value) $("#jsonEditor").value = JSON.stringify(value, null, 2);
  });
  $("#copyJsonBtn").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("#jsonEditor").value);
    showToast("请求 JSON 已复制");
  });
  $("#restoreJsonBtn").addEventListener("click", () => {
    state.manualJson = false;
    refreshPreview(true);
  });
  $("#clearFramesBtn").addEventListener("click", () => {
    state.frames = [];
    renderFrameList();
  });

  $("#connectionStatusBtn").addEventListener("click", () =>
    togglePopover($("#connectionPopover")),
  );
  $("#identityBtn").addEventListener("click", () =>
    togglePopover($("#identityPopover")),
  );
  $$("[data-close-popover]").forEach((button) => {
    button.addEventListener("click", () => (button.closest(".popover").hidden = true));
  });
  $("#refreshTokenBtn").addEventListener("click", async () => {
    state.token = "fetching";
    renderConnection();
    try {
      const result = await apiJson("/api/token/refresh", {
        method: "POST",
        body: "{}",
      });
      state.token = result.ok ? "valid" : "invalid";
      renderConnection();
      showToast(result.ok ? "Token 已刷新" : result.error);
    } catch (error) {
      state.token = "invalid";
      renderConnection();
      showToast(`Token 获取失败：${error.message}`);
    }
  });
  $("#configureApiBtn").addEventListener("click", async () => {
    const button = $("#configureApiBtn");
    const errorBox = $("#credentialError");
    const baseUrl = $("#apiBaseUrlInput").value.trim();
    const appId = $("#apiAppIdInput").value.trim();
    const secret = $("#apiSecretInput").value;
    errorBox.textContent = "";
    if (!baseUrl || !appId || !secret) {
      errorBox.textContent = "请完整填写 API 域名、appId 和 secret。";
      return;
    }

    button.disabled = true;
    button.textContent = "正在 POST 获取 Token…";
    state.token = "fetching";
    renderConnection();
    try {
      const result = await apiJson("/api/configure", {
        method: "POST",
        body: JSON.stringify({
          base_url: baseUrl,
          app_id: appId,
          secret,
        }),
      });
      state.configured = Boolean(result.configured);
      state.token = result.ok ? "valid" : "invalid";
      if (!result.ok) {
        errorBox.textContent = result.error;
      } else {
        $("#apiSecretInput").value = "";
        showToast("配置已保存，Token 获取成功");
        await loadConfigStatus();
        state.manualJson = false;
        await refreshPreview(true);
      }
      renderConnection({
        configured: state.configured,
        source: "runtime",
        baseUrl,
      });
    } catch (error) {
      state.token = "invalid";
      errorBox.textContent = `配置失败：${error.message}`;
      renderConnection();
    } finally {
      button.disabled = false;
      button.textContent = "保存并自动获取 Token";
    }
  });
}

async function init() {
  $("#uidInput").value = state.uid;
  $("#reqIdInput").value = state.reqId;
  updateIdentity();
  updateModeSummary();
  updateComposer();
  renderFrameList();
  bindEvents();
  await Promise.all([loadConfigStatus(), refreshPreview(true)]);
}

init();
