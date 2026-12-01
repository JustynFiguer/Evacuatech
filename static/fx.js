// EvacuaTech: efecto "mapa de control de desastres".
// Cuadrícula de calles + radar de barrido + zonas de riesgo (inundación) que se expanden
// + llamadas de alerta que parpadean + rutas de evacuación con flujo hacia los refugios.
// Uso: EvacuaFX.start(canvas, { intensity: 1 })
(function () {
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var RED = '255,84,70', AMB = '255,201,51', GRN = '70,220,140', WHT = '255,255,255', CYA = '120,200,255';

  function start(canvas, opts) {
    opts = opts || {};
    var k = opts.intensity == null ? 1 : opts.intensity;
    var ctx = canvas.getContext('2d');
    var W = 0, H = 0, dpr = Math.min(window.devicePixelRatio || 1, 2);
    var t0 = performance.now(), last = t0, raf = 0, running = true;
    var cx = 0, cy = 0, R = 0;
    var shelters = [], alerts = [], zones = [], routes = [], pings = [];

    function rnd(a, b) { return a + Math.random() * (b - a); }

    function size() {
      var r = canvas.getBoundingClientRect();
      W = Math.max(1, r.width); H = Math.max(1, r.height);
      canvas.width = W * dpr; canvas.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      cx = W * 0.5; cy = H * 0.5; R = Math.hypot(W, H) * 0.6;
      build();
    }

    function build() {
      shelters = []; alerts = []; zones = []; routes = [];
      var ns = Math.max(3, Math.round(4 * k + 1));
      for (var i = 0; i < ns; i++) shelters.push({ x: rnd(.08, .92) * W, y: rnd(.12, .88) * H, ph: rnd(0, 6) });
      var nz = Math.max(2, Math.round(3 * k));
      for (var z = 0; z < nz; z++) zones.push({ x: rnd(.1, .9) * W, y: rnd(.25, .9) * H, r: rnd(50, 110), ph: rnd(0, 6), sp: rnd(.35, .7) });
      var na = Math.max(5, Math.round(9 * k));
      for (var a = 0; a < na; a++) {
        var zz = zones[a % zones.length];
        var ang = rnd(0, 6.28), d = rnd(0, zz.r * .9);
        alerts.push({ x: zz.x + Math.cos(ang) * d, y: zz.y + Math.sin(ang) * d, ph: rnd(0, 6), sp: rnd(1.6, 3) });
      }
      alerts.forEach(function (al) {            // ruta en L (como calles) hacia el refugio más cercano
        var best = shelters[0], bd = 1e9;
        shelters.forEach(function (s) { var dd = Math.hypot(s.x - al.x, s.y - al.y); if (dd < bd) { bd = dd; best = s; } });
        var horizFirst = Math.random() < .5;
        var pts = horizFirst ? [[al.x, al.y], [best.x, al.y], [best.x, best.y]] : [[al.x, al.y], [al.x, best.y], [best.x, best.y]];
        var len = Math.abs(pts[1][0] - pts[0][0]) + Math.abs(pts[1][1] - pts[0][1]) + Math.abs(pts[2][0] - pts[1][0]) + Math.abs(pts[2][1] - pts[1][1]);
        routes.push({ pts: pts, len: len, off: rnd(0, 1), v: rnd(.08, .14) });
      });
    }

    function along(rt, p) {                      // punto a lo largo de la ruta en L
      var l1 = Math.abs(rt.pts[1][0] - rt.pts[0][0]) + Math.abs(rt.pts[1][1] - rt.pts[0][1]);
      var d = p * rt.len, a, b, f;
      if (d <= l1) { a = rt.pts[0]; b = rt.pts[1]; f = l1 ? d / l1 : 0; }
      else { a = rt.pts[1]; b = rt.pts[2]; f = (rt.len - l1) ? (d - l1) / (rt.len - l1) : 0; }
      return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    }

    function frame(now) {
      if (!running) return;
      var dt = Math.min(0.05, (now - last) / 1000); last = now;
      var t = (now - t0) / 1000;
      ctx.clearRect(0, 0, W, H);

      // 1) Cuadrícula de calles
      ctx.lineWidth = 1; ctx.strokeStyle = 'rgba(' + WHT + ',.07)'; ctx.beginPath();
      var gs = 48;
      for (var x = (W % gs) / 2; x <= W; x += gs) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
      for (var y = (H % gs) / 2; y <= H; y += gs) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
      ctx.stroke();
      ctx.strokeStyle = 'rgba(' + WHT + ',.14)'; ctx.beginPath();
      for (var x2 = (W % gs) / 2; x2 <= W; x2 += gs * 4) { ctx.moveTo(x2, 0); ctx.lineTo(x2, H); }
      for (var y2 = (H % gs) / 2; y2 <= H; y2 += gs * 4) { ctx.moveTo(0, y2); ctx.lineTo(W, y2); }
      ctx.stroke();

      // 2) Zonas de riesgo (inundación) que respiran + curvas de nivel
      zones.forEach(function (zn) {
        var s = 1 + .18 * Math.sin(t * zn.sp + zn.ph), rr = zn.r * s;
        var g = ctx.createRadialGradient(zn.x, zn.y, 0, zn.x, zn.y, rr);
        g.addColorStop(0, 'rgba(' + RED + ',.30)'); g.addColorStop(.7, 'rgba(' + RED + ',.12)'); g.addColorStop(1, 'rgba(' + RED + ',0)');
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(zn.x, zn.y, rr, 0, 6.3); ctx.fill();
        for (var c = 1; c <= 3; c++) {
          ctx.strokeStyle = 'rgba(' + RED + ',' + (.30 - c * .07) + ')'; ctx.lineWidth = 1.2;
          ctx.beginPath(); ctx.arc(zn.x, zn.y, rr * c / 3, 0, 6.3); ctx.stroke();
        }
      });

      // 3) Rutas de evacuación (línea punteada animada) + personas en flujo
      routes.forEach(function (rt) {
        ctx.setLineDash([6, 8]); ctx.lineDashOffset = -t * 22; ctx.lineWidth = 2;
        ctx.strokeStyle = 'rgba(' + GRN + ',.55)';
        ctx.beginPath(); ctx.moveTo(rt.pts[0][0], rt.pts[0][1]); ctx.lineTo(rt.pts[1][0], rt.pts[1][1]); ctx.lineTo(rt.pts[2][0], rt.pts[2][1]); ctx.stroke();
        ctx.setLineDash([]);
        for (var q = 0; q < 3; q++) {
          var p = (rt.off + t * rt.v + q / 3) % 1, pt = along(rt, p);
          ctx.fillStyle = 'rgba(' + WHT + ',.95)'; ctx.beginPath(); ctx.arc(pt[0], pt[1], 3, 0, 6.3); ctx.fill();
          ctx.fillStyle = 'rgba(' + GRN + ',.35)'; ctx.beginPath(); ctx.arc(pt[0], pt[1], 7, 0, 6.3); ctx.fill();
        }
      });

      // 4) Refugios (cruz verde con pulso)
      shelters.forEach(function (s) {
        var pr = (t * .5 + s.ph) % 1;
        ctx.strokeStyle = 'rgba(' + GRN + ',' + (.6 * (1 - pr)) + ')'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(s.x, s.y, 14 + pr * 34, 0, 6.3); ctx.stroke();
        ctx.fillStyle = 'rgba(' + GRN + ',.95)'; ctx.beginPath(); ctx.arc(s.x, s.y, 13, 0, 6.3); ctx.fill();
        ctx.strokeStyle = '#fff'; ctx.lineWidth = 2.5; ctx.lineCap = 'round';
        ctx.beginPath(); ctx.moveTo(s.x - 5, s.y); ctx.lineTo(s.x + 5, s.y); ctx.moveTo(s.x, s.y - 5); ctx.lineTo(s.x, s.y + 5); ctx.stroke();
      });

      // 5) Llamadas de alerta parpadeantes
      alerts.forEach(function (a) {
        var on = .5 + .5 * Math.sin(t * a.sp + a.ph);
        ctx.fillStyle = 'rgba(' + AMB + ',' + (.25 + .6 * on) + ')';
        ctx.beginPath(); ctx.arc(a.x, a.y, 4 + on * 2, 0, 6.3); ctx.fill();
        ctx.strokeStyle = 'rgba(' + AMB + ',' + (.5 * (1 - on)) + ')'; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(a.x, a.y, 8 + (1 - on) * 16, 0, 6.3); ctx.stroke();
      });

      // 6) Radar de barrido desde el centro de control
      var ang = t * .8, span = .55;
      for (var i = 0; i < 14; i++) {              // estela degradada
        var a0 = ang - span * i / 14;
        ctx.fillStyle = 'rgba(' + CYA + ',' + (.16 * (1 - i / 14)) + ')';
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, a0 - span / 14, a0); ctx.closePath(); ctx.fill();
      }
      ctx.strokeStyle = 'rgba(' + CYA + ',.55)'; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(ang) * R, cy + Math.sin(ang) * R); ctx.stroke();
      ctx.strokeStyle = 'rgba(' + CYA + ',.12)'; ctx.lineWidth = 1;
      for (var rr2 = 1; rr2 <= 4; rr2++) { ctx.beginPath(); ctx.arc(cx, cy, Math.min(W, H) * .15 * rr2, 0, 6.3); ctx.stroke(); }

      // 7) Ondas sísmicas desde un epicentro aleatorio
      if (k >= .5 && Math.random() < dt * .25) pings.push({ x: rnd(.15, .85) * W, y: rnd(.2, .85) * H, r: 6, a: .6 });
      for (var p2 = pings.length - 1; p2 >= 0; p2--) {
        var pg = pings[p2]; pg.r += 90 * dt; pg.a -= .22 * dt;
        if (pg.a <= 0) { pings.splice(p2, 1); continue; }
        ctx.strokeStyle = 'rgba(' + WHT + ',' + pg.a + ')'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(pg.x, pg.y, pg.r, 0, 6.3); ctx.stroke();
      }

      raf = requestAnimationFrame(frame);
    }

    size();
    window.addEventListener('resize', size);
    if (reduce) { frame(performance.now() + 16); running = false; cancelAnimationFrame(raf); }
    else raf = requestAnimationFrame(frame);

    document.addEventListener('visibilitychange', function () {
      if (document.hidden) { running = false; cancelAnimationFrame(raf); }
      else if (!reduce && !running) { running = true; last = performance.now(); raf = requestAnimationFrame(frame); }
    });
    return { stop: function () { running = false; cancelAnimationFrame(raf); } };
  }
  window.EvacuaFX = { start: start };
})();
