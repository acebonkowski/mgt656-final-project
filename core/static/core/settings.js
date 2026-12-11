(() => {
  const form = document.getElementById('photo-form');
  if (!form) return;
  const input = document.getElementById('photo-file');
  const status = document.getElementById('photo-status');
  const photo = document.getElementById('settings-photo');
  const unavailable = document.getElementById('photo-unavailable');
  const add = document.getElementById('photo-add');
  const edit = document.getElementById('photo-edit');
  const menu = document.getElementById('photo-menu');
  const replace = document.getElementById('photo-replace');
  const remove = document.getElementById('photo-remove');
  const controls = [input, add, edit, replace, remove];
  let busy = false;

  function report(message, error = false) {
    status.textContent = message;
    status.classList.toggle('error', error);
  }
  function closeMenu(restoreFocus = false) {
    menu.hidden = true;
    edit.setAttribute('aria-expanded', 'false');
    if (restoreFocus) edit.focus();
  }
  function choosePhoto() {
    closeMenu();
    input.click();
  }
  add.addEventListener('click', choosePhoto);
  replace.addEventListener('click', () => { edit.focus(); choosePhoto(); });
  edit.addEventListener('click', () => {
    menu.hidden = !menu.hidden;
    edit.setAttribute('aria-expanded', String(!menu.hidden));
  });
  form.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !menu.hidden) {
      event.preventDefault(); closeMenu(true);
    }
  });
  document.addEventListener('click', event => {
    if (!form.contains(event.target)) closeMenu();
  });
  form.addEventListener('focusout', event => {
    if (!form.contains(event.relatedTarget)) closeMenu();
  });
  photo.addEventListener('error', () => {
    if (form.dataset.hasPhoto === 'true') {
      photo.hidden = true;
      unavailable.hidden = false;
    }
  });

  // Reuse the existing photo endpoint. It archives removed pictures.
  function updateHeader(url) {
    const avatar = document.querySelector('#profile-menu .profile-avatar');
    if (!avatar) return;
    let img = document.getElementById('profile-menu-photo');
    if (!url) { if (img) img.remove(); return; }
    if (!img) {
      img = document.createElement('img');
      img.id = 'profile-menu-photo';
      img.alt = '';
      img.width = img.height = 40;
      avatar.appendChild(img);
    }
    img.onload = () => { img.hidden = false; };
    img.onerror = () => { img.hidden = true; };
    img.hidden = false;
    img.src = url;
  }

  async function savePhoto(action) {
    if (busy) return;
    const file = input.files[0];
    if (action === 'upload') {
      if (!file) return; // Cancelling the file chooser changes nothing.
      if (file.size > 5 * 1024 * 1024 || !['image/jpeg', 'image/png'].includes(file.type)) {
        input.value = '';
        return report('Choose a JPEG or PNG photo no larger than 5 MB.', true);
      }
    }
    const body = new FormData(form);
    body.set('action', action);
    if (action === 'remove') body.delete('photo');
    busy = true;
    controls.forEach(control => { control.disabled = true; });
    form.setAttribute('aria-busy', 'true');
    closeMenu();
    report(action === 'remove' ? 'Removing picture…' : 'Saving picture…');
    let saved = false;
    try {
      const response = await fetch(form.action, {
        method: 'POST', credentials: 'same-origin', body,
      });
      if (response.redirected || !response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('The photo could not be saved. Please refresh the page and try again.');
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'The photo could not be saved.');
      if (typeof result.has_photo !== 'boolean' || (result.has_photo && !result.url)) {
        throw new Error('The photo could not be saved. Please refresh the page and try again.');
      }
      form.dataset.hasPhoto = String(result.has_photo);
      unavailable.hidden = true;
      photo.hidden = !result.has_photo;
      if (result.has_photo) photo.src = result.url;
      else photo.removeAttribute('src');
      add.hidden = result.has_photo;
      edit.hidden = !result.has_photo;
      updateHeader(result.has_photo ? result.url : null);
      saved = true;
      report(result.has_photo ? 'Picture saved.' : 'Picture removed.');
    } catch (error) {
      report(error instanceof TypeError ? 'The photo could not be saved. Please try again.' : error.message, true);
    } finally {
      input.value = '';
      busy = false;
      controls.forEach(control => { control.disabled = false; });
      form.setAttribute('aria-busy', 'false');
      // Restore focus only when a control became hidden or disabled.
      if (saved || action === 'remove') (add.hidden ? edit : add).focus();
    }
  }
  input.addEventListener('change', () => savePhoto('upload'));
  remove.addEventListener('click', () => savePhoto('remove'));
  form.addEventListener('submit', event => { event.preventDefault(); savePhoto('upload'); });
})();
