export function createKeepAliveTimer() {
  let key = "";
  let startedAt = 0;
  return (session, now = Date.now()) => {
    const keepAlive = session?.keepAlive || {};
    const total = Number(keepAlive.nextIntervalSeconds || 0);
    const active = session?.verified === true && keepAlive.running === true && total > 0;
    if (!active) {
      key = "";
      startedAt = 0;
      return { active: false, total: 0, remaining: 0 };
    }
    const nextKey = `${keepAlive.lastCheckedAt || ""}|${total}`;
    if (nextKey !== key) {
      key = nextKey;
      startedAt = now;
    }
    return {
      active: true,
      total,
      remaining: Math.max(0, total - (now - startedAt) / 1000),
    };
  };
}

export function renderKeepAlive(elements, session, timer) {
  const keepAlive = session?.keepAlive || {};
  const countdown = timer(session);
  const ring = elements?.ring;
  const number = elements?.countdown;
  const status = elements?.status;
  const detail = elements?.detail;
  const state = keepAlive.state || (session?.verified ? "healthy" : "idle");
  if (ring) {
    ring.hidden = !countdown.active;
    ring.dataset.state = state;
    const progress = countdown.active
      ? ((countdown.total - countdown.remaining) / countdown.total) * 100
      : 0;
    ring.style.setProperty("--keepalive-progress", String(Math.max(0, Math.min(100, progress))));
    ring.setAttribute(
      "aria-label",
      countdown.active
        ? `下次心跳将在 ${Math.ceil(countdown.remaining)} 秒后发送`
        : "等待账号池注入",
    );
  }
  if (number) number.textContent = countdown.active ? String(Math.ceil(countdown.remaining)) : "--";
  if (status) {
    status.textContent =
      state === "expired"
        ? "会话已失效"
        : state === "error"
          ? "心跳异常"
          : countdown.active || session?.verified
            ? "心跳运行中"
            : "心跳未启动";
  }
  if (!detail) return;
  if (state === "expired") {
    detail.textContent = "心跳检查失败，会话已失效，请重新注入账号";
  } else if (state === "error") {
    detail.textContent = `${keepAlive.error || "心跳检查异常"}，将在下一轮重试`;
  } else if (countdown.active) {
    detail.textContent = `心跳运行中 · 下次检查约 ${Math.ceil(countdown.remaining)} 秒`;
  } else if (session?.verified) {
    detail.textContent = "心跳已挂上账号池，每 120-180 秒一次";
  } else {
    detail.textContent = "在账号池注入后启动心跳";
  }
}
