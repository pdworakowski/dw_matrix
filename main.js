/* ProofPerfect — main.js
   Handles: mobile nav, FAQ accordion, footer year
   Zero dependencies. ~1 KB minified. */

(function () {
  'use strict';

  /* ── Footer year ──────────────────────────────────────────── */
  const yearEl = document.getElementById('year');
  if (yearEl) yearEl.textContent = new Date().getFullYear();

  /* ── Mobile navigation ────────────────────────────────────── */
  const toggle = document.querySelector('.nav__toggle');
  const links  = document.querySelector('.nav__links');

  if (toggle && links) {
    toggle.addEventListener('click', () => {
      const expanded = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', String(!expanded));
      toggle.classList.toggle('is-open');
      links.classList.toggle('is-open');
    });

    // Close menu on link click
    links.querySelectorAll('a').forEach(link => {
      link.addEventListener('click', () => {
        toggle.setAttribute('aria-expanded', 'false');
        toggle.classList.remove('is-open');
        links.classList.remove('is-open');
      });
    });

    // Close on outside click
    document.addEventListener('click', e => {
      if (!e.target.closest('.nav')) {
        toggle.setAttribute('aria-expanded', 'false');
        toggle.classList.remove('is-open');
        links.classList.remove('is-open');
      }
    });
  }

  /* ── FAQ accordion ────────────────────────────────────────── */
  const faqItems = document.querySelectorAll('.faq__item');

  faqItems.forEach(item => {
    const btn    = item.querySelector('.faq__question button');
    const answer = item.querySelector('.faq__answer');
    if (!btn || !answer) return;

    btn.addEventListener('click', () => {
      const isOpen = btn.getAttribute('aria-expanded') === 'true';

      // Close all others
      faqItems.forEach(other => {
        const otherBtn    = other.querySelector('.faq__question button');
        const otherAnswer = other.querySelector('.faq__answer');
        if (otherBtn && otherAnswer && other !== item) {
          otherBtn.setAttribute('aria-expanded', 'false');
          otherAnswer.hidden = true;
          other.classList.remove('faq__item--open');
        }
      });

      // Toggle current
      btn.setAttribute('aria-expanded', String(!isOpen));
      answer.hidden = isOpen;
      item.classList.toggle('faq__item--open', !isOpen);
    });
  });

  /* ── Smooth-scroll nav links (polyfill for older browsers) ── */
  document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', e => {
      const target = document.querySelector(anchor.getAttribute('href'));
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      // Move focus for accessibility
      target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: true });
    });
  });

  /* ── Simple form feedback (before Formspree handles it) ───── */
  const form = document.querySelector('.cta-form');
  if (form) {
    form.addEventListener('submit', async e => {
      e.preventDefault();
      const btn = form.querySelector('[type="submit"]');
      const originalText = btn.textContent;

      // Guard: Formspree endpoint not yet configured
      if (form.action.includes('YOUR_FORM_ID')) {
        alert('Form not yet connected. Replace YOUR_FORM_ID in index.html with your Formspree endpoint.');
        return;
      }

      btn.textContent = 'Sending…';
      btn.disabled = true;

      try {
        const data = new FormData(form);
        const res  = await fetch(form.action, {
          method: 'POST',
          body: data,
          headers: { Accept: 'application/json' }
        });

        if (res.ok) {
          btn.textContent = 'Sent! We\'ll be in touch soon.';
          btn.style.background = '#16a34a';
          form.reset();
        } else {
          throw new Error('Server error');
        }
      } catch {
        btn.textContent = 'Something went wrong — please email us directly.';
        btn.style.background = '#dc2626';
      } finally {
        setTimeout(() => {
          btn.textContent = originalText;
          btn.style.background = '';
          btn.disabled = false;
        }, 5000);
      }
    });
  }

})();
