/*
  Ahy pronunciation widget: an animated mouth that moves in time with the audio.
  Vanilla JS, no dependencies, about 4 KB. Our own line drawing in a flat, Google-like style. Drawn from scratch, not traced from any other product.

  Markup: see page-content.html (the element with class "ahy-say").
  The mouth follows audio.currentTime, so it stays in sync at normal and slow speed.
  The timeline (data-timeline on the .ahy-say element) is matched to audio/ahy-pronunciation.mp3.
  If the audio file is replaced, update the timeline times (seconds) to match the new file.
*/
(function () {
  'use strict';

  // Mouth shapes (visemes), in a 240x240 drawing. w = half width of the mouth,
  // u = upper opening, l = lower opening (the jaw drops with it), r = lip rounding (0 spread, 1 round),
  // t = how much of the upper teeth shows.
  var SHAPES = {
    rest: { w: 66, u: 0,  l: 0,  r: 0,   t: 0 },
    aa:   { w: 58, u: 14, l: 30, r: 0.1, t: 0.7 }, // "Aah": jaw drops, mouth open
    h:    { w: 56, u: 8,  l: 16, r: 0.1, t: 0.6 }, // "h": breath, mouth half open
    ee:   { w: 74, u: 6,  l: 9,  r: 0,   t: 1 },   // "ee": lips spread, teeth show
    k:    { w: 62, u: 5,  l: 10, r: 0,   t: 0.7 },
    o:    { w: 40, u: 13, l: 20, r: 0.9, t: 0.3 },
    u:    { w: 30, u: 7,  l: 10, r: 1,   t: 0 },
    i:    { w: 70, u: 5,  l: 8,  r: 0,   t: 1 }
  };

  var CX = 120, CY = 106;

  function lerp(a, b, k) { return a + (b - a) * k; }
  function ease(k) { return k * k * (3 - 2 * k); }
  function mix(a, b, k) {
    return { w: lerp(a.w, b.w, k), u: lerp(a.u, b.u, k), l: lerp(a.l, b.l, k), r: lerp(a.r, b.r, k), t: lerp(a.t, b.t, k) };
  }

  function shapeAt(timeline, time) {
    if (time <= timeline[0][0]) return SHAPES[timeline[0][1]];
    for (var i = 1; i < timeline.length; i++) {
      if (time <= timeline[i][0]) {
        var a = timeline[i - 1], b = timeline[i];
        var k = (time - a[0]) / Math.max(0.001, b[0] - a[0]);
        return mix(SHAPES[a[1]], SHAPES[b[1]], ease(k));
      }
    }
    return SHAPES[timeline[timeline.length - 1][1]];
  }

  function n(v) { return Math.round(v * 10) / 10; }

  function paths(s) {
    var w = s.w, L = CX - w, R = CX + w, k = 0.55 + 0.4 * s.r;
    var top = CY - s.u, bot = CY + s.l, j = s.l * 0.55;   // j: how far the jaw and chin move down
    var inner = 'M' + n(L) + ' ' + CY +
      ' C' + n(CX - w * k) + ' ' + n(top) + ' ' + n(CX + w * k) + ' ' + n(top) + ' ' + n(R) + ' ' + CY +
      ' C' + n(CX + w * k) + ' ' + n(bot) + ' ' + n(CX - w * k) + ' ' + n(bot) + ' ' + n(L) + ' ' + CY + ' Z';
    var ut = CY - 18 - s.u * 0.9;                         // top edge of the upper lip
    var upper = 'M' + n(L) + ' ' + CY +
      ' C' + n(L + w * 0.3) + ' ' + n(ut + 6) + ' ' + n(CX - w * 0.42) + ' ' + n(ut - 1) + ' ' + n(CX - w * 0.16) + ' ' + n(ut) +
      ' Q' + CX + ' ' + n(ut + 4) + ' ' + n(CX + w * 0.16) + ' ' + n(ut) +
      ' C' + n(CX + w * 0.42) + ' ' + n(ut - 1) + ' ' + n(R - w * 0.3) + ' ' + n(ut + 6) + ' ' + n(R) + ' ' + CY;
    var lb = CY + 20 + s.l;                               // bottom edge of the lower lip
    var lower = 'M' + n(L) + ' ' + CY +
      ' C' + n(L + w * 0.3) + ' ' + n(lb) + ' ' + n(R - w * 0.3) + ' ' + n(lb) + ' ' + n(R) + ' ' + CY;
    var cy = 154 + j;
    var chin = 'M' + (CX - 20) + ' ' + n(cy + 4) + ' Q' + CX + ' ' + n(cy - 6) + ' ' + (CX + 20) + ' ' + n(cy + 4);
    var jb = 204 + j;
    var jaw = 'M-4 112 C30 150 70 ' + n(jb) + ' 120 ' + n(jb) + ' C170 ' + n(jb) + ' 210 150 244 116 L244 250 L-4 250 Z';
    return { inner: inner, upper: upper, lower: lower, chin: chin, jaw: jaw, top: top };
  }

  function init(root) {
    var audio = root.querySelector('audio');
    var svg = root.querySelector('.ahy-say__mouth');
    if (!audio || !svg) return;
    var timeline = JSON.parse(root.getAttribute('data-timeline'));
    var syllables = JSON.parse(root.getAttribute('data-syllables') || '[]');
    var sylEls = root.querySelectorAll('[data-syl]');
    var q = function (c) { return svg.querySelector(c); };
    var inner = q('.inside'), clip = q('#ahy-say-clip path'), teeth = q('.teeth');
    var upper = q('.upper'), lower = q('.lower'), chin = q('.chin'), jaw = q('.jaw');
    var buttons = root.querySelectorAll('button[data-rate]');
    var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var frame = null;

    function draw(s) {
      var p = paths(s);
      inner.setAttribute('d', p.inner);
      clip.setAttribute('d', p.inner);
      upper.setAttribute('d', p.upper);
      lower.setAttribute('d', p.lower);
      chin.setAttribute('d', p.chin);
      jaw.setAttribute('d', p.jaw);
      teeth.setAttribute('y', n(p.top - 1));
      teeth.setAttribute('height', n(Math.max(0, 8 * s.t)));
    }

    function mark(time, playing) {
      for (var i = 0; i < sylEls.length; i++) {
        var on = false, idx = +sylEls[i].getAttribute('data-syl');
        (syllables[idx] || []).forEach(function (r) { if (playing && time >= r[0] && time < r[1]) on = true; });
        sylEls[i].classList.toggle('is-active', on);
      }
    }

    function tick() {
      var t = audio.currentTime;
      if (!reduced) draw(shapeAt(timeline, t));
      mark(t, true);
      if (!audio.paused && !audio.ended) frame = requestAnimationFrame(tick);
    }

    function stop() {
      cancelAnimationFrame(frame);
      draw(SHAPES.rest);
      mark(0, false);
      root.classList.remove('is-playing');
      buttons.forEach(function (b) { b.setAttribute('aria-pressed', 'false'); });
    }

    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        audio.pause();
        audio.currentTime = 0;
        audio.playbackRate = parseFloat(btn.getAttribute('data-rate')) || 1;
        if ('preservesPitch' in audio) audio.preservesPitch = true;
        buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b === btn)); });
        root.classList.add('is-playing');
        var played = audio.play();
        if (played && played.catch) played.catch(stop);
      });
    });

    audio.addEventListener('play', function () { cancelAnimationFrame(frame); frame = requestAnimationFrame(tick); });
    audio.addEventListener('ended', stop);
    draw(SHAPES.rest);
    root.classList.add('is-ready');
  }

  function start() { document.querySelectorAll('.ahy-say').forEach(init); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
