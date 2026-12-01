// EvacuaTech · Splash "Radar de evacuación"
// Un radar barre una red de calles, detecta zonas en alerta (rojo) y traza
// en amarillo mostaza la ruta más corta hacia un refugio (algoritmo de Dijkstra).
(function () {
  var cv = document.getElementById('radar'), ctx = cv.getContext('2d');
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var W, H, cx, cy, R, dpr = Math.min(window.devicePixelRatio || 1, 2);
  var MUSTARD = '#E1AD01', MLT = '#FFC933';
  var nodes = [], edges = [], adj = [], shelters = [], hazards = [], route = null;

  var seed = 7; function rnd() { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }

  function build() {
    seed = 7; nodes = []; edges = []; adj = [];
    var n = 22;
    for (var i = 0; i < n; i++) {                       // puntos dentro del círculo
      var a = rnd() * 6.283, r = Math.sqrt(rnd()) * 0.9;
      nodes.push({ x: Math.cos(a) * r, y: Math.sin(a) * r, seen: 0 });
      adj.push([]);
    }
    for (var i2 = 0; i2 < n; i2++) {                    // cada punto se une a sus 3 vecinos más cercanos
      var ds = nodes.map(function (p, j) { return { j: j, d: Math.hypot(p.x - nodes[i2].x, p.y - nodes[i2].y) }; })
                    .filter(function (o) { return o.j !== i2; }).sort(function (a, b) { return a.d - b.d; }).slice(0, 3);
      ds.forEach(function (o) {
        if (!adj[i2].some(function (e) { return e.to === o.j; })) {
          adj[i2].push({ to: o.j, w: o.d }); adj[o.j].push({ to: i2, w: o.d }); edges.push([i2, o.j]);
        }
      });
    }
    shelters = [2, 9, 16].map(function (k) { return k % n; });
    hazards = [5, 12, 19].map(function (k) { return { n: k % n, ph: rnd() * 6 }; });
  }

  function dijkstra(s) {
    var d = nodes.map(function () { return 1e9; }), prev = nodes.map(function () { return -1; }), done = {};
    d[s] = 0;
    for (var it = 0; it < nodes.length; it++) {
      var u = -1; for (var i = 0; i < nodes.length; i++) if (!done[i] && (u < 0 || d[i] < d[u])) u = i;
      if (u < 0 || d[u] >= 1e9) break; done[u] = 1;
      adj[u].forEach(function (e) { if (d[u] + e.w < d[e.to]) { d[e.to] = d[u] + e.w; prev[e.to] = u; } });
    }
    var best = null;
    shelters.forEach(function (sh) { if (d[sh] < 1e9 && (best === null || d[sh] < d[best])) best = sh; });
    var path = [], c = best; while (c !== -1) { path.unshift(c); c = prev[c]; }
    return path;
  }

  function newRoute(t) {
    var hz = hazards[Math.floor(rnd() * hazards.length)].n, p = dijkstra(hz);
    if (p.length < 3) { var h2 = hazards[0].n; p = dijkstra(h2); }
    var len = 0; for (var i = 1; i < p.length; i++) len += Math.hypot(nodes[p[i]].x - nodes[p[i - 1]].x, nodes[p[i]].y - nodes[p[i - 1]].y);
    route = { p: p, len: len, t0: t, dur: Math.max(2.2, len * 3.2), hold: 2 };
  }

  function P(n) { return [cx + nodes[n].x * R, cy + nodes[n].y * R]; }

  function size() {
    var r = cv.getBoundingClientRect(); W = r.width; H = r.height;
    cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var wide = W > 900;
    cx = wide ? W * 0.74 : W / 2; cy = wide ? H * 0.52 : H * 0.17;
    R = wide ? Math.min(W * 0.25, H * 0.40) : Math.min(W * 0.34, H * 0.105);
  }

  function draw(now) {
    var t = now / 1000, i;
    ctx.clearRect(0, 0, W, H);

    // cuadrícula de fondo (se desplaza muy despacio)
    ctx.strokeStyle = 'rgba(255,255,255,.06)'; ctx.lineWidth = 1; ctx.beginPath();
    var off = (t * 6) % 48;
    for (var x = -48 + off; x < W; x += 48) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (var y = -48 + off; y < H; y += 48) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();

    // anillos y ejes del radar
    ctx.strokeStyle = 'rgba(255,255,255,.22)'; ctx.lineWidth = 1.4;
    for (i = 1; i <= 4; i++) { ctx.beginPath(); ctx.arc(cx, cy, R * i / 4 * 1.04, 0, 6.283); ctx.stroke(); }
    ctx.beginPath(); ctx.moveTo(cx - R * 1.08, cy); ctx.lineTo(cx + R * 1.08, cy); ctx.moveTo(cx, cy - R * 1.08); ctx.lineTo(cx, cy + R * 1.08); ctx.stroke();
    ctx.strokeStyle = 'rgba(255,255,255,.5)'; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(cx, cy, R * 1.04, 0, 6.283); ctx.stroke();
    for (i = 0; i < 72; i++) {                         // marcas de grados
      var a = i * 0.0873, l = i % 6 === 0 ? 12 : 5;
      ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * R * 1.04, cy + Math.sin(a) * R * 1.04);
      ctx.lineTo(cx + Math.cos(a) * (R * 1.04 + l), cy + Math.sin(a) * (R * 1.04 + l)); ctx.stroke();
    }

    // barrido
    var sw = reduce ? 4.2 : (t * 1.3) % 6.283;
    for (i = 0; i < 46; i++) {
      ctx.fillStyle = 'rgba(255,201,51,' + (0.17 * (1 - i / 46)) + ')';
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R * 1.04, sw - i * 0.02 - 0.02, sw - i * 0.02); ctx.closePath(); ctx.fill();
    }
    ctx.strokeStyle = MLT; ctx.lineWidth = 2.5; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(sw) * R * 1.04, cy + Math.sin(sw) * R * 1.04); ctx.stroke();

    // calles
    ctx.strokeStyle = 'rgba(255,255,255,.32)'; ctx.lineWidth = 2;
    edges.forEach(function (e) { var a = P(e[0]), b = P(e[1]); ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke(); });

    // zonas en alerta (pulsan en rojo)
    hazards.forEach(function (h) {
      var p = P(h.n), k = ((t * 0.8 + h.ph) % 2) / 2;
      ctx.strokeStyle = 'rgba(255,90,90,' + (0.85 * (1 - k)) + ')'; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(p[0], p[1], 10 + k * R * 0.16, 0, 6.283); ctx.stroke();
      ctx.fillStyle = '#FF4B4B'; ctx.beginPath(); ctx.arc(p[0], p[1], 6, 0, 6.283); ctx.fill();
    });

    // puntos: se iluminan cuando pasa el barrido
    nodes.forEach(function (nd, idx) {
      var ang = Math.atan2(nd.y, nd.x); if (ang < 0) ang += 6.283;
      var diff = (sw - ang + 6.283) % 6.283;
      if (diff < 0.12 || reduce) nd.seen = 1; else nd.seen = Math.max(0, nd.seen - 0.012);
      if (shelters.indexOf(idx) >= 0 || hazards.some(function (h) { return h.n === idx; })) return;
      var p = P(idx);
      ctx.fillStyle = 'rgba(255,255,255,' + (0.45 + 0.55 * nd.seen) + ')';
      ctx.beginPath(); ctx.arc(p[0], p[1], 4 + 3 * nd.seen, 0, 6.283); ctx.fill();
    });

    // refugios (círculo mostaza con cruz)
    shelters.forEach(function (s) {
      var p = P(s);
      ctx.fillStyle = MUSTARD; ctx.beginPath(); ctx.arc(p[0], p[1], 13, 0, 6.283); ctx.fill();
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.stroke();
      ctx.lineWidth = 3.5; ctx.lineCap = 'round'; ctx.beginPath();
      ctx.moveTo(p[0] - 5.5, p[1]); ctx.lineTo(p[0] + 5.5, p[1]); ctx.moveTo(p[0], p[1] - 5.5); ctx.lineTo(p[0], p[1] + 5.5); ctx.stroke();
    });

    // ruta de evacuación trazándose
    if (!route || t > route.t0 + route.dur + route.hold) newRoute(t);
    var prog = reduce ? 1 : Math.min(1, (t - route.t0) / route.dur), fade = 1;
    if (t > route.t0 + route.dur + route.hold - 0.5) fade = Math.max(0, (route.t0 + route.dur + route.hold - t) / 0.5);
    var target = prog * route.len, acc = 0, tip = P(route.p[0]);
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    [['rgba(10,30,120,' + 0.5 * fade + ')', 11], ['rgba(255,201,51,' + fade + ')', 6]].forEach(function (st) {
      ctx.strokeStyle = st[0]; ctx.lineWidth = st[1]; ctx.beginPath(); var q = P(route.p[0]); ctx.moveTo(q[0], q[1]); acc = 0;
      for (var k = 1; k < route.p.length; k++) {
        var a = nodes[route.p[k - 1]], b = nodes[route.p[k]], seg = Math.hypot(b.x - a.x, b.y - a.y);
        if (acc + seg <= target) { var e = P(route.p[k]); ctx.lineTo(e[0], e[1]); tip = e; acc += seg; }
        else { var f = (target - acc) / seg; tip = [cx + (a.x + (b.x - a.x) * f) * R, cy + (a.y + (b.y - a.y) * f) * R]; ctx.lineTo(tip[0], tip[1]); break; }
      }
      ctx.stroke();
    });
    ctx.fillStyle = 'rgba(255,255,255,' + fade + ')'; ctx.beginPath(); ctx.arc(tip[0], tip[1], 7, 0, 6.283); ctx.fill();

    // centro del radar
    ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(cx, cy, 3.5, 0, 6.283); ctx.fill();
  }

  function loop(now) { draw(now); requestAnimationFrame(loop); }
  build(); size(); window.addEventListener('resize', size);
  if (reduce) { newRoute(0); draw(0); } else requestAnimationFrame(loop);
})();
