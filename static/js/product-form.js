  const dropZone = document.getElementById('dropZone');
  const imageInput = document.getElementById('imageInput');
  const previews = document.getElementById('imagePreviews');

  dropZone.addEventListener('click', () => imageInput.click());

  dropZone.addEventListener('dragover', e => {
    e.preventDefault();
    dropZone.classList.add('is-dragover');
  });

  dropZone.addEventListener('dragleave', () => dropZone.classList.remove('is-dragover'));

  dropZone.addEventListener('drop', e => {
    e.preventDefault();
    dropZone.classList.remove('is-dragover');
    handleFiles(e.dataTransfer.files);
  });

  imageInput.addEventListener('change', () => handleFiles(imageInput.files));

  function handleFiles(files) {
    const fileArray = Array.from(files);
    fileArray.forEach((file, i) => {
      const reader = new FileReader();
      reader.onload = e => {
        const col = document.createElement('div');
        col.className = 'col-4 col-md-3 preview-item';
        col.innerHTML = '<div style="border-radius:4px;overflow:hidden;border:1px solid #B81D38;"><img src="'+e.target.result+'" style="width:100%;aspect-ratio:1;object-fit:cover;"></div>';
        previews.appendChild(col);
      };
      reader.readAsDataURL(file);
    });
  }

  // Live preview of the product card
  const nameInput = document.getElementById('id_name');
  const priceInput = document.getElementById('id_price');
  const stockInput = document.getElementById('id_stock');
  const previewName = document.getElementById('previewName');
  const previewPrice = document.getElementById('previewPrice');
  const previewStock = document.getElementById('previewStock');

  function syncPreview() {
    if (nameInput && previewName) previewName.textContent = nameInput.value.trim() || 'Product name';
    if (priceInput && previewPrice) previewPrice.textContent = 'KSh ' + (priceInput.value || '0.00');
    if (stockInput && previewStock) {
      const stock = parseInt(stockInput.value || '0', 10);
      previewStock.textContent = stock > 0 ? stock + ' in stock' : 'Out of stock';
      previewStock.classList.toggle('is-out', !(stock > 0));
    }
  }

  [nameInput, priceInput, stockInput].forEach(input => {
    if (input) input.addEventListener('input', syncPreview);
  });
  syncPreview();

  // Dirty state, unsaved-changes guard and keyboard shortcuts
  const productForm = document.querySelector('.product-form-page form');
  const actionBar = document.querySelector('.product-form-actions');
  const cancelUrl = productForm.dataset.cancelUrl;

  if (productForm && actionBar) {
    const serialize = () => JSON.stringify(
      [...new FormData(productForm).entries()]
        .filter(([key]) => key !== 'csrfmiddlewaretoken')
        .map(([key, value]) => [key, typeof value === 'string' ? value : value.name])
    );
    const initial = serialize();
    let dirty = false;
    let submitting = false;

    const syncDirty = () => {
      dirty = serialize() !== initial;
      actionBar.classList.toggle('is-dirty', dirty);
    };

    productForm.addEventListener('input', syncDirty);
    productForm.addEventListener('change', syncDirty);
    productForm.addEventListener('submit', () => { submitting = true; });

    window.addEventListener('beforeunload', e => {
      if (!dirty || submitting) return;
      e.preventDefault();
      e.returnValue = '';
    });

    document.addEventListener('keydown', e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        if (!productForm.contains(document.activeElement) && !dirty) return;
        e.preventDefault();
        productForm.requestSubmit();
      }
      if (e.key === 'Escape') {
        if (dirty && !window.confirm('Discard unsaved changes?')) return;
        submitting = true;
        window.location.href = cancelUrl;
      }
    });
  }

  // Scramble text: on load for the title, on hover for section headers
  const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const scrambleChars = '*&@#%$-_:/;';

  function scrambleElement(el, duration) {
    const original = el.dataset.text || el.textContent;
    el.dataset.text = original;
    if (el._scrambleFrame) cancelAnimationFrame(el._scrambleFrame);
    const start = performance.now();
    const total = duration || 450;

    function frame(now) {
      const progress = Math.min((now - start) / total, 1);
      const resolved = Math.floor(progress * original.length);
      el.textContent = original.split('').map((char, i) => {
        if (char === ' ') return ' ';
        if (i < resolved) return original[i];
        return scrambleChars[Math.floor(Math.random() * scrambleChars.length)];
      }).join('');
      if (progress < 1) el._scrambleFrame = requestAnimationFrame(frame);
      else el.textContent = original;
    }
    el._scrambleFrame = requestAnimationFrame(frame);
  }

  if (!prefersReducedMotion) {
    document.querySelectorAll('[data-scramble]').forEach(el => {
      el.addEventListener('mouseenter', () => scrambleElement(el));
    });

    document.querySelectorAll('[data-scramble-load]').forEach((el, i) => {
      setTimeout(() => scrambleElement(el, 650), 150 + i * 120);
    });
  }

  window.toggleDelete = function(btn, imageId) {
    const imgWrapper = btn.closest('.position-relative');
    const checkbox = document.getElementById('del_' + imageId);
    const isMarked = btn.dataset.marked === 'true';
    if (isMarked) {
      checkbox.checked = false;
      imgWrapper.style.opacity = '1';
      btn.innerHTML = '<i class="bi bi-trash"></i>';
      btn.dataset.marked = 'false';
    } else {
      checkbox.checked = true;
      imgWrapper.style.opacity = '0.4';
      btn.innerHTML = '<i class="bi bi-arrow-counterclockwise"></i>';
      btn.dataset.marked = 'true';
    }
  };

/* Bind delete toggles without inline handlers */
document.querySelectorAll('[data-delete-image]').forEach(function (btn) {
  btn.addEventListener('click', function () {
    window.toggleDelete(btn, btn.dataset.deleteImage);
  });
});
