(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const K = window.KOL;
  function start(data) {
    const day = data.confirmed_date;
    // 데이터에서 가져온 이름, 링크, 이미지 경로는 HTML에 넣기 전에 이스케이프한다.
    const h = (v) =>
      String(v ?? '').replace(
        /[&<>"']/g,
        (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
      );
    const n = K.num;
    const paths = {
      grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
      table: 'M3 4h18v16H3zM3 9h18M3 14.5h18M9 9v11',
      search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0zM16 16l5 5',
      star: 'M12 2.6l2.9 6.1 6.7.9-4.9 4.7 1.2 6.8-5.9-3.2-5.9 3.2 1.2-6.8-4.9-4.7 6.7-.9z',
      info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0zM12 11v5.5M12 7.3v.3',
      calendar: 'M4 5h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V6q0-1 1-1zM7 3v4M17 3v4M3 10h18',
      eyeOff:
        'M3 3l18 18M9 5.5Q16.5 3 22 12q-1 2.5-3.5 4.5M15 18.5Q7.5 21 2 12q1-2.5 3.5-4.5M9.6 9.6a3.4 3.4 0 0 0 4.8 4.8',
      sort: 'M7 3v17M3.5 16.5L7 20l3.5-3.5M13 5h8M13 10h6M13 15h4',
      down: 'M6 9l6 6 6-6',
      right: 'M9 5l7 7-7 7',
      left: 'M15 5l-7 7 7 7',
      activity: 'M2 12h5l3-9 4 18 3-9h5',
      refresh: 'M21 11a9 9 0 1 0-2.4 7.2M21 5v6h-6M12 7v5l3 2',
      lock: 'M6 10h12q1.5 0 1.5 1.5V19q0 1.5-1.5 1.5H6q-1.5 0-1.5-1.5v-7.5Q4.5 10 6 10zM8 10V7a4 4 0 0 1 8 0v3M12 14v2.5',
      chat: 'M20.8 11.5a8.8 8.8 0 0 1-9 8.6 11 11 0 0 1-4.6-1L3 20.5l1.2-4.7a8.3 8.3 0 0 1-1.4-4.4 9 8.6 0 0 1 18 .1z',
      people:
        'M14 7.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0zM3 20v-1a6 5 0 0 1 6-5h2a6 5 0 0 1 6 5v1M17 4.5a3.5 3.5 0 0 1 0 6.5M19 14.5q3 1.5 3 5',
      close: 'M6 6l12 12M6 18L18 6',
      arrow: 'M12 3v17m-6-6 6 6 6-6',
      cross: 'M3.5 3h5L21 21h-5zM20 3l-6.6 7.5M3.5 21l6.8-7.8',
      warn: 'M12 8v5m0 3v.1M12 3L2 20h20z'
    };
    const icon = (name, size = 17) =>
      `<svg class="ico i-${name}" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
    document.querySelectorAll('[data-icon]').forEach((i) => (i.outerHTML = icon(i.dataset.icon)));
    const hasGroup = (k) => !!k.group_url || k.group_status === '비공개';
    const groups = data.kols.filter(hasGroup),
      good = data.kols.filter((k) => !k.error && (k.series || k.partial)).length;
    const tracked = groups.filter((k) => k.group || k.group_partial).length;
    const period = K.period;
    const segments = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('ko') : null;
    function firstLetter(name) {
      return segments ? [...segments.segment(name)][0]?.segment : Array.from(name)[0];
    }
    // 이 브라우저에 저장된 채널 중 현재 목록에 있는 것만 표시한다.
    const storageKey = 'kol-index-favorites';
    const stars = new Set();
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey));
      if (Array.isArray(saved)) {
        for (const { channel } of data.kols) if (saved.includes(channel)) stars.add(channel);
      }
    } catch {
      /* 저장소를 쓸 수 없을 때는 이 탭에서만 유지한다. */
    }
    let onlySaved = false,
      hide = false,
      table = false,
      page = 1,
      rows = [],
      shown = [];
    const press = (id, on) => $(id).setAttribute('aria-pressed', String(on));
    const pageSize = 24;
    const smallTable = matchMedia('(max-width:1090px)');
    const mobile = matchMedia('(max-width:730px)');
    const compact = matchMedia('(max-width:374px)');
    function layout() {
      $('stamp').textContent =
        K.stamp(data.generated_at).replace('/', '.') + (compact.matches ? ' KST' : ' KST 업데이트');
      $('search').placeholder = compact.matches ? '채널 검색' : '채널명 또는 @아이디';
      if (table) render();
    }
    layout();
    smallTable.addEventListener('change', layout);
    mobile.addEventListener('change', layout);
    compact.addEventListener('change', layout);
    $('health-text').innerHTML =
      `<span>채널 <b>${good}</b> / ${data.kols.length}</span><span>그룹방 <b>${tracked}</b> / ${groups.length}</span>`;
    function rankBadge(rank) {
      const type = rank <= 3 ? 'medal m' + rank : rank <= 10 ? 'topten' : rank <= 30 ? 'high' : '';
      return `<span class="rank ${type}" aria-label="${rank}위">${rank <= 3 ? '<svg viewBox="0 0 11 7" width="22" height="14" shape-rendering="crispEdges" aria-hidden="true"><path fill="#171d3d" d="M0 1h1V0h1v1h1v1h1V1h1V0h1v1h1v1h1V1h1V0h1v1h1v6H0z"/><path fill="var(--metal)" d="M1 2h1v1h1v1h1V3h1V2h1v1h1v1h1V3h1V2h1v4H1z"/><path fill="white" d="M5 4h1v1H5z"/></svg>' : ''}<b>${rank}</b></span>`;
    }
    function avatar(k, group = false) {
      const src = group ? k.group_photo : k.photo;
      const letter = src ? '' : firstLetter((group ? k.group_title : k.name) || k.name);
      const cls = group ? 'roompic' : 'avatar';
      return src
        ? `<img class="${cls}" alt="" src="${h(src)}">`
        : `<span class="${cls} initial">${h(letter)}</span>`;
    }
    function star(k) {
      const on = stars.has(k.channel);
      return `<button class="star" data-star="${h(k.channel)}" aria-pressed="${on}" aria-label="${h(k.name)} 즐겨찾기" title="즐겨찾기 ${on ? '해제' : '추가'}">${icon('star', 20)}</button>`;
    }
    function identity(k) {
      return `${avatar(k)}<div class="identity"><button class="name" title="${h(k.name)} 상세 보기" data-detail="${h(k.channel)}">${h(k.name)}</button><div class="handle"><a href="${h(k.channel_url)}" target="_blank" rel="noopener">@${h(k.channel)}</a>${k.twitter_url ? `<a class="x" href="${h(k.twitter_url)}" target="_blank" rel="noopener" aria-label="X 계정 열기">${icon('cross', 13)}</a>` : ''}</div></div>`;
    }
    function delta(value, previous, percent = true) {
      if (value == null || previous == null || (percent && !previous)) return '';
      const diff = value - previous;
      if (!diff || (percent && (Math.abs(diff / previous) * 100).toFixed(1) === '0.0'))
        return '<small class="delta flat" aria-label="변동 없음">–</small>';
      return `<small class="delta ${diff > 0 ? 'up' : 'down'}" title="${period().versus}"><span>${diff > 0 ? '▲' : '▼'}</span> ${percent ? (Math.abs(diff / previous) * 100).toFixed(1) + '%' : n(Math.abs(diff))}</small>`;
    }
    function metric(label, value, change = '') {
      return `<div class="metric"><div>${label}</div><b title="${n(value)}">${value >= 1e8 ? K.compact(value) : n(value)}</b>${change}</div>`;
    }
    function metrics({ k, cur, prev }) {
      return `<div class="metrics">${metric('구독자', k.subscribers)}${metric('게시 수', cur?.posts, delta(cur?.posts, prev?.posts, false))}${metric('총 조회수', cur?.views, delta(cur?.views, prev?.views))}${metric('평균 조회수', cur?.avg_views, delta(cur?.avg_views, prev?.avg_views))}</div>`;
    }
    // 14일 추이는 기간이나 정렬을 바꿔도 같은 값이다. 한 번만 그려 재사용한다.
    const trends = new Map();
    function trend(k) {
      if (!trends.has(k)) trends.set(k, drawTrend(k));
      return trends.get(k);
    }
    function series(k) {
      return Array.from({ length: 14 }, (_, i) => K.total(k, K.addDays(day, i - 13), 1)?.posts ?? null);
    }
    function drawTrend(k) {
      const v = series(k),
        max = Math.max(...v, 1),
        min = Math.min(...v),
        range = max - min || 1;
      const pts = v
        .map((x, i) => [i * 6 + 2, 28 - (23 * (x - min)) / range])
        .filter((_, i) => v[i] != null);
      if (pts.length !== 14) return '';
      const points = pts.map(([x, y]) => x + ',' + y.toFixed(1)).join(' '),
        end = pts.at(-1)[1];
      return `<svg class="spark" role="img" aria-label="최근 14일 게시 수 ${v.join(', ')}" viewBox="0 0 84 34"><title>최근 14일 게시 수 · ${v.join(' → ')}</title><polygon points="2,33 ${points} 80,33" fill="url(#fade)"/><polyline fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" points="${points}"/><circle cx="80" cy="${end}" r="2.7" fill="currentColor"/></svg>`;
    }
    function people(g) {
      if (!g) return '—';
      return g.speakers > 0 && !g.people ? '1명 미만' : n(g.people);
    }
    function room({ k, g }) {
      if (!hasGroup(k)) return `<div class="room unknown">${icon('chat', 16)} 그룹방 미확인</div>`;
      const title = k.group_title || (k.group_private ? '비공개 그룹방' : '그룹방');
      const body = `${avatar(k, true)}${k.group_private ? icon('lock', 13) : ''}<span class="roomname">${h(title)}</span>`;
      const info = k.group_url
        ? `<a class="roomid" href="${h(k.group_url)}" target="_blank" rel="noopener">${body}</a>`
        : `<div class="roomid">${body}</div>`;
      return `<div class="room${k.group_joined === false ? ' out' : ''}" title="${h(title)}${k.group_joined === false ? ' · 수집 계정 미입장' : ''}">${info}
    ${g ? `<div class="roomstats"><span title="대화 수">${icon('chat', 15)}${n(g.messages)}</span><span title="${K.peopleLabel()}">${icon('people', 16)}${people(g)}</span>${!g.full ? `<em>${g.covered}일치</em>` : ''}</div>` : '<em>미수집</em>'}</div>`;
    }
    const promo = '<span class="promo">NOT FOR PROMO</span>';
    function flags({ k, cur }) {
      return k.error
        ? '<span class="flag">수집 실패</span>'
        : !cur
          ? '<span class="flag">기록 없음</span>'
          : !cur.full
            ? `<span class="flag">${cur.covered}일치</span>`
            : '';
    }
    function card(r) {
      const k = r.k;
      return `<article class="card${k.promo_unfit ? ' unfit' : ''}" data-row="${h(k.channel)}">${rankBadge(r.rank)}<div class="tags">${flags(r)}${k.promo_unfit ? promo : ''}</div><div class="cardhead">${identity(k)}${trend(k)}${star(k)}</div>${metrics(r)}${room(r)}</article>`;
    }
    // 모바일에서는 정렬 기준을 먼저 표시하고 채널 열을 고정한다.
    function tableView(list) {
      const columns = [
        ['subscribers', '구독자'],
        ['posts', '게시 수'],
        ['views', '총 조회수'],
        ['avg_views', '평균 조회수'],
        ['group', '그룹 대화']
      ];
      if (smallTable.matches)
        columns.sort(([a], [b]) => Number(b === $('sort').value) - Number(a === $('sort').value));
      const widths = { posts: 69, subscribers: 78, views: 90, avg_views: 91, group: 93 };
      const colgroup = mobile.matches
        ? `<colgroup><col style="width:44px"><col style="width:${compact.matches ? 132 : 151}px">${columns.map(([key]) => '<col style="width:' + widths[key] + 'px">').join('')}<col style="width:89px"><col style="width:51px"></colgroup>`
        : '';
      const headers = columns
        .map(
          ([key, label]) =>
            `<th ${key === $('sort').value ? 'aria-sort="descending"' : ''}><button data-sort="${key}">${label}${key === $('sort').value ? icon('arrow', 15) : ''}</button></th>`
        )
        .join('');
      return `<div class="tablewrap" tabindex="0"><table class="ranking" aria-label="채널별 실적 순위">${colgroup}<thead><tr><th>순위</th><th>채널</th>${mobile.matches ? '' : '<th>게시 추이 <small>14일</small></th>'}${headers}<th>${K.peopleLabel()}</th><th aria-label="즐겨찾기">${icon('star')}</th></tr></thead><tbody>${list
        .map((r) => {
          const { k, cur: c, prev: p, g } = r;
          const cells = {
            subscribers: n(k.subscribers),
            posts: n(c?.posts) + delta(c?.posts, p?.posts, false),
            views: n(c?.views) + delta(c?.views, p?.views),
            avg_views: n(c?.avg_views) + delta(c?.avg_views, p?.avg_views),
            group: `<span class="groupvalue ${k.group_joined === false ? 'out' : ''}" title="${h(k.group_title)}${k.group_joined === false ? ' · 수집 계정 미입장' : ''}">${k.group_private ? icon('lock', 12) : ''}${n(g?.messages)}</span>${g && !g.full ? `<small class="coverage">${g.covered}일치</small>` : ''}`
          };
          return `<tr class="${k.promo_unfit ? 'unfit' : ''}" data-row="${h(k.channel)}"><td>${rankBadge(r.rank)}</td><td><div class="tableid">${identity(k)}${flags(r)}${k.promo_unfit ? promo : ''}</div></td>${mobile.matches ? '' : '<td>' + trend(k) + '</td>'}
      ${columns.map(([key]) => '<td>' + cells[key] + '</td>').join('')}<td>${people(g)}</td><td>${star(k)}</td></tr>`;
        })
        .join('')}</tbody></table></div>`;
    }
    // 미수집 항목은 마지막, 일부 수집 항목은 전체 기간을 확보한 채널 뒤에 표시한다.
    function sorted() {
      const key = $('sort').value;
      return data.kols
        .filter((k) => !hide || !k.promo_unfit)
        .map((k) => {
          const { cur, prev } = K.pick(k, day),
            g = K.groupTotal(k, day, period().days);
          const score =
            key === 'subscribers' ? k.subscribers : key === 'group' ? g?.messages : cur?.[key];
          // 점수가 없는 채널은 수집 일수와 무관하게 이름순으로 배치한다.
          const part = score != null && key !== 'subscribers' && !(key === 'group' ? g : cur).full;
          return { k, cur, prev, g, score, part };
        })
        .sort(
          (a, b) =>
            (a.score == null) - (b.score == null) ||
            a.part - b.part ||
            (b.score ?? 0) - (a.score ?? 0) ||
            a.k.name.localeCompare(b.k.name, 'ko')
        )
        .map((r, i) => ({ ...r, rank: i + 1 }));
    }
    function render() {
      const tableScroll = $('list').querySelector('.tablewrap')?.scrollLeft || 0;
      press('saved', onlySaved);
      press('hide', hide);
      press('table', table);
      press('cards', !table);
      $('savednum').textContent = stars.size;
      const q = $('search')
        .value.toLowerCase()
        .trim()
        .replace(/^(?:https?:\/\/)?(?:www\.)?(?:t\.me|telegram\.me)\/(?:s\/)?/, '')
        .replace(/^@/, '')
        .split(/[/?#]/)[0];
      rows = sorted();
      shown = rows.filter(
        ({ k }) =>
          (!onlySaved || stars.has(k.channel)) &&
          (!q || [k.name, k.channel, k.group_title].some((v) => v && v.toLowerCase().includes(q)))
      );
      const last = Math.ceil(shown.length / pageSize);
      page = Math.max(1, Math.min(page, last));
      const pageRows = shown.slice((page - 1) * pageSize, page * pageSize);
      $('when').textContent = K.rangeText(day, period().days) + ' 기준';
      $('when').classList.toggle('long', period().days > 1);
      $('summary').hidden = !onlySaved && !hide && !q;
      $('summary').innerHTML =
        `${onlySaved ? '즐겨찾기' : '검색 결과'} <b>${shown.length}</b>개 <button data-clear>초기화 ${icon('close', 13)}</button>`;
      $('list').className = table ? 'astable' : 'grid';
      $('list').innerHTML = shown.length
        ? table
          ? tableView(pageRows)
          : pageRows.map(card).join('')
        : `<div class="empty">${icon(onlySaved ? 'star' : 'search', 30)}<b>${onlySaved && !stars.size ? '별을 눌러 관심 채널을 저장하세요.' : '조건에 맞는 채널이 없습니다.'}</b><button data-clear>전체 채널 보기</button></div>`;
      if (table && tableScroll && shown.length)
        $('list').querySelector('.tablewrap').scrollLeft = tableScroll;
      $('pager').innerHTML =
        last > 1
          ? `<button data-page="${page - 1}" aria-label="이전 페이지" ${page === 1 ? 'disabled' : ''}>${icon('left')}</button>${Array.from(
              { length: last },
              (_, i) => i + 1
            )
              .map((v) =>
                Math.abs(page - v) < 2 || v === 1 || v === last
                  ? `<button data-page="${v}" ${page === v ? 'aria-current="page"' : ''}>${v}</button>`
                  : Math.abs(page - v) === 2
                    ? '<span>…</span>'
                    : ''
              )
              .join(
                ''
              )}<button data-page="${page + 1}" aria-label="다음 페이지" ${page === last ? 'disabled' : ''}>${icon('right')}</button>`
          : '';
    }
    K.ui = { star, room, people };
    const modal = $('modal');
    const closeBtn = `<button data-close aria-label="닫기">${icon('close', 22)}</button>`;
    function open(content, cls) {
      modal.className = cls;
      $('contents').innerHTML = content;
      modal.showModal();
      modal.scrollTop = 0;
    }
    function panel(title, body) {
      open(
        `<div class="modhead"><h2 id="panel-title">${title}</h2>${closeBtn}</div><div class="modbody">${body}</div>`,
        'panel'
      );
    }
    $('guide').onclick = () =>
      panel(
        '표시 안내',
        [
          [
            '<i class="swatch out"></i>',
            '주황색 배경',
            '수집 계정이 입장하지 못한 방입니다. 공개방은 대화 수가 표시될 수 있습니다.'
          ],
          [icon('lock', 20), '비공개 그룹방', '공개 주소가 없는 방입니다. 입장 여부와 별개입니다.'],
          [icon('warn', 20), 'NOT FOR PROMO', '프로젝트 홍보에 적합하지 않다고 표시한 채널입니다.'],
          [
            icon('activity', 20),
            '파란 선 그래프',
            '최근 14일의 게시 수 추이입니다. 채널별 최솟값과 최댓값에 맞춰 그립니다.'
          ],
          [
            icon('chat', 20),
            '대화 수와 참여 인원',
            '말풍선은 대화 수, 사람 아이콘은 참여 인원입니다. 여러 날을 선택하면 하루 평균 인원을 표시합니다.'
          ],
          [
            icon('sort', 20),
            '증감과 수집 기간',
            '같은 길이의 직전 기간과 비교합니다. 일부만 수집한 경우 실제 일수를 표시합니다.'
          ]
        ]
          .map(
            ([symbol, name, desc]) =>
              `<div class="explain"><div>${symbol}</div><div><b>${name}</b><p>${desc}</p></div></div>`
          )
          .join('')
      );
    $('health').onclick = () =>
      panel(
        '수집 현황',
        `<div class="subtext">${K.stamp(data.generated_at)} KST 업데이트 · ${K.longDate(day)}까지 집계</div>
    ${[
      ['채널', good, data.kols.length, '수집 실패'],
      ['그룹방', tracked, groups.length, '미수집']
    ]
      .map(
        ([name, count, all, reason]) =>
          `<section class="report"><h3>${name} <span>${count} / ${all}</span></h3><div class="meter"><i style="width:${(count / all) * 100}%"></i></div><p>수집 ${count}곳 · ${reason} ${all - count}곳</p></section>`
      )
      .join('')}
    <div class="notice">그룹방 입장 여부와 대화 수집 여부는 다릅니다. 공개 주소가 있으면 미입장 상태에서도 집계될 수 있습니다.</div>
    ${data.kols
      .filter((k) => k.error)
      .map((k) => `<p class="warning">${h(k.name)} · ${h(k.error)}</p>`)
      .join('')}`
      );
    function scrollToResults() {
      const intro = document.querySelector('.intro');
      window.scrollTo(0, intro.offsetTop + intro.offsetHeight);
    }
    function resetPage() {
      page = 1;
      render();
      if (table && $('list').firstElementChild) $('list').firstElementChild.scrollLeft = 0;
      if ($('dock').getBoundingClientRect().top <= 0) scrollToResults();
    }
    function storageNotice() {
      const parent = $('detail').open ? $('detail') : document.body;
      const notice = K.el('p', 'storage-note', '브라우저 저장이 차단되어 즐겨찾기는 이 탭에서만 유지됩니다.');
      notice.setAttribute('role', 'status');
      document.querySelector('.storage-note')?.remove();
      parent.appendChild(notice);
      setTimeout(() => notice.remove(), 5000);
    }
    document.addEventListener('click', (e) => {
      const node = e.target.closest('button, a, [data-row]');
      if (!node || node.tagName === 'A') return;
      const a = node.dataset;
      if (a.close !== undefined) modal.close();
      else if (a.star) {
        const wasSaved = stars.has(a.star);
        if (wasSaved) stars.delete(a.star);
        else stars.add(a.star);
        try {
          localStorage.setItem(storageKey, JSON.stringify([...stars]));
        } catch (error) {
          console.warn('즐겨찾기를 저장하지 못했습니다.', error.name);
          storageNotice();
        }
        $('savednum').textContent = stars.size;
        for (const button of document.querySelectorAll('[data-star]')) {
          if (button.dataset.star !== a.star) continue;
          button.setAttribute('aria-pressed', String(!wasSaved));
          button.title = wasSaved ? '즐겨찾기 추가' : '즐겨찾기 해제';
        }
        if (onlySaved) {
          render();
          if (!$('detail').open) $('saved').focus({ preventScroll: true });
        }
      } else if (a.detail || a.row) {
        const channel = a.detail || a.row;
        const row = rows.find((r) => r.k.channel === channel);
        if (row) K.openDetail(row.k, data, node.closest('[data-row]').querySelector('[data-detail]'));
      } else if (a.sort) {
        $('sort').value = a.sort;
        resetPage();
      } else if (a.page) {
        page = Number(a.page);
        render();
        $('pager').querySelector('[aria-current]')?.focus({ preventScroll: true });
        scrollToResults();
      } else if (a.clear !== undefined) {
        onlySaved = false;
        hide = false;
        $('search').value = '';
        resetPage();
      }
    });
    modal.addEventListener('click', (e) => {
      if (e.target === modal) modal.close();
    });
    $('hide').onclick = () => {
      hide = !hide;
      resetPage();
    };
    $('saved').onclick = () => {
      onlySaved = !onlySaved;
      resetPage();
    };
    function switchView(isTable) {
      if (table === isTable) return;
      table = isTable;
      render();
      if ($('dock').getBoundingClientRect().top <= 0) scrollToResults();
    }
    $('cards').onclick = () => switchView(false);
    $('table').onclick = () => switchView(true);
    $('sort').onchange = resetPage;
    $('search').oninput = resetPage;
    const pinned = () => {
      $('dock').classList.toggle('stuck', $('dock').getBoundingClientRect().top <= 0);
    };
    window.addEventListener('scroll', pinned, { passive: true });
    // 상세에서 기간을 바꾸더라도 목록의 이전 페이지와 위치를 유지한다.
    K.periodControl($('period'));
    const readPeriod = () => K.setPeriod(new URLSearchParams(location.search).get('period') || 'day');
    readPeriod();
    K.onPeriod(() => {
      if ($('detail').open) render();
      else resetPage();
    });
    document.body.insertAdjacentHTML(
      'beforeend',
      '<svg aria-hidden="true" width="0" height="0" style="position:absolute"><defs><linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#4966ff" stop-opacity=".22"/><stop offset="100%" stop-color="#4966ff" stop-opacity=".01"/></linearGradient></defs></svg>'
    );
    render();
    $('load-state').hidden = true;
    $('health').disabled = false;
    $('guide').disabled = false;
    document.querySelector('.toolbar').removeAttribute('inert');
    pinned();

    // 기존 #채널 주소와 기간을 포함한 공유 주소를 모두 지원한다.
    function fromHash() {
      if (!location.hash) return null;
      try {
        const name = decodeURIComponent(location.hash.slice(1)).toLowerCase();
        return data.kols.find((k) => k.channel.toLowerCase() === name);
      } catch {
        return null;
      }
    }
    K.onHistoryOpen = () => {
      const kol = fromHash();
      if (kol) {
        readPeriod();
        K.openDetail(kol, data, null, true);
      }
    };
    const first = fromHash();
    if (first) {
      history.replaceState(null, '', location.pathname + location.search);
      K.openDetail(first, data, null);
    }
  }
  K.load()
    .then(start)
    .catch((error) => {
      console.error('채널 실적을 표시할 수 없습니다.', error);
      const state = $('load-state');
      state.hidden = false;
      const retry = K.el('button', '', '다시 시도');
      retry.onclick = () => location.reload();
      state.replaceChildren('실적을 불러오지 못했습니다.', retry);
    });
})();
