const API_BASE = "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem("lg_access_token");
}

export function setStoredTokens(access: string, refresh?: string) {
  localStorage.setItem("lg_access_token", access);
  if (refresh) localStorage.setItem("lg_refresh_token", refresh);
}

export function clearStoredTokens() {
  localStorage.removeItem("lg_access_token");
  localStorage.removeItem("lg_refresh_token");
}

export async function apiRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (resp.status === 204) {
    return undefined as T;
  }

  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const detail = data?.detail;
    if (typeof detail === "object" && detail !== null) {
      throw new ApiError(resp.status, detail.code || "REQUEST_FAILED", detail.message || "请求失败");
    }
    throw new ApiError(resp.status, "REQUEST_FAILED", typeof detail === "string" ? detail : `HTTP ${resp.status}`);
  }
  return data as T;
}
