// Thin client for the FastAPI backend. Paths are relative so the app
// works behind the Vite proxy in development and same-origin in production.

const API = "/api/v1/projects";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request(path, options = {}) {
  let response;

  try {
    response = await fetch(path, options);
  } catch {
    throw new ApiError("Cannot reach the server. Is it running?", 0);
  }

  const body = await response.json().catch(() => null);

  if (!response.ok) {
    const detail = body?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg).join("; ")
      : detail || `Request failed (${response.status})`;
    throw new ApiError(message, response.status);
  }

  return body;
}

export const api = {
  health: () => request("/health"),

  listProjects: (limit = 12) => request(`${API}?limit=${limit}`),

  upload(file, name) {
    const form = new FormData();
    form.append("file", file);
    if (name?.trim()) form.append("name", name.trim());
    return request(`${API}/upload`, { method: "POST", body: form });
  },

  analyze: (id) => request(`${API}/${id}/analyze`, { method: "POST" }),

  resume: (id) => request(`${API}/${id}/resume`, { method: "POST" }),

  status: (id) => request(`${API}/${id}/status`),

  history: (id) => request(`${API}/${id}/history`),

  // The result endpoint answers 409 until the execution has finished.
  async result(id) {
    try {
      return await request(`${API}/${id}/result`);
    } catch (error) {
      if (error.status === 409) return null;
      throw error;
    }
  },
};
