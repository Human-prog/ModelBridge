/* Data loaders: status, overview metrics, routing, workforce, workspaces. */

function detailList(rows) {
  return `<div class="activity-list">${rows.map(([label, value]) => `
    <div class="activity-item"><strong>${esc(label)}</strong><span>${value}</span></div>
  `).join('')}</div>`;
}

function tableMarkup(headers, rows, emptyTitle, emptyDetail = '') {
  if (!rows.length) {
    return `<div class="empty-state"><strong>${esc(emptyTitle)}</strong>${emptyDetail ? `<span>${esc(emptyDetail)}</span>` : ''}</div>`;
  }
  return `<div class="table-wrap"><table>
    <thead><tr>${headers.map((header) => `<th scope="col">${esc(header)}</th>`).join('')}</tr></thead>
    <tbody>${rows.join('')}</tbody>
  </table></div>`;
}

function jsonSummary(value) {
  if (value === null || value === undefined) return '<span class="muted">None</span>';
  try {
    const text = typeof value === 'string' ? value : JSON.stringify(value);
    if (!text) return '<span class="muted">Empty</span>';
    const trimmed = text.length > 80 ? `${text.slice(0, 77)}...` : text;
    return `<span class="mono">${esc(trimmed)}</span>`;
  } catch {
    return '<span class="muted">Unreadable value</span>';
  }
}

function genericRecordRows(records) {
  return records.map((record, index) => {
    const entries = record && typeof record === 'object' && !Array.isArray(record)
      ? Object.entries(record)
      : [];
    const fields = entries.length
      ? detailList(entries.map(([key, value]) => [key, jsonSummary(value)]))
      : jsonSummary(record);
    return `
      <tr>
        <td><strong>Record ${index + 1}</strong></td>
        <td class="cell-wrap">${fields}</td>
      </tr>
    `;
  });
}

function fillSelect(selectId, items, placeholder, labelFn, valueFn) {
  const select = document.getElementById(selectId);
  if (!select) return;
  const previous = select.value;
  const options = [`<option value="">${esc(placeholder)}</option>`];
  items.forEach((item) => {
    const value = String(valueFn(item));
    options.push(`<option value="${esc(value)}">${esc(labelFn(item))}</option>`);
  });
  select.innerHTML = options.join('');
  if (previous && items.some((item) => String(valueFn(item)) === previous)) {
    select.value = previous;
  }
}

/* ---------- Status & posture ---------- */

function updateStatusUi() {
  const status = state.status;
  const indicator = document.getElementById('posture-indicator');
  const label = document.getElementById('loopback-indicator');
  const sidebarDot = document.getElementById('sidebar-status-dot');
  const sidebarText = document.getElementById('sidebar-status-text');
  const heroPill = document.getElementById('hero-status-pill');
  const heroDot = document.getElementById('hero-status-dot');
  const heroText = document.getElementById('hero-status-text');
  if (!status) {
    const message = apiAuthenticationRequired
      ? 'API authentication required'
      : (apiTotpRequired ? 'API TOTP required' : 'API unreachable');
    if (indicator) indicator.className = 'status-dot status-error';
    if (label) label.textContent = message;
    if (sidebarDot) sidebarDot.className = 'status-dot status-error';
    if (sidebarText) sidebarText.textContent = apiAuthenticationRequired ? 'Auth required' : 'API offline';
    if (heroPill) heroPill.className = 'status-pill is-error';
    if (heroDot) heroDot.className = 'status-dot status-error';
    if (heroText) heroText.textContent = apiAuthenticationRequired ? 'Auth required' : 'API offline';
    setText('metric-posture', apiAuthenticationRequired ? 'Auth required' : 'Offline');
    setText('overview-config-api', 'Not connected');
    setText('security-network', 'Unreachable');
    return;
  }
  const loopback = status.loopback_only === true;
  const stateClass = loopback ? 'status-ok' : 'status-warn';
  if (indicator) indicator.className = `status-dot ${stateClass}`;
  if (sidebarDot) sidebarDot.className = `status-dot ${stateClass}`;
  if (sidebarText) sidebarText.textContent = loopback ? 'Loopback only' : 'Review exposure';
  if (heroPill) heroPill.className = `status-pill ${loopback ? 'is-ok' : 'is-warn'}`;
  if (heroDot) heroDot.className = `status-dot ${stateClass}`;
  if (heroText) heroText.textContent = loopback ? 'Local runtime healthy' : 'Review exposure';
  if (label) {
    label.textContent = loopback
      ? `Loopback-only on ${API_HOST}:${status.port}`
      : `Remote API on ${API_HOST}:${status.port} (Bearer authentication required)`;
  }
  setText('metric-posture', loopback ? 'Healthy' : 'Review');
  setText('metric-api', `${API_HOST}:${status.port}`);
  setText('overview-config-api', `${API_HOST}:${status.port}`);
  setText('security-network', loopback ? 'Loopback only' : 'Review exposure');
}

function renderOverviewConfiguration() {
  const target = document.getElementById('overview-config-detail');
  if (!target) return;
  target.setAttribute('aria-busy', 'false');
  const status = state.status;
  const models = Array.isArray(state.models) ? state.models : [];
  const providers = Array.isArray(state.providers) ? state.providers : [];
  const platforms = Array.isArray(state.platforms) ? state.platforms : [];
  const providerNames = providers.length
    ? providers.map((provider) => provider.provider_id ?? provider.id ?? 'unknown')
    : (Array.isArray(status && status.providers) ? status.providers : []);
  const rows = [
    ['Runtime', status ? (status.is_running === true ? 'Running' : 'Not running') : '<span class="muted">Status unavailable</span>'],
    ['Loopback only', status ? (status.loopback_only === true ? 'Yes' : 'No') : '<span class="muted">Not reported</span>'],
    ['Authentication required', status ? (status.auth_required === true ? 'Yes' : 'No') : '<span class="muted">Not reported</span>'],
    ['mTLS', status ? (status.mtls_enabled === true ? 'Enabled' : 'Disabled') : '<span class="muted">Not reported</span>'],
    ['Schema version', status && status.schema_version !== undefined ? esc(status.schema_version) : '<span class="muted">Not reported</span>'],
    ['Registered providers', providerNames.length ? chipList(providerNames) : '<span class="muted">None registered</span>'],
    ['Models recorded', `${models.length.toLocaleString()} in registry`],
    ['Platforms detected', `${platforms.length.toLocaleString()} reported`],
    ['API port', status && status.port !== undefined ? esc(status.port) : '<span class="muted">Not reported</span>'],
  ];
  target.innerHTML = detailList(rows);
}

function renderStatusDetails(status) {
  const loopback = status.loopback_only === true;
  const providers = Array.isArray(status.providers) ? status.providers : [];
  return detailList([
    ['Running', esc(status.is_running ? 'Yes' : 'No')],
    ['API host', esc(status.host ?? 'unknown')],
    ['API port', esc(status.port ?? 'unknown')],
    ['Loopback only', esc(loopback ? 'Yes' : 'No')],
    ['Schema version', esc(status.schema_version ?? 'unknown')],
    ['Providers', esc(providers.join(', ') || 'none')],
  ]);
}

function renderSettingsPosture(status) {
  const target = document.getElementById('settings-posture');
  if (!target) return;
  const authRequired = status.auth_required === true;
  const rows = [
    ['Loopback only', esc(status.loopback_only === true ? 'Yes' : 'No')],
    ['Bearer authentication required', esc(authRequired ? 'Yes' : 'No')],
    ['Auth mode', esc(status.auth_mode ?? 'not reported')],
    ['mTLS enabled', esc(status.mtls_enabled === true ? 'Yes' : 'No')],
    ['mTLS client cert required', esc(status.mtls_require_client_cert === true ? 'Yes' : 'No')],
  ];
  target.innerHTML = detailList(rows);
}

async function refreshStatus() {
  try {
    const status = await fetchJSON('/api/status');
    state.status = status;
    updateStatusUi();
    const html = renderStatusDetails(status);
    const healthStatus = document.getElementById('health-status');
    if (healthStatus) {
      healthStatus.setAttribute('aria-busy', 'false');
      healthStatus.innerHTML = html;
    }
    renderSettingsPosture(status);
    renderOverviewConfiguration();
    const settingsApiInfo = document.getElementById('settings-api-info');
    if (settingsApiInfo && !settingsApiInfo.innerHTML.trim()) loadApiCard();
    return status;
  } catch (error) {
    state.status = null;
    updateStatusUi();
    renderError('health-status', error, 'Start the local API with modelbridge serve.');
    renderError('settings-posture', error);
    return null;
  }
}

/* ---------- Analytics & cost ---------- */

function usageRowsMarkup(sortedModels, maxModelTokens) {
  return sortedModels.map(([model, entry]) => {
    const modelTokens = Number(entry.total_tokens ?? 0);
    const width = maxModelTokens ? Math.round((modelTokens / maxModelTokens) * 100) : 0;
    return `
      <div class="usage-row">
        <span class="usage-model" title="${esc(model)}">${esc(model)}</span>
        <span class="usage-track" role="progressbar" aria-label="${esc(model)} token usage" aria-valuemin="0" aria-valuemax="${esc(maxModelTokens)}" aria-valuenow="${esc(modelTokens)}"><span class="usage-fill" style="--bar-width:${width}%"></span></span>
        <strong class="usage-value">${formatNumber(modelTokens)}</strong>
      </div>
    `;
  }).join('');
}

async function loadAnalytics() {
  renderLoading('overview-usage', 3);
  renderLoading('analytics-content', 3);
  renderLoading('billing-usage-content', 2);
  let envelope;
  try {
    envelope = await fetchJSON('/api/analytics/metrics');
  } catch (error) {
    setText('metric-requests', '\u2014');
    setText('metric-routing-rate', '\u2014');
    setText('obs-requests', '\u2014');
    setText('obs-errors', '\u2014');
    setText('obs-tokens', '\u2014');
    renderError('overview-usage', error);
    renderError('analytics-content', error);
    renderError('billing-usage-content', error);
    return;
  }
  const metrics = (envelope && envelope.metrics) || {};
  const tokens = metrics.tokens || {};
  const modelsUsed = metrics.models_used || {};
  const totalRequests = Number(metrics.total_requests ?? 0);
  const totalErrors = Number(metrics.total_errors ?? 0);
  const totalTokens = Number(tokens.total_tokens ?? 0);
  document.getElementById('metric-requests').textContent = totalRequests.toLocaleString();
  document.getElementById('obs-requests').textContent = totalRequests.toLocaleString();
  document.getElementById('obs-errors').textContent = totalErrors.toLocaleString();
  document.getElementById('obs-tokens').textContent = totalTokens.toLocaleString();

  // Routing calls/hr is derived from real process-local counters: chat
  // completions recorded by the API divided by the process uptime in hours.
  const routingRate = document.getElementById('metric-routing-rate');
  if (routingRate) {
    const byEndpoint = metrics.requests_by_endpoint || {};
    const chatCalls = Number(byEndpoint['/v1/chat/completions'] ?? 0);
    const uptimeSeconds = Number(metrics.uptime_seconds ?? 0);
    if (uptimeSeconds > 0) {
      const perHour = Math.round(chatCalls / (uptimeSeconds / 3600));
      routingRate.textContent = perHour.toLocaleString();
      routingRate.title = `${chatCalls.toLocaleString()} chat completion${chatCalls === 1 ? '' : 's'} over ${Math.round(uptimeSeconds)}s uptime`;
    } else {
      routingRate.textContent = '\u2014';
      routingRate.title = 'Uptime not reported yet';
    }
  }
  state.metrics = metrics;

  const sortedModels = Object.entries(modelsUsed)
    .sort(([, a], [, b]) => Number(b.total_tokens ?? 0) - Number(a.total_tokens ?? 0));
  const maxModelTokens = Math.max(...sortedModels.map(([, model]) => Number(model.total_tokens ?? 0)), 0);
  const overview = document.getElementById('overview-usage');
  overview.setAttribute('aria-busy', 'false');
  overview.innerHTML = sortedModels.length
    ? `<div class="usage-list">${usageRowsMarkup(sortedModels, maxModelTokens)}</div>`
    : '<div class="empty-state"><strong>No model usage recorded yet</strong><span>Process-local metrics appear after the local API handles requests.</span></div>';

  const modelRows = sortedModels.map(([model, entry]) => `
    <tr>
      <td><strong>${esc(model)}</strong></td>
      <td>${formatNumber(entry.requests ?? 0)}</td>
      <td>${formatNumber(entry.prompt_tokens ?? 0)}</td>
      <td>${formatNumber(entry.completion_tokens ?? 0)}</td>
      <td>${formatNumber(entry.total_tokens ?? 0)}</td>
    </tr>
  `);
  const analytics = document.getElementById('analytics-content');
  analytics.setAttribute('aria-busy', 'false');
  analytics.innerHTML = `
    ${detailList([
      ['Total requests', esc(totalRequests)],
      ['Failures', esc(totalErrors)],
      ['Total tokens', esc(totalTokens)],
      ['Prompt tokens', esc(tokens.prompt_tokens ?? 0)],
      ['Completion tokens', esc(tokens.completion_tokens ?? 0)],
    ])}
    <div class="mt-16">
      ${tableMarkup(['Model', 'Requests', 'Prompt tokens', 'Completion tokens', 'Total tokens'], modelRows, 'No model usage yet', 'Prompts are never logged by the local observability layer.')}
    </div>
    <p class="muted small mt-8">Scope: ${esc(envelope.scope || 'process-local')}. Persistent: ${esc(envelope.persistent === true ? 'yes' : 'no')}. ${esc(envelope.note || 'Process-local metrics reset when the API restarts.')}</p>
  `;

  const billingUsage = document.getElementById('billing-usage-content');
  billingUsage.setAttribute('aria-busy', 'false');
  billingUsage.innerHTML = `<div class="card-body">
    ${detailList([
      ['Total requests', esc(totalRequests)],
      ['Total tokens', esc(totalTokens)],
      ['Prompt tokens', esc(tokens.prompt_tokens ?? 0)],
      ['Completion tokens', esc(tokens.completion_tokens ?? 0)],
      ['Scope', esc(envelope.scope || 'process-local')],
    ])}
    <p class="muted small mt-8">These are process-local usage counters, not a bill or invoice.</p>
  </div>`;
}

async function loadCost() {
  renderLoading('cost-content', 2);
  renderLoading('billing-cost-content', 2);
  let cost;
  try {
    cost = await fetchJSON('/api/analytics/cost');
  } catch (error) {
    renderError('cost-content', error);
    renderError('billing-cost-content', error);
    return;
  }
  const byModel = Array.isArray(cost.by_model) ? cost.by_model : [];
  const rows = byModel.map((model) => `
    <tr>
      <td><strong>${esc(model.model)}</strong></td>
      <td>${formatNumber(model.requests ?? 0)}</td>
      <td>${formatNumber(model.total_tokens ?? 0)}</td>
      <td>${formatUsd(model.estimated_usd ?? 0)}</td>
    </tr>
  `);
  const pricing = cost.default_pricing_per_1k || {};
  const summary = `
    ${detailList([
      ['Estimated total', formatUsd(cost.estimated_total_usd ?? 0)],
      ['Default prompt rate', esc(pricing.prompt ?? 'not reported')],
      ['Default completion rate', esc(pricing.completion ?? 'not reported')],
      ['Scope', esc(cost.scope || 'process-local')],
    ])}
  `;
  const table = tableMarkup(['Model', 'Requests', 'Tokens', 'Estimated cost'], rows, 'No cost data yet', 'Cost estimates appear after token usage is recorded.');
  const content = `
    ${summary}
    <div class="mt-16">${table}</div>
    <p class="muted small mt-8">${esc(cost.note || 'Planning estimates only; actual provider pricing may differ.')}</p>
  `;
  const costTarget = document.getElementById('cost-content');
  costTarget.setAttribute('aria-busy', 'false');
  costTarget.innerHTML = content;
  const billingCost = document.getElementById('billing-cost-content');
  billingCost.setAttribute('aria-busy', 'false');
  billingCost.innerHTML = `<div class="card-body">${content}</div>`;
}

/* ---------- Models, providers, platforms ---------- */

async function loadModels() {
  renderLoading('models-content', 3);
  renderLoading('overview-distribution', 3);
  let models;
  try {
    models = await fetchJSON('/api/models');
  } catch (error) {
    state.models = [];
    setText('metric-models', '\u2014');
    setText('models-total', '\u2014');
    renderError('models-content', error, 'Start the local API with modelbridge serve.');
    renderError('overview-distribution', error);
    renderOverviewConfiguration();
    return;
  }
  if (models && models.error) {
    state.models = [];
    const message = String(models.error);
    const markup = `<div class="error-state" role="alert"><strong>The model registry could not be read</strong><span>${esc(message)}</span><span class="muted">Run <code>modelbridge models refresh</code> after moving the broken file away.</span></div>`;
    const registry = document.getElementById('models-content');
    registry.setAttribute('aria-busy', 'false');
    registry.innerHTML = markup;
    const distribution = document.getElementById('overview-distribution');
    distribution.setAttribute('aria-busy', 'false');
    distribution.innerHTML = markup;
    setText('models-total', '\u2014');
    setText('metric-models', '\u2014');
    renderOverviewConfiguration();
    return;
  }
  const rows = Array.isArray(models.data) ? models.data : [];
  state.models = rows;
  renderOverviewConfiguration();
  setText('metric-models', rows.length.toLocaleString());
  setText('models-total', rows.length.toLocaleString());
  setText('models-stale', rows.filter((model) => model.stale === true).length.toLocaleString());
  const tableRows = rows.map((model) => `
    <tr>
      <td><strong>${esc(model.id)}</strong></td>
      <td>${esc(model.owned_by ?? 'unknown')}</td>
      <td>${esc(model.display_name ?? '-')}</td>
      <td>${chipList(Array.isArray(model.capabilities) ? model.capabilities : [])}</td>
      <td>${model.stale === true ? `<span class="badge badge-pending">stale</span>${model.stale_reason ? `<div class="muted small">${esc(model.stale_reason)}</div>` : ''}` : '<span class="badge badge-ok">recorded</span>'}</td>
      <td>${model.last_seen_at ? formatTime(model.last_seen_at) : '<span class="muted">not reported</span>'}</td>
    </tr>
  `);
  const registry = document.getElementById('models-content');
  registry.setAttribute('aria-busy', 'false');
  registry.innerHTML = tableMarkup(
    ['Model ID', 'Provider', 'Display name', 'Capabilities', 'State', 'Last seen'],
    tableRows,
    'No models recorded yet',
    'Run modelbridge models refresh to populate the registry.',
  );

  const distributionTarget = document.getElementById('overview-distribution');
  distributionTarget.setAttribute('aria-busy', 'false');
  if (!rows.length) {
    distributionTarget.innerHTML = '<div class="empty-state"><strong>No models recorded yet</strong><span>Recorded models appear after a registry refresh.</span></div>';
    return;
  }
  const providerCounts = new Map();
  rows.forEach((model) => {
    const provider = model.owned_by || 'Unknown';
    providerCounts.set(provider, (providerCounts.get(provider) || 0) + 1);
  });
  const distributions = [...providerCounts.entries()].sort((a, b) => b[1] - a[1]);
  const maxProviderModels = Math.max(...distributions.map(([, count]) => count), 0);
  distributionTarget.innerHTML = `<div class="distribution-list">${distributions.map(([provider, count]) => `
    <div class="distribution-row">
      <span class="usage-model" title="${esc(provider)}">${esc(provider)}</span>
      <span class="distribution-track"><span class="distribution-fill" style="--bar-width:${maxProviderModels ? Math.round((count / maxProviderModels) * 100) : 0}%"></span></span>
      <strong class="usage-value">${esc(count)}</strong>
    </div>
  `).join('')}</div>`;
}

async function loadProviders() {
  renderLoading('providers-content', 2);
  let providers;
  try {
    providers = await fetchJSON('/api/providers');
  } catch (error) {
    state.providers = [];
    setText('metric-providers', '\u2014');
    setText('providers-total', '\u2014');
    setText('security-credentials', 'Unavailable');
    renderError('providers-content', error);
    renderOverviewConfiguration();
    return;
  }
  const rows = Array.isArray(providers) ? providers : [];
  state.providers = rows;
  renderOverviewConfiguration();
  setText('metric-providers', rows.length.toLocaleString());
  setText('providers-total', rows.length.toLocaleString());
  const tableRows = rows.map((provider) => {
    const required = provider.credential_required;
    const credentialLabel = required === true ? 'credential required' : (required === false ? 'no credential' : 'unknown');
    const badgeClass = required === true ? 'badge-pending' : (required === false ? 'badge-ok' : 'badge-neutral');
    return `
      <tr>
        <td><strong>${esc(provider.provider_id ?? provider.id ?? 'unknown')}</strong></td>
        <td>${esc(provider.display_name ?? '-')}</td>
        <td>${esc(provider.provider_type ?? '-')}</td>
        <td><span class="badge ${badgeClass}">${esc(credentialLabel)}</span></td>
      </tr>
    `;
  });
  const target = document.getElementById('providers-content');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(['ID', 'Name', 'Type', 'Credential requirement'], tableRows, 'No providers registered', 'Provider adapters are registered by the local runtime.');
  const requiredCount = rows.filter((provider) => provider.credential_required === true).length;
  setText('security-credentials', requiredCount ? `${requiredCount} require review` : (rows.length ? 'Requirements known' : 'No providers'));
}

async function loadPlatforms() {
  renderLoading('platforms-content', 2);
  let platforms;
  try {
    platforms = await fetchJSON('/api/platforms');
  } catch (error) {
    state.platforms = [];
    renderError('platforms-content', error);
    renderOverviewConfiguration();
    return;
  }
  const rows = Array.isArray(platforms) ? platforms : [];
  state.platforms = rows;
  renderOverviewConfiguration();
  const tableRows = rows.map((platform) => `
    <tr>
      <td><strong>${esc(platform.platform_id ?? platform.id ?? 'unknown')}</strong></td>
      <td>${esc(platform.display_name ?? '-')}</td>
      <td>${statusBadge(platform.status ?? 'unknown')}</td>
      <td>${esc(platform.version ?? 'not reported')}</td>
      <td>${esc(platform.config_mechanism ?? 'not reported')}</td>
    </tr>
  `);
  const target = document.getElementById('platforms-content');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(['ID', 'Name', 'Status', 'Version', 'Config mechanism'], tableRows, 'No platforms detected', 'Platform detection runs in the local API process.');
}

async function loadRouting() {
  await Promise.allSettled([refreshStatus(), loadModels(), loadProviders(), loadPlatforms()]);
}

/* ---------- AI Workforce ---------- */

async function refreshProjectOptions() {
  try {
    const projects = await fetchJSON('/api/projects');
    state.projects = Array.isArray(projects) ? projects : [];
    fillSelect(
      'agent-project',
      state.projects,
      'No project',
      (project) => project.name || project.id || 'Unnamed project',
      (project) => project.id || '',
    );
  } catch {
    state.projects = [];
  }
}

function renderCapabilities(agents) {
  const rows = [];
  agents.forEach((agent) => {
    const capabilities = Array.isArray(agent.capabilities) ? agent.capabilities : [];
    if (!capabilities.length) {
      rows.push(`
        <tr>
          <td><strong>${esc(agent.name ?? agent.agent_id ?? 'Unnamed agent')}</strong><div class="muted small">${esc(agent.framework ?? 'unknown framework')}</div></td>
          <td><span class="muted">No capabilities declared</span></td>
        </tr>
      `);
      return;
    }
    capabilities.forEach((capability) => {
      rows.push(`
        <tr>
          <td><strong>${esc(agent.name ?? agent.agent_id ?? 'Unnamed agent')}</strong><div class="muted small">${esc(agent.framework ?? 'unknown framework')}</div></td>
          <td><span class="chip">${esc(typeof capability === 'string' ? capability : JSON.stringify(capability))}</span></td>
        </tr>
      `);
    });
  });
  const target = document.getElementById('capabilities-content');
  if (!target) return;
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(['Agent', 'Declared capability'], rows, 'No agents registered yet', 'Capabilities appear when an agent record declares them.');
}

async function loadAgents() {
  renderLoading('agents-content', 3);
  renderLoading('overview-agents', 3);
  renderLoading('capabilities-content', 2);
  let data;
  try {
    data = await fetchJSON('/api/agents');
  } catch (error) {
    state.agents = [];
    setText('metric-agents', '\u2014');
    setText('workforce-total', '\u2014');
    setText('workforce-frameworks', '\u2014');
    setText('workforce-capabilities', '\u2014');
    setText('workforce-projects', '\u2014');
    renderError('agents-content', error);
    renderError('overview-agents', error);
    renderError('capabilities-content', error);
    return;
  }
  const agents = Array.isArray(data) ? data : [];
  state.agents = agents;
  setText('metric-agents', agents.length.toLocaleString());
  const frameworks = new Set(agents.map((agent) => agent.framework || 'unknown'));
  const capabilityCount = agents.reduce((total, agent) => total + (Array.isArray(agent.capabilities) ? agent.capabilities.length : 0), 0);
  const projectLinked = agents.filter((agent) => Boolean(agent.project_id)).length;
  setText('workforce-total', agents.length.toLocaleString());
  setText('workforce-frameworks', frameworks.size.toLocaleString());
  setText('workforce-capabilities', capabilityCount.toLocaleString());
  setText('workforce-projects', projectLinked.toLocaleString());

  const rows = agents.map((agent) => `
    <tr>
      <td><strong>${esc(agent.name ?? 'Unnamed agent')}</strong><div class="muted small">${esc(agent.agent_id ?? '-')}</div></td>
      <td>${esc(agent.framework ?? 'unknown')}</td>
      <td>${statusBadge(agent.status ?? 'unknown')}</td>
      <td>${chipList(Array.isArray(agent.capabilities) ? agent.capabilities : [])}</td>
      <td>${esc(agent.project_id ?? 'none')}</td>
      <td>${agent.registered_at ? formatTime(agent.registered_at) : '<span class="muted">not reported</span>'}</td>
    </tr>
  `);
  const target = document.getElementById('agents-content');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(
    ['Agent', 'Framework', 'Status', 'Capabilities', 'Project', 'Registered'],
    rows,
    'No agents registered yet',
    'Use Register agent to create a durable agent record.',
  );

  const overviewTarget = document.getElementById('overview-agents');
  overviewTarget.setAttribute('aria-busy', 'false');
  if (!agents.length) {
    overviewTarget.innerHTML = '<div class="empty-state"><strong>No agents registered yet</strong><span>Register an agent from AI Workforce to see it here.</span></div>';
  } else {
    const overviewRows = data.slice(0, 5).map((agent) => `
      <tr>
        <td><strong>${esc(agent.name ?? 'Unnamed agent')}</strong></td>
        <td>${esc(agent.framework ?? 'unknown')}</td>
        <td>${statusBadge(agent.status ?? 'unknown')}</td>
      </tr>
    `);
    overviewTarget.innerHTML = tableMarkup(['Name', 'Framework', 'Status'], overviewRows, 'No agents registered yet');
  }
  renderCapabilities(agents);
  refreshProjectOptions();
}

async function loadWorkforce() {
  await loadAgents();
}

async function loadCapabilities() {
  await loadAgents();
}

async function createAgent(event) {
  event.preventDefault();
  const error = document.getElementById('agent-form-error');
  const nameField = document.getElementById('agent-name');
  const frameworkField = document.getElementById('agent-framework');
  const capabilitiesField = document.getElementById('agent-capabilities');
  const projectField = document.getElementById('agent-project');
  const name = nameField.value.trim();
  const framework = frameworkField.value.trim() || 'generic_http';
  if (!name) {
    error.textContent = 'Agent name is required.';
    nameField.focus();
    return;
  }
  const capabilities = capabilitiesField.value.split(',').map((item) => item.trim()).filter(Boolean);
  const body = { name, framework };
  if (capabilities.length) body.capabilities = capabilities;
  if (projectField.value) body.project_id = projectField.value;
  const confirmation = await confirmAction({
    title: 'Register agent?',
    message: `Create a durable agent record named "${name}" (${framework}).`,
    confirmLabel: 'Register agent',
  });
  if (!confirmation.confirmed) return;
  error.textContent = '';
  try {
    await postJSON('/api/agents', body);
    nameField.value = '';
    capabilitiesField.value = '';
    showToast('Agent registered.', 'success');
    await loadAgents();
  } catch (requestError) {
    error.textContent = requestError.message;
    showToast(requestError.message, 'error');
  }
}

/* ---------- Workspaces, tenants, projects ---------- */

async function loadWorkspacesSection() {
  renderLoading('workspaces-content', 2);
  renderLoading('tenants-content', 2);
  renderLoading('projects-content', 2);
  const [workspacesResult, tenantsResult, projectsResult] = await Promise.allSettled([
    fetchJSON('/api/workspaces'),
    fetchJSON('/api/tenants'),
    fetchJSON('/api/projects'),
  ]);

  if (workspacesResult.status === 'fulfilled') {
    const rows = Array.isArray(workspacesResult.value) ? workspacesResult.value : [];
    const html = rows.map((workspace) => `
      <tr>
        <td><strong>${esc(workspace.id ?? 'unknown')}</strong></td>
        <td>${esc(workspace.name ?? '-')}</td>
      </tr>
    `);
    const target = document.getElementById('workspaces-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(['ID', 'Name'], html, 'No workspaces returned', 'The local API returns a default in-memory workspace list.');
  } else {
    renderError('workspaces-content', workspacesResult.reason);
  }

  if (tenantsResult.status === 'fulfilled') {
    const tenants = Array.isArray(tenantsResult.value) ? tenantsResult.value : [];
    state.tenants = tenants;
    const html = tenants.map((tenant) => `
      <tr>
        <td><strong>${esc(tenant.name ?? '-')}</strong><div class="muted small">${esc(tenant.id ?? '-')}</div></td>
        <td>${esc(tenant.slug ?? '-')}</td>
        <td>${statusBadge(tenant.plan ?? 'unknown')}</td>
        <td>${statusBadge(tenant.status ?? 'unknown')}</td>
        <td>${tenant.created_at ? formatTime(tenant.created_at) : '<span class="muted">not reported</span>'}</td>
      </tr>
    `);
    const target = document.getElementById('tenants-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(['Tenant', 'Slug', 'Plan', 'Status', 'Created'], html, 'No tenants yet', 'Create a tenant with the form below.');
  } else {
    renderError('tenants-content', tenantsResult.reason);
  }

  if (projectsResult.status === 'fulfilled') {
    const projects = Array.isArray(projectsResult.value) ? projectsResult.value : [];
    state.projects = projects;
    fillSelect(
      'agent-project',
      state.projects,
      'No project',
      (project) => project.name || project.id || 'Unnamed project',
      (project) => project.id || '',
    );
    const html = projects.map((project) => `
      <tr>
        <td><strong>${esc(project.name ?? '-')}</strong><div class="muted small">${esc(project.id ?? '-')}</div></td>
        <td>${esc(project.description || 'No description')}</td>
        <td>${project.created_at ? formatTime(project.created_at) : '<span class="muted">not reported</span>'}</td>
      </tr>
    `);
    const target = document.getElementById('projects-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(['Project', 'Description', 'Created'], html, 'No projects yet', 'Create a project with the form below.');
  } else {
    renderError('projects-content', projectsResult.reason);
  }
}

async function createTenant(event) {
  event.preventDefault();
  const error = document.getElementById('tenant-form-error');
  const slugField = document.getElementById('tenant-slug');
  const nameField = document.getElementById('tenant-name');
  const planField = document.getElementById('tenant-plan');
  const slug = slugField.value.trim().toLowerCase();
  const name = nameField.value.trim();
  const plan = planField.value;
  if (!slug || !/^[a-z0-9][a-z0-9-]*$/.test(slug)) {
    error.textContent = 'Slug must start with a lowercase letter or digit and contain only lowercase letters, digits, and hyphens.';
    slugField.focus();
    return;
  }
  if (!name) {
    error.textContent = 'Tenant name is required.';
    nameField.focus();
    return;
  }
  const confirmation = await confirmAction({
    title: 'Create tenant?',
    message: `Create durable tenant "${name}" with slug "${slug}" on the ${plan} plan? The backend also creates default projects for the tenant.`,
    confirmLabel: 'Create tenant',
  });
  if (!confirmation.confirmed) return;
  error.textContent = '';
  try {
    await postJSON('/api/tenants', { slug, name, plan });
    slugField.value = '';
    nameField.value = '';
    planField.value = 'free';
    showToast('Tenant created.', 'success');
    await loadWorkspacesSection();
  } catch (requestError) {
    error.textContent = requestError.message;
    showToast(requestError.message, 'error');
  }
}

async function createProject(event) {
  event.preventDefault();
  const error = document.getElementById('project-form-error');
  const nameField = document.getElementById('project-name');
  const descriptionField = document.getElementById('project-description');
  const name = nameField.value.trim();
  if (!name) {
    error.textContent = 'Project name is required.';
    nameField.focus();
    return;
  }
  const confirmation = await confirmAction({
    title: 'Create project?',
    message: `Create durable project "${name}".`,
    confirmLabel: 'Create project',
  });
  if (!confirmation.confirmed) return;
  error.textContent = '';
  try {
    await postJSON('/api/projects', { name, description: descriptionField.value.trim() });
    nameField.value = '';
    descriptionField.value = '';
    showToast('Project created.', 'success');
    await loadWorkspacesSection();
  } catch (requestError) {
    error.textContent = requestError.message;
    showToast(requestError.message, 'error');
  }
}
