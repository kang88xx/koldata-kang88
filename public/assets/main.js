/* 메인 화면: KOL 칸 목록 */
(function () {
  'use strict';

  var K = window.KOL;
  var grid = document.getElementById('kol-grid');
  var tpl = document.getElementById('tpl-card');
  var message = document.getElementById('message');
  var sortSel = document.getElementById('sort');
  var searchBox = document.getElementById('search');
  var pager = document.getElementById('pager');
  var hideUnfit = document.getElementById('hide-unfit');
  var PAGE_SIZE = 100;
  var state = { data: null, rows: [], page: 1 };

  function sortValue(row, key) {
    if (key === 'subscribers') return row.kol.subscribers;
    if (key === 'group') return row.group ? row.group.messages : null;
    return row.cur ? row.cur[key] : null;
  }

  /* 기간의 일부만 수집돼, 다 수집된 곳과 합계를 나란히 견줄 수 없는 값인지 */
  function partial(row, key) {
    if (key === 'subscribers') return false;
    var sum = key === 'group' ? row.group : row.cur;
    return !!sum && !sum.full;
  }

  /* 선택한 기준으로 내림차순 정렬하고 순위를 매긴다.
     기간의 일부만 수집된 KOL은 다 수집된 KOL 뒤에, 값이 없는 KOL은 맨 뒤에 둔다 */
  function rank(rows, key) {
    var sorted = rows.slice().sort(function (a, b) {
      var va = sortValue(a, key), vb = sortValue(b, key);
      var ha = va !== null && va !== undefined, hb = vb !== null && vb !== undefined;
      if (ha !== hb) return ha ? -1 : 1;
      if (ha && partial(a, key) !== partial(b, key)) return partial(a, key) ? 1 : -1;
      if (ha && va !== vb) return vb - va;
      return a.kol.name.localeCompare(b.kol.name, 'ko');
    });
    sorted.forEach(function (row, i) { row.rank = i + 1; });
    return sorted;
  }

  /* 글의 첫 글자. 국기나 결합 이모지도 한 글자로 자른다 */
  function firstLetter(text) {
    if (!text) return '';
    if (window.Intl && Intl.Segmenter) {
      var first = new Intl.Segmenter('ko', { granularity: 'grapheme' }).segment(text)[Symbol.iterator]().next();
      if (!first.done) return first.value.segment;
    }
    return Array.from(text)[0] || '';
  }

  function card(row) {
    var kol = row.kol, cur = row.cur, prev = row.prev;
    var node = tpl.content.firstElementChild.cloneNode(true);
    var f = {};
    node.querySelectorAll('[data-f]').forEach(function (el) { f[el.dataset.f] = el; });

    f.rank.textContent = row.rank;
    f.rank.setAttribute('aria-label', row.rank + '위');
    /* 순위 구간: 1위 / 2위 / 3위 / 10위까지 / 30위까지 */
    if (row.rank <= 3) node.classList.add('top3', 'r' + row.rank);
    else if (row.rank <= 10) node.classList.add('r10');
    else if (row.rank <= 30) node.classList.add('r30');

    /* 프로젝트 홍보에 맞지 않는 채널: 빨간 테두리와 윗변 오른쪽 꼬리표 */
    if (kol.promo_unfit) {
      node.classList.add('unfit');
      node.insertBefore(K.el('div', 'unfit-tag', 'NOT FOR PROMO'), node.firstChild);
    }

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

    /* 그룹방 한 줄: 사진 · 자물쇠(비공개) · 이름. 이름은 칸이 모자라면 … 으로 줄인다.
       수집 계정이 들어가지 못한 방은 줄 뒤에 옅은 주황 바탕을 깐다 */
    var hasGroup = !!kol.group_url || kol.group_status === '비공개';
    if (hasGroup) {
      var isPrivate = kol.group_private === undefined ? !kol.group_url : kol.group_private;
      var groupName = kol.group_title || (isPrivate ? 'Private group' : 'Group');
      f.groupNone.remove();
      if (kol.group_photo) {
        f.groupPhoto.src = kol.group_photo;
        f.groupInitial.remove();
      } else {
        f.groupPhoto.remove();
        /* 이름이 이모지로 시작해도 글자가 깨지지 않게 글자 단위로 자른다 */
        f.groupInitial.textContent = firstLetter(kol.group_title || kol.name);
      }
      if (!isPrivate) f.groupLock.remove();
      if (kol.group_url) {
        f.groupLink.href = kol.group_url;
        f.groupLink.textContent = groupName;
        f.groupLink.title = groupName;
        f.groupLink.setAttribute('aria-label', kol.name + ' 그룹방 ' + groupName + ' 열기' +
          (kol.group_joined === false ? ' (수집 계정이 들어가지 못한 방)' : ''));
        f.groupTitle.remove();
      } else {
        f.groupTitle.textContent = groupName;
        f.groupTitle.title = groupName;
        f.groupLink.remove();
      }
      if (kol.group_joined === false) {
        f.groupRow.classList.add('out');
        f.groupRow.title = '수집 계정이 들어가지 못한 그룹방';
      }
    } else {
      f.groupPhoto.remove();
      f.groupInitial.textContent = '';
      f.groupInitial.classList.add('group-photo-empty');
      f.groupLock.remove();
      f.groupLink.remove();
      f.groupTitle.remove();
    }
    var g = row.group;
    f.peopleLabel.textContent = K.peopleLabel();
    if (g) {
      f.groupMsgs.textContent = K.num(g.messages);
      f.groupPeople.textContent = K.num(g.people);
      if (g.full) f.groupDays.remove();
      else {
        f.groupDays.textContent = ' · ' + g.covered + '일치';
        f.groupDays.title = '이 기간 가운데 수집된 ' + g.covered + '일의 값입니다.';
      }
    } else {
      f.groupDays.remove();
    }

    if (kol.error) node.appendChild(K.el('div', 'card-error', '수집 문제: ' + kol.error));

    /* 칸 어디를 눌러도 상세가 열린다. 칸 안의 링크(X, 그룹방)는 제 갈 길로 간다 */
    node.addEventListener('click', function (e) {
      if (e.target.closest('a')) return;
      K.openDetail(kol, state.data, f.name);
    });
    return node;
  }

  function pageButton(label, page, opts) {
    var b = K.el('button', opts.current ? 'current' : '', label);
    b.type = 'button';
    if (opts.name) b.setAttribute('aria-label', opts.name);
    if (opts.current) b.setAttribute('aria-current', 'page');
    if (opts.disabled) b.disabled = true;
    else {
      b.addEventListener('click', function () {
        state.page = page;
        render();
        /* 버튼을 새로 그리므로, 키보드로 넘기던 사람이 자리를 잃지 않게 현재 쪽 버튼에 초점을 돌려준다 */
        var now = pager.querySelector('[aria-current]');
        if (now) now.focus({ preventScroll: true });
        document.querySelector('.toolbar').scrollIntoView();
      });
    }
    return b;
  }

  /* 칸 아래의 페이지 넘김. 한 페이지면 숨긴다 */
  function drawPager(pages, from, count) {
    pager.hidden = pages <= 1;
    if (pages <= 1) {
      pager.replaceChildren();
      return;
    }
    var cur = state.page;
    var nodes = [pageButton('Prev', cur - 1, { disabled: cur === 1, name: 'Previous page' })];
    var gap = false;
    for (var n = 1; n <= pages; n++) {
      /* 처음, 끝, 현재 앞뒤 두 쪽만 보이고 나머지는 … 로 줄인다 */
      if (n === 1 || n === pages || Math.abs(n - cur) <= 2) {
        nodes.push(pageButton(String(n), n, { current: n === cur, name: 'Page ' + n }));
        gap = false;
      } else if (!gap) {
        nodes.push(K.el('span', 'gap', '…'));
        gap = true;
      }
    }
    nodes.push(pageButton('Next', cur + 1, { disabled: cur === pages, name: 'Next page' }));
    nodes.push(K.el('span', 'range',
      K.num(from + 1) + '–' + K.num(Math.min(from + PAGE_SIZE, count)) + ' / ' + K.num(count)));
    pager.replaceChildren.apply(pager, nodes);
  }

  function render() {
    /* 홍보 부적합 채널을 빼고 보기: 순위도 그 채널들 없이 다시 매긴다 */
    var hiding = hideUnfit.getAttribute('aria-pressed') === 'true';
    var sorted = rank(hiding ? state.rows.filter(function (row) { return !row.kol.promo_unfit; }) : state.rows,
      sortSel.value);
    var query = searchBox.value.trim().toLowerCase();
    var shown = sorted.filter(function (row) {
      if (!query) return true;
      return row.kol.name.toLowerCase().indexOf(query) !== -1 ||
        row.kol.channel.toLowerCase().indexOf(query) !== -1;
    });
    var pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
    if (state.page > pages) state.page = pages;
    var from = (state.page - 1) * PAGE_SIZE;
    grid.replaceChildren.apply(grid, shown.slice(from, from + PAGE_SIZE).map(card));
    drawPager(pages, from, shown.length);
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
    var groupsRead = data.kols.filter(function (k) { return k.group || k.group_partial; }).length;

    /* 고른 기간으로 합계를 다시 내고 그린다 */
    function apply() {
      var p = K.period();
      state.rows = data.kols.map(function (kol) {
        var picked = K.pick(kol, data.confirmed_date, p);
        return { kol: kol, cur: picked.cur, prev: picked.prev, rank: 0,
          group: K.groupTotal(kol, data.confirmed_date, p.days) };
      });
      document.getElementById('counts').textContent =
        K.rangeTextEn(data.confirmed_date, p.days) + ' · KOLs ' + data.kols.length +
        ' · Channels tracked ' + collected + ' · Groups found ' + groups + ' · Groups tracked ' + groupsRead;
      render();
    }
    K.periodControl(document.getElementById('period'));
    K.onPeriod(function () { state.page = 1; apply(); });
    function firstPage() { state.page = 1; render(); }
    sortSel.addEventListener('change', firstPage);
    searchBox.addEventListener('input', firstPage);
    hideUnfit.addEventListener('click', function () {
      hideUnfit.setAttribute('aria-pressed', hideUnfit.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
      firstPage();
    });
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
    document.getElementById('status').textContent = 'Failed to load';
    message.textContent = '데이터를 불러오지 못했습니다. 잠시 뒤 새로 고침해 주세요.';
    message.hidden = false;
  });
})();
