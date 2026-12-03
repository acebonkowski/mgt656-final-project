// Share on the event page (#32): native share sheet where supported,
// otherwise copy the public link, otherwise show it for manual copying.
// Every .js-share button works this way: the topbar icon, and "Send to a
// Friend" when there is no invite form (#118). Each reports in its own status.
(() => {
  const fallback = document.getElementById('share-fallback');

  function bind(button) {
    const status = document.getElementById(button.dataset.shareStatus || 'share-status');
    if (!status) return;
    const url = button.dataset.shareUrl;
    const title = button.dataset.shareTitle || document.title;
    let clearTimer;

    function confirm(message) {
      status.textContent = message;
      clearTimeout(clearTimer);
      clearTimer = setTimeout(() => { status.textContent = ''; }, 4000);
    }

    function showFallback() {
      if (!fallback) return;
      fallback.hidden = false;
      const input = fallback.querySelector('input');
      input.focus();
      input.select();
      confirm('Copy the link above to share it.');
    }

    async function copy() {
      if (navigator.clipboard && window.isSecureContext) {
        try {
          await navigator.clipboard.writeText(url);
          confirm('Link copied');
          return;
        } catch (error) {
          // Permission denied: fall through to manual copy.
        }
      }
      showFallback();
    }

    button.addEventListener('click', async () => {
      if (navigator.share) {
        try {
          await navigator.share({ title, url });
          confirm('Shared');
        } catch (error) {
          // The user closed the share sheet: say nothing.
          if (error && error.name === 'AbortError') return;
          await copy();
        }
        return;
      }
      await copy();
    });
  }

  document.querySelectorAll('.js-share').forEach(bind);
})();

// "Send to a Friend" (#118) opens the Send to Friend panel (#86) below the
// action row, and keeps aria-expanded in step with it.
(() => {
  document.querySelectorAll('[data-opens]').forEach((button) => {
    const panel = document.getElementById(button.dataset.opens);
    if (!panel) return;
    const sync = () => button.setAttribute('aria-expanded', String(panel.open));
    button.addEventListener('click', () => {
      panel.open = !panel.open;
      if (panel.open) {
        const first = panel.querySelector('input, a, button');
        if (first) first.focus({ preventScroll: true });
        panel.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }
    });
    panel.addEventListener('toggle', sync);
    sync();
  });
})();

// An event image that can't be loaded falls back to the default bulldog (#79).
(() => {
  document.querySelectorAll('img[data-fallback]').forEach((img) => {
    const useFallback = () => {
      if (img.getAttribute('src') !== img.dataset.fallback) img.src = img.dataset.fallback;
    };
    img.addEventListener('error', useFallback);
    if (img.complete && img.naturalWidth === 0) useFallback();  // failed before this ran
  });
})();
