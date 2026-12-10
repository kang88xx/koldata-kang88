#!/usr/bin/env python3
"""KOL 텔레그램 채널 수집기.

data/kols.csv 에 등록된 공개 채널의 미리보기 페이지(t.me/s/<채널>)를 읽어
  - data/posts/<날짜>.csv   게시글별 기록 (조회수는 다시 읽을 때마다 최신값으로 갱신)
  - data/subscribers.csv    날짜별 구독자 수
  - data/coverage.csv       채널별로 빠짐없이 읽기 시작한 날짜와 마지막으로 수집에 성공한 시각
  - data/daily.csv          채널별·날짜별 집계 (주·월·3개월 실적 계산에 쓴다)
  - data/groups_daily.csv   그룹방별·날짜별 대화 수 (collect_groups.py 가 만든 것을 읽기만 한다)
  - public/data/summary.json  사이트가 읽는 일별 집계
  - public/photos/<채널>.jpg   채널 프로필 이미지
  - public/photos/groups/<채널>.jpg  그룹방 프로필 이미지 (공개 주소가 있는 방만 여기서 받는다)
를 만든다. 표준 라이브러리만 쓴다. 날짜는 모두 한국 시간(KST) 기준.

과거 기록을 한꺼번에 채우려면: python3 collector/collect.py --backfill 92  (92일 전까지 읽음)

그룹방은 공개 페이지가 없어 여기서 수집하지 않는다. 주소가 확인된 그룹방은
kols.csv 의 group_url 에 적어 두면 사이트에 링크로 나온다. 그룹방 이름과 수집 계정이
들어가 있는지는 join_groups.py 가 만든 data/group_rooms.csv 에서 읽는다.
"""
import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KOLS_CSV = ROOT / 'data' / 'kols.csv'
POSTS_DIR = ROOT / 'data' / 'posts'
SUBS_CSV = ROOT / 'data' / 'subscribers.csv'
COVERAGE_CSV = ROOT / 'data' / 'coverage.csv'
DAILY_CSV = ROOT / 'data' / 'daily.csv'
GROUPS_DAILY_CSV = ROOT / 'data' / 'groups_daily.csv'  # collect_groups.py 가 만든다
GROUPS_CSV = ROOT / 'data' / 'groups.csv'
GROUP_ROOMS_CSV = ROOT / 'data' / 'group_rooms.csv'  # join_groups.py 가 만든다 (그룹방 이름, 수집 계정이 들어가 있는지)
SUMMARY_JSON = ROOT / 'public' / 'data' / 'summary.json'
PHOTO_DIR = ROOT / 'public' / 'photos'
GROUP_PHOTO_DIR = PHOTO_DIR / 'groups'  # 그룹방 프로필 이미지 (<채널>.jpg)

KST = dt.timezone(dt.timedelta(hours=9))
LOOKBACK_DAYS = 4    # 조회수가 계속 오르므로 최근 며칠은 매번 다시 읽는다 (새 채널도 여기서 시작)
SUMMARY_DAYS = 14    # 매번 다시 집계하는 최근 일수
HISTORY_DAYS = 186   # 사이트에 내보내는 일수 (3개월 실적과 그 직전 3개월 비교까지)
HOURS_DAYS = 14      # 시간대별 게시 수에 쓰는 최근 일수
MAX_PAGES = 120      # 채널당 한 번에 읽는 최대 페이지 수 (페이지당 약 20개 글)
BACKFILL_MAX_PAGES = 1000  # 과거 기록을 채울 때의 최대 페이지 수
PAUSE = 1.2          # 한 채널 안에서 페이지 요청 사이 간격(초)
WORKERS = 4          # 동시에 읽는 채널 수
UA = 'Mozilla/5.0'

POST_FIELDS = ['channel', 'post_id', 'posted_at', 'views', 'forwarded', 'reactions', 'media']
SUBS_FIELDS = ['date', 'channel', 'subscribers', 'snapshot_at']
DAILY_FIELDS = ['channel', 'date', 'posts', 'forwarded', 'views', 'viewed', 'reactions']
CHANNEL_RE = re.compile(r'^[A-Za-z0-9_]{4,64}$')
TWITTER_RE = re.compile(r'^[A-Za-z0-9_]{1,15}$')
GROUP_URL_RE = re.compile(r'^https://t\.me/[A-Za-z0-9_+/\-]{2,80}$')
GROUP_NAME_RE = re.compile(r'^https://t\.me/([A-Za-z][A-Za-z0-9_]{3,31})/?$')  # 공개 주소가 있는 그룹방


def fetch(url, binary=False):
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=25) as res:
                data = res.read()
            return data if binary else data.decode('utf-8', 'replace')
        except urllib.error.HTTPError as exc:
            last = exc
            # 요청이 많다는 응답이면 넉넉히 쉬었다가 다시 시도
            time.sleep(30 * (attempt + 1) if exc.code == 429 else 2 * (attempt + 1))
        except Exception as exc:  # 네트워크 오류는 잠시 뒤 다시 시도
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f'{url} 요청 실패: {last}')


def num(text):
    """'4.39K' → 4390, '1.2M' → 1200000, '812' → 812"""
    text = text.strip().replace(',', '').replace(' ', '')
    mult = {'K': 1_000, 'M': 1_000_000}
    if text and text[-1].upper() in mult:
        return int(round(float(text[:-1]) * mult[text[-1].upper()]))
    return int(text)


def parse_posts(page):
    posts = []
    for block in re.split(r'<div class="tgme_widget_message_wrap', page)[1:]:
        post = re.search(r'data-post="[^"/]+/(\d+)"', block)
        when = re.search(r'<time datetime="([^"]+)" class="time"', block)
        if not (post and when):
            continue
        views = re.search(r'tgme_widget_message_views">([^<]+)<', block)
        reactions = 0
        for value in re.findall(
                r'class="tgme_reaction[^"]*">.*?</i>\s*([\d.]+[KM]?)\s*<', block, re.S):
            try:
                reactions += num(value)
            except ValueError:
                pass
        try:
            view_count = num(views.group(1)) if views else None
        except ValueError:
            view_count = None
        posts.append({
            'id': int(post.group(1)),
            'ts': dt.datetime.fromisoformat(when.group(1)).astimezone(KST),
            'views': view_count,
            'forwarded': 'tgme_widget_message_forwarded_from' in block,
            'reactions': reactions,
            'media': ('tgme_widget_message_photo_wrap' in block
                      or 'tgme_widget_message_video' in block),
        })
    return posts


def parse_channel(page):
    info = {'title': None, 'subscribers': None, 'photo_url': None}
    title = re.search(r'tgme_channel_info_header_title[^>]*>(.*?)</div>', page, re.S)
    if title:
        info['title'] = html.unescape(re.sub(r'<[^>]+>', ' ', title.group(1))).strip()
    for value, kind in re.findall(
            r'<span class="counter_value">(.*?)</span>\s*<span class="counter_type">(.*?)</span>',
            page):
        if kind.strip().lower().startswith('subscriber'):
            try:
                info['subscribers'] = num(value)
            except ValueError:
                pass
    photo = re.search(r'tgme_page_photo_image[^>]*>\s*<img[^>]*src="(https://[^"]+)"', page)
    if photo:
        info['photo_url'] = html.unescape(photo.group(1))
    return info


def crawl(channel, cutoff, known_max_id, max_pages=MAX_PAGES):
    """최신 글부터 거슬러 올라가며 읽는다.

    cutoff 보다 오래된 글이 나오고, 이미 저장된 기록(known_max_id)과 이어질 때까지 읽어
    수집이 며칠 멈췄다 다시 돌아도 중간 날짜가 비지 않게 한다.
    반환: (글 목록, 채널 정보, 기간을 빠짐없이 읽었는지)
    """
    posts, info, before, complete = {}, None, None, False
    for page_no in range(max_pages):
        url = f'https://t.me/s/{channel}' + (f'?before={before}' if before else '')
        page = fetch(url)
        if page_no == 0:
            info = parse_channel(page)
        found = parse_posts(page)
        if not found:
            complete = page_no > 0  # 채널의 첫 글까지 다 읽음
            break
        for post in found:
            posts[post['id']] = post
        lowest = min(p['id'] for p in found)
        if before is not None and lowest >= before:
            break  # 더 내려가지 않음
        before = lowest
        oldest = min(p['ts'] for p in found)
        if oldest < cutoff and (known_max_id is None or lowest <= known_max_id):
            complete = True
            break
        time.sleep(PAUSE)
    return list(posts.values()), info or {}, complete


def collect_one(job):
    """채널 하나를 읽는다. 다른 채널과 동시에 돌아가므로 파일은 프로필 이미지만 쓴다."""
    channel = job['channel']
    out = {'error': None, 'posts': [], 'info': {}, 'has_photo': job['has_photo'],
           'complete': False}
    try:
        posts, info, complete = crawl(channel, job['cutoff'], job['known_max'], job['max_pages'])
    except RuntimeError as exc:
        out['error'] = '채널 페이지를 읽지 못함'
        out['detail'] = str(exc)
        return out
    if not posts:
        out['error'] = '공개 미리보기에 글이 없음 (비공개이거나 미리보기가 꺼진 채널)'
        return out
    if not complete:
        out['error'] = '읽을 글이 너무 많아 일부 기간이 빠졌을 수 있음'
    out['posts'], out['info'], out['complete'] = posts, info, complete
    if info.get('photo_url'):
        out['has_photo'] = save_photo(channel, info['photo_url'])
    return out


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    # 임시 파일에 다 쓴 뒤 바꿔치기해, 쓰는 도중 멈춰도 기존 파일이 잘리지 않게 한다
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def save_photo(channel, url, folder=PHOTO_DIR):
    """프로필 이미지를 내려받는다. 내용이 바뀌었을 때만 파일을 다시 쓴다."""
    target = folder / f'{channel}.jpg'
    try:
        data = fetch(url, binary=True)
    except RuntimeError:
        return target.exists()
    if not data.startswith(b'\xff\xd8'):  # JPEG 가 아니면 쓰지 않는다
        return target.exists()
    if not target.exists() or target.read_bytes() != data:
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return True


def group_photo_job(kol, today):
    """공개 주소가 있는 그룹방 가운데 이번에 프로필 이미지를 받을 곳이면 (채널, 그룹방 이름)을 돌려준다.
    아직 이미지가 없는 방은 바로, 있는 방은 일주일에 하루(방마다 정해진 요일)만 다시 받아 바뀐 이미지를 따라간다.
    주소가 없는 비공개 방의 이미지는 텔레그램 계정으로만 볼 수 있어 join_groups.py 가 받는다."""
    channel = kol['channel']
    match = GROUP_NAME_RE.match((kol.get('group_url') or '').strip())
    if not match or not CHANNEL_RE.match(channel):
        return None
    if ((GROUP_PHOTO_DIR / f'{channel}.jpg').exists()
            and zlib.crc32(channel.encode()) % 7 != today.weekday()):
        return None
    return channel, match.group(1)


def fetch_group_photo(job):
    """그룹방 공개 페이지(t.me/<이름>)에서 프로필 이미지를 받는다. 못 받으면 있던 파일을 그대로 둔다."""
    channel, name = job
    try:
        page = fetch(f'https://t.me/{name}')
    except RuntimeError:
        return
    photo = re.search(r'tgme_page_photo_image[^>]*\bsrc="(https://[^"]+)"', page)
    if photo:
        save_photo(channel, html.unescape(photo.group(1)), GROUP_PHOTO_DIR)


class PostStore:
    """날짜별 파일(data/posts/<날짜>.csv)로 나눠 둔 게시글 기록."""

    def __init__(self):
        self.days = {}      # 날짜 → {(채널, 글 번호): 행}
        self.dirty = set()

    def day(self, date):
        if date not in self.days:
            rows = read_csv(POSTS_DIR / f'{date}.csv')
            self.days[date] = {(r['channel'], int(r['post_id'])): r for r in rows}
        return self.days[date]

    def put(self, channel, post):
        date = post['ts'].date().isoformat()
        old = self.day(date).get((channel, post['id']))
        if post['views'] is None and old and old['views'] not in ('', None):
            post = dict(post, views=int(old['views']))
        self.day(date)[(channel, post['id'])] = {
            'channel': channel,
            'post_id': post['id'],
            'posted_at': post['ts'].isoformat(timespec='seconds'),
            'views': '' if post['views'] is None else post['views'],
            'forwarded': int(post['forwarded']),
            'reactions': post['reactions'],
            'media': int(post['media']),
        }
        self.dirty.add(date)

    def first_date(self, channel):
        """저장된 모든 날짜 파일에서 이 채널이 처음 나오는 날짜 (기록이 없으면 None)"""
        for path in sorted(POSTS_DIR.glob('*.csv')):
            if any(ch == channel for (ch, _) in self.day(path.stem)):
                return path.stem
        return None

    def last_id(self, channel, before):
        """before 보다 앞선 날짜 파일에서 이 채널의 가장 최근 글 번호 (기록이 없으면 None)"""
        for path in sorted(POSTS_DIR.glob('*.csv'), reverse=True):
            if path.stem >= before:
                continue
            ids = [post_id for (ch, post_id) in self.day(path.stem) if ch == channel]
            if ids:
                return max(ids)
        return None

    def save(self):
        for date in sorted(self.dirty):
            rows = sorted(self.days[date].values(),
                          key=lambda r: (r['channel'], int(r['post_id'])))
            write_csv(POSTS_DIR / f'{date}.csv', POST_FIELDS, rows)


def aggregate(rows):
    day = {'posts': 0, 'forwarded': 0, 'views': 0, 'viewed': 0, 'reactions': 0}
    for row in rows:
        day['posts'] += 1
        day['forwarded'] += int(row['forwarded'] or 0)
        day['reactions'] += int(row['reactions'] or 0)
        if row['views'] not in ('', None):
            day['views'] += int(row['views'])
            day['viewed'] += 1
    return day


def rebuild_daily(store, daily, starts, before):
    """starts 의 채널마다 그 시작일부터 before 직전까지의 날짜별 집계를 저장된 글에서 다시 만든다."""
    if not starts:
        return
    for key in [k for k in daily if k[0] in starts and starts[k[0]] <= k[1] < before]:
        del daily[key]
    first = min(starts.values())
    for path in sorted(POSTS_DIR.glob('*.csv')):
        date = path.stem
        if not first <= date < before:
            continue
        per_channel = {}
        for (channel, _), row in store.day(date).items():
            if channel in starts and date >= starts[channel]:
                per_channel.setdefault(channel, []).append(row)
        for channel, rows in per_channel.items():
            daily[(channel, date)] = dict(aggregate(rows), channel=channel, date=date)


def main():
    parser = argparse.ArgumentParser(description='KOL 텔레그램 채널 수집기')
    parser.add_argument('--backfill', type=int, default=0, metavar='일수',
                        help='이 일수만큼 거슬러 올라가 과거 기록을 채운다 (한 번만 돌리는 용도)')
    args = parser.parse_args()
    lookback = max(args.backfill, LOOKBACK_DAYS)
    max_pages = BACKFILL_MAX_PAGES if args.backfill else MAX_PAGES

    now = dt.datetime.now(KST)
    today = now.date()
    midnight = dt.datetime.combine(today, dt.time(), KST)

    kols, seen = [], set()
    for row in read_csv(KOLS_CSV):
        channel = (row.get('channel') or '').strip().lstrip('@')
        if not channel or channel.lower() in seen:
            continue
        seen.add(channel.lower())
        row['channel'] = channel
        kols.append(row)
    if not kols:
        sys.exit(f'{KOLS_CSV} 에 등록된 채널이 없습니다.')

    # 최근 기록만 읽는다: 다시 집계하는 기간 + 여유 이틀 (과거를 채울 때는 그 기간 전체)
    store = PostStore()
    window_days = max(SUMMARY_DAYS, lookback) + 1
    window = [(today - dt.timedelta(days=i)).isoformat() for i in range(window_days, -1, -1)]
    known_max = {}
    for date in window:
        for (channel, post_id) in store.day(date):
            if post_id > known_max.get(channel, 0):
                known_max[channel] = post_id
    subs = {(r['date'], r['channel']): r for r in read_csv(SUBS_CSV)}
    coverage_rows = read_csv(COVERAGE_CSV)
    coverage = {r['channel']: r['complete_from'] for r in coverage_rows}
    old_coverage = dict(coverage)
    collected_at = {r['channel']: r['collected_at'] for r in coverage_rows if r.get('collected_at')}
    cutoff = midnight - dt.timedelta(days=lookback)
    recent_cutoff = midnight - dt.timedelta(days=LOOKBACK_DAYS)

    entries, jobs = [], []
    for kol in kols:
        channel = kol['channel']
        entry = {'kol': kol, 'channel': channel, 'name': (kol.get('kol') or channel).strip(),
                 'error': None, 'title': None,
                 'has_photo': (PHOTO_DIR / f'{channel}.jpg').exists()}
        entries.append(entry)
        if not CHANNEL_RE.match(channel):
            entry['error'] = '채널 주소 형식이 올바르지 않음'
            continue
        # 과거를 채울 때, 이미 그 날짜까지 읽어 둔 채널은 평소처럼 최근만 읽는다 (중간에 끊겨 다시 돌릴 때를 위해)
        filled = coverage.get(channel, '9999') <= cutoff.date().isoformat()
        # 최근에 글이 없던 채널은 더 오래된 기록에서 마지막 글 번호를 찾는다.
        # 못 찾은 채 읽으면 처음 읽는 채널로 여겨 온전한 시작일이 뒤로 밀린다.
        last_known = known_max.get(channel)
        if last_known is None and channel in coverage:
            last_known = store.last_id(channel, window[0])
        jobs.append((entry, {'channel': channel,
                             'cutoff': recent_cutoff if filled else cutoff,
                             'known_max': last_known,
                             'max_pages': MAX_PAGES if filled else max_pages,
                             'has_photo': entry['has_photo']}))

    ok_count = 0
    with cf.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = pool.map(collect_one, [job for _, job in jobs])
        for (entry, _), result in zip(jobs, results):
            channel = entry['channel']
            entry['error'] = result['error']
            entry['has_photo'] = result['has_photo']
            if not result['posts']:
                print(f'[실패] {entry["name"]} (@{channel}): {result["error"]} '
                      f'{result.get("detail", "")}', flush=True)
                continue
            # 가장 오래된 글의 날짜는 중간부터 읽은 날일 수 있으므로 그다음 날부터를 온전한 날로 본다.
            # 이미 쌓인 기록과 이어진 경우에는 기존 시작일과 비교해 더 이른 쪽을 쓴다.
            oldest = min(p['ts'] for p in result['posts']).date()
            next_day = (oldest + dt.timedelta(days=1)).isoformat()
            job = next(j for e, j in jobs if e is entry)
            if job['known_max'] is None or not result['complete']:
                coverage[channel] = next_day
            else:
                if channel not in coverage:
                    first = store.first_date(channel)
                    coverage[channel] = ((dt.date.fromisoformat(first) + dt.timedelta(days=1)).isoformat()
                                         if first else next_day)
                coverage[channel] = min(coverage[channel], next_day)
            collected_at[channel] = now.isoformat(timespec='seconds')
            for post in result['posts']:
                store.put(channel, post)
            info = result['info']
            entry['title'] = info.get('title')
            if info.get('subscribers') is not None:
                subs[(today.isoformat(), channel)] = {
                    'date': today.isoformat(), 'channel': channel,
                    'subscribers': info['subscribers'],
                    'snapshot_at': now.isoformat(timespec='seconds'),
                }
            ok_count += 1
            print(f'[완료] {entry["name"]} (@{channel}): 글 {len(result["posts"])}개 읽음, '
                  f'구독자 {info.get("subscribers")}', flush=True)
        # 그룹방 프로필 이미지 (공개 주소가 있는 방만)
        photo_jobs = [job for job in (group_photo_job(entry['kol'], today) for entry in entries) if job]
        list(pool.map(fetch_group_photo, photo_jobs))
        if photo_jobs:
            print(f'그룹방 이미지 {len(photo_jobs)}곳 확인', flush=True)

    if ok_count == 0:
        sys.exit('모든 채널 수집에 실패했습니다. 기존 데이터는 그대로 둡니다.')

    store.save()
    write_csv(COVERAGE_CSV, ['channel', 'complete_from', 'collected_at'],
              [{'channel': ch, 'complete_from': coverage[ch],
                'collected_at': collected_at.get(ch, '')} for ch in sorted(coverage)])
    sub_rows = sorted(subs.values(), key=lambda r: (r['date'], r['channel']))
    write_csv(SUBS_CSV, SUBS_FIELDS, sub_rows)
    latest_subs = {}
    for row in sub_rows:
        latest_subs[row['channel']] = int(row['subscribers'])

    # 채널별·날짜별 묶기 (읽어 둔 기간 안에서)
    by_channel = {}
    for date in window:
        for (channel, _), row in store.day(date).items():
            by_channel.setdefault(channel, {}).setdefault(date, []).append(row)

    # 날짜별 집계표를 고친다: 이번에 읽어 둔 기간만 다시 계산하고 그 전 날짜는 그대로 둔다
    daily = {(r['channel'], r['date']): r for r in read_csv(DAILY_CSV)}
    for channel, per_day in by_channel.items():
        first_full = coverage.get(channel)
        if not first_full:
            continue
        for date in window:
            if date < first_full:
                continue
            rows = per_day.get(date)
            if rows:
                daily[(channel, date)] = dict(aggregate(rows), channel=channel, date=date)
            else:
                daily.pop((channel, date), None)
    # 이번에 온전한 시작일이 앞당겨진 채널은, 읽어 둔 기간보다 앞선 날짜도 저장된 글에서 집계한다
    early = {ch: day for ch, day in coverage.items()
             if day < window[0] and day < old_coverage.get(ch, '9999')}
    rebuild_daily(store, daily, early, window[0])
    write_csv(DAILY_CSV, DAILY_FIELDS,
              sorted(daily.values(), key=lambda r: (r['channel'], r['date'])))
    daily_by_channel = {}
    for (channel, date), row in daily.items():
        daily_by_channel.setdefault(channel, {})[date] = row

    history_start = today - dt.timedelta(days=HISTORY_DAYS)
    group_state = {r['channel']: r for r in read_csv(GROUPS_CSV)}
    group_rooms = {r['channel']: r for r in read_csv(GROUP_ROOMS_CSV)}
    group_daily = {}
    for row in read_csv(GROUPS_DAILY_CSV):
        group_daily.setdefault(row['channel'], {})[row['date']] = row
    metrics = ['posts', 'forwarded', 'views', 'viewed', 'reactions']
    summary_kols = []
    for entry in entries:
        channel, kol = entry['channel'], entry['kol']
        per_day = by_channel.get(channel, {})
        table = daily_by_channel.get(channel, {})
        first_full = coverage.get(channel)
        # 마지막으로 수집에 성공한 날의 전날까지가 하루가 다 찬 날이고, 성공한 그날은 '집계 중'
        last_ok = collected_at.get(channel, '')[:10]
        series, partial, hours, hour_days = None, None, [0] * 24, 0
        if first_full and last_ok and first_full <= last_ok:
            last_day = dt.date.fromisoformat(last_ok)
            start = max(dt.date.fromisoformat(first_full), history_start)
            end = last_day - dt.timedelta(days=1)
            if start <= end:
                series = {'start': start.isoformat()}
                for metric in metrics:
                    series[metric] = []
                day = start
                while day <= end:
                    row = table.get(day.isoformat())
                    for metric in metrics:
                        series[metric].append(int(row[metric]) if row else 0)
                    day += dt.timedelta(days=1)
                for back in range(1, HOURS_DAYS + 1):
                    date = (last_day - dt.timedelta(days=back)).isoformat()
                    if date < first_full:
                        break
                    hour_days += 1
                    for row in per_day.get(date, []):
                        hours[int(row['posted_at'][11:13])] += 1
            row = table.get(last_ok)
            partial = {'date': last_ok}
            for metric in metrics:
                partial[metric] = int(row[metric]) if row else 0
        twitter = (kol.get('twitter') or '').strip().lstrip('@')
        if not TWITTER_RE.match(twitter):
            twitter = ''
        group_url = (kol.get('group_url') or '').strip()
        if not GROUP_URL_RE.match(group_url):
            group_url = ''
        group_status = (kol.get('group_status') or '').strip() or ('확인' if group_url else '미확인')
        # 프로젝트 홍보에 맞지 않는 채널로 표시해 둔 곳 (kols.csv 의 promo 칸이 '부적합'): 사이트 칸에 빨간 표시가 붙는다
        promo_unfit = (kol.get('promo') or '').strip() == '부적합'
        # 그룹방 대화 수: 수집해 둔 날짜별 집계를 그대로 싣는다 (마지막으로 수집한 날은 '집계 중')
        group, group_partial = None, None
        state = group_state.get(channel) or {}
        # 주소가 없는 비공개 방도 수집 계정이 들어가 있으면 집계가 있다
        if ((group_url or group_status == '비공개')
                and state.get('complete_from') and state.get('collected_at')):
            g_rows = group_daily.get(channel, {})
            g_last = dt.date.fromisoformat(state['collected_at'][:10])
            g_start = max(dt.date.fromisoformat(state['complete_from']), history_start)
            g_end = g_last - dt.timedelta(days=1)
            if g_start <= g_end:
                group = {'start': g_start.isoformat(), 'messages': [], 'speakers': []}
                day = g_start
                while day <= g_end:
                    row = g_rows.get(day.isoformat())
                    group['messages'].append(int(row['messages']) if row else 0)
                    group['speakers'].append(int(row['speakers']) if row else 0)
                    day += dt.timedelta(days=1)
            row = g_rows.get(g_last.isoformat())
            group_partial = {'date': g_last.isoformat(),
                             'messages': int(row['messages']) if row else 0,
                             'speakers': int(row['speakers']) if row else 0}
        # 그룹방 한 줄에 쓰는 것: 이름, 프로필 이미지, 비공개(공개 주소가 없는 방)인지, 수집 계정이 들어가 있는지
        has_group = bool(group_url) or group_status == '비공개'
        room = group_rooms.get(channel) or {}
        group_title = ((room.get('group_title') or state.get('group_title') or '').strip() or None) if has_group else None
        # 입장 기록에 줄이 없는 방(살펴볼 때 열지 못한 방)도 들어가지 못한 방으로 본다. 기록 파일이 없으면 알 수 없음
        group_joined = ((room.get('joined') or '').strip() == '예') if has_group and group_rooms else None
        summary_kols.append({
            'name': entry['name'],
            'channel': channel,
            'channel_url': f'https://t.me/{channel}',
            'title': entry['title'],
            'photo': f'photos/{channel}.jpg' if entry['has_photo'] else None,
            'twitter': twitter or None,
            'twitter_url': f'https://x.com/{twitter}' if twitter else None,
            'group_status': group_status,
            'group_url': group_url or None,
            'group_title': group_title,
            'group_photo': (f'photos/groups/{channel}.jpg'
                            if has_group and (GROUP_PHOTO_DIR / f'{channel}.jpg').exists() else None),
            'group_private': has_group and not GROUP_NAME_RE.match(group_url),
            'group_joined': group_joined,
            'promo_unfit': promo_unfit,
            'group': group,
            'group_partial': group_partial,
            'subscribers': latest_subs.get(channel),
            'error': entry['error'],
            'series': series,
            'partial': partial,
            'hours': hours,
            'hour_days': hour_days,
        })

    summary = {
        'generated_at': now.isoformat(timespec='seconds'),
        'confirmed_date': (today - dt.timedelta(days=1)).isoformat(),
        'kols': summary_kols,
    }
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = SUMMARY_JSON.with_name(SUMMARY_JSON.name + '.tmp')
    tmp.write_text(
        json.dumps(summary, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    tmp.replace(SUMMARY_JSON)
    print(f'집계 저장: 채널 {ok_count}/{len(entries)}개 성공, '
          f'확정일 {summary["confirmed_date"]}')


if __name__ == '__main__':
    main()
