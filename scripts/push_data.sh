#!/usr/bin/env bash
# 데이터 파일을 커밋하고 푸시한다. 부딪치면 받아 합쳐(rebase) 다시, 3번까지.
#
# 쓰임: scripts/push_data.sh [--lock] <커밋 메시지> <파일>...
#   --lock  올리는 중 표시. 푸시가 거부됐을 때 원격에서 그 파일들이 이 커밋의 바탕과 달라졌으면
#           합치지 않고 끝 코드 3으로 멈춘다 — 그사이 다른 실행이 올렸거나 올리는 중이라는 뜻.
#
# 망이 흔들리면: 받기(fetch) 실패도 한 번으로 세어 다시, 푸시가 실제로 들어갔으면(원격에 내 커밋이 있으면) 성공.
#
# 끝 코드: 0 성공(바뀐 것이 없으면 커밋 없이 0) · 1 실패 · 2 쓰임 틀림 · 3 자물쇠에 막힘
set -euo pipefail

cd "$(dirname "$0")/.."

lock=0
if [[ "${1:-}" == "--lock" ]]; then
  lock=1
  shift
fi
if [[ $# -lt 2 ]]; then
  echo "쓰임: push_data.sh [--lock] <커밋 메시지> <파일>..." >&2
  exit 2
fi
message="$1"
shift

branch="${GITHUB_REF_NAME:-$(git rev-parse --abbrev-ref HEAD)}"
git_id=(-c user.name="github-trending-bot" -c user.email="github-trending-bot@users.noreply.github.com")

# 디스크에도 git에도 없는 파일은 건너뛴다(한 번도 없던 last_message.json 등)
paths=()
for f in "$@"; do
  if [[ -e "$f" ]] || git ls-files --error-unmatch -- "$f" >/dev/null 2>&1; then
    paths+=("$f")
  fi
done
if [[ ${#paths[@]} -eq 0 ]]; then
  echo "푸시할 파일이 없습니다"
  exit 0
fi
git add -A -- "${paths[@]}"
if git diff --cached --quiet; then
  echo "바뀐 것이 없어 커밋하지 않습니다"
  exit 0
fi
git "${git_id[@]}" commit -q -m "$message"

for attempt in 1 2 3; do
  if git push -q origin "HEAD:${branch}"; then
    exit 0
  fi
  echo "푸시 거부(${attempt}번째) — 원격을 받아 다시 봅니다" >&2
  if ! git fetch -q origin "$branch"; then
    echo "원격 받기 실패(${attempt}번째)" >&2
    continue
  fi
  # 푸시가 원격에는 들어갔는데 응답만 끊긴 경우 — 내 커밋이 이미 원격에 있으면 성공
  if git merge-base --is-ancestor HEAD "origin/${branch}"; then
    echo "원격에 이미 들어가 있어 성공으로 봅니다" >&2
    exit 0
  fi
  if [[ $lock -eq 1 ]] && ! git diff --quiet HEAD~1 "origin/${branch}" -- "${paths[@]}"; then
    echo "원격 기록이 그사이 바뀌어 올리는 중 표시를 멈춥니다" >&2
    exit 3
  fi
  if ! git "${git_id[@]}" rebase -q "origin/${branch}"; then
    git rebase --abort || true
    echo "받아 합치기에 실패했습니다" >&2
    exit 1
  fi
done
echo "푸시를 3번 해도 실패했습니다" >&2
exit 1
