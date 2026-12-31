import { APP } from "./brand";

// The API uses the same host name as the page, so the sign-in cookie is accepted.
export const apiUrl = import.meta.env.VITE_API_URL ?? `http://${window.location.hostname}:8000`;

let accessToken = "";
let refreshing: Promise<boolean> | null = null;
let onSignedOut = () => {};

export function whenSignedOut(callback: () => void) {
  onSignedOut = callback;
}

// fetch only throws when no usable reply arrived, e.g. the backend is not running.
async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(`${apiUrl}/api/v1${path}`, { credentials: "include", ...init });
  } catch {
    throw new Error(apiUrl ? `Cannot reach the backend at ${apiUrl}. Check that the backend window is open and shows "Application startup complete".`
      : "Cannot reach the server. Check your internet connection and try again.");
  }
}

async function readError(response: Response): Promise<string> {
  const detail = (await response.json().catch(() => null))?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      const field = String(item.loc?.at(-1) ?? "").replace(/_/g, " ");
      const message = String(item.msg).replace(/^Value error, /, "");
      return field && field !== "body" ? `${field}: ${message}` : message;
    }).join(". ");
  }
  return `The server returned error ${response.status}.`;
}

const CUSTOMER_KEY = "salonsphere.customer";
let customerToken = "";
let customerRefresh: Promise<boolean> | null = null;

function rememberCustomer(token: string) {
  customerToken = token;
  // Only a hint that a sign-in cookie probably exists. The cookie itself cannot be read here.
  try { if (token) localStorage.setItem(CUSTOMER_KEY, "1"); else localStorage.removeItem(CUSTOMER_KEY); } catch { /* only a convenience */ }
}

async function visit(path: string, method: string, body?: unknown): Promise<Response> {
  try {
    return await fetch(`${apiUrl}/api/v1${path}`, {
      method, credentials: "include", body: body ? JSON.stringify(body) : undefined,
      headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(customerToken ? { Authorization: `Bearer ${customerToken}` } : {}) },
    });
  } catch {
    throw new Error(APP + " is not available right now. Please try again later or call the salon.");
  }
}

/** Continue an earlier customer sign-in. Resolves to false when there is none. */
export function resumeCustomer(): Promise<boolean> {
  try { if (!localStorage.getItem(CUSTOMER_KEY)) return Promise.resolve(false); } catch { /* try the cookie */ }
  customerRefresh ??= (async () => {
    customerToken = "";
    const response = await visit("/account/refresh", "POST");
    rememberCustomer(response.ok ? (await response.json()).access_token : "");
    return response.ok;
  })().finally(() => { customerRefresh = null; });
  return customerRefresh;
}

/** For the pages customers open. Sends the customer's login when there is one. */
export async function customerApi<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response = await visit(path, method, body);
  if (response.status === 401 && customerToken && (await resumeCustomer())) response = await visit(path, method, body);
  if (!response.ok) throw new Error(await readError(response));
  return response.status === 204 ? (undefined as T) : response.json();
}
export const publicApi = <T,>(path: string, method = "GET", body?: unknown) => customerApi<T>(`/public${path}`, method, body);

export function customerSignedIn(token: string) { rememberCustomer(token); }
export async function customerSignOut() {
  await visit("/account/logout", "POST");
  rememberCustomer("");
}
export const photoUrl = (id: string) => `${apiUrl}/api/v1/public/photos/${id}`;

export async function login(tenantSlug: string, email: string, password: string) {
  const response = await send("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tenant_slug: tenantSlug, email, password }),
  });
  if (!response.ok) throw new Error(await readError(response));
  accessToken = (await response.json()).access_token;
}

export async function adminLogin(email: string, password: string) {
  const response = await send("/auth/admin-login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
  if (!response.ok) throw new Error(await readError(response));
  accessToken = (await response.json()).access_token;
}

/** Get a new access token from the sign-in cookie. Simultaneous callers share one request. */
export function refresh(): Promise<boolean> {
  refreshing ??= (async () => {
    const response = await send("/auth/refresh", { method: "POST" });
    if (!response.ok) return false;
    accessToken = (await response.json()).access_token;
    return true;
  })().finally(() => { refreshing = null; });
  return refreshing;
}

export async function logout() {
  await send("/auth/logout", { method: "POST" });
  accessToken = "";
}

async function authorized(path: string, method: string, body?: unknown): Promise<Response> {
  const request = () => send(path, {
    method,
    headers: { Authorization: `Bearer ${accessToken}`, ...(body && !(body instanceof FormData) ? { "Content-Type": "application/json" } : {}) },
    body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  });
  let response = await request();
  if (response.status === 401) {
    if (await refresh()) response = await request();
    if (response.status === 401) onSignedOut();
  }
  if (!response.ok) throw new Error(await readError(response));
  return response;
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await authorized(path, method, body);
  return response.status === 204 ? (undefined as T) : response.json();
}

/** A protected file as an address this page can show. Release it with URL.revokeObjectURL. */
export const blobUrl = async (path: string) => URL.createObjectURL(await (await authorized(path, "GET")).blob());

export async function download(path: string, fileName: string) {
  const url = URL.createObjectURL(await (await authorized(path, "GET")).blob());
  const link = Object.assign(document.createElement("a"), { href: url, download: fileName });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Identifies one sale or payment, so sending it twice cannot charge twice. */
export function newKey(): string {
  // randomUUID only exists on localhost and HTTPS pages.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}
