(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];

  const year = $('#year');
  if (year) year.textContent = new Date().getFullYear();

  // Mobile navigation
  const toggle = $('.nav__toggle');
  const list = $('#nav-list');
  const setNav = (open) => {
    toggle.setAttribute('aria-expanded', String(open));
    toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    list.classList.toggle('is-open', open);
  };
  toggle?.addEventListener('click', () => setNav(toggle.getAttribute('aria-expanded') !== 'true'));
  $$('a', list).forEach((a) => a.addEventListener('click', () => setNav(false)));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setNav(false); });

  // Instant quote
  const RATES = {
    standard: { rate: 0.010, label: 'Standard', eta: 'back within 48 hours' },
    express:  { rate: 0.018, label: 'Express',  eta: 'back within 12 hours' },
    premium:  { rate: 0.025, label: 'Premium',  eta: 'back within 72 hours' },
  };
  const words = $('#q-words');
  const paste = $('#q-paste');
  const price = $('#q-price');
  const meta = $('#q-meta');
  const fmtMoney = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
  const fmtNum = new Intl.NumberFormat('en-US');

  const selectedTier = () => ($('input[name="tier"]:checked')?.value) || 'express';
  const updateQuote = () => {
    const n = Math.max(0, Math.floor(Number(words.value) || 0));
    const t = RATES[selectedTier()];
    price.textContent = fmtMoney.format(n * t.rate);
    meta.textContent = `${fmtNum.format(n)} words · ${t.label} · ${t.eta}`;
  };
  if (words) {
    words.addEventListener('input', updateQuote);
    paste.addEventListener('input', () => {
      const count = (paste.value.trim().match(/\S+/g) || []).length;
      if (count) words.value = count;
      updateQuote();
    });
    $$('input[name="tier"]').forEach((r) => r.addEventListener('change', updateQuote));
    updateQuote();
  }

  // Pricing buttons preselect the tier in the order form
  const orderTier = $('#o-tier');
  $$('[data-tier]').forEach((btn) =>
    btn.addEventListener('click', () => { if (orderTier) orderTier.value = btn.dataset.tier; })
  );
  $$('[data-service]').forEach((btn) =>
    btn.addEventListener('click', () => {
      const s = $('#o-service'); if (s) s.value = btn.dataset.service;
      const t = $('#o-tier'); if (t) t.value = 'premium';
      const notes = $('#o-notes');
      if (notes && !notes.value) notes.value = 'Free abstract edit: target journal is …';
    })
  );
  $('.quote__result .btn')?.addEventListener('click', () => {
    if (orderTier) orderTier.value = selectedTier();
    const notes = $('#o-notes');
    if (notes && !notes.value) notes.value = `Approx. ${fmtNum.format(Number(words.value) || 0)} words.`;
  });

  // File picker
  const file = $('#o-file');
  const fileName = $('#o-file-name');
  const filePrompt = fileName?.innerHTML;
  const drop = file?.closest('.drop');
  file?.addEventListener('change', () => {
    const f = file.files[0];
    fileName.innerHTML = f
      ? `<strong>${f.name.replace(/[<>&"]/g, '')}</strong> · ${(f.size / 1048576).toFixed(1)} MB`
      : filePrompt;
  });
  ['dragenter', 'dragover'].forEach((ev) => drop?.addEventListener(ev, () => drop.classList.add('is-over')));
  ['dragleave', 'drop'].forEach((ev) => drop?.addEventListener(ev, () => drop.classList.remove('is-over')));

  // Order form (Formspree); messages come from data-msg-* so each language page sets its own
  const form = $('#order-form');
  const status = $('#o-status');
  const srcField = form?.querySelector('input[name="source"]');
  const params = new URLSearchParams(location.search);
  const utm = [params.get('utm_source'), params.get('utm_campaign')].filter(Boolean).join(' / ');
  if (srcField && utm) srcField.value = `${srcField.value} · ${utm}`.slice(0, 120);
  const msg = (key, fallback) => form?.dataset[key] || fallback;
  const say = (text, ok) => {
    status.textContent = text;
    status.className = 'order-form__status ' + (ok ? 'is-ok' : 'is-err');
  };
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!form.reportValidity()) return;
    if (form.action.includes('YOUR_FORM_ID')) {
      say(msg('msgSetup', 'This form is not connected yet. Add your Formspree form ID in the page.'), false);
      return;
    }
    const btn = $('button[type="submit"]', form);
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = msg('msgSending', 'Sending…');
    try {
      const res = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' } });
      if (!res.ok) throw new Error();
      form.reset();
      fileName.innerHTML = filePrompt;
      say(msg('msgOk', 'Received. Your quote will arrive by email within 15 minutes.'), true);
    } catch {
      say(msg('msgErr', 'Your document did not send. Check your connection and try again, or email hello@proofperfect.com.'), false);
    } finally {
      btn.disabled = false;
      btn.textContent = label;
    }
  });
})();
