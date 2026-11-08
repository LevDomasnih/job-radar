const refreshing = document.querySelector('[data-refresh]');
if (refreshing) setTimeout(() => { if (!document.hidden) location.reload(); }, 5000);
document.querySelectorAll('input[readonly]').forEach(input => input.addEventListener('click', () => input.select()));
