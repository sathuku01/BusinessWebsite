document.addEventListener('DOMContentLoaded', function() {
  const gallery = document.querySelector('.product-gallery');
  if (!gallery) return;
  
  const images = gallery.querySelectorAll('.gallery-image');
  const dots = gallery.querySelectorAll('.dot');
  const controls = gallery.querySelector('.gallery-controls');
  
  function showImage(index) {
    images.forEach((img, i) => img.classList.toggle('hidden', i !== index));
    dots.forEach((dot, i) => dot.classList.toggle('active', i === index));
    gallery.dataset.current = index;
  }
  
  function nextImage() {
    let idx = parseInt(gallery.dataset.current || 0);
    idx = (idx + 1) % images.length;
    showImage(idx);
  }
  
  function prevImage() {
    let idx = parseInt(gallery.dataset.current || 0);
    idx = (idx - 1 + images.length) % images.length;
    showImage(idx);
  }
  
  function goToImage(idx) {
    showImage(idx);
  }
  
  // Event delegation for gallery controls
  if (controls) {
    controls.addEventListener('click', (e) => {
      const btn = e.target.closest('.gallery-nav');
      const dot = e.target.closest('.dot');
      
      if (btn) {
        const action = btn.dataset.action;
        if (action === 'next') nextImage();
        else if (action === 'prev') prevImage();
      } else if (dot) {
        const idx = parseInt(dot.dataset.index, 10);
        if (!isNaN(idx)) goToImage(idx);
      }
    });
    
    // Keyboard navigation for gallery controls
    controls.addEventListener('keydown', (e) => {
      const btn = e.target.closest('.gallery-nav');
      const dot = e.target.closest('.dot');
      
      if (btn || dot) {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          if (btn) {
            const action = btn.dataset.action;
            if (action === 'next') nextImage();
            else if (action === 'prev') prevImage();
          } else if (dot) {
            const idx = parseInt(dot.dataset.index, 10);
            if (!isNaN(idx)) goToImage(idx);
          }
        }
      }
      
      // Arrow key navigation
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        nextImage();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        prevImage();
      }
    });
  }
  
  // Make gallery controls focusable for keyboard access
  if (controls) {
    controls.querySelectorAll('.gallery-nav, .dot').forEach(el => {
      el.setAttribute('tabindex', '0');
      el.setAttribute('role', 'button');
      el.setAttribute('aria-label', el.classList.contains('prev-btn') ? 'Previous image' : 
                                  el.classList.contains('next-btn') ? 'Next image' : 
                                  `Go to image ${parseInt(el.dataset.index, 10) + 1}`);
    });
  }
  
  // Touch swipe support
  let startX = 0;
  gallery.addEventListener('touchstart', e => { startX = e.touches[0].clientX; });
  gallery.addEventListener('touchend', e => {
    const endX = e.changedTouches[0].clientX;
    const diff = startX - endX;
    if (Math.abs(diff) > 50) {
      diff > 0 ? nextImage() : prevImage();
    }
  });
});
