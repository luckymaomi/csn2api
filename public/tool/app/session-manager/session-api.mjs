/** Runtime session HTTP helpers. */

function runtimeMissingMessage(status) {
  return (
    `统一会话接口不可用（HTTP ${status}）。` +
    "当前多半是 start_index.py 静态站；请关掉它，改用：python start_all.py"
  );
}

export async function requestJson(path, options = {}) {
  const response = await fetch(path, { cache: "no-store", ...options });
  let payload;
  try {
    payload = await response.json();
  } catch {
    if (String(path).startsWith("/__runtime__/")) {
      throw new Error(runtimeMissingMessage(response.status));
    }
    throw new Error(`请求返回 HTTP ${response.status}`);
  }
  if (!response.ok) {
    if (response.status === 404 && String(path).startsWith("/__runtime__/")) {
      throw new Error(payload.error || runtimeMissingMessage(response.status));
    }
    throw new Error(payload.error || `请求返回 HTTP ${response.status}`);
  }
  return payload;
}

export async function fetchSessionSnapshot() {
  return requestJson("/__runtime__/sessions");
}

export async function verifySystemCredentials(systemId, credentials) {
  return requestJson("/__runtime__/credentials", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      format: "csn2api-cookie-bundle",
      schemaVersion: 1,
      systems: [{ systemId, credentials }],
    }),
  });
}

export async function clearSystemSession(systemId) {
  return requestJson(`/__runtime__/sessions/${encodeURIComponent(systemId)}`, {
    method: "DELETE",
  });
}

export async function fetchCredentialBundle() {
  const bundle = await requestJson("/__runtime__/credentials");
  if (!Array.isArray(bundle.systems) || !bundle.systems.length) {
    throw new Error("当前没有可导出的有效 Cookie");
  }
  return bundle;
}

export async function importCredentialBundle(bundle) {
  return requestJson("/__runtime__/credentials", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bundle),
  });
}

export async function activatePoolSlot(systemId, slotId) {
  return requestJson(`/__runtime__/pools/${encodeURIComponent(systemId)}/activate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slotId }),
  });
}

export async function setPoolLocked(systemId, locked) {
  return requestJson(`/__runtime__/pools/${encodeURIComponent(systemId)}/lock`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ locked: Boolean(locked) }),
  });
}

export async function removePoolSlot(systemId, slotId) {
  return requestJson(
    `/__runtime__/pools/${encodeURIComponent(systemId)}/slots/${encodeURIComponent(slotId)}`,
    { method: "DELETE" },
  );
}
