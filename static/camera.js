'use strict';
/* NLCam - emotion sensing that runs 100% inside the browser (face-api.js, tiny models served from /static).
   The video never leaves the device. Only a coarse text label (e.g. "confused") is ever used by the app. */
(function () {
  const MAP = { happy: 'confident', surprised: 'curious', neutral: 'steady', sad: 'confused',
                angry: 'frustrated', fearful: 'stressed', disgusted: 'bored' };
  const KEYS = Object.keys(MAP);
  const WINDOW = 5, MIN_CONF = 0.45, AWAY_AFTER = 4, TICK_MS = 700;
  const st = { on: false, stream: null, video: null, timer: null, win: [], misses: 0,
               label: null, raw: null, conf: 0, face: false, listeners: [], scores: null, box: null };
  let ready = null;

  function loadScript(src) {
    return new Promise((res, rej) => {
      if (window.faceapi) return res();
      const s = document.createElement('script');
      s.src = src; s.onload = res; s.onerror = () => rej(new Error('Emotion model files load nahi hui'));
      document.head.appendChild(s);
    });
  }
  function ensureModels() {
    if (!ready) {
      ready = (async () => {
        await loadScript('/static/vendor/face-api.js');
        const fa = window.faceapi; let ok = false;
        try { ok = await fa.tf.setBackend('webgl'); } catch (e) { ok = false; }
        if (!ok) await fa.tf.setBackend('cpu');
        await fa.tf.ready();
        await fa.nets.tinyFaceDetector.loadFromUri('/static/models');
        await fa.nets.faceExpressionNet.loadFromUri('/static/models');
      })().catch(e => { ready = null; throw e; });
    }
    return ready;
  }

  /* one detection on a <video>/<img>/<canvas>; returns {raw, conf, scores} or null when no face */
  async function analyze(el) {
    await ensureModels();
    const fa = window.faceapi;
    const r = await fa.detectSingleFace(el, new fa.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.5 })).withFaceExpressions();
    if (!r) return null;
    let raw = 'neutral', p = 0;
    for (const k of KEYS) if (r.expressions[k] > p) { p = r.expressions[k]; raw = k; }
    const bx = r.detection.box;
    return { raw, conf: p, scores: Object.fromEntries(KEYS.map(k => [k, r.expressions[k]])), box: { x: bx.x, y: bx.y, w: bx.width, h: bx.height } };
  }

  function smooth(sample) {
    st.win.push(sample); if (st.win.length > WINDOW) st.win.shift();
    const tally = {};
    for (const s of st.win) tally[s.raw] = (tally[s.raw] || 0) + s.conf;
    const best = Object.entries(tally).sort((a, b) => b[1] - a[1])[0];
    const avg = best[1] / st.win.filter(s => s.raw === best[0]).length;
    return avg >= MIN_CONF ? best[0] : 'neutral';
  }
  function emit() { const snap = NLCam.state(); st.listeners.forEach(fn => { try { fn(snap); } catch (e) { /* ignore */ } }); }

  async function tick() {
    if (!st.on) return;
    try {
      const s = st.video.readyState >= 2 ? await analyze(st.video) : null;
      if (s) {
        st.misses = 0; st.face = true; st.raw = smooth(s); st.conf = s.conf; st.label = MAP[st.raw]; st.scores = s.scores; st.box = s.box;
      } else if (++st.misses >= AWAY_AFTER) {
        st.face = false; st.label = 'away'; st.raw = null; st.win = []; st.scores = null; st.box = null;
      }
      emit();
    } catch (e) { /* skip this frame */ }
    if (st.on) st.timer = setTimeout(tick, TICK_MS);
  }

  const NLCam = {
    supported: !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
    map: MAP,
    analyze,
    onUpdate(fn) { st.listeners.push(fn); },
    state() { return { on: st.on, label: st.label, raw: st.raw, conf: st.conf, face: st.face, scores: st.scores, box: st.box,
                       vw: st.video ? st.video.videoWidth : 0, vh: st.video ? st.video.videoHeight : 0 }; },
    async start(videoEl) {
      if (st.on) return;
      if (!NLCam.supported) throw new Error('Is browser me camera support nahi hai (HTTPS ya localhost chahiye).');
      try {
        st.stream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240, facingMode: 'user' }, audio: false });
      } catch (e) {
        throw new Error(e && e.name === 'NotAllowedError' ? 'Camera permission nahi mili.' : 'Camera nahi mila: ' + (e && e.message || e));
      }
      st.video = videoEl; videoEl.srcObject = st.stream; videoEl.muted = true;
      try { await videoEl.play(); } catch (e) { /* autoplay quirks: ignore */ }
      try { await ensureModels(); } catch (e) { NLCam.stop(); throw e; }
      st.on = true; st.win = []; st.misses = 0; st.label = null; st.face = false;
      emit(); tick();
    },
    stop() {
      st.on = false; clearTimeout(st.timer);
      if (st.stream) st.stream.getTracks().forEach(t => t.stop());
      if (st.video) st.video.srcObject = null;
      st.stream = null; st.label = null; st.raw = null; st.face = false; st.win = [];
      emit();
    },
  };
  window.NLCam = NLCam;
})();
