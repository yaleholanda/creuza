const API_BASE = '';

async function requestJson(url, options = {}) {
  const res = await fetch(`${API_BASE}${url}`, options);
  if (!res.ok) {
    let errMsg = `Erro HTTP ${res.status}`;
    try {
      const data = await res.json();
      errMsg = data.detail || data.message || errMsg;
    } catch {}
    throw new Error(errMsg);
  }
  return res.json();
}

export const api = {
  bootstrap: (userId = 'common') =>
    requestJson(`/api/bootstrap?user_id=${encodeURIComponent(userId)}`),

  updateConfig: (payload) =>
    requestJson('/api/config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateHomeLayout: (payload) =>
    requestJson('/api/home-layout', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getWeather: (city = 'São Paulo') =>
    requestJson(`/api/weather?city=${encodeURIComponent(city)}`),

  previewVoice: (payload) =>
    requestJson('/api/config/preview-voice', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  createUser: (payload) =>
    requestJson('/api/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteUser: (userId) =>
    requestJson(`/api/users/${encodeURIComponent(userId)}`, { method: 'DELETE' }),

  calibrateUserVoice: (userId, wavBlob, refine = false) => {
    const fd = new FormData();
    fd.append('audio', wavBlob, 'calibration.wav');
    fd.append('refine', refine ? 'true' : 'false');
    return requestJson(`/api/users/${encodeURIComponent(userId)}/calibrate`, {
      method: 'POST',
      body: fd,
    });
  },

  resetUserVoice: (userId) =>
    requestJson(`/api/users/${encodeURIComponent(userId)}/reset-voice`, { method: 'POST' }),

  identifyVoiceOnly: (wavBlob) => {
    const fd = new FormData();
    fd.append('audio', wavBlob, 'probe.wav');
    return requestJson('/api/voice/identify', {
      method: 'POST',
      body: fd,
    });
  },

  converse: ({
    transcript = '',
    wavBlob = null,
    fallbackUserId = 'common',
    lockUser = false,
    generateTts = true,
    requireWakeWord = false,
    fromArmedWake = false,
  }) => {
    const fd = new FormData();
    fd.append('transcript', transcript);
    fd.append('fallback_user_id', fallbackUserId);
    fd.append('lock_user', lockUser ? 'true' : 'false');
    fd.append('generate_tts', generateTts ? 'true' : 'false');
    fd.append('require_wake_word', requireWakeWord ? 'true' : 'false');
    fd.append('from_armed_wake', fromArmedWake ? 'true' : 'false');
    if (wavBlob) {
      fd.append('audio', wavBlob, 'utterance.wav');
    }
    return requestJson('/api/converse', {
      method: 'POST',
      body: fd,
    });
  },

  getWorkspace: (userId) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}`),

  // CRUD Helpers
  createEntity: (userId, collection, payload) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}/${collection}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateEntity: (userId, collection, id, payload) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}/${collection}/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteEntity: (userId, collection, id) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}/${collection}/${id}`, {
      method: 'DELETE',
    }),

  deleteKnownProduct: (userId, productId) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}/known-products/${productId}`, {
      method: 'DELETE',
    }),

  parseNfce: (userId, qrUrl) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}/nfce/parse`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ qr_url: qrUrl }),
    }),

  applyNfce: (userId, payload) =>
    requestJson(`/api/workspace/${encodeURIComponent(userId)}/nfce/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getLogs: ({ limit = 200, category = '', level = '', search = '' } = {}) => {
    const params = new URLSearchParams();
    params.set('limit', String(limit));
    if (category && category !== 'all') params.set('category', category);
    if (level && level !== 'all') params.set('level', level);
    if (search && search.trim()) params.set('search', search.trim());
    return requestJson(`/api/logs?${params.toString()}`);
  },

  clearLogs: () =>
    requestJson('/api/logs', {
      method: 'DELETE',
    }),
};
