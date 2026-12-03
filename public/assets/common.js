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

  /* '2026-12-03' → '12/3' */
  function shortDate(iso) {
    var p = iso.split('-');
    return Number(p[1]) + '/' + Number(p[2]);
  }

  /* '2026-12-04T03:49:05+09:00' → '12/04 03:49' (한국 시간 그대로 표시) */
  function stamp(iso) {
    return iso.slice(5, 7) + '/' + iso.slice(8, 10) + ' ' + iso.slice(11, 16);
  }

  function prevDate(iso) {
    var d = new Date(iso + 'T00:00:00Z');
    d.setUTCDate(d.getUTCDate() - 1);
    return d.toISOString().slice(0, 10);
  }

  function load() {
    return fetch('data/summary.json', { cache: 'no-store' }).then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    });
  }

  /* 확정일과 그 전날의 집계를 꺼낸다 */
  function pick(kol, confirmedDate) {
    var byDate = {};
    (kol.days || []).forEach(function (d) { if (!d.partial) byDate[d.date] = d; });
    return { cur: byDate[confirmedDate] || null, prev: byDate[prevDate(confirmedDate)] || null };
  }

  function statusText(data) {
    return longDate(data.confirmed_date) + ' 실적 확정 · 수집 ' + stamp(data.generated_at);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  /* 전일 대비 증감을 채운다. asPercent 가 참이면 %, 아니면 개수 차이 */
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
    node.setAttribute('aria-label', '전일 대비 ' + size + (diff > 0 ? ' 증가' : ' 감소'));
  }

  window.KOL = {
    num: num, compact: compact, longDate: longDate, shortDate: shortDate, stamp: stamp,
    load: load, pick: pick, statusText: statusText, el: el, setDelta: setDelta
  };
})();
