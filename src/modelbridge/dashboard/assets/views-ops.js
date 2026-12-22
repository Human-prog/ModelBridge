/* Operations loaders: integrations, permissions, executions, observability,
   credentials, approvals, billing, notifications, security, context, API. */

/* ---------- Integrations & connectors ---------- */

function connectorHealthStatus(health) {
  const data = health || {};
  if (data.reachable === true) return 'healthy';
  if (data.reachable === false) return 'unreachable';
  if (data.status || data.state) return String(data.status || data.state);
  return 'unknown';
}

function integrationHealthMarkup(report) {
  const data = report || {};
  const counts = data.counts || {};
  const connectors = Object.entries(data.connectors || {});
  const summary = detailList([
    ['Overall', statusBadge(data.overall ?? 'unknown')],
    ['Healthy', esc(counts.healthy ?? 0)],
    ['Degraded', esc(counts.degraded ?? 0)],
    ['Unknown', esc(counts.unknown ?? 0)],
    ['Checked at', data.checked_at ? formatTime(data.checked_at) : 'not reported'],
  ]);
  if (!connectors.length) {
    return `<div class="card-body">${summary}<div class="empty-state"><strong>No connector health entries</strong><span>Health checks appear for registered connectors.</span></div></div>`;
  }
  const rows = connectors.map(([id, health]) => {
    const entry = health || {};
    const status = connectorHealthStatus(entry);
    const latency = typeof entry.latency_ms === 'number' ? `${esc(entry.latency_ms)} ms` : '<span class="muted">not reported</span>';
    return `
      <tr>
        <td><strong>${esc(entry.connector_id ?? id)}</strong></td>
        <td>${statusBadge(status)}</td>
        <td class="cell-wrap">${esc(entry.message || 'No detail reported')}</td>
        <td>${latency}</td>
        <td>${entry.checked_at ? formatTime(entry.checked_at) : '<span class="muted">not reported</span>'}</td>
      </tr>
    `;
  });
  return `<div class="card-body">
    ${summary}
    <div class="mt-16">${tableMarkup(['Connector', 'Reachability', 'Detail', 'Latency', 'Checked'], rows, 'No connector health entries')}</div>
  </div>`;
}

function renderIntegrationHealth(report) {
  const markup = integrationHealthMarkup(report);
  ['integrations-health-content', 'observability-health'].forEach((id) => {
    const target = document.getElementById(id);
    if (!target) return;
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = markup;
  });
}

async function loadIntegrations() {
  renderLoading('integrations-content', 3);
  renderLoading('integrations-health-content', 2);
  renderLoading('connectors-content', 2);
  const [integrationsResult, healthResult, connectorsResult] = await Promise.allSettled([
    fetchJSON('/api/integrations'),
    fetchJSON('/api/integrations/health'),
    fetchJSON('/api/connectors'),
  ]);

  if (integrationsResult.status === 'fulfilled') {
    const list = Array.isArray(integrationsResult.value) ? integrationsResult.value : [];
    state.integrations = list;
    const enabledCount = list.filter((integration) => integration.enabled === true).length;
    setText('integrations-total', list.length.toLocaleString());
    setText('integrations-enabled', enabledCount.toLocaleString());
    const rows = list.map((integration) => {
      const id = integration.integration_id ?? integration.id ?? '';
      const enabled = integration.enabled === true;
      const capabilities = Array.isArray(integration.capabilities) ? integration.capabilities : [];
      return `
        <tr>
          <td><strong>${esc(id)}</strong><div class="muted small">${esc(integration.version ?? '')}</div></td>
          <td>${esc(integration.name ?? '-')}</td>
          <td>${esc(integration.integration_type ?? integration.type ?? '-')}</td>
          <td>${esc(integration.auth_scheme ?? 'not reported')}</td>
          <td>${chipList(capabilities)}</td>
          <td>${enabled ? '<span class="badge badge-ok">enabled</span>' : '<span class="badge badge-pending">disabled</span>'}</td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-action="toggle-integration" data-id="${esc(id)}" data-enabled="${enabled ? 'true' : 'false'}">${enabled ? 'Disable' : 'Enable'}</button>
          </td>
        </tr>
      `;
    });
    const target = document.getElementById('integrations-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['ID', 'Name', 'Type', 'Auth scheme', 'Capabilities', 'State', 'Action'],
      rows,
      'No integrations registered yet',
      'Integration descriptors appear when registered through the API or runtime configuration.',
    );
  } else {
    setText('integrations-total', '\u2014');
    setText('integrations-enabled', '\u2014');
    renderError('integrations-content', integrationsResult.reason);
  }

  if (healthResult.status === 'fulfilled') {
    const report = healthResult.value || {};
    setText('integrations-health', report.overall ?? 'unknown');
    renderIntegrationHealth(report);
  } else {
    setText('integrations-health', '\u2014');
    renderError('integrations-health-content', healthResult.reason);
    renderError('observability-health', healthResult.reason);
  }

  if (connectorsResult.status === 'fulfilled') {
    const connectors = Array.isArray(connectorsResult.value) ? connectorsResult.value : [];
    state.connectors = connectors;
    setText('connectors-total', connectors.length.toLocaleString());
    const rows = connectors.map((connector) => {
      const id = connector.connector_id ?? connector.id ?? '';
      const health = connector.health || null;
      const healthStatus = connectorHealthStatus(health);
      const healthMessage = health && health.message ? `<div class="muted small">${esc(health.message)}</div>` : '';
      const credentialRef = connector.credential_ref;
      const refMarkup = credentialRef ? `<code>${esc(credentialRef)}</code>` : '<span class="muted">None</span>';
      return `
        <tr>
          <td><strong>${esc(id)}</strong><div class="muted small">${esc(connector.version ?? '')}</div></td>
          <td>${esc(connector.name ?? '-')}</td>
          <td>${esc(connector.type ?? connector.connector_type ?? '-')}</td>
          <td>${statusBadge(healthStatus)}${healthMessage}</td>
          <td>${esc(connector.auth_scheme ?? 'not reported')}</td>
          <td>${refMarkup}</td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-action="connector-health" data-id="${esc(id)}">Check health</button>
          </td>
        </tr>
      `;
    });
    const target = document.getElementById('connectors-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Connector', 'Name', 'Type', 'Health', 'Auth scheme', 'Credential ref', 'Action'],
      rows,
      'No runtime connectors registered',
      'Connector descriptors appear when connectors are registered.',
    );
  } else {
    setText('connectors-total', '\u2014');
    renderError('connectors-content', connectorsResult.reason);
  }
}

async function toggleIntegration(integrationId, currentlyEnabled) {
  const action = currentlyEnabled ? 'disable' : 'enable';
  const verb = currentlyEnabled ? 'Disable' : 'Enable';
  const confirmation = await confirmAction({
    title: `${verb} integration?`,
    message: `${verb} integration "${integrationId}" through /api/integrations/<id>/${action}.`,
    confirmLabel: `${verb} integration`,
    tone: currentlyEnabled ? 'danger' : 'primary',
  });
  if (!confirmation.confirmed) return;
  try {
    await postJSON(`/api/integrations/${encodeURIComponent(integrationId)}/${action}`, {});
    showToast(`Integration ${action}d.`, 'success');
    await loadIntegrations();
  } catch (error) {
    if (error.status === 403) {
      showToast(`${error.message} Integration enable/disable requires the api.credential RBAC policy, which defaults to DENY on LocalAPIServer; this dashboard will not bypass it.`, 'error');
      return;
    }
    showToast(error.message, 'error');
  }
}

async function runConnectorHealth(connectorId) {
  const confirmation = await confirmAction({
    title: 'Run connector health check?',
    message: `Probe connector "${connectorId}" through /api/connectors/<id>/health. This refreshes stored health and audits the check.`,
    confirmLabel: 'Run health check',
  });
  if (!confirmation.confirmed) return;
  try {
    const result = await postJSON(`/api/connectors/${encodeURIComponent(connectorId)}/health`, {});
    const reachable = result && result.reachable === true;
    const detail = result && result.message ? ` ${result.message}` : '';
    showToast(
      reachable ? `Connector reachable.${detail}` : `Connector unreachable.${detail}`,
      reachable ? 'success' : 'warning',
    );
    await loadIntegrations();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ---------- Permissions & policies ---------- */

function renderOverviewPermissionsLayer() {
  const target = document.getElementById('overview-layer-permissions-content');
  if (!target) return;
  const status = state.status || null;
  const records = Array.isArray(state.overviewPermissions) ? state.overviewPermissions : [];
  const approvalCount = Array.isArray(state.approvalAudits) ? state.approvalAudits.length : 0;
  const authLabel = !status
    ? 'Unavailable'
    : (status.auth_required === true ? 'Required' : (status.auth_required === false ? 'Not required' : 'Not reported'));
  const mtlsLabel = !status
    ? 'Unavailable'
    : (status.mtls_enabled === true ? 'Enabled' : (status.mtls_enabled === false ? 'Disabled' : 'Not reported'));
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = `
    <div class="layer-stat-grid">
      <div class="layer-stat"><span>Permission records</span><strong>${records.length.toLocaleString()}</strong></div>
      <div class="layer-stat"><span>Approval / switch records</span><strong>${approvalCount.toLocaleString()}</strong></div>
      <div class="layer-stat"><span>API authentication</span><strong>${esc(authLabel)}</strong></div>
      <div class="layer-stat"><span>mTLS</span><strong>${esc(mtlsLabel)}</strong></div>
    </div>
    <p class="muted small mt-8">/api/permissions is a read-only in-memory list that starts empty. Policy CRUD, role assignment, and a pending-approvals queue are not exposed by this server; approval evidence comes from the append-only audit trail.</p>
  `;
}

function renderOverviewAwaiting() {
  const target = document.getElementById('overview-awaiting');
  if (target) {
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = `
      <div class="empty-state awaiting-empty">
        <strong>No approvals queue endpoint</strong>
        <span>This server does not expose a pending-approvals queue. Preview a configuration switch in Approvals, then approve or reject it explicitly.</span>
        <a class="btn btn-secondary btn-sm mt-8" href="#approvals">Open Approvals</a>
      </div>
    `;
  }
  const tile = document.getElementById('metric-approvals');
  if (tile) {
    tile.textContent = '\u2014';
    tile.title = 'No approvals queue endpoint; open Approvals to preview and approve changes.';
  }
}

async function loadPermissions() {
  renderLoading('permissions-content', 2);
  renderLoading('overview-layer-permissions-content', 2);
  const [permissionsResult, statusResult] = await Promise.allSettled([
    fetchJSON('/api/permissions'),
    fetchJSON('/api/status'),
    loadAuditLogs(),
  ]);

  if (statusResult.status === 'fulfilled') {
    const status = statusResult.value || {};
    state.status = status;
    updateStatusUi();
    setText('permissions-loopback', status.loopback_only === true ? 'Loopback-only' : (status.loopback_only === false ? 'Review exposure' : 'Not reported'));
    if (status.auth_required === true) {
      setText('permissions-auth', status.auth_mode ? `Required (${status.auth_mode})` : 'Required');
    } else if (status.auth_required === false) {
      setText('permissions-auth', status.auth_mode ? `Not required (${status.auth_mode})` : 'Not required');
    } else {
      setText('permissions-auth', 'Not reported');
    }
    setText('permissions-mtls', status.mtls_enabled === true ? 'Enabled' : (status.mtls_enabled === false ? 'Disabled' : 'Not reported'));
    renderSettingsPosture(status);
  } else {
    ['permissions-loopback', 'permissions-auth', 'permissions-mtls'].forEach((id) => setText(id, '\u2014'));
  }

  if (permissionsResult.status === 'fulfilled') {
    const records = Array.isArray(permissionsResult.value) ? permissionsResult.value : [];
    state.overviewPermissions = records;
    setText('permissions-count', records.length.toLocaleString());
    const rows = genericRecordRows(records);
    const target = document.getElementById('permissions-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Record', 'Fields returned by /api/permissions'],
      rows,
      'No permission records returned',
      '/api/permissions is an in-memory list that starts empty in this build.',
    );
    renderOverviewPermissionsLayer();
  } else {
    state.overviewPermissions = [];
    setText('permissions-count', '\u2014');
    renderError('permissions-content', permissionsResult.reason);
    renderError('overview-layer-permissions-content', permissionsResult.reason);
  }
}

/* ---------- Execution Center ---------- */

const EXECUTION_TRANSITIONS = {
  queued: ['running', 'cancelled'],
  running: ['completed', 'failed', 'paused', 'cancelled'],
  paused: ['running', 'cancelled'],
  completed: [],
  failed: [],
  cancelled: [],
};

const TRANSITION_LABELS = {
  running: 'Start',
  completed: 'Complete',
  failed: 'Fail',
  cancelled: 'Cancel',
  paused: 'Pause',
};

function executionActionsMarkup(execution) {
  const status = String(execution.status ?? 'unknown').toLowerCase();
  const id = execution.id ?? '';
  const allowed = EXECUTION_TRANSITIONS[status] || [];
  if (!allowed.length) return '<span class="muted">No actions</span>';
  const buttons = [];
  if (status === 'running' && allowed.includes('paused')) {
    buttons.push(`<button type="button" class="btn btn-secondary btn-sm" data-action="pause-execution" data-id="${esc(id)}">Pause</button>`);
  }
  if (status === 'paused' && allowed.includes('running')) {
    buttons.push(`<button type="button" class="btn btn-secondary btn-sm" data-action="resume-execution" data-id="${esc(id)}">Resume</button>`);
  }
  allowed.forEach((target) => {
    if (target === 'paused') return;
    if (status === 'paused' && target === 'running') return;
    const label = TRANSITION_LABELS[target] || target;
    const danger = target === 'cancelled' || target === 'failed';
    buttons.push(`<button type="button" class="btn ${danger ? 'btn-danger' : 'btn-secondary'} btn-sm" data-action="transition-execution" data-id="${esc(id)}" data-status="${esc(target)}">${esc(label)}</button>`);
  });
  return `<div class="row-actions">${buttons.join('')}</div>`;
}

async function loadExecutionCenter() {
  renderLoading('workflows-content', 2);
  renderLoading('executions-content', 3);
  const [workflowsResult, executionsResult] = await Promise.allSettled([
    fetchJSON('/api/workflows'),
    fetchJSON('/api/executions'),
  ]);

  let workflows = [];
  if (workflowsResult.status === 'fulfilled') {
    workflows = Array.isArray(workflowsResult.value) ? workflowsResult.value : [];
    state.workflows = workflows;
    setText('workflows-total', workflows.length.toLocaleString());
    const rows = workflows.map((workflow) => {
      const tasks = Array.isArray(workflow.tasks) ? workflow.tasks : [];
      return `
        <tr>
          <td><strong>${esc(workflow.name ?? 'Unnamed workflow')}</strong><div class="muted small">${esc(workflow.workflow_id ?? '-')}</div></td>
          <td>${statusBadge(workflow.status ?? 'unknown')}</td>
          <td>${formatNumber(tasks.length)}</td>
          <td>${esc(workflow.project_id ?? 'none')}</td>
          <td>${workflow.created_at ? formatTime(workflow.created_at) : '<span class="muted">not reported</span>'}</td>
        </tr>
      `;
    });
    const target = document.getElementById('workflows-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Workflow', 'Status', 'Tasks', 'Project', 'Created'],
      rows,
      'No workflows yet',
      'Create a workflow below to define execution steps.',
    );
    fillSelect(
      'execution-workflow',
      workflows,
      'Select workflow',
      (workflow) => workflow.name || workflow.workflow_id || 'Unnamed workflow',
      (workflow) => workflow.workflow_id || '',
    );
  } else {
    setText('workflows-total', '\u2014');
    renderError('workflows-content', workflowsResult.reason);
  }

  if (executionsResult.status === 'fulfilled') {
    const executions = Array.isArray(executionsResult.value) ? executionsResult.value : [];
    state.executions = executions;
    setText('executions-total', executions.length.toLocaleString());
    const activeCount = executions.filter((execution) => ['queued', 'running'].includes(String(execution.status).toLowerCase())).length;
    const pausedCount = executions.filter((execution) => String(execution.status).toLowerCase() === 'paused').length;
    setText('executions-active', activeCount.toLocaleString());
    setText('executions-paused', pausedCount.toLocaleString());
    const workflowNames = new Map(workflows.map((workflow) => [workflow.workflow_id, workflow.name]));
    const rows = executions.map((execution) => {
      const workflowId = execution.workflow_id ?? '';
      const workflowLabel = workflowNames.get(workflowId) || workflowId || 'unknown';
      return `
        <tr>
          <td><strong class="mono">${esc(execution.id ?? '-')}</strong></td>
          <td>${esc(workflowLabel)}<div class="muted small">${esc(workflowId)}</div></td>
          <td>${statusBadge(execution.status ?? 'unknown')}</td>
          <td>${execution.created_at ? formatTime(execution.created_at) : '<span class="muted">not reported</span>'}</td>
          <td>${execution.updated_at ? formatTime(execution.updated_at) : '<span class="muted">not reported</span>'}</td>
          <td>${executionActionsMarkup(execution)}</td>
        </tr>
      `;
    });
    const target = document.getElementById('executions-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Execution ID', 'Workflow', 'Status', 'Created', 'Updated', 'Actions'],
      rows,
      'No executions yet',
      'Create an execution from a workflow using the form below.',
    );
  } else {
    setText('executions-total', '\u2014');
    setText('executions-active', '\u2014');
    setText('executions-paused', '\u2014');
    renderError('executions-content', executionsResult.reason);
  }
}

async function createWorkflow(event) {
  event.preventDefault();
  const error = document.getElementById('workflow-form-error');
  const nameField = document.getElementById('workflow-name');
  const tasksField = document.getElementById('workflow-tasks');
  const name = nameField.value.trim();
  if (!name) {
    error.textContent = 'Workflow name is required.';
    nameField.focus();
    return;
  }
  let tasks = [];
  const rawTasks = tasksField.value.trim();
  if (!rawTasks) {
    error.textContent = 'At least one task step is required.';
    tasksField.focus();
    return;
  }
  try {
    tasks = JSON.parse(rawTasks);
  } catch {
    error.textContent = 'Tasks must be valid JSON.';
    tasksField.focus();
    return;
  }
  if (!Array.isArray(tasks)) {
    error.textContent = 'Tasks must be a JSON array.';
    tasksField.focus();
    return;
  }
  if (tasks.length === 0) {
    error.textContent = 'At least one task step is required.';
    tasksField.focus();
    return;
  }
  const confirmation = await confirmAction({
    title: 'Create workflow?',
    message: `Create durable workflow "${name}" with ${tasks.length} task(s).`,
    confirmLabel: 'Create workflow',
  });
  if (!confirmation.confirmed) return;
  error.textContent = '';
  try {
    await postJSON('/api/workflows', { name, tasks });
    nameField.value = '';
    tasksField.value = '';
    showToast('Workflow created.', 'success');
    await loadExecutionCenter();
  } catch (requestError) {
    error.textContent = requestError.message;
    showToast(requestError.message, 'error');
  }
}

async function createExecution(event) {
  event.preventDefault();
  const error = document.getElementById('execution-form-error');
  const workflowField = document.getElementById('execution-workflow');
  const inputField = document.getElementById('execution-input');
  const workflowId = workflowField.value;
  if (!workflowId) {
    error.textContent = 'Select a workflow first.';
    workflowField.focus();
    return;
  }
  let inputData;
  const rawInput = inputField.value.trim();
  if (rawInput) {
    try {
      inputData = JSON.parse(rawInput);
    } catch {
      error.textContent = 'Input data must be valid JSON.';
      inputField.focus();
      return;
    }
    if (!inputData || typeof inputData !== 'object' || Array.isArray(inputData)) {
      error.textContent = 'Input data must be a JSON object.';
      inputField.focus();
      return;
    }
  }
  const confirmation = await confirmAction({
    title: 'Create execution?',
    message: `Queue a new execution for workflow "${workflowId}".`,
    confirmLabel: 'Create execution',
  });
  if (!confirmation.confirmed) return;
  error.textContent = '';
  const body = { workflow_id: workflowId };
  if (inputData !== undefined) body.input_data = inputData;
  try {
    await postJSON('/api/executions', body);
    inputField.value = '';
    showToast('Execution created.', 'success');
    await loadExecutionCenter();
  } catch (requestError) {
    error.textContent = requestError.message;
    showToast(requestError.message, 'error');
  }
}

async function transitionExecution(executionId, targetStatus) {
  const label = TRANSITION_LABELS[targetStatus] || targetStatus;
  let inputConfig = null;
  if (targetStatus === 'failed') {
    inputConfig = {
      label: 'Failure reason (sent as error)',
      placeholder: 'Describe why this execution failed',
      required: true,
      requiredMessage: 'A failure reason is required.',
    };
  } else if (targetStatus === 'completed') {
    inputConfig = {
      label: 'Optional output (JSON object)',
      placeholder: '{"result": "ok"}',
    };
  }
  const confirmation = await confirmAction({
    title: `${label} execution?`,
    message: `${label} execution "${executionId}" by transitioning it to "${targetStatus}" through /api/executions/<id>/transition.`,
    confirmLabel: label,
    tone: targetStatus === 'cancelled' || targetStatus === 'failed' ? 'danger' : 'primary',
    input: inputConfig,
  });
  if (!confirmation.confirmed) return;
  const body = { status: targetStatus };
  if (targetStatus === 'failed') body.error = confirmation.value;
  if (targetStatus === 'completed' && confirmation.value) {
    try {
      const parsed = JSON.parse(confirmation.value);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        showToast('Completion output must be a JSON object.', 'error');
        return;
      }
      body.output = parsed;
    } catch {
      showToast('Completion output must be valid JSON.', 'error');
      return;
    }
  }
  try {
    await postJSON(`/api/executions/${encodeURIComponent(executionId)}/transition`, body);
    showToast(`Execution transitioned to ${targetStatus}.`, 'success');
    await loadExecutionCenter();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function pauseExecution(executionId) {
  const confirmation = await confirmAction({
    title: 'Pause execution?',
    message: `Pause execution "${executionId}" through /api/executions/<id>/pause.`,
    confirmLabel: 'Pause execution',
  });
  if (!confirmation.confirmed) return;
  try {
    await postJSON(`/api/executions/${encodeURIComponent(executionId)}/pause`, {});
    showToast('Execution paused.', 'success');
    await loadExecutionCenter();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function resumeExecution(executionId) {
  const confirmation = await confirmAction({
    title: 'Resume execution?',
    message: `Resume execution "${executionId}" through /api/executions/<id>/resume.`,
    confirmLabel: 'Resume execution',
  });
  if (!confirmation.confirmed) return;
  try {
    await postJSON(`/api/executions/${encodeURIComponent(executionId)}/resume`, {});
    showToast('Execution resumed.', 'success');
    await loadExecutionCenter();
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ---------- Observability, diagnostics, audit, notifications ---------- */

async function loadDiagnostics() {
  renderLoading('health-runtime', 3);
  let diagnostics;
  try {
    diagnostics = await fetchJSON('/api/diagnostics');
  } catch (error) {
    renderError('health-runtime', error);
    renderError('security-content', error);
    return;
  }
  const system = diagnostics.system_info || {};
  const stats = diagnostics.registry_stats || {};
  const audit = diagnostics.audit_summary || {};
  const markup = detailList([
    ['Platform', esc(system.platform ?? 'unknown')],
    ['Python', esc(system.python_version ?? 'unknown')],
    ['Registered providers', esc(stats.providers ?? 0)],
    ['Registered platforms', esc(stats.platforms ?? 0)],
    ['Audit records', esc(audit.total_records ?? 0)],
    ['Diagnostics timestamp', diagnostics.timestamp ? formatTime(diagnostics.timestamp) : 'not reported'],
  ]);
  const target = document.getElementById('health-runtime');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = `<p class="muted small">Content-free diagnostics; prompts and completions are never exported.</p><div class="mt-8">${markup}</div>`;
  const security = document.getElementById('security-content');
  if (security) {
    security.setAttribute('aria-busy', 'false');
    security.innerHTML = detailList([
      ['Diagnostics', esc(system.platform ? 'Available' : 'Unavailable')],
      ['Audit records', esc(audit.total_records ?? 0)],
      ['Rotation stats', esc(JSON.stringify(diagnostics.rotation_stats || {}))],
    ]) + '<p class="muted small mt-8">Secrets and unrestricted prompt content are not exported by diagnostics.</p>';
  }
}

async function loadIntegrationHealth() {
  renderLoading('integrations-health-content', 2);
  renderLoading('observability-health', 2);
  try {
    const report = await fetchJSON('/api/integrations/health');
    setText('integrations-health', (report && report.overall) || 'unknown');
    renderIntegrationHealth(report);
  } catch (error) {
    setText('integrations-health', '\u2014');
    renderError('integrations-health-content', error);
    renderError('observability-health', error);
  }
}

function renderAuditSummary(summary) {
  const data = summary || {};
  const eventTypes = data.event_types || {};
  const outcomes = data.outcomes || {};
  const eventTypeEntries = Object.entries(eventTypes);
  const overview = document.getElementById('overview-audit');
  if (overview) {
    overview.setAttribute('aria-busy', 'false');
    overview.innerHTML = detailList([
      ['Total records', esc(data.total_records ?? 0)],
      ['Event types', esc(eventTypeEntries.length)],
      ['Outcomes', esc(Object.keys(outcomes).length)],
      ['Newest', data.newest_timestamp ? formatTime(data.newest_timestamp) : 'not reported'],
    ]);
  }
  const auditSummary = document.getElementById('audit-summary-content');
  if (auditSummary) {
    auditSummary.setAttribute('aria-busy', 'false');
    auditSummary.innerHTML = detailList([
      ['Total records', esc(data.total_records ?? 0)],
      ['Event types', jsonSummary(eventTypes)],
      ['Outcomes', jsonSummary(outcomes)],
      ['Oldest timestamp', data.oldest_timestamp ? formatTime(data.oldest_timestamp) : 'not reported'],
      ['Newest timestamp', data.newest_timestamp ? formatTime(data.newest_timestamp) : 'not reported'],
    ]);
  }
  setText('obs-audit-total', Number(data.total_records ?? 0).toLocaleString());
  setText('security-audit', `${Number(data.total_records ?? 0)} records`);
}

async function loadAuditSummary() {
  renderLoading('overview-audit', 2);
  renderLoading('audit-summary-content', 2);
  try {
    const payload = await fetchJSON('/api/audit');
    const summary = (payload && payload.audit_summary) || payload || {};
    renderAuditSummary(summary);
  } catch (error) {
    setText('obs-audit-total', '\u2014');
    setText('security-audit', 'Unavailable');
    renderError('overview-audit', error);
    renderError('audit-summary-content', error);
  }
}

function auditRowsMarkup(records) {
  return records.map((record) => `
    <tr>
      <td>${record.created_at ? formatTime(record.created_at) : '<span class="muted">not reported</span>'}</td>
      <td><strong>${esc(record.action ?? '-')}</strong></td>
      <td>${esc(record.actor ?? 'not recorded')}</td>
      <td>${esc(record.target_type ?? '-')}${record.target_id ? ` <span class="muted">${esc(record.target_id)}</span>` : ''}</td>
      <td class="cell-wrap">${jsonSummary(record.metadata)}</td>
    </tr>
  `);
}

function isApprovalAudit(record) {
  const action = String((record && record.action) || '').toLowerCase();
  return action.includes('approv') || action.includes('switch');
}

function auditTone(record) {
  const action = String((record && record.action) || '').toLowerCase();
  const metadata = record && record.metadata && typeof record.metadata === 'object' ? record.metadata : {};
  const outcome = String(metadata.outcome ?? metadata.result ?? metadata.status ?? metadata.decision ?? '').toLowerCase();
  const combined = `${action} ${outcome}`;
  if (/deny|denied|fail|failed|error|blocked|revoke/.test(combined)) return 'is-deny';
  if (/ask|pending|approv|switch|preview|require/.test(combined)) return 'is-ask';
  if (/ok|success|allow|allowed|complete|create|register/.test(combined)) return 'is-ok';
  return 'is-info';
}

function auditFeedMarkup(records) {
  return `<div class="ops-list">${records.map((record) => {
    const target = [record.target_type, record.target_id].filter(Boolean).join(' / ');
    return `
      <div class="ops-row">
        <span class="ops-dot ${auditTone(record)}" aria-hidden="true"></span>
        <div class="ops-main">
          <div class="ops-title">${esc(record.action ?? 'event')}${target ? ` <span class="muted">&middot; ${esc(target)}</span>` : ''}</div>
          <div class="ops-meta"><span>Actor: ${esc(record.actor ?? 'not recorded')}</span></div>
        </div>
        <span class="ops-time">${record.created_at ? formatTime(record.created_at) : 'not reported'}</span>
      </div>
    `;
  }).join('')}</div>`;
}

function renderPermissionsApprovalHistory(records) {
  const target = document.getElementById('permissions-approval-history');
  if (!target) return;
  target.setAttribute('aria-busy', 'false');
  const rows = records.map((record) => `
    <tr>
      <td>${record.created_at ? formatTime(record.created_at) : '<span class="muted">not reported</span>'}</td>
      <td><strong>${esc(record.action ?? '-')}</strong></td>
      <td>${esc(record.actor ?? 'not recorded')}</td>
      <td>${esc(record.target_type ?? '-')}${record.target_id ? ` <span class="muted">${esc(record.target_id)}</span>` : ''}</td>
      <td class="cell-wrap">${jsonSummary(record.metadata)}</td>
    </tr>
  `);
  target.innerHTML = tableMarkup(
    ['Time', 'Action', 'Actor', 'Target', 'Metadata'],
    rows,
    'No approval or switch audit records yet',
    'Records appear here after switch previews or approvals are written to the append-only audit trail.',
  );
}

async function loadAuditLogs() {
  renderLoading('audit-logs-content', 3);
  renderLoading('observability-audit', 2);
  renderLoading('overview-operations', 4);
  renderLoading('overview-layer-activity-content', 3);
  renderLoading('permissions-approval-history', 2);
  let records;
  try {
    records = await fetchJSON('/api/audits');
  } catch (error) {
    renderError('audit-logs-content', error);
    renderError('observability-audit', error);
    renderError('overview-operations', error);
    renderError('overview-layer-activity-content', error);
    renderError('permissions-approval-history', error);
    return;
  }
  const list = Array.isArray(records) ? records : [];
  state.recentAudits = list;
  state.overviewAudits = list;
  const fullRows = auditRowsMarkup(list);
  const target = document.getElementById('audit-logs-content');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(
    ['Time', 'Action', 'Actor', 'Target', 'Metadata'],
    fullRows,
    'No audit records yet',
    'Audit records are appended by API operations and runtime events.',
  );
  const recent = list.slice(0, 5);
  const recentTarget = document.getElementById('observability-audit');
  recentTarget.setAttribute('aria-busy', 'false');
  recentTarget.innerHTML = `<div class="card-body">${tableMarkup(
    ['Time', 'Action', 'Actor', 'Target', 'Metadata'],
    auditRowsMarkup(recent),
    'No audit records yet',
    'Content-free records from /api/audits.',
  )}</div>`;

  const operationsTarget = document.getElementById('overview-operations');
  if (operationsTarget) {
    operationsTarget.setAttribute('aria-busy', 'false');
    operationsTarget.innerHTML = recent.length
      ? auditFeedMarkup(recent)
      : '<div class="empty-state"><strong>No operational events yet</strong><span>Content-free audit records appear here as the API handles requests.</span></div>';
  }

  const activityTarget = document.getElementById('overview-layer-activity-content');
  if (activityTarget) {
    activityTarget.setAttribute('aria-busy', 'false');
    activityTarget.innerHTML = list.length
      ? auditFeedMarkup(list.slice(0, 6))
      : '<div class="empty-state"><strong>No activity recorded yet</strong><span>Newest content-free events from /api/audits appear here.</span></div>';
  }

  const approvalRecords = list.filter(isApprovalAudit);
  state.approvalAudits = approvalRecords;
  renderPermissionsApprovalHistory(approvalRecords);
  renderOverviewPermissionsLayer();
}

async function loadNotifications() {
  const popover = document.getElementById('notification-list');
  if (popover) popover.innerHTML = '<div class="notification-row">Loading notifications...<small>Local API</small></div>';
  renderLoading('notifications-content', 2);
  let data;
  try {
    data = await fetchJSON('/api/notifications');
  } catch (error) {
    const badge = document.getElementById('notification-badge');
    if (badge) badge.hidden = true;
    if (popover) popover.innerHTML = `<div class="notification-row">${esc(error.message)}<small>Unavailable</small></div>`;
    renderError('notifications-content', error);
    return;
  }
  const notifications = Array.isArray(data) ? data : [];
  const badge = document.getElementById('notification-badge');
  if (badge) {
    badge.hidden = notifications.length === 0;
    badge.textContent = String(notifications.length);
  }
  if (popover) {
    popover.innerHTML = notifications.length
      ? notifications.slice(0, 5).map((item) => `
          <div class="notification-row">
            ${esc(item.message ?? item.title ?? JSON.stringify(item))}
            <small>${esc(item.severity ?? item.level ?? 'info')}${item.timestamp || item.created_at ? ` - ${formatTime(item.timestamp || item.created_at)}` : ''}</small>
          </div>
        `).join('')
      : '<div class="notification-row">No notifications returned by /api/notifications.<small>Local API</small></div>';
  }
  const rows = genericRecordRows(notifications);
  const target = document.getElementById('notifications-content');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(
    ['Record', 'Fields returned by /api/notifications'],
    rows,
    'No notifications',
    'The local API returned an empty process-local notification list.',
  );
}

async function loadObservability() {
  await Promise.allSettled([
    refreshStatus(),
    loadAnalytics(),
    loadCost(),
    loadDiagnostics(),
    loadIntegrationHealth(),
    loadAuditSummary(),
    loadAuditLogs(),
    loadNotifications(),
  ]);
}

async function loadSystemHealth() {
  await Promise.allSettled([refreshStatus(), loadDiagnostics()]);
}

/* ---------- Credentials ---------- */

async function loadCredentials() {
  renderLoading('credentials-content', 3);
  let connectors;
  try {
    connectors = await fetchJSON('/api/connectors');
  } catch (error) {
    renderError('credentials-content', error);
    return;
  }
  const refs = [...new Set(
    (Array.isArray(connectors) ? connectors : [])
      .map((connector) => connector && connector.credential_ref)
      .filter((ref) => typeof ref === 'string' && ref.trim()),
  )];
  if (!refs.length) {
    renderEmpty(
      'credentials-content',
      'No credential references found',
      'Registered connectors do not declare credential_ref values. Store secrets with modelbridge credential store and reference them from connector configuration.',
    );
    return;
  }
  const results = await Promise.allSettled(
    refs.map((ref) => fetchJSON(`/api/integrations/credential-metadata/${encodeURIComponent(ref)}`)),
  );
  const rows = refs.map((ref, index) => {
    const result = results[index];
    if (result.status !== 'fulfilled') {
      return `
        <tr>
          <td><code>${esc(ref)}</code></td>
          <td><span class="badge badge-danger">unavailable</span></td>
          <td colspan="3" class="muted">${esc(result.reason && result.reason.message ? result.reason.message : 'Metadata unavailable')}</td>
        </tr>
      `;
    }
    const meta = result.value || {};
    return `
      <tr>
        <td><code>${esc(ref)}</code></td>
        <td>${esc(meta.purpose ?? 'not reported')}</td>
        <td>${meta.created_at ? formatTime(meta.created_at) : '<span class="muted">not reported</span>'}</td>
        <td>${meta.rotated_at ? formatTime(meta.rotated_at) : '<span class="muted">not rotated</span>'}</td>
        <td>${meta.last_used_at ? formatTime(meta.last_used_at) : '<span class="muted">never used</span>'}</td>
      </tr>
    `;
  });
  const target = document.getElementById('credentials-content');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(
    ['Credential reference', 'Purpose', 'Created', 'Rotated', 'Last used'],
    rows,
    'No credential metadata returned',
    'Credentials are managed through modelbridge credential store.',
  );
}

/* ---------- Approvals & switch preview ---------- */

async function loadApprovalAudit() {
  renderLoading('approvals-audit', 2);
  let records;
  try {
    records = await fetchJSON('/api/audits');
  } catch (error) {
    renderError('approvals-audit', error);
    return;
  }
  const approvalRecords = (Array.isArray(records) ? records : []).filter(isApprovalAudit);
  const rows = approvalRecords.map((record) => `
    <tr>
      <td>${record.created_at ? formatTime(record.created_at) : '<span class="muted">not reported</span>'}</td>
      <td><strong>${esc(record.action ?? '-')}</strong></td>
      <td>${esc(record.actor ?? 'not recorded')}</td>
      <td>${esc(record.target_type ?? '-')}${record.target_id ? ` <span class="muted">${esc(record.target_id)}</span>` : ''}</td>
    </tr>
  `);
  const target = document.getElementById('approvals-audit');
  target.setAttribute('aria-busy', 'false');
  target.innerHTML = tableMarkup(
    ['Time', 'Action', 'Actor', 'Target'],
    rows,
    'No approval-related audit records',
    'Records appear after switch approvals are logged by the backend.',
  );
}

function renderSwitchResult(result, mode = 'approve') {
  const data = result || {};
  const outcome = data.outcome || {};
  const outcomeName = String(outcome.outcome ?? 'unknown');
  const outcomeLower = outcomeName.toLowerCase();
  const phase = outcome.phase_reached || outcome.phase;
  const message = outcome.message ? esc(outcome.message) : '';
  let html = `<p><strong>Outcome:</strong> ${statusBadge(outcomeName)}</p>`;
  if (phase) html += `<p><strong>Phase reached:</strong> ${esc(phase)}</p>`;
  if (message) html += `<p><strong>Message:</strong> ${message}</p>`;
  if (Array.isArray(outcome.diagnostics) && outcome.diagnostics.length) {
    html += `<p><strong>Diagnostics:</strong></p><pre class="switch-assessment">${esc(outcome.diagnostics.join('\n'))}</pre>`;
  }
  if (outcome.rollback_attempted) {
    html += `<p><strong>Rollback:</strong> attempted (${outcome.rollback_succeeded === true ? 'succeeded' : 'did not succeed'})</p>`;
  }
  if (outcome.user_action_required) {
    html += '<p><strong>User action required:</strong> the outcome message explains what still needs manual attention.</p>';
  }
  [['Pre-validation', data.pre_validation], ['Post-validation', data.post_validation], ['Verification', data.verification]].forEach(([label, value]) => {
    if (value !== undefined && value !== null) {
      html += `<p><strong>${label}:</strong></p><pre class="switch-assessment">${esc(JSON.stringify(value, null, 2))}</pre>`;
    }
  });
  if (data.plan) {
    html += `<p><strong>Plan:</strong></p><pre class="switch-assessment">${esc(JSON.stringify(data.plan, null, 2))}</pre>`;
  }
  if (data.assessment) {
    html += `<p><strong>Assessment:</strong></p><pre class="switch-assessment">${esc(JSON.stringify(data.assessment, null, 2))}</pre>`;
  }
  const target = document.getElementById('switch-result');
  target.innerHTML = `<div class="result-panel">${html}</div>`;
  if (mode === 'preview') return outcomeLower === 'dry_run' || outcomeLower === 'success';
  return outcomeLower === 'success';
}

function populateSwitchModels() {
  const providerSelect = document.getElementById('switch-provider');
  const modelSelect = document.getElementById('switch-model');
  if (!providerSelect || !modelSelect) return;
  const providerId = providerSelect.value;
  const allModels = Array.isArray(state.switchModels) ? state.switchModels : [];
  const filtered = providerId
    ? allModels.filter((model) => model && String(model.owned_by) === providerId)
    : allModels;
  const previous = modelSelect.value;
  modelSelect.innerHTML = '<option value="">Select model</option>' + filtered.map((model) => `
    <option value="${esc(String(model.id))}">${esc(String(model.display_name || model.id))}</option>
  `).join('');
  if (previous && filtered.some((model) => String(model.id) === previous)) {
    modelSelect.value = previous;
  }
}

async function loadSwitchCard() {
  const resultArea = document.getElementById('switch-result');
  const approve = document.getElementById('switch-approve');
  if (approve) approve.disabled = true;
  if (resultArea) resultArea.innerHTML = '';
  let providers;
  let models;
  let platforms;
  try {
    [providers, models, platforms] = await Promise.all([
      fetchJSON('/api/providers'),
      fetchJSON('/api/models'),
      fetchJSON('/api/platforms'),
    ]);
  } catch (error) {
    renderError('switch-result', error, 'The switch preview needs a running local API.');
    return;
  }
  const providerList = Array.isArray(providers) ? providers : [];
  const platformList = Array.isArray(platforms) ? platforms : [];
  state.switchModels = Array.isArray(models) ? models : ((models && models.data) || []);
  const providerSelect = document.getElementById('switch-provider');
  const platformSelect = document.getElementById('switch-platform');
  if (providerSelect) {
    const previous = providerSelect.value;
    providerSelect.innerHTML = '<option value="">Select provider</option>' + providerList.map((provider) => `
      <option value="${esc(String(provider.provider_id ?? provider.id ?? ''))}">${esc(String(provider.display_name || provider.provider_id || provider.id || ''))}</option>
    `).join('');
    if (previous && providerList.some((provider) => String(provider.provider_id ?? provider.id ?? '') === previous)) {
      providerSelect.value = previous;
    }
    providerSelect.onchange = populateSwitchModels;
  }
  if (platformSelect) {
    const previous = platformSelect.value;
    platformSelect.innerHTML = '<option value="">Select platform</option>' + platformList.map((platform) => `
      <option value="${esc(String(platform.platform_id ?? platform.id ?? ''))}">${esc(String(platform.display_name || platform.platform_id || platform.id || ''))}</option>
    `).join('');
    if (previous && platformList.some((platform) => String(platform.platform_id ?? platform.id ?? '') === previous)) {
      platformSelect.value = previous;
    }
  }
  populateSwitchModels();
}

async function previewSwitch() {
  const provider = document.getElementById('switch-provider').value;
  const model = document.getElementById('switch-model').value;
  const platform = document.getElementById('switch-platform').value;
  const resultArea = document.getElementById('switch-result');
  const approve = document.getElementById('switch-approve');
  approve.disabled = true;
  if (!provider || !model || !platform) {
    resultArea.innerHTML = '<div class="error-state" role="alert"><strong>Selection required</strong><span>Select a provider, model, and platform before previewing.</span></div>';
    return;
  }
  resultArea.innerHTML = '<p class="muted small">Previewing change through the transaction engine...</p>';
  try {
    const url = `/api/switch/preview?provider=${encodeURIComponent(provider)}&model=${encodeURIComponent(model)}&platform=${encodeURIComponent(platform)}`;
    const result = await fetchJSON(url);
    const success = renderSwitchResult(result, 'preview');
    approve.disabled = !success;
    if (success) showToast('Preview completed. Review the dry-run outcome before approving.', 'success');
  } catch (error) {
    approve.disabled = true;
    renderError('switch-result', error, 'Preview failed. Verify the selections and local API.');
  }
}

async function approveSwitch() {
  const provider = document.getElementById('switch-provider').value;
  const model = document.getElementById('switch-model').value;
  const platform = document.getElementById('switch-platform').value;
  const approve = document.getElementById('switch-approve');
  const resultArea = document.getElementById('switch-result');
  if (!provider || !model || !platform) {
    resultArea.innerHTML = '<div class="error-state" role="alert"><strong>Selection required</strong><span>Select a provider, model, and platform before approving.</span></div>';
    approve.disabled = true;
    return;
  }
  const confirmation = await confirmAction({
    title: 'Approve configuration switch?',
    message: `Apply the switch to provider "${provider}", model "${model}", and platform "${platform}" through /api/switch/approve? The transaction engine validates, backs up, applies, and audits the change.`,
    confirmLabel: 'Approve switch',
  });
  if (!confirmation.confirmed) return;
  approve.disabled = true;
  approve.textContent = 'Applying...';
  try {
    const result = await postJSON('/api/switch/approve', { provider, model, platform });
    const success = renderSwitchResult(result, 'approve');
    approve.disabled = true;
    showToast(success ? 'Configuration switch applied.' : 'Configuration switch did not complete successfully.', success ? 'success' : 'warning');
  } catch (error) {
    renderError('switch-result', error, 'Apply failed. The transaction engine may have rejected the change.');
    approve.disabled = false;
    showToast(error.message, 'error');
  } finally {
    approve.textContent = 'Approve change';
  }
}

async function loadApprovals() {
  await Promise.allSettled([loadSwitchCard(), loadApprovalAudit()]);
}

/* ---------- Billing ---------- */

async function loadBillingTenants() {
  renderLoading('billing-tenants-content', 2);
  try {
    const tenants = await fetchJSON('/api/tenants');
    const list = Array.isArray(tenants) ? tenants : [];
    state.tenants = list;
    const rows = list.map((tenant) => `
      <tr>
        <td><strong>${esc(tenant.name ?? '-')}</strong><div class="muted small">${esc(tenant.id ?? '-')}</div></td>
        <td>${esc(tenant.slug ?? '-')}</td>
        <td>${statusBadge(tenant.plan ?? 'unknown')}</td>
        <td>${statusBadge(tenant.status ?? 'unknown')}</td>
      </tr>
    `);
    const target = document.getElementById('billing-tenants-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Tenant', 'Slug', 'Plan', 'Status'],
      rows,
      'No tenants yet',
      'Create tenants from Workspaces to see plan assignments here.',
    );
  } catch (error) {
    renderError('billing-tenants-content', error);
  }
}

async function loadBilling() {
  await Promise.allSettled([loadAnalytics(), loadCost(), loadBillingTenants()]);
}

/* ---------- Security ---------- */

async function loadSecurity() {
  await Promise.allSettled([refreshStatus(), loadProviders(), loadDiagnostics(), loadAuditSummary()]);
  try {
    const permissions = await fetchJSON('/api/permissions');
    const count = Array.isArray(permissions) ? permissions.length : 0;
    setText('security-permissions', `${count} record${count === 1 ? '' : 's'}`);
  } catch {
    setText('security-permissions', 'Unavailable');
  }
}

/* ---------- Context engine ---------- */

async function loadContextPackages() {
  renderLoading('context-packages-content', 2);
  try {
    const data = await fetchJSON('/api/context/packages');
    const records = Array.isArray(data) ? data : [];
    const rows = records.map((item) => `
      <tr>
        <td><strong>${esc(item.package_id ?? '-')}</strong></td>
        <td>${esc(item.source ?? '-')}</td>
        <td>${esc(item.source_type ?? '-')}</td>
        <td>${item.created_at ? formatTime(item.created_at) : '<span class="muted">not reported</span>'}</td>
      </tr>
    `);
    const target = document.getElementById('context-packages-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(['Package ID', 'Source', 'Source type', 'Created'], rows, 'No context packages yet', 'The local API returned an empty process-local list.');
  } catch (error) {
    renderError('context-packages-content', error);
  }
}

async function loadContextTransfers() {
  renderLoading('transfers-content', 2);
  try {
    const data = await fetchJSON('/api/context/transfers');
    const records = Array.isArray(data) ? data : [];
    const rows = records.map((item) => `
      <tr>
        <td><strong>${esc(item.transfer_id ?? '-')}</strong></td>
        <td>${esc(item.source_agent ?? '-')}</td>
        <td>${esc(item.destination_agent ?? '-')}</td>
        <td>${statusBadge(item.status ?? 'unknown')}</td>
        <td>${item.created_at ? formatTime(item.created_at) : '<span class="muted">not reported</span>'}</td>
      </tr>
    `);
    const target = document.getElementById('transfers-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(['Transfer ID', 'Source agent', 'Destination agent', 'Status', 'Created'], rows, 'No transfers yet', 'The local API returned an empty process-local list.');
  } catch (error) {
    renderError('transfers-content', error);
  }
}

async function loadArchives() {
  renderLoading('archives-content', 2);
  try {
    const data = await fetchJSON('/api/context/archives');
    const records = Array.isArray(data) ? data : [];
    const target = document.getElementById('archives-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Record', 'Fields returned by /api/context/archives'],
      genericRecordRows(records),
      'No archives yet',
      'The local API exposes a read-only archive list with no write endpoint in this build.',
    );
  } catch (error) {
    renderError('archives-content', error);
  }
}

async function loadTransformations() {
  renderLoading('transformations-content', 2);
  try {
    const data = await fetchJSON('/api/context/transformations');
    const records = Array.isArray(data) ? data : [];
    const target = document.getElementById('transformations-content');
    target.setAttribute('aria-busy', 'false');
    target.innerHTML = tableMarkup(
      ['Record', 'Fields returned by /api/context/transformations'],
      genericRecordRows(records),
      'No transformation records yet',
      'The local API exposes a read-only transformation list with no write endpoint in this build.',
    );
  } catch (error) {
    renderError('transformations-content', error);
  }
}

/* ---------- Overview context layer ---------- */

async function loadOverviewContext() {
  const target = document.getElementById('overview-layer-context-content');
  if (target) {
    target.setAttribute('aria-busy', 'true');
    target.innerHTML = skeletonMarkup(2);
  }
  const endpoints = [
    ['packages', '/api/context/packages'],
    ['transfers', '/api/context/transfers'],
    ['archives', '/api/context/archives'],
    ['transformations', '/api/context/transformations'],
  ];
  const results = await Promise.allSettled(endpoints.map(([, path]) => fetchJSON(path)));
  const counts = {};
  let failures = 0;
  endpoints.forEach(([key], index) => {
    const result = results[index];
    if (result.status === 'fulfilled') {
      counts[key] = Array.isArray(result.value) ? result.value.length : 0;
    } else {
      counts[key] = null;
      failures += 1;
    }
  });
  state.overviewContext = counts;
  if (!target) return;
  target.setAttribute('aria-busy', 'false');
  const display = (value) => (value === null ? 'Unavailable' : value.toLocaleString());
  target.innerHTML = `
    <div class="layer-stat-grid">
      <div class="layer-stat"><span>Packages</span><strong>${display(counts.packages)}</strong></div>
      <div class="layer-stat"><span>Transfers</span><strong>${display(counts.transfers)}</strong></div>
      <div class="layer-stat"><span>Archives</span><strong>${display(counts.archives)}</strong></div>
      <div class="layer-stat"><span>Transformations</span><strong>${display(counts.transformations)}</strong></div>
    </div>
    <p class="muted small mt-8">${failures ? 'Some context endpoints could not be read. ' : ''}These process-local context lists are read-only in this build; no write endpoints are exposed by the local server.</p>
  `;
}

/* ---------- Local API card ---------- */

function loadApiCard() {
  const info = `
    <p><strong>Base URL:</strong> <code>${esc(API_BASE)}</code></p>
    <p class="muted small mt-8">OpenAI-compatible clients use <code>/v1/models</code> and <code>/v1/chat/completions</code>. Configuration switches remain CLI transactions: <code>modelbridge switch ...</code> previews, asks for approval, backs up, and rolls back through the existing transaction engine.</p>
    <div class="mt-16">${detailList([
      ['Status', '<code>/api/status</code>'],
      ['Models', '<code>/api/models</code>'],
      ['Providers &amp; platforms', '<code>/api/providers</code> &middot; <code>/api/platforms</code>'],
      ['Executions', '<code>/api/workflows</code> &middot; <code>/api/executions</code>'],
      ['Analytics', '<code>/api/analytics/metrics</code> &middot; <code>/api/analytics/cost</code>'],
      ['Diagnostics', '<code>/api/diagnostics</code> &middot; <code>/api/audit</code>'],
    ])}</div>
  `;
  const auth = `
    <p class="muted small">When the local API requires bearer authentication, connect a token in Settings &gt; API access. The token is sent only in the Authorization header for API requests from this page, stays in page memory, and is never written to browser storage.</p>
    <p class="muted small mt-8">The dashboard itself has no separate authentication and is intentionally loopback-only. Remote dashboard access is unsupported; non-loopback binds are rejected.</p>
    <div class="mt-16">${detailList([
      ['Token storage', 'Page memory only'],
      ['Header', '<code>Authorization: Bearer &lt;token&gt;</code>'],
      ['TOTP header', '<code>X-TOTP</code> when provided'],
      ['Credential API', 'Plaintext key upload endpoints are not used by this dashboard'],
    ])}</div>
  `;
  const infoTarget = document.getElementById('api-info-content');
  if (infoTarget) {
    infoTarget.setAttribute('aria-busy', 'false');
    infoTarget.innerHTML = info;
  }
  const authTarget = document.getElementById('api-content');
  if (authTarget) authTarget.innerHTML = auth;
  const settingsInfo = document.getElementById('settings-api-info');
  if (settingsInfo) {
    settingsInfo.innerHTML = `<p class="muted small"><strong>Base URL:</strong> <code>${esc(API_BASE)}</code></p><p class="muted small mt-8">OpenAI-compatible surface: <code>/v1/models</code> and <code>/v1/chat/completions</code>.</p>`;
  }
}

/* ---------- Delegated dynamic actions ---------- */

function handleDelegatedAction(event) {
  const trigger = event.target.closest('[data-action]');
  if (!trigger) return;
  const action = trigger.dataset.action;
  const id = trigger.dataset.id || '';
  if (action === 'toggle-integration') {
    event.preventDefault();
    toggleIntegration(id, trigger.dataset.enabled === 'true');
  } else if (action === 'connector-health') {
    event.preventDefault();
    runConnectorHealth(id);
  } else if (action === 'transition-execution') {
    event.preventDefault();
    transitionExecution(id, trigger.dataset.status || '');
  } else if (action === 'pause-execution') {
    event.preventDefault();
    pauseExecution(id);
  } else if (action === 'resume-execution') {
    event.preventDefault();
    resumeExecution(id);
  }
}
