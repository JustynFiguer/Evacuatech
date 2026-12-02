// EvacuaTech · celular: llamada SOLO por voz (WebRTC). La persona pulsa LLAMAR y habla;
// el operador contesta, le hace las preguntas y llena él mismo el formulario en su panel.
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var CONFIRM = 'Su solicitud de emergencia ha sido recibida correctamente por EvacuaTech Panamá. Su reporte ha sido registrado en el sistema. Mantenga la calma y siga las indicaciones de seguridad. Si existe peligro inmediato, llame al nueve uno uno. Gracias.';

  function speak(text) {   // usado por los botones manuales de la página de confirmación
    if (!('speechSynthesis' in window) || !('SpeechSynthesisUtterance' in window)) return;
    window.speechSynthesis.cancel();
    var u = new SpeechSynthesisUtterance(text);
    u.lang = 'es-PA'; u.rate = 0.92; u.pitch = 0.95;
    window.speechSynthesis.speak(u);
  }

  function callApp() {
    var btn = $('callBtn'), hang = $('hangBtn'), ring = $('ringAudio'), remote = $('remoteAudio'),
        status = $('alstatus'), hint = $('alhint'), live = $('liveBox'), timerEl = $('alTimer'), mute = $('muteBtn');
    if (!btn) return;
    var csrf = (document.querySelector('meta[name=csrf]') || {}).content || '';
    var ICE = (window.EVT && window.EVT.ice) || [{ urls: 'stun:stun.l.google.com:19302' }];

    var code = null, stream = null, pc = null, busy = false, talking = false, ended = false,
        onHold = false, holdTimer = 0, ringT0 = 0, RING_SECS = 2.2, RINGS_BEFORE_HOLD = 3, waitLimit = 0, RING_SRC = ring ? (ring.currentSrc || ring.src) : '',
        statePoll = 0, sigPoll = 0, tick = 0, since = 0, t0 = 0, gps = null, gpsSent = false, gpsWatch = null, gpsLast = 0, pendingIce = [], remoteSet = false;

    function say(msg) { status.textContent = msg || ''; }
    function stopRing() { stopHold(); if (ring) { try { ring.loop = false; ring.pause(); ring.currentTime = 0; } catch (e) {} } }

    // ---- Cola de espera: si los operadores están ocupados, deja de sonar y se oye el mensaje de espera ----
    function startHold() {
      if (onHold || !ring || talking) return;
      onHold = true; playHoldMessage();
    }
    function playHoldMessage() {
      if (!onHold || talking) return;
      try {
        ring.loop = false;
        ring.src = '/static/audio/espera.wav';   // "Nuestros operadores están ocupados… no cuelgue…"
        ring.currentTime = 0;
        var p = ring.play(); if (p && p.catch) p.catch(function () {});
      } catch (e) {}
      ring.onended = function () { clearTimeout(holdTimer); holdTimer = setTimeout(playHoldMessage, 12000); };
    }
    function stopHold() {
      var was = onHold;
      onHold = false; clearTimeout(holdTimer);
      if (ring) { ring.onended = null; if (was && RING_SRC) { try { ring.src = RING_SRC; } catch (e) {} } }
    }
    function post(url, obj) {
      return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(obj || {}) });
    }
    function mmss(s) { s = Math.max(0, Math.floor(s)); return ('0' + Math.floor(s / 60)).slice(-2) + ':' + ('0' + (s % 60)).slice(-2); }

    function cleanup() {
      clearInterval(statePoll); clearInterval(sigPoll); clearInterval(tick); clearTimeout(waitLimit);
      if (gpsWatch !== null && navigator.geolocation) { try { navigator.geolocation.clearWatch(gpsWatch); } catch (e) {} gpsWatch = null; }
      stopRing();
      if (pc) { try { pc.close(); } catch (e) {} pc = null; }
      if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); stream = null; }
      if (remote) { remote.srcObject = null; }
    }
    function reset(msg) {
      cleanup(); busy = false; talking = false; ended = false; code = null; since = 0; remoteSet = false; pendingIce = []; gpsSent = false;
      btn.hidden = false; btn.disabled = false; hang.hidden = true; live.hidden = true; hint.hidden = false;
      mute.setAttribute('aria-pressed', 'false'); mute.textContent = '🎙️ Silenciar micrófono';
      say(msg || '');
    }

    // ---- GPS automático (el operador lo recibe sin que la persona escriba nada) ----
    function askGps() {   // seguimiento en tiempo real: se vuelve a enviar mientras la persona se mueve
      if (!navigator.geolocation || gpsWatch !== null) return;
      gpsWatch = navigator.geolocation.watchPosition(function (p) {
        gps = { lat: p.coords.latitude, lng: p.coords.longitude, acc: p.coords.accuracy };
        sendGps();
      }, function () {}, { enableHighAccuracy: true, timeout: 20000, maximumAge: 2000 });
    }
    function sendGps() {
      if (!gps || !code) return;
      var now = Date.now();
      if (gpsSent && now - gpsLast < 4000) return;      // como máximo una actualización cada 4 s
      gpsSent = true; gpsLast = now;
      post('/llamada/' + encodeURIComponent(code) + '/ubicacion', gps).catch(function () { gpsSent = false; });
    }

    // ---- Audio WebRTC ----
    function addIce(c) { try { pc.addIceCandidate(new RTCIceCandidate(c)); } catch (e) {} }
    function startAudio() {
      pc = new RTCPeerConnection({ iceServers: ICE });
      stream.getTracks().forEach(function (t) { pc.addTrack(t, stream); });
      pc.ontrack = function (ev) {
        remote.srcObject = ev.streams[0];
        var p = remote.play(); if (p && p.catch) p.catch(function () { say('Toque la pantalla para activar el sonido.'); });
      };
      pc.onicecandidate = function (ev) {
        if (ev.candidate) post('/llamada/' + encodeURIComponent(code) + '/senal', { tipo: 'candidate', datos: ev.candidate.toJSON() }).catch(function () {});
      };
      pc.onconnectionstatechange = function () {
        if (!pc) return;
        if (pc.connectionState === 'connected') say('');
        else if (pc.connectionState === 'disconnected') say('Conexión inestable… reconectando.');
        else if (pc.connectionState === 'failed') finish('No se pudo establecer el audio. Pulse LLAMAR para intentar de nuevo.');
      };
      pc.createOffer().then(function (o) { return pc.setLocalDescription(o); }).then(function () {
        return post('/llamada/' + encodeURIComponent(code) + '/senal', { tipo: 'offer', datos: { type: pc.localDescription.type, sdp: pc.localDescription.sdp } });
      }).catch(function () { finish('No se pudo iniciar el audio. Intente de nuevo.'); });
      sigPoll = setInterval(readSignals, 800);
    }
    function readSignals() {
      if (!code || !pc) return;
      fetch('/api/llamada/' + encodeURIComponent(code) + '/senales?desde=' + since, { cache: 'no-store' })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          (d.senales || []).forEach(function (s) {
            since = Math.max(since, s.id);
            if (!pc) return;
            if (s.tipo === 'answer' && !remoteSet) {
              pc.setRemoteDescription(new RTCSessionDescription(s.datos)).then(function () {
                remoteSet = true; pendingIce.forEach(addIce); pendingIce = [];
              }).catch(function () {});
            } else if (s.tipo === 'candidate') {
              if (remoteSet) addIce(s.datos); else pendingIce.push(s.datos);
            }
          });
        }).catch(function () {});
    }

    function startTalking() {
      if (talking) return; talking = true;
      stopRing(); sendGps();
      btn.hidden = true; live.hidden = false; hint.hidden = true; hang.hidden = false;
      say('✅ El operador contestó. Ya puede hablar.');
      t0 = Date.now(); timerEl.textContent = '00:00';
      tick = setInterval(function () { timerEl.textContent = mmss((Date.now() - t0) / 1000); }, 1000);
      startAudio();
    }

    // Termina la llamada (por el operador, por error de conexión o por reporte completado).
    function finish(msg) { if (ended) return; ended = true; reset(msg); }

    function pollState() {
      if (!code) return;
      fetch('/api/llamada/' + encodeURIComponent(code), { cache: 'no-store' })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (d.estado === 'Contestada') startTalking();
          else if (d.estado === 'Sonando') {
            // Solo a quien está LLAMANDO (nunca a la llamada ya contestada): suena 3 veces y luego el mensaje de espera.
            var esperando = d.ocupado || d.posicion > 1;
            if (esperando && !talking && !onHold && (Date.now() - ringT0) >= RINGS_BEFORE_HOLD * RING_SECS * 1000) startHold();
            if (esperando)
              say('⏳ Todos los operadores están ocupados. Su posición en la fila: ' + (d.posicion || 1) + '. No cuelgue.');
          }
          else if (d.alerta && (d.estado === 'Completada' || d.estado === 'Colgada')) {
            cleanup();
            say('✅ El operador registró su emergencia. Abriendo su seguimiento…');
            setTimeout(function () { location.href = '/seguimiento/' + encodeURIComponent(d.alerta); }, 1200);
            clearInterval(statePoll);
          } else finish(talking ? 'La llamada terminó. Si el operador tomó sus datos, su emergencia ya está en atención. Si está en peligro inmediato, llame al 911.' : 'La llamada se cortó. Pulse LLAMAR para intentar de nuevo.');
        }).catch(function () {});
    }

    btn.addEventListener('click', function () {
      if (busy) return; busy = true; ended = false;
      btn.disabled = true;
      if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia) || !window.RTCPeerConnection) {
        reset(window.isSecureContext === false
          ? 'Este enlace no es seguro (falta https) y el celular bloquea el micrófono. Use el enlace https del centro de control o llame al 911.'
          : 'Su navegador no permite llamadas de voz. Pruebe con Chrome o Safari actualizado, o llame al 911.');
        return;
      }
      say('Pidiendo permiso para el micrófono…');
      // El clic también autoriza el sonido del timbre y de la voz del operador.
      try { remote.muted = true; var rp = remote.play(); if (rp && rp.catch) rp.catch(function () {}); remote.muted = false; } catch (e) {}
      navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false })
        .then(function (s) {
          stream = s;
          say('📞 Llamando… esperando que el operador conteste.');
          hang.hidden = false;
          if (ring) { try { ring.loop = true; ring.currentTime = 0; ringT0 = Date.now(); var r = ring.play(); if (r && r.catch) r.catch(function () {}); } catch (e) {} }
          askGps();
          var fd = new FormData(); fd.append('csrf', csrf);
          return fetch('/llamada/iniciar', { method: 'POST', body: fd })
            .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
            .then(function (res) {
              if (!res.ok || !res.d.codigo) { reset((res.d && res.d.error) || 'No se pudo llamar. Intente de nuevo.'); return; }
              code = res.d.codigo; sendGps();
              clearTimeout(waitLimit);
              waitLimit = setTimeout(function () {   // máximo 3 minutos en espera
                if (!talking && code) {
                  try { navigator.sendBeacon('/llamada/' + encodeURIComponent(code) + '/colgar'); } catch (e) {}
                  finish('No pudimos atenderle a tiempo. Si hay peligro inmediato, llame al 911.');
                }
              }, 180000);
              statePoll = setInterval(pollState, 1500);
            });
        })
        .catch(function (err) {
          reset(err && (err.name === 'NotAllowedError' || err.name === 'SecurityError')
            ? 'Sin micrófono no podemos hablar con usted. Permita el micrófono en el navegador y pulse LLAMAR de nuevo.'
            : 'No se pudo usar el micrófono ni conectar con el centro de control. Intente de nuevo o llame al 911.');
        });
    });

    hang.addEventListener('click', function () {
      if (code) { try { navigator.sendBeacon('/llamada/' + encodeURIComponent(code) + '/colgar'); } catch (e) {} }
      finish(talking ? 'Llamada finalizada.' : 'Llamada cancelada.');
    });

    mute.addEventListener('click', function () {
      if (!stream) return;
      var off = mute.getAttribute('aria-pressed') !== 'true';
      stream.getAudioTracks().forEach(function (t) { t.enabled = !off; });
      mute.setAttribute('aria-pressed', String(off));
      mute.textContent = off ? '🔇 Micrófono apagado (toque para activar)' : '🎙️ Silenciar micrófono';
    });

    window.addEventListener('pagehide', function () {
      if (code && !ended) { try { navigator.sendBeacon('/llamada/' + encodeURIComponent(code) + '/colgar'); } catch (e) {} }
    });
  }

  // Botones manuales (página de confirmación, si existen).
  function setupButtons(audioId, playId, stopId, statusId, fallbackText) {
    var audio = document.getElementById(audioId), play = document.getElementById(playId),
        stop = document.getElementById(stopId), status = document.getElementById(statusId);
    if (!audio || !play || !stop) return;
    function stopAll() { audio.pause(); audio.currentTime = 0; if (window.speechSynthesis) window.speechSynthesis.cancel(); }
    play.addEventListener('click', function () {
      stopAll();
      if (status) status.textContent = 'Reproduciendo mensaje de voz…';
      var r = audio.play();
      if (r && typeof r.catch === 'function') r.catch(function () { speak(fallbackText); });
    });
    stop.addEventListener('click', function () { stopAll(); if (status) status.textContent = 'Reproducción detenida.'; });
    audio.addEventListener('ended', function () { if (status) status.textContent = 'Mensaje de voz finalizado.'; });
  }

  document.addEventListener('DOMContentLoaded', function () {
    callApp();
    setupButtons('confirmationAudio', 'playConfirmation', 'stopConfirmation', 'confirmVoiceStatus', CONFIRM);
  });
})();
