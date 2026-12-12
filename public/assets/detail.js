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
    var bars = el('div', 'plot-bars');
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
      slot.tabIndex = 0;
      slot.setAttribute('aria-label', it.name + ' ' + K.num(it.value));
      function show() {
        tip.replaceChildren(el('b', '', K.num(it.value)), document.createTextNode(it.name));
        tip.style.left = (slot.offsetLeft + slot.offsetWidth / 2) + 'px';
        tip.style.bottom = 'calc(' + pct + '% + 8px)';
        tip.hidden = false;
      }
      slot.addEventListener('pointerenter', show);
      slot.addEventListener('focus', show);
      slot.addEventListener('blur', function () { tip.hidden = true; });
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
      var group = K.groupTotal(kol, end, size);
      if (group && !group.full) group = null;
      if (sum && !sum.full) sum = null;
      if (sum || group) {
        list.push({
          name: K.rangeText(end, size),
          tick: K.shortDate(K.addDays(end, -(size - 1))),
          sum: sum,
          group: group
        });
      }
    }
    return list;
  }

  /* 표의 한 줄. sum 은 채널 실적, group 은 그룹방 값(그룹방 칸을 보일 때만 { messages, people } 또는 null) */
  function row(label, sum, group, withGroup, tag) {
    var tr = el('tr', tag ? 'partial' : '');
    var head = el('th', '', label);
    head.scope = 'row';
    if (tag) head.appendChild(el('span', 'tag', tag));
    tr.appendChild(head);
    var cells = sum ? [sum.posts, sum.forwarded, sum.views, sum.avg_views, sum.reactions]
      : [null, null, null, null, null];
    if (withGroup) cells.push(group ? group.messages : null);
    cells.forEach(function (v) { tr.appendChild(el('td', '', K.num(v))); });
    if (withGroup) tr.appendChild(el('td', '', K.ui.people(group)));
    return tr;
  }

  /* 막대 그래프에 넣을 항목들. 값이 없는 구간은 뺀다 */
  function chartItems(list, read) {
    var kept = list.filter(function (b) { return read(b) !== undefined; });
    var step = Math.ceil(kept.length / 7);
    var last = kept.length - 1;
    return kept.map(function (b, i) {
      return { name: b.name, tick: (last - i) % step === 0 ? b.tick : '', value: read(b) };
    });
  }

  var shown = null;

  /* 팝업 안을 지금 고른 기간으로 채운다 */
  function fill(kol, data) {
    var p = K.period();
    var picked = K.pick(kol, data.confirmed_date, p);
    var cur = picked.cur, prev = picked.prev;

    document.getElementById('d-name').textContent = kol.name;
    document.getElementById('d-star').innerHTML = K.ui.star(kol);
    document.getElementById('d-promo').hidden = !kol.promo_unfit;
    var photo = document.getElementById('d-photo');
    photo.hidden = !kol.photo;
    var src = kol.photo || '';
    if (photo.getAttribute('src') !== src) {
      photo.removeAttribute('src');
      if (src) photo.src = src;
    }

    var links = document.getElementById('d-links');
    links.replaceChildren(link('@' + kol.channel, kol.channel_url));
    if (kol.twitter_url) links.appendChild(link('X @' + kol.twitter, kol.twitter_url));
    if (kol.group_url) links.appendChild(link('그룹방', kol.group_url));
    else links.appendChild(el('span', '', '그룹방 ' + (kol.group_status || '미확인')));

    var error = document.getElementById('d-error');
    error.hidden = !kol.error;
    error.textContent = kol.error ? '수집 문제: ' + kol.error : '';

    var withGroup = !!(kol.group || kol.group_partial);
    var groupPicked = K.pickGroup(kol, data.confirmed_date, p);
    document.getElementById('d-room').innerHTML = K.ui.room({ k: kol, g: groupPicked.cur });
    var hasData = !!(kol.series || kol.partial || withGroup);
    document.getElementById('d-empty').hidden = hasData;
    document.getElementById('d-data').hidden = !hasData;
    if (!hasData) return;

    var label = K.rangeText(data.confirmed_date, p.days) + ' 실적';
    if (!cur) label += ' · 이 기간에 수집된 날이 없습니다';
    else if (!cur.full) label += ' · 수집된 ' + cur.covered + '일 기준';
    document.getElementById('d-day').textContent = label;
    var tiles = [
      tile('구독자', kol.subscribers),
      tile('게시 수', cur && cur.posts, cur && cur.posts, prev && prev.posts, false),
      tile('총 조회수', cur && cur.views, cur && cur.views, prev && prev.views, true),
      tile('평균 조회수', cur && cur.avg_views, cur && cur.avg_views, prev && prev.avg_views, true)
    ];
    var secondary = [tile('전달 글', cur && cur.forwarded), tile('반응', cur && cur.reactions)];
    if (withGroup) {
      var g = groupPicked;
      var part = g.cur && !g.cur.full ? ' (' + g.cur.covered + '일치)' : '';
      secondary.push(
        tile('그룹방 대화 수' + part, g.cur && g.cur.messages,
          g.cur && g.cur.messages, g.prev && g.prev.messages, true),
        tile('그룹방 ' + K.peopleLabel(p), g.cur && g.cur.people,
          g.cur && g.cur.people, g.prev && g.prev.people, true)
      );
      secondary[3].querySelector('.value').textContent = K.ui.people(g.cur);
    }
    var tileBox = document.getElementById('d-tiles');
    tileBox.replaceChildren.apply(tileBox, tiles);
    var secondaryBox = document.getElementById('d-secondary');
    secondaryBox.replaceChildren.apply(secondaryBox, secondary);

    var list = buckets(kol, data.confirmed_date, p);
    var weekly = p.key === 'quarter';
    var unit = weekly ? '주' : '일';
    function draw(id, title, read) {
      var items = chartItems(list, read);
      barChart(document.getElementById(id), title,
        items.length ? ' 최근 ' + items.length + unit : '', items, items.length - 1);
      return items.length;
    }
    draw('c-posts', unit + '별 게시 수', function (b) { return b.sum ? b.sum.posts : undefined; });
    draw('c-avg', unit + '별 평균 조회수', function (b) { return b.sum ? b.sum.avg_views : undefined; });
    var groupFig = document.getElementById('c-group');
    groupFig.hidden = !withGroup;
    if (withGroup) {
      draw('c-group', unit + '별 그룹방 대화 수', function (b) { return b.group ? b.group.messages : undefined; });
    }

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
    document.getElementById('d-people').textContent = weekly ? '일평균 인원' : '참여 인원';
    Array.prototype.forEach.call(document.querySelectorAll('#detail .g-col'), function (th) {
      th.hidden = !withGroup;
    });
    var trs = list.slice().reverse().map(function (b) {
      return row(b.name, b.sum, b.group, withGroup);
    });
    if (!weekly) {
      /* 집계 중인 날: 채널과 그룹방의 마지막 수집일이 다를 수 있어 날짜별로 따로 낸다 */
      var pending = {};
      if (kol.partial) {
        pending[kol.partial.date] = { sum: {
          posts: kol.partial.posts, forwarded: kol.partial.forwarded, views: kol.partial.views,
          reactions: kol.partial.reactions,
          avg_views: kol.partial.viewed ? Math.round(kol.partial.views / kol.partial.viewed) : null
        } };
      }
      if (kol.group_partial) {
        var slot = pending[kol.group_partial.date] || (pending[kol.group_partial.date] = {});
        slot.group = { messages: kol.group_partial.messages, people: kol.group_partial.speakers };
      }
      Object.keys(pending).sort().forEach(function (date) {
        if (date > data.confirmed_date) {
          trs.unshift(row(K.longDate(date), pending[date].sum, pending[date].group, withGroup, "집계 중"));
        }
      });
    }
    var rows = document.getElementById('d-rows');
    rows.replaceChildren.apply(rows, trs);
  }

  function detailURL(channel) {
    var url = new URL(location.href);
    url.searchParams.set('period', K.period().key);
    url.hash = encodeURIComponent(channel);
    return url.pathname + url.search + url.hash;
  }

  function open(kol, data, fromNode, viaHistory) {
    opener = fromNode || null;
    shown = { kol: kol, data: data };
    fill(kol, data);

    /* 열 때 방문 기록을 하나 쌓아 두어, 뒤로 가기를 누르면 팝업만 닫히게 한다 */
    var url = detailURL(kol.channel);
    if (dlg.open || viaHistory) history.replaceState({ detail: true }, '', url);
    else history.pushState({ detail: true }, '', url);
    if (!dlg.open) dlg.showModal();
    dlg.scrollTop = 0;
  }

  K.periodControl(document.getElementById('d-period'));
  document.getElementById('d-period').setAttribute('aria-label', '상세 집계 기간');
  K.onPeriod(function () {
    if (dlg.open && shown) {
      fill(shown.kol, shown.data);
      history.replaceState({ detail: true }, '', detailURL(shown.kol.channel));
    }
  });

  var closedByBack = false;
  dlg.addEventListener('close', function () {
    if (!closedByBack && history.state && history.state.detail) history.back();
    closedByBack = false;
    if (opener && document.contains(opener)) opener.focus({ preventScroll: true });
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
