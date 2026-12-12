// Comments on an article page (the site's one script besides the visitor counter; see the rule in README.md).
// Reads the approved comments from the comments Worker and shows the form. Everything a commenter wrote is put on
// the page with textContent, never as HTML, so tags and links show as typed. Turnstile (Cloudflare's bot check) is
// loaded only when a visitor starts filling in the form, so a reader who doesn't comment never contacts Cloudflare.
(function () {
  'use strict';
  var box = document.getElementById('comments');
  if (!box || !window.fetch) return;
  var api = box.getAttribute('data-api');
  var slug = box.getAttribute('data-slug');
  var sitekey = box.getAttribute('data-sitekey');
  var list = box.querySelector('.comments-list');
  var form = box.querySelector('form');
  var msg = box.querySelector('.comments-msg');
  var widget = box.querySelector('.comments-check');
  var button = form.querySelector('button');

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function when(iso) {
    var d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
  }
  function show(comments) {
    list.textContent = '';
    if (!comments.length) { list.appendChild(el('p', 'comments-empty', 'No comments yet.')); return; }
    var ol = el('ol', 'comments-items');
    comments.forEach(function (c) {
      var li = el('li');
      var head = el('p', 'comments-by');
      head.appendChild(el('b', null, c.name));
      var t = el('time', null, when(c.created_at));
      t.setAttribute('datetime', c.created_at);
      head.appendChild(document.createTextNode(' · '));
      head.appendChild(t);
      li.appendChild(head);
      li.appendChild(el('p', 'comments-body', c.body));
      ol.appendChild(li);
    });
    list.appendChild(ol);
  }

  fetch(api + '/comments?slug=' + encodeURIComponent(slug))
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (d) { show(d.comments || []); })
    .catch(function () { list.textContent = ''; list.appendChild(el('p', 'comments-empty', 'Comments couldn’t be loaded just now.')); });

  // Turnstile, on first use of the form.
  var token = '', widgetId = null, loading = false;
  window.oatCommentsTurnstile = function () {
    widgetId = window.turnstile.render(widget, {
      sitekey: sitekey,
      theme: 'auto',
      callback: function (t) { token = t; },
      'expired-callback': function () { token = ''; },
      'error-callback': function () { token = ''; }
    });
  };
  function loadCheck() {
    if (loading) return;
    loading = true;
    var s = document.createElement('script');
    s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=oatCommentsTurnstile';
    s.async = true;
    document.head.appendChild(s);
  }
  form.addEventListener('focusin', loadCheck);

  var errors = {
    name_missing: 'Please add your name.',
    name_too_long: 'Please keep your name to 60 characters.',
    bad_email: 'That email address doesn’t look right.',
    body_missing: 'Please write a comment.',
    body_too_long: 'Please keep your comment to 2,000 characters.',
    turnstile_missing: 'Please wait for the check below to finish.',
    turnstile_failed: 'The check didn’t pass. Please try again.',
    limit_hour: 'You’ve posted several comments in the last hour. Please try again later.',
    limit_day: 'You’ve posted a lot of comments today. Please try again tomorrow.'
  };
  function say(text, bad) { msg.textContent = text || ''; msg.className = 'comments-msg' + (bad ? ' bad' : ''); }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    loadCheck();
    if (!token) { say(errors.turnstile_missing, true); return; }
    button.disabled = true;
    say('Posting…');
    fetch(api + '/comments', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({
        slug: slug,
        name: form.elements.name.value,
        email: form.elements.email.value,
        body: form.elements.body.value,
        token: token
      })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, d: d }; });
    }).then(function (res) {
      if (res.ok) {
        form.reset();
        say('Thanks, your comment will appear once Owen approves it.');
      } else {
        say(errors[res.d.error] || 'Your comment couldn’t be posted. Please try again.', true);
      }
    }).catch(function () {
      say('Your comment couldn’t be posted. Please try again.', true);
    }).then(function () {
      button.disabled = false;
      token = '';
      if (widgetId !== null && window.turnstile) window.turnstile.reset(widgetId);
    });
  });
  form.hidden = false;
})();
