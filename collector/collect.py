#!/usr/bin/env python3
"""KOL 텔레그램 채널 수집기.

data/kols.csv 에 등록된 공개 채널의 미리보기 페이지(t.me/s/<채널>)를 읽어
  - data/posts/<날짜>.csv   게시글별 기록 (조회수는 다시 읽을 때마다 최신값으로 갱신)
  - data/subscribers.csv    날짜별 구독자 수
  - data/coverage.csv       채널별로 빠짐없이 읽기 시작한 날짜와 마지막으로 수집에 성공한 시각
  - public/data/summary.json  사이트가 읽는 일별 집계
  - public/photos/<채널>.jpg   채널 프로필 이미지
를 만든다. 표준 라이브러리만 쓴다. 날짜는 모두 한국 시간(KST) 기준.

그룹방은 공개 페이지가 없어 여기서 수집하지 않는다. 주소가 확인된 그룹방은
kols.csv 의 group_url 에 적어 두면 사이트에 링크로 나온다.
"""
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KOLS_CSV = ROOT / 'data' / 'kols.csv'
POSTS_DIR = ROOT / 'data' / 'posts'
SUBS_CSV = ROOT / 'data' / 'subscribers.csv'
COVERAGE_CSV = ROOT / 'data' / 'coverage.csv'
SUMMARY_JSON = ROOT / 'public' / 'data' / 'summary.json'
PHOTO_DIR = ROOT / 'public' / 'photos'

KST = dt.timezone(dt.timedelta(hours=9))
LOOKBACK_DAYS = 4    # 조회수가 계속 오르므로 최근 며칠은 매번 다시 읽는다 (새 채널도 여기서 시작)
SUMMARY_DAYS = 14    # 사이트에 내보내는 일수
MAX_PAGES = 120      # 채널당 한 번에 읽는 최대 페이지 수 (페이지당 약 20개 글)
PAUSE = 1.2          # 한 채널 안에서 페이지 요청 사이 간격(초)
WORKERS = 4          # 동시에 읽는 채널 수
UA = 'Mozilla/5.0'

POST_FIELDS = ['channel', 'post_id', 'posted_at', 'views', 'forwarded', 'reactions', 'media']
SUBS_FIELDS = ['date', 'channel', 'subscribers', 'snapshot_at']
CHANNEL_RE = re.compile(r'^[A-Za-z0-9_]{4,64}$')
TWITTER_RE = re.compile(r'^[A-Za-z0-9_]{1,15}$')
GROUP_URL_RE = re.compile(r'^https://t\.me/[A-Za-z0-9_+/\-]{2,80}$')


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


def crawl(channel, cutoff, known_max_id):
    """최신 글부터 거슬러 올라가며 읽는다.

    cutoff 보다 오래된 글이 나오고, 이미 저장된 기록(known_max_id)과 이어질 때까지 읽어
    수집이 며칠 멈췄다 다시 돌아도 중간 날짜가 비지 않게 한다.
    반환: (글 목록, 채널 정보, 기간을 빠짐없이 읽었는지)
    """
    posts, info, before, complete = {}, None, None, False
    for page_no in range(MAX_PAGES):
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
        posts, info, complete = crawl(channel, job['cutoff'], job['known_max'])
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
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def save_photo(channel, url):
    """프로필 이미지를 내려받는다. 내용이 바뀌었을 때만 파일을 다시 쓴다."""
    target = PHOTO_DIR / f'{channel}.jpg'
    try:
        data = fetch(url, binary=True)
    except RuntimeError:
        return target.exists()
    if not data.startswith(b'\xff\xd8'):  # JPEG 가 아니면 쓰지 않는다
        return target.exists()
    if not target.exists() or target.read_bytes() != data:
        PHOTO_DIR.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return True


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


def main():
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

    # 최근 기록만 읽는다: 화면에 내보내는 기간 + 여유 이틀
    store = PostStore()
    window = [(today - dt.timedelta(days=i)).isoformat() for i in range(SUMMARY_DAYS + 1, -1, -1)]
    known_max = {}
    for date in window:
        for (channel, post_id) in store.day(date):
            if post_id > known_max.get(channel, 0):
                known_max[channel] = post_id
    subs = {(r['date'], r['channel']): r for r in read_csv(SUBS_CSV)}
    coverage_rows = read_csv(COVERAGE_CSV)
    coverage = {r['channel']: r['complete_from'] for r in coverage_rows}
    collected_at = {r['channel']: r['collected_at'] for r in coverage_rows if r.get('collected_at')}
    cutoff = midnight - dt.timedelta(days=LOOKBACK_DAYS)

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
        jobs.append((entry, {'channel': channel, 'cutoff': cutoff,
                             'known_max': known_max.get(channel),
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
            # 이미 쌓인 기록과 이어진 경우에는 기존 시작일을 그대로 둔다.
            oldest = min(p['ts'] for p in result['posts']).date()
            next_day = (oldest + dt.timedelta(days=1)).isoformat()
            job = next(j for e, j in jobs if e is entry)
            if job['known_max'] is None or not result['complete']:
                coverage[channel] = next_day
            elif channel not in coverage:
                first = store.first_date(channel)
                coverage[channel] = ((dt.date.fromisoformat(first) + dt.timedelta(days=1)).isoformat()
                                     if first else next_day)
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

    dates = window[-SUMMARY_DAYS:]
    summary_kols = []
    for entry in entries:
        channel, kol = entry['channel'], entry['kol']
        days_out, hours, hour_days = [], [0] * 24, 0
        per_day = by_channel.get(channel, {})
        first_full = coverage.get(channel)
        # 마지막으로 수집에 성공한 날까지만 내보낸다. 그날은 하루가 끝나기 전에 읽은 것이라 '집계 중'
        last_ok = collected_at.get(channel, '')[:10]
        if first_full and last_ok:
            for date in dates:
                if date < first_full or date > last_ok:
                    continue
                day = aggregate(per_day.get(date, []))
                if date != last_ok:
                    hour_days += 1
                    for row in per_day.get(date, []):
                        hours[int(row['posted_at'][11:13])] += 1
                days_out.append({
                    'date': date,
                    'posts': day['posts'],
                    'forwarded': day['forwarded'],
                    'views': day['views'],
                    'avg_views': round(day['views'] / day['viewed']) if day['viewed'] else None,
                    'reactions': day['reactions'],
                    'partial': date == last_ok,
                })
        twitter = (kol.get('twitter') or '').strip().lstrip('@')
        if not TWITTER_RE.match(twitter):
            twitter = ''
        group_url = (kol.get('group_url') or '').strip()
        if not GROUP_URL_RE.match(group_url):
            group_url = ''
        group_status = (kol.get('group_status') or '').strip() or ('확인' if group_url else '미확인')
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
            'subscribers': latest_subs.get(channel),
            'error': entry['error'],
            'days': days_out,
            'hours': hours,
            'hour_days': hour_days,
        })

    summary = {
        'generated_at': now.isoformat(timespec='seconds'),
        'confirmed_date': (today - dt.timedelta(days=1)).isoformat(),
        'kols': summary_kols,
    }
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.write_text(
        json.dumps(summary, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    print(f'집계 저장: 채널 {ok_count}/{len(entries)}개 성공, '
          f'확정일 {summary["confirmed_date"]}')


if __name__ == '__main__':
    main()
