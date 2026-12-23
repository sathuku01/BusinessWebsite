  const rows = document.querySelectorAll('.payment-row');
  const countEl = document.getElementById('paymentCount');

  function filterPayments() {
    const q = document.getElementById('paymentSearch').value.toLowerCase();
    const method = document.getElementById('methodFilter').value;
    const status = document.getElementById('statusFilter').value;
    const date = document.getElementById('dateFilter').value;
    let visible = 0;

    rows.forEach(row => {
      const matchQ = row.dataset.order.includes(q) ||
                     row.dataset.customer.includes(q);
      const matchMethod = method === 'all' || row.dataset.method === method;
      const matchStatus = status === 'all' || row.dataset.status === status;
      const matchDate = !date || row.dataset.date === date;
      const show = matchQ && matchMethod && matchStatus && matchDate;
      row.style.display = show ? '' : 'none';
      if (show) visible++;
    });
    countEl.textContent = visible;
  }

  document.getElementById('paymentSearch')
    .addEventListener('input', filterPayments);
  document.getElementById('methodFilter')
    .addEventListener('change', filterPayments);
  document.getElementById('statusFilter')
    .addEventListener('change', filterPayments);
  document.getElementById('dateFilter')
    .addEventListener('change', filterPayments);

  function clearFilters() {
    document.getElementById('paymentSearch').value = '';
    document.getElementById('methodFilter').value = 'all';
    document.getElementById('statusFilter').value = 'all';
    document.getElementById('dateFilter').value = '';
    filterPayments();
  }

/* Clear-filters button */
var clearFiltersButton = document.querySelector('[data-clear-filters]');
if (clearFiltersButton) clearFiltersButton.addEventListener('click', clearFilters);
