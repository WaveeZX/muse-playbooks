/* Muse Playbooks subscribe capture: one safety net only.
   Desktop: exit-intent modal, PDF offer, once per 30 days, never in the first 30 seconds.
   Touch / mobile: dismissible bottom slide-in at 65% scroll, once per 30 days.
   Never both in one session. No sticky bar. No full-screen interstitial. */
(function () {
  var KEY = 'mp-capture-last-v1';
  var SESSION = 'mp-capture-session-v1';
  var THANKS = 'https://museplaybooks.com/prompts/thanks/';
  var FORM_ACTION = 'https://buttondown.com/api/emails/embed-subscribe/museplaybooks';
  var loadedAt = Date.now();
  var path = window.location.pathname || '';
  if (path.indexOf('/prompts/thanks/') !== -1 || path === '/subscribe/' || path === '/subscribe') return;
  function daysSince(ts) { return (Date.now() - ts) / 86400000; }
  function suppressed() {
    try {
      if (sessionStorage.getItem(SESSION)) return true;
      var last = localStorage.getItem(KEY);
      if (last && daysSince(parseInt(last, 10)) < 30) return true;
    } catch (e) { return false; }
    return false;
  }
  function markShown() {
    try {
      localStorage.setItem(KEY, String(Date.now()));
      sessionStorage.setItem(SESSION, '1');
    } catch (e) {}
  }
  function isTouch() {
    return ('ontouchstart' in window) || (navigator.maxTouchPoints > 0) || window.innerWidth < 860;
  }
  function injectCss() {
    if (document.getElementById('mp-capture-css')) return;
    var css = '.mp-overlay{position:fixed;inset:0;background:rgba(2,6,16,.82);z-index:9999;display:flex;align-items:center;justify-content:center;padding:16px}'
      + '.mp-modal{background:#040912;border:1px solid #22d3ee;border-radius:16px;max-width:480px;width:100%;padding:26px;color:#e6f4ff;position:relative}'
      + '.mp-slidein{position:fixed;left:0;right:0;bottom:0;z-index:9999;background:#040912;border-top:1px solid #22d3ee;padding:18px 16px 20px;color:#e6f4ff}'
      + '.mp-slidein-in{max-width:640px;margin:0 auto;display:flex;gap:14px;align-items:flex-end}'
      + '.mp-slidein-text{flex:1;min-width:0}'
      + '.mp-character{display:block;width:138px;flex:none;margin-bottom:-6px}'
      + '@media (max-width:520px){.mp-character{width:104px}}'
      + '.mp-close{position:absolute;top:10px;right:14px;background:none;border:0;color:#8fb8cc;font-size:22px;cursor:pointer;padding:6px}'
      + '.mp-slidein .mp-close{top:6px}'
      + '.mp-modal h3,.mp-slidein h3{margin:0 0 8px;font-size:20px;line-height:1.3}'
      + '.mp-modal p,.mp-slidein p{margin:0 0 12px;line-height:1.6;color:#e6f4ff}'
      + '.mp-modal form,.mp-slidein form{margin:0}'
      + '.mp-modal label,.mp-slidein label{display:block;margin-bottom:6px;font-size:13px;color:#8fb8cc}'
      + '.mp-modal input[type=email],.mp-slidein input[type=email]{width:100%;max-width:420px;padding:12px;border-radius:10px;border:1px solid #22d3ee;background:#0a1526;color:#e6f4ff;margin-bottom:10px;box-sizing:border-box;font-size:16px}'
      + '.mp-modal button[type=submit],.mp-slidein button[type=submit]{display:inline-block;padding:12px 22px;border-radius:999px;border:1px solid #22d3ee;background:#22d3ee;color:#06202a;font-weight:700;cursor:pointer;font-size:15px}'
      + '.mp-small{font-size:13px;color:#8fb8cc;margin:10px 0 0}'
      + '.mp-dismiss{background:none;border:0;color:#8fb8cc;text-decoration:underline;cursor:pointer;font-size:13px;padding:0;margin-top:10px}';
    var st = document.createElement('style');
    st.id = 'mp-capture-css';
    st.textContent = css;
    document.head.appendChild(st);
  }
  function formHtml(fid) {
    return '<form action="' + FORM_ACTION + '" method="post">'
      + '<label for="' + fid + '">Email</label>'
      + '<input type="email" id="' + fid + '" name="email" placeholder="you@example.com" required>'
      + '<button type="submit">Send me Your First Muse Money Job</button></form>'
      + '<p class="mp-small">Free, 2 minutes a week, no spam, unsubscribe anytime. Confirm in your inbox, then the welcome email carries Your First Muse Money Job.</p>';
  }
  function attachRedirect(form) {
    form.addEventListener('submit', function () {
      setTimeout(function () { window.location.href = THANKS; }, 800);
    });
  }
  function showModal() {
    if (suppressed()) return;
    injectCss();
    markShown();
    var ov = document.createElement('div');
    ov.className = 'mp-overlay';
    ov.innerHTML = '<div class="mp-modal" role="dialog" aria-label="Get Your First Muse Money Job">'
      + '<button class="mp-close" type="button" aria-label="Close">x</button>'
      + '<h3>Before you go, grab Your First Muse Money Job</h3>'
      + '<p>Pick one of 10 Muse jobs, run it, track the result. Join the free weekly letter and get Your First Muse Money Job free.</p>'
      + formHtml('bd-email-exit')
      + '<button class="mp-dismiss" type="button">No thanks, I will keep browsing</button></div>';
    document.body.appendChild(ov);
    attachRedirect(ov.querySelector('form'));
    ov.querySelector('.mp-close').addEventListener('click', function () { ov.remove(); });
    ov.querySelector('.mp-dismiss').addEventListener('click', function () { ov.remove(); });
    ov.addEventListener('click', function (e) { if (e.target === ov) ov.remove(); });
  }
  function showSlideIn() {
    if (suppressed()) return;
    injectCss();
    markShown();
    var bar = document.createElement('div');
    bar.className = 'mp-slidein';
    bar.innerHTML = '<div class="mp-slidein-in"><button class="mp-close" type="button" aria-label="Close">x</button>'
      + '<div class="mp-slidein-text"><h3>Get Your First Muse Money Job</h3>'
      + '<p>Join the free weekly letter and get Your First Muse Money Job free.</p>'
      + formHtml('bd-email-slide')
      + '</div><img class="mp-character" src="/muse-waving.png" alt="Muse character waving"></div>';
    document.body.appendChild(bar);
    attachRedirect(bar.querySelector('form'));
    bar.querySelector('.mp-close').addEventListener('click', function () { bar.remove(); });
  }
  if (suppressed()) return;
  if (isTouch()) {
    window.addEventListener('scroll', function onScroll() {
      var h = document.documentElement;
      var max = h.scrollHeight - h.clientHeight;
      if (max > 0 && h.scrollTop / max >= 0.65) {
        window.removeEventListener('scroll', onScroll);
        showSlideIn();
      }
    }, { passive: true });
  } else {
    document.addEventListener('mouseout', function onOut(e) {
      if (!e.relatedTarget && e.clientY <= 0 && (Date.now() - loadedAt) > 30000) {
        document.removeEventListener('mouseout', onOut);
        showModal();
      }
    });
  }
})();
