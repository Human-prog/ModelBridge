(() => {
  document.querySelectorAll('[data-preview-form]').forEach((form) => {
    const status = form.querySelector('[data-preview-status]');
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!form.checkValidity()) {
        form.reportValidity();
        return;
      }
      const type = form.dataset.previewForm === 'waitlist' ? 'waitlist' : 'message';
      const email = (form.querySelector('input[type="email"]') || {}).value || '';
      const consent = form.querySelector('input[name="consent"]');

      if (type === 'waitlist') {
        if (!consent || !consent.checked) {
          if (status) status.textContent = 'Please confirm consent to receive updates.';
          return;
        }
        if (status) status.textContent = 'Saving…';
        try {
          const res = await fetch('https://modelbridge-api.modelbridgehq.workers.dev/waitlist', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email.trim(), consent: !!consent?.checked }),
          });
          if (!res.ok) throw new Error('HTTP ' + res.status);
          if (status) status.textContent = 'Thanks — your address is ready for the early-access list.';
        } catch (err) {
          if (status) status.textContent = 'Something went wrong. Try again.';
          console.error(err);
        }
        return;
      }

      if (type === 'unsubscribe') {
        if (status) status.textContent = 'Unsubscribing…';
        try {
          const res = await fetch('https://modelbridge-api.modelbridgehq.workers.dev/unsubscribe', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email.trim() }),
          });
          if (!res.ok) throw new Error('HTTP ' + res.status);
          if (status) status.textContent = "You're unsubscribed. We'll miss you.";
        } catch (err) {
          if (status) status.textContent = 'Something went wrong. Try again.';
          console.error(err);
        }
        return;
      }

      if (status) status.textContent = 'Thanks — this preview form is ready for a live delivery endpoint.';
    });
  });

  const scene = document.querySelector('.exploded-scene');
  const art = document.querySelector('#exploded-art');
  const progressLabel = document.querySelector('#scene-progress');
  const labels = [...document.querySelectorAll('[data-part-label]')];
  let frame = 0;

  if (!scene || !art) return;

  const updateScene = () => {
    frame = 0;
    const bounds = scene.getBoundingClientRect();
    const travel = Math.max(1, scene.offsetHeight - window.innerHeight);
    const progress = Math.min(1, Math.max(0, -bounds.top / travel));
    art.style.setProperty('--explode', progress.toFixed(3));
    if (progressLabel) progressLabel.textContent = `${String(Math.round(progress * 100)).padStart(2, '0')}—100`;
    const activeIndex = progress < .28 ? 0 : progress < .55 ? 1 : progress < .8 ? 2 : 3;
    labels.forEach((label, index) => label.classList.toggle('is-active', index === activeIndex));
  };

  const onScroll = () => {
    if (frame) return;
    frame = requestAnimationFrame(updateScene);
  };

  updateScene();
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll, { passive: true });
})();
