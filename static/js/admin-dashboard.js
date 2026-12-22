  const raw = JSON.parse(document.getElementById('revenueTrendData').textContent);
  const labels = raw.map(d => d.month);
  const totals = raw.map(d => d.total);

  Chart.defaults.color = '#000000';
  const ctx = document.getElementById('revenueChart').getContext('2d');

  new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels,
      datasets: [{
        label: 'Revenue',
        data: totals,
        borderColor: '#B81D38',
        backgroundColor: 'rgba(184, 29, 56, 0.08)',
        fill: true,
        tension: 0.4,
        pointRadius: 0,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: {
          beginAtZero: true,
          ticks: {
            callback: function(value) {
              return 'KSh ' + value.toLocaleString();
            }
          },
          grid: {
            color: 'rgba(0,0,0,0.12)'
          }
        },
        x: {
          grid: {
            display: false
          }
        }
      },
      plugins: {
        legend: {
          display: false
        }
      }
    }
  });
