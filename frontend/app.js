const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const instructionCodes = {
  "General Consultation (common)": "common",
  "AI Clinic / Symptom Checker (zzzc)": "zzzc",
  "Health Examination Report Explanation": "healthExaminationReportExplain",
  "Multi-type Report Explanation V2": "multipleReportsExplainV2",
  "Single-image Active Consultation": "imageActiveConsultation",
  "Multimodal Model": "multimodal",
};

const state = {
  configured: false,
  secretConfigured: false,
  savedAppId: "",
  token: "not_fetched",
  requestStatus: "idle",
  running: false,
  uid: makeId("u_"),
  chatId: makeUuid(),
  traceId: makeUuid(),
  files: [],
  frames: [],
  historyEnabled: true,
  historyDraft: "[]",
  logTab: "raw",
  controller: null,
  activeTurn: null,
  manualJson: false,
  previewTimer: null,
  requestStartedAt: null,
  appModes: [],
  activeModeId: "",
  generalPrompt: "",
  appModePickerCollapsed: false,
  promptDrafts: {},
  conversations: [],
};

const statusCopy = {
  authenticating: ["Authenticating", "Obtaining or reusing the accessToken…"],
  requesting: ["Sending request", "POST request sent to the Xiaoyi V3.5 SSE endpoint…"],
  streaming: ["Streaming response", "Receiving the Xiaoyi event stream…"],
};

function makeId(prefix = "") {
  const value =
    globalThis.crypto?.randomUUID?.().replaceAll("-", "") ??
    Math.random().toString(16).slice(2) + Date.now().toString(16);
  return `${prefix}${value.slice(0, 28)}`;
}

function makeUuid() {
  return (
    globalThis.crypto?.randomUUID?.() ??
    `${makeId().slice(0, 8)}-${makeId().slice(0, 4)}-4${makeId().slice(0, 3)}-a${makeId().slice(0, 3)}-${makeId().slice(0, 12)}`
  );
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

function currentUid() {
  return $("#anonymousToggle")?.checked ? "" : $("#uidInput")?.value.trim() || "";
}

function resetConversationView() {
  $("#messageList").replaceChildren();
  $("#emptyState").hidden = false;
  state.frames = [];
  state.activeTurn = null;
  renderFrameList();
}

function renderStoredTurn(userContent, assistantContent) {
  $("#emptyState").hidden = true;
  const turn = document.createElement("article");
  turn.className = "message-turn";
  const user = document.createElement("div");
  user.className = "user-message";
  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = "Conversation history";
  const bubble = document.createElement("div");
  bubble.className = "user-bubble";
  bubble.textContent = userContent;
  user.append(meta, bubble);
  const assistant = document.createElement("div");
  assistant.className = "assistant-message";
  const answer = document.createElement("div");
  answer.className = "answer-content";
  answer.textContent = assistantContent;
  const toolbar = document.createElement("div");
  toolbar.className = "answer-toolbar";
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = "Copy answer";
  copy.addEventListener("click", async () => {
    await navigator.clipboard.writeText(assistantContent);
    showToast("Answer copied");
  });
  toolbar.append(copy);
  assistant.append(answer, toolbar);
  turn.append(user, assistant);
  $("#messageList").append(turn);
}

function renderConversationList() {
  const list = $("#conversationList");
  list.replaceChildren();
  $("#conversationListEmpty").hidden = Boolean(state.conversations.length);
  state.conversations.forEach((conversation) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "conversation-list-item";
    button.classList.toggle("active", conversation.chatId === $("#chatIdInput").value.trim());
    button.textContent = conversation.title || "New conversation";
    button.title = conversation.title || conversation.chatId;
    button.addEventListener("click", () => switchConversation(conversation.chatId));
    list.append(button);
  });
}

async function loadConversationList() {
  try {
    const result = await apiJson(`/api/conversations?uid=${encodeURIComponent(currentUid())}`);
    state.conversations = result.conversations ?? [];
    renderConversationList();
  } catch (error) {
    showToast(`Could not load conversations: ${error.message}`);
  }
}

async function switchConversation(chatId) {
  if (state.running || !chatId) return;
  try {
    const result = await apiJson(
      `/api/conversations/${encodeURIComponent(chatId)}?uid=${encodeURIComponent(currentUid())}`,
    );
    state.chatId = chatId;
    state.traceId = makeUuid();
    $("#chatIdInput").value = state.chatId;
    $("#traceIdInput").value = state.traceId;
    resetConversationView();
    const messages = result.messages ?? [];
    for (let index = 0; index < messages.length; index += 2) {
      const user = messages[index];
      const assistant = messages[index + 1];
      if (user?.role === "user" && assistant?.role === "assistant") {
        renderStoredTurn(user.content, assistant.content);
      }
    }
    updateIdentity();
    renderConversationList();
    state.manualJson = false;
    await refreshPreview(true);
    $("#conversation").scrollTop = $("#conversation").scrollHeight;
  } catch (error) {
    showToast(`Could not open conversation: ${error.message}`);
  }
}

function startNewConversation() {
  if (state.running) return;
  state.chatId = makeUuid();
  state.traceId = makeUuid();
  $("#chatIdInput").value = state.chatId;
  $("#traceIdInput").value = state.traceId;
  $("#historyInput").value = "[]";
  resetConversationView();
  updateIdentity();
  renderConversationList();
  state.manualJson = false;
  schedulePreview();
  $("#messageInput").focus();
}

function instructionLabelForCode(code) {
  return (
    Object.entries(instructionCodes).find(([, value]) => value === code)?.[0] ||
    "General Consultation (common)"
  );
}

function activeAppMode() {
  return state.appModes.find((mode) => mode.id === state.activeModeId) || null;
}

function selectedInstruction() {
  const override = $("#instructionSelect").value;
  if (override) return override;
  const mode = activeAppMode();
  return mode
    ? instructionLabelForCode(mode.inputScene)
    : "General Consultation (common)";
}

function instructionShort(label = selectedInstruction()) {
  return label.split(" (")[0];
}

function parseJsonField(selector, field, { emptyObjectAsNull = false } = {}) {
  const raw = $(selector).value.trim();
  if (!raw) return null;
  try {
    const value = JSON.parse(raw);
    if (
      emptyObjectAsNull &&
      value &&
      !Array.isArray(value) &&
      typeof value === "object" &&
      !Object.keys(value).length
    ) {
      return null;
    }
    return value;
  } catch (error) {
    throw new Error(`Invalid JSON in ${field}: ${error.message}`);
  }
}

function ensureFileRequestUid() {
  let uid = $("#uidInput").value.trim() || state.uid;
  if (!uid) uid = makeId("u_");
  state.uid = uid;
  $("#uidInput").value = uid;
  updateIdentity();
  return uid;
}

function collectPayload() {
  const historyValue = $("#historyEnabledToggle").checked
    ? parseJsonField("#historyInput", "history")
    : null;
  const attachedFiles = state.files.filter((file) => file.inputMediaId.trim());
  const fileUid = attachedFiles.length ? ensureFileRequestUid() : "";
  return {
    input_scene: instructionCodes[selectedInstruction()],
    message: $("#messageInput").value,
    uid: $("#anonymousToggle").checked && !attachedFiles.length
      ? ""
      : fileUid || $("#uidInput").value.trim(),
    chat_id: state.chatId,
    trace_id: $("#traceIdInput").value.trim(),
    thinking: $("#thinkingSelect").value,
    interaction_mode: $("#interactionModeInput").value.trim(),
    interaction_style: $("#interactionStyleInput").value.trim(),
    lang: $("#langSelect").value,
    device_type: $("#deviceTypeSelect").value,
    files: state.files.map((file) => ({
      input_media_id: file.inputMediaId,
      url: file.inputMediaId,
      type: file.type,
      file_source: file.fileSource,
    })),
    history_enabled: $("#historyEnabledToggle").checked,
    history: historyValue,
    background: parseJsonField("#backgroundInput", "background"),
    dial_status: parseJsonField("#dialStatusInput", "dialStatus", {
      emptyObjectAsNull: true,
    }),
    ext_params: parseJsonField("#extParamsInput", "extParams", {
      emptyObjectAsNull: true,
    }),
    prompt_enabled: $("#triagePromptToggle").checked,
    prompt_template: $("#promptTemplateInput").value || undefined,
    report_ocr_content: $("#reportOcrInput").value,
    user_health_profile: $("#healthProfileInput").value,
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
    state.secretConfigured = Boolean(config.secretConfigured);
    state.savedAppId = config.appId || "";
    state.token = config.token;
    state.requestStatus = config.requestStatus ?? "idle";
    if (config.baseUrl && !$("#apiBaseUrlInput").value) {
      $("#apiBaseUrlInput").value = config.baseUrl;
    }
    if (config.appId && !$("#apiAppIdInput").value) {
      $("#apiAppIdInput").value = config.appId;
    }
    $("#apiSecretInput").placeholder = config.secretConfigured
      ? "Saved; leave blank to keep the current secret"
      : "Enter the secret provided by Xiaoyi";
    renderConnection(config);
  } catch (error) {
    state.configured = false;
    renderConnection({ configured: false, missing: [], error: error.message });
  }
  updateSendState();
}

async function loadPromptPresets() {
  try {
    const result = await apiJson("/api/prompt/presets");
    state.appModes = result.presets ?? [];
    state.generalPrompt = result.generalPrompt ?? "";
    selectGeneralMode({ refresh: false });
    renderAppModes();
    renderAppModePickerState();
    updatePromptDirectToggle();
  } catch (error) {
    $("#triagePromptToggle").checked = false;
    showToast(`Prompt presets unavailable: ${error.message}`);
  }
}

function renderAppModes() {
  const grid = $("#appModeGrid");
  grid.replaceChildren();
  const icons = {
    symptom: "⌕",
    report: "▤",
    medication: "✚",
    specialty: "◎",
  };
  state.appModes.forEach((mode) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "app-mode-card";
    button.classList.toggle("active", mode.id === state.activeModeId);
    button.setAttribute("aria-pressed", String(mode.id === state.activeModeId));

    const icon = document.createElement("span");
    icon.className = "app-mode-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = icons[mode.id] || "◇";

    const label = document.createElement("strong");
    label.textContent = mode.label;
    const description = document.createElement("small");
    description.textContent = mode.description;
    const promptState = document.createElement("span");
    promptState.className = `prompt-state ${
      mode.promptConfigured ? "ready" : "pending"
    }`;
    promptState.textContent = mode.promptConfigured
      ? "Prompt ready"
      : "Prompt pending";

    button.append(icon, label, promptState, description);
    button.addEventListener("click", () => selectAppMode(mode.id));
    grid.append(button);
  });
}

function renderAppModePickerState() {
  const mode = activeAppMode();
  const collapsed = state.appModePickerCollapsed;
  $("#appModePicker").classList.toggle("collapsed", collapsed);
  $("#appModeToggle").setAttribute("aria-expanded", String(!collapsed));
  $("#appModeGrid").setAttribute("aria-hidden", String(collapsed));
  setText("#appModeKicker", mode ? "Selected service" : "Choose a service");
  setText(
    "#appModeHeading",
    mode?.label ?? "How can Xiaoyi help today?",
  );
  setText("#appModeToggleLabel", collapsed ? "Change" : "Hide");
}

function setAppModePickerCollapsed(collapsed) {
  state.appModePickerCollapsed = collapsed;
  renderAppModePickerState();
}

function selectAppMode(modeId) {
  const previous = activeAppMode();
  if (previous?.promptConfigured) {
    state.promptDrafts[previous.id] = $("#promptTemplateInput").value;
  } else if (state.generalPrompt) {
    state.promptDrafts.general = $("#promptTemplateInput").value;
  }

  if (state.activeModeId === modeId) {
    selectGeneralMode();
    return;
  }

  state.activeModeId = modeId;
  const mode = activeAppMode();
  if (!mode) return;

  $("#instructionSelect").value = "";
  $("#messageInput").placeholder = mode.inputPlaceholder;
  $("#triagePromptToggle").checked = Boolean(mode.promptConfigured);
  $("#triagePromptToggle").disabled = !mode.promptConfigured;
  $("#promptTemplateInput").disabled = !mode.promptConfigured;
  $("#promptTemplateInput").value = mode.promptConfigured
    ? state.promptDrafts[mode.id] ?? mode.promptTemplate
    : "";
  $("#reportOcrField").hidden = mode.id !== "report";
  $("#healthProfileField").hidden = mode.id !== "medication";
  setText("#activePromptName", `${mode.label} Prompt`);
  setText("#promptTemplateLabel", `${mode.label} Prompt template`);
  setText(
    "#activePromptDescription",
    mode.promptConfigured
      ? "Enabled; edit the template in Advanced parameters"
      : "Prompt pending; this service currently uses its raw API scene",
  );
  state.manualJson = false;
  renderAppModes();
  setAppModePickerCollapsed(true);
  updateComposer();
  updateModeSummary();
  schedulePreview();
  $("#messageInput").focus();
}

function selectGeneralMode({ refresh = true } = {}) {
  const previous = activeAppMode();
  if (previous?.promptConfigured) {
    state.promptDrafts[previous.id] = $("#promptTemplateInput").value;
  }
  state.activeModeId = "";
  $("#instructionSelect").value = "";
  $("#messageInput").placeholder = "Ask a general health question in Cantonese, Traditional Chinese, or English.";
  $("#triagePromptToggle").checked = Boolean(state.generalPrompt);
  $("#triagePromptToggle").disabled = !state.generalPrompt;
  $("#promptTemplateInput").disabled = !state.generalPrompt;
  $("#promptTemplateInput").value = state.promptDrafts.general ?? state.generalPrompt;
  $("#reportOcrField").hidden = true;
  $("#healthProfileField").hidden = true;
  setText("#activePromptName", "General Prompt");
  setText("#promptTemplateLabel", "General Prompt template");
  setText(
    "#activePromptDescription",
    "Used automatically until one of the four services is selected",
  );
  state.manualJson = false;
  renderAppModes();
  renderAppModePickerState();
  updateComposer();
  updateModeSummary();
  if (refresh) schedulePreview();
}

function renderConnection(config = {}) {
  const pill = $("#connectionStatusBtn");
  pill.classList.remove("is-ready", "is-error", "is-busy");
  if (state.running) {
    pill.classList.add("is-busy");
    setText("#connectionLabel", "Request in progress");
  } else if (state.configured && state.token !== "invalid") {
    pill.classList.add("is-ready");
    setText(
      "#connectionLabel",
      state.token === "valid" ? "Token valid" : "API configured",
    );
  } else {
    pill.classList.add("is-error");
    setText(
      "#connectionLabel",
      state.configured ? "Token request failed" : "API not configured",
    );
  }

  setText("#apiStatus", state.configured ? "Configured" : "Not configured");
  setText(
    "#tokenStatus",
    state.token === "valid"
      ? "Valid"
      : state.token === "fetching"
        ? "Obtaining"
        : state.token === "invalid"
          ? "Failed"
          : "Not obtained",
  );
  setText(
    "#wsStatus",
    {
      idle: "Idle",
      authenticating: "Authenticating",
      requesting: "Requesting",
      streaming: "Streaming",
      completed: "Completed",
      cancelled: "Cancelled",
      error: "Error",
    }[state.requestStatus] ?? state.requestStatus,
  );

  const note = $("#configNote");
  if (state.configured) {
    const source = config.persisted
      ? "the persisted local .env configuration"
      : config.source === "runtime"
        ? "the in-memory configuration submitted from this page"
        : "environment-variable configuration";
    note.textContent = `Currently using ${source}${config.baseUrl ? `: ${config.baseUrl}` : ""}. The page never displays the secret or complete Token.`;
  } else {
    const missing = config.missing?.length ? config.missing.join(", ") : "the API credentials";
    note.textContent = `Configure ${missing} in the project .env file, save it, and refresh this page.`;
  }
}

function updateIdentity() {
  state.uid = $("#uidInput").value.trim();
  state.traceId = $("#traceIdInput").value.trim();
  const anonymous = $("#anonymousToggle").checked;
  const hasFiles = state.files.some((file) => file.inputMediaId.trim());
  const visibleUid = anonymous && !hasFiles
    ? "anonymous"
    : state.uid || "Not provided";
  setText(
    "#uidRequestStatus",
    anonymous && !hasFiles
      ? "Omitted for text-only requests; file uploads use this session uid"
      : state.uid
        ? "Included in the current request"
        : "Enter a stable user ID to include uid",
  );
  $("#uidRequestStatus").classList.toggle(
    "included",
    (!anonymous || hasFiles) && Boolean(state.uid),
  );
  setText("#identityShort", visibleUid.length > 13 ? `${visibleUid.slice(0, 11)}…` : visibleUid);
  setText("#identityUid", visibleUid);
  setText("#identityChatId", state.chatId || "Not provided");
  setText("#identityTraceId", state.traceId || "Not provided");
}

function regenerateIds() {
  state.uid = makeId("u_");
  $("#uidInput").value = state.uid;
  startNewConversation();
  loadConversationList();
}

function sceneDetectionReason(instruction) {
  const mode = activeAppMode();
  const attachedFiles = state.files.filter((file) => file.inputMediaId?.trim());
  if ($("#instructionSelect").value) {
    return "Developer override is active";
  }
  if (mode) {
    return `Selected app service: ${mode.label}`;
  }
  if (attachedFiles.length > 1) return "Detected multiple attached files";
  if (attachedFiles.some((file) => file.type === "image")) {
    return "Detected an attached image";
  }
  if (attachedFiles.some((file) => file.type === "pdf")) {
    return "Detected an attached report";
  }
  const reasons = {
    "AI Clinic / Symptom Checker (zzzc)": "Detected symptom-related wording",
    "Health Examination Report Explanation": "Detected report-related wording",
    "Multi-type Report Explanation V2": "Detected a multi-report request",
    "General Consultation (common)": "Fallback for general health questions",
  };
  return reasons[instruction] || "Automatically selected from the current request";
}

function updateModeSummary({ renderFileList = true } = {}) {
  const instruction = selectedInstruction();
  const mode = activeAppMode();
  const automatic = !$("#instructionSelect").value;
  const noSelection = !mode && automatic;
  setText(
    "#modeName",
    noSelection
      ? "General Consultation · General Prompt"
      : `${instructionShort(instruction)} · ${
          automatic ? "App preset" : "Manual override"
        }`,
  );
  setText("#detectedSceneName", noSelection ? "General Consultation (common)" : instruction);
  setText(
    "#sceneDetectionReason",
    noSelection
      ? "No service selected; using the General Prompt"
      : sceneDetectionReason(instruction),
  );
  setText(
    "#promptStatus",
    !mode
      ? $("#triagePromptToggle").checked
        ? "General Prompt enabled"
        : "General Prompt disabled; raw input will be sent"
      : mode.promptConfigured && $("#triagePromptToggle").checked
        ? `${mode.label} Prompt enabled`
        : `${mode.label}: Prompt disabled; raw input will be sent`,
  );
  setText(
    "#sceneModeBadge",
    noSelection ? "General" : automatic ? "App preset" : "Manual override",
  );
  $("#sceneModeBadge").classList.toggle("manual", !automatic);
  const thinkingLabels = {
    disabled: "Standard response",
    enabled: "Deep reasoning",
    auto: "Automatic reasoning",
  };
  setText("#reasoningMode", thinkingLabels[$("#thinkingSelect").value]);
  updatePromptDirectToggle();
  if (
    instructionCodes[instruction] === "imageActiveConsultation"
  ) {
    if (state.files.length > 1) state.files = state.files.slice(0, 1);
    if (!state.files.length) {
      state.files.push({
        inputMediaId: "",
        type: "image",
        fileSource: "current",
      });
    }
    state.files[0].type = "image";
  }
  if (renderFileList) renderFiles();
  updateSendState();
}

function updatePromptDirectToggle() {
  const button = $("#promptDirectToggle");
  const mode = activeAppMode();
  const available = Boolean(mode?.promptConfigured || (!mode && state.generalPrompt));
  const enabled = available && $("#triagePromptToggle").checked;
  button.disabled = !available;
  button.classList.toggle("direct", available && !enabled);
  button.setAttribute("aria-pressed", String(enabled));
  button.textContent = !available
    ? "Prompt unavailable"
    : enabled
      ? "Prompt ON"
      : "Prompt OFF · Direct";
  button.title = !available
    ? "Prompt is unavailable"
    : enabled
      ? "Prompt is enabled. Click to send the raw user input directly."
      : "Prompt is disabled. Click to restore the selected service Prompt.";
}

function applyPromptEnabled(enabled) {
  $("#triagePromptToggle").checked = enabled;
  updateModeSummary({ renderFileList: false });
  state.manualJson = false;
  schedulePreview();
}

function updateComposer() {
  const input = $("#messageInput");
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 190)}px`;
  setText("#charCount", `${input.value.length} characters`);
  updateSendState();
}

function updateSendState() {
  const hasContent =
    $("#messageInput").value.trim() ||
    state.files.some((file) => file.inputMediaId.trim());
  $("#sendBtn").disabled = !hasContent || state.running;
}

function isHttpUrl(value) {
  return /^https?:\/\//i.test(value.trim());
}

function inlineFileFromMessage(message) {
  const match = message.match(
    /https?:\/\/[^\s]+?\.(?:pdf|png|jpe?g|webp|gif|bmp|tiff?)/i,
  );
  if (!match) return null;
  const url = match[0];
  return {
    url,
    type: /\.pdf$/i.test(url) ? "pdf" : "image",
    remainingMessage: message.replace(url, " ").replace(/\s+/g, " ").trim(),
  };
}

async function prepareInlineFileFromMessage() {
  const input = $("#messageInput");
  const inlineFile = inlineFileFromMessage(input.value);
  if (!inlineFile) return true;

  const existing = state.files.find(
    (file) => file.sourceUrl === inlineFile.url || file.inputMediaId === inlineFile.url,
  );
  const file = existing || {
    inputMediaId: inlineFile.url,
    type: inlineFile.type,
    fileSource: "current",
    status: "",
  };
  if (!existing) state.files.push(file);
  file.type = inlineFile.type;
  $("#requestSettings").hidden = false;
  renderFiles();
  await resolveFileUrl(file);

  if (isHttpUrl(file.inputMediaId)) {
    $("#composerError").textContent =
      "The file URL was detected, but OCR did not complete. The message was not sent.";
    return false;
  }
  input.value = inlineFile.remainingMessage;
  updateComposer();
  schedulePreview();
  return true;
}

function normalisePublicFileUrl(value) {
  const original = value.trim();
  if (!isHttpUrl(original)) return original;

  try {
    const url = new URL(original);
    const parts = url.pathname.split("/").filter(Boolean);
    if (url.hostname === "github.com" && parts[2] === "blob" && parts.length >= 5) {
      const [owner, repository, , revision, ...filePath] = parts;
      return `https://cdn.jsdelivr.net/gh/${owner}/${repository}@${revision}/${filePath.join("/")}`;
    }
    if (url.hostname === "raw.githubusercontent.com" && parts.length >= 4) {
      const [owner, repository, revision, ...filePath] = parts;
      return `https://cdn.jsdelivr.net/gh/${owner}/${repository}@${revision}/${filePath.join("/")}`;
    }
  } catch {
    return original;
  }
  return original;
}

function friendlyOcrError(message) {
  if (/504|Gateway Time-out/i.test(message)) {
    return "Xiaoyi OCR timed out while processing this file (upstream 504).";
  }
  if (/Timed out while Xiaoyi/i.test(message)) {
    return "Xiaoyi is still processing the file, but the OCR request timed out.";
  }
  if (/系統服務異常|系统服务异常/.test(message)) {
    return "Xiaoyi OCR returned a system service error. Check that this is a direct public file URL.";
  }
  return message;
}

async function resolveFileUrl(file) {
  const originalUrl = file.inputMediaId.trim();
  const fileUrl = normalisePublicFileUrl(originalUrl);
  if (!isHttpUrl(fileUrl) || file.resolving) return;

  file.resolving = true;
  file.status = fileUrl === originalUrl
    ? `Uploading URL to Xiaoyi ${file.type.toUpperCase()} OCR…`
    : `GitHub link converted; uploading to Xiaoyi ${file.type.toUpperCase()} OCR…`;
  renderFiles();
  try {
    const result = await apiJson("/api/media/resolve-url", {
      method: "POST",
      body: JSON.stringify({
        file_url: fileUrl,
        file_type: file.type,
        uid: ensureFileRequestUid(),
      }),
    });
    if (!result.ok) throw new Error(result.error);
    file.sourceUrl = originalUrl;
    file.resolvedUrl = fileUrl;
    file.inputMediaId = result.inputMediaId;
    file.ocrData = result.ocrData;
    file.status = `Ready · inputMediaId ${result.inputMediaId}`;
    showToast(`${file.type.toUpperCase()} OCR completed and attached`);
    schedulePreview();
    updateSendState();
    updateModeSummary({ renderFileList: false });
  } catch (error) {
    file.status = `OCR processing failed: ${friendlyOcrError(error.message)}`;
  } finally {
    file.resolving = false;
    renderFiles();
  }
}

function renderFiles() {
  const list = $("#fileList");
  list.replaceChildren();
  const imageOnly =
    instructionCodes[selectedInstruction()] === "imageActiveConsultation";
  state.files.forEach((file, index) => {
    const row = document.createElement("div");
    row.className = "file-row";

    const mediaId = document.createElement("input");
    mediaId.type = "text";
    mediaId.placeholder = "Paste a public PDF/image URL or GitHub file link";
    mediaId.value = file.inputMediaId;
    mediaId.setAttribute("aria-label", `File ${index + 1} inputMediaId`);
    mediaId.addEventListener("input", () => {
      file.inputMediaId = mediaId.value;
      file.sourceUrl = "";
      file.resolvedUrl = "";
      file.status = "";
      file.ocrData = null;
      if (!imageOnly && /\.pdf(?:$|[?#])/i.test(mediaId.value.trim())) {
        file.type = "pdf";
        type.value = "pdf";
      }
      schedulePreview();
      updateSendState();
      updateModeSummary({ renderFileList: false });
      renderResolveButton();
    });

    const type = document.createElement("select");
    type.setAttribute("aria-label", `File ${index + 1} type`);
    [
      ["image", "image"],
      ["pdf", "pdf"],
      ["voice", "voice"],
    ].forEach(([value, label]) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      type.append(option);
    });
    type.value = imageOnly ? "image" : file.type;
    type.disabled = imageOnly;
    type.addEventListener("change", () => {
      file.type = type.value;
      file.ocrData = null;
      updateModeSummary();
      schedulePreview();
      renderResolveButton();
    });

    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.title = "Remove file";
    remove.addEventListener("click", () => {
      state.files.splice(index, 1);
      updateModeSummary();
      schedulePreview();
      updateSendState();
    });

    const resolve = document.createElement("button");
    resolve.type = "button";
    resolve.className = "resolve-file-button";
    const renderResolveButton = () => {
      resolve.hidden =
        !isHttpUrl(mediaId.value) || !["image", "pdf"].includes(file.type);
      resolve.textContent = file.resolving ? "Running OCR…" : "Upload & run OCR";
      resolve.disabled = Boolean(file.resolving);
    };
    resolve.addEventListener("click", () => resolveFileUrl(file));
    renderResolveButton();

    row.append(mediaId, type, resolve, remove);
    if (file.status) {
      const status = document.createElement("small");
      status.className = file.status.startsWith("OCR processing failed")
        ? "file-status error"
        : "file-status";
      status.textContent = file.status;
      row.append(status);
    } else if (file.sourceUrl) {
      const status = document.createElement("small");
      status.className = "file-status";
      status.textContent = file.resolvedUrl && file.resolvedUrl !== file.sourceUrl
        ? `GitHub source converted to ${file.resolvedUrl}`
        : `Resolved from ${file.sourceUrl}`;
      row.append(status);
    }
    if (file.ocrData) {
      const details = document.createElement("details");
      details.className = "ocr-result";
      const summary = document.createElement("summary");
      summary.textContent = "View complete OCR result";
      const raw = document.createElement("pre");
      raw.textContent = JSON.stringify(file.ocrData, null, 2);
      details.append(summary, raw);
      row.append(details);
    }
    list.append(row);
  });

  $("#addFileBtn").disabled = imageOnly || state.files.length >= 5;
}

function addFile() {
  if (state.files.length >= 5) return;
  const imageOnly =
    instructionCodes[selectedInstruction()] === "imageActiveConsultation";
  state.files.push({
    inputMediaId: "",
    type: activeAppMode()?.id === "report" ? "pdf" : "image",
    fileSource: "current",
    status: "",
  });
  updateModeSummary();
}

function schedulePreview() {
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(() => refreshPreview(false), 180);
}

async function refreshPreview(force = false) {
  if (state.manualJson && !force) return true;
  try {
    const payload = collectPayload();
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
      $("#jsonError").textContent = `Request preview failed: ${error.message}`;
    return false;
  }
}

function parseEditorJson() {
  try {
    const request = JSON.parse($("#jsonEditor").value);
    $("#jsonError").textContent = "";
    return request;
  } catch (error) {
    $("#jsonError").textContent = `Invalid JSON: ${error.message}`;
    openDeveloper("request");
    return null;
  }
}

function closePopovers() {
  $$(".popover").forEach((item) => (item.hidden = true));
}

function setLogTab(tab) {
  state.logTab = tab;
  $$("[data-log-tab]").forEach((button) => {
    button.classList.toggle("active", button.dataset.logTab === tab);
  });
  renderFrameList();
}

function openDeveloper(tab = "request") {
  closePopovers();
  $(".app-shell").classList.add("developer-open");
  switchDeveloperTab(tab);
  if (tab === "response") {
    const hasError = state.frames.some(
      (entry) => entry.kinds?.includes("errors") || entry.kind === "errors",
    );
    setLogTab(hasError ? "errors" : state.logTab);
  }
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
  const attachedCount = state.files.filter((file) => file.inputMediaId).length;
  bubble.textContent = message
    ? `${message}${attachedCount ? `\n\n[${attachedCount} file(s) attached]` : ""}`
    : `${attachedCount} file(s) attached`;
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
  reasoningToggle.innerHTML = "<span>Deep reasoning</span><span>Collapse</span>";
  const reasoningContent = document.createElement("div");
  reasoningContent.className = "reasoning-content";
  reasoningToggle.addEventListener("click", () => {
    reasoningContent.hidden = !reasoningContent.hidden;
    reasoningToggle.lastElementChild.textContent = reasoningContent.hidden ? "Expand" : "Collapse";
  });
  reasoningCard.append(reasoningToggle, reasoningContent);

  const answer = document.createElement("div");
  answer.className = "answer-content typing-caret";

  const toolPanel = document.createElement("section");
  toolPanel.className = "tool-panel";
  toolPanel.hidden = true;
  const toolHeading = document.createElement("div");
  toolHeading.className = "tool-heading";
  toolHeading.textContent = "Tool Calls";
  const toolList = document.createElement("div");
  toolList.className = "tool-list";
  toolPanel.append(toolHeading, toolList);

  const responseMeta = document.createElement("div");
  responseMeta.className = "response-meta";
  responseMeta.hidden = true;

  const toolbar = document.createElement("div");
  toolbar.className = "answer-toolbar";
  toolbar.hidden = true;
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = "Copy answer";
  copy.addEventListener("click", async () => {
    await navigator.clipboard.writeText(answer.textContent);
    showToast("Answer copied");
  });
  const log = document.createElement("button");
  log.type = "button";
  log.textContent = "View response logs";
  log.addEventListener("click", () => openDeveloper("response"));
  const completion = document.createElement("span");
  completion.className = "completion-label";
  toolbar.append(copy, log, completion);

  assistant.append(banner, reasoningCard, toolPanel, answer, responseMeta, toolbar);
  turn.append(user, assistant);
  $("#messageList").append(turn);

  return {
    turn,
    banner,
    bannerTitle,
    bannerDesc,
    reasoningCard,
    reasoningContent,
    toolPanel,
    toolList,
    answer,
    responseMeta,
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

function formatDuration(milliseconds) {
  if (milliseconds === null || milliseconds === undefined) return "—";
  if (milliseconds < 1000) return `${milliseconds} ms`;
  return `${(milliseconds / 1000).toFixed(2)} s`;
}

function renderToolCalls(turn, tools = []) {
  turn.toolList.replaceChildren();
  turn.toolPanel.hidden = !tools.length;
  tools.forEach((tool, index) => {
    const card = document.createElement("article");
    card.className = `tool-call ${tool.status || "started"}`;
    const header = document.createElement("div");
    header.className = "tool-call-header";
    const title = document.createElement("strong");
    title.textContent = tool.toolName || tool.toolCode || `Tool ${index + 1}`;
    const status = document.createElement("span");
    status.textContent = {
      started: "Started",
      arguments: "Arguments ready",
      ended: "Call ended",
      completed: "Result received",
    }[tool.status] || tool.status || "Processing";
    header.append(title, status);

    const details = document.createElement("div");
    details.className = "tool-call-details";
    if (tool.toolCode) {
      const code = document.createElement("code");
      code.textContent = tool.toolCode;
      details.append(code);
    }
    if (tool.elapsedMs !== null && tool.elapsedMs !== undefined) {
      const elapsed = document.createElement("span");
      elapsed.textContent = formatDuration(tool.elapsedMs);
      details.append(elapsed);
    }

    card.append(header, details);
    if (tool.args !== null && tool.args !== undefined) {
      const args = document.createElement("pre");
      args.textContent = `Arguments\n${JSON.stringify(tool.args, null, 2)}`;
      card.append(args);
    }
    if (tool.response !== null && tool.response !== undefined) {
      const result = document.createElement("pre");
      result.textContent = `Result\n${JSON.stringify(tool.response, null, 2)}`;
      card.append(result);
    }
    turn.toolList.append(card);
  });
}

function applyTurnSummary(summary) {
  const turn = state.activeTurn;
  if (!turn || !summary) return;
  if (typeof summary.answer === "string") turn.answer.textContent = summary.answer;
  if (typeof summary.reasoning === "string" && summary.reasoning) {
    turn.reasoningCard.hidden = false;
    turn.reasoningContent.textContent = summary.reasoning;
  }
  renderToolCalls(turn, summary.tools);

  const timing = summary.timing || {};
  const metaItems = [
    summary.currentEvent && `Event ${summary.currentEvent}`,
    `First output ${formatDuration(timing.firstOutputMs)}`,
    `Total ${formatDuration(timing.totalMs)}`,
    summary.finishReason && `Finish reason ${summary.finishReason}`,
    summary.chatId && `chatId ${summary.chatId}`,
    summary.traceId && `traceId ${summary.traceId}`,
  ].filter(Boolean);
  turn.responseMeta.replaceChildren(
    ...metaItems.map((text) => {
      const item = document.createElement("span");
      item.textContent = text;
      return item;
    }),
  );
  turn.responseMeta.hidden = !metaItems.length;

  if (!summary.completed && !summary.error && summary.currentEvent) {
    updateTurnStatus(
      "",
      `Streaming · ${summary.currentEvent}`,
      `${summary.eventCount ?? state.frames.length} SSE event(s) received`,
    );
  }
  $("#conversation").scrollTop = $("#conversation").scrollHeight;
}

function getVisibleFrames() {
  const active = state.logTab;
  return state.frames.filter(
    (entry) => entry.kinds?.includes(active) || entry.kind === active,
  );
}

function renderFrameList() {
  const list = $("#frameList");
  list.replaceChildren();
  const visibleFrames = getVisibleFrames();
  setText("#frameBadge", String(state.frames.length));
  if (!visibleFrames.length) {
    const empty = document.createElement("div");
    empty.className = "panel-empty";
    empty.textContent = "Response content for the selected category will appear here after a request is sent.";
    list.append(empty);
    return;
  }

  [...visibleFrames].reverse().forEach((entry) => {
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
    message.textContent = entry.statusMessage || "Response event";
    const time = document.createElement("span");
    time.className = "frame-time";
    time.textContent = entry.time;
    const raw = document.createElement("pre");
    raw.className = "frame-json";
    raw.textContent = JSON.stringify(entry.frame, null, 2);
    raw.hidden = !entry.kinds?.includes("errors");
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

function recordErrorLog(message, details = {}) {
  const entry = {
    seq: state.frames.length + 1,
    frame: {
      type: "error",
      stage: details.stage ?? "client",
      message,
      summary: details.summary ?? null,
      diagnostics: details.diagnostics ?? null,
    },
    raw: message,
    statusCode: details.statusCode ?? "ERROR",
    statusMessage: details.statusMessage ?? "Error",
    time: nowLabel(),
    kinds: ["raw", "errors"],
  };
  state.frames.push(entry);
  renderFrameList();
  if (state.activeTurn) {
    state.activeTurn.log.textContent = `View response logs (${state.frames.length})`;
  }
}

async function sendRequest() {
  $("#composerError").textContent = "";
  const inlineFileReady = await prepareInlineFileFromMessage();
  if (!inlineFileReady) return;
  if (state.files.some((file) => isHttpUrl(file.inputMediaId))) {
    $("#composerError").textContent =
      "Resolve each public image URL to an inputMediaId before sending.";
    $("#requestSettings").hidden = false;
    return;
  }
  if (!state.manualJson) {
    const previewOk = await refreshPreview(true);
    if (!previewOk) {
      $("#composerError").textContent = "The request is invalid. Check the message in Developer View.";
      openDeveloper("request");
      return;
    }
  }
  const request = parseEditorJson();
  if (!request) return;

  const message = $("#messageInput").value.trim();
  state.frames = [];
  state.logTab = "raw";
  $$("[data-log-tab]").forEach((item) => item.classList.toggle("active", item.dataset.logTab === "raw"));
  renderFrameList();
  state.activeTurn = createMessageTurn(message, selectedInstruction());
  state.requestStartedAt = performance.now();
  updateTurnStatus("", "Preparing request", "Connecting to the local debugging service…");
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
      body: JSON.stringify({
        request,
        message,
        history_enabled: $("#historyEnabledToggle").checked,
        active_chat_id: state.chatId,
      }),
      signal: controller.signal,
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error(detail || `HTTP ${response.status}`);
    }
    if (!response.body) {
      throw new Error("The browser did not receive a readable SSE response stream.");
    }
    await consumeSSEStream(response, handleStreamMessage, controller.signal);
    if (state.running) {
      failTurn("The SSE connection ended without a completion event.");
    }
  } catch (error) {
    if (error.name !== "AbortError" && state.running) {
      recordErrorLog(error.message, {
        stage: "browser",
        statusMessage: "Browser request error",
      });
      failTurn(`SSE request failed: ${error.message}`);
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
    const [title, description] = statusCopy[data.state] ?? ["Processing", data.state];
    if (data.state === "authenticating") state.token = "fetching";
    if (data.state === "requesting") state.token = "valid";
    updateTurnStatus("", title, description);
    renderConnection();
    return;
  }

  if (data.type === "event") {
    state.requestStatus = "streaming";
    const businessType = data.businessType || data.data?.event?.type;
    const parsedFrame = businessType || data.data?.event?.code;
    const kinds = ["raw"];
    if (parsedFrame) kinds.push("parsed");
    if (businessType?.startsWith("TOOL_CALL_")) kinds.push("tools");
    state.frames.push({
      seq: data.seq,
      frame: data.data,
      raw: data.raw,
      statusCode: data.statusCode,
      statusMessage: data.businessType || data.statusMessage || "SSE event",
      time: nowLabel(),
      kinds,
    });
    renderFrameList();
    if (state.activeTurn) {
      state.activeTurn.log.textContent = `View response logs (${state.frames.length})`;
    }
    renderConnection();
    return;
  }

  if (data.type === "update") {
    state.requestStatus = "streaming";
    applyTurnSummary(data.summary);
    renderConnection();
    return;
  }

  if (data.type === "complete") {
    finishTurn(data);
    return;
  }

  if (data.type === "error") {
    if (data.stage === "authentication") state.token = "invalid";
    recordErrorLog(data.message, {
      stage: data.stage,
      summary: data.summary,
      diagnostics: data.diagnostics,
      statusCode: data.diagnostics?.httpStatus,
      statusMessage: data.diagnostics?.httpStatus
        ? "Upstream HTTP error"
        : "Error",
    });
    failTurn(data.message, data.summary);
  }
}

function finishTurn(data) {
  if (!state.activeTurn) return;
  const summary = data.summary || data.metadata || {};
  applyTurnSummary(summary);
  state.activeTurn.banner.hidden = true;
  state.activeTurn.answer.classList.remove("typing-caret");
  state.activeTurn.toolbar.hidden = false;
  const elapsed = formatDuration(
    summary.timing?.totalMs ?? performance.now() - state.requestStartedAt,
  );
  state.activeTurn.completion.textContent =
    `Completed · ${elapsed} · ${summary.eventCount ?? state.frames.length} event(s)`;
  state.requestStatus = "completed";
  setRunning(false);
  state.activeTurn = null;
  regenerateRequestOnly();
  loadConversationList();
}

function failTurn(message, summary = null) {
  if (!state.activeTurn) return;
  applyTurnSummary(summary);
  updateTurnStatus("error", "Request failed", message);
  state.activeTurn.answer.classList.remove("typing-caret");
  state.activeTurn.toolbar.hidden = false;
  state.requestStatus = "error";
  setRunning(false);
  state.activeTurn = null;
}

function stopRequest() {
  state.controller?.abort();
  if (state.activeTurn) {
    updateTurnStatus("stopped", "Request stopped", "The partial answer and received SSE events have been preserved.");
    state.activeTurn.answer.classList.remove("typing-caret");
    state.activeTurn.toolbar.hidden = false;
  }
  state.requestStatus = "cancelled";
  setRunning(false);
  state.activeTurn = null;
}

function regenerateRequestOnly() {
  state.traceId = makeUuid();
  $("#traceIdInput").value = state.traceId;
  updateIdentity();
  state.manualJson = false;
  schedulePreview();
}

async function clearCurrentConversation() {
  try {
    const result = await apiJson("/api/conversation/clear", {
      method: "POST",
      body: JSON.stringify({
        uid: $("#anonymousToggle").checked ? "" : $("#uidInput").value.trim(),
        chat_id: $("#chatIdInput").value.trim(),
      }),
    });
    $("#historyInput").value = "[]";
    state.manualJson = false;
    resetConversationView();
    await loadConversationList();
    schedulePreview();
    showToast(`Conversation cleared (${result.removedMessages} stored messages)`);
  } catch (error) {
    showToast(`Could not clear conversation: ${error.message}`);
  }
}

function togglePopover(popover) {
  const shouldOpen = popover.hidden;
  closePopovers();
  if (shouldOpen) closeDeveloper();
  popover.hidden = !shouldOpen;
}

function closeRequestSettings({ confirmSaved = false } = {}) {
  const panel = $("#requestSettings");
  if (panel.hidden) return;
  panel.hidden = true;
  if (confirmSaved) showToast("Request settings saved");
}

function bindEvents() {
  $("#messageInput").addEventListener("input", () => {
    updateComposer();
    updateModeSummary({ renderFileList: false });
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
  $("#promptDirectToggle").addEventListener("click", () => {
    applyPromptEnabled(!$("#triagePromptToggle").checked);
  });
  $("#appModeToggle").addEventListener("click", () => {
    setAppModePickerCollapsed(!state.appModePickerCollapsed);
  });

  $("#settingsBtn").addEventListener("click", () => {
    const panel = $("#requestSettings");
    if (panel.hidden) {
      panel.hidden = false;
    } else {
      closeRequestSettings();
    }
  });
  $("#modeSummary").addEventListener("click", () => {
    $("#requestSettings").hidden = false;
  });
  $("#closeSettingsBtn").addEventListener("click", () => {
    closeRequestSettings({ confirmSaved: true });
  });
  document.addEventListener("pointerdown", (event) => {
    const target = event.target;
    const panel = $("#requestSettings");
    if (
      panel.hidden ||
      !(target instanceof Element) ||
      panel.contains(target) ||
      target.closest("#settingsBtn, #modeSummary")
    ) {
      return;
    }
    closeRequestSettings({ confirmSaved: true });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeRequestSettings({ confirmSaved: true });
    }
  });
  $("#instructionSelect").addEventListener("change", () => {
    updateModeSummary();
    schedulePreview();
  });
  $("#thinkingSelect").addEventListener("change", () => {
    updateModeSummary();
    schedulePreview();
  });
  $("#triagePromptToggle").addEventListener("change", () => {
    applyPromptEnabled($("#triagePromptToggle").checked);
  });
  $("#promptTemplateInput").addEventListener("input", () => {
    const mode = activeAppMode();
    if (mode?.promptConfigured) {
      state.promptDrafts[mode.id] = $("#promptTemplateInput").value;
    }
    state.manualJson = false;
    schedulePreview();
  });
  $("#reportOcrInput").addEventListener("input", schedulePreview);
  $("#healthProfileInput").addEventListener("input", schedulePreview);
  $("#uidInput").addEventListener("input", () => {
    if ($("#uidInput").value.trim()) {
      $("#anonymousToggle").checked = false;
    }
    updateIdentity();
    schedulePreview();
  });
  $("#traceIdInput").addEventListener("input", () => {
    updateIdentity();
    schedulePreview();
  });
  $("#anonymousToggle").addEventListener("change", () => {
    updateIdentity();
    resetConversationView();
    loadConversationList();
    schedulePreview();
  });
  $("#regenerateIdsBtn").addEventListener("click", regenerateIds);
  $("#identityRegenerateBtn").addEventListener("click", regenerateIds);
  $("#addFileBtn").addEventListener("click", addFile);
  [
    "#deviceTypeSelect",
    "#langSelect",
    "#interactionModeInput",
    "#interactionStyleInput",
    "#historyInput",
    "#backgroundInput",
    "#dialStatusInput",
    "#extParamsInput",
  ].forEach((selector) => {
    $(selector).addEventListener("input", schedulePreview);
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
    showToast("Request JSON copied");
  });
  $("#restoreJsonBtn").addEventListener("click", () => {
    state.manualJson = false;
    refreshPreview(true);
  });
  $("#clearFramesBtn").addEventListener("click", () => {
    state.frames = [];
    renderFrameList();
  });
  $("#historyEnabledToggle").addEventListener("change", () => {
    state.historyEnabled = $("#historyEnabledToggle").checked;
    schedulePreview();
  });
  $("#clearConversationBtn").addEventListener("click", clearCurrentConversation);
  $("#newChatBtn").addEventListener("click", startNewConversation);
  $("#historyToggleBtn").addEventListener("click", () => {
    $("#historyEnabledToggle").checked = !$("#historyEnabledToggle").checked;
    state.historyEnabled = $("#historyEnabledToggle").checked;
    schedulePreview();
  });
  $("#viewHistoryBtn").addEventListener("click", () => {
    const value = $("#historyInput").value || "[]";
    showToast(`Current history value: ${value}`);
  });
  $("#editHistoryBtn").addEventListener("click", () => {
    $("#historyInput").focus();
    showToast("Edit history directly in the history text area");
  });
  $$("[data-log-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      setLogTab(button.dataset.logTab);
    });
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
      showToast(result.ok ? "Token refreshed" : result.error);
    } catch (error) {
      state.token = "invalid";
      renderConnection();
      showToast(`Failed to obtain Token: ${error.message}`);
    }
  });
  $("#configureApiBtn").addEventListener("click", async () => {
    const button = $("#configureApiBtn");
    const errorBox = $("#credentialError");
    const baseUrl = $("#apiBaseUrlInput").value.trim();
    const appId = $("#apiAppIdInput").value.trim();
    const secret = $("#apiSecretInput").value;
    errorBox.textContent = "";
    if (!baseUrl || !appId) {
      errorBox.textContent = "Enter the API Base URL and appId.";
      return;
    }
    if (!secret && !state.secretConfigured) {
      errorBox.textContent = "The secret is required when saving credentials for the first time.";
      return;
    }
    if (!secret && state.savedAppId && appId !== state.savedAppId) {
      errorBox.textContent = "A matching secret is required when changing the appId.";
      return;
    }

    button.disabled = true;
    button.textContent = "Obtaining Token…";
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
        showToast("Configuration saved to the local .env file and Token obtained");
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
      errorBox.textContent = `Configuration failed: ${error.message}`;
      renderConnection();
    } finally {
      button.disabled = false;
      button.textContent = "Save and Obtain Token";
    }
  });
}

async function init() {
  $("#uidInput").value = state.uid;
  $("#chatIdInput").value = state.chatId;
  $("#traceIdInput").value = state.traceId;
  updateIdentity();
  updateModeSummary();
  updateComposer();
  state.historyEnabled = $("#historyEnabledToggle").checked;
  renderFrameList();
  bindEvents();
  await Promise.all([loadConfigStatus(), loadPromptPresets(), loadConversationList()]);
  await refreshPreview(true);
}

init();
