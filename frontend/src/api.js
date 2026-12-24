// Thin fetch wrapper for SAISH's dashboard API.

const TOKEN_KEY = 'saish.dashboardToken';

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* private mode — token simply won't persist */
  }
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function detailToMessage(detail, fallback) {
  if (!detail) return fallback;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (typeof d === 'string' ? d : d?.msg || JSON.stringify(d)))
      .join(', ');
  }
  return fallback;
}

/**
 * Call the JSON API. `path` is relative to the site root (e.g. "/api/state").
 * Options: method, body (JSON), form (FormData), signal, keepalive.
 */
export async function api(path, options = {}) {
  const { method = 'GET', body, form, signal } = options;
  const headers = {};
  const token = getToken();
  if (token) headers['X-Dashboard-Token'] = token;

  let payload;
  if (form) {
    payload = form;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, signal });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new ApiError("Can't reach SAISH's server. Is it running?", 0);
  }

  let data = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    // A wrong password on /api/auth/login is answered by the sign-in screen
    // itself with the server's message; everything else means the session ended.
    window.dispatchEvent(new CustomEvent('saish:unauthorized'));
    throw new ApiError('Please sign in to continue.', 401);
  }
  if (!res.ok) {
    throw new ApiError(detailToMessage(data?.detail, `Request failed (${res.status})`), res.status);
  }
  return data;
}
