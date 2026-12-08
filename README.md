# Korea KOL Index

한국 KOL의 텔레그램 채널 게시 실적을 날짜별로 모아 보여 주는 사이트입니다.
주소: https://koldata.kang88.io

## 구성

| 위치 | 내용 |
| --- | --- |
| `data/kols.csv` | 수집할 KOL 목록. 여기에 줄을 추가하면 다음 수집부터 반영됩니다. |
| `collector/collect.py` | 수집기. 공개 미리보기 페이지(`t.me/s/<채널>`)를 읽습니다. |
| `data/posts/<날짜>.csv` | 게시글별 기록(날짜별 파일). 조회수는 다시 읽을 때마다 최신값으로 바뀝니다. |
| `data/subscribers.csv` | 날짜별 구독자 수. |
| `data/coverage.csv` | 채널별로 빠짐없이 읽기 시작한 날짜와 마지막 수집 성공 시각. 그 사이 날짜만 집계에 씁니다. |
| `data/daily.csv` | 채널별·날짜별 집계(게시 수, 전달 글, 조회수, 반응). 주·월·3개월 실적은 이 표를 더해 냅니다. |
| `data/groups_daily.csv`, `data/groups.csv` | 그룹방별·날짜별 대화 수와 참여 인원, 그룹방별 수집 상태. |
| `data/group_rooms.csv` | 그룹방 이름과 수집 계정이 그 방에 들어가 있는지. `collector/join_groups.py` 가 매일 밤 갱신합니다. |
| `public/photos/groups/<채널>.jpg` | 그룹방 프로필 이미지. 공개 주소가 있는 방은 `collect.py`, 없는 방은 `join_groups.py` 가 받습니다. |
| `collector/collect_groups.py`, `collector/telegram_login.py` | 그룹방 수집기와 텔레그램 로그인 스크립트. |
| `collector/run_groups.sh`, `collector/register_task.ps1`, `collector/join_groups.py` | 그룹방 수집 자동 실행, 그 예약 등록, 그룹방 입장 스크립트. |
| `public/` | 사이트 파일. `public/data/summary.json` 이 화면에 쓰이는 일별 집계입니다. |
| `.github/workflows/collect.yml` | 자동 수집 일정. |

## KOL 추가

`data/kols.csv` 에 한 줄을 추가합니다.

```
kol,channel,twitter,group_status,group_url,group_note,promo
이름,채널주소(@ 없이),트위터계정(@ 없이, 없으면 비움),그룹방 상태,그룹방 주소(확인되면),메모,홍보 적합 여부(보통 비움)
```

`promo` 칸에 `부적합` 이라고 적은 채널은 사이트 칸에 빨간 테두리와 `NOT FOR PROMO` 꼬리표가 붙습니다.

## 수집

- 자동: 한국 시간 09:17·13:17·18:17·23:17과 00:10(전일 마감)에 GitHub Actions가 수집하고, 바뀐 데이터를 저장소에 올리면 사이트가 다시 배포됩니다.
- 수동: `python3 collector/collect.py` (파이썬 3.9 이상, 추가 설치 없음)

## 알아 둘 점

- 날짜는 모두 한국 시간 기준입니다.
- 조회수는 수집 시점까지의 누적값입니다. 최근 4일은 수집할 때마다 다시 읽어 갱신합니다.
- 구독자 수는 공개 페이지가 `48.5K` 처럼 줄여서 보여 주는 값이라 백 단위까지만 정확합니다.
- 공개 미리보기가 꺼진 채널과 그룹방은 이 방식으로 수집되지 않습니다. 그룹방은 수집 계정이 준비되면 추가합니다.
- 그룹방 주소가 확인되면 `group_url` 에 적습니다. 사이트 칸의 그룹방 이름이 그 주소로 가는 링크가 됩니다.
- 사이트 칸의 그룹방 줄은 사진 · 이름 · 대화 수를 한 줄로 보여 줍니다. 공개 주소가 없는 방에는 자물쇠가 붙고, 수집 계정이 들어가지 못한 방은 옅은 주황 바탕으로 표시됩니다. 연결된 그룹방이 없는 채널은 `No group` 으로 나옵니다.

## 기간별 실적

화면의 일·주·월·3개월은 확정일(어제)에서 거슬러 올라간 연속된 날들입니다. 일은 하루, 주는 7일, 월은 30일, 3개월은 13주(91일)이고, 증감은 바로 앞 같은 길이 기간과 비교합니다. 기간의 일부만 수집된 채널은 증감 대신 며칠치인지 표시합니다.

과거 기록은 한 번만 채우면 됩니다. 아래 명령은 92일 전까지 거슬러 읽으며, 채널 100개 기준으로 한 시간쯤 걸립니다. 이미 그 날짜까지 읽은 채널은 건너뛰므로 중간에 끊기면 다시 돌리면 됩니다.

```
python3 collector/collect.py --backfill 92
```

## 그룹방 대화 수

그룹방은 공개 미리보기가 없어 텔레그램 계정으로 읽습니다. 그래서 GitHub가 아니라 로그인해 둔 PC에서 돌립니다.

1. https://my.telegram.org 에서 `api_id` 와 `api_hash` 를 발급받습니다.
2. 한 번만 로그인합니다. 값과 세션 파일은 프로젝트 밖 `~/.kol-telegram/` 에 저장됩니다. 비밀번호와 같으니 저장소나 공유 폴더에 두지 마세요.
   ```
   ~/.kol-telegram/venv/bin/python collector/telegram_login.py
   ```
3. 수집합니다. `data/kols.csv` 의 `group_url` 이 적힌 방만 읽고, 끝나면 `data/groups_daily.csv` 를 커밋해 올리면 다음 채널 수집 때 사이트에 반영됩니다.
   ```
   ~/.kol-telegram/venv/bin/python collector/collect_groups.py
   ```

4. 매일 자동으로 돌리려면 윈도우 작업 스케줄러에 등록합니다(한 번만). 매일 00:20 에 돌고, 그때 PC가 꺼져 있었으면 다음에 켰을 때 밀린 날짜까지 읽어 저장소에 올립니다. 올라가면 채널 수집이 이어서 돌아 사이트에 반영됩니다.
   ```
   git clone git@github.com:kang88xx/koldata-kang88.git ~/.kol-telegram/repo     (WSL 에서, 자동 실행 전용 사본)
   powershell -NoProfile -ExecutionPolicy Bypass -File collector\register_task.ps1   (윈도우에서)
   ```
   실행 기록은 `~/.kol-telegram/groups.log` 에 남습니다.
5. 그룹방에 계정을 들여보내려면 `collector/join_groups.py` 를 씁니다. 주간 총 조회수 상위 채널의 그룹방을 찾아 들어가고(승인이 필요한 방은 신청만), 텔레그램의 'Group' 폴더에 모읍니다(100개가 차면 'Group 2', 'Group 3' ... 에 이어 담습니다). 글은 쓰지 않으며, 텔레그램이 속도를 늦추라고 하면 바로 멈춥니다.
   ```
   ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50           (무엇을 할지 보기만)
   ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 50 --apply
   ~/.kol-telegram/venv/bin/python collector/join_groups.py --top 1000 --apply --retry-days 3   (승인 안 된 신청 다시 넣기)
   ```
   `--retry-days 3` 을 주면 새 방에는 들어가지 않고, 신청한 지 3일이 지나도 승인되지 않은 방에만 다시 신청합니다. 사람이 직접 신청해 둔 방은 `~/.kol-telegram/join_log.json` 의 그 채널 기록(`"result": "신청"`)에 `"by": "직접"` 을 더해 두면 건드리지 않습니다. 신청이 승인됐다가 방에서 빠진 곳에도 다시 신청하지 않습니다.

- 저장하는 것은 날짜별 개수뿐입니다. 대화 내용과 참여자가 누구인지는 저장하지 않습니다.
- 대화 수는 사람이 쓴 메시지 수입니다. 입장·퇴장 알림, 봇이 쓴 글, 연결된 채널의 글이 자동으로 넘어온 것은 뺍니다.
- 참여 인원은 그날 한 번이라도 글을 쓴 사람 수입니다. 주·월·3개월에서는 하루 평균으로 보여 줍니다(누가 썼는지 저장하지 않아 여러 날의 중복 없는 인원은 셀 수 없습니다).
- 수집기는 읽기만 합니다. 초대 링크로만 들어가는 방과 주소가 없는 비공개 방(`group_status` 가 `비공개`)은 계정이 이미 들어가 있을 때만 읽습니다.
- 처음 읽는 방은 8일 전부터 읽습니다. 더 길게 채우려면 `--days 30 --refill` 처럼 줍니다.
