#!/usr/bin/env sh
cd "$(dirname "$0")" || exit 1
python3 launch.py "$@"
status=$?
if [ "$status" -ne 0 ]; then
  printf '실행에 실패했습니다. logs 폴더를 확인하세요. Enter를 누르세요. '
  read answer
fi
exit "$status"
