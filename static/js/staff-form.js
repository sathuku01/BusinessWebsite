document.getElementById('id_role').addEventListener('change', function() {
  document.getElementById('storeField').style.display = this.value === 'manager' ? 'block' : 'none';
});
// Initial check
document.addEventListener('DOMContentLoaded', function() {
  document.getElementById('id_role').dispatchEvent(new Event('change'));
});
