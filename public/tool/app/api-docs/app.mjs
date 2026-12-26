import { materializeCatalogModule } from "./catalog-normalize.mjs";
import {
    buildCurlExample,
    buildPythonExample,
    escapeHtml,
    renderEndpointDocument,
    renderModuleDocument
} from "./catalog-view.mjs";
import {
    collectParameters as collectParameterValues,
    editableParameters,
    renderParameterForm as renderParameterFields,
    updateParameterAvailability
} from "./parameter-form.mjs";
import {
    bindResponseTabs,
    clearResponse,
    renderResponse,
    renderResponseError
} from "./response-view.mjs";
import { buildApiDocsMarkdown, downloadMarkdown } from "./markdown-export.mjs";
import { createToast, renderEndpointNavigation, renderSessionStatus } from "./ui-shell.mjs";

const state = {
    systems: [],
    modules: [],
    endpointRecords: new Map(),
    selectedView: "endpoint",
    selectedId: "",
    selectedModuleId: "",
    search: "",
    backendAvailable: false,
    activeExecution: null,
    sessions: new Map(),
    options: new Map(),
    keepAliveTimers: new Map(),
    codeLanguage: "curl"
};

const elements = {
    endpointList: document.getElementById("systemNavigation"),
    document: document.getElementById("endpointDocument"),
    search: document.getElementById("endpointSearch"),
    exportMarkdownButton: document.getElementById("exportMarkdownButton"),
    themeToggle: document.getElementById("themeToggle"),
    endpointConsole: document.getElementById("endpointConsole"),
    endpointSessionLabel: document.getElementById("endpointSessionLabel"),
    sessionState: document.getElementById("sessionState"),
    sessionDetail: document.getElementById("sessionDetail"),
    sessionIdentity: document.getElementById("sessionIdentity"),
    parameterForm: document.getElementById("parameterForm"),
    sendRequestButton: document.getElementById("sendRequestButton"),
    responseSection: document.getElementById("responseSection"),
    responseMeta: document.getElementById("responseMeta"),
    responseTable: document.getElementById("responseTable"),
    responseJson: document.getElementById("responseJson"),
    responseRaw: document.getElementById("responseRaw"),
    responseHeaders: document.getElementById("responseHeaders"),
    toast: document.getElementById("toast")
};
const showToast = createToast(elements.toast);
let followProgressiveResponse = true;

function isNearBottom(element) {
    return element.scrollHeight - element.scrollTop - element.clientHeight < 20;
}

function scrollProgressiveResponseToBottom() {
    if (followProgressiveResponse && elements.responseTable) {
        elements.responseTable.scrollTop = elements.responseTable.scrollHeight;
    }
}

async function fetchJson(path, options) {
    const response = await fetch(path, { cache: "no-store", ...options });
    let payload;
    try {
        payload = await response.json();
    } catch (_error) {
        throw new Error(`请求返回 HTTP ${response.status}`);
    }
    if (!response.ok) throw new Error(payload.error || `请求返回 HTTP ${response.status}`);
    return payload;
}

async function loadCatalog() {
    const index = await fetchJson("./catalog/index.json");
    state.systems = Array.isArray(index.systems) ? index.systems : [];
    state.modules = await Promise.all(index.modules.map(async (item) => {
        const source = String(item.source || "").replace(/^\.\//, "");
        const module = materializeCatalogModule(await fetchJson(`./catalog/${source}`));
        return { ...module, catalogSource: `./catalog/${source}` };
    }));
    state.endpointRecords.clear();
    state.modules.forEach((module) => {
        (module.endpoints || []).forEach((endpoint) => {
            const fullId = `${module.id}.${endpoint.id}`;
            const system = state.systems.find((item) => item.id === module.systemId) || null;
            state.endpointRecords.set(fullId, { module, endpoint, system, fullId, modules: state.modules });
        });
    });
}

function selectedRecord() {
    return state.endpointRecords.get(state.selectedId) || null;
}

function selectedModule() {
    return state.modules.find((module) => module.id === state.selectedModuleId) || null;
}

function systemById(systemId) {
    return state.systems.find((system) => system.id === systemId) || null;
}

function activeSystemId() {
    return selectedRecord()?.module.systemId || selectedModule()?.systemId || state.systems[0]?.id || "";
}

function activeSessionStatus() {
    return state.sessions.get(activeSystemId()) || null;
}

function activeSessionReady() {
    return activeSessionStatus()?.ready === true;
}

function renderNavigation() {
    if (!(elements.endpointList instanceof HTMLElement)) return;
    renderEndpointNavigation(
        elements.endpointList,
        state.systems,
        state.modules,
        [...state.endpointRecords.values()],
        { view: state.selectedView, moduleId: state.selectedModuleId, endpointId: state.selectedId },
        state.search,
    );
}

function renderParameterForm() {
    const record = selectedRecord();
    if (!record || !(elements.parameterForm instanceof HTMLElement)) return;
    renderParameterFields(elements.parameterForm, record, state.options, handleParameterChange);
    updateRuntimeControls();
}

function collectParameters() {
    return collectParameterValues(elements.parameterForm);
}

function handleParameterChange() {
    updateRuntimeControls();
    renderCodeExample();
}

function exportMarkdown() {
    if (!state.modules.length) return;
    downloadMarkdown(buildApiDocsMarkdown(state.modules, state.systems));
    showToast("API 文档 Markdown 已导出");
}

function renderCodeExample() {
    const record = selectedRecord();
    const target = document.getElementById("codeExample");
    if (!record || !(target instanceof HTMLElement)) return;
    target.textContent = state.codeLanguage === "python"
        ? buildPythonExample(record, collectParameters())
        : buildCurlExample(record, collectParameters());
}

function renderDocument() {
    if (!(elements.document instanceof HTMLElement)) return;
    if (state.selectedView === "module") {
        const module = selectedModule();
        elements.document.innerHTML = renderModuleDocument(module, systemById(module?.systemId), state.modules);
    } else {
        elements.document.innerHTML = renderEndpointDocument(selectedRecord(), state.codeLanguage, collectParameters());
    }
}

function applySessionStatus(systemId, status, notifyExpiry = false) {
    const wasReady = state.sessions.get(systemId)?.ready === true;
    state.sessions.set(systemId, status || null);
    updateKeepAliveTimer(systemId, status);
    const ready = status?.ready === true;
    if (wasReady && !ready) {
        state.options.clear();
        if (notifyExpiry) showToast(`${systemById(systemId)?.name || systemId} Cookie 已失效`, true);
    }
    updateRuntimeControls();
}

function updateKeepAliveTimer(systemId, status) {
    const keepAlive = status?.keepAlive || {};
    const total = Number(keepAlive.nextIntervalSeconds || 0);
    if (status?.ready !== true || keepAlive.running !== true || total <= 0) {
        state.keepAliveTimers.delete(systemId);
        return;
    }
    const stamp = String(keepAlive.lastCheckedAt || "");
    const previous = state.keepAliveTimers.get(systemId);
    if (!previous || previous.stamp !== stamp || previous.total !== total) {
        state.keepAliveTimers.set(systemId, { stamp, total, startedAt: Date.now() });
    }
}

function currentKeepAliveCountdown(systemId) {
    const timer = state.keepAliveTimers.get(systemId);
    if (!timer) return null;
    return {
        total: timer.total,
        remaining: Math.max(0, timer.total - (Date.now() - timer.startedAt) / 1000),
    };
}

const expiryArmed = new Map();
let expirySyncQueued = false;

function refreshKeepAliveCountdowns() {
    const systemId = activeSystemId();
    const status = state.sessions.get(systemId) || null;
    const countdown = currentKeepAliveCountdown(systemId);
    renderSessionStatus({
        sessionState: elements.sessionState,
        sessionDetail: elements.sessionDetail,
        sessionIdentity: elements.sessionIdentity,
        keepAliveRing: document.getElementById("endpointKeepAliveRing"),
        keepAliveCountdown: document.getElementById("endpointKeepAliveCountdown"),
    }, status, systemById(systemId)?.name || systemId, countdown);
    if (!systemId || !state.backendAvailable) return;
    if (countdown && countdown.remaining > 0.5) {
        expiryArmed.set(systemId, true);
    } else if (expiryArmed.get(systemId)) {
        expiryArmed.set(systemId, false);
        if (!expirySyncQueued) {
            expirySyncQueued = true;
            void refreshSessionStatus().finally(() => {
                window.setTimeout(() => {
                    expirySyncQueued = false;
                }, 1200);
            });
        }
    }
}

function applySessionStatuses(statuses, notifyExpiry = false) {
    state.systems.forEach((system) => applySessionStatus(system.id, statuses?.[system.id] || null, notifyExpiry));
}

function updateRuntimeControls() {
    const systemId = activeSystemId();
    const system = systemById(systemId) || { name: systemId };
    const status = activeSessionStatus();
    const ready = status?.ready === true;
    if (elements.endpointSessionLabel) elements.endpointSessionLabel.textContent = `${system.name}会话`;
    renderSessionStatus({
        sessionState: elements.sessionState,
        sessionDetail: elements.sessionDetail,
        sessionIdentity: elements.sessionIdentity,
        keepAliveRing: document.getElementById("endpointKeepAliveRing"),
        keepAliveCountdown: document.getElementById("endpointKeepAliveCountdown"),
    }, status, system.name, currentKeepAliveCountdown(systemId));
    updateParameterAvailability(elements.parameterForm, ready);
    if (elements.sendRequestButton) {
        elements.sendRequestButton.disabled = !ready || state.activeExecution !== null;
        elements.sendRequestButton.textContent = selectedRecord()?.endpoint.execution?.kind === "local-workflow"
            ? selectedRecord()?.endpoint.name || "执行本地工作流"
            : "发送真实请求";
    }
}

function showSelectedView() {
    if (elements.endpointConsole) elements.endpointConsole.hidden = state.selectedView !== "endpoint";
}

function selectModule(moduleId) {
    if (!state.modules.some((module) => module.id === moduleId)) return;
    state.selectedView = "module";
    state.selectedId = "";
    state.selectedModuleId = moduleId;
    renderNavigation();
    showSelectedView();
    renderDocument();
    updateRuntimeControls();
}

async function selectEndpoint(endpointId) {
    if (!state.endpointRecords.has(endpointId)) return;
    followProgressiveResponse = true;
    state.selectedView = "endpoint";
    state.selectedId = endpointId;
    state.selectedModuleId = selectedRecord()?.module.id || "";
    renderNavigation();
    showSelectedView();
    renderParameterForm();
    renderDocument();
    clearResponse(elements);
    const record = selectedRecord();
    elements.sendRequestButton?.classList.toggle("is-write", record?.endpoint.risk === "write");
    if (state.backendAvailable) await refreshSessionStatus();
    else updateRuntimeControls();
    await ensureDynamicOptions();
}

async function ensureDynamicOptions() {
    const sources = [...new Set(editableParameters(selectedRecord()).map((item) => item.optionSource).filter(Boolean))];
    if (!activeSessionReady() || !sources.length) return;
    try {
        for (const source of sources) {
            if (state.options.has(source)) continue;
            const payload = await fetchJson(`./api/options/${encodeURIComponent(source)}`);
            state.options.set(source, payload.options || []);
        }
        renderParameterForm();
        renderDocument();
    } catch (error) {
        showToast(error.message || String(error), true);
    }
}

async function detectBackend() {
    try {
        const health = await fetchJson("./api/health");
        state.backendAvailable = health.available === true;
        if (!state.backendAvailable) throw new Error("本地执行器不可用");
        applySessionStatuses(health.sessions);
        showToast("已连接本地执行器");
    } catch (_error) {
        state.backendAvailable = false;
        applySessionStatuses(null);
    }
    updateRuntimeControls();
    await ensureDynamicOptions();
}

async function refreshSessionStatus() {
    try {
        const health = await fetchJson("./api/health");
        state.backendAvailable = health.available === true;
        applySessionStatuses(health.sessions, true);
        updateRuntimeControls();
    } catch (_error) {
        state.backendAvailable = false;
        applySessionStatuses(null);
        updateRuntimeControls();
    }
}

function renderProgressiveExecution(task, endpointId) {
    if (state.selectedId !== endpointId) return;
    const result = task?.result;
    if (result) {
        renderResponse(elements, result);
        scrollProgressiveResponseToBottom();
    }
    const summary = result?.data?.summary || {};
    const completed = Number(summary.success || 0) + Number(summary.failed || 0);
    const target = Number(summary.target || 0);
    if (task?.state === "running") {
        elements.responseMeta.textContent = result
            ? `执行中 · ${completed}/${target}`
            : "扫描全部 OA 中";
    } else if (task?.state === "completed") {
        elements.responseMeta.textContent = `已完成 · ${completed}/${target}`;
    }
}

async function pollProgressiveExecution(initialTask, endpointId) {
    let task = initialTask;
    renderProgressiveExecution(task, endpointId);
    while (task.state === "running") {
        await new Promise((resolve) => window.setTimeout(resolve, 300));
        task = await fetchJson(`./api/execute/${encodeURIComponent(task.taskId)}`);
        renderProgressiveExecution(task, endpointId);
    }
    if (task.state === "failed") throw new Error(task.error || "本地执行任务失败");
    if (!task.result) throw new Error("本地执行任务没有返回结果");
    return task.result;
}

async function sendRequest() {
    const record = selectedRecord();
    const systemId = record?.module.systemId || "";
    if (!record || !activeSessionReady() || !elements.parameterForm?.reportValidity()) return;
    try {
        elements.sendRequestButton.disabled = true;
        elements.responseMeta.textContent = "请求中";
        const progressive = record.endpoint.progressive === true;
        if (progressive) followProgressiveResponse = true;
        const payload = await fetchJson("./api/execute", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                endpointId: record.fullId,
                parameters: collectParameters(),
                progressive,
            })
        });
        if (progressive) {
            state.activeExecution = { endpointId: record.fullId, taskId: payload.taskId };
            updateRuntimeControls();
            const result = await pollProgressiveExecution(payload, record.fullId);
            showToast(`OA 已阅完成：${result.data?.summary?.success || 0} 条`);
        } else {
            renderResponse(elements, payload);
            showToast(`请求完成：HTTP ${payload.status}`);
        }
    } catch (error) {
        const message = error.message || String(error);
        renderResponseError(elements, message);
        if (message.includes("Cookie")) {
            applySessionStatus(systemId, { ready: false, keepAlive: { state: "expired" } });
        }
        showToast(message, true);
    } finally {
        state.activeExecution = null;
        updateRuntimeControls();
    }
}

function bindEvents() {
    elements.endpointList?.addEventListener("click", (event) => {
        const button = event.target.closest("[data-endpoint-id]");
        if (button) void selectEndpoint(button.dataset.endpointId || "");
    });
    elements.search?.addEventListener("input", () => {
        state.search = elements.search.value.trim().toLowerCase();
        renderNavigation();
    });
    elements.exportMarkdownButton?.addEventListener("click", exportMarkdown);
    elements.themeToggle?.addEventListener("click", () => window.WatchdogTheme?.toggleTheme());
    elements.sendRequestButton?.addEventListener("click", sendRequest);
    elements.responseTable?.addEventListener("scroll", () => {
        followProgressiveResponse = isNearBottom(elements.responseTable);
    });
    elements.document?.addEventListener("click", async (event) => {
        const languageButton = event.target.closest("[data-code-language]");
        if (languageButton) {
            state.codeLanguage = languageButton.dataset.codeLanguage || "curl";
            renderDocument();
            return;
        }
        if (event.target.closest("#copyCodeButton")) {
            const text = document.getElementById("codeExample")?.textContent || "";
            const copied = await navigator.clipboard.writeText(text).then(() => true).catch(() => false);
            showToast(copied ? "调用示例已复制" : "复制失败，请手动选择", !copied);
        }
    });
    bindResponseTabs(elements.responseSection);
}

async function initialize() {
    bindEvents();
    try {
        await loadCatalog();
        if (elements.exportMarkdownButton) elements.exportMarkdownButton.disabled = false;
        renderNavigation();
        const firstEndpoint = state.endpointRecords.keys().next().value;
        if (firstEndpoint) await selectEndpoint(firstEndpoint);
        clearResponse(elements);
    } catch (error) {
        elements.document.innerHTML = `<div class="document-loading">${escapeHtml(error.message || String(error))}</div>`;
        showToast(error.message || String(error), true);
        return;
    }
    await detectBackend();
    window.setInterval(refreshKeepAliveCountdowns, 1000);
}

initialize();
