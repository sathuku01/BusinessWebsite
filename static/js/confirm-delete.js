  document.addEventListener('DOMContentLoaded', function() {
    const form = document.getElementById('delete-form');
    const btn = document.getElementById('confirm-delete-btn');
    
    if (form && btn) {
      form.addEventListener('submit', function(e) {
        if (!confirm('Are you absolutely sure you want to delete this? This action cannot be undone.')) {
          e.preventDefault();
        }
      });
    }
  });
