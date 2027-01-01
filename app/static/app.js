const compareForm = document.querySelector('#compare-form');
if (compareForm) {
  const choices = [...compareForm.querySelectorAll('input[name="listing_id"]')];
  const count = document.querySelector('#compare-count');
  const button = compareForm.querySelector('button[type="submit"]');
  const update = () => {
    const selected = choices.filter((item) => item.checked).length;
    count.textContent = selected;
    button.disabled = selected < 2 || selected > 3;
    choices.forEach((item) => { item.disabled = !item.checked && selected >= 3; });
  };
  choices.forEach((item) => item.addEventListener('change', update));
  update();
}

const inquiryForm = document.querySelector('#inquiry-form');
if (inquiryForm) {
  inquiryForm.addEventListener('submit', (event) => {
    const localTime = document.querySelector('#viewing-local').value;
    if (!localTime) return;
    const instant = new Date(localTime);
    if (Number.isNaN(instant.getTime()) || instant <= new Date()) {
      event.preventDefault();
      document.querySelector('#viewing-local').setCustomValidity('Choose a future viewing time.');
      document.querySelector('#viewing-local').reportValidity();
      return;
    }
    document.querySelector('#viewing-time').value = instant.toISOString();
  });
  document.querySelector('#viewing-local').addEventListener('input', (event) => {
    event.target.setCustomValidity('');
  });
}

const listingForm = document.querySelector('#listing-form');
if (listingForm) {
  const field = (name) => listingForm.elements.namedItem(name);
  const title = document.querySelector('#preview-title');
  const location = document.querySelector('#preview-location');
  const price = document.querySelector('#preview-price');
  const photo = document.querySelector('#image-preview');
  const placeholder = document.querySelector('#preview-placeholder');
  const refreshPreview = () => {
    title.textContent = field('title').value.trim() || 'Your home title goes here';
    location.textContent = [field('locality').value.trim(), field('city').value.trim()].filter(Boolean).join(', ') || 'Your neighborhood';
    const rent = Number(field('rent').value);
    price.textContent = rent > 0 ? `₹${new Intl.NumberFormat('en-IN').format(rent)} / month` : 'Monthly rent';
    let imageUrl = '';
    try {
      const candidate = new URL(field('image_url').value.trim());
      if (candidate.protocol === 'https:') imageUrl = candidate.href;
    } catch {
      // The photo field is optional; keep the illustration until the URL is complete.
    }
    if (imageUrl && photo.src !== imageUrl) photo.src = imageUrl;
    photo.hidden = !imageUrl;
    placeholder.hidden = Boolean(imageUrl);
  };
  photo.addEventListener('error', () => { photo.hidden = true; placeholder.hidden = false; });
  ['title', 'city', 'locality', 'rent', 'image_url'].forEach((name) => field(name).addEventListener('input', refreshPreview));
  refreshPreview();
}

document.querySelectorAll('time.local-time').forEach((element) => {
  const value = new Date(element.dateTime);
  if (!Number.isNaN(value.getTime())) {
    element.textContent = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(value);
  }
});
