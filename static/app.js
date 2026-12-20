'use strict';
/* NeuroLearn web client - vanilla JS single page app (PWA, 7 UI languages, accessible) */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const pct = x => Math.round(x * 100) + '%';
const CAM = window.NLCam, VOICE = window.NLVoice, I18N = window.I18N;

/* ---------- i18n ---------- */
const detectUI = () => {
  const saved = localStorage.getItem('nl_ui'); if (saved && I18N.langs[saved]) return saved;
  const p = (navigator.language || 'en').toLowerCase().slice(0, 2); return I18N.langs[p] ? p : 'en';
};
let UI = detectUI();
function t(key, vars) {
  let s = (I18N.strings[UI] && I18N.strings[UI][key]) ?? I18N.strings.en[key] ?? key;
  if (vars) s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m));
  return s;
}
const T = (k, v) => esc(t(k, v));                       // HTML-safe variant
function applyLang() { const l = I18N.langs[UI]; document.documentElement.lang = UI === 'hin' ? 'hi-Latn' : UI; document.documentElement.dir = l.rtl ? 'rtl' : 'ltr'; }
const aiLangOf = ui => I18N.langs[ui].ai;

const prefs = Object.assign({ autoSpeak: false, voice: '', rate: 1, logAffect: true, camConsent: false },
  (() => { try { return JSON.parse(localStorage.getItem('nl_prefs') || '{}'); } catch (e) { return {}; } })());
const savePrefs = () => localStorage.setItem('nl_prefs', JSON.stringify(prefs));

const S = {
  token: localStorage.getItem('nl_token'), user: null, llm: false, config: { languages: ['English'], email: false }, view: 'dashboard',
  subject: 'cs', subjects: [], quiz: null, result: null, selected: null, focus: null, mode: 'adaptive',
  mood: 'auto', domain: 'auto', useDocs: true, chat: [], chatLoaded: false, sending: false, timer: null, t0: 0,
  cam: { on: false, label: null, conf: 0, face: false }, badStreak: 0, lastNudge: 0, lastLog: 0, pendingAsk: null, installEvt: null,
};
const VIEWS = [['dashboard', '📊', 'nav_dashboard'], ['practice', '📝', 'nav_practice'], ['tutor', '💬', 'nav_tutor'],
  ['docs', '📚', 'nav_docs'], ['classes', '🏫', 'nav_classes'], ['settings', '⚙️', 'nav_settings']];
const MOOD_KEYS = ['confident', 'curious', 'steady', 'confused', 'frustrated', 'stressed', 'bored'];
const STATE_COLOR = { confident: '#16a34a', curious: '#0891b2', steady: '#6d4aff', confused: '#d97706', frustrated: '#dc2626', stressed: '#e11d48', bored: '#64748b' };
const stateLabel = k => (k === 'auto' ? t('mood_auto') : t('st_' + k));
const DIFF = { Easy: 'diff_easy', Medium: 'diff_medium', Hard: 'diff_hard' };

/* ---------- utilities ---------- */
function toast(msg, bad, onclick) {
  const box = $('#toast'), el = document.createElement('div');
  el.textContent = msg; if (bad) el.className = 'bad';
  if (onclick) { el.style.cursor = 'pointer'; el.setAttribute('role', 'button'); el.tabIndex = 0; el.onclick = () => { onclick(); el.remove(); }; }
  box.appendChild(el); setTimeout(() => el.remove(), onclick ? 9000 : 3500);
}
function setTheme(x) { document.documentElement.dataset.theme = x; localStorage.setItem('nl_theme', x); const m = $('meta[name=theme-color]'); if (m) m.content = x === 'dark' ? '#0b1020' : '#6d4aff'; }
setTheme(localStorage.getItem('nl_theme') || (window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));

async function api(path, { method = 'GET', body, form } = {}) {
  const headers = {};
  if (S.token) headers.Authorization = 'Bearer ' + S.token;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, { method, headers, body: payload }); } catch (e) { const ne = new Error(t('net_error')); ne.network = true; throw ne; }
  let data = null; try { data = await res.json(); } catch (e) { /* empty body */ }
  if (!res.ok) {
    if (res.status === 401 && S.token && !path.startsWith('/api/auth')) logout(true);
    const d = data && data.detail;
    throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? d.map(x => x.msg).join(', ') : 'Request failed');
  }
  return data;
}

/* safe markdown-lite: escape first, then add a few tags */
function inline(p) {
  const s = esc(p).replace(/`([^`\n]+)`/g, '<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
  const out = []; let inList = false;
  for (const l of s.split('\n')) {
    const m = l.match(/^\s*[-*•] (.+)$/) || l.match(/^\s*\d+\. (.+)$/);
    if (m) { if (!inList) { out.push('<ul>'); inList = true; } out.push('<li>' + m[1] + '</li>'); }
    else { if (inList) { out.push('</ul>'); inList = false; } out.push(l.trim() === '' ? '<br>' : l + '<br>'); }
  }
  if (inList) out.push('</ul>');
  return out.join('');
}
function mathRender(tex, display) {
  if (!window.katex) return esc(tex);
  try { return window.katex.renderToString(tex, { displayMode: display, throwOnError: false, strict: 'ignore', trust: false }); } catch (e) { return esc(tex); }
}
const MATH_RE = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$([^\s$](?:[^$\n]*?[^\s$])?)\$/g;
function mdText(p) {                                   // math is rendered by KaTeX; everything else is escaped first
  const store = [];
  const tokens = p.replace(MATH_RE, (m, a, b, c, d) => { store.push(mathRender((a ?? b ?? c ?? d).trim(), a !== undefined || b !== undefined)); return '\u0001' + (store.length - 1) + '\u0001'; });
  return inline(tokens).replace(/\u0001(\d+)\u0001/g, (m, i) => store[+i]);
}
const md = x => String(x).split(/```(?:\w*)\n?/).map((p, i) => i % 2 ? '<pre><code>' + esc(p) + '</code></pre>' : mdText(p)).join('');

function setUI(code) { UI = code; localStorage.setItem('nl_ui', code); applyLang(); render(); }

/* ---------- camera (emotion sensing happens inside the browser) ---------- */
function effectiveMood() {
  if (S.mood !== 'auto') return S.mood;
  const c = S.cam; return c.on && c.face && c.label && c.label !== 'away' ? c.label : 'auto';
}
const autoHint = () => S.cam.on && S.cam.face && S.cam.label !== 'away' ? t('hint_cam', { state: stateLabel(S.cam.label) }) : t('hint_answers');
function drawOverlay(c) {
  const cv = $('#camCanvas'); if (!cv) return;
  const g = cv.getContext('2d'); g.clearRect(0, 0, cv.width, cv.height);
  if (!c.on || !c.box || !c.vw) return;
  const sc = Math.min(cv.width / c.vw, cv.height / c.vh), ox = (cv.width - c.vw * sc) / 2, oy = (cv.height - c.vh * sc) / 2;
  const x = ox + (c.vw - (c.box.x + c.box.w)) * sc, y = oy + c.box.y * sc, w = c.box.w * sc, h = c.box.h * sc;   // video is mirrored
  const col = STATE_COLOR[c.label] || '#ffffff';
  g.lineWidth = 3; g.strokeStyle = col; g.strokeRect(x, y, w, h);
  g.font = 'bold 12px system-ui, sans-serif'; const txt = stateLabel(c.label), tw = g.measureText(txt).width + 8;
  g.fillStyle = col; g.fillRect(x, Math.max(0, y - 18), tw, 18); g.fillStyle = '#fff'; g.fillText(txt, x + 4, Math.max(13, y - 5));
}
function drawBars(c) {
  const el = $('#ebars'); if (!el) return;
  el.innerHTML = EMO.map(([k, e, st]) => { const v = c.scores ? Math.round(c.scores[k] * 100) : 0;
    return `<div class="ebar" role="meter" aria-label="${esc(stateLabel(st))}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${v}" title="${esc(stateLabel(st))} ${v}%"><span aria-hidden="true">${e}</span><b><i style="width:${v}%;background:${STATE_COLOR[st]}"></i></b></div>`; }).join('');
}
function onCam(c) {
  S.cam = c; document.body.classList.toggle('cam-on', !!c.on);
  const box = $('#camBox'), lab = $('#camLabel'), btn = $('#camBtn'), hint = $('#autoHint');
  if (btn) { btn.classList.toggle('on', c.on); btn.setAttribute('aria-pressed', c.on ? 'true' : 'false'); }
  if (!c.on) { if (box) box.hidden = true; S.badStreak = 0; if (hint) hint.textContent = autoHint(); drawOverlay(c); return; }
  if (box) box.hidden = false;
  if (lab) lab.textContent = !c.label ? t('cam_looking') : c.label === 'away' ? t('cam_noface') : stateLabel(c.label) + ' · ' + Math.round(c.conf * 100) + '%';
  if (hint) hint.textContent = autoHint();
  drawOverlay(c); drawBars(c);
  if (!c.face || !S.user) return;
  const now = Date.now();
  if (prefs.logAffect && now - S.lastLog > 30000) { S.lastLog = now; api('/api/affect', { method: 'POST', body: { state: c.label } }).catch(() => {}); }
  S.badStreak = ['confused', 'frustrated', 'stressed'].includes(c.label) ? S.badStreak + 1 : 0;
  if (S.badStreak >= 5 && now - S.lastNudge > 120000) {
    S.lastNudge = now; S.badStreak = 0;
    toast(t('cam_nudge'), false, () => { S.view = 'tutor'; renderView(); });
  }
}
async function toggleCam() {
  if (!CAM) return;
  if (S.cam.on) { CAM.stop(); return; }
  if (!prefs.camConsent) {
    const okay = typeof confirm !== 'function' || confirm(t('cam_consent'));
    if (!okay) return;
    prefs.camConsent = true; savePrefs();
  }
  $('#camBox').hidden = false; $('#camLabel').textContent = t('cam_loading'); $('#camBtn').disabled = true;
  try { await CAM.start($('#camVideo')); }
  catch (e) { toast(e.message, true); $('#camBox').hidden = true; }
  finally { const b = $('#camBtn'); if (b) b.disabled = false; }
}
if (CAM) CAM.onUpdate(onCam);

/* ---------- voice ---------- */
const speakText = x => { if (VOICE && VOICE.tts && S.user) VOICE.speak(x, { language: S.user.language, name: prefs.voice, rate: +prefs.rate || 1 }); };

/* ---------- boot / auth ---------- */
async function handleVerifyHash() {
  const m = /#verify=([\w.\-]+)/.exec(location.hash); if (!m) return;
  history.replaceState(null, '', location.pathname);
  try { await api('/api/auth/verify', { method: 'POST', body: { token: m[1] } }); setTimeout(() => toast(t('verify_ok')), 300); }
  catch (e) { setTimeout(() => toast(t('verify_bad'), true), 300); }
}
async function boot() {
  applyLang(); await handleVerifyHash();
  const [subs, cfg] = await Promise.all([api('/api/subjects').catch(() => [{ id: 'cs', title: 'Computer Science & AI' }]), api('/api/config').catch(() => null)]);
  S.subjects = subs; if (cfg) S.config = cfg;
  if (S.token) {
    try { const r = await api('/api/me'); S.user = r.user; S.llm = r.llm; cacheUser(); }
    catch (e) {
      const cached = readCachedUser();
      if (e.network && cached) S.user = cached;          // offline: keep the session, show the app shell
      else { S.token = null; localStorage.removeItem('nl_token'); }
    }
  }
  render();
}
const cacheUser = () => { try { localStorage.setItem('nl_user', JSON.stringify(S.user)); } catch (e) { /* ignore */ } };
const readCachedUser = () => { try { return JSON.parse(localStorage.getItem('nl_user') || 'null'); } catch (e) { return null; } };
function logout(expired) {
  if (CAM && S.cam.on) CAM.stop();
  if (VOICE) VOICE.stop();
  S.token = null; S.user = null; S.chat = []; S.chatLoaded = false; S.quiz = S.result = null; S.mood = 'auto';
  localStorage.removeItem('nl_token'); localStorage.removeItem('nl_user'); render();
  if (expired) toast(t('net_error'), true);
}
function render() {
  applyLang();
  if (S.user) return renderShell();
  const m = /#reset=([\w.\-]+)/.exec(location.hash);
  renderAuth(m ? 'reset' : 'login', m ? m[1] : null);
}
const subjTitle = s => (s.id !== 'math' && I18N.strings.en['dom_' + s.id]) ? t('dom_' + s.id) : s.title;
const subjectList = () => [...S.subjects.map(s => ({ id: s.id, title: subjTitle(s) })), { id: 'mine', title: t('subject_mine') }];
const DOMAIN_KEYS = () => (S.config.domains && S.config.domains.length ? S.config.domains : ['auto', 'cs', 'ee', 'me', 'civil', 'law', 'sci', 'math', 'med', 'biz']);
const EMO = [['happy', '😊', 'confident'], ['surprised', '😮', 'curious'], ['neutral', '😐', 'steady'], ['sad', '😢', 'confused'], ['angry', '😠', 'frustrated'], ['fearful', '😨', 'stressed'], ['disgusted', '🤢', 'bored']];

function renderAuth(mode, token) {
  const tabs = mode === 'login' || mode === 'register';
  $('#app').innerHTML = `
  <a class="skip" href="#authForm">${T('skip_link')}</a>
  <div class="auth">
  <section class="hero"><div class="logo">🧠 NeuroLearn</div><h1>${T('hero_title')}</h1><p>${T('hero_sub')}</p>
    <ul class="feats"><li>${T('f1')}</li><li>${T('f2')}</li><li>${T('f3')}</li><li>${T('f4')}</li></ul></section>
  <main class="auth-card">
    <div class="auth-top"><h2 class="auth-h">${T(mode === 'forgot' ? 'forgot_title' : mode === 'reset' ? 'reset_title' : mode === 'register' ? 'signup' : 'login')}</h2>
      <select id="uiLang" aria-label="${T('ui_language')}">${Object.entries(I18N.langs).map(([k, l]) => `<option value="${k}" ${k === UI ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}</select></div>
    <p class="muted">${T('tagline')}</p>
    ${tabs ? `<div class="tabs" role="tablist"><button role="tab" aria-selected="${mode === 'login'}" data-tab="login" class="${mode === 'login' ? 'on' : ''}">${T('login')}</button><button role="tab" aria-selected="${mode === 'register'}" data-tab="register" class="${mode === 'register' ? 'on' : ''}">${T('signup')}</button></div>` : `${mode === 'forgot' ? `<p class="muted">${T('forgot_hint')}</p>` : ''}`}
    <form id="authForm" novalidate>
      ${mode === 'register' ? `<input name="name" aria-label="${T('name_ph')}" placeholder="${T('name_ph')}" autocomplete="name">` : ''}
      ${mode !== 'reset' ? `<input name="email" type="email" aria-label="${T('email_ph')}" placeholder="${T('email_ph')}" autocomplete="email">` : ''}
 ${mode === 'register' ? `<label class="fl">${T('role_label')}<select name="role"><option value="student">${T('role_student')}</option><option value="teacher">${T('role_teacher')}</option></select></label>` : ''}
      ${mode !== 'forgot' ? `<input name="password" type="password" aria-label="${T('password_ph')}" placeholder="${T('password_ph')}" autocomplete="${mode === 'login' ? 'current-password' : 'new-password'}">` : ''}
      ${mode === 'register' ? `<label class="chk consent"><input type="checkbox" name="consent"> <span>${t('consent_label')}</span></label>` : ''}
      <button class="btn primary wide" type="submit" id="authBtn">${T({ login: 'login', register: 'create_account', forgot: 'forgot_send', reset: 'reset_btn' }[mode])}</button>
      <p class="err" id="authErr" role="alert"></p><p class="ok" id="authOk" role="status"></p>
    </form>
    ${mode === 'login' ? `<p class="center"><a href="#" id="forgotLink">${T('forgot_link')}</a></p>` : ''}
    ${mode === 'forgot' || mode === 'reset' ? `<p class="center"><a href="#" id="backLogin">${T('back_login')}</a></p>` : ''}
    <p class="fine">${T('auth_privacy')}</p>
    <p class="fine"><a href="/privacy" target="_blank" rel="noopener">${T('privacy')}</a> · <a href="/terms" target="_blank" rel="noopener">${T('terms')}</a></p>
  </main></div>`;
  $('#uiLang').onchange = e => { UI = e.target.value; localStorage.setItem('nl_ui', UI); applyLang(); renderAuth(mode, token); };
  $$('.tabs button').forEach(b => b.onclick = () => renderAuth(b.dataset.tab));
  const fl = $('#forgotLink'); if (fl) fl.onclick = e => { e.preventDefault(); renderAuth('forgot'); };
  const bl = $('#backLogin'); if (bl) bl.onclick = e => { e.preventDefault(); history.replaceState(null, '', location.pathname); renderAuth('login'); };
  const f = $('#authForm');
  f.onsubmit = async e => {
    e.preventDefault();
    const err = $('#authErr'), okEl = $('#authOk'); err.textContent = okEl.textContent = '';
    const E = f.elements, val = n => (E[n] ? E[n].value.trim() : '');
    let path, body;
    if (mode === 'forgot') { if (!val('email')) { err.textContent = t('need_email_pw'); return; } path = '/api/auth/forgot'; body = { email: val('email') }; }
    else if (mode === 'reset') { if (!val('password')) { err.textContent = t('need_email_pw'); return; } path = '/api/auth/reset'; body = { token, password: E.password.value }; }
    else {
      if (!val('email') || !E.password.value) { err.textContent = t('need_email_pw'); return; }
      path = '/api/auth/' + mode; body = { email: val('email'), password: E.password.value };
      if (mode === 'register') {
        if (!val('name')) { err.textContent = t('need_name'); return; }
        if (!E.consent.checked) { err.textContent = t('need_consent'); return; }
        body.name = val('name'); body.language = aiLangOf(UI); body.role = E.role.value; body.accept = true;
      }
    }
    $('#authBtn').disabled = true;
    try {
      const r = await api(path, { method: 'POST', body });
      if (mode === 'forgot') {
        if (r.dev_link) okEl.innerHTML = esc(t('forgot_dev')) + ` <a href="${esc(r.dev_link)}" id="devLink">${esc(t('forgot_dev_open'))}</a>`;
        else (r.email_configured ? okEl : err).textContent = t(r.email_configured ? 'forgot_sent' : 'forgot_noemail');
        $('#authBtn').disabled = false; return;
      }
      S.token = r.token; localStorage.setItem('nl_token', r.token); S.user = r.user; cacheUser(); history.replaceState(null, '', location.pathname);
      S.llm = (await api('/api/me')).llm; S.view = 'dashboard'; render();
    } catch (ex) { err.textContent = ex.message; $('#authBtn').disabled = false; }
  };
}

/* ---------- shell ---------- */
function renderShell() {
  $('#app').innerHTML = `
  <a class="skip" href="#view">${T('skip_link')}</a>
  <div id="net" class="netbar" role="status" ${navigator.onLine === false ? '' : 'hidden'}>${T('offline_banner')}</div>
  ${S.user && S.user.email_verified === false ? `<div class="verify" id="verifyBar" role="status">${T('verify_banner', { email: S.user.email })} <button class="btn sm" id="resendBtn">${T('verify_resend')}</button></div>` : ''}
  <header class="top">
    <div class="logo">🧠 NeuroLearn</div>
    <nav id="nav" aria-label="Main">${VIEWS.map(([v, i, k]) => `<button data-v="${v}">${i} ${T(k)}</button>`).join('')}</nav>
    <div class="chips"><span class="chip" id="chipStreak" role="status"></span><span class="chip" id="chipLvl" role="status"></span>
      ${CAM && CAM.supported ? `<button class="btn sm" id="camBtn" aria-pressed="false" aria-label="${T('cam_btn_title')}" title="${T('cam_btn_title')}">📷</button>` : ''}
      <button class="btn sm" id="themeBtn" aria-label="${T('toggle_theme')}" title="${T('toggle_theme')}">🌓</button></div>
  </header>
  <div class="xpbar" aria-hidden="true"><i id="xpFill"></i></div>
  <main id="view" tabindex="-1"></main>
  <div class="cambox" id="camBox" hidden role="region" aria-label="${T('cam_btn_title')}">
    <div class="camview"><video id="camVideo" playsinline muted aria-hidden="true"></video><canvas id="camCanvas" width="200" height="150" aria-hidden="true"></canvas></div>
    <div class="camrow"><span id="camLabel" aria-live="polite">…</span><button class="btn sm" id="camStop">${T('stop')}</button></div>
    <div class="ebars" id="ebars" role="group" aria-label="${T('cam_live')}"></div>
    <p class="fine">${T('cam_privacy')}</p></div>`;
  $$('#nav button').forEach(b => b.onclick = () => { S.view = b.dataset.v; renderView(); $('#view').focus({ preventScroll: true }); });
  $('#themeBtn').onclick = () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  const rb = $('#resendBtn'); if (rb) rb.onclick = async () => { try { await api('/api/auth/resend-verification', { method: 'POST' }); toast(t('verify_sent')); } catch (e) { toast(e.message, true); } };
  const cb = $('#camBtn'); if (cb) cb.onclick = toggleCam;
  $('#camStop').onclick = () => CAM && CAM.stop();
  updateChips(); renderView();
  if (CAM && S.cam.on) CAM.stop();
}
function updateChips() {
  const u = S.user; if (!u || !$('#chipStreak')) return;
  $('#chipStreak').textContent = '🔥 ' + u.streak;
  $('#chipLvl').textContent = '⭐ Lv ' + u.level + ' · ' + u.xp + ' XP';
  $('#xpFill').style.width = Math.min(100, ((u.xp - u.level_floor) / Math.max(1, u.level_next - u.level_floor)) * 100) + '%';
}
function renderView() {
  S.rv = (S.rv || 0) + 1;                      // a newer view invalidates slower, older ones
  clearInterval(S.timer);
  $$('#nav button').forEach(b => { const on = b.dataset.v === S.view; b.classList.toggle('on', on); if (on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  const fn = { dashboard: viewDashboard, practice: viewPractice, tutor: viewTutor, docs: viewDocs, classes: viewClasses, settings: viewSettings }[S.view];
  (async () => fn())().catch(e => { $('#view').innerHTML = `<div class="card err" role="alert">⚠️ ${esc(e.message)}</div>`; });
}
const subjectSelect = (id, label) => `<select id="${id}" aria-label="${esc(label)}">${subjectList().map(s => `<option value="${esc(s.id)}" ${s.id === S.subject ? 'selected' : ''}>${esc(s.title)}</option>`).join('')}</select>`;

/* ---------- dashboard ---------- */
function trendSvg(trend) {
  if (trend.length < 2) return `<p class="muted">${T('trend_none')}</p>`;
  const W = 300, H = 80, n = trend.length;
  const pts = trend.map((p, i) => [10 + i * (W - 20) / (n - 1), H - 10 - p.accuracy * (H - 20)]);
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${T('trend_title')}"><polyline fill="none" stroke="var(--accent)" stroke-width="2.5" points="${pts.map(p => p.join(',')).join(' ')}"/>
    ${pts.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="3.5" fill="var(--accent2)"><title>${trend[i].day}: ${pct(trend[i].accuracy)} (${trend[i].n})</title></circle>`).join('')}</svg>`;
}
function affectHtml(a) {
  if (!a.total) return `<p class="muted">${T('mood_none')}</p>`;
  const ent = Object.entries(a.states).sort((x, y) => y[1] - x[1]);
  return `<div class="affbar" role="img" aria-label="${T('mood_week')}">${ent.map(([k, v]) => `<i style="width:${v / a.total * 100}%;background:${STATE_COLOR[k] || '#888'}"></i>`).join('')}</div>
    <div class="legend">${ent.map(([k, v]) => `<span><span style="color:${STATE_COLOR[k] || '#888'}" aria-hidden="true">●</span> ${esc(stateLabel(k))} ${pct(v / a.total)}</span>`).join('')}</div>
    <p class="fine muted">${T('mood_minutes', { n: Math.round(a.total * 0.5) })}</p>`;
}
async function topicsCard() {
  const list = await api('/api/topics');
  return `<section class="card"><h2>${T('topics_title')}</h2><p class="muted">${T('topics_intro')}</p>
    ${S.llm ? '' : `<p class="banner">${T('topics_need_ai')}</p>`}
    <form id="topicForm" class="inline-form"><input id="topicIn" maxlength="80" aria-label="${T('topic_add')}" placeholder="${T('topic_ph')}"><button class="btn" type="submit">${T('topic_add')}</button></form>
    <form id="roadForm" class="inline-form"><input id="roadIn" maxlength="120" aria-label="${T('roadmap_title')}" placeholder="${T('roadmap_ph')}"><button class="btn primary" type="submit" ${S.llm ? '' : 'disabled'}>${T('roadmap_btn')}</button></form>
    <div id="roadMsg" class="muted" role="status"></div>
    ${list.length ? `<ul class="toplist">${list.map(x => `<li><span>${esc(x.name)}</span><button class="btn sm" data-deltopic="${x.id}" aria-label="${T('topic_delete')}: ${esc(x.name)}">✕</button></li>`).join('')}</ul>` : `<p class="muted">${T('topics_none')}</p>`}</section>`;
}
async function viewDashboard() {
  const rv = S.rv, v = $('#view'); v.innerHTML = `<div class="loading" role="status">${T('loading')}</div>`;
  const d = await api('/api/dashboard?subject=' + encodeURIComponent(S.subject));
  if (rv !== S.rv) return;
  S.user = d.user; S.llm = d.llm; cacheUser(); updateChips();
  const mine = S.subject === 'mine';
  const by = Object.fromEntries(d.concepts.map(c => [c.name, c]));
  const max = Math.max(1, ...d.activity.map(a => a.count));
  const topics = mine ? await topicsCard() : '';
  if (rv !== S.rv) return;
  v.innerHTML = `
  <h1>${T('hello', { name: d.user.name })}</h1>
  <div class="grid stats">
    <div class="stat"><small>${T('stat_mastery')}</small><b>${pct(d.overall.avg_mastery)}</b></div>
    <div class="stat"><small>${T('stat_accuracy')}</small><b>${d.overall.attempts ? pct(d.overall.accuracy) : '—'}</b></div>
    <div class="stat"><small>${T('goal_title')}</small><b>${d.goal.done >= d.goal.target ? T('goal_done') : T('goal_progress', { n: d.goal.done, g: d.goal.target })}</b>
      <div class="bar goalbar" role="progressbar" aria-label="${T('goal_title')}" aria-valuemin="0" aria-valuemax="${d.goal.target}" aria-valuenow="${Math.min(d.goal.done, d.goal.target)}"><i class="hi" style="width:${Math.min(100, d.goal.done / d.goal.target * 100)}%"></i></div></div>
    <div class="stat"><small>${T('stat_state')}</small><b>${esc(stateLabel(d.state))}</b></div>
  </div>
  ${d.llm ? '' : `<div class="banner">${t('ai_off')}</div>`}
  <div class="row">
    <div class="grow">
    ${topics}
    <section class="card">
      <div class="card-h"><h2>${T('knowledge_map')}</h2>${subjectSelect('dSubject', t('knowledge_map'))}</div>
      ${d.concepts.map(c => {
        const blockers = c.prereqs.filter(p => by[p] && by[p].mastery < 0.4);
        const cls = c.mastery >= 0.7 ? 'hi' : c.mastery >= 0.4 ? 'mid' : '';
        return `<div class="crow ${c.locked ? 'locked' : ''}">
          <div class="cname">${esc(c.name)}${c.due ? `<span class="tag due">${T('tag_review')}</span>` : ''}${c.locked ? `<span class="tag lock">${T('tag_locked', { names: blockers.join(', ') })}</span>` : ''}</div>
          <div class="bar" role="progressbar" aria-label="${esc(c.name)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(c.mastery * 100)}"><i class="${cls}" style="width:${Math.round(c.mastery * 100)}%"></i></div>
          <div class="cpct">${pct(c.mastery)}</div>
          <button class="btn sm" data-practice="${esc(c.name)}" aria-label="${T('practice_btn')}: ${esc(c.name)}">${T('practice_btn')}</button></div>`;
      }).join('') || `<p class="muted">${T('topics_none')}</p>`}
    </section>
    <section class="card"><h2>${T('achievements')} (${d.achievements.filter(a => a.earned).length}/${d.achievements.length})</h2>
      <div class="badges">${d.achievements.map(a => `<div class="badge ${a.earned ? '' : 'off'}" title="${esc(a.desc)}"><span aria-hidden="true">${a.icon}</span><b>${esc(t('ach_' + a.id + '_t'))}</b></div>`).join('')}</div></section>
    </div>
    <aside class="col" aria-label="Sidebar">
      <section class="card"><h2>${T('review_title')}</h2>
        ${d.due.length ? d.due.map(n => `<div class="duerow"><button class="btn sm" data-practice="${esc(n)}">${T('practice_btn')}</button> ${esc(n)}</div>`).join('') : `<p class="muted">${T('review_none')}</p>`}
      </section>
      <section class="card"><h2>${T('mood_week')}</h2>${affectHtml(d.affect)}</section>
      <section class="card trend"><h2>${T('trend_title')}</h2>${trendSvg(d.trend)}</section>
      <section class="card"><h2>${T('last14')}</h2>
        <div class="spark" role="img" aria-label="${T('last14')}">${d.activity.map(a => `<i class="${a.count ? '' : 'z'}" title="${a.day}: ${a.count}" style="height:${a.count ? Math.max(8, a.count / max * 100) : 5}%"></i>`).join('')}</div></section>
      <section class="card"><h2>${T('plan_title')}</h2>
        <div class="card-h"><select id="planDays" aria-label="${T('plan_title')}">${[3, 7, 14].map(n => `<option value="${n}" ${n === 7 ? 'selected' : ''}>${T('plan_days', { n })}</option>`).join('')}</select>
        <button class="btn primary sm" id="planBtn">${T('plan_generate')}</button></div><div id="planOut" class="muted" role="status">${T('plan_hint')}</div></section>
      <section class="card"><h2>${T('leaderboard')}</h2><div id="lb" class="lb muted">${T('loading')}</div></section>
    </aside>
  </div>`;
  $('#dSubject').onchange = e => { S.subject = e.target.value; S.focus = null; viewDashboard().catch(() => {}); };
  $$('[data-practice]').forEach(b => b.onclick = () => { S.focus = b.dataset.practice; S.mode = 'adaptive'; S.quiz = S.result = null; S.view = 'practice'; renderView(); });
  $('#planBtn').onclick = async () => {
    const out = $('#planOut'); out.textContent = t('thinking'); $('#planBtn').disabled = true;
    try { const r = await api('/api/plan', { method: 'POST', body: { subject: S.subject, days: +$('#planDays').value } }); out.className = ''; out.innerHTML = md(r.plan); }
    catch (e) { out.textContent = e.message; } finally { $('#planBtn').disabled = false; }
  };
  if (mine) {
    $('#topicForm').onsubmit = async e => { e.preventDefault(); const n = $('#topicIn').value.trim(); if (!n) return;
      try { await api('/api/topics', { method: 'POST', body: { name: n } }); toast(t('topic_added')); viewDashboard(); } catch (ex) { toast(ex.message, true); } };
    $('#roadForm').onsubmit = async e => { e.preventDefault(); const g = $('#roadIn').value.trim(); if (!g) return;
      $('#roadMsg').textContent = t('roadmap_building');
      try { const r = await api('/api/topics/roadmap', { method: 'POST', body: { goal: g } }); toast(t('roadmap_done', { n: r.added.length })); viewDashboard(); }
      catch (ex) { $('#roadMsg').textContent = ex.message; } };
    $$('[data-deltopic]').forEach(b => b.onclick = async () => { await api('/api/topics/' + b.dataset.deltopic, { method: 'DELETE' }); viewDashboard(); });
  }
  api('/api/leaderboard').then(lb => {
    $('#lb').innerHTML = lb.length ? lb.map((r, i) => `<div><span>${i + 1}. ${esc(r.name)}</span><span>Lv ${r.level} · ${r.xp} XP</span></div>`).join('') : T('lb_none');
  }).catch(() => {});
}

/* ---------- practice ---------- */
function viewPractice() {
  if (S.exam && S.exam.result) S.exam = null;          // a finished exam is dismissed when you come back
  $('#view').innerHTML = `<div class="narrow"><div class="card">
    <div class="card-h"><h2>${T('practice_title')}</h2>${subjectSelect('pSubject', t('practice_title'))}</div><div id="quizArea"></div></div></div>`;
  $('#pSubject').onchange = e => { S.subject = e.target.value; S.quiz = S.result = null; S.focus = null; S.mode = 'adaptive'; drawQuiz(); };
  if (S.focus && !S.quiz && !S.result) nextQuiz(S.focus, 'adaptive'); else drawQuiz();
}
async function nextQuiz(concept, mode) {
  if (mode) S.mode = mode;
  const area = $('#quizArea'); if (area) area.innerHTML = `<div class="loading" role="status">${T('building_q')}</div>`;
  try {
    S.quiz = S.mode === 'doc'
      ? await api('/api/quiz/from-docs', { method: 'POST' })
      : await api('/api/quiz/next', { method: 'POST', body: { subject: S.subject, concept: concept || null } });
    S.result = null; S.selected = null;
  } catch (e) { toast(e.message, true); S.quiz = null; }
  drawQuiz();
}
function askWhy(r) {
  const q = r.quiz;
  S.pendingAsk = t('why_prompt', { q: q.question, opts: q.options.map((o, i) => (i + 1) + ') ' + o).join(' | '), chosen: q.options[r.chosen], right: q.options[r.correct_index] });
  if (['cs', 'ee', 'me', 'law', 'sci', 'math'].includes(S.subject)) S.domain = S.subject;
  S.view = 'tutor'; renderView();
}
function drawQuiz() {
  clearInterval(S.timer);
  const a = $('#quizArea'); if (!a) return;
  if (S.exam) return drawExam(a);
  if (S.result) {
    const r = S.result, q = r.quiz;
    a.innerHTML = `<div class="result" id="resultBox" tabindex="-1" aria-live="polite"><h3>${T(r.correct ? 'correct' : 'wrong')}</h3>
      <h3 class="q">${esc(q.question)}</h3>
      <div class="opts">${q.options.map((o, i) => `<div class="opt ${i === r.correct_index ? 'right' : i === r.chosen ? 'wrong' : ''}"><b>${i + 1}</b><span>${esc(o)}${i === r.correct_index ? ' ✓' : i === r.chosen ? ' ✗' : ''}</span></div>`).join('')}</div>
      <p>${esc(r.explanation)}</p>
      <div class="delta">${r.tracked ? `<b>${esc(r.concept)}</b>: ${pct(r.mastery_before)} → <b>${pct(r.mastery_after)}</b>` : `📄 <b>${esc(r.concept)}</b> ${T('from_notes')}`} · ${T('xp_gain', { n: r.xp_gained })} · ${T('streak_days', { n: r.streak })} · ⏱ ${r.seconds}s</div>
      <div class="actions"><button class="btn primary" id="nextQ">${T('next_q')}</button>
        ${!r.correct && S.llm ? `<button class="btn" id="whyQ">${T('why_wrong')}</button>` : ''}${q.source === 'ai' && r.qkey ? `<button class="btn" id="repQ">${T('report_q')}</button>` : ''}<button class="btn" id="stopQ">${T('stop_practice')}</button></div></div>`;
    $('#nextQ').onclick = () => nextQuiz(S.focus); $('#stopQ').onclick = () => { S.result = null; S.focus = null; S.mode = 'adaptive'; drawQuiz(); };
    const w = $('#whyQ'); if (w) w.onclick = () => askWhy(r);
    const rp = $('#repQ'); if (rp) rp.onclick = async () => { rp.disabled = true; try { await api('/api/quiz/report', { method: 'POST', body: { qkey: r.qkey } }); toast(t('reported')); } catch (e) { toast(e.message, true); } };
    $('#resultBox').focus({ preventScroll: true });
  } else if (S.quiz) {
    const q = S.quiz; S.t0 = Date.now();
    a.innerHTML = `<div class="qmeta"><span class="tag">${q.source === 'doc' ? '📄 ' : ''}${esc(q.concept)}</span><span class="tag ${q.difficulty.toLowerCase()}">${T(DIFF[q.difficulty] || 'diff_medium')}</span>${q.source === 'ai' ? '<span class="tag">✨ AI</span>' : ''}<span class="timer" id="timer" aria-hidden="true">0s</span></div>
      <h3 class="q" id="qText">${esc(q.question)}</h3>
      <div class="opts" role="group" aria-labelledby="qText">${q.options.map((o, i) => `<button class="opt" data-i="${i}" aria-pressed="false"><b>${i + 1}</b><span>${esc(o)}</span></button>`).join('')}</div>
      <div class="actions"><button class="btn primary" id="submitQ" disabled>${T('submit')} (Enter)</button><button class="btn" id="skipQ">${T('skip')}</button></div>
      <p class="fine muted">${T('keyboard_hint')}</p>`;
    S.timer = setInterval(() => { const x = $('#timer'); if (x) x.textContent = Math.floor((Date.now() - S.t0) / 1000) + 's'; }, 1000);
    $$('.opt').forEach(b => b.onclick = () => selectOpt(+b.dataset.i));
    $('#submitQ').onclick = submitQ; $('#skipQ').onclick = () => nextQuiz(S.focus);
  } else {
    a.innerHTML = `<p>${T('practice_intro')}</p>
      ${S.focus ? `<p class="muted">${T('focus_label', { topic: S.focus })} <button class="btn sm" id="clrFocus" aria-label="${T('clear')}">✕</button></p>` : ''}
      <div class="actions"><button class="btn primary" id="startQ">${T('start_practice')}</button>
      <button class="btn" id="docQ" ${S.llm ? '' : `disabled title="${T('need_ai')}"`}>${T('notes_quiz')}</button></div>
      ${S.subject !== 'mine' ? `<div class="examcard"><h3>${T('exam_title')}</h3><p class="muted">${T('exam_intro')}</p><div class="inline-form">
        <label>${T('exam_len')} <select id="exN"><option>5</option><option selected>10</option><option>20</option></select></label>
        <label>${T('exam_mins')} <select id="exM"><option>10</option><option selected>15</option><option>30</option></select></label>
        <button class="btn primary" id="exStart">${T('exam_start')}</button></div></div>` : ''}`;
    const es = $('#exStart'); if (es) es.onclick = startExam;
    $('#startQ').onclick = () => nextQuiz(S.focus, 'adaptive'); $('#docQ').onclick = () => nextQuiz(null, 'doc');
    const c = $('#clrFocus'); if (c) c.onclick = () => { S.focus = null; drawQuiz(); };
  }
}
function selectOpt(i) {
  if (!S.quiz) return; S.selected = i;
  $$('.opt').forEach((b, k) => { b.classList.toggle('sel', k === i); b.setAttribute('aria-pressed', k === i ? 'true' : 'false'); });
  const s = $('#submitQ'); if (s) s.disabled = false;
}
async function submitQ() {
  if (!S.quiz || S.selected == null) return;
  const btn = $('#submitQ'); btn.disabled = true;
  try {
    const r = await api('/api/quiz/answer', { method: 'POST', body: { quiz_id: S.quiz.quiz_id, choice: S.selected } });
    S.result = { ...r, chosen: S.selected, quiz: S.quiz }; S.quiz = null;
    Object.assign(S.user, { xp: r.xp, level: r.level, level_floor: r.level_floor, level_next: r.level_next, streak: r.streak });
    updateChips();
  } catch (e) { toast(e.message, true); S.quiz = null; }
  drawQuiz();
}
document.addEventListener('keydown', e => {
  if (S.view !== 'practice' || !S.user || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  if (S.exam && !S.exam.result) { if (e.key >= '1' && e.key <= '4' && +e.key <= S.exam.qs[S.exam.i].options.length) { S.exam.ans[S.exam.i] = +e.key - 1; drawExam($('#quizArea')); } else if (e.key === 'Enter' && e.target.tagName !== 'BUTTON') $('#exNext').click(); return; }
  if (S.quiz && e.key >= '1' && e.key <= '4') selectOpt(+e.key - 1);
  else if (e.key === 'Enter' && e.target.tagName !== 'BUTTON') { if (S.quiz) submitQ(); else if (S.result) nextQuiz(S.focus); }
});

/* ---------- tutor chat (text + voice) ---------- */
let rec = null, histPromise = null;
function loadHistory() {                         // one shared fetch: viewTutor and sendChat both wait for it
  if (S.chatLoaded) return Promise.resolve();
  if (!histPromise) histPromise = api('/api/chat/history').then(h => { S.chat = h; S.chatLoaded = true; }).finally(() => { histPromise = null; });
  return histPromise;
}
async function viewTutor() {
  const rv = S.rv;
  $('#view').innerHTML = `<div class="chatwrap card">
    <div class="card-h"><h2>${T('tutor_title')}</h2>
      <label class="chk"><input type="checkbox" id="useDocs" ${S.useDocs ? 'checked' : ''}> ${T('use_docs')}</label>
      ${VOICE && VOICE.tts ? `<label class="chk"><input type="checkbox" id="autoSpeak" ${prefs.autoSpeak ? 'checked' : ''}> ${T('auto_speak')}</label>` : ''}
      <label class="chk" for="domSel">${T('dom_label')}:</label><select id="domSel">${DOMAIN_KEYS().map(k => `<option value="${k}" ${k === S.domain ? 'selected' : ''}>${esc(k === 'auto' ? t('dom_auto') : t('dom_' + k))}</option>`).join('')}</select>
      <button class="btn sm" id="clearChat">${T('clear_chat')}</button></div>
    <p class="disc" id="disc" role="note"></p>
    <div class="moods" id="moods" role="group" aria-label="${T('how_feel')}"><span class="muted">${T('how_feel')}</span>${['auto', ...MOOD_KEYS].map(k => `<button class="mood ${S.mood === k ? 'on' : ''}" data-m="${k}" aria-pressed="${S.mood === k}">${esc(stateLabel(k))}</button>`).join('')}<span class="hint" id="autoHint">${esc(autoHint())}</span></div>
    <div class="msgs" id="msgs" role="log" aria-live="polite"></div>
    <div id="photoPrev" class="photoprev"></div>
    <form id="chatForm">${S.config.vision ? `<button type="button" class="btn" id="photoBtn" aria-label="${T('photo_btn')}" title="${T('photo_btn')}">🖼️</button><input type="file" id="photoIn" accept="image/*" hidden>` : ''}${VOICE && VOICE.stt ? `<button type="button" class="btn" id="micBtn" aria-label="${T('mic_title')}" title="${T('mic_title')}">🎤</button>` : ''}<textarea id="chatIn" rows="1" aria-label="${T('chat_ph')}" placeholder="${T('chat_ph')}"></textarea><button class="btn primary" id="sendBtn">${T('send')}</button></form></div>`;
  const updDisc = () => { const k = 'disc_' + S.domain; $('#disc').textContent = I18N.strings.en[k] ? t(k) : ''; $('#disc').hidden = !I18N.strings.en[k]; };
  $('#domSel').onchange = e => { S.domain = e.target.value; updDisc(); }; updDisc();
  $('#useDocs').onchange = e => S.useDocs = e.target.checked;
  const as = $('#autoSpeak'); if (as) as.onchange = e => { prefs.autoSpeak = e.target.checked; savePrefs(); if (!e.target.checked) VOICE.stop(); };
  $$('.mood').forEach(b => b.onclick = () => { S.mood = b.dataset.m; $$('.mood').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); }); });
  $('#clearChat').onclick = async () => { await api('/api/chat/history', { method: 'DELETE' }); S.chat = []; drawMsgs(); };
  $('#msgs').onclick = e => {
    const b = e.target.closest('.spk'); if (!b) return;
    if (VOICE.speaking()) VOICE.stop(); else speakText(S.chat[+b.dataset.spk].content);
  };
  const inp = $('#chatIn');
  inp.oninput = () => { inp.style.height = 'auto'; inp.style.height = Math.min(140, inp.scrollHeight) + 'px'; };
  inp.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('#chatForm').requestSubmit(); } };
  $('#chatForm').onsubmit = sendChat;
  const pb = $('#photoBtn');
  if (pb) {
    const showPhoto = () => { $('#photoPrev').innerHTML = S.photo ? `<img class="thumb" alt="" src="${S.photo}"><button type="button" class="btn sm" id="photoRm">${T('photo_remove')}</button>` : ''; const r = $('#photoRm'); if (r) r.onclick = () => { S.photo = null; showPhoto(); }; };
    pb.onclick = () => $('#photoIn').click();
    $('#photoIn').onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return;
      try { S.photo = await shrinkImage(f); if (S.photo.length > 5000000) { S.photo = null; toast(t('photo_big'), true); } showPhoto(); } catch (ex) { toast(ex.message, true); } };
    showPhoto();
  }
  const mic = $('#micBtn');
  if (mic) mic.onclick = () => {
    if (rec) { rec.stop(); return; }
    VOICE.stop(); mic.classList.add('on');
    const done = () => { rec = null; const m = $('#micBtn'); if (m) m.classList.remove('on'); };
    rec = VOICE.listen(S.user.language, ({ text, final }) => { inp.value = text; if (final) $('#chatForm').requestSubmit(); }, done, e => { done(); toast(e.message, true); });
    if (!rec) mic.classList.remove('on');
  };
  await loadHistory();
  if (rv !== S.rv) return;
  drawMsgs();
  if (S.pendingAsk) { const x = S.pendingAsk; S.pendingAsk = null; inp.value = x; $('#chatForm').requestSubmit(); }
}
function drawMsgs() {
  const box = $('#msgs'); if (!box) return;
  box.innerHTML = S.chat.length ? S.chat.map((m, i) => m.role === 'user'
    ? `<div class="bubble user">${m.img ? `<img class="thumb" alt="" src="${m.img}">` : ''}${esc(m.content)}</div>`
    : `<div class="bubble ${m.typing ? 'typing' : ''}">${m.typing ? T('thinking') : md(m.content)}${m.typing ? '' : `<button class="spk" data-spk="${i}" aria-label="${T('speak_title')}" title="${T('speak_title')}">🔊</button>`}${m.sources && m.sources.length ? `<span class="src">📚 ${m.sources.map(esc).join(', ')}</span>` : ''}</div>`).join('')
    : `<p class="muted">${T('chat_empty')}</p>`;
  box.scrollTop = box.scrollHeight;
}
async function streamChat(body, onDelta) {
  const res = await fetch('/api/chat/stream', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + S.token }, body: JSON.stringify(body) });
  if (!res.ok) {
    let d = null; try { d = (await res.json()).detail; } catch (e) { /* no body */ }
    if (res.status === 401) logout(true);
    throw new Error(typeof d === 'string' ? d : 'Request failed');
  }
  if ((res.headers.get('content-type') || '').includes('application/json')) return res.json();   // offline / unverified notice
  const reader = res.body.getReader(), dec = new TextDecoder(); let buf = '', final = null;
  for (;;) {
    const { value, done } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true }); let i;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const ev = buf.slice(0, i); buf = buf.slice(i + 2); if (!ev.startsWith('data:')) continue;
      let d; try { d = JSON.parse(ev.slice(5)); } catch (e) { continue; }
      if (d.delta) onDelta(d.delta); if (d.done) final = d;
    }
  }
  return final;
}
function shrinkImage(file) {                                 // photo -> JPEG <= 1280px, so uploads stay small and fast
  return new Promise((resolve, reject) => {
    const img = new Image(), url = URL.createObjectURL(file);
    img.onload = () => { const k = Math.min(1, 1280 / Math.max(img.width, img.height)), c = document.createElement('canvas');
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url); resolve(c.toDataURL('image/jpeg', 0.85)); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('bad image')); }; img.src = url;
  });
}
async function sendChat(e) {
  e.preventDefault();
  const inp = $('#chatIn'); let text = inp.value.trim();
  if (S.photo && !text) text = t('photo_prompt');
  if (!text || S.sending) return;
  if (VOICE) VOICE.stop();
  S.sending = true; await loadHistory().catch(() => {});
  if (!$('#chatIn')) { S.sending = false; return; }
  inp.value = ''; inp.style.height = 'auto'; $('#sendBtn').disabled = true;
  const msg = { role: 'assistant', content: '', typing: true }, photo = S.photo; S.photo = null; const pv = $('#photoPrev'); if (pv) pv.innerHTML = '';
  S.chat.push({ role: 'user', content: text, img: photo }); S.chat.push(msg); drawMsgs();
  let raf = 0; const redraw = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; drawMsgs(); }); };
  try {
    const r = await streamChat({ message: text, mood: effectiveMood(), use_docs: S.useDocs, concept: S.focus, domain: S.domain, image: photo },
      d => { msg.typing = false; msg.content += d; redraw(); });
    msg.typing = false; msg.content = r.reply; msg.sources = r.sources;
    if (prefs.autoSpeak && r.mode === 'ai') speakText(r.reply);
  } catch (ex) { msg.typing = false; msg.content = '⚠️ ' + (ex.network || ex instanceof TypeError ? t('net_error') : ex.message); }
  S.sending = false; const b = $('#sendBtn'); if (b) b.disabled = false; drawMsgs();
}

/* ---------- documents ---------- */
async function viewDocs() {
  $('#view').innerHTML = `<div class="narrow"><div class="card"><h2>${T('docs_title')}</h2>
    <p class="muted">${T('docs_desc')}</p>
    <div class="drop"><label for="fileIn" class="muted">${T('docs_hint')}</label><br><input type="file" id="fileIn" accept=".pdf,.txt,.md"><div id="upState" class="muted" role="status"></div></div>
    <div id="docList"><div class="loading">${T('loading')}</div></div></div></div>`;
  $('#fileIn').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const st = $('#upState'); st.textContent = t('uploading', { name: f.name });
    const form = new FormData(); form.append('file', f);
    try { const r = await api('/api/docs', { method: 'POST', form }); toast(t('docs_uploaded', { name: r.name, n: r.chunks })); }
    catch (ex) { toast(ex.message, true); }
    e.target.value = ''; st.textContent = ''; drawDocs();
  };
  drawDocs();
}
async function drawDocs() {
  const box = $('#docList'); if (!box) return;
  const docs = await api('/api/docs');
  box.innerHTML = docs.length ? docs.map(d => `<div class="doc"><div><b>${esc(d.name)}</b><div class="muted">${T('chunks_n', { n: d.chunks })} · ${esc(d.created_at.slice(0, 10))}</div></div><button class="btn sm danger" data-del="${d.id}" aria-label="${T('delete')}: ${esc(d.name)}">${T('delete')}</button></div>`).join('')
    : `<p class="muted">${T('docs_none')}</p>`;
  $$('[data-del]').forEach(b => b.onclick = async () => { await api('/api/docs/' + b.dataset.del, { method: 'DELETE' }); drawDocs(); });
}

/* ---------- classes (teachers / schools) ---------- */
const fmtPct = x => (x == null ? '—' : pct(x));
async function viewClasses() {
  const rv = S.rv, u = S.user;
  const c = await api('/api/classes'); if (rv !== S.rv) return;
  const isT = u.role === 'teacher';
  $('#view').innerHTML = `<div class="narrow"><div class="card"><h2>${T('cls_title')}</h2><p class="fine muted">${T('cls_privacy')}</p>
    <h3>${T('cls_join_h')}</h3><form id="joinForm" class="inline-form"><input id="joinIn" maxlength="12" aria-label="${T('cls_code_ph')}" placeholder="${T('cls_code_ph')}" autocapitalize="characters"><button class="btn primary" type="submit">${T('cls_join')}</button></form>
    <h3>${T('cls_mine')}</h3>${c.joined.length ? `<ul class="toplist">${c.joined.map(x => `<li><span>${esc(x.name)} <span class="muted">· ${esc(x.teacher)}</span></span><button class="btn sm" data-leave="${x.id}">${T('cls_leave')}</button></li>`).join('')}</ul>` : `<p class="muted">${T('cls_none')}</p>`}</div>
    <div class="card"><h2>${T('cls_teaching')}</h2>
    ${isT ? `<form id="clsForm" class="inline-form"><input id="clsIn" maxlength="60" aria-label="${T('cls_create_h')}" placeholder="${T('cls_name_ph')}"><button class="btn primary" type="submit">${T('cls_create')}</button></form>` : `<p class="muted">${T('cls_teacher_only')}</p>`}
    ${c.teaching.length ? c.teaching.map(x => `<div class="clsrow"><div><b>${esc(x.name)}</b> <span class="tag">${T('cls_code', { code: x.code })}</span> <span class="muted">${T('cls_students_n', { n: x.students })}</span></div>
      <div class="actions"><button class="btn sm" data-open="${x.id}">${T('cls_col_student')}</button><button class="btn sm danger" data-delcls="${x.id}">${T('cls_delete')}</button></div></div>`).join('') : (isT ? `<p class="muted">${T('cls_none')}</p>` : '')}
    <div id="clsDetail"></div></div></div>`;
  $('#joinForm').onsubmit = async e => { e.preventDefault(); const code = $('#joinIn').value.trim(); if (!code) return;
    try { const r = await api('/api/classes/join', { method: 'POST', body: { code } }); toast(t('cls_joined_ok', { name: r.name })); viewClasses(); } catch (ex) { toast(ex.message, true); } };
  $$('[data-leave]').forEach(b => b.onclick = async () => { await api('/api/classes/' + b.dataset.leave + '/leave', { method: 'DELETE' }); viewClasses(); });
  const cf = $('#clsForm'); if (cf) cf.onsubmit = async e => { e.preventDefault(); const n = $('#clsIn').value.trim(); if (!n) return;
    try { await api('/api/classes', { method: 'POST', body: { name: n } }); viewClasses(); } catch (ex) { toast(ex.message, true); } };
  $$('[data-delcls]').forEach(b => b.onclick = async () => { if (typeof confirm === 'function' && !confirm(t('cls_confirm_delete'))) return; await api('/api/classes/' + b.dataset.delcls, { method: 'DELETE' }); viewClasses(); });
  $$('[data-open]').forEach(b => b.onclick = () => openClass(+b.dataset.open));
}
async function openClass(id) {
  const d = await api('/api/classes/' + id + '/students'), box = $('#clsDetail');
  box.innerHTML = `<h3>${esc(d.class.name)}</h3>
    ${d.weak_topics.length ? `<h4>${T('cls_weak_topics')}</h4><ul class="toplist">${d.weak_topics.map(w => `<li><span>${esc(w.concept)}</span><span class="muted">${fmtPct(w.avg)} · ${T('cls_students_n', { n: w.students })}</span></li>`).join('')}</ul>` : ''}
    ${d.students.length ? `<div class="tablewrap"><table class="grid-table"><caption class="sr">${esc(d.class.name)}</caption><thead><tr>${['cls_col_student', 'cls_col_mastery', 'cls_col_accuracy', 'cls_col_answered', 'cls_col_active', 'cls_col_weak', 'cls_col_due', ''].map(k => `<th scope="col">${k ? T(k) : `<span class="sr">${T('cls_remove')}</span>`}</th>`).join('')}</tr></thead><tbody>
      ${d.students.map(s => `<tr><th scope="row">${esc(s.name)}</th><td>${fmtPct(s.avg_mastery)}</td><td>${fmtPct(s.accuracy)}</td><td>${s.attempts}</td><td>${esc(s.last_active || '—')}</td><td>${esc(s.weakest || '—')}</td><td>${s.due}</td><td><button class="btn sm" data-rm="${s.id}" aria-label="${T('cls_remove')}: ${esc(s.name)}">✕</button></td></tr>`).join('')}</tbody></table></div>` : `<p class="muted">${T('cls_no_students')}</p>`}`;
  $$('[data-rm]', box).forEach(b => b.onclick = async () => { await api(`/api/classes/${id}/members/${b.dataset.rm}`, { method: 'DELETE' }); openClass(id); });
}

/* ---------- timed mock exam ---------- */
const mmss = ms => { const s = Math.max(0, Math.ceil(ms / 1000)); return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); };
async function startExam() {
  const n = +$('#exN').value, minutes = +$('#exM').value;
  try {
    const r = await api('/api/exam/start', { method: 'POST', body: { subject: S.subject, n, minutes } });
    S.exam = { id: r.exam_id, qs: r.questions, i: 0, ans: new Array(r.n).fill(null), deadline: Date.now() + r.minutes * 60000, result: null };
    clearInterval(S.examTimer);
    S.examTimer = setInterval(() => { const x = S.exam; if (!x || x.result) { clearInterval(S.examTimer); return; }
      const left = x.deadline - Date.now(), el = $('#examTimer'); if (el) el.textContent = mmss(left);
      if (left <= 0) { toast(t('exam_time_up'), true); submitExam(); } }, 1000);
    drawQuiz();
  } catch (e) { toast(e.message, true); }
}
async function submitExam() {
  const x = S.exam; if (!x || x.result || x.submitting) return; x.submitting = true;
  try {
    const r = await api(`/api/exam/${x.id}/submit`, { method: 'POST', body: { answers: x.ans } });
    x.result = r; clearInterval(S.examTimer);
    Object.assign(S.user, { xp: r.xp, streak: r.streak }); const lv = Math.floor(Math.sqrt(r.xp / 50)) + 1; Object.assign(S.user, { level: lv, level_floor: (lv - 1) ** 2 * 50, level_next: lv ** 2 * 50 }); updateChips();
  } catch (e) { toast(e.message, true); S.exam = null; }
  drawQuiz();
}
function drawExam(a) {
  const x = S.exam;
  if (x.result) {
    const r = x.result;
    a.innerHTML = `<div class="result" id="resultBox" tabindex="-1"><h3>${T('exam_score', { c: r.score, n: r.total, p: r.percent + '%' })}</h3>
      <p class="muted">${T('xp_gain', { n: r.xp_gained })} · ${T('streak_days', { n: r.streak })}</p>
      <h4>${T('exam_report')}</h4><div class="tablewrap"><table class="grid-table"><thead><tr><th scope="col">${T('cls_weak_topics').slice(0, 0)}#</th><th scope="col">${T('cls_col_mastery')}</th></tr></thead><tbody>
      ${r.by_topic.map(t_ => `<tr><th scope="row">${esc(t_.concept)}</th><td>${t_.correct} / ${t_.total}</td></tr>`).join('')}</tbody></table></div>
      <div class="reviewlist">${r.review.map((q, k) => `<details><summary>${q.correct ? '✅' : '❌'} ${k + 1}. ${esc(q.question)}</summary><p>${q.options.map((o, i) => `<span class="${i === q.correct_index ? 'rt' : i === q.chosen ? 'wr' : ''}">${i + 1}) ${esc(o)}${i === q.correct_index ? ' ✓' : i === q.chosen ? ' ✗' : ''}</span>`).join('<br>')}</p><p class="muted">${esc(q.explanation)}</p></details>`).join('')}</div>
      <div class="actions">${r.weakest ? `<button class="btn primary" id="exWeak">${T('exam_weak')}</button>` : ''}<button class="btn" id="exAgain">${T('exam_again')}</button></div></div>`;
    const w = $('#exWeak'); if (w) w.onclick = () => { S.exam = null; S.focus = r.weakest; S.mode = 'adaptive'; S.quiz = S.result = null; nextQuiz(r.weakest, 'adaptive'); };
    $('#exAgain').onclick = () => { S.exam = null; drawQuiz(); };
    $('#resultBox').focus({ preventScroll: true }); return;
  }
  const q = x.qs[x.i], last = x.i === x.qs.length - 1;
  a.innerHTML = `<div class="qmeta"><span class="tag">${T('exam_q', { i: x.i + 1, n: x.qs.length })}</span><span class="timer" id="examTimer" role="timer" aria-label="${T('exam_left')}">${mmss(x.deadline - Date.now())}</span></div>
    <h3 class="q" id="qText">${esc(q.question)}</h3>
    <div class="opts" role="group" aria-labelledby="qText">${q.options.map((o, i) => `<button class="opt ${x.ans[x.i] === i ? 'sel' : ''}" data-i="${i}" aria-pressed="${x.ans[x.i] === i}"><b>${i + 1}</b><span>${esc(o)}</span></button>`).join('')}</div>
    <div class="actions"><button class="btn primary" id="exNext">${T(last ? 'exam_finish' : 'exam_next')}</button></div><p class="fine muted">${T('keyboard_hint')}</p>`;
  $$('.opt').forEach(b => b.onclick = () => { x.ans[x.i] = +b.dataset.i; drawExam(a); });
  $('#exNext').onclick = () => { if (last) submitExam(); else { x.i++; drawExam(a); } };
}

/* ---------- settings ---------- */
function viewSettings() {
  const u = S.user;
  $('#view').innerHTML = `<div class="narrow"><div class="card"><h2>${T('settings_title')}</h2>
    <form id="setForm">
      <div class="field"><label for="setName">${T('set_name')}</label><input id="setName" name="name" value="${esc(u.name)}" maxlength="60"></div>
      <div class="field"><label for="setUI">${T('ui_lang')}</label><select id="setUI">${Object.entries(I18N.langs).map(([k, l]) => `<option value="${k}" ${k === UI ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}</select></div>
      <div class="field"><label for="setAI">${T('ai_lang')}</label><select id="setAI" name="language">${S.config.languages.map(l => `<option ${l === u.language ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select></div>
      <div class="field"><label for="setGoal">${T('goal_set')}</label><input id="setGoal" name="goal" type="number" min="1" max="200" value="${u.daily_goal || 10}"></div>
      <div class="field"><label for="setRole">${T('role_set')}</label><select id="setRole" name="role"><option value="student" ${u.role !== 'teacher' ? 'selected' : ''}>${T('role_student')}</option><option value="teacher" ${u.role === 'teacher' ? 'selected' : ''}>${T('role_teacher')}</option></select></div>
      <div class="field"><label class="chk"><input type="checkbox" name="lb" ${u.show_on_leaderboard ? 'checked' : ''}> ${T('lb_opt')}</label></div>
      <div class="actions"><button class="btn primary" type="submit">${T('save')}</button>${S.installEvt ? `<button class="btn" type="button" id="installBtn">${T('install_app')}</button>` : ''}</div></form></div>
    ${VOICE && VOICE.tts ? `<div class="card"><h2>${T('voice_title')}</h2>
      <div class="field"><label for="voiceSel">${T('voice_label')}</label><select id="voiceSel"><option value="">${T('voice_auto')}</option></select></div>
      <div class="field"><label for="rateIn">${T('voice_speed')}: <span id="rateVal">${(+prefs.rate).toFixed(1)}x</span></label><input type="range" id="rateIn" min="0.6" max="1.6" step="0.1" value="${prefs.rate}"></div>
      <div class="actions"><button class="btn" id="voiceTest" type="button">${T('voice_test')}</button></div></div>` : ''}
    <div class="card"><h2>${T('privacy_title')}</h2>
      <p class="muted">${T('privacy_text')}</p>
      <div class="field"><label class="chk"><input type="checkbox" id="logAff" ${prefs.logAffect ? 'checked' : ''}> ${T('log_mood')}</label></div>
      <div class="actions"><button class="btn" id="clrAff">${T('clear_mood')}</button><button class="btn" id="exportBtn">${T('export_data')}</button></div></div>
    <div class="card"><h2>${T('account_title')}</h2><div class="actions"><button class="btn danger" id="delBtn">${T('delete_account')}</button><button class="btn" id="outBtn">${T('logout')}</button></div>
      <p class="fine"><a href="/privacy" target="_blank" rel="noopener">${T('privacy')}</a> · <a href="/terms" target="_blank" rel="noopener">${T('terms')}</a></p></div></div>`;
  $('#setUI').onchange = e => setUI(e.target.value);
  $('#setForm').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try {
      const r = await api('/api/me', { method: 'PATCH', body: { name: f.elements.name.value.trim() || u.name, language: f.elements.language.value, show_on_leaderboard: f.elements.lb.checked, role: f.elements.role.value, daily_goal: Math.max(1, Math.min(200, +f.elements.goal.value || 10)) } });
      S.user = r.user; updateChips(); toast(t('saved'));
    } catch (ex) { toast(ex.message, true); }
  };
  const ib = $('#installBtn'); if (ib) ib.onclick = async () => { S.installEvt.prompt(); await S.installEvt.userChoice; S.installEvt = null; renderView(); };
  if (VOICE && VOICE.tts) {
    const fill = () => {
      const sel = $('#voiceSel'); if (!sel) return;
      sel.innerHTML = `<option value="">${T('voice_auto')}</option>` +
        VOICE.voices().map(v => `<option value="${esc(v.name)}" ${v.name === prefs.voice ? 'selected' : ''}>${esc(v.name)} (${esc(v.lang)})</option>`).join('');
    };
    fill(); if (window.speechSynthesis) speechSynthesis.onvoiceschanged = fill;
    $('#voiceSel').onchange = e => { prefs.voice = e.target.value; savePrefs(); };
    $('#rateIn').oninput = e => { prefs.rate = +e.target.value; $('#rateVal').textContent = prefs.rate.toFixed(1) + 'x'; savePrefs(); };
    $('#voiceTest').onclick = () => VOICE.speak(t('voice_test_text'), { language: aiLangOf(UI), name: prefs.voice, rate: +prefs.rate || 1 });
  }
  $('#logAff').onchange = e => { prefs.logAffect = e.target.checked; savePrefs(); };
  $('#clrAff').onclick = async () => { await api('/api/affect', { method: 'DELETE' }); toast(t('mood_cleared')); };
  $('#exportBtn').onclick = async () => {
    const data = await api('/api/me/export');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
    a.download = 'neurolearn-my-data.json'; a.click(); URL.revokeObjectURL(a.href);
  };
  $('#delBtn').onclick = async () => {
    if (prompt(t('delete_prompt')) !== 'DELETE') return;
    await api('/api/me', { method: 'DELETE' }); logout(false); toast(t('account_deleted'));
  };
  $('#outBtn').onclick = () => logout(false);
}

/* ---------- PWA + connectivity ---------- */
window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); S.installEvt = e; });
window.addEventListener('appinstalled', () => { S.installEvt = null; toast(t('installed')); });
window.addEventListener('online', () => { const n = $('#net'); if (n) n.hidden = true; });
window.addEventListener('offline', () => { const n = $('#net'); if (n) n.hidden = false; });
window.addEventListener('hashchange', () => { if (!S.user) render(); });
if ('serviceWorker' in navigator) window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}));

boot();
