/* Core helpers: API access, preferences, dialogs, toasts, navigation chrome. */

const API_HOST = window.location.hostname || '127.0.0.1';
const API_BASE = `http://${API_HOST}:__API_PORT__`;
const FETCH_TIMEOUT_MS = 10000;
const REFRESH_INTERVALS = ['30', '60', 'never'];
const THEMES = ['dark', 'light'];
const CONTRASTS = ['normal', 'high'];
const MOTIONS = ['system', 'full', 'reduced'];
const DENSITIES = ['comfortable', 'compact'];

let apiBearerToken = '';
let apiTotpCode = '';
let apiAuthenticationRequired = false;
let apiTotpRequired = false;

const state = {
  status: null,
  agents: [],
  projects: [],
  workflows: [],
  executions: [],
  integrations: [],
  connectors: [],
  tenants: [],
  recentAudits: [],
  overviewLayer: 'overview',
  overviewAudits: [],
  overviewPermissions: [],
  approvalAudits: [],
  overviewContext: null,
  metrics: null,
  models: [],
  providers: [],
  platforms: [],
  paletteItems: [],
  paletteIndex: 0,
  paletteQuery: '',
  lastFocusedBeforePalette: null,
};

/* ---------- Escaping & formatting ---------- */

const HTML_ESCAPES = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => HTML_ESCAPES[ch]);
}

function formatTime(value) {
  if (!value) return '&#8212;';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return esc(String(value));
  return esc(date.toLocaleString());
}

function formatNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '&#8212;';
  return esc(number.toLocaleString());
}

function formatUsd(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '&#8212;';
  return `$${esc(number.toFixed(4))}`;
}

function statusBadge(value) {
  const label = String(value ?? 'unknown');
  const normalized = label.toLowerCase();
  let cls = 'badge-neutral';
  if (['active', 'enabled', 'healthy', 'ok', 'success', 'detected', 'completed', 'verified', 'recorded', 'registered'].includes(normalized)) {
    cls = 'badge-ok';
  } else if (['queued', 'created', 'paused', 'pending', 'stale', 'degraded', 'warning', 'unknown', 'draft'].includes(normalized)) {
    cls = 'badge-pending';
  } else if (['failed', 'error', 'cancelled', 'disabled', 'not_installed', 'unhealthy', 'unreachable'].includes(normalized)) {
    cls = 'badge-danger';
  } else if (['running', 'in_progress', 'info'].includes(normalized)) {
    cls = 'badge-info';
  }
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

function chipList(items, emptyText = 'None declared') {
  if (!Array.isArray(items) || items.length === 0) {
    return `<span class="muted">${esc(emptyText)}</span>`;
  }
  const chips = items.map((item) => {
    const text = typeof item === 'string' ? item : JSON.stringify(item);
    return `<span class="chip">${esc(text)}</span>`;
  }).join('');
  return `<div class="chip-list">${chips}</div>`;
}

/* ---------- Skeletons, empty and error states ---------- */

function skeletonMarkup(rows = 3) {
  const widths = ['w-85', 'w-70', 'w-55', 'w-70'];
  let lines = '';
  for (let i = 0; i < rows; i += 1) {
    lines += `<div class="skeleton-line ${widths[i % widths.length]}"></div>`;
  }
  return `<div class="skeleton-stack" aria-hidden="true">${lines}</div>`;
}

function renderLoading(id, rows = 3) {
  const target = document.getElementById(id);
  if (!target) return;
  target.setAttribute('aria-busy', 'true');
  target.innerHTML = skeletonMarkup(rows);
}

function renderEmpty(id, title, detail = '') {
  const target = document.getElementById(id);
  if (!target) return;
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = `<div class="empty-state"><strong>${esc(title)}</strong>${detail ? `<span>${esc(detail)}</span>` : ''}</div>`;
}

function renderError(id, error, hint = '') {
  const target = document.getElementById(id);
  if (!target) return;
  target.setAttribute('aria-busy', 'false');
  const message = typeof error === 'string' ? error : (error && error.message) || 'Request failed.';
  target.innerHTML = `
    <div class="error-state" role="alert">
      <strong>Unable to load this data</strong>
      <span>${esc(message)}</span>
      ${hint ? `<span class="muted">${esc(hint)}</span>` : ''}
    </div>
  `;
}

function setText(id, text) {
  const target = document.getElementById(id);
  if (target) target.textContent = text;
}

/* ---------- API access ---------- */

function apiRequestHeaders(extra = {}) {
  const headers = apiBearerToken
    ? { ...extra, Authorization: `Bearer ${apiBearerToken}` }
    : { ...extra };
  if (apiTotpCode) {
    headers['X-TOTP'] = apiTotpCode;
  }
  return headers;
}

function setApiAuthStatus(message) {
  const status = document.getElementById('api-auth-status');
  if (status) status.textContent = message;
}

async function readJsonSafe(response) {
  const text = await response.text();
  if (!text) return {};
  try {
    return JSON.parse(text);
  } catch {
    return { error: text.slice(0, 240) };
  }
}

function formatApiError(payload, status) {
  if (payload && payload.error) {
    if (typeof payload.error === 'string') return payload.error;
    if (typeof payload.error === 'object' && payload.error.message) return String(payload.error.message);
  }
  if (payload && payload.detail) return String(payload.detail);
  if (payload && payload.message) return String(payload.message);
  return `Request failed (HTTP ${status}).`;
}

function handleAuthFailure(response, payload) {
  if (response.status !== 401) return;
  const message = formatApiError(payload, response.status).toLowerCase();
  if (message.includes('totp') || message.includes('2fa')) {
    apiTotpRequired = true;
    setApiAuthStatus('This API requires a TOTP code. Enter it in Settings > API access.');
  } else {
    apiAuthenticationRequired = true;
    setApiAuthStatus(
      apiBearerToken
        ? 'The API rejected this bearer token. Check it and reconnect in Settings > API access.'
        : 'This API requires a bearer token. Enter it in Settings > API access.',
    );
  }
  updateStatusUi();
}

function clearAuthFailure() {
  const wasRequired = apiAuthenticationRequired || apiTotpRequired;
  apiAuthenticationRequired = false;
  apiTotpRequired = false;
  if (apiBearerToken) {
    setApiAuthStatus('API request succeeded. The token remains only in this page memory.');
  }
  if (wasRequired) updateStatusUi();
}

function networkErrorMessage(error) {
  if (error && error.name === 'AbortError') {
    return 'The local API request timed out. Check that the API process is running.';
  }
  return 'Unable to reach the local API. Start it with modelbridge serve.';
}

async function fetchJSON(path) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: apiRequestHeaders(),
      cache: 'no-store',
      signal: controller.signal,
    });
  } catch (error) {
    window.clearTimeout(timeoutId);
    throw new Error(networkErrorMessage(error));
  }
  window.clearTimeout(timeoutId);
  const payload = await readJsonSafe(response);
  if (!response.ok) {
    handleAuthFailure(response, payload);
    const error = new Error(formatApiError(payload, response.status));
    error.status = response.status;
    throw error;
  }
  clearAuthFailure();
  return payload;
}

async function postJSON(path, body) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: 'POST',
      headers: apiRequestHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(body ?? {}),
      cache: 'no-store',
      signal: controller.signal,
    });
  } catch (error) {
    window.clearTimeout(timeoutId);
    throw new Error(networkErrorMessage(error));
  }
  window.clearTimeout(timeoutId);
  const payload = await readJsonSafe(response);
  if (!response.ok) {
    handleAuthFailure(response, payload);
    const error = new Error(formatApiError(payload, response.status));
    error.status = response.status;
    throw error;
  }
  clearAuthFailure();
  return payload;
}

/* ---------- Toasts ---------- */

function showToast(message, tone = 'info') {
  const region = document.getElementById('toast-region');
  if (!region) return;
  while (region.children.length >= 4) {
    region.removeChild(region.firstElementChild);
  }
  const toast = document.createElement('div');
  toast.className = `toast ${tone}`;
  toast.setAttribute('role', tone === 'error' ? 'alert' : 'status');
  const text = document.createElement('span');
  text.textContent = message;
  toast.appendChild(text);
  region.appendChild(toast);
  window.setTimeout(() => {
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  }, 4200);
}

/* ---------- Preferences (non-secret UI state only) ---------- */

function readPreference(key, allowed, fallback) {
  try {
    const value = localStorage.getItem(`modelbridge-${key}`);
    return allowed.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

function applyPreferences() {
  const theme = readPreference('theme', THEMES, 'dark');
  const density = readPreference('density', DENSITIES, 'comfortable');
  const contrast = readPreference('contrast', CONTRASTS, 'normal');
  const motion = readPreference('motion', MOTIONS, 'system');
  document.body.dataset.theme = theme;
  document.body.dataset.density = density;
  document.body.dataset.contrast = contrast;
  document.body.dataset.motion = motion;
  const themeField = document.getElementById('theme-setting');
  const densityField = document.getElementById('density-setting');
  const contrastField = document.getElementById('contrast-setting');
  const motionField = document.getElementById('motion-setting');
  const refreshField = document.getElementById('refresh-setting');
  if (themeField) themeField.value = theme;
  if (densityField) densityField.value = density;
  if (contrastField) contrastField.value = contrast;
  if (motionField) motionField.value = motion;
  if (refreshField) refreshField.value = readPreference('refresh', REFRESH_INTERVALS, '30');
  const themeToggle = document.getElementById('theme-toggle');
  if (themeToggle) {
    const nextLabel = theme === 'dark' ? 'light' : 'dark';
    themeToggle.setAttribute('aria-label', `Switch to ${nextLabel} theme`);
    themeToggle.title = `Switch to ${nextLabel} theme`;
  }
}

function savePreference(name, value) {
  localStorage.setItem(`modelbridge-${name}`, value);
  applyPreferences();
}

function themeLabel(theme) {
  return theme === 'light' ? 'Paper - Light' : 'Command - Dark';
}

function toggleTheme() {
  const current = readPreference('theme', THEMES, 'dark');
  const next = current === 'dark' ? 'light' : 'dark';
  savePreference('theme', next);
  showToast(`Theme set to ${themeLabel(next)}.`, 'success');
}

function configureSettings() {
  applyPreferences();
  const themeField = document.getElementById('theme-setting');
  const densityField = document.getElementById('density-setting');
  const contrastField = document.getElementById('contrast-setting');
  const motionField = document.getElementById('motion-setting');
  const refreshField = document.getElementById('refresh-setting');
  if (themeField) {
    themeField.addEventListener('change', () => {
      if (!THEMES.includes(themeField.value)) return;
      savePreference('theme', themeField.value);
      showToast(`Theme set to ${themeLabel(themeField.value)}.`, 'success');
    });
  }
  if (contrastField) {
    contrastField.addEventListener('change', () => {
      if (!CONTRASTS.includes(contrastField.value)) return;
      savePreference('contrast', contrastField.value);
      showToast(`Contrast set to ${contrastField.value === 'high' ? 'High' : 'Standard'}.`, 'success');
    });
  }
  if (motionField) {
    motionField.addEventListener('change', () => {
      if (!MOTIONS.includes(motionField.value)) return;
      savePreference('motion', motionField.value);
      const labels = { system: 'Follow system', full: 'Full motion', reduced: 'Reduced motion' };
      showToast(`Motion set to ${labels[motionField.value]}.`, 'success');
    });
  }
  if (densityField) {
    densityField.addEventListener('change', () => {
      if (!DENSITIES.includes(densityField.value)) return;
      savePreference('density', densityField.value);
      showToast(`Density set to ${densityField.value}.`, 'success');
    });
  }
  if (refreshField) {
    refreshField.addEventListener('change', () => {
      const value = REFRESH_INTERVALS.includes(refreshField.value) ? refreshField.value : '30';
      savePreference('refresh', value);
      configureRefreshTimer();
      showToast(value === 'never' ? 'Auto-refresh paused.' : `Auto-refresh set to every ${value} seconds.`, 'success');
    });
  }
}

let refreshTimer = null;
function configureRefreshTimer() {
  if (refreshTimer) window.clearInterval(refreshTimer);
  const value = readPreference('refresh', REFRESH_INTERVALS, '30');
  if (value !== 'never') {
    refreshTimer = window.setInterval(() => {
      if (!document.hidden) refreshAll(false);
    }, Number(value) * 1000);
  }
}

function connectApi(event) {
  event.preventDefault();
  const field = document.getElementById('api-token-input');
  const totpField = document.getElementById('api-totp-input');
  if (!field) return;
  const token = field.value.trim();
  const totpCode = totpField ? totpField.value.trim() : '';
  field.value = '';
  if (totpField) totpField.value = '';
  if (!token) {
    setApiAuthStatus('Enter a bearer token, or use Clear token to return to unauthenticated loopback access.');
    field.focus();
    return;
  }
  apiBearerToken = token;
  apiTotpCode = totpCode;
  apiAuthenticationRequired = false;
  apiTotpRequired = false;
  setApiAuthStatus('Checking API access. The token remains only in this page memory.');
  refreshAll(false);
}

function clearApiToken() {
  apiBearerToken = '';
  apiTotpCode = '';
  apiAuthenticationRequired = false;
  apiTotpRequired = false;
  const field = document.getElementById('api-token-input');
  const totpField = document.getElementById('api-totp-input');
  if (field) field.value = '';
  if (totpField) totpField.value = '';
  setApiAuthStatus('Token cleared from this page memory.');
  refreshAll(false);
}

/* ---------- Popovers & mobile sidebar ---------- */

function closePopovers() {
  const notifications = document.getElementById('notification-center');
  const notifyBtn = document.getElementById('notifications-btn');
  if (notifications) notifications.hidden = true;
  if (notifyBtn) notifyBtn.setAttribute('aria-expanded', 'false');
  const menu = document.getElementById('user-menu');
  const menuBtn = document.getElementById('user-menu-btn');
  if (menu) menu.hidden = true;
  if (menuBtn) menuBtn.setAttribute('aria-expanded', 'false');
}

function toggleNotifications(event) {
  if (event) event.stopPropagation();
  const panel = document.getElementById('notification-center');
  const btn = document.getElementById('notifications-btn');
  if (!panel) return;
  const willOpen = panel.hidden;
  closePopovers();
  panel.hidden = !willOpen;
  if (btn) btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
}

function toggleUserMenu(event) {
  if (event) event.stopPropagation();
  const menu = document.getElementById('user-menu');
  const btn = document.getElementById('user-menu-btn');
  if (!menu) return;
  const willOpen = menu.hidden;
  closePopovers();
  menu.hidden = !willOpen;
  if (btn) btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
}

function toggleMobileSidebar() {
  const sidebar = document.getElementById('sidebar');
  const overlay = document.getElementById('sidebar-overlay');
  const btn = document.getElementById('mobile-menu-btn');
  if (!sidebar) return;
  const willOpen = !sidebar.classList.contains('open');
  sidebar.classList.toggle('open', willOpen);
  if (overlay) overlay.hidden = !willOpen;
  if (btn) btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
}

function closeMobileSidebar() {
  const sidebar = document.getElementById('sidebar');
  const overlay = document.getElementById('sidebar-overlay');
  const btn = document.getElementById('mobile-menu-btn');
  if (sidebar) sidebar.classList.remove('open');
  if (overlay) overlay.hidden = true;
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

/* ---------- Command palette ---------- */

const COMMANDS = [
  ['Overview', 'overview', 'Command Center for system health and connected AI infrastructure'],
  ['Workspaces', 'workspaces', 'Workspaces, tenants, and projects'],
  ['AI Workforce', 'workforce', 'Registered agents and capabilities'],
  ['Model Routing', 'models', 'Model registry, providers, and platforms'],
  ['Integrations', 'integrations', 'Registered integrations and connectors'],
  ['Permissions & Policies', 'permissions', 'Allow, ask, deny, and approval history'],
  ['Execution Center', 'executions', 'Workflows and execution state machine'],
  ['Observability', 'observability', 'Usage metrics, cost estimates, and diagnostics'],
  ['Credentials', 'credentials', 'Credential metadata and local store guidance'],
  ['Approvals', 'approvals', 'Preview and approve configuration switches'],
  ['Billing & Usage', 'billing', 'Informational plans and local usage estimates'],
  ['Settings', 'settings', 'Appearance, contrast, motion, refresh, and API access'],
  ['System Health', 'system-health', 'Live status and runtime diagnostics'],
  ['Audit Logs', 'audit-logs', 'Content-free audit summary and records'],
  ['Capabilities', 'capabilities', 'Agent capability inventory'],
  ['Local API', 'api', 'Local API endpoint status and authentication'],
  ['Notifications', 'notifications', 'System notifications and alerts'],
  ['Security', 'security', 'Verified local security posture'],
  ['Context Packages', 'context-packages', 'Stored context packages'],
  ['Transfers', 'transfers', 'Context transfer records'],
  ['Archives', 'archives', 'Immutable context archives'],
  ['Transformation History', 'transformations', 'Context transformation records'],
  ['Agents', 'agents', 'Legacy alias for AI Workforce'],
  ['Workflows', 'workflows', 'Legacy alias for Execution Center'],
  ['Connections', 'connections', 'Legacy alias for Approvals'],
  ['Activity', 'activity', 'Legacy alias for Observability'],
  ['Analytics', 'analytics', 'Legacy alias for Observability'],
  ['Providers', 'providers', 'Provider descriptors inside Model Routing'],
  ['Platforms', 'platforms', 'Platform detection inside Model Routing'],
];

const ROUTE_META = {
  overview: ['Command Center', 'Infrastructure status, agent activity, and routing across your stack.'],
  workspaces: ['Workspaces', 'Workspaces, durable tenants, and projects.'],
  workforce: ['AI Workforce', 'Registered agents, frameworks, and declared capabilities.'],
  agents: ['Agents', 'Registered AI agents and their capabilities.'],
  models: ['Model Routing', 'Model registry, provider adapters, and platform detection.'],
  providers: ['Providers', 'Provider adapter descriptors and credential requirements.'],
  platforms: ['Platforms', 'Supported AI development environments and detection state.'],
  integrations: ['Integrations', 'Registered integrations, connectors, and health reports.'],
  permissions: ['Permissions & Policies', 'Allow, ask, and deny boundaries with approval history.'],
  executions: ['Execution Center', 'Workflows and durable execution transitions.'],
  workflows: ['Workflows', 'Workflow definitions used by the execution service.'],
  observability: ['Observability', 'Usage metrics, cost estimates, diagnostics, and audit summary.'],
  analytics: ['Analytics', 'Process-local usage metrics and planning cost estimates.'],
  activity: ['Activity', 'Operational metadata without prompts or completions.'],
  credentials: ['Credentials', 'Credential metadata and secure store instructions.'],
  approvals: ['Approvals', 'Preview and approve configuration switches.'],
  connections: ['Connections', 'Preview a safe configuration change before anything is written.'],
  billing: ['Billing & Usage', 'Informational plan baseline and process-local usage estimates.'],
  settings: ['Settings', 'Appearance, contrast, motion, refresh behavior, and API access.'],
  security: ['Security', 'Verified local posture from the API and diagnostics.'],
  capabilities: ['Capabilities', 'Agent capability discovery.'],
  'system-health': ['System Health', 'Live runtime status and content-free diagnostics.'],
  'audit-logs': ['Audit Logs', 'Content-free audit summary and records.'],
  api: ['Local API', 'The existing loopback API contract and authentication.'],
  notifications: ['Notifications', 'System notifications returned by the local API.'],
  'context-packages': ['Context', 'Context packages, transfers, archives, and transformations.'],
  transfers: ['Transfers', 'Context transfer records.'],
  archives: ['Archives', 'Immutable context archives.'],
  transformations: ['Transformation History', 'Context transformation records.'],
  context: ['Context', 'Context packages, transfers, archives, and transformations.'],
};

const LEGACY_ROUTE_VIEWS = {
  agents: 'workforce',
  workflows: 'executions',
  connections: 'approvals',
  activity: 'observability',
  analytics: 'observability',
  context: 'context-packages',
};

/* Maps every route to the primary sidebar section that owns it. */
const ROUTE_SECTIONS = {
  overview: 'overview',
  workspaces: 'overview',
  observability: 'overview',
  activity: 'overview',
  analytics: 'overview',
  workforce: 'workforce',
  agents: 'workforce',
  capabilities: 'workforce',
  models: 'models',
  providers: 'models',
  platforms: 'models',
  integrations: 'integrations',
  executions: 'integrations',
  workflows: 'integrations',
  permissions: 'permissions',
  approvals: 'permissions',
  connections: 'permissions',
  credentials: 'permissions',
  security: 'permissions',
  'context-packages': 'context-packages',
  context: 'context-packages',
  transfers: 'context-packages',
  archives: 'context-packages',
  transformations: 'context-packages',
  'audit-logs': 'audit-logs',
  settings: 'settings',
  billing: 'settings',
  notifications: 'settings',
  api: 'settings',
  'system-health': 'settings',
};

function renderCommandPalette(query = '') {
  const normalized = query.trim().toLowerCase();
  if (state.paletteQuery !== normalized) {
    state.paletteQuery = normalized;
    state.paletteIndex = 0;
  }
  const matches = COMMANDS.filter(([name, route, description]) => `${name} ${route} ${description}`.toLowerCase().includes(normalized));
  state.paletteItems = matches;
  if (state.paletteIndex >= matches.length) state.paletteIndex = 0;
  const target = document.getElementById('command-list');
  if (!target) return;
  if (!matches.length) {
    target.innerHTML = '<div class="empty-state palette-empty"><strong>No matching pages</strong><span>Try a section name such as models, approvals, or audit.</span></div>';
    return;
  }
  target.innerHTML = matches.map(([name, route, description], index) => `
    <button type="button" class="palette-item${index === state.paletteIndex ? ' selected' : ''}" role="option" aria-selected="${index === state.paletteIndex}" data-index="${index}" onclick="selectPaletteRoute(${index})">
      <span><strong>${esc(name)}</strong><small>${esc(description)}</small></span>
      <small>${esc(route)}</small>
    </button>
  `).join('');
}

function selectPaletteRoute(index) {
  const item = state.paletteItems[index];
  if (!item) return;
  closeCommandPalette();
  showRoute(item[1]);
}

function openCommandPalette() {
  const palette = document.getElementById('command-palette');
  const input = document.getElementById('command-input');
  if (!palette || !input) return;
  state.lastFocusedBeforePalette = document.activeElement;
  closePopovers();
  palette.hidden = false;
  state.paletteIndex = 0;
  input.value = '';
  renderCommandPalette('');
  input.focus();
}

function closeCommandPalette() {
  const palette = document.getElementById('command-palette');
  if (!palette || palette.hidden) return;
  palette.hidden = true;
  if (state.lastFocusedBeforePalette && typeof state.lastFocusedBeforePalette.focus === 'function') {
    state.lastFocusedBeforePalette.focus();
  }
}

function handlePaletteKeydown(event) {
  const items = state.paletteItems;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (!items.length) return;
    state.paletteIndex = (state.paletteIndex + 1) % items.length;
    renderCommandPalette(document.getElementById('command-input').value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    if (!items.length) return;
    state.paletteIndex = (state.paletteIndex - 1 + items.length) % items.length;
    renderCommandPalette(document.getElementById('command-input').value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (items.length) selectPaletteRoute(state.paletteIndex);
  }
}

/* ---------- Settings tabs ---------- */

let activeSettingsTab = 'general';
function showSettingsTab(tab) {
  const allowed = ['general', 'api', 'credentials'];
  activeSettingsTab = allowed.includes(tab) ? tab : 'general';
  const panelIds = {
    general: 'settings-general',
    api: 'settings-api-panel',
    credentials: 'settings-credentials',
  };
  document.querySelectorAll('.settings-tab, .tab[data-settings-tab]').forEach((button) => {
    const selected = button.dataset.settingsTab === activeSettingsTab;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-selected', selected ? 'true' : 'false');
    button.tabIndex = selected ? 0 : -1;
  });
  Object.entries(panelIds).forEach(([key, id]) => {
    const panel = document.getElementById(id);
    if (panel) panel.hidden = key !== activeSettingsTab;
  });
  if (activeSettingsTab === 'credentials') loadCredentials();
}

/* ---------- Overview layer tabs ---------- */

const OVERVIEW_LAYERS = ['overview', 'activity', 'configuration', 'permissions', 'context'];

function showOverviewLayer(layer) {
  const activeLayer = OVERVIEW_LAYERS.includes(layer) ? layer : 'overview';
  state.overviewLayer = activeLayer;
  document.querySelectorAll('.tab[data-overview-layer]').forEach((tab) => {
    const selected = tab.dataset.overviewLayer === activeLayer;
    tab.classList.toggle('active', selected);
    tab.setAttribute('aria-selected', selected ? 'true' : 'false');
    tab.tabIndex = selected ? 0 : -1;
  });
  document.querySelectorAll('.overview-layer').forEach((panel) => {
    panel.hidden = panel.id !== `overview-layer-${activeLayer}`;
  });
}

/* ---------- Confirmation dialog ---------- */

let confirmResolver = null;

function finishConfirm(result) {
  const dialog = document.getElementById('confirm-dialog');
  if (dialog && dialog.open) dialog.close();
  const resolver = confirmResolver;
  confirmResolver = null;
  if (resolver) resolver(result);
}

function confirmAction(options = {}) {
  const dialog = document.getElementById('confirm-dialog');
  const title = document.getElementById('confirm-title');
  const message = document.getElementById('confirm-message');
  const inputWrap = document.getElementById('confirm-input-wrap');
  const inputLabel = document.getElementById('confirm-input-label');
  const input = document.getElementById('confirm-input');
  const inputError = document.getElementById('confirm-input-error');
  const accept = document.getElementById('confirm-accept');
  const cancel = document.getElementById('confirm-cancel');
  const settings = options || {};
  if (!dialog || typeof dialog.showModal !== 'function') {
    const ok = window.confirm(settings.message || settings.title || 'Confirm action?');
    return Promise.resolve({ confirmed: ok, value: '' });
  }
  if (dialog.open) finishConfirm({ confirmed: false, value: '' });
  return new Promise((resolve) => {
    confirmResolver = resolve;
    title.textContent = settings.title || 'Confirm action';
    message.textContent = settings.message || '';
    accept.textContent = settings.confirmLabel || 'Confirm';
    accept.className = `btn ${settings.tone === 'danger' ? 'btn-danger' : 'btn-primary'}`;
    inputError.textContent = '';
    if (settings.input) {
      inputWrap.hidden = false;
      inputLabel.textContent = settings.input.label || 'Details';
      input.value = '';
      input.placeholder = settings.input.placeholder || '';
      input.required = Boolean(settings.input.required);
    } else {
      inputWrap.hidden = true;
      input.value = '';
    }
    accept.onclick = () => {
      if (settings.input && settings.input.required && !input.value.trim()) {
        inputError.textContent = settings.input.requiredMessage || 'This field is required.';
        input.focus();
        return;
      }
      finishConfirm({ confirmed: true, value: input.value.trim() });
    };
    cancel.onclick = () => finishConfirm({ confirmed: false, value: '' });
    dialog.oncancel = (event) => {
      event.preventDefault();
      finishConfirm({ confirmed: false, value: '' });
    };
    dialog.showModal();
    if (settings.input) {
      input.focus();
    } else {
      cancel.focus();
    }
  });
}
