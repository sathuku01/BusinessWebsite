/* Password visibility toggles (widget-generated and hand-written). */
(function () {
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

  document.querySelectorAll('.password-toggle').forEach(function (button) {
    var targetId = button.getAttribute('data-target');
    if (!targetId) return;
    button.addEventListener('click', function (e) {
      e.preventDefault();
      togglePassword(document.getElementById(targetId), button);
    });
  });
})();
