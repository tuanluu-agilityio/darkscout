#!/usr/bin/env bash
# Giữ file SQLite trên nhánh `state`: luôn đúng một commit, ghi đè bằng force push.
set -euo pipefail

db="${DARKSCOUT_DB:-data/darkscout.db}"
branch="state"

case "${1:-}" in
  restore)
    # Phân biệt "chưa có nhánh" (mã 2) với lỗi mạng, để không vô tình bắt đầu lại từ DB trống.
    code=0
    git ls-remote --exit-code origin "refs/heads/$branch" >/dev/null || code=$?
    if [ "$code" -eq 2 ]; then
      echo "Chưa có nhánh $branch, bắt đầu với DB mới."
      exit 0
    elif [ "$code" -ne 0 ]; then
      echo "Không đọc được nhánh $branch (mã $code), dừng để tránh gửi trùng." >&2
      exit 1
    fi
    git fetch --quiet --depth 1 origin "refs/heads/$branch"
    mkdir -p "$(dirname "$db")"
    git show FETCH_HEAD:darkscout.db > "$db"
    echo "Đã khôi phục DB: $(wc -c < "$db") byte."
    ;;
  save)
    [ -f "$db" ] || { echo "Không có DB để lưu."; exit 0; }
    python3 - "$db" <<'PY'
import sqlite3, sys
result = sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0]
sys.exit(0 if result == "ok" else f"DB hỏng: {result}")
PY
    blob=$(git hash-object -w "$db")
    tree=$(printf '100644 blob %s\tdarkscout.db\n' "$blob" | git mktree)
    commit=$(git -c user.name="darkscout" -c user.email="darkscout@users.noreply.github.com" \
      commit-tree "$tree" -m "Trạng thái darkscout")
    for attempt in 1 2 3; do
      git push --quiet --force origin "$commit:refs/heads/$branch" && { echo "Đã lưu DB."; exit 0; }
      sleep $((attempt * 5))
    done
    echo "Không lưu được DB, lần chạy sau có thể gửi trùng." >&2
    exit 1
    ;;
  *)
    echo "Cách dùng: $0 restore|save" >&2
    exit 2
    ;;
esac
