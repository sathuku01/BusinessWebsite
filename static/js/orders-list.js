  const searchInput = document.getElementById('orderSearch');
  const statusFilter = document.getElementById('statusFilter');
  const customerFilter = document.getElementById('customerFilter');
  const rows = document.querySelectorAll('.order-row');
  const countEl = document.getElementById('orderCount');

  function filterOrders() {
    const q = searchInput.value.toLowerCase();
    const status = statusFilter.value;
    const customer = customerFilter ? customerFilter.value : 'all';
    let visible = 0;
    rows.forEach(row => {
      const idMatch = row.dataset.id.includes(q);
      const statusMatch = status === 'all' || row.dataset.status === status;
      const customerMatch = customer === 'all' || (!customerFilter) || row.dataset.customer === customer;
      const show = idMatch && statusMatch && customerMatch;
      row.style.display = show ? '' : 'none';
      if (show) visible++;
    });
    countEl.textContent = visible;
  }

  searchInput.addEventListener('input', filterOrders);
  statusFilter.addEventListener('change', filterOrders);
  if (customerFilter) {
    customerFilter.addEventListener('change', filterOrders);
  }
