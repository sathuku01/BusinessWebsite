  const orderSelect = document.getElementById('orderSelect');
  const balanceBox = document.getElementById('balanceBox');
  const displayTotal = document.getElementById('displayTotal');
  const displayPaid = document.getElementById('displayPaid');
  const displayBalance = document.getElementById('displayBalance');
  const amountInput = document.querySelector('input[name="amount"]');
  const amountWarning = document.getElementById('amountWarning');

  function updateBalanceBox() {
    const selected = orderSelect.options[orderSelect.selectedIndex];
    if (!selected || !selected.value) {
      balanceBox.style.display = 'none';
      return;
    }
    const balance = parseFloat(selected.dataset.balance) || 0;
    const total = parseFloat(selected.dataset.total) || 0;
    const paid = parseFloat(selected.dataset.paid) || 0;

    displayTotal.textContent = 'KSh ' + total.toLocaleString();
    displayPaid.textContent = 'KSh ' + paid.toLocaleString();
    displayBalance.textContent = 'KSh ' + balance.toLocaleString();
    balanceBox.style.display = 'block';

    // Pre-fill amount with outstanding balance
    if (amountInput && !amountInput.value) {
      amountInput.value = balance;
    }
  }

  if (orderSelect) {
    orderSelect.addEventListener('change', function() {
      if (amountInput) amountInput.value = '';
      updateBalanceBox();
    });
    // Run on page load if order is pre-selected
    if (orderSelect.value) updateBalanceBox();
  }

  if (amountInput) {
    amountInput.addEventListener('input', function() {
      const selected = orderSelect.options[orderSelect.selectedIndex];
      if (!selected || !selected.value) return;
      const balance = parseFloat(selected.dataset.balance) || 0;
      const amount = parseFloat(this.value) || 0;
      if (amount > balance && balance > 0) {
        amountWarning.classList.remove('d-none');
      } else {
        amountWarning.classList.add('d-none');
      }
    });
  }
