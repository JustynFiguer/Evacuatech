// EvacuaTech: efectos animados sobre el tema "evacuación ante desastres".
// Lluvia + oleaje que sube + alerta giratoria + onda sísmica + personas corriendo al refugio.
// Uso: EvacuaFX.start(canvas, { intensity: 1 })   (0.4 = suave, 1 = completo)
(function () {
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var MUSTARD = '#E1AD01', MUSTARD_LT = '#FFC933';

  function start(canvas, opts) {
    opts = opts || {};
    var k = opts.intensity == null ? 1 : opts.intensity;
    var ctx = canvas.getContext('2d');
    var W = 0, H = 0, dpr = Math.min(window.devicePixelRatio || 1, 2);
    var drops = [], people = [], rings = [], t0 = performance.now(), last = t0, raf = 0, running = true;
    var beacon = { x: 0, y: 0 };

    function size() {
      var r = canvas.getBoundingClientRect();
      W = Math.max(1, r.width); H = Math.max(1, r.height);
      canvas.width = W * dpr; canvas.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      beacon.x = W * 0.84; beacon.y = H * 0.30;
      drops = [];
      var n = Math.round(W * H / 9000 * k);
      for (var i = 0; i < n; i++) drops.push(newDrop(true));
    }
    function newDrop(any) {
      return { x: Math.random() * (W + 200) - 100, y: any ? Math.random() * H : -20,
               len: 10 + Math.random() * 16, v: 380 + Math.random() * 360 };
    }
    function spawnPerson() {
      var sx = Math.random() * W * 0.7, sy = H * (0.72 + Math.random() * 0.25);
      var mx = (sx + beacon.x) / 2 + (Math.random() - .5) * W * .25;
      var my = Math.min(sy, beacon.y) - H * (0.05 + Math.random() * .2);
      people.push({ sx: sx, sy: sy, mx: mx, my: my, p: 0, v: 0.06 + Math.random() * 0.06, trail: [] });
    }
    function bez(p, a, b, c) { var u = 1 - p; return u * u * a + 2 * u * p * b + p * p * c; }

    function frame(now) {
      if (!running) return;
      var dt = Math.min(0.05, (now - last) / 1000); last = now;
      var t = (now - t0) / 1000;
      ctx.clearRect(0, 0, W, H);

      // 1) Haz de alerta giratorio desde el refugio
      var ang = t * 0.9;
      var g = ctx.createRadialGradient(beacon.x, beacon.y, 0, beacon.x, beacon.y, Math.max(W, H) * .9);
      g.addColorStop(0, 'rgba(255,201,51,.28)'); g.addColorStop(1, 'rgba(255,201,51,0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(beacon.x, beacon.y);
      ctx.arc(beacon.x, beacon.y, Math.max(W, H) * .9, ang, ang + 0.28); ctx.closePath(); ctx.fill();

      // 2) Onda sísmica (sismógrafo) con ráfagas
      if (k >= .7) {
        var burst = Math.max(0, Math.sin(t * 0.7)) ** 3;
        ctx.beginPath(); ctx.lineWidth = 2; ctx.strokeStyle = 'rgba(255,255,255,.22)';
        for (var x = 0; x <= W; x += 6) {
          var amp = (3 + burst * 34) * Math.sin(x * .05 + t * 9) * Math.sin(x * .013 - t * 2);
          var y = H * 0.5 + amp;
          x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
        }
        ctx.stroke();
      }

      // 3) Lluvia
      ctx.strokeStyle = 'rgba(255,255,255,.34)'; ctx.lineWidth = 1.2; ctx.beginPath();
      for (var i = 0; i < drops.length; i++) {
        var d = drops[i];
        d.y += d.v * dt; d.x -= d.v * dt * .25;
        if (d.y > H) { drops[i] = newDrop(false); continue; }
        ctx.moveTo(d.x, d.y); ctx.lineTo(d.x + d.len * .25, d.y - d.len);
      }
      ctx.stroke();

      // 4) Oleaje que sube y baja (inundación)
      var level = H * (0.86 - 0.045 * (0.5 + 0.5 * Math.sin(t * 0.5)) * k);
      var layers = [['rgba(255,255,255,.18)', 0, 1.0, 14], ['rgba(255,255,255,.14)', 1.6, 1.4, 10], ['rgba(9,32,138,.35)', 3.1, .8, 18]];
      layers.forEach(function (L, idx) {
        ctx.fillStyle = L[0]; ctx.beginPath(); ctx.moveTo(0, H);
        for (var x = 0; x <= W; x += 8) {
          ctx.lineTo(x, level + idx * 10 + Math.sin(x * .012 * L[2] + t * 1.4 * L[2] + L[1]) * L[3]);
        }
        ctx.lineTo(W, H); ctx.closePath(); ctx.fill();
      });

      // 5) Personas corriendo hacia el refugio
      var maxPeople = Math.round(26 * k);
      if (people.length < maxPeople && Math.random() < 0.18) spawnPerson();
      for (var j = people.length - 1; j >= 0; j--) {
        var q = people[j]; q.p += q.v * dt * 1.6;
        var px = bez(q.p, q.sx, q.mx, beacon.x), py = bez(q.p, q.sy, q.my, beacon.y);
        q.trail.push([px, py]); if (q.trail.length > 14) q.trail.shift();
        for (var m = 0; m < q.trail.length; m++) {
          ctx.fillStyle = 'rgba(255,255,255,' + (m / q.trail.length * .35) + ')';
          ctx.beginPath(); ctx.arc(q.trail[m][0], q.trail[m][1], 1.6, 0, 6.3); ctx.fill();
        }
        ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(px, py, 3.6, 0, 6.3); ctx.fill();
        if (q.p >= 1) { people.splice(j, 1); rings.push({ r: 8, a: .8, x: beacon.x, y: beacon.y }); }
      }

      // 6) Refugio (cruz) con ondas de alerta
      if (Math.floor(t * 2) !== Math.floor((t - dt) * 2) && Math.floor(t * 2) % 3 === 0) rings.push({ r: 14, a: .9, x: beacon.x, y: beacon.y });
      for (var r = rings.length - 1; r >= 0; r--) {
        var ring = rings[r]; ring.r += 60 * dt; ring.a -= .5 * dt;
        if (ring.a <= 0) { rings.splice(r, 1); continue; }
        ctx.strokeStyle = 'rgba(255,201,51,' + ring.a + ')'; ctx.lineWidth = 2.5;
        ctx.beginPath(); ctx.arc(ring.x, ring.y, ring.r, 0, 6.3); ctx.stroke();
      }
      var s = beacon;
      ctx.fillStyle = MUSTARD; ctx.beginPath(); ctx.arc(s.x, s.y, 22, 0, 6.3); ctx.fill();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 4; ctx.stroke();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 5; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(s.x - 9, s.y); ctx.lineTo(s.x + 9, s.y); ctx.moveTo(s.x, s.y - 9); ctx.lineTo(s.x, s.y + 9); ctx.stroke();

      raf = requestAnimationFrame(frame);
    }

    size();
    window.addEventListener('resize', size);
    if (reduce) {          // sin animación: un solo cuadro estático
      for (var n = 0; n < 12; n++) { spawnPerson(); people[n].p = Math.random() * .9; }
      frame(performance.now() + 16); running = false; cancelAnimationFrame(raf);
    } else raf = requestAnimationFrame(frame);

    document.addEventListener('visibilitychange', function () {   // ahorra batería en otra pestaña
      if (document.hidden) { running = false; cancelAnimationFrame(raf); }
      else if (!reduce && !running) { running = true; last = performance.now(); raf = requestAnimationFrame(frame); }
    });
    return { stop: function () { running = false; cancelAnimationFrame(raf); } };
  }
  window.EvacuaFX = { start: start };
})();
