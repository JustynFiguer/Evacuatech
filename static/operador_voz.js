// EvacuaTech · panel del operador: contesta la llamada, habla por voz (WebRTC) y llena el reporte.
(function () {
  "use strict";
  var box = document.getElementById('incoming'), ringSnd = document.getElementById('panelRing'),
      remote = document.getElementById('opRemote'), sec = document.getElementById('llamada-activa');
  if (!box || !sec || !window.fetch) return;
  var $ = function (id) { return document.getElementById(id); };
  var csrfInput = document.querySelector('.userbox input[name=csrf]'), csrf = csrfInput ? csrfInput.value : '';
  var EVT = window.EVT || {}, ICE = EVT.ice || [{ urls: 'stun:stun.l.google.com:19302' }], GPS = EVT.gps || {}, FAR = EVT.far || 2.5;

  var cur = null;          // llamada en curso: { code, pc, stream, since, remoteSet, pendingIce, t0, ... }
  var blocked = false, lastSig = '', lastData = { sonando: [], conectadas: [] }, ending = false;

  function esc(t) { return String(t).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function mmss(s) { s = Math.max(0, Math.floor(s)); return ('0' + Math.floor(s / 60)).slice(-2) + ':' + ('0' + (s % 60)).slice(-2); }
  function jpost(url, obj) {
    return fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF': csrf }, body: JSON.stringify(obj || {}) });
  }
  function fpost(url, fd) { fd = fd || new FormData(); if (!fd.has('csrf')) fd.append('csrf', csrf); return fetch(url, { method: 'POST', body: fd, credentials: 'same-origin' }); }

  // ---------- Timbre ----------
  function stopSound() { if (ringSnd) { try { ringSnd.pause(); ringSnd.currentTime = 0; } catch (e) {} } }
  function playSound() {
    if (!ringSnd || !ringSnd.paused) return;
    var p; try { p = ringSnd.play(); } catch (e) { p = null; }
    if (p && p.catch) p.catch(function () { blocked = true; render(lastData); });
  }

  // ---------- Lista de llamadas entrantes (barra superior) ----------
  function render(d) {
    lastData = d;
    var r = d.sonando || [], c = (d.conectadas || []).filter(function (x) { return !cur || x.codigo !== cur.code; });
    if (!r.length || cur) stopSound(); else playSound();
    var sig = JSON.stringify([r.map(function (x) { return x.codigo; }), c.map(function (x) { return x.codigo; }), blocked, !!cur, cur && cur.muted, cur && cur.audio]);
    if (sig === lastSig) return;
    lastSig = sig;
    var html = '';
    if (cur) {
      html += '<div class="inc-row on"><span class="inc-ico">🎧</span><div><b>' + (cur.closed ? 'Reporte pendiente · ' : 'En llamada · ') + '<span id="incTimer">' + mmss((Date.now() - cur.t0) / 1000) + '</span></b>' +
        '<small>' + esc(cur.audio || '') + ' · complete el reporte en el formulario</small></div>' +
        '<button type="button" data-act="goform">Ir al formulario</button></div>';
    }
    r.forEach(function (x, i) {
      html += '<div class="inc-row ringing"><span class="inc-ico">📞</span><div><b>Llamada entrante ' + (r.length > 1 ? '#' + (i + 1) : '') + '</b>' +
        '<small>Sonando en el celular desde las ' + esc(x.creado.slice(11, 16)) + (cur ? ' · termine la llamada actual para contestar' : '') + (blocked ? ' · haga clic en la página para activar el sonido' : '') + '</small></div>' +
        '<button class="primary sm" data-code="' + esc(x.codigo) + '" type="button"' + (cur ? ' disabled' : '') + '>Contestar llamada</button></div>';
    });
    c.forEach(function (x) {   // llamada abierta en el servidor pero sin audio en este navegador (p. ej. se recargó la página)
      html += '<div class="inc-row on"><span class="inc-ico">⚠️</span><div><b>Llamada abierta sin audio</b><small>Se perdió la conexión de voz en este navegador. Ciérrela; la persona puede volver a llamar.</small></div>' +
        '<button type="button" data-close="' + esc(x.codigo) + '">Cerrar llamada</button></div>';
    });
    if (!html) { box.hidden = true; box.innerHTML = ''; return; }
    box.innerHTML = html; box.hidden = false;
  }

  function poll() {
    fetch('/api/llamadas-entrantes', { credentials: 'same-origin', cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
        if (!d) return;
        render(d);
        if (cur && !ending) {                                  // el llamante colgó o se cortó
          var alive = (d.conectadas || []).some(function (x) { return x.codigo === cur.code; });
          if (!alive && !cur.closed) {
            if (cur.saved) { endAudio('El llamante colgó. El reporte ya estaba guardado. Actualizando el panel…'); setTimeout(function () { location.reload(); }, 1500); }
            else endAudio('El llamante colgó. Puede terminar de registrar el reporte.');
          }
          var me = (d.conectadas || []).filter(function (x) { return x.codigo === cur.code; })[0];
          if (me && me.lat != null) setGps(me.lat, me.lng, me.precision_m);
        }
      }).catch(function () {});
  }

  // ---------- Contestar ----------
  box.addEventListener('click', function (e) {
    var b = e.target.closest('button'); if (!b) return;
    if (b.dataset.act === 'goform') { sec.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
    if (b.dataset.close) { b.disabled = true; fpost('/llamada/' + encodeURIComponent(b.dataset.close) + '/terminar').then(poll); return; }
    if (b.dataset.code && !cur) answer(b);
  });
  document.addEventListener('click', function () { if (blocked) { blocked = false; if ((lastData.sonando || []).length && !cur) playSound(); } });

  function answer(b) {
    var code = b.dataset.code;
    if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) || !window.RTCPeerConnection) {
      alert('Este navegador no puede usar el micrófono. Abra el panel con https:// (o http://localhost) y use Chrome, Edge o Safari actualizado.');
      return;
    }
    b.disabled = true; b.textContent = 'Conectando…';
    navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false })
      .then(function (stream) {
        return fpost('/llamada/' + encodeURIComponent(code) + '/contestar').then(function (r) {
          if (!r.ok) { stream.getTracks().forEach(function (t) { t.stop(); }); b.disabled = false; b.textContent = 'Contestar llamada'; poll(); return; }
          stopSound();
          begin(code, stream);
        });
      }).catch(function () {
        b.disabled = false; b.textContent = 'Contestar llamada';
        alert('Necesita permitir el micrófono para atender la llamada por voz.');
      });
  }

  function begin(code, stream) {
    cur = { code: code, saved: false, stream: stream, pc: null, since: 0, remoteSet: false, pendingIce: [], t0: Date.now(), muted: false, closed: false,
            audio: 'Conectando audio…', gps: null, sigTimer: 0, tickTimer: 0 };
    ending = false; lastSig = '';
    resetForm();
    sec.hidden = false; $('cfAudio').textContent = 'Conectando audio…'; $('cfAudio').className = 'cf-audio';
    $('cfHang').disabled = false; $('cfMute').disabled = false; setMute(false);
    setTimeout(function () { sec.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 50);

    var pc = new RTCPeerConnection({ iceServers: ICE }); cur.pc = pc;
    stream.getTracks().forEach(function (t) { pc.addTrack(t, stream); });
    pc.ontrack = function (ev) { remote.srcObject = ev.streams[0]; var p = remote.play(); if (p && p.catch) p.catch(function () {}); };
    pc.onicecandidate = function (ev) {
      if (ev.candidate && cur && cur.pc === pc) jpost('/llamada/' + encodeURIComponent(code) + '/senal-op', { tipo: 'candidate', datos: ev.candidate.toJSON() }).catch(function () {});
    };
    pc.onconnectionstatechange = function () {
      if (!cur || cur.pc !== pc) return;
      var st = pc.connectionState;
      if (st === 'connected') setAudio('🟢 Audio conectado', 'ok');
      else if (st === 'connecting') setAudio('Conectando audio…', '');
      else if (st === 'disconnected') setAudio('🟡 Conexión inestable…', 'warn');
      else if (st === 'failed') setAudio('🔴 Sin audio (la red bloqueó la conexión)', 'bad');
    };
    cur.sigTimer = setInterval(readSignals, 700);
    cur.tickTimer = setInterval(function () {
      var t = mmss((Date.now() - cur.t0) / 1000);
      $('cfTimer').textContent = t; var it = $('incTimer'); if (it) it.textContent = t;
    }, 1000);
    poll();
  }

  function setAudio(txt, cls) { if (!cur) return; cur.audio = txt; var el = $('cfAudio'); el.textContent = txt; el.className = 'cf-audio ' + (cls || ''); lastSig = ''; }
  function addIce(c) { try { cur.pc.addIceCandidate(new RTCIceCandidate(c)); } catch (e) {} }

  function readSignals() {
    if (!cur || !cur.pc) return;
    var me = cur;
    fetch('/api/llamada/' + encodeURIComponent(me.code) + '/senales-op?desde=' + me.since, { credentials: 'same-origin', cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : { senales: [] }; })
      .then(function (d) {
        (d.senales || []).reduce(function (chain, s) {
          return chain.then(function () {
            me.since = Math.max(me.since, s.id);
            if (cur !== me || !me.pc) return;
            if (s.tipo === 'offer' && !me.remoteSet) {
              return me.pc.setRemoteDescription(new RTCSessionDescription(s.datos))
                .then(function () { me.remoteSet = true; me.pendingIce.forEach(addIce); me.pendingIce = []; return me.pc.createAnswer(); })
                .then(function (a) { return me.pc.setLocalDescription(a); })
                .then(function () { return jpost('/llamada/' + encodeURIComponent(me.code) + '/senal-op', { tipo: 'answer', datos: { type: me.pc.localDescription.type, sdp: me.pc.localDescription.sdp } }); })
                .catch(function () { setAudio('🔴 Error de audio', 'bad'); });
            }
            if (s.tipo === 'candidate') { if (me.remoteSet) addIce(s.datos); else me.pendingIce.push(s.datos); }
          });
        }, Promise.resolve());
      }).catch(function () {});
  }

  // ---------- Mute / colgar ----------
  function setMute(off) {
    if (!cur) return; cur.muted = off;
    cur.stream.getAudioTracks().forEach(function (t) { t.enabled = !off; });
    var m = $('cfMute'); m.setAttribute('aria-pressed', String(off)); m.textContent = off ? '🔇 Micrófono apagado' : '🎙️ Silenciar';
    lastSig = '';
  }
  $('cfMute').addEventListener('click', function () { if (cur && !cur.closed) setMute(!cur.muted); });

  // Corta el audio pero deja el formulario para terminar de escribir.
  function endAudio(msg) {
    if (!cur || cur.closed) return;
    cur.closed = true;
    clearInterval(cur.sigTimer); clearInterval(cur.tickTimer);
    try { cur.pc.close(); } catch (e) {}
    cur.stream.getTracks().forEach(function (t) { t.stop(); });
    remote.srcObject = null;
    cur.audio = 'Llamada finalizada';
    var secs = (Date.now() - cur.t0) / 1000;
    $('cfTimer').textContent = mmss(secs);
    $('cfAudio').textContent = '⚪ Llamada finalizada'; $('cfAudio').className = 'cf-audio';
    $('cfHang').disabled = true; $('cfMute').disabled = true;
    if (msg) showError(msg, true);
    lastSig = ''; render(lastData);
  }
  $('cfHang').addEventListener('click', function () {
    if (!cur || cur.closed) return;
    var saved = cur.saved;
    fpost('/llamada/' + encodeURIComponent(cur.code) + '/terminar').catch(function () {});
    if (saved) {
      endAudio('✅ Llamada finalizada y marcada como resuelta. Actualizando el panel…');
      setTimeout(function () { location.reload(); }, 900);
    } else {
      endAudio('Llamada finalizada. Termine de llenar el reporte y pulse «Reportar logística».');
    }
  });

  // ---------- Formulario del operador ----------
  var errBox = $('cfError');
  function showError(t, soft) { errBox.textContent = t; errBox.hidden = false; errBox.className = 'flash ' + (soft ? 'info' : 'error'); }
  function clearError() { errBox.hidden = true; errBox.textContent = ''; }
  var pers = $('cf_personas'), ref = $('cf_refugio'), touched = false;
  ref.addEventListener('input', function () { touched = true; });
  pers.addEventListener('input', function () { if (!touched) ref.value = pers.value; });
  function resetForm() {
    $('cfForm').reset(); touched = false; clearError();
    Array.prototype.forEach.call($('cfForm').elements, function (el) { el.disabled = false; });
    $('cfSave').textContent = '📋 Reportar logística';
    $('cfDiscard').disabled = false;
    var lg0 = $('cfLogistica'); if (lg0) { lg0.hidden = true; lg0.innerHTML = ''; }
    $('cfGps').textContent = '📍 Esperando el GPS del celular que llama…'; $('cfGps').className = 'cf-gps';
    $('cfFar').hidden = true; if (cur) cur.gps = null;
  }

  function km(a, b, c, d) {
    var R = Math.PI / 180, p = Math.sin((c - a) * R / 2), q = Math.sin((d - b) * R / 2);
    var h = p * p + Math.cos(a * R) * Math.cos(c * R) * q * q; return 2 * 6371 * Math.asin(Math.sqrt(h));
  }
  function sectorName(k) { var o = document.querySelector('#cf_sector option[value="' + k + '"]'); return o ? o.textContent : k; }
  var sel = $('cf_sector');
  function setGps(lat, lng, acc) {
    if (!cur || (cur.gps && cur.gps.lat === lat && cur.gps.lng === lng)) return;
    cur.gps = { lat: lat, lng: lng };
    var best = null, bd = 1e9;
    Object.keys(GPS).forEach(function (k) { var d = km(lat, lng, GPS[k][0], GPS[k][1]); if (d < bd) { bd = d; best = k; } });
    var g = $('cfGps'); g.className = 'cf-gps ok';
    g.innerHTML = '📍 GPS del llamante recibido' + (acc ? ' (±' + Math.round(acc) + ' m)' : '') + '. ' +
      (best ? 'Sector más cercano: <b>' + esc(sectorName(best)) + '</b> (' + bd.toFixed(1).replace('.', ',') + ' km) <button type="button" id="cfUse" class="cf-mini">Usar este sector</button>' : '');
    var u = $('cfUse'); if (u) u.onclick = function () { sel.value = best; checkFar(); };
    checkFar();
  }
  function checkFar() {
    var f = $('cfFar');
    if (!cur || !cur.gps || !GPS[sel.value]) { f.hidden = true; return; }
    var d = km(cur.gps.lat, cur.gps.lng, GPS[sel.value][0], GPS[sel.value][1]);
    if (d > FAR) { f.textContent = '⚠️ El GPS del llamante está a unos ' + d.toFixed(1).replace('.', ',') + ' km de «' + sectorName(sel.value) + '». Confirme por voz si reporta una emergencia en otro lugar.'; f.hidden = false; }
    else f.hidden = true;
  }
  sel.addEventListener('change', checkFar);

  // Actualiza resumen, tarjetas, mapa y refugios del panel SIN recargar la página (no toca el formulario ni la llamada).
  function refreshPanel() {
    fetch('/panel', { credentials: 'same-origin', cache: 'no-store' })
      .then(function (r) { return r.ok ? r.text() : null; })
      .then(function (html) {
        if (!html) return;
        var doc = new DOMParser().parseFromString(html, 'text/html');
        ['sumGrid', 'alertList', 'escenario', 'refugios'].forEach(function (id) {
          var a = document.getElementById(id), b = doc.getElementById(id);
          if (a && b) a.replaceWith(document.importNode(b, true));
        });
      }).catch(function () {});
  }

  function closeForm() { sec.hidden = true; cur = null; lastSig = ''; render(lastData); }

  $('cfForm').addEventListener('submit', function (e) {
    e.preventDefault(); if (!cur || cur.saved) return;
    clearError();
    var save = $('cfSave'); save.disabled = true; save.textContent = 'Organizando logística…';
    var code = cur.code;
    fpost('/llamada/' + encodeURIComponent(code) + '/registrar', new FormData($('cfForm')))
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (!res.ok || !res.d.ok) { showError(res.d.error || 'No se pudo guardar.'); save.disabled = false; save.textContent = '📋 Reportar logística'; return; }
        // Reporte guardado y logística organizada; la llamada sigue activa hasta «Finalizar llamada».
        cur.saved = true;
        showError('✅ Logística desplegada (llamada #' + res.d.id + '). La llamada sigue activa: pulse «Finalizar llamada» cuando termine.', true);
        save.textContent = '✔ Logística reportada';
        Array.prototype.forEach.call($('cfForm').elements, function (el) { if (el.id !== 'cfHang') el.disabled = true; });
        $('cfDiscard').disabled = true;
        var lg = $('cfLogistica'); lg.innerHTML = res.d.html || ''; lg.hidden = !res.d.html;
        lg.scrollIntoView({ behavior: 'smooth', block: 'start' });
        refreshPanel();
      }).catch(function () { showError('Sin conexión con el servidor. Intente de nuevo.'); save.disabled = false; save.textContent = '📋 Reportar logística'; });
  });

  $('cfDiscard').addEventListener('click', function () {
    if (!cur) return;
    if (!confirm('¿Descartar esta llamada sin registrar el reporte?')) return;
    if (!cur.closed) { fpost('/llamada/' + encodeURIComponent(cur.code) + '/terminar').catch(function () {}); endAudio(); }
    closeForm();
  });

  window.addEventListener('beforeunload', function (e) { if (cur && !cur.closed) { e.preventDefault(); e.returnValue = ''; } });

  poll(); setInterval(poll, 1500);
})();
