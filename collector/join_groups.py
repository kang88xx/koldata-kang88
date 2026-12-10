#!/usr/bin/env python3
"""주간 조회수 상위 채널의 그룹방에 수집 계정으로 들어가고, 텔레그램 폴더 하나로 묶는다.

필요할 때 한 번씩 손으로 돌린다 (자동 실행 아님):
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50           # 무엇을 할지 보기만
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50 --apply   # 실제로 들어가기
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50 --folder  # 승인된 방을 폴더에 반영만
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 1000 --apply --retry-days 3  # 승인 안 된 신청을 다시 넣기

하는 일
  - 채널마다 그룹방을 찾는다: data/kols.csv 의 group_url, 없으면 채널에 연결된 대화방
  - 아직 들어가 있지 않은 방에 들어간다. 승인이 필요한 방은 입장 신청만 해 둔다
  - --retry-days 를 주면 새 방에는 들어가지 않고, 신청한 지 그 일수가 지나도 승인되지 않은 방에만 다시 신청한다.
    사람이 직접 신청해 둔 방(join_log.json 에 "by": "직접")은 건드리지 않는다
  - 들어가 있는 방을 'Group' 폴더에 넣는다. 100개가 차면 'Group 2', 'Group 3' ... 폴더에 이어 담는다
  - 새로 찾은 공개 그룹방 주소는 data/kols.csv 에 적는다 (주소가 없는 연결방은 '비공개'로 표시)
  - 그룹방마다 이름과 계정이 들어가 있는지를 data/group_rooms.csv 에 적는다. 사이트가 그룹방 이름을 보여 주고
    계정이 들어가지 못한 방을 주황색으로 표시하는 데 쓴다
  - 공개 주소가 없는 그룹방의 프로필 이미지를 public/photos/groups/<채널>.jpg 로 받는다
    (공개 주소가 있는 방의 이미지는 collect.py 가 공개 페이지에서 받는다)

하지 않는 일
  - 글을 쓰지 않는다. 방에 들어갈 때 인증 봇이 버튼을 누르라고 해도 누르지 않는다
  - 텔레그램이 속도를 늦추라고 하거나(대기 요청) 평소와 다른 오류가 나면 그 자리에서 멈춘다.
    다시 시도하지 않으며, 한 번에 들어가는 방 수와 간격도 일부러 느리게 잡아 두었다

수집 계정이 어느 방에 들어가 있는지는 data/group_rooms.csv 로 저장소와 사이트에 드러난다 (사이트 표시에 쓰기로 함).
언제 들어갔고 신청했는지의 진행 기록은 ~/.kol-telegram/join_log.json 에만 둔다.
"""
import argparse
import csv
import datetime as dt
import json
import random
import re
import sys
import time
import zlib
from pathlib import Path

import collect_groups as g

SUMMARY_JSON = g.ROOT / 'public' / 'data' / 'summary.json'
JOIN_LOG = g.HOME / 'join_log.json'
REPORT_JSON = g.HOME / 'join_report.json'  # 마지막 실행에서 채널마다 본 결과 (정리표용, 저장소 밖)
ROOMS_CSV = g.ROOT / 'data' / 'group_rooms.csv'  # 그룹방 이름과 계정이 들어가 있는지 (사이트 표시용)
ROOMS_FIELDS = ['channel', 'group_title', 'joined']
GROUP_PHOTO_DIR = g.ROOT / 'public' / 'photos' / 'groups'
FOLDER_TITLE = 'Group'
OLD_FOLDER_TITLES = ('그룹방수집',)  # 예전 이름: 찾으면 새 이름으로 바꾼다
READ_PAUSE = 2.0          # 채널 하나를 살펴본 뒤 쉬는 시간(초)
JOIN_PAUSE = (150, 270)   # 방 하나에 들어간 뒤 쉬는 시간(초) 범위
MAX_JOINS = 15            # 한 번 실행에서 들어가는 방 수의 기본 상한 (--max-joins 로 바꿈)
FOLDER_LIMIT = 100        # 폴더 하나에 넣을 수 있는 대화 수 (넘치면 'Group 2' 처럼 폴더를 더 만든다)
RETRY = '입장 신청해 둠 (다시 신청할 대상)'


class Stop(Exception):
    """텔레그램이 제지할 조짐이 보여 멈춘다."""


def weekly_top(count):
    """확정일까지 7일 동안의 총 조회수가 큰 채널부터 count 개"""
    data = json.loads(SUMMARY_JSON.read_text(encoding='utf-8'))
    listed = {(r.get('channel') or '').strip().lstrip('@'): r for r in g.read_csv(g.KOLS_CSV)}
    end = dt.date.fromisoformat(data['confirmed_date'])
    first = end - dt.timedelta(days=6)
    ranked = []
    for kol in data['kols']:
        series = kol.get('series')
        if kol['channel'] not in listed or not series:
            continue
        start = dt.date.fromisoformat(series['start'])
        views = 0
        for i, value in enumerate(series['views']):
            if first <= start + dt.timedelta(days=i) <= end:
                views += value
        ranked.append((views, kol['channel']))
    ranked.sort(reverse=True)
    return [(channel, views, listed[channel]) for views, channel in ranked[:count]]


def survey(client, channel, row, functions, types):
    """채널의 그룹방을 찾고 계정이 들어가 있는지 본다. 읽기만 한다.
    이름으로 찾기(ResolveUsername)는 텔레그램이 엄격히 막으므로, 한 번 찾은 채널은 세션에 저장된 정보를 쓴다."""
    found = {'channel': channel, 'chat': None, 'invite': None, 'member': False,
             'approval': False, 'public_name': None, 'source': '', 'problem': None}
    url = (row.get('group_url') or '').strip()
    match = g.GROUP_URL_RE.match(url) if url else None
    if match and match.group('invite'):
        found['source'] = '초대 링크'
        found['invite'] = match.group('invite')
        invite = client(functions.messages.CheckChatInviteRequest(found['invite']))
        if isinstance(invite, types.ChatInviteAlready):
            found['chat'], found['member'] = invite.chat, True
        else:
            found['approval'] = bool(getattr(invite, 'request_needed', False))
            found['title'] = getattr(invite, 'title', '') or ''
        return found
    if match:
        found['source'] = '확인된 주소'
        try:
            chat = client.get_entity(client.get_input_entity(match.group('name')))
        except ValueError:
            # 그룹방이 공개 주소를 없애거나 바꿨다: 채널에 연결된 대화방에서 다시 찾고, 적어 둔 주소를 고친다
            match, found['url_gone'] = None, True
    if not match:
        found['source'] = '연결된 대화방'
        entity = client.get_input_entity(channel)
        full = client(functions.channels.GetFullChannelRequest(entity))
        linked = full.full_chat.linked_chat_id
        chat = next((c for c in full.chats if c.id == linked), None) if linked else None
        if chat is None:
            found['problem'] = '연결된 대화방 없음'
            return found
    if isinstance(chat, types.ChannelForbidden):
        # 계정이 내보내졌거나 막힌 방: 이름만 알 수 있다
        found['problem'], found['forbidden'] = '들어갈 수 없는 방', True
        found['title'] = getattr(chat, 'title', '') or ''
        return found
    if not isinstance(chat, types.Channel) or not chat.megagroup:
        found['problem'] = '대화방이 아님'
        return found
    found['chat'] = chat
    found['member'] = not chat.left
    found['approval'] = bool(chat.join_request)
    found['public_name'] = chat.username
    return found


def waited_days(entry, now=None):
    """마지막으로 신청한 뒤 지난 날수. 신청 시각을 알 수 없으면 0"""
    try:
        at = dt.datetime.fromisoformat(entry.get('at') or '')
    except ValueError:
        return 0
    if at.tzinfo is None:
        at = at.replace(tzinfo=g.KST)
    return ((now or dt.datetime.now(g.KST)) - at) / dt.timedelta(days=1)


def state_of(found, entry, retry_days=0, now=None):
    """살펴본 결과와 지난 입장 기록(entry)으로 이 방을 어떻게 할지 정한다.
    retry_days 가 있으면, 신청한 지 그 일수가 지나도 승인되지 않은 방을 다시 신청할 대상으로 본다."""
    if found['problem']:
        return found['problem']
    if found['member']:
        return '이미 들어가 있음'
    if entry.get('result') == '신청':
        if entry.get('approved'):
            # 신청이 승인돼 들어갔는데 지금은 방에 없다: 내보내진 방이라 다시 신청하지 않는다
            return '들어갔다가 빠짐 (다시 시도 안 함)'
        if entry.get('by') == '직접':
            return '입장 신청해 둠 (직접 신청, 승인 대기)'
        if retry_days and waited_days(entry, now) >= retry_days:
            return RETRY
        return '입장 신청해 둠 (승인 대기)'
    if entry.get('result') == '입장':
        # 들어갔는데 지금은 방에 없다: 인증 봇이 내보냈거나 직접 나간 방이라 다시 들어가지 않는다
        return '들어갔다가 빠짐 (다시 시도 안 함)'
    return '들어갈 대상' + (' (승인 필요)' if found['approval'] else '')


def join(client, found, functions, errors):
    """방 하나에 들어간다. 반환: '입장' | '신청' | 건너뛴 이유. 제지 조짐이면 Stop."""
    try:
        if found['invite']:
            client(functions.messages.ImportChatInviteRequest(found['invite']))
        else:
            client(functions.channels.JoinChannelRequest(found['chat']))
        return '입장'
    except errors.InviteRequestSentError:
        return '신청'
    except errors.UserAlreadyParticipantError:
        return '입장'
    except errors.FloodWaitError as exc:
        raise Stop(f'텔레그램이 {exc.seconds}초 기다리라고 함') from exc
    except (errors.PeerFloodError, errors.ChannelsTooMuchError, errors.FrozenMethodInvalidError) as exc:
        raise Stop(f'텔레그램이 계정을 제한하는 응답을 보냄 ({type(exc).__name__})') from exc
    except (errors.UserBannedInChannelError, errors.ChannelPrivateError,
            errors.InviteHashExpiredError, errors.InviteHashInvalidError) as exc:
        return f'들어갈 수 없음 ({type(exc).__name__})'
    except errors.RPCError as exc:
        raise Stop(f'예상하지 못한 응답 ({type(exc).__name__})') from exc


def folder_number(title):
    """'Group' 은 1, 'Group 2' 는 2 ... 우리 폴더가 아니면 None"""
    if title in (FOLDER_TITLE,) + OLD_FOLDER_TITLES:
        return 1
    match = re.fullmatch(re.escape(FOLDER_TITLE) + r' (\d+)', title or '')
    return int(match.group(1)) if match and int(match.group(1)) >= 2 else None


def update_folder(client, chats, functions, types, utils):
    """들어가 있는 방들을 폴더에 넣는다. 'Group' 에 FOLDER_LIMIT 개가 차면 'Group 2', 'Group 3' ... 에 이어 담는다.
    이미 폴더에 있는 방은 그 자리에 두고, 새 방은 뒤에 붙인다. 반환: 폴더들에 든 대화 수"""
    result = client(functions.messages.GetDialogFiltersRequest())
    filters = getattr(result, 'filters', result)
    mine, used = {}, set()
    for item in filters:
        if hasattr(item, 'id'):
            used.add(item.id)
        if isinstance(item, types.DialogFilter):
            number = folder_number(getattr(item.title, 'text', item.title))
            if number and number not in mine:
                mine[number] = item
    seen = set()
    for folder in mine.values():
        seen.update(utils.get_peer_id(p) for p in folder.pinned_peers)  # 고정한 방은 그 폴더에 그대로 둔다
    peers = []
    for peer in [p for n in sorted(mine) for p in mine[n].include_peers] + [utils.get_input_peer(c) for c in chats]:
        key = utils.get_peer_id(peer)
        if key not in seen:
            seen.add(key)
            peers.append(peer)
    total, number = len(seen), 1
    while peers or number in mine:
        folder = mine.get(number)
        room = FOLDER_LIMIT - (len(folder.pinned_peers) if folder else 0)  # 고정한 방도 한도에 든다
        chunk, peers = peers[:room], peers[room:]
        title = types.TextWithEntities(text=FOLDER_TITLE if number == 1 else f'{FOLDER_TITLE} {number}', entities=[])
        if folder:
            if not chunk and not folder.pinned_peers:
                break  # 빈 폴더는 만들 수 없다 (방이 줄어들 일은 없어 실제로는 생기지 않음)
            folder.include_peers, folder.title = chunk, title
        elif chunk:
            folder = types.DialogFilter(id=next(i for i in range(2, 256) if i not in used), title=title,
                                        pinned_peers=[], include_peers=chunk, exclude_peers=[])
            used.add(folder.id)
        else:
            break
        client(functions.messages.UpdateDialogFilterRequest(id=folder.id, filter=folder))
        number += 1
    return total


def save_urls(found_list):
    """새로 찾은 그룹방을 kols.csv 에 적는다. 반환: 바뀐 행 수"""
    with open(g.KOLS_CSV, newline='', encoding='utf-8-sig') as f:
        newline = '\r\n' if '\r\n' in f.readline() else '\n'  # 파일의 줄바꿈을 그대로 지킨다
        f.seek(0)
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    by_channel = {f['channel']: f for f in found_list if f['source'] == '연결된 대화방' and f['chat']}
    changed = 0
    for row in rows:
        found = by_channel.get((row.get('channel') or '').strip().lstrip('@'))
        old_url = (row.get('group_url') or '').strip()
        if not found or (old_url and not found.get('url_gone')):
            continue
        # 공개 주소가 있으면 그 주소로, 없으면 '비공개'로 적는다 (없어진 옛 주소는 지운다)
        url, status = (f'https://t.me/{found["public_name"]}', '확인') if found['public_name'] else ('', '비공개')
        if old_url == url and row.get('group_status') == status:
            continue
        row['group_url'], row['group_status'] = url, status
        changed += 1
    if changed:
        tmp = g.KOLS_CSV.with_suffix('.tmp')
        with open(tmp, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fields, lineterminator=newline)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(g.KOLS_CSV)
    return changed


def save_rooms(found_list):
    """그룹방마다 이름과 계정이 들어가 있는지를 data/group_rooms.csv 에 적는다. 반환: 적혀 있는 방 수.
    이번에 살펴본 채널의 줄만 바꾸고(중간에 멈춰도 나머지는 지난 기록이 남는다),
    kols.csv 에서 빠진 채널의 줄은 지운다."""
    rooms = {r['channel']: r for r in g.read_csv(ROOMS_CSV)}
    for f in found_list:
        chat = f.get('chat')
        if chat is None and not f.get('invite') and not f.get('forbidden'):
            # 그룹방이 없다고 확인된 채널은 줄을 지우고, 잠깐 찾지 못한 채널은 지난 기록을 그대로 둔다
            if f.get('problem') in ('연결된 대화방 없음', '대화방이 아님'):
                rooms.pop(f['channel'], None)
            continue
        title = (getattr(chat, 'title', '') if chat is not None else f.get('title')) or ''
        if not title:
            title = (rooms.get(f['channel']) or {}).get('group_title', '')
        rooms[f['channel']] = {'channel': f['channel'], 'group_title': title,
                               'joined': '예' if f.get('member') else '아니오'}
    listed = {(r.get('channel') or '').strip().lstrip('@') for r in g.read_csv(g.KOLS_CSV)}
    rows = sorted((r for r in rooms.values() if r['channel'] in listed), key=lambda r: r['channel'])
    g.write_csv(ROOMS_CSV, ROOMS_FIELDS, rows)
    return len(rows)


def save_photo(client, found, types, errors):
    """공개 주소가 없는 그룹방의 프로필 이미지를 받는다 (작은 크기). 반환: 새로 받았으면 True.
    이미지가 없는 방은 바로, 있는 방은 일주일에 하루(방마다 정해진 요일)만 다시 받는다.
    계정이 들어가 있지 않아 받을 수 없는 방은 조용히 넘어간다. 대기 요청(FloodWaitError)은 그대로 올려 보낸다.
    kols.csv 에 공개 주소가 적힌 방은 collect.py 가 받으므로 건드리지 않는다 (같은 파일을 두 곳에서 쓰지 않게)."""
    chat = found.get('chat')
    if chat is None or found.get('public_name') or found.get('source') == '확인된 주소':
        return False
    if isinstance(getattr(chat, 'photo', None), (type(None), types.ChatPhotoEmpty)):
        return False
    target = GROUP_PHOTO_DIR / f'{found["channel"]}.jpg'
    if target.exists() and zlib.crc32(found['channel'].encode()) % 7 != dt.datetime.now(g.KST).weekday():
        return False
    GROUP_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + '.tmp')
    try:
        saved = client.download_profile_photo(chat, file=str(tmp), download_big=False)
    except errors.FloodWaitError:
        tmp.unlink(missing_ok=True)
        raise
    except (errors.RPCError, ValueError, OSError):
        saved = None
    if not saved or not tmp.exists() or not tmp.read_bytes().startswith(b'\xff\xd8'):  # JPEG 가 아니면 쓰지 않는다
        tmp.unlink(missing_ok=True)
        return False
    if target.exists() and target.read_bytes() == tmp.read_bytes():
        tmp.unlink()
        return False
    tmp.replace(target)
    return True


def write_report(found_list, log):
    """채널마다 그룹방을 어떻게 찾았고 지금 어떤 상태인지 저장소 밖 JSON 으로 남긴다."""
    rows = []
    for f in found_list:
        chat = f.get('chat')
        entry = log.get(f['channel'], {})
        rows.append({'rank': f.get('rank'), 'channel': f['channel'], 'views': f.get('views'),
                     'source': f.get('source', ''),
                     'group_title': (getattr(chat, 'title', '') if chat else f.get('title')) or '',
                     'public_name': f.get('public_name') or '', 'approval': f.get('approval', False),
                     'member': f.get('member', False), 'state': f.get('state', ''),
                     'result': f.get('result', ''), 'log_result': entry.get('result', ''),
                     'log_at': entry.get('at', '')})
    REPORT_JSON.write_text(json.dumps({'at': dt.datetime.now(g.KST).isoformat(timespec='seconds'), 'rows': rows},
                                      ensure_ascii=False, indent=1), encoding='utf-8')
    REPORT_JSON.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description='상위 채널의 그룹방에 들어가 폴더로 묶기')
    parser.add_argument('--top', type=int, default=50, metavar='개수', help='주간 총 조회수 상위 몇 개 채널까지 볼지')
    parser.add_argument('--apply', action='store_true', help='실제로 들어간다 (없으면 살펴보기만)')
    parser.add_argument('--folder', action='store_true',
                        help='새로 들어가지는 않고, 들어가 있는 방으로 폴더와 kols.csv 만 맞춘다 (승인된 방 반영용)')
    parser.add_argument('--max-joins', type=int, default=MAX_JOINS, metavar='개수',
                        help=f'이번 실행에서 들어가거나 신청할 방 수의 상한 (기본 {MAX_JOINS})')
    parser.add_argument('--retry-days', type=float, default=0, metavar='일수',
                        help='새 방에는 들어가지 않고, 신청한 지 이 일수가 지나도 승인되지 않은 방에만 다시 신청한다')
    args = parser.parse_args()
    if args.retry_days < 0:
        parser.error('--retry-days 는 0 이상이어야 합니다')

    from telethon import errors, functions, types, utils
    from telethon.sync import TelegramClient
    config = json.loads((g.HOME / 'config.json').read_text(encoding='utf-8'))
    log = json.loads(JOIN_LOG.read_text(encoding='utf-8')) if JOIN_LOG.exists() else {}

    session = g.hold_session()  # noqa: F841 (끝날 때까지 들고 있는다)
    client = TelegramClient(str(g.HOME / 'kol'), config['api_id'], config['api_hash'])
    client.flood_sleep_threshold = 0  # 대기 요청을 알아서 기다리지 않고 바로 알린다
    client.connect()
    if not client.is_user_authorized():
        sys.exit('로그인이 풀렸습니다. collector/telegram_login.py 를 다시 실행해 주세요.')

    found_list, joined, requested, stopped = [], 0, 0, None
    photos, photos_on = 0, args.apply or args.folder  # 살펴보기만 할 때는 파일을 쓰지 않는다
    approvals = 0  # 이번에 승인된 것을 처음 본 방 수
    try:
        for rank, (channel, views, row) in enumerate(weekly_top(args.top), 1):
            try:
                found = survey(client, channel, row, functions, types)
            except errors.FloodWaitError as exc:
                stopped = f'살펴보는 중 텔레그램이 {exc.seconds}초 기다리라고 함'
                break
            except (errors.RPCError, ValueError) as exc:
                found = {'channel': channel, 'chat': None, 'invite': None, 'member': False, 'approval': False,
                         'public_name': None, 'source': '', 'problem': f'찾지 못함 ({type(exc).__name__})'}
            found['rank'], found['views'] = rank, views
            found_list.append(found)
            entry = log.get(channel, {})
            if found['member'] and entry.get('result') == '신청' and not entry.get('approved'):
                # 신청이 승인된 것을 적어 둔다: 나중에 방에서 빠져도 다시 신청하지 않게
                entry['approved'] = dt.datetime.now(g.KST).isoformat(timespec='seconds')
                approvals += 1
            state = found['state'] = state_of(found, entry, args.retry_days)
            print(f'{rank:>2}. @{channel} 주간 조회수 {views:,} | {found["source"] or "-"} | '
                  f'{"공개" if found["public_name"] else "비공개" if found["chat"] is not None or found["invite"] else "-"} | {state}',
                  flush=True)
            if photos_on:
                try:
                    photos += save_photo(client, found, types, errors)
                except errors.FloodWaitError as exc:
                    stopped = f'그룹방 이미지를 받는 중 텔레그램이 {exc.seconds}초 기다리라고 함'
                    break
            time.sleep(READ_PAUSE)

        if args.retry_days:
            targets = [f for f in found_list if f['state'] == RETRY]
        else:
            targets = [f for f in found_list if f['state'].startswith('들어갈 대상')]
        if approvals and photos_on:
            JOIN_LOG.write_text(json.dumps(log, ensure_ascii=False), encoding='utf-8')
            JOIN_LOG.chmod(0o600)
        print(f'\n살펴본 채널 {len(found_list)}개: 그룹방 있음 {sum(1 for f in found_list if not f["problem"])}, '
              f'이미 들어가 있음 {sum(1 for f in found_list if f["member"])}, '
              f'{"다시 신청할 대상" if args.retry_days else "들어갈 대상"} {len(targets)}', flush=True)

        if args.apply and not args.folder and not stopped:
            batch = targets[:args.max_joins]
            for i, found in enumerate(batch):
                try:
                    result = join(client, found, functions, errors)
                except Stop as exc:
                    stopped = f'@{found["channel"]} 에서 멈춤: {exc}'
                    break
                entry = {'result': result, 'at': dt.datetime.now(g.KST).isoformat(timespec='seconds')}
                before = log.get(found['channel'], {})
                if before.get('result') == '신청':  # 다시 신청: 처음 신청한 때와 신청 횟수를 남긴다
                    entry['first'] = before.get('first') or before.get('at', '')
                    entry['tries'] = before.get('tries', 1) + 1
                log[found['channel']] = entry
                JOIN_LOG.write_text(json.dumps(log, ensure_ascii=False), encoding='utf-8')
                JOIN_LOG.chmod(0o600)
                if result == '입장':
                    found['member'] = True
                    joined += 1
                elif result == '신청':
                    requested += 1
                print(f'[{result}] @{found["channel"]}', flush=True)
                found['result'] = result
                if i < len(batch) - 1:
                    time.sleep(random.uniform(*JOIN_PAUSE))
            if len(targets) > args.max_joins and not stopped:
                print(f'한 번에 {args.max_joins}개까지만 들어갑니다. 남은 {len(targets) - args.max_joins}개는 다음 실행에서.')

        if args.apply or args.folder:
            members = [f['chat'] for f in found_list if f['member'] and f['chat'] is not None]
            if members and not stopped:
                try:
                    size = update_folder(client, members, functions, types, utils)
                    print(f"'{FOLDER_TITLE}' 폴더(들)에 든 방 {size}개")
                except errors.RPCError as exc:
                    print(f'폴더를 만들지 못함 ({type(exc).__name__})')
            changed = save_urls(found_list)
            print(f'kols.csv 에 새로 적은 그룹방 {changed}개')
            print(f'group_rooms.csv 에 적힌 그룹방 {save_rooms(found_list)}개, 새로 받은 이미지 {photos}개')
    finally:
        client.disconnect()
        write_report(found_list, log)
    if args.apply and not args.folder:
        print(f'입장 {joined}개, 입장 신청 {requested}개')
    if stopped:
        print(f'[중단] {stopped}')
        sys.exit(3)


if __name__ == '__main__':
    main()
