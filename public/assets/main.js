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
    f.name.title = kol.name;
    f.name.setAttribute('aria-label', kol.name + ' 상세 실적 열기');

    if (kol.twitter_url) {
      f.x.href = kol.twitter_url;
      f.x.setAttribute('aria-label', 'X(트위터) @' + kol.twitter + ' 열기');
      f.nox.remove();
    } else {
      f.x.remove();
    }

    f.subs.textContent = K.num(kol.subscribers);
    f.posts.textContent = cur ? K.num(cur.posts) : '—';
    /* 1억이 넘으면 칸을 넘치므로 '1.2억' 처럼 줄여 쓰고 정확한 값은 풍선말에 둔다 */
    f.views.textContent = cur ? (cur.views >= 100000000 ? K.compact(cur.views) : K.num(cur.views)) : '—';
    if (cur) f.views.title = K.num(cur.views);
    f.avg.textContent = cur ? K.num(cur.avg_views) : '—';
    K.setDelta(f.postsDelta, cur && cur.posts, prev && prev.posts, false);
    /* 기간의 일부만 수집된 채널은 증감 대신 며칠치인지 적는다 */
    if (cur && !cur.full) {
      f.postsDelta.textContent = cur.covered + '일치';
      f.postsDelta.title = '이 기간 가운데 수집된 ' + cur.covered + '일의 합계입니다.';
    }
    K.setDelta(f.viewsDelta, cur && cur.views, prev && prev.views, true);
    K.setDelta(f.avgDelta, cur && cur.avg_views, prev && prev.avg_views, true);

    if (kol.group_url) {
      f.groupLink.href = kol.group_url;
      f.groupLink.setAttribute('aria-label', kol.name + ' 그룹방 열기');
      f.groupTitle.remove();
    } else {
      f.groupLink.remove();
    }
    f.group.textContent = kol.group_status || '미확인';

    if (kol.error) node.appendChild(K.el('div', 'card-error', '수집 문제: ' + kol.error));

    /* 칸 어디를 눌러도 상세가 열린다. 칸 안의 링크(X, 그룹방)는 제 갈 길로 간다 */
    node.addEventListener('click', function (e) {
      if (e.target.closest('a')) return;
      K.openDetail(kol, state.data, f.name);
    });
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
    document.getElementById('status').textContent = K.statusText(data);
    var collected = data.kols.filter(function (k) { return k.series || k.partial; }).length;
    var groups = data.kols.filter(function (k) { return k.group_url; }).length;

    /* 고른 기간으로 합계를 다시 내고 그린다 */
    function apply() {
      var p = K.period();
      state.rows = data.kols.map(function (kol) {
        var picked = K.pick(kol, data.confirmed_date, p);
        return { kol: kol, cur: picked.cur, prev: picked.prev, rank: 0 };
      });
      document.getElementById('counts').textContent =
        K.rangeText(data.confirmed_date, p.days) + ' · 등록 KOL ' + data.kols.length +
        ' · 채널 수집 ' + collected + ' · 그룹방 확인 ' + groups;
      render();
    }
    K.periodControl(document.getElementById('period'));
    K.onPeriod(apply);
    sortSel.addEventListener('change', render);
    searchBox.addEventListener('input', render);
    apply();

    /* 주소 끝에 #채널 이 붙어 있으면 그 채널의 상세를 연다 */
    function fromHash() {
      var wanted;
      try {
        wanted = decodeURIComponent(location.hash.slice(1)).toLowerCase();
      } catch (e) {
        return null;
      }
      if (!wanted) return null;
      return data.kols.filter(function (k) { return k.channel.toLowerCase() === wanted; })[0] || null;
    }
    /* 앞으로 가기로 상세 주소에 돌아왔을 때 */
    K.onHistoryOpen = function () {
      var kol = fromHash();
      if (kol) K.openDetail(kol, data, null, true);
    };
    var first = fromHash();
    if (first) {
      history.replaceState(null, '', location.pathname + location.search);
      K.openDetail(first, data, null);
    }
  }).catch(function () {
    document.getElementById('status').textContent = '불러오기 실패';
    message.textContent = '데이터를 불러오지 못했습니다. 잠시 뒤 새로 고침해 주세요.';
    message.hidden = false;
  });
})();
