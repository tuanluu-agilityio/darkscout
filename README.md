# darkscout

Mỗi sáng darkscout tìm tin về ứng dụng và công cụ mới, chọn tối đa 10 tin đáng đăng, viết nháp tiếng Việt rồi gửi cho bạn qua Telegram. Công cụ không tự đăng bài. Bạn dùng thử, sửa và đăng.

## Chạy thử trên máy

Cần [uv](https://docs.astral.sh/uv/getting-started/installation/). uv tự tải Python 3.12 nếu máy chưa có.

```bash
git clone https://github.com/tuanluu-agilityio/darkscout
cd darkscout
uv sync
uv run darkscout --dry-run --no-llm
```

Lệnh trên lấy tin thật và in 30 tin điểm cao nhất, không cần key nào. Muốn xem cả bản nháp thì thêm key Claude (có tính phí):

```bash
export ANTHROPIC_API_KEY=...
uv run darkscout --dry-run
```

`--dry-run` không gửi Telegram và không đánh dấu tin là đã gửi, nhưng vẫn lưu số sao và điểm vào `data/darkscout.db` để lần sau tính tốc độ tăng.

Khi chạy trên máy, GitHub giới hạn số lần tìm kiếm cho người dùng không đăng nhập. Nếu gặp lỗi rate limit, đặt thêm biến `GITHUB_TOKEN`.

## Cài đặt để chạy mỗi sáng

### 1. Tạo bot Telegram

1. Trong Telegram, mở [@BotFather](https://t.me/BotFather), gửi `/newbot`, đặt tên và username. BotFather trả về **token**.
2. Mở bot vừa tạo và gửi cho nó một tin bất kỳ. Bot không thể nhắn trước cho bạn.
3. Mở `https://api.telegram.org/bot<TOKEN>/getUpdates` trên trình duyệt, tìm `"chat":{"id":123456789`. Số đó là **chat id**. Đừng nhầm với id của bot, tức phần số đứng trước dấu `:` trong token. Nếu trang chỉ hiện `"result":[]`, hãy nhắn cho bot thêm một tin rồi tải lại.

Ai có token là điều khiển được bot. Nếu lỡ lộ, gửi `/revoke` cho BotFather để đổi.

### 2. Thêm secrets

Trong repo GitHub, vào **Settings → Environments → New environment**, đặt tên đúng là `darkscout`. Trong environment đó, bấm **Add environment secret** và thêm:

| Tên | Giá trị |
| --- | --- |
| `ANTHROPIC_API_KEY` | Key tạo ở [Claude Console](https://platform.claude.com/settings/keys) |
| `TELEGRAM_BOT_TOKEN` | Token từ BotFather |
| `TELEGRAM_CHAT_ID` | Chat id ở bước trên |

`GITHUB_TOKEN` do GitHub Actions tự cấp, không cần thêm.

### 3. Chạy tay

Vào **Actions → darkscout → Run workflow**. Mặc định là chạy thử và chỉ in kết quả trong log. Bỏ chọn "Chỉ in kết quả" để gửi Telegram thật.

### 4. Lịch chạy

GitHub có thể khởi động lịch trễ vài tiếng, nên workflow hẹn 5 lượt từ 19:37 tới 23:37 UTC, tức 2:37 tới 6:37 sáng giờ Việt Nam. Lượt đầu tiên hoàn tất sẽ gửi tin, các lượt sau trong ngày tự bỏ qua và không gọi Claude. Tin gửi theo lịch không kêu chuông. Chạy tay từ 2 giờ sáng trở đi cũng tính là đã gửi trong ngày.

Đổi giờ ở dòng `cron` trong [`.github/workflows/darkscout.yml`](.github/workflows/darkscout.yml), nhớ trừ 7 tiếng.

Với repo public, GitHub tự tắt lịch nếu repo không có hoạt động trong 60 ngày. Nếu sáng nào không thấy tin, vào tab Actions kiểm tra và bật lại. Repo public cũng nghĩa là ai cũng xem được log và nhánh `state`, nhưng không xem được secrets.

## Tùy chỉnh

Mọi thứ nằm trong [`config.yaml`](config.yaml). Gõ sai tên mục thì chương trình báo lỗi ngay khi chạy.

- **Đổi chủ đề:** sửa `topics.priority` và `topics.exclude`. Từ khóa khớp nguyên từ, không phân biệt hoa thường. Tin chứa từ trong `exclude` bị loại ngay, trước khi tới Claude.
- **Thêm blog hoặc changelog:** thêm một dòng vào `sources.rss.feeds`, ví dụ `- {name: Tên blog, url: "https://example.com/feed.xml"}`.
- **Theo dõi bản phát hành của một repo:** thêm `owner/repo` vào `sources.rss.github_releases`. Bản alpha, beta, rc được bỏ qua.
- **Tắt một nguồn:** đặt `enabled: false` ở nguồn đó.
- **Đổi model, số tin, độ dài, giọng văn:** các mục `llm`, `limits` và `writing`.

### Thêm một loại nguồn mới

1. Tạo `src/darkscout/sources/ten_nguon.py` với một lớp có `name` và `fetch(http, now) -> list[Item]`. Có thể xem `hackernews.py` làm mẫu.
2. Thêm lớp cấu hình trong `config.py` và một mục trong `config.yaml`.
3. Thêm một dòng vào `sources/__init__.py`.

## Cách hoạt động

1. Lấy tin từ Hacker News, GitHub và RSS. Nguồn nào lỗi thì ghi log, các nguồn khác vẫn chạy.
2. Chuẩn hóa link, gộp tin trùng, bỏ tin đã gửi.
3. Chấm điểm bằng code: tốc độ tăng sao hoặc điểm, từ khóa, độ mới, số nơi cùng nhắc, có phải sản phẩm không.
4. Claude chấm độ phù hợp cho 30 tin đầu và loại tin đáng ngờ như mã độc, bản lậu.
5. Đọc trang gốc hoặc README của tin được chọn rồi viết nháp.
6. Gửi Telegram từng tin, chỉ đánh dấu đã gửi khi Telegram xác nhận.

Code kiểm tra lại mọi bản nháp: đúng định dạng, đủ ngắn, không viết như đã dùng thử, và mọi con số từ hai chữ số trở lên phải có trong trang gốc. Giá và giấy phép phải kèm câu trích có thật trong nguồn, nếu không sẽ ghi "chưa rõ". Sai thì thử lại một lần rồi bỏ tin đó. Các kiểm tra này giảm bịa đặt chứ không loại trừ hết, nên bạn vẫn cần đọc lại trước khi đăng.

Ngày không có tin nào đủ tốt thì bot không nhắn gì. Nếu lượt chạy bị lỗi, workflow báo thất bại trong tab Actions.

## Dữ liệu giữa các lần chạy

SQLite được lưu ở nhánh `state`, mỗi lần chạy ghi đè đúng một commit. Cách này không bị hết hạn như Actions cache (cache bị xóa sau 7 ngày không dùng). Đổi lại, workflow cần quyền ghi vào repo, và nếu Telegram đã nhận tin mà bước lưu DB thất bại thì lần sau có thể gửi trùng.

Bắt đầu lại từ đầu: xóa nhánh `state`. Các tin cũ khi đó có thể được gửi lại.

## Phát triển

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

Test không gọi mạng thật.
