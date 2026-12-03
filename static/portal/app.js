const toggle = document.getElementById('menu-toggle');
if (toggle) {
  toggle.addEventListener('click', () => {
    const opened = document.body.classList.toggle('sidebar-open');
    toggle.setAttribute('aria-expanded', String(opened));
    toggle.setAttribute('aria-label', opened ? 'بستن منو' : 'بازکردن منو');
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      document.body.classList.remove('sidebar-open');
      toggle.setAttribute('aria-expanded', 'false');
      toggle.focus();
    }
  });
}
document.querySelectorAll('.nav-item').forEach((link) => {
  if (link.pathname === window.location.pathname) {
    link.classList.add('active');
    link.setAttribute('aria-current', 'page');
  }
});
