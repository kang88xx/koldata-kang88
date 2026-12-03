/* 메인 화면: KOL 칸 목록 */
(function () {
  'use strict';

  var K = window.KOL;
  var grid = document.getElementById('kol-grid');
  var tpl = document.getElementById('tpl-card');
  var message = document.getElementById('message');
  var sortSel = document.getElementById('sort');
  var searchBox = document.getElementById('search');
  var state = { data: null, rows: [] };

  function sortValue(row, key) {
    if (key === 'subscribers') return row.kol.subscribers;
    return row.cur ? row.cur[key] : null;
  }

  /* 선택한 기준으로 내림차순 정렬하고 순위를 매긴다. 값이 없는 KOL은 맨 뒤 */
  function rank(rows, key) {
    var sorted = rows.slice().sort(function (a, b) {
      var va = sortValue(a, key), vb = sortValue(b, key);
      var ha = va !== null && va !== undefined, hb = vb !== null && vb !== undefined;
      if (ha !== hb) return ha ? -1 : 1;
      if (ha && va !== vb) return vb - va;
      return a.kol.name.localeCompare(b.kol.name, 'ko');
    });
    sorted.forEach(function (row, i) { row.rank = i + 1; });
    return sorted;
  }

  function setDelta(node, cur, prev, asPercent) {
    node.className = 'delta';
    node.removeAttribute('aria-label');
    if (cur === null || cur === undefined || prev === null || prev === undefined) {
      node.textContent = '';
      return;
    }
    var diff = cur - prev;
    var size;
    if (asPercent) {
      if (prev === 0) { node.textContent = ''; return; }
      size = Math.abs(diff / prev * 100).toFixed(1) + '%';
    } else {
      size = K.num(Math.abs(diff));
    }
    if (diff === 0) {
      node.textContent = '변동 없음';
      return;
    }
    node.textContent = (diff > 0 ? '▲ ' : '▼ ') + size;
    node.classList.add(diff > 0 ? 'up' : 'down');
    node.setAttribute('aria-label', '전일 대비 ' + size + (diff > 0 ? ' 증가' : ' 감소'));
  }

  function card(row) {
    var kol = row.kol, cur = row.cur, prev = row.prev;
    var node = tpl.content.firstElementChild.cloneNode(true);
    var f = {};
    node.querySelectorAll('[data-f]').forEach(function (el) { f[el.dataset.f] = el; });

    f.rank.textContent = row.rank;
    f.rank.setAttribute('aria-label', row.rank + '위');

    if (kol.photo) {
      f.photo.src = kol.photo;
      f.initial.remove();
    } else {
      f.photo.remove();
      f.initial.textContent = kol.name.slice(0, 1);
    }

    f.name.textContent = kol.name;
    f.name.href = kol.channel_url;
    f.name.title = kol.name + ' 텔레그램 채널 열기';
    f.detail.href = 'kol.html?c=' + encodeURIComponent(kol.channel);
    f.detail.setAttribute('aria-label', kol.name + ' 상세');

    if (kol.twitter_url) {
      f.x.href = kol.twitter_url;
      f.x.setAttribute('aria-label', 'X(트위터) @' + kol.twitter + ' 열기');
      f.nox.remove();
    } else {
      f.x.remove();
    }

    f.subs.textContent = K.num(kol.subscribers);
    f.posts.textContent = cur ? K.num(cur.posts) : '—';
    f.views.textContent = cur ? K.num(cur.views) : '—';
    f.avg.textContent = cur ? K.num(cur.avg_views) : '—';
    setDelta(f.postsDelta, cur && cur.posts, prev && prev.posts, false);
    setDelta(f.viewsDelta, cur && cur.views, prev && prev.views, true);
    setDelta(f.avgDelta, cur && cur.avg_views, prev && prev.avg_views, true);

    f.group.textContent = kol.group_status || '미확인';

    if (kol.error) {
      var warn = document.createElement('div');
      warn.className = 'card-error';
      warn.textContent = '수집 문제: ' + kol.error;
      node.appendChild(warn);
    }
    return node;
  }

  function render() {
    var sorted = rank(state.rows, sortSel.value);
    var query = searchBox.value.trim().toLowerCase();
    var shown = sorted.filter(function (row) {
      if (!query) return true;
      return row.kol.name.toLowerCase().indexOf(query) !== -1 ||
        row.kol.channel.toLowerCase().indexOf(query) !== -1;
    });
    grid.replaceChildren.apply(grid, shown.map(card));
    if (shown.length === 0) {
      message.textContent = state.rows.length === 0
        ? '등록된 KOL이 없습니다.'
        : '검색 결과가 없습니다.';
      message.hidden = false;
    } else {
      message.hidden = true;
    }
  }

  K.load().then(function (data) {
    state.data = data;
    state.rows = data.kols.map(function (kol) {
      var p = K.pick(kol, data.confirmed_date);
      return { kol: kol, cur: p.cur, prev: p.prev, rank: 0 };
    });
    document.getElementById('status').textContent = K.statusText(data);
    var collected = data.kols.filter(function (k) { return (k.days || []).length > 0; }).length;
    document.getElementById('counts').textContent =
      '등록 KOL ' + data.kols.length + ' · 채널 수집 ' + collected + ' · 그룹방 수집 0';
    sortSel.addEventListener('change', render);
    searchBox.addEventListener('input', render);
    render();
  }).catch(function () {
    document.getElementById('status').textContent = '불러오기 실패';
    message.textContent = '데이터를 불러오지 못했습니다. 잠시 뒤 새로 고침해 주세요.';
    message.hidden = false;
  });
})();
