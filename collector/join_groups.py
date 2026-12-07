#!/usr/bin/env python3
"""주간 조회수 상위 채널의 그룹방에 수집 계정으로 들어가고, 텔레그램 폴더 하나로 묶는다.

필요할 때 한 번씩 손으로 돌린다 (자동 실행 아님):
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50           # 무엇을 할지 보기만
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50 --apply   # 실제로 들어가기
    ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50 --folder  # 승인된 방을 폴더에 반영만

하는 일
  - 채널마다 그룹방을 찾는다: data/kols.csv 의 group_url, 없으면 채널에 연결된 대화방
  - 아직 들어가 있지 않은 방에 들어간다. 승인이 필요한 방은 입장 신청만 해 둔다
  - 들어가 있는 방을 'Group' 폴더에 넣는다. 100개가 차면 'Group 2', 'Group 3' ... 폴더에 이어 담는다
  - 새로 찾은 공개 그룹방 주소는 data/kols.csv 에 적는다 (주소가 없는 연결방은 '비공개'로 표시)

하지 않는 일
  - 글을 쓰지 않는다. 방에 들어갈 때 인증 봇이 버튼을 누르라고 해도 누르지 않는다
  - 텔레그램이 속도를 늦추라고 하거나(대기 요청) 평소와 다른 오류가 나면 그 자리에서 멈춘다.
    다시 시도하지 않으며, 한 번에 들어가는 방 수와 간격도 일부러 느리게 잡아 두었다

누가 어느 방에 들어갔는지는 저장소에 남기지 않는다. 진행 기록은 ~/.kol-telegram/join_log.json 에만 둔다.
"""
import argparse
import csv
import datetime as dt
import json
import random
import re
import sys
import time
from pathlib import Path

import collect_groups as g

SUMMARY_JSON = g.ROOT / 'public' / 'data' / 'summary.json'
JOIN_LOG = g.HOME / 'join_log.json'
REPORT_JSON = g.HOME / 'join_report.json'  # 마지막 실행에서 채널마다 본 결과 (정리표용, 저장소 밖)
FOLDER_TITLE = 'Group'
OLD_FOLDER_TITLES = ('그룹방수집',)  # 예전 이름: 찾으면 새 이름으로 바꾼다
READ_PAUSE = 2.0          # 채널 하나를 살펴본 뒤 쉬는 시간(초)
JOIN_PAUSE = (150, 270)   # 방 하나에 들어간 뒤 쉬는 시간(초) 범위
MAX_JOINS = 15            # 한 번 실행에서 들어가는 방 수의 기본 상한 (--max-joins 로 바꿈)
FOLDER_LIMIT = 100        # 폴더 하나에 넣을 수 있는 대화 수 (넘치면 'Group 2' 처럼 폴더를 더 만든다)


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
        return found
    if match:
        found['source'] = '확인된 주소'
        chat = client.get_entity(client.get_input_entity(match.group('name')))
    else:
        found['source'] = '연결된 대화방'
        entity = client.get_input_entity(channel)
        full = client(functions.channels.GetFullChannelRequest(entity))
        linked = full.full_chat.linked_chat_id
        chat = next((c for c in full.chats if c.id == linked), None) if linked else None
        if chat is None:
            found['problem'] = '연결된 대화방 없음'
            return found
    if not isinstance(chat, types.Channel) or not chat.megagroup:
        found['problem'] = '대화방이 아님'
        return found
    found['chat'] = chat
    found['member'] = not chat.left
    found['approval'] = bool(chat.join_request)
    found['public_name'] = chat.username
    return found


def state_of(found, entry):
    """살펴본 결과와 지난 입장 기록(entry)으로 이 방을 어떻게 할지 정한다."""
    if found['problem']:
        return found['problem']
    if found['member']:
        return '이미 들어가 있음'
    if entry.get('result') == '신청':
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
        if not found or (row.get('group_url') or '').strip():
            continue
        if found['public_name']:
            row['group_url'], row['group_status'] = f'https://t.me/{found["public_name"]}', '확인'
        elif row.get('group_status') != '비공개':
            row['group_status'] = '비공개'
        else:
            continue
        changed += 1
    if changed:
        tmp = g.KOLS_CSV.with_suffix('.tmp')
        with open(tmp, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fields, lineterminator=newline)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(g.KOLS_CSV)
    return changed


def write_report(found_list, log):
    """채널마다 그룹방을 어떻게 찾았고 지금 어떤 상태인지 저장소 밖 JSON 으로 남긴다."""
    rows = []
    for f in found_list:
        chat = f.get('chat')
        entry = log.get(f['channel'], {})
        rows.append({'rank': f.get('rank'), 'channel': f['channel'], 'views': f.get('views'),
                     'source': f.get('source', ''), 'group_title': getattr(chat, 'title', '') if chat else '',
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
    args = parser.parse_args()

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
            state = found['state'] = state_of(found, log.get(channel, {}))
            print(f'{rank:>2}. @{channel} 주간 조회수 {views:,} | {found["source"] or "-"} | '
                  f'{"공개" if found["public_name"] else "비공개" if found["chat"] is not None or found["invite"] else "-"} | {state}',
                  flush=True)
            time.sleep(READ_PAUSE)

        targets = [f for f in found_list if f['state'].startswith('들어갈 대상')]
        print(f'\n살펴본 채널 {len(found_list)}개: 그룹방 있음 {sum(1 for f in found_list if not f["problem"])}, '
              f'이미 들어가 있음 {sum(1 for f in found_list if f["member"])}, 들어갈 대상 {len(targets)}', flush=True)

        if args.apply and not args.folder and not stopped:
            batch = targets[:args.max_joins]
            for i, found in enumerate(batch):
                try:
                    result = join(client, found, functions, errors)
                except Stop as exc:
                    stopped = f'@{found["channel"]} 에서 멈춤: {exc}'
                    break
                log[found['channel']] = {'result': result, 'at': dt.datetime.now(g.KST).isoformat(timespec='seconds')}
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
