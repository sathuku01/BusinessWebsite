/* Shared storefront behaviour: navbar collapse and password visibility. */
(function () {
  // Close navbar on nav link click (mobile)
  document.querySelectorAll('#navbarMenu .nav-link').forEach(function (link) {
    link.addEventListener('click', function () {
      var navCollapse = document.getElementById('navbarMenu');
      if (navCollapse && navCollapse.classList.contains('show')) {
        var bsCollapse = bootstrap.Collapse.getInstance(navCollapse);
        if (bsCollapse) bsCollapse.hide();
      }
    });
  });

  // Close navbar when clicking outside
  document.addEventListener('click', function (e) {
    var navbar = document.querySelector('.navbar');
    var navCollapse = document.getElementById('navbarMenu');
    if (navbar && navCollapse && navCollapse.classList.contains('show')) {
      if (!navbar.contains(e.target)) {
        var bsCollapse = bootstrap.Collapse.getInstance(navCollapse);
        if (bsCollapse) bsCollapse.hide();
      }
    }
  });

  // Password visibility toggle
  function togglePassword(input, button) {
    if (!input || !button) return;

    var icon = button.querySelector('i');
    if (!icon) return;

    if (input.type === 'password') {
      input.type = 'text';
      icon.classList.remove('bi-eye');
      icon.classList.add('bi-eye-slash');
      button.setAttribute('aria-label', 'Hide password');
    } else {
      input.type = 'password';
      icon.classList.remove('bi-eye-slash');
      icon.classList.add('bi-eye');
      button.setAttribute('aria-label', 'Show password');
    }
  }

  document.querySelectorAll('.password-toggle:not([data-toggle-inline])').forEach(function (button) {
    var targetId = button.getAttribute('data-target');
    if (!targetId) return;
    button.addEventListener('click', function (e) {
      e.preventDefault();
      togglePassword(document.getElementById(targetId), button);
    });
  });

  // Confirm destructive actions without inline handlers
  document.querySelectorAll('[data-confirm]').forEach(function (el) {
    el.addEventListener('click', function (e) {
      if (!window.confirm(el.getAttribute('data-confirm'))) e.preventDefault();
    });
  });

  // Inputs that submit their form on change
  document.querySelectorAll('[data-auto-submit]').forEach(function (el) {
    el.addEventListener('change', function () {
      if (el.form) el.form.requestSubmit();
    });
  });
})();
