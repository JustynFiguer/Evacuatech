// EvacuaTech: resalta en el menú la sección que se está viendo.
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('.nav a'));
  var map = {};
  links.forEach(function (a) { map[a.getAttribute('href').slice(1)] = a; });
  function mark(id) {
    links.forEach(function (a) { a.classList.remove('active'); });
    if (map[id]) map[id].classList.add('active');
  }
  if (!('IntersectionObserver' in window)) return;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) { if (e.isIntersecting) mark(e.target.id); });
  }, { rootMargin: '-30% 0px -60% 0px' });
  Object.keys(map).forEach(function (id) {
    var el = document.getElementById(id);
    if (el) io.observe(el);
  });
  if (location.hash && map[location.hash.slice(1)]) mark(location.hash.slice(1));
})();

// Avisa al operador cuando llega una alerta ciudadana nueva (consulta cada 6 segundos).
(function () {
  var badge = document.getElementById('nbadge'), toast = document.getElementById('toast');
  if (!badge || !window.fetch) return;
  var base = document.title, last = null;
  function check() {
    fetch('/api/alertas', { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d) return;
      var n = d.resumen.activas;
      badge.hidden = !n; badge.textContent = n;
      document.title = n ? '(' + n + ') ' + base : base;
      if (last !== null && d.ultima > last) toast.hidden = false;
      last = d.ultima;
    }).catch(function () {});
  }
  check(); setInterval(check, 6000);
})();
