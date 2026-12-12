// Dev: Vite on :5173 talks to the API on :8000. Production builds default to
// same-origin (the backend serves dist/), keeping session cookies first-party.
const BASE = (import.meta.env.VITE_API_URL ?? (import.meta.env.PROD ? '' : 'http://127.0.0.1:8000')).replace(/\/$/, '');

export { BASE };

function extractMessage(body, status) {
  const detail = body?.detail;
  if (typeof detail === 'string') return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail?.errors)) {
    return detail.errors.map((e) => e.message || e).join('; ');
  }
  if (Array.isArray(detail)) {
    return detail.map((e) => e.msg || JSON.stringify(e)).join('; ');
  }
  if (detail) return JSON.stringify(detail);
  return `Request failed (${status})`;
}

async function parse(response) {
  const text = await response.text();
  let body = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { detail: text };
  }
  if (!response.ok) {
    const error = new Error(extractMessage(body, response.status));
    error.status = response.status;
    error.detail = body?.detail;
    throw error;
  }
  return body;
}

export async function request(path, { method = 'GET', body, headers = {} } = {}) {
  const init = { method, headers: { ...headers } };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const response = await fetch(BASE + path, { credentials: 'include', ...init });
  const result = await parse(response);
  if (method !== 'GET') window.dispatchEvent(new Event('carbonlens:changed'));
  return result;
}

export function downloadUrl(path) {
  return BASE + path;
}

export const api = {
  me: () => request('/api/auth/me'),
  register: (payload) => request('/api/auth/register', { method: 'POST', body: payload }),
  login: (payload) => request('/api/auth/login', { method: 'POST', body: payload }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  claimBusiness: (payload) => request('/api/auth/claim-business', { method: 'POST', body: payload }),
  workflow: id => request(`/api/businesses/${id}/workflow`),
  energy: id => request(`/api/businesses/${id}/energy`),
  analyze: id => request(`/api/businesses/${id}/analyze`,{method:'POST'}),
  savedRecommendations: id => request(`/api/businesses/${id}/recommendations`),
  selectRecommendation: (id,rid) => request(`/api/businesses/${id}/recommendations/${rid}/select`,{method:'POST'}),
  investmentOptions: id => request(`/api/businesses/${id}/investment-options`),
  implementations: id => request(`/api/businesses/${id}/implementations`),
  investmentTracking: id => request(`/api/businesses/${id}/investment-tracking`),
  impact: (id, params) => request(`/api/businesses/${id}/impact?${new URLSearchParams(params)}`),
  saveImplementation: (id,body) => request(`/api/businesses/${id}/implementations`,{method:'POST',body}),
  passportPrefill: (id,params) => request(`/api/businesses/${id}/passport-prefill?${new URLSearchParams(params)}`),
  example: () => request('/api/examples/initialize',{method:'POST'}),
  resetExample: id => request(`/api/examples/${id}/reset`,{method:'POST'}),
  modelLocal: () => request('/api/local-model-status'),
  inferSteel: index => request(`/api/analytics/steel-inference?index=${index}`),
  health: () => request('/api/health'),
  overview: () => request('/api/overview'),
  businesses: () => request('/api/businesses'),
  createBusiness: (payload) => request('/api/businesses', { method: 'POST', body: payload }),
  business: (id) => request(`/api/businesses/${id}`),
  evidence: (id) => request(`/api/businesses/${id}/evidence`),
  equipment: (id) => request(`/api/businesses/${id}/equipment`),
  addEquipment: (id, payload) =>
    request(`/api/businesses/${id}/equipment`, { method: 'POST', body: payload }),

  factors: (params = '') => request(`/api/factors${params}`),
  factorsByActivity: (activityType, period) =>
    request(
      `/api/factors/by-activity?activity_type=${encodeURIComponent(activityType)}${
        period ? `&period=${encodeURIComponent(period)}` : ''
      }`,
    ),

  documents: (businessId) =>
    request(`/api/documents${businessId ? `?business_id=${businessId}` : ''}`),
  uploadDocument: (businessId, file) => {
    const form = new FormData();
    form.append('business_id', businessId);
    form.append('file', file);
    return request('/api/documents/upload', { method: 'POST', body: form });
  },
  extractDocument: (documentId, provider = 'local') =>
    request('/api/documents/extract', { method: 'POST', body: { document_id: documentId, provider } }),
  confirmDocument: (payload) =>
    request('/api/documents/confirm', { method: 'POST', body: payload }),
  activities: (businessId) =>
    request(`/api/activities${businessId ? `?business_id=${businessId}` : ''}`),
  correctActivity: (id, quantity) => request(`/api/activities/${id}`, {method:'PUT',body:{quantity}}),
  manualActivity: (payload) =>
    request('/api/activities/manual', { method: 'POST', body: payload }),

  validateActivity: (payload) =>
    request('/api/validation/activity', { method: 'POST', body: payload }),
  convertUnit: (payload) => request('/api/units/convert', { method: 'POST', body: payload }),

  calculate: (payload) => request('/api/emissions/calculate', { method: 'POST', body: payload }),
  summary: (businessId) => request(`/api/emissions/summary?business_id=${businessId}`),

  production: (businessId) => request(`/api/production/${businessId}`),
  saveProduction: (payload) => request('/api/production', { method: 'POST', body: payload }),

  energyIntensity: (id, granularity = 'monthly') =>
    request(`/api/businesses/${id}/energy-intensity?granularity=${granularity}`),
  dataReadiness: (id) => request(`/api/businesses/${id}/data-readiness`),
  modelStatus: () => request('/api/analytics/model-status'),
  forecast: (limit = 192) => request(`/api/analytics/forecast?limit=${limit}`),
  anomalies: (limit = 192) => request(`/api/analytics/anomalies?limit=${limit}`),
  benchmark: (params) => request(`/api/analytics/benchmark?${new URLSearchParams(params)}`),
  textileReference: () => request('/api/analytics/textile-reference'),
  datasets: () => request('/api/analytics/datasets'),
  trainBaseline: (businessId) =>
    request(`/api/analytics/baseline?business_id=${businessId}`, { method: 'POST' }),

  actions: () => request('/api/actions'),
  recommendations: (payload) =>
    request('/api/recommendations', { method: 'POST', body: payload }),
  optimize: (payload) => request('/api/optimizer', { method: 'POST', body: payload }),
  investmentPlans: (businessId) =>
    request(`/api/investment-plans${businessId ? `?business_id=${businessId}` : ''}`),

  referenceCases: () => request('/api/passport/reference-cases'),
  generatePassport: (payload) =>
    request('/api/passport/generate', { method: 'POST', body: payload }),
  passport: (id) => request(`/api/passport/${id}`),

  financeContext: id => request(`/api/businesses/${id}/finance-context`),
  financeSchemes: () => request('/api/finance/schemes'),
  financeCheck: (payload) => request('/api/finance/check', { method: 'POST', body: payload }),
};
