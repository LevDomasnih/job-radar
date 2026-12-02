export function validateCV(input) {
  const status = input.form?.querySelector('[data-cv-status]');
  const file = input.files?.[0];
  const error = input.files?.length > 1 ? 'Choose one CV at a time.' : file && !/\.(pdf|docx|odt|txt|md)$/i.test(file.name) ? 'Choose a PDF, DOCX, ODT, TXT, or MD file.' : file && file.size > 5 * 1024 * 1024 ? 'Keep your CV below 5 MiB.' : '';
  input.setCustomValidity(error);
  if (status) status.textContent = error;
}
document.addEventListener('dragover', event => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  const zone = event.target.closest('[data-cv-drop]');
  event.dataTransfer.dropEffect = zone ? 'copy' : 'none';
  zone?.classList.add('dragging');
});
document.addEventListener('dragleave', event => event.target.closest('[data-cv-drop]')?.classList.remove('dragging'));
document.addEventListener('drop', event => {
  if (!event.dataTransfer?.types.includes('Files')) return;
  event.preventDefault();
  const zone = event.target.closest('[data-cv-drop]');
  if (!zone) return;
  zone.classList.remove('dragging');
  const input = zone.querySelector('input[type="file"]');
  if (input.form.dataset.uploading) return;
  input.files = event.dataTransfer.files;
  input.dispatchEvent(new Event('change', {bubbles: true}));
});
