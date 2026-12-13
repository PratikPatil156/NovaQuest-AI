const API_BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

export const apiUrl = (path) => `${API_BASE_URL}${path}`;

export function warmUpBackend() {
  fetch(apiUrl('/api/health'), { method: 'GET', cache: 'no-store' }).catch(() => {});
}

export async function postJson(path, body) {
  const response = await fetch(apiUrl(path), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || 'Request failed. Please try again.');
  }
  return data;
}

export const authApi = {
  sendRegisterOtp: (payload) => postJson('/api/auth/send-register-otp', payload),
  register: (payload) => postJson('/api/auth/register', payload),
  login: (payload) => postJson('/api/auth/login', payload),
  forgotPassword: (email) => postJson('/api/auth/forgot-password', { email }),
  resetPassword: (payload) => postJson('/api/auth/reset-password', payload),
};
