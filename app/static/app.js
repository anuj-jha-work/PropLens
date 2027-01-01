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
