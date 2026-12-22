/* Custom desktop cursor: red dot + trailing ring that enlarges and inverts
   over links, buttons and product cards. Disabled on touch devices and for
   users who prefer reduced motion. */
(function () {
  var finePointer = window.matchMedia('(pointer: fine)').matches;
  var reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!finePointer || reducedMotion) return;

  var dot = document.querySelector('.cursor-dot');
  var ring = document.querySelector('.cursor-ring');
  if (!dot || !ring) return;

  var interactiveSelector = 'a, button, .btn, .product-card, .gallery-nav, .dot, .nav-link, [role="button"], summary, label';
  var textSelector = 'input, textarea, select, [contenteditable="true"]';

  document.documentElement.classList.add('cursor-ready');

  var mouseX = -100;
  var mouseY = -100;
  var ringX = -100;
  var ringY = -100;
  var visible = false;

  function render() {
    dot.style.transform = 'translate3d(' + mouseX + 'px, ' + mouseY + 'px, 0)';
    ring.style.transform = 'translate3d(' + ringX + 'px, ' + ringY + 'px, 0)';
  }

  function tick() {
    ringX += (mouseX - ringX) * 0.18;
    ringY += (mouseY - ringY) * 0.18;
    render();
    window.requestAnimationFrame(tick);
  }

  document.addEventListener('mousemove', function (event) {
    mouseX = event.clientX;
    mouseY = event.clientY;
    if (!visible) {
      visible = true;
      ringX = mouseX;
      ringY = mouseY;
      dot.classList.remove('is-hidden');
      ring.classList.remove('is-hidden');
    }
  });

  document.addEventListener('mouseover', function (event) {
    var target = event.target;
    if (!(target instanceof Element)) return;

    var overText = target.closest(textSelector);
    var overInteractive = target.closest(interactiveSelector);

    dot.classList.toggle('is-hidden', Boolean(overText));
    ring.classList.toggle('is-hidden', Boolean(overText));
    dot.classList.toggle('is-active', !overText && Boolean(overInteractive));
    ring.classList.toggle('is-active', !overText && Boolean(overInteractive));
  });

  document.addEventListener('mouseleave', function () {
    visible = false;
    dot.classList.add('is-hidden');
    ring.classList.add('is-hidden');
  });

  render();
  window.requestAnimationFrame(tick);
})();
