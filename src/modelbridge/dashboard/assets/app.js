/* Routing, global refresh orchestration, event wiring, and boot. */

function markRefreshed() {
  const target = document.getElementById('last-refreshed');
  if (target) target.textContent = `Last refreshed ${new Date().toLocaleTimeString()}`;
}

async function loadOverview() {
  renderOverviewAwaiting();
  await Promise.allSettled([
    refreshStatus(),
    loadAnalytics(),
    loadProviders(),
    loadModels(),
    loadAgents(),
    loadAuditSummary(),
    loadPermissions(),
    loadOverviewContext(),
  ]);
}

async function loadSettingsRoute() {
  applyPreferences();
  await Promise.allSettled([refreshStatus(), loadApiCard()]);
}

function loadRoute(key) {
  switch (key) {
    case 'overview':
      return loadOverview();
    case 'workspaces':
      return loadWorkspacesSection();
    case 'workforce':
    case 'agents':
      return loadWorkforce();
    case 'models':
    case 'providers':
    case 'platforms':
      return loadRouting();
    case 'integrations':
      return loadIntegrations();
    case 'permissions':
      return loadPermissions();
    case 'executions':
    case 'workflows':
      return loadExecutionCenter();
    case 'observability':
    case 'activity':
    case 'analytics':
      return loadObservability();
    case 'credentials':
      return loadCredentials();
    case 'approvals':
    case 'connections':
      return loadApprovals();
    case 'billing':
      return loadBilling();
    case 'settings':
      return loadSettingsRoute();
    case 'security':
      return loadSecurity();
    case 'system-health':
      return loadSystemHealth();
    case 'audit-logs':
      return Promise.allSettled([loadAuditLogs(), loadAuditSummary()]);
    case 'capabilities':
      return loadCapabilities();
    case 'api':
      loadApiCard();
      return Promise.resolve();
    case 'notifications':
      return loadNotifications();
    case 'context-packages':
    case 'context':
      return loadContextPackages();
    case 'transfers':
      return loadContextTransfers();
    case 'archives':
      return loadArchives();
    case 'transformations':
      return loadTransformations();
    default:
      return loadOverview();
  }
}

function showRoute(route) {
  const requested = String(route || '').replace(/^#/, '');
  const key = ROUTE_META[requested] ? requested : 'overview';
  const plannedRoutes = [];
  const viewKey = plannedRoutes.includes(key) ? 'planned' : key;
  const domKey = LEGACY_ROUTE_VIEWS[viewKey] || viewKey;
  document.querySelectorAll('.route-view').forEach((view) => {
    view.hidden = view.id !== `route-${domKey}`;
  });
  const sectionKey = ROUTE_SECTIONS[key] || domKey;
  let exactNavMatch = null;
  document.querySelectorAll('.nav-link').forEach((link) => {
    const linkRoute = link.dataset.route;
    const inPrimaryGroup = Boolean(link.closest('.nav-primary') || link.closest('.nav-settings'));
    const active = linkRoute === key || linkRoute === domKey || (inPrimaryGroup && linkRoute === sectionKey);
    link.classList.toggle('active', active);
    if (active && (linkRoute === key || linkRoute === domKey)) exactNavMatch = link;
  });
  document.querySelectorAll('.nav-link').forEach((link) => {
    const marked = link === exactNavMatch || (!exactNavMatch && link.classList.contains('active'));
    if (marked) {
      link.setAttribute('aria-current', 'page');
    } else {
      link.removeAttribute('aria-current');
    }
  });
  const activeNavLink = document.querySelector('.sidebar .nav-link.active');
  const parentMore = activeNavLink ? activeNavLink.closest('details.nav-more') : null;
  if (parentMore) parentMore.open = true;
  document.querySelectorAll('.subnav-link').forEach((link) => {
    link.classList.remove('active');
    link.removeAttribute('aria-current');
  });
  document.querySelectorAll(`#route-${domKey} .subnav-link`).forEach((link) => {
    const active = link.dataset.route === key || link.dataset.route === domKey;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
  });
  closePopovers();
  closeMobileSidebar();
  const meta = ROUTE_META[key] || ROUTE_META.overview;
  const title = document.getElementById('page-title');
  const subtitle = document.getElementById('page-subtitle');
  if (title) title.textContent = meta[0];
  if (subtitle) subtitle.textContent = meta[1];
  const loadPromise = loadRoute(key);
  Promise.resolve(loadPromise).finally(markRefreshed);
  if (window.location.hash !== `#${key}`) {
    history.replaceState(null, '', `#${key}`);
  }
  if (window.matchMedia && window.matchMedia('(max-width: 960px)').matches) {
    const content = document.getElementById('main-content');
    if (content) content.focus({ preventScroll: true });
  }
}

let refreshInProgress = false;

async function refreshAll(announce = false) {
  if (refreshInProgress) {
    if (announce) showToast('A refresh is already in progress.', 'warning');
    return;
  }
  refreshInProgress = true;
  try {
    await Promise.allSettled([
      refreshStatus(),
      loadAnalytics(),
      loadCost(),
      loadModels(),
      loadProviders(),
      loadPlatforms(),
      loadAgents(),
      loadDiagnostics(),
      loadIntegrationHealth(),
      loadAuditSummary(),
      loadNotifications(),
      loadWorkspacesSection(),
      loadExecutionCenter(),
      loadIntegrations(),
      loadPermissions(),
      loadOverviewContext(),
      loadCredentials(),
      loadSwitchCard(),
      loadApprovalAudit(),
      loadBillingTenants(),
    ]);
    markRefreshed();
    if (announce) showToast('Dashboard data refreshed.', 'success');
  } finally {
    refreshInProgress = false;
  }
}

/* ---------- Global event wiring ---------- */

function wireEvents() {
  document.addEventListener('click', (event) => {
    const actionTrigger = event.target.closest('[data-action]');
    if (actionTrigger) {
      handleDelegatedAction(event);
      return;
    }
    const navLink = event.target.closest('.nav-link');
    if (navLink) {
      closeMobileSidebar();
      const route = navLink.dataset.route;
      if (route && window.location.hash === `#${route}`) {
        event.preventDefault();
        showRoute(route);
      }
      return;
    }
    if (!event.target.closest('.topbar-actions')) {
      closePopovers();
    }
  });

  document.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      const palette = document.getElementById('command-palette');
      if (palette && !palette.hidden) {
        const input = document.getElementById('command-input');
        if (input) input.focus();
      } else {
        openCommandPalette();
      }
      return;
    }
    if (event.key === 'Escape') {
      closeCommandPalette();
      closePopovers();
      closeMobileSidebar();
      return;
    }
    const tab = event.target.closest('[data-settings-tab]');
    if (tab && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
      const tabs = [...document.querySelectorAll('[data-settings-tab]')];
      if (!tabs.length) return;
      event.preventDefault();
      const currentIndex = tabs.indexOf(tab);
      let nextIndex = currentIndex;
      if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
      if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % tabs.length;
      if (event.key === 'Home') nextIndex = 0;
      if (event.key === 'End') nextIndex = tabs.length - 1;
      const nextTab = tabs[nextIndex];
      showSettingsTab(nextTab.dataset.settingsTab);
      nextTab.focus();
    }
    const overviewTab = event.target.closest('[data-overview-layer]');
    if (overviewTab && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
      const tabs = [...document.querySelectorAll('[data-overview-layer]')];
      if (!tabs.length) return;
      event.preventDefault();
      const currentIndex = tabs.indexOf(overviewTab);
      let nextIndex = currentIndex;
      if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
      if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % tabs.length;
      if (event.key === 'Home') nextIndex = 0;
      if (event.key === 'End') nextIndex = tabs.length - 1;
      const nextTab = tabs[nextIndex];
      showOverviewLayer(nextTab.dataset.overviewLayer);
      nextTab.focus();
    }
  });

  window.addEventListener('hashchange', () => {
    showRoute(window.location.hash.slice(1));
  });

  const confirmDialog = document.getElementById('confirm-dialog');
  if (confirmDialog) {
    confirmDialog.addEventListener('click', (event) => {
      if (event.target === confirmDialog) {
        finishConfirm({ confirmed: false, value: '' });
      }
    });
  }
}

/* ---------- Boot ---------- */

function boot() {
  configureSettings();
  configureRefreshTimer();
  wireEvents();
  loadNotifications();
  showRoute(window.location.hash.slice(1) || 'overview');
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot);
} else {
  boot();
}
