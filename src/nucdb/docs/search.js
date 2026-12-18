(function () {
  var q = document.getElementById('q'), out = document.getElementById('hits');
  if (!q || !window.NUCDB_SEARCH) return;
  function esc(s) {
    return s.replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; });
  }
  function mark(s, words) {
    s = esc(s);
    words.forEach(function (w) {
      var rx = new RegExp('(' + esc(w).replace(/[^\w\s]/g, function (c) { return '\\' + c; }) + ')', 'ig');
      s = s.replace(rx, '<mark>$1</mark>');
    });
    return s;
  }
  function run() {
    var words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) { out.innerHTML = ''; return; }
    var hits = [];
    window.NUCDB_SEARCH.forEach(function (e) {
      var t = e.t.toLowerCase(), x = e.x.toLowerCase(), score = 0;
      for (var i = 0; i < words.length; i++) {
        var inT = t.indexOf(words[i]) >= 0, inX = x.indexOf(words[i]) >= 0;
        if (!inT && !inX) return;
        score += inT ? 10 : 1;
      }
      hits.push([score, e]);
    });
    hits.sort(function (a, b) { return b[0] - a[0]; });
    out.innerHTML = hits.slice(0, 40).map(function (h) {
      var e = h[1], i = e.x.toLowerCase().indexOf(words[0]);
      var snip = e.x.substr(Math.max(0, i - 40), 120);
      return '<a href="' + e.u + '">' + mark(e.t, words) + '<small>' + esc(e.p) + ' · ' + mark(snip, words) + '</small></a>';
    }).join('') || '<small>nichts gefunden</small>';
  }
  q.addEventListener('input', run);
  var m = location.search.match(/[?&]q=([^&]*)/);
  if (m) { q.value = decodeURIComponent(m[1].replace(/\+/g, ' ')); run(); }
})();
