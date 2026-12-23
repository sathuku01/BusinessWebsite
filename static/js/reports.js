  const rawData = JSON.parse(document.getElementById('ordersChartData').textContent);
  const labels = rawData.map(d => d.month);
  const counts = rawData.map(d => d.count);

  Chart.defaults.color = '#000000';
  new Chart(document.getElementById('ordersChart').getContext('2d'), {
    type: 'bar',
    data: {
      labels: labels,
      datasets: [{
        label: 'Orders',
        data: counts,
        backgroundColor: '#B81D38',
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        y: {
          beginAtZero: true,
          ticks: {
            precision: 0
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
