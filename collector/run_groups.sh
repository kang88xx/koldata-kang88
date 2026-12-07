#!/usr/bin/env bash
# 그룹방 수집을 한 번 돌리고, 바뀐 집계를 저장소에 올린다.
# 텔레그램에 로그인해 둔 PC의 윈도우 작업 스케줄러가 부른다 (등록: collector/register_task.ps1).
#
# 작업 중인 프로젝트 폴더와 부딪히지 않게 전용 사본(~/.kol-telegram/repo)에서 돈다.
# 올라간 집계는 GitHub 의 채널 수집이 이어서 돌며 사이트에 반영한다.
# 기록: ~/.kol-telegram/groups.log (채널 이름과 개수만 남는다)
set -u
BASE="$HOME/.kol-telegram"
REPO="$BASE/repo"
LOG="$BASE/groups.log"

# 한 번에 하나만: 텔레그램 로그인 정보는 동시에 두 곳에서 쓸 수 없다
exec 9>"$BASE/run.lock"
flock -n 9 || exit 0

run() {
  echo "=== $(TZ=Asia/Seoul date '+%F %T') 시작"
  cd "$REPO" || { echo "전용 사본이 없음: $REPO"; return 1; }
  # PC를 막 켠 직후에는 인터넷이 아직 안 될 수 있어 몇 번 다시 해 본다
  local try
  for try in 1 2 3 4 5 6; do
    git pull --ff-only --quiet && break
    [ "$try" = 6 ] && { echo "저장소를 받지 못함"; return 1; }
    sleep 30
  done
  "$BASE/venv/bin/python" collector/collect_groups.py
  # 입장 신청이 승인된 방을 'Group' 폴더와 목록에 반영한다 (새로 들어가지는 않는다).
  # 상위 몇 곳만이 아니라 등록된 채널 전체를 살펴본다 (채널 225개에 9분쯤)
  "$BASE/venv/bin/python" collector/join_groups.py --top 1000 --folder | tail -n 3
  git add data/groups.csv data/groups_daily.csv data/kols.csv
  if git diff --cached --quiet; then
    echo "바뀐 내용 없음"
    return 0
  fi
  git commit --quiet -m "data: $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M') 그룹방 수집"
  git pull --rebase --quiet && git push --quiet && echo "저장소에 올림" || echo "올리지 못함 (다음 실행 때 다시 시도)"
}

run >> "$LOG" 2>&1
# 기록이 끝없이 늘지 않게 최근 3000줄만 남긴다
tail -n 3000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
