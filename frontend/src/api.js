export const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export function getStoredToken() {
  return localStorage.getItem("nammaloop_token");
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem("nammaloop_token", token);
  } else {
    localStorage.removeItem("nammaloop_token");
  }
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore non-json
    }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  register: (data) => request("/api/auth/register", { method: "POST", body: JSON.stringify(data) }),
  login: (data) => request("/api/auth/login", { method: "POST", body: JSON.stringify(data) }),
  me: () => request("/api/auth/me"),

  listGroups: () => request("/api/family"),
  createGroup: (group_name) => request("/api/family", { method: "POST", body: JSON.stringify({ group_name }) }),
  createInvite: (group_id) => request("/api/family/invite", { method: "POST", body: JSON.stringify({ group_id }) }),
  joinGroup: (invitation_code) => request("/api/family/join", { method: "POST", body: JSON.stringify({ invitation_code }) }),
  listMembers: (group_id) => request(`/api/family/${group_id}/members`),

  listMessages: (group_id) => request(`/api/messages/${group_id}`),
  getMessage: (message_id) => request(`/api/messages/detail/${message_id}`),
  uploadMessage: (formData) => request("/api/messages/upload", { method: "POST", body: formData }),
  correctLanguage: (message_id, original_language) =>
    request(`/api/messages/${message_id}/language`, {
      method: "PATCH",
      body: JSON.stringify({ original_language }),
    }),
  updateDeliveryStatus: (message_id, delivery_status) =>
    request(`/api/messages/${message_id}/delivery`, {
      method: "PATCH",
      body: JSON.stringify({ delivery_status }),
    }),
  deleteMessage: (message_id) =>
    request(`/api/messages/${message_id}`, { method: "DELETE" }),
  retryMessage: (message_id, target_language) =>
    request("/api/ai/process-message", {
      method: "POST",
      body: JSON.stringify({ message_id, target_language }),
    }),

  fetchAudioBlobUrl: async (messageId, kind, audioUrl = null) => {
    const token = getStoredToken();
    const targetUrl = audioUrl
      ? audioUrl.startsWith("http")
        ? audioUrl
        : `${API_BASE}${audioUrl}`
      : `${API_BASE}/api/messages/${messageId}/audio/${kind}`;
    const res = await fetch(targetUrl, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new Error("Audio unavailable. It may still be processing or was deleted.");
    }
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },
};
