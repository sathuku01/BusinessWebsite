/* Product gallery: one independent controller per gallery. */
document.querySelectorAll('.product-gallery').forEach(function (gallery) {
  var images = gallery.querySelectorAll('.gallery-image');
  var dots = gallery.querySelectorAll('.dot');
  var currentIndex = 0;

  function showImage(index) {
    if (!images.length) return;
    images.forEach(function (img, i) { img.classList.toggle('hidden', i !== index); });
    dots.forEach(function (dot, i) { dot.classList.toggle('active', i === index); });
    currentIndex = index;
  }

  gallery.querySelectorAll('[data-gallery-action]').forEach(function (control) {
    control.addEventListener('click', function () {
      var action = control.dataset.galleryAction;
      if (action === 'prev') {
        showImage((currentIndex - 1 + images.length) % images.length);
      } else if (action === 'next') {
        showImage((currentIndex + 1) % images.length);
      } else {
        showImage(parseInt(control.dataset.index, 10));
      }
    });
  });

  var startX = 0;
  gallery.addEventListener('touchstart', function (e) { startX = e.touches[0].clientX; });
  gallery.addEventListener('touchend', function (e) {
    var diff = startX - e.changedTouches[0].clientX;
    if (Math.abs(diff) > 50 && images.length) {
      showImage(diff > 0
        ? (currentIndex + 1) % images.length
        : (currentIndex - 1 + images.length) % images.length);
    }
  });
});

  document.getElementById('stockModal').addEventListener('show.bs.modal', function(event) {
    const btn = event.relatedTarget;
    document.getElementById('modalProductName').textContent = btn.dataset.productName;
    document.getElementById('modalCurrentStock').textContent = btn.dataset.currentStock;
    document.getElementById('stockForm').action = `/admin-dashboard/product/${btn.dataset.productId}/adjust-stock/`;
  });

  document.getElementById('statusModal').addEventListener('show.bs.modal', function(event) {
    const trigger = event.relatedTarget;
    const activating = trigger.dataset.targetStatus === 'active';
    const productName = trigger.dataset.productName;
    const action = activating ? 'activate' : 'deactivate';
    const form = document.getElementById('statusForm');
    const confirmButton = document.getElementById('statusConfirmButton');

    form.action = trigger.dataset.actionUrl;
    document.getElementById('statusAction').value = trigger.dataset.targetStatus;
    document.getElementById('statusConfirmationText').textContent = activating
      ? `Are you sure you want to activate "${productName}"? This product and any individually active variations will become visible to customers.`
      : `Are you sure you want to deactivate "${productName}"? This product and all its variations will no longer be visible to customers.`;
    confirmButton.textContent = activating ? 'Confirm Activation' : 'Confirm Deactivation';
    confirmButton.className = `btn ${activating ? 'btn-success' : 'btn-warning'}`;
    confirmButton.disabled = false;
    form.dataset.action = action;
  });

  document.getElementById('statusForm').addEventListener('submit', function() {
    document.getElementById('statusConfirmButton').disabled = true;
  });

  const productCheckboxes = Array.from(document.querySelectorAll('.product-select-checkbox'));
  const selectAllProducts = document.getElementById('selectAllProducts');
  const selectedProductCount = document.getElementById('selectedProductCount');
  const bulkStatusButtons = document.querySelectorAll('.bulk-status-trigger');

  function selectedCount() {
    return productCheckboxes.filter(checkbox => checkbox.checked).length;
  }

  function updateBulkSelection() {
    const count = selectedCount();
    selectedProductCount.textContent = `${count} selected`;
    bulkStatusButtons.forEach(button => { button.disabled = count === 0; });
    selectAllProducts.checked = productCheckboxes.length > 0 && count === productCheckboxes.length;
    selectAllProducts.indeterminate = count > 0 && count < productCheckboxes.length;
  }

  selectAllProducts.addEventListener('change', function() {
    productCheckboxes.forEach(checkbox => { checkbox.checked = this.checked; });
    updateBulkSelection();
  });
  productCheckboxes.forEach(checkbox => checkbox.addEventListener('change', updateBulkSelection));

  document.getElementById('bulkStatusModal').addEventListener('show.bs.modal', function(event) {
    const trigger = event.relatedTarget;
    const activating = trigger.dataset.targetStatus === 'active';
    const count = selectedCount();
    const confirmButton = document.getElementById('bulkStatusConfirmButton');

    document.getElementById('bulkStatusAction').value = trigger.dataset.targetStatus;
    document.getElementById('bulkStatusConfirmationText').textContent = activating
      ? `Are you sure you want to activate ${count} selected products? These products will become visible to customers.`
      : `Are you sure you want to deactivate ${count} selected products? These products will no longer be visible to customers.`;
    confirmButton.textContent = activating ? 'Confirm Activation' : 'Confirm Deactivation';
    confirmButton.className = `btn ${activating ? 'btn-success' : 'btn-warning'}`;
    confirmButton.disabled = false;
  });

  document.getElementById('bulkStatusForm').addEventListener('submit', function() {
    document.getElementById('bulkStatusConfirmButton').disabled = true;
    bulkStatusButtons.forEach(button => { button.disabled = true; });
  });

/* Filter selects submit their form on change. */
document.querySelectorAll('[data-auto-submit]').forEach(function (select) {
  select.addEventListener('change', function () { select.form.requestSubmit(); });
});
