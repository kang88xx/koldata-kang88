/* 메인 칸과 상세 팝업이 함께 쓰는 도우미 */
(function () {
  'use strict';

  var nf = new Intl.NumberFormat('ko-KR');
  var cf = new Intl.NumberFormat('ko-KR', { notation: 'compact', maximumFractionDigits: 1 });

  function num(value) {
    return value === null || value === undefined ? '—' : nf.format(value);
  }

  /* 축 눈금용: 1만 미만은 그대로, 그 이상은 '1.2만' 처럼 줄여 쓴다 */
  function compact(value) {
    return value < 10000 ? nf.format(value) : cf.format(value);
  }

  /* '2026-12-03' → '12월 3일' */
  function longDate(iso) {
    var p = iso.split('-');
    return Number(p[1]) + '월 ' + Number(p[2]) + '일';
  }

  /* '2026-12-03' → 'Dec 3' (화면 윗부분의 영어 표기용) */
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function enDate(iso) {
    var p = iso.split('-');
    return MONTHS[Number(p[1]) - 1] + ' ' + Number(p[2]);
  }

  /* '2026-12-03' → '12/3' */
  function shortDate(iso) {
    var p = iso.split('-');
    return Number(p[1]) + '/' + Number(p[2]);
  }

  /* '2026-12-04T03:49:05+09:00' → '12/04 03:49' (한국 시간 그대로 표시) */
  function stamp(iso) {
    return iso.slice(5, 7) + '/' + iso.slice(8, 10) + ' ' + iso.slice(11, 16);
  }

  function addDays(iso, n) {
    var d = new Date(iso + 'T00:00:00Z');
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  }

  function dayDiff(fromIso, toIso) {
    return Math.round((Date.parse(toIso + 'T00:00:00Z') - Date.parse(fromIso + 'T00:00:00Z')) / 86400000);
  }

  /* 실적을 보는 기간. 모두 확정일에서 거슬러 올라가는 연속된 날들이다 */
  var PERIODS = [
    { key: 'day', label: '1D', name: '1일', days: 1, versus: '전일 대비' },
    { key: 'week', label: '1W', name: '1주', days: 7, versus: '이전 7일 대비' },
    { key: 'month', label: '1M', name: '1개월', days: 30, versus: '이전 30일 대비' },
    { key: 'quarter', label: '3M', name: '3개월', days: 91, versus: '이전 13주 대비' }
  ];
  var current = PERIODS[0];
  var listeners = [];

  function period() { return current; }
  function onPeriod(fn) { listeners.push(fn); }
  function setPeriod(key) {
    var next = PERIODS.filter(function (p) { return p.key === key; })[0];
    if (!next || next === current) return;
    current = next;
    listeners.forEach(function (fn) { fn(current); });
  }

  /* 기간 고르는 버튼 묶음을 box 안에 만든다 */
  function periodControl(box) {
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', '집계 기간');
    var buttons = PERIODS.map(function (p) {
      var b = el('button', '', p.label);
      b.type = 'button';
      b.setAttribute('aria-label', p.name);
      b.dataset.period = p.key;
      b.addEventListener('click', function () { setPeriod(p.key); });
      box.appendChild(b);
      return b;
    });
    function mark() {
      buttons.forEach(function (b) {
        b.setAttribute('aria-pressed', b.dataset.period === current.key ? 'true' : 'false');
      });
    }
    onPeriod(mark);
    mark();
  }

  /* '12월 3일' 또는 '11월 27일 ~ 12월 3일' */
  function rangeText(endIso, days) {
    if (days === 1) return longDate(endIso);
    return longDate(addDays(endIso, -(days - 1))) + ' ~ ' + longDate(endIso);
  }

  /* 'Dec 3' 또는 'Nov 27 – Dec 3' */
  function rangeTextEn(endIso, days) {
    if (days === 1) return enDate(endIso);
    return enDate(addDays(endIso, -(days - 1))) + ' – ' + enDate(endIso);
  }

  function load() {
    return fetch('data/summary.json', { cache: 'no-store' }).then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    });
  }

  var SUM_KEYS = ['posts', 'forwarded', 'views', 'viewed', 'reactions'];

  /* endIso 에 끝나는 days 일 동안의 합계.
     수집된 날이 그 기간에 하나도 없으면 null, 일부만 있으면 full 이 거짓이고 covered 가 그 일수 */
  function sumSeries(s, keys, endIso, days) {
    if (!s) return null;
    var last = dayDiff(s.start, endIso);
    var from = Math.max(last - days + 1, 0);
    var to = Math.min(last, s[keys[0]].length - 1);
    if (from > to) return null;
    var out = { covered: to - from + 1 };
    keys.forEach(function (key) {
      var sum = 0;
      for (var i = from; i <= to; i++) sum += s[key][i];
      out[key] = sum;
    });
    out.full = out.covered === days;
    return out;
  }

  function total(kol, endIso, days) {
    var out = sumSeries(kol.series, SUM_KEYS, endIso, days);
    if (out) out.avg_views = out.viewed ? Math.round(out.views / out.viewed) : null;
    return out;
  }

  /* 그룹방 합계. people 은 하루면 그날 참여 인원, 여러 날이면 하루 평균이다
     (누가 썼는지는 저장하지 않으므로 여러 날에 걸친 중복 없는 인원은 셀 수 없다) */
  function groupTotal(kol, endIso, days) {
    var out = sumSeries(kol.group, ['messages', 'speakers'], endIso, days);
    if (out) out.people = Math.round(out.speakers / out.covered);
    return out;
  }

  function pickGroup(kol, confirmedDate, p) {
    p = p || current;
    var cur = groupTotal(kol, confirmedDate, p.days);
    var prev = groupTotal(kol, addDays(confirmedDate, -p.days), p.days);
    return { cur: cur, prev: cur && cur.full && prev && prev.full ? prev : null };
  }

  /* 참여 인원 이름표: 하루는 그대로, 여러 날은 하루 평균임을 밝힌다 */
  function peopleLabel(p) {
    return (p || current).days === 1 ? '참여 인원' : '일평균 인원';
  }

  /* 고른 기간의 합계(cur)와 바로 앞 같은 길이 기간의 합계(prev).
     두 기간이 모두 빠짐없이 수집됐을 때만 prev 를 돌려주어 증감을 비교한다 */
  function pick(kol, confirmedDate, p) {
    p = p || current;
    var cur = total(kol, confirmedDate, p.days);
    var prev = total(kol, addDays(confirmedDate, -p.days), p.days);
    return { cur: cur, prev: cur && cur.full && prev && prev.full ? prev : null };
  }

  function statusText(data) {
    return 'Confirmed through ' + enDate(data.confirmed_date) + ' · Updated ' + stamp(data.generated_at);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  /* 앞 기간 대비 증감을 채운다. asPercent 가 참이면 %, 아니면 개수 차이 */
  function setDelta(node, cur, prev, asPercent) {
    node.className = 'delta';
    node.removeAttribute('aria-label');
    node.textContent = '';
    if (cur === null || cur === undefined || prev === null || prev === undefined) return;
    var diff = cur - prev;
    var size;
    if (asPercent) {
      if (prev === 0) return;
      size = Math.abs(diff / prev * 100).toFixed(1) + '%';
      if (size === '0.0%') diff = 0;
    } else {
      size = num(Math.abs(diff));
    }
    if (diff === 0) {
      node.textContent = '변동 없음';
      return;
    }
    node.textContent = (diff > 0 ? '▲ ' : '▼ ') + size;
    node.classList.add(diff > 0 ? 'up' : 'down');
    node.setAttribute('aria-label', current.versus + ' ' + size + (diff > 0 ? ' 증가' : ' 감소'));
  }

  window.KOL = {
    num: num, compact: compact, longDate: longDate, shortDate: shortDate, stamp: stamp,
    addDays: addDays, rangeText: rangeText, rangeTextEn: rangeTextEn, period: period, onPeriod: onPeriod, setPeriod: setPeriod,
    periodControl: periodControl, total: total, groupTotal: groupTotal, pickGroup: pickGroup,
    peopleLabel: peopleLabel,
    load: load, pick: pick, statusText: statusText, el: el, setDelta: setDelta
  };
})();

/* 머리글 도트 띠: 장식. 칸 위치와 시간 단계만으로 정해지는 규칙이라 같은 시각에는 늘 같은 모양이다.
   칸들이 제각기 다른 박자로 천천히 켜지고 꺼지며, 뜨거운 색 구간이 좌우로 느리게 오간다.
   '움직임 줄이기'를 켠 사람에게는 멈춘 그림을 보여 주고, 탭이 가려져 있으면 쉰다. */
(function () {
  var cv = document.getElementById('dots');
  if (!cv || !cv.getContext) return;
  var PITCH = 4, CELL = 3, ROWS = 6;
  var STEP_MS = 150, HOLD = 26;  /* 한 단계의 길이, 칸 하나가 같은 상태로 머무는 단계 수 */
  var NAVY = '#101A5E', BLUE = '#2F4BFF', YEL = '#FFD21F', RED = '#FF4A1C', LIME = '#C6F81E';
  var g = cv.getContext('2d'), w = 0, tick = 0;
  function rnd(a, b) {
    var h = (a * 374761393 + b * 668265263 + 1274126177) | 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }
  function size() {
    var dpr = window.devicePixelRatio || 1;
    w = cv.clientWidth;
    if (!w) return;
    cv.width = Math.round(w * dpr);
    cv.height = Math.round(ROWS * PITCH * dpr);
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    paint();
  }
  function paint() {
    if (!w) return;
    g.clearRect(0, 0, w, ROWS * PITCH);
    var cols = Math.ceil(w / PITCH), reach = 0.32 * cols;
    var hot = (0.3 + 0.1 * Math.sin(tick / 55)) * cols;
    for (var c = 0; c < cols; c++) {
      var fx = c / cols;
      for (var r = 0; r < ROWS; r++) {
        /* 칸마다 박자가 어긋나 있어 한꺼번에 바뀌지 않는다 */
        var turn = Math.floor((tick + rnd(c * 3 + 1, r + 5) * HOLD) / HOLD);
        var keep = Math.min(1, 1.25 - fx * 1.25) * (1 - r * 0.09);
        if (rnd(c + turn * 131, r) > keep) continue;
        var d = Math.abs(c - hot) / reach, t = rnd(r + 91 + turn * 17, c + 17), col;
        if (d < 0.55) col = t < 0.42 ? YEL : t < 0.8 ? RED : t < 0.92 ? BLUE : LIME;
        else if (d < 1.1) col = t < 0.3 ? YEL : t < 0.45 ? RED : t < 0.95 ? BLUE : LIME;
        else col = t < 0.5 ? NAVY : t < 0.9 ? BLUE : t < 0.95 ? YEL : LIME;
        g.fillStyle = col;
        g.fillRect(c * PITCH, r * PITCH, CELL, CELL);
      }
    }
  }
  var timer;
  size();
  window.addEventListener('resize', function () { clearTimeout(timer); timer = setTimeout(size, 120); });
  var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
  setInterval(function () {
    if (document.hidden || (still && still.matches)) return;
    tick++;
    paint();
  }, STEP_MS);
})();
