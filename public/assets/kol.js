/* 상세 화면: KOL 한 명의 일별 실적 표 */
(function () {
  'use strict';

  var K = window.KOL;
  var message = document.getElementById('message');

  function fail(text) {
    message.textContent = text;
    message.hidden = false;
  }

  function link(text, href) {
    var a = document.createElement('a');
    a.textContent = text;
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener';
    return a;
  }

  function cell(tag, text) {
    var el = document.createElement(tag);
    el.textContent = text;
    return el;
  }

  K.load().then(function (data) {
    document.getElementById('status').textContent = K.statusText(data);
    var channel = new URLSearchParams(location.search).get('c') || '';
    var kol = data.kols.filter(function (k) {
      return k.channel.toLowerCase() === channel.toLowerCase();
    })[0];
    if (!kol) {
      fail('해당 KOL을 찾을 수 없습니다.');
      return;
    }

    document.title = kol.name + ' · KOL 트래커';
    document.getElementById('kol-name').textContent = kol.name;
    if (kol.photo) {
      var photo = document.getElementById('kol-photo');
      photo.src = kol.photo;
      photo.hidden = false;
    }
    var links = document.getElementById('kol-links');
    links.appendChild(link('텔레그램 채널', kol.channel_url));
    if (kol.twitter_url) links.appendChild(link('X(트위터) @' + kol.twitter, kol.twitter_url));
    links.appendChild(document.createTextNode(
      '구독자 ' + K.num(kol.subscribers) + ' · 그룹방 ' + (kol.group_status || '미확인')));
    document.getElementById('kol-head').hidden = false;

    var days = (kol.days || []).slice().reverse();
    if (days.length === 0) {
      fail(kol.error ? '수집 문제: ' + kol.error : '아직 수집된 실적이 없습니다.');
      return;
    }
    var body = document.getElementById('daily-body');
    days.forEach(function (d) {
      var tr = document.createElement('tr');
      var head = cell('th', K.longDate(d.date));
      head.scope = 'row';
      if (d.partial) {
        tr.className = 'partial';
        var tag = cell('span', '집계 중');
        tag.className = 'tag';
        head.appendChild(tag);
      }
      tr.appendChild(head);
      [d.posts, d.forwarded, d.views, d.avg_views, d.reactions].forEach(function (v) {
        tr.appendChild(cell('td', K.num(v)));
      });
      body.appendChild(tr);
    });
    document.getElementById('table-wrap').hidden = false;
  }).catch(function () {
    document.getElementById('status').textContent = '불러오기 실패';
    fail('데이터를 불러오지 못했습니다. 잠시 뒤 새로 고침해 주세요.');
  });
})();
