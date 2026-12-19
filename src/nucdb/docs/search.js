(function () {
  var q = document.getElementById('q'), out = document.getElementById('hits');
  if (!q || !window.NUCDB_SEARCH) return;
  function esc(s) {
    return s.replace(/[&<>"]/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; });
  }
  function mark(s, words) {
    // Treffer im Rohtext bestimmen und erst dann stückweise escapen (sonst zerfallen &amp; und <mark>)
    var low = s.toLowerCase(), on = [];
    for (var n = 0; n < s.length; n++) on.push(false);
    words.forEach(function (w) {
      for (var i = w ? low.indexOf(w) : -1; i >= 0; i = low.indexOf(w, i + 1))
        for (var k = i; k < i + w.length; k++) on[k] = true;
    });
    var res = '', i = 0;
    while (i < s.length) {
      var j = i;
      while (j < s.length && on[j] === on[i]) j++;
      var part = esc(s.slice(i, j));
      res += on[i] ? '<mark>' + part + '</mark>' : part;
      i = j;
    }
    return res;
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
