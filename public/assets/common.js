/* 메인과 상세 화면이 함께 쓰는 도우미 */
(function () {
  'use strict';

  var nf = new Intl.NumberFormat('ko-KR');

  function num(value) {
    return value === null || value === undefined ? '—' : nf.format(value);
  }

  /* '2026-12-03' → '12월 3일' */
  function longDate(iso) {
    var p = iso.split('-');
    return Number(p[1]) + '월 ' + Number(p[2]) + '일';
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
    (kol.days || []).forEach(function (d) { byDate[d.date] = d; });
    return { cur: byDate[confirmedDate] || null, prev: byDate[prevDate(confirmedDate)] || null };
  }

  function statusText(data) {
    return longDate(data.confirmed_date) + ' 실적 확정 · 수집 ' + stamp(data.generated_at);
  }

  window.KOL = { num: num, longDate: longDate, stamp: stamp, load: load, pick: pick, statusText: statusText };
})();
