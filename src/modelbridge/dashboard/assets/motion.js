/* ---------- Motion micro-interactions ---------- */

/* Mouse spotlight (Pattern 6) */
const spotlight = document.getElementById('mouse-spotlight');
if (spotlight) {
  document.addEventListener('mousemove', (e) => {
    spotlight.style.left = (e.clientX - 100) + 'px';
    spotlight.style.top = (e.clientY - 100) + 'px';
    spotlight.style.width = '200px';
    spotlight.style.height = '200px';
  });
  document.addEventListener('mouseleave', () => {
    spotlight.style.width = '0';
    spotlight.style.height = '0';
  });
}

/* Magnetic buttons (Pattern 5) */
document.querySelectorAll('.magnetic, .btn').forEach((btn) => {
  btn.addEventListener('mousemove', (e) => {
    const rect = btn.getBoundingClientRect();
    const x = e.clientX - rect.left - rect.width / 2;
    const y = e.clientY - rect.top - rect.height / 2;
    btn.style.transform = `translate(${x * 0.3}px, ${y * 0.3}px)`;
  });
  btn.addEventListener('mouseleave', () => {
    btn.style.transform = 'translate(0, 0)';
  });
});

/* Animated number counter (Pattern 3) */
function animateCounter(element, target, duration = 1000) {
  const startTime = performance.now();
  function update(now) {
    const elapsed = now - startTime;
    const progress = Math.min(elapsed / duration, 1);
    const eased = Math.min(1, -(Math.pow(2, -10 * progress)) * Math.sin((progress - 0.05) * 10 * Math.PI) + 1);
    const value = Math.floor(eased * target);
    element.textContent = value.toLocaleString();
    if (progress < 1) {
      requestAnimationFrame(update);
    }
  }
  requestAnimationFrame(update);
}

/* Animate metric counters when route changes */
function animateCounters() {
  document.querySelectorAll('.metric-value').forEach((el) => {
    if (el.dataset.animated) return;
    const text = el.textContent.trim();
    const num = parseInt(text.replace(/,/g, ''), 10);
    if (!isNaN(num) && num > 0 && text !== '—') {
      el.dataset.animated = '1';
      el.textContent = '0';
      animateCounter(el, num, 1200);
    }
  });
}

/* Hook counter animation into route changes */
const _originalShowRoute = showRoute;
showRoute = function(route) {
  _originalShowRoute(route);
  setTimeout(animateCounters, 400);
};

/* Tab highlight slide (Pattern 2) */
document.querySelectorAll('.tab-strip').forEach((strip) => {
  const tabs = strip.querySelectorAll('button');
  const highlight = document.createElement('span');
  highlight.style.position = 'absolute';
  highlight.style.height = '100%';
  highlight.style.background = 'rgba(232,163,61,0.2)';
  highlight.style.transition = 'all 0.3s cubic-bezier(.16,1,.3,1)';
  highlight.style.pointerEvents = 'none';
  strip.appendChild(highlight);
  function updateHighlight() {
    const active = strip.querySelector('.active');
    if (active && strip.contains(active)) {
      highlight.style.width = active.offsetWidth + 'px';
      highlight.style.height = active.offsetHeight + 'px';
      highlight.style.left = active.offsetLeft + 'px';
      highlight.style.top = active.offsetTop + 'px';
    }
  }
  tabs.forEach((tab) => {
    tab.addEventListener('click', () => updateHighlight());
  });
  updateHighlight();
});

/* Expanding card hover effects (Pattern 4) */
document.querySelectorAll('.card, .metric').forEach((el) => {
  el.addEventListener('mouseenter', () => {
    el.style.transform = 'translateY(-4px) scale(1.01)';
    el.style.boxShadow = '0 20px 40px -20px rgba(0,0,0,0.6)';
  });
  el.addEventListener('mouseleave', () => {
    el.style.transform = '';
    el.style.boxShadow = '';
  });
});
