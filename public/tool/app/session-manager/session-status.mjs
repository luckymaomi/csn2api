/** Keepalive countdown and status copy for one session entry. */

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
  if (status?.error) return { state: "error", title: "凭据载入失败", detail: status.error };
  if (keepAlive.state === "expired") {
    return { state: "expired", title: "会话已掉线", detail: `最近心跳 ${timeLabel(keepAlive.lastCheckedAt)}` };
  }
  if (keepAlive.state === "error") {
    return {
      state: "error",
      title: "心跳异常",
      detail: `${keepAlive.error || "连接失败"}，下一轮继续检查`,
    };
  }
  if (status?.ready === true) {
    const heartbeatOn = keepAlive.running === true && Number(keepAlive.nextIntervalSeconds || 0) > 0;
    return {
      state: "ready",
      title: heartbeatOn ? "心跳运行中" : "会话已载入",
      detail: `最近心跳 ${timeLabel(keepAlive.lastCheckedAt)} · 每 30-60 秒检查一次`,
    };
  }
  return { state: "idle", title: "会话未载入", detail: "验证后启动心跳检查" };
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

/** Remaining ratio 1→0: green → yellow → red (same idea as 2fa timer). */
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
  if (status?.ready && identity.name && identity.staffNumber) {
    return `账号已载入 ${identity.name}(${identity.staffNumber})`;
  }
  if (status?.ready && identity.name) {
    return `账号已载入 ${identity.name}`;
  }
  if (status?.ready && identity.staffNumber) {
    return `账号已载入 (${identity.staffNumber})`;
  }
  if (status?.ready === true) {
    return "账号已载入";
  }
  return "账号未载入";
}

export function renderStatus(panel, timers, status) {
  const presentation = sessionPresentation(status);
  panel.querySelector("[data-summary-state]").textContent = presentation.title;
  const summaryIdentity = panel.querySelector("[data-summary-identity]");
  if (summaryIdentity) summaryIdentity.textContent = identityText(status);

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
