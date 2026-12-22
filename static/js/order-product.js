document.addEventListener('DOMContentLoaded', function () {
  const productSelect   = document.getElementById('productSelect');
  const quantityInput   = document.getElementById('quantityInput');
  const orderForm       = document.getElementById('order-form');
  const summaryProduct  = document.getElementById('summary-product');
  const summaryPrice    = document.getElementById('summary-price');
  const summaryQuantity = document.getElementById('summary-quantity');
  const summaryTotal    = document.getElementById('summary-total');

  const preselectedName  = orderForm.dataset.preselectedName;
  const preselectedPrice = parseFloat(orderForm.dataset.preselectedPrice);
  const preselectedStock = parseInt(orderForm.dataset.preselectedStock, 10);

  var updateSummary;

  if (preselectedName) {
    updateSummary = function () {
      var quantity = Math.max(1, Math.min(parseInt(quantityInput.value) || 1, preselectedStock));
      summaryProduct.textContent  = preselectedName;
      summaryPrice.textContent    = 'KSh ' + preselectedPrice.toLocaleString();
      summaryTotal.textContent    = 'KSh ' + (preselectedPrice * quantity).toLocaleString();
      summaryQuantity.textContent = quantity;
    };
  } else {
    updateSummary = function () {
      var selectedOption = productSelect.options[productSelect.selectedIndex];
      var productName    = selectedOption.textContent.trim();
      var price          = parseFloat(selectedOption.dataset.price) || 0;
      var stock          = parseInt(selectedOption.dataset.stock) || 0;
      var quantity       = Math.max(1, Math.min(parseInt(quantityInput.value) || 1, stock || 99999));

      if (selectedOption.value === '') {
        summaryProduct.textContent  = 'Select a product';
        summaryPrice.textContent    = '—';
        summaryTotal.textContent    = 'KSh —';
      } else {
        summaryProduct.textContent  = productName;
        summaryPrice.textContent    = 'KSh ' + price.toLocaleString();
        summaryTotal.textContent    = 'KSh ' + (price * quantity).toLocaleString();
      }
      summaryQuantity.textContent = quantity;
    };

    productSelect.addEventListener('change', function () {
      var selected = this.options[this.selectedIndex];
      if (selected.value && parseInt(selected.dataset.stock)) {
        quantityInput.max = parseInt(selected.dataset.stock);
      }
      quantityInput.value = quantityInput.min;
      updateSummary();
    });
  }

  quantityInput.addEventListener('input', updateSummary);

  orderForm.addEventListener('submit', function (e) {
    if (!confirm('Confirm order?')) {
      e.preventDefault();
    }
  });
});
