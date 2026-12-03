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

  function open(kol, data, fromNode, viaHistory) {
    opener = fromNode || null;
    var p = K.pick(kol, data.confirmed_date);
    var cur = p.cur, prev = p.prev;

    document.getElementById('d-name').textContent = kol.name;
    var photo = document.getElementById('d-photo');
    photo.hidden = !kol.photo;
    photo.removeAttribute('src');
    if (kol.photo) photo.src = kol.photo;

    var links = document.getElementById('d-links');
    links.replaceChildren(link('텔레그램 채널', kol.channel_url));
    if (kol.twitter_url) links.appendChild(link('X(트위터) @' + kol.twitter, kol.twitter_url));
    if (kol.group_url) links.appendChild(link('그룹방', kol.group_url));
    else links.appendChild(el('span', '', '그룹방 ' + (kol.group_status || '미확인')));

    var error = document.getElementById('d-error');
    error.hidden = !kol.error;
    error.textContent = kol.error ? '수집 문제: ' + kol.error : '';

    var days = kol.days || [];
    var hasData = days.length > 0;
    document.getElementById('d-empty').hidden = hasData;
    document.getElementById('d-data').hidden = !hasData;
    if (hasData) {
      document.getElementById('d-day').textContent = K.longDate(data.confirmed_date) + ' 실적';
      document.getElementById('d-tiles').replaceChildren(
        tile('구독자', kol.subscribers),
        tile('게시 수', cur && cur.posts, cur && cur.posts, prev && prev.posts, false),
        tile('총 조회수', cur && cur.views, cur && cur.views, prev && prev.views, true),
        tile('평균 조회수', cur && cur.avg_views, cur && cur.avg_views, prev && prev.avg_views, true),
        tile('전달 글', cur && cur.forwarded),
        tile('반응', cur && cur.reactions)
      );

      /* 그래프에는 집계가 끝난 날만 넣는다 */
      var full = days.filter(function (d) { return !d.partial; });
      var step = Math.ceil(full.length / 7);
      var last = full.length - 1;
      function dayItems(key) {
        return full.map(function (d, i) {
          return {
            name: K.longDate(d.date),
            tick: (last - i) % step === 0 ? K.shortDate(d.date) : '',
            value: d[key]
          };
        });
      }
      var range = full.length ? ' 최근 ' + full.length + '일' : '';
      barChart(document.getElementById('c-posts'), '일별 게시 수', range, dayItems('posts'), last);
      barChart(document.getElementById('c-avg'), '일별 평균 조회수', range, dayItems('avg_views'), last);

      var hours = kol.hours || [];
      var peak = 0;
      hours.forEach(function (v, i) { if (v > hours[peak]) peak = i; });
      barChart(document.getElementById('c-hours'), '시간대별 게시 수',
        ' 최근 ' + (kol.hour_days || 0) + '일 합계',
        hours.map(function (v, h) {
          return { name: h + '시', tick: h % 3 === 0 ? h + '시' : '', value: v };
        }), peak);

      var rows = document.getElementById('d-rows');
      rows.replaceChildren.apply(rows, days.slice().reverse().map(function (d) {
        var tr = el('tr', d.partial ? 'partial' : '');
        var head = el('th', '', K.longDate(d.date));
        head.scope = 'row';
        if (d.partial) head.appendChild(el('span', 'tag', '집계 중'));
        tr.appendChild(head);
        [d.posts, d.forwarded, d.views, d.avg_views, d.reactions].forEach(function (v) {
          tr.appendChild(el('td', '', K.num(v)));
        });
        return tr;
      }));
    }

    /* 열 때 방문 기록을 하나 쌓아 두어, 뒤로 가기를 누르면 팝업만 닫히게 한다 */
    var url = '#' + encodeURIComponent(kol.channel);
    if (dlg.open || viaHistory) history.replaceState({ detail: true }, '', url);
    else history.pushState({ detail: true }, '', url);
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
  }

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
