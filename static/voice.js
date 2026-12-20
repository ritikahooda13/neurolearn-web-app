'use strict';
/* NLVoice - text-to-speech and speech-to-text using the browser's built-in engines (no server, no install). */
(function () {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  const LANG = { English: 'en-US', Hinglish: 'hi-IN', Hindi: 'hi-IN', Spanish: 'es-ES', French: 'fr-FR', Portuguese: 'pt-BR', German: 'de-DE',
    Arabic: 'ar-SA', Bengali: 'bn-IN', Chinese: 'zh-CN', Japanese: 'ja-JP', Russian: 'ru-RU', Indonesian: 'id-ID', Turkish: 'tr-TR',
    Urdu: 'ur-PK', Swahili: 'sw-KE', Tamil: 'ta-IN', Telugu: 'te-IN', Marathi: 'mr-IN' };

  /* make markdown/emoji/code speakable */
  function clean(t) {
    return String(t || '')
      .replace(/```[\s\S]*?```/g, ' code block. ')
      .replace(/`([^`]*)`/g, '$1').replace(/\*\*([^*]+)\*\*/g, '$1').replace(/[*_#>]+/g, ' ')
      .replace(/\p{Extended_Pictographic}/gu, ' ').replace(/\[Source:[^\]]*\]/g, '')
      .replace(/\s+/g, ' ').trim();
  }
  function chunks(text, max = 180) {
    const out = []; let cur = '';
    for (const s of text.split(/(?<=[.!?।])\s+/)) {
      if ((cur + ' ' + s).length > max && cur) { out.push(cur); cur = s; } else cur = (cur + ' ' + s).trim();
    }
    if (cur) out.push(cur);
    return out.flatMap(c => c.length > max * 1.5 ? c.match(new RegExp('.{1,' + max + '}(\\s|$)', 'g')) || [c] : [c]);
  }
  function voices() { return synth ? synth.getVoices() : []; }
  function pick(lang, name) {
    const vs = voices();
    return vs.find(v => name && v.name === name) || vs.find(v => v.lang === lang) ||
           vs.find(v => v.lang && v.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase())) || null;
  }

  const NLVoice = {
    tts: !!synth, stt: !!SR, clean, chunks, voices,
    speaking() { return !!synth && synth.speaking; },
    speak(text, { language = 'English', name = '', rate = 1 } = {}) {
      if (!synth) return false;
      synth.cancel();
      const lang = LANG[language] || 'en-US', v = pick(lang, name);
      for (const part of chunks(clean(text))) {
        const u = new SpeechSynthesisUtterance(part);
        u.lang = lang; u.rate = rate; if (v) u.voice = v;
        synth.speak(u);
      }
      return true;
    },
    stop() { if (synth) synth.cancel(); },
    /* one-shot dictation. cb({text, final}) ; returns controller with stop() */
    listen(language, cb, onEnd, onError) {
      if (!SR) { if (onError) onError(new Error('Is browser me voice input nahi hai (Chrome/Edge use karo).')); return null; }
      const r = new SR();
      r.lang = LANG[language] || 'en-US'; r.interimResults = true; r.continuous = false;
      r.onresult = e => {
        let text = '', final = false;
        for (const res of e.results) { text += res[0].transcript; if (res.isFinal) final = true; }
        cb({ text, final });
      };
      r.onerror = e => { if (onError) onError(new Error(e.error === 'not-allowed' ? 'Microphone permission nahi mili.' : 'Voice error: ' + e.error)); };
      r.onend = () => { if (onEnd) onEnd(); };
      try { r.start(); } catch (e) { if (onError) onError(e); return null; }
      return { stop() { try { r.stop(); } catch (e) { /* ignore */ } } };
    },
  };
  window.NLVoice = NLVoice;
})();
