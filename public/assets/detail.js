/* 상세 팝업: 칸을 누르면 그 채널의 실적을 레이어로 띄운다 */
(function () {
  'use strict';

  var K = window.KOL;
  var el = K.el;
  var dlg = document.getElementById('detail');
  var opener = null;

  /* 축 최댓값을 보기 좋은 수로 올린다 (가운데 눈금도 깔끔한 수가 되게) */
  function niceMax(value) {
    if (value <= 4) return 4;
    if (value <= 10) return value <= 6 ? 6 : value <= 8 ? 8 : 10;
    var pow = Math.pow(10, Math.floor(Math.log10(value)));
    var steps = [1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10];
    for (var i = 0; i < steps.length; i++) {
      if (value <= steps[i] * pow) return steps[i] * pow;
    }
    return 10 * pow;
  }

  /* 단일 계열 세로 막대 그래프.
     items: [{ name: 툴팁에 쓰는 이름, tick: 가로축 글자(없으면 비움), value }] */
  function barChart(fig, title, sub, items, labelIndex) {
    fig.replaceChildren();
    var caption = el('figcaption', 'chart-title', title);
    if (sub) caption.appendChild(el('span', 'chart-sub', sub));
    fig.appendChild(caption);

    var top = 0;
    items.forEach(function (it) { if (it.value > top) top = it.value; });
    var max = niceMax(top);

    var wrap = el('div', 'plot-wrap');
    var axis = el('div', 'yaxis');
    [max, max / 2, 0].forEach(function (v) { axis.appendChild(el('span', '', K.compact(v))); });
    axis.setAttribute('aria-hidden', 'true');
    var plot = el('div', 'plot');
    var bars = el('div', 'bars');
    var tip = el('div', 'tip');
    tip.hidden = true;
    var ticks = el('div', 'xlabels');
    ticks.setAttribute('aria-hidden', 'true');

    items.forEach(function (it, i) {
      var value = it.value === null || it.value === undefined ? 0 : it.value;
      var pct = value / max * 100;
      var slot = el('div', 'slot');
      var bar = el('div', 'bar');
      bar.style.height = pct + '%';
      if (i === labelIndex && value > 0) bar.appendChild(el('span', 'bar-label', K.num(value)));
      slot.appendChild(bar);
      function show() {
        tip.replaceChildren(el('b', '', K.num(it.value)), document.createTextNode(it.name));
        tip.style.left = (slot.offsetLeft + slot.offsetWidth / 2) + 'px';
        tip.style.bottom = 'calc(' + pct + '% + 8px)';
        tip.hidden = false;
      }
      slot.addEventListener('pointerenter', show);
      slot.addEventListener('pointerleave', function () { tip.hidden = true; });
      bars.appendChild(slot);
      ticks.appendChild(el('span', '', it.tick || ''));
    });

    plot.appendChild(bars);
    plot.appendChild(tip);
    wrap.appendChild(axis);
    wrap.appendChild(plot);
    wrap.appendChild(ticks);
    fig.appendChild(wrap);
  }

  function link(text, href) {
    var a = el('a', '', text);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    return a;
  }

  function tile(label, value, cur, prev, asPercent) {
    var box = el('div', 'tile');
    box.appendChild(el('div', 'label', label));
    box.appendChild(el('div', 'value', K.num(value)));
    if (asPercent !== undefined) {
      var delta = el('div', 'delta');
      K.setDelta(delta, cur, prev, asPercent);
      box.appendChild(delta);
    }
    return box;
  }

  /* 그래프와 표에 쓰는 구간들. 일·주·월은 하루씩, 3개월은 7일씩 묶는다.
     빠짐없이 수집된 구간만 넣는다 */
  function buckets(kol, endIso, p) {
    var size = p.key === 'quarter' ? 7 : 1;
    var count = p.key === 'day' ? 14 : p.days / size;
    var list = [];
    for (var i = count - 1; i >= 0; i--) {
      var end = K.addDays(endIso, -i * size);
      var sum = K.total(kol, end, size);
      if (sum && sum.full) {
        list.push({
          name: K.rangeText(end, size),
          tick: K.shortDate(K.addDays(end, -(size - 1))),
          sum: sum
        });
      }
    }
    return list;
  }

  function row(label, sum, tag) {
    var tr = el('tr', tag ? 'partial' : '');
    var head = el('th', '', label);
    head.scope = 'row';
    if (tag) head.appendChild(el('span', 'tag', tag));
    tr.appendChild(head);
    [sum.posts, sum.forwarded, sum.views, sum.avg_views, sum.reactions].forEach(function (v) {
      tr.appendChild(el('td', '', K.num(v)));
    });
    return tr;
  }

  var shown = null;

  /* 팝업 안을 지금 고른 기간으로 채운다 */
  function fill(kol, data) {
    var p = K.period();
    var picked = K.pick(kol, data.confirmed_date, p);
    var cur = picked.cur, prev = picked.prev;

    document.getElementById('d-name').textContent = kol.name;
    var photo = document.getElementById('d-photo');
    photo.hidden = !kol.photo;
    var src = kol.photo || '';
    if (photo.getAttribute('src') !== src) {
      photo.removeAttribute('src');
      if (src) photo.src = src;
    }

    var links = document.getElementById('d-links');
    links.replaceChildren(link('텔레그램 채널', kol.channel_url));
    if (kol.twitter_url) links.appendChild(link('X(트위터) @' + kol.twitter, kol.twitter_url));
    if (kol.group_url) links.appendChild(link('그룹방', kol.group_url));
    else links.appendChild(el('span', '', '그룹방 ' + (kol.group_status || '미확인')));

    var error = document.getElementById('d-error');
    error.hidden = !kol.error;
    error.textContent = kol.error ? '수집 문제: ' + kol.error : '';

    var hasData = !!(kol.series || kol.partial);
    document.getElementById('d-empty').hidden = hasData;
    document.getElementById('d-data').hidden = !hasData;
    if (!hasData) return;

    var label = K.rangeText(data.confirmed_date, p.days) + ' 실적';
    if (!cur) label += ' · 이 기간에 수집된 날이 없습니다';
    else if (!cur.full) label += ' · 수집된 ' + cur.covered + '일 기준';
    document.getElementById('d-day').textContent = label;
    document.getElementById('d-tiles').replaceChildren(
      tile('구독자', kol.subscribers),
      tile('게시 수', cur && cur.posts, cur && cur.posts, prev && prev.posts, false),
      tile('총 조회수', cur && cur.views, cur && cur.views, prev && prev.views, true),
      tile('평균 조회수', cur && cur.avg_views, cur && cur.avg_views, prev && prev.avg_views, true),
      tile('전달 글', cur && cur.forwarded),
      tile('반응', cur && cur.reactions)
    );

    var list = buckets(kol, data.confirmed_date, p);
    var weekly = p.key === 'quarter';
    var unit = weekly ? '주' : '일';
    var step = Math.ceil(list.length / 7);
    var last = list.length - 1;
    function items(key) {
      return list.map(function (b, i) {
        return { name: b.name, tick: (last - i) % step === 0 ? b.tick : '', value: b.sum[key] };
      });
    }
    var range = list.length ? ' 최근 ' + list.length + unit : '';
    barChart(document.getElementById('c-posts'), unit + '별 게시 수', range, items('posts'), last);
    barChart(document.getElementById('c-avg'), unit + '별 평균 조회수', range, items('avg_views'), last);

    var hours = kol.hours || [];
    var peak = 0;
    hours.forEach(function (v, i) { if (v > hours[peak]) peak = i; });
    barChart(document.getElementById('c-hours'), '시간대별 게시 수',
      ' 최근 ' + (kol.hour_days || 0) + '일 합계',
      hours.map(function (v, h) {
        return { name: h + '시', tick: h % 3 === 0 ? h + '시' : '', value: v };
      }), peak);

    /* 표: 그래프와 같은 구간을 최근 것부터. 하루 단위일 때는 집계 중인 날도 맨 위에 둔다 */
    document.getElementById('d-caption').textContent = unit + '별 실적';
    document.getElementById('d-col').textContent = weekly ? '기간' : '날짜';
    var trs = list.slice().reverse().map(function (b) { return row(b.name, b.sum); });
    if (!weekly && kol.partial) {
      var part = kol.partial;
      trs.unshift(row(K.longDate(part.date), {
        posts: part.posts, forwarded: part.forwarded, views: part.views, reactions: part.reactions,
        avg_views: part.viewed ? Math.round(part.views / part.viewed) : null
      }, '집계 중'));
    }
    var rows = document.getElementById('d-rows');
    rows.replaceChildren.apply(rows, trs);
  }

  function open(kol, data, fromNode, viaHistory) {
    opener = fromNode || null;
    shown = { kol: kol, data: data };
    fill(kol, data);

    /* 열 때 방문 기록을 하나 쌓아 두어, 뒤로 가기를 누르면 팝업만 닫히게 한다 */
    var url = '#' + encodeURIComponent(kol.channel);
    if (dlg.open || viaHistory) history.replaceState({ detail: true }, '', url);
    else history.pushState({ detail: true }, '', url);
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
  }

  K.periodControl(document.getElementById('d-period'));
  K.onPeriod(function () {
    if (dlg.open && shown) fill(shown.kol, shown.data);
  });

  var closedByBack = false;
  dlg.addEventListener('close', function () {
    if (!closedByBack && history.state && history.state.detail) history.back();
    closedByBack = false;
    if (opener && document.contains(opener)) opener.focus();
    opener = null;
  });
  window.addEventListener('popstate', function () {
    if (dlg.open) {
      closedByBack = true;
      dlg.close();
    } else if (K.onHistoryOpen) {
      K.onHistoryOpen();
    }
  });
  /* 바깥 어두운 부분을 누르면 닫는다 */
  dlg.addEventListener('click', function (e) {
    if (e.target === dlg) dlg.close();
  });
  document.getElementById('d-close').addEventListener('click', function () { dlg.close(); });

  K.openDetail = open;
})();
