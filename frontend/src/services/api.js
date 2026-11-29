const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export function getAuthHeaders() {
  const token = localStorage.getItem('voicestock_token');
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

export async function apiRequest(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  const headers = options.isFormData
    ? { ...(localStorage.getItem('voicestock_token') ? { Authorization: `Bearer ${localStorage.getItem('voicestock_token')}` } : {}) }
    : { ...getAuthHeaders(), ...(options.headers || {}) };

  const res = await fetch(url, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let errMessage = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      errMessage = data.detail || errMessage;
    } catch (e) {}
    throw new Error(errMessage);
  }

  return res.json();
}
