#!/usr/bin/env python3
"""KOL 그룹방의 날짜별 대화 수와 참여 인원을 센다.

실행 (텔레그램에 로그인해 둔 PC에서):
    ~/.kol-telegram/venv/bin/python collector/collect_groups.py

먼저 collector/telegram_login.py 로 한 번 로그인해 두어야 한다.

  - data/kols.csv           group_url 이 적힌 KOL 의 그룹방을 읽는다. 주소가 없어도 group_status 가
                            '비공개' 면 채널에 연결된 대화방을 찾아, 계정이 들어가 있을 때 읽는다
  - data/groups_daily.csv   그룹방별·날짜별 대화 수와 참여 인원
  - data/groups.csv         그룹방별 수집 상태 (빠짐없이 읽기 시작한 날짜, 마지막 수집 시각, 문제)

저장하는 것은 개수뿐이다. 대화 내용과 참여자가 누구인지는 어디에도 저장하지 않는다.
읽기만 하며, 방에 들어가거나 글을 쓰지 않는다. 초대 링크로만 들어갈 수 있는 방은
계정이 이미 들어가 있을 때만 읽는다.

대화 수   : 사람이 쓴 메시지 수 (입장·퇴장 알림, 봇이 쓴 글, 채널 글이 자동으로 넘어온 것은 뺀다)
참여 인원 : 그날 한 번이라도 글을 쓴 사람 수 (방 이름으로 쓰는 익명 관리자는 몇 명이든 한 사람으로 센다)
날짜는 한국 시간 기준이다.
"""
import argparse
import csv
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KOLS_CSV = ROOT / 'data' / 'kols.csv'
DAILY_CSV = ROOT / 'data' / 'groups_daily.csv'
STATE_CSV = ROOT / 'data' / 'groups.csv'
HOME = Path.home() / '.kol-telegram'

KST = dt.timezone(dt.timedelta(hours=9))
FIRST_DAYS = 8        # 처음 읽는 방은 며칠 전부터 읽을지
MAX_GAP_DAYS = 100    # 마지막 수집이 이보다 오래됐으면 처음 읽는 방처럼 다시 시작
MAX_MESSAGES = 300000  # 방 하나에서 한 번에 읽는 최대 메시지 수
PAUSE = 1.5           # 방과 방 사이에 쉬는 시간(초)

DAILY_FIELDS = ['channel', 'date', 'messages', 'speakers']
STATE_FIELDS = ['channel', 'group_title', 'complete_from', 'collected_at', 'error']
GROUP_URL_RE = re.compile(r'^https://t\.me/(?:(?:\+|joinchat/)(?P<invite>[A-Za-z0-9_\-]{8,40})'
                          r'|(?P<name>[A-Za-z][A-Za-z0-9_]{3,31}))/?$')


def read_csv(path):
    if not path.exists():
        return []
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    tmp = path.with_suffix('.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def hold_session():
    """텔레그램 로그인 정보는 한 번에 한 프로그램만 쓸 수 있다. 다른 실행이 쓰는 중이면 끝낸다.
    반환한 파일을 프로그램이 끝날 때까지 들고 있어야 한다."""
    import fcntl
    handle = open(HOME / 'session.lock', 'w')
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit('텔레그램 계정을 쓰는 다른 실행이 돌고 있습니다. 끝난 뒤에 다시 실행해 주세요.')
    return handle


def find_linked(client, channel, functions, types):
    """주소가 없는 그룹방: 채널에 연결된 대화방을 찾는다. 반환: (그룹방, 문제 설명)"""
    full = client(functions.channels.GetFullChannelRequest(client.get_input_entity(channel)))
    linked = full.full_chat.linked_chat_id
    chat = next((c for c in full.chats if c.id == linked), None) if linked else None
    if not isinstance(chat, types.Channel) or not chat.megagroup:
        return None, '채널에 연결된 대화방이 없음'
    if chat.left:
        return None, '비공개 방이라 수집 계정이 먼저 들어가 있어야 함'
    return chat, None


def find_group(client, channel, url, functions, types):
    """주소에서 그룹방을 찾는다. 반환: (그룹방, 문제 설명)"""
    match = GROUP_URL_RE.match(url)
    if not match:
        return None, '그룹방 주소 형식이 올바르지 않음'
    if match.group('invite'):
        invite = client(functions.messages.CheckChatInviteRequest(match.group('invite')))
        if not isinstance(invite, types.ChatInviteAlready):
            return None, '초대 링크 방이라 수집 계정이 먼저 들어가 있어야 함'
        chat = invite.chat
    else:
        try:
            # 이름으로 찾기(ResolveUsername)는 텔레그램이 엄격히 막으므로, 한 번 찾은 방은 세션에 저장된 정보를 쓴다
            chat = client.get_entity(client.get_input_entity(match.group('name')))
        except ValueError:
            # 그룹방이 공개 주소를 없애거나 바꿨다: 채널에 연결된 대화방에서 다시 찾는다
            return find_linked(client, channel, functions, types)
    if isinstance(chat, types.Channel) and not chat.megagroup:
        return None, '대화방이 아니라 채널임'
    if not isinstance(chat, (types.Channel, types.Chat)):
        return None, '그룹방이 아님'
    return chat, None


def count_days(client, chat, since, types):
    """since 부터 지금까지의 메시지를 읽어 날짜별로 센다. 반환: {날짜: (대화 수, 참여 인원)}"""
    messages, speakers, seen = {}, {}, 0
    for msg in client.iter_messages(chat, offset_date=since, reverse=True):
        seen += 1
        if seen > MAX_MESSAGES:
            raise RuntimeError(f'메시지가 {MAX_MESSAGES:,}개를 넘어 중단')
        if isinstance(msg, types.MessageService) or msg.date is None:
            continue  # 입장·퇴장 같은 알림
        forward = msg.fwd_from
        if forward is not None and forward.saved_from_peer is not None and forward.channel_post:
            continue  # 연결된 채널의 글이 자동으로 넘어온 것
        sender = msg.sender
        if getattr(sender, 'bot', False):
            continue
        if isinstance(sender, types.Channel) and sender.broadcast:
            continue  # 채널 이름으로 올라온 글
        date = msg.date.astimezone(KST).date().isoformat()
        messages[date] = messages.get(date, 0) + 1
        speakers.setdefault(date, set()).add(msg.sender_id or 0)
    return {date: (count, len(speakers[date])) for date, count in messages.items()}


def main():
    parser = argparse.ArgumentParser(description='KOL 그룹방 대화 수 수집기')
    parser.add_argument('--days', type=int, default=FIRST_DAYS, metavar='일수',
                        help=f'처음 읽는 방을 며칠 전부터 읽을지 (기본 {FIRST_DAYS})')
    parser.add_argument('--only', metavar='채널', help='이 KOL 채널의 그룹방만 읽는다 (시험용)')
    parser.add_argument('--refill', action='store_true',
                        help='이미 읽은 방도 --days 일 전부터 다시 읽는다')
    args = parser.parse_args()

    try:
        from telethon import errors, functions, types
        from telethon.sync import TelegramClient
    except ImportError:
        sys.exit('Telethon 이 설치돼 있지 않습니다. 이 명령으로 실행해 주세요:\n'
                 '  ~/.kol-telegram/venv/bin/python collector/collect_groups.py')
    config_path = HOME / 'config.json'
    if not config_path.exists():
        sys.exit('먼저 collector/telegram_login.py 로 로그인해 주세요.')
    config = json.loads(config_path.read_text(encoding='utf-8'))

    now = dt.datetime.now(KST)
    today = now.date()
    targets = []
    for row in read_csv(KOLS_CSV):
        channel = (row.get('channel') or '').strip().lstrip('@')
        url = (row.get('group_url') or '').strip()
        private = not url and (row.get('group_status') or '').strip() == '비공개'
        if channel and (url or private) and (not args.only or args.only.lower() == channel.lower()):
            targets.append((channel, url))
    if not targets:
        sys.exit('읽을 그룹방이 없습니다. data/kols.csv 의 group_url 을 확인해 주세요.')

    state = {r['channel']: r for r in read_csv(STATE_CSV)}
    daily = {(r['channel'], r['date']): r for r in read_csv(DAILY_CSV)}

    session = hold_session()  # noqa: F841 (끝날 때까지 들고 있는다)
    client = TelegramClient(str(HOME / 'kol'), config['api_id'], config['api_hash'])
    client.flood_sleep_threshold = 120  # 이 시간(초) 이하의 대기 요청은 알아서 기다린다
    client.connect()
    if not client.is_user_authorized():
        sys.exit('로그인이 풀렸습니다. collector/telegram_login.py 를 다시 실행해 주세요.')

    ok = 0
    try:
        for channel, url in targets:
            row = state.setdefault(channel, {'channel': channel, 'group_title': '',
                                             'complete_from': '', 'collected_at': '', 'error': ''})
            # 어디서부터 읽을지: 지난번 수집한 날(그날은 하루가 다 차기 전이었다)부터 다시 읽는다
            start = today - dt.timedelta(days=args.days)
            fresh = True
            if not args.refill and row['complete_from'] and row['collected_at']:
                last = dt.date.fromisoformat(row['collected_at'][:10])
                if (today - last).days <= MAX_GAP_DAYS:
                    start, fresh = last, False
            since = dt.datetime.combine(start, dt.time(), KST)
            try:
                chat, problem = (find_group(client, channel, url, functions, types) if url
                                 else find_linked(client, channel, functions, types))
                if problem:
                    row['error'] = problem
                    print(f'[건너뜀] @{channel}: {problem}', flush=True)
                    continue
                counted = count_days(client, chat, since, types)
            except errors.FloodWaitError as exc:
                row['error'] = '텔레그램이 잠시 요청을 막음'
                print(f'[중단] 텔레그램이 {exc.seconds}초 동안 기다리라고 해 여기서 멈춥니다.', flush=True)
                break
            except (errors.RPCError, RuntimeError, ValueError) as exc:
                row['error'] = f'읽지 못함 ({type(exc).__name__})'
                print(f'[실패] @{channel}: {type(exc).__name__}', flush=True)
                continue
            except OSError as exc:
                # 인터넷이 끊기면 남은 방도 읽을 수 없으므로 멈춘다. 여기까지 읽은 것은 아래에서 저장된다
                row['error'] = '인터넷 연결 문제로 읽지 못함'
                print(f'[중단] 연결 문제({type(exc).__name__})로 여기서 멈춥니다.', flush=True)
                break

            # 이번에 읽은 기간의 기록을 새로 센 값으로 바꾼다
            day = start
            while day <= today:
                daily.pop((channel, day.isoformat()), None)
                day += dt.timedelta(days=1)
            for date, (messages, speakers) in counted.items():
                if date >= start.isoformat():
                    daily[(channel, date)] = {'channel': channel, 'date': date,
                                              'messages': messages, 'speakers': speakers}
            row['group_title'] = getattr(chat, 'title', '') or ''
            if fresh or args.refill:
                first = start.isoformat()
                row['complete_from'] = (min(first, row['complete_from'])
                                        if args.refill and row['complete_from'] else first)
            row['collected_at'] = now.isoformat(timespec='seconds')
            row['error'] = ''
            ok += 1
            total = sum(messages for messages, _ in counted.values())
            print(f'[완료] @{channel}: {start.isoformat()} 부터 대화 {total:,}개', flush=True)
            time.sleep(PAUSE)
    finally:
        client.disconnect()
        write_csv(DAILY_CSV, DAILY_FIELDS,
                  sorted(daily.values(), key=lambda r: (r['channel'], r['date'])))
        write_csv(STATE_CSV, STATE_FIELDS, sorted(state.values(), key=lambda r: r['channel']))
    print(f'그룹방 {len(targets)}개 중 {ok}개 수집')


if __name__ == '__main__':
    main()
