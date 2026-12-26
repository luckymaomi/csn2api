/** 账号池单系统：心跳倒计时、轮换短句、探活摘要。 */

/** @type {WeakMap<HTMLElement, { timer: number, last: string, mode: string, probe: string, cycleKey: string }>} */
const stateRotations = new WeakMap();

const IDLE_NUDGES = [
  "等待注入",
  "账号还不来呀",
  "客官，Cookie 请这边粘",
  "复制一段过来就好",
  "空着怪孤单的",
  "注入一下呗",
  "还在等您粘贴",
  "凭据位虚位以待",
  "先贴 Cookie 再干活",
  "这边还没人入座",
  "粘贴框在下面候着",
  "账号请入座",
];

/** 心跳健康时的轻量短句；轮换间隔拉长，少打扰。 */
const READY_NUDGES = [
  "心跳运行中",
  "下一轮再探",
  "会话还在线",
  "安静守着在",
  "等下一拍呢",
  "线路通着呀",
];

/** 未注入时仍轻量轮换；已注入短句跟着心跳倒计时换拍，不另开定时器。 */
const IDLE_ROTATE_MS = 3200;

export function timeLabel(value) {
  if (!value) return "未验证";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? String(value) : parsed.toLocaleString("zh-CN");
}

export function countdownFor(timers, systemId, status) {
  const keepAlive = status?.keepAlive || {};
  const total = Number(keepAlive.nextIntervalSeconds || 0);
  const stamp = String(keepAlive.lastCheckedAt || "");
  if (status?.ready !== true || keepAlive.running !== true || total <= 0) {
    timers.delete(systemId);
    return null;
  }
  const previous = timers.get(systemId);
  if (!previous || previous.stamp !== stamp || previous.total !== total) {
    timers.set(systemId, { stamp, total, deadline: Date.now() + total * 1000 });
  }
  const timer = timers.get(systemId);
  return { total: timer.total, remaining: Math.max(0, (timer.deadline - Date.now()) / 1000) };
}

export function sessionPresentation(status) {
  const keepAlive = status?.keepAlive || {};
  if (status?.error) return { state: "error", title: "账号注入失败", detail: status.error };
  if (keepAlive.state === "expired") {
    return { state: "expired", title: "心跳已中断", detail: `最近心跳 ${timeLabel(keepAlive.lastCheckedAt)}` };
  }
  if (keepAlive.state === "error") {
    return {
      state: "error",
      title: "心跳异常",
      detail: `${keepAlive.error || "连接失败"}，下一轮继续检查`,
    };
  }
  if (status?.ready === true) {
    return {
      state: "ready",
      title: "心跳运行中",
      detail: `最近心跳 ${timeLabel(keepAlive.lastCheckedAt)}，每 120-180 秒检查一次`,
    };
  }
  return { state: "idle", title: "等待注入", detail: "注入账号后启动心跳" };
}

function hexToRgb(value) {
  return [1, 3, 5].map((index) => Number.parseInt(value.slice(index, index + 2), 16));
}

function interpolateColor(from, to, ratio) {
  const start = hexToRgb(from);
  const end = hexToRgb(to);
  const mix = Math.max(0, Math.min(1, ratio));
  const channels = start.map((value, index) => Math.round(value + (end[index] - value) * mix));
  return `rgb(${channels[0]} ${channels[1]} ${channels[2]})`;
}

/** 剩余比例 1→0：绿→黄→红（同 2fa 倒计时思路）。 */
export function countdownColor(ratio) {
  const percent = Math.max(0, Math.min(100, ratio * 100));
  if (percent > 55) return interpolateColor("#16815f", "#1b8d67", (percent - 55) / 45);
  if (percent > 25) return interpolateColor("#d99a20", "#16815f", (percent - 25) / 30);
  return interpolateColor("#d84a4a", "#d99a20", percent / 25);
}

export function setRingProgress(ring, ratio) {
  const progress = ring.querySelector(".keepalive-ring-progress");
  if (!(progress instanceof SVGCircleElement)) return;
  const radius = Number(progress.getAttribute("r") || 28);
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.max(0, Math.min(1, ratio));
  progress.style.strokeDasharray = String(circumference);
  progress.style.strokeDashoffset = String(circumference * (1 - clamped));
  ring.style.setProperty("--ring-color", countdownColor(clamped));
}

export function identityText(status) {
  const identity = status?.identity || {};
  const name = String(identity.name || identity.displayName || "").trim();
  const staff = String(
    identity.staffNumber || identity.employeeId || identity.empId || "",
  ).trim();
  if (status?.ready && name && staff) {
    return `账号已注入 ${name}(${staff})`;
  }
  if (status?.ready && name) {
    return `账号已注入 ${name}`;
  }
  if (status?.ready && staff) {
    return `账号已注入 ${staff}`;
  }
  if (status?.ready === true) {
    return "账号已注入";
  }
  return "尚未载入凭据";
}

function pickLine(lines, previous) {
  if (!lines.length) return "";
  if (lines.length === 1) return lines[0];
  let next = lines[Math.floor(Math.random() * lines.length)];
  let guard = 0;
  while (next === previous && guard < 8) {
    next = lines[Math.floor(Math.random() * lines.length)];
    guard += 1;
  }
  return next;
}

function probeSummaryOf(status) {
  return String(status?.keepAlive?.lastProbeSummary || "").trim();
}

/** 就绪行：轮换短句，有探活时用中文逗号接「本次获取到」（不加间隔点）。 */
function composeReadyLine(nudge, probeSummary) {
  const probe = String(probeSummary || "").trim().replaceAll("·", " ").replace(/\s+/g, " ").trim();
  if (!probe) return nudge;
  return `${nudge}，本次获取到 ${probe}`;
}

function stopStateRotation(panel) {
  const current = stateRotations.get(panel);
  if (!current) return;
  if (current.timer) window.clearInterval(current.timer);
  stateRotations.delete(panel);
}

function setStateText(stateEl, text, { animate = false } = {}) {
  if (!(stateEl instanceof HTMLElement)) return;
  if (!animate || stateEl.textContent === text) {
    stateEl.textContent = text;
    stateEl.classList.remove("is-swapping");
    return;
  }
  stateEl.classList.add("is-swapping");
  window.setTimeout(() => {
    stateEl.textContent = text;
    stateEl.classList.remove("is-swapping");
  }, 50);
}

function ensureStateRotation(panel, stateEl, mode, probeSummary = "", cycleKey = "") {
  const current = stateRotations.get(panel);
  const probe = String(probeSummary || "").trim();
  const cycle = String(cycleKey || "");

  // 已注入：短句只在心跳换拍（倒计时重置）时换；探活摘要可随本拍更新
  if (mode === "ready") {
    if (current?.mode === "ready" && current.cycleKey === cycle) {
      if (current.probe === probe) return;
      current.probe = probe;
      setStateText(stateEl, composeReadyLine(current.last, probe));
      return;
    }
    stopStateRotation(panel);
    const lines = READY_NUDGES;
    let last = current?.mode === "ready" ? pickLine(lines, current.last) : "心跳运行中";
    if (!lines.includes(last)) last = pickLine(lines, "");
    setStateText(stateEl, composeReadyLine(last, probe), { animate: Boolean(current) });
    stateRotations.set(panel, { timer: 0, last, mode, probe, cycleKey: cycle });
    return;
  }

  if (current?.mode === mode) {
    return;
  }

  stopStateRotation(panel);
  const lines = IDLE_NUDGES;
  const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  let last = pickLine(lines, "");
  stateEl.textContent = last;

  if (reduceMotion) {
    stateRotations.set(panel, { timer: 0, last, mode, probe: "", cycleKey: "" });
    return;
  }

  const timer = window.setInterval(() => {
    last = pickLine(lines, last);
    setStateText(stateEl, last, { animate: true });
    const live = stateRotations.get(panel);
    if (live) live.last = last;
  }, IDLE_ROTATE_MS);
  stateRotations.set(panel, { timer, last, mode, probe: "", cycleKey: "" });
}

export function renderStatus(panel, timers, status) {
  const presentation = sessionPresentation(status);
  const stateEl = panel.querySelector("[data-summary-state]");
  const summaryIdentity = panel.querySelector("[data-summary-identity]");
  const probe = probeSummaryOf(status);

  const pulse = panel.querySelector("[data-keepalive-pulse]");
  if (pulse instanceof HTMLElement) {
    // 三点呼吸只在心跳正常时亮；跟五字短句排一起更好看
    pulse.hidden = presentation.state !== "ready";
  }

  if (presentation.state === "idle") {
    if (stateEl instanceof HTMLElement) {
      stateEl.dataset.tone = "idle";
      ensureStateRotation(panel, stateEl, "idle");
    }
  } else if (presentation.state === "ready") {
    if (stateEl instanceof HTMLElement) {
      stateEl.dataset.tone = "ready";
      const cycleKey = String(status?.keepAlive?.lastCheckedAt || "");
      ensureStateRotation(panel, stateEl, "ready", probe, cycleKey);
    }
  } else {
    stopStateRotation(panel);
    if (stateEl instanceof HTMLElement) {
      stateEl.dataset.tone = "";
      setStateText(stateEl, presentation.title);
    }
  }

  if (summaryIdentity instanceof HTMLElement) {
    if (status?.ready === true) {
      summaryIdentity.hidden = false;
      summaryIdentity.textContent = identityText(status);
      summaryIdentity.dataset.tone = "ready";
    } else {
      summaryIdentity.hidden = true;
      summaryIdentity.textContent = "";
      summaryIdentity.dataset.tone = "idle";
    }
  }

  const ring = panel.querySelector("[data-ring]");
  const countdown = countdownFor(timers, panel.dataset.systemId, status);
  ring.dataset.state = presentation.state;
  if (countdown) {
    ring.hidden = false;
    setRingProgress(ring, countdown.remaining / countdown.total);
    panel.querySelector("[data-countdown]").textContent = String(Math.ceil(countdown.remaining));
  } else if (status?.ready === true) {
    ring.hidden = false;
    setRingProgress(ring, 1);
    panel.querySelector("[data-countdown]").textContent = "OK";
  } else {
    ring.hidden = true;
    setRingProgress(ring, 0);
    panel.querySelector("[data-countdown]").textContent = "--";
  }

  panel.querySelector('[data-action="clear"]').disabled = status?.ready !== true;
  panel.querySelector('[data-action="copy"]').disabled = status?.ready !== true;
}
