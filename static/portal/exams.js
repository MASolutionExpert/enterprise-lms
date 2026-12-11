(() => {
  const clock = document.querySelector('[data-exam-clock]');
  if (clock) {
    const remaining = Date.parse(clock.dataset.deadline) - Date.parse(clock.dataset.serverNow);
    const started = performance.now();
    const tick = () => {
      const seconds = Math.max(0, Math.ceil((remaining - (performance.now() - started)) / 1000));
      clock.querySelector('strong').textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
      if (!seconds) {
        window.location.reload();
      } else {
        window.setTimeout(tick, 1000);
      }
    };
    tick();
  }
  const form = document.getElementById('exam-answer-form');
  if (!form) return;
  const status = document.getElementById('exam-save-status');
  let dirty = false;
  let running = null;
  let blocked = false;
  let timer;
  const payload = () => {
    const answers = {};
    for (const input of form.querySelectorAll('input[name^="q_"]')) {
      const hex = input.name.slice(2);
      const id = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
      answers[id] ||= [];
      if (input.checked) answers[id].push(input.value);
    }
    return {revision: Number(form.elements.revision.value), answers};
  };
  const save = async () => {
    if (running) return running;
    if (!dirty || blocked) return !blocked;
    running = (async () => {
      while (dirty && !blocked) {
        dirty = false;
        status.textContent = 'در حال ذخیره روی سرور…';
        try {
          const response = await fetch(form.dataset.autosaveUrl, {
            method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value},
            body: JSON.stringify(payload())
          });
          const data = await response.json();
          if (!response.ok) {
            dirty = true;
            blocked = response.status === 409 || response.status === 410 || response.status === 403;
            status.textContent = response.status === 409 ? 'پاسخ‌ها در صفحه دیگری تغییر کرده‌اند؛ این صفحه را نگه دارید و پاسخ‌های سرور را بارگذاری کنید.' : 'ذخیره تأیید نشد؛ اتصال، زمان یا ورود خود را بررسی کنید. این صفحه را نبندید.';
            return false;
          }
          form.elements.revision.value = data.revision;
          status.textContent = 'پاسخ‌ها روی سرور ذخیره شدند.';
        } catch (_) {
          dirty = true;
          status.textContent = 'شبکه قطع است؛ پاسخ‌ها هنوز ثبت نشده‌اند. صفحه را نبندید و دوباره تلاش کنید.';
          return false;
        }
      }
      return !blocked;
    })();
    try { return await running; } finally { running = null; }
  };
  form.addEventListener('change', () => {
    dirty = true;
    status.textContent = 'تغییر جدید هنوز ثبت نشده است…';
    window.clearTimeout(timer);
    timer = window.setTimeout(save, 500);
  });
  window.addEventListener('online', save);
  window.addEventListener('beforeunload', event => {
    if (dirty || running) { event.preventDefault(); event.returnValue = ''; }
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    window.clearTimeout(timer);
    if (await save()) HTMLFormElement.prototype.submit.call(form);
  });
})();
