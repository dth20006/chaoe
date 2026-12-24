# Chạy 24/7 miễn phí bằng GitHub Actions (không cần Visa)

Phương án này dùng **GitHub Actions** — miễn phí, không cần thẻ ngân hàng.
Mỗi giờ GitHub tự bật một máy ảo, chạy tool 1 vòng (quét thẻ → bình luận vài bài → tắt),
rồi tự lưu dữ liệu lại cho lần sau. Bạn không cần bật máy tính hay điện thoại.

---

## Bước 1 — Tạo tài khoản GitHub (nếu chưa có)

Vào https://github.com → **Sign up** → làm theo hướng dẫn (email + mật khẩu). Miễn phí.

---

## Bước 2 — Tạo repo mới (để **Private**)

1. Vào https://github.com/new
2. **Repository name**: `threads-auto`
3. Chọn **Private** (riêng tư) ← quan trọng, đừng chọn Public
4. Bấm **Create repository**

---

## Bước 3 — Đưa code lên repo

1. Giải nén file `threads-auto.zip` ra máy → được thư mục `threads-auto`.
2. Trên trang repo vừa tạo, bấm **uploading an existing file** (hoặc **Add file → Upload files**).
3. Kéo **toàn bộ nội dung** trong thư mục `threads-auto` (kéo cả thư mục `.github`, `app`, các file) vào khung.
   - Nếu trang không nhận thư mục `.github`: vào **Add file → Create new file**, gõ tên
     `.github/workflows/threads-auto.yml`, rồi dán nội dung file đó vào, bấm **Commit changes**.
4. Ô dưới cùng ghi gì cũng được (ví dụ `upload code`) → bấm **Commit changes**.

---

## Bước 4 — Cho phép workflow ghi dữ liệu trở lại repo

1. Vào repo → **Settings** → **Actions** → **General**
2. Mục **Workflow permissions** → chọn **Read and write permissions** → **Save**

(Làm bước này để tool lưu được tiến độ, tránh bình luận trùng bài cũ.)

---

## Bước 5 — Thêm Secrets (cấu hình tool)

Vào repo → **Settings** → **Secrets and variables** → **Actions** →
**New repository secret** → thêm từng cái dưới đây (Name = tên, Secret = giá trị):

| Name | Giá trị |
|---|---|
| `TA_SESSION_ID` | cookie `sessionid` của tài khoản Threads (cách lấy ở dưới) ← **bắt buộc** |
| `TA_COMMENTS` | các bình luận soạn sẵn, **mỗi dòng 1 câu** |
| `TA_TAGS` | các thẻ cần quét, **mỗi dòng 1 thẻ** (ví dụ `AIThreads`) |
| `TA_MAX_PER_SCAN` | (tuỳ chọn) số bình luận tối đa mỗi lần chạy — khuyên `1` |
| `TA_MAX_PER_HOUR` | (tuỳ chọn) giới hạn bình luận/giờ — khuyên `10` |
| `TA_MIN_DELAY` | (tuỳ chọn) nghỉ ngẫu nhiên tối thiểu, giây — khuyên `30` |
| `TA_MAX_DELAY` | (tuỳ chọn) nghỉ ngẫu nhiên tối đa, giây — khuyên `90` |

> Không cần nhập mật khẩu Threads. Dùng cookie ổn định hơn nhiều vì GitHub chạy trên
> máy ảo có IP khác nhau mỗi lần, đăng nhập bằng mật khẩu hay bị bắt xác minh 2FA.

### Cách lấy cookie `sessionid` (trên máy tính)

1. Mở Chrome/Edge → vào https://www.threads.com → đăng nhập tài khoản Threads.
2. Nhấn **F12** → chọn tab **Application / Ứng dụng**.
3. Cột trái: **Storage → Cookies → https://www.threads.com**
4. Tìm dòng tên là `sessionid` → bấm vào, copy ô **Value** (dãy dài, có `%3A` ở giữa).
5. Dán vào Secret `TA_SESSION_ID`.

Cookie này hết hạn khi bạn đăng xuất khỏi nick đó. Nếu log báo chưa đăng nhập được →
lấy lại cookie mới, sửa Secret.

> Nâng cao: nếu bạn muốn dán cả chuỗi cookie (`sessionid=...; csrftoken=...; ...`) thì
> dùng Secret tên `TA_COOKIE` thay cho `TA_SESSION_ID` — tool tự tách.
> Nếu tài khoản bật 2FA bằng app (Google Authenticator) và muốn dùng đăng nhập mật khẩu:
> thêm Secret `TA_USERNAME`, `TA_PASSWORD`, `TA_TOTP_SECRET` (khoá bí mật của app 2FA).

---

## Bước 6 — Chạy thử

1. Vào tab **Actions** của repo.
2. Nếu có nút xác nhận **I understand my workflows, go ahead and enable them** → bấm.
3. Chọn workflow **Threads Auto** ở cột trái → bấm **Run workflow** → **Run workflow**.
4. Đợi ~1–2 phút → bấm vào lần chạy vừa xong → xem phần **Summary** và **Run one cycle**.
   Log sẽ ghi: thấy bao nhiêu bài, đã bình luận bài nào, lỗi gì.

Sau lần đầu, tool **tự chạy mỗi giờ** (phút 23). Không cần làm gì thêm.

---

## Muốn chỉnh lịch chạy?

Mở file `.github/workflows/threads-auto.yml` trên GitHub → bấm nút **bút chì** (Edit):

```yaml
- cron: "23 * * * *"      # mỗi giờ (giờ UTC — chậm hơn giờ VN 7 tiếng)
```

- Mỗi 30 phút: `"*/30 * * * *"`
- Mỗi 2 giờ: `"23 */2 * * *"`
- Mỗi 3 giờ: `"23 */3 * * *"`

Sửa xong bấm **Commit changes**.

---

## Giới hạn miễn phí (quan trọng)

- Repo **Private**: GitHub cho **2000 phút/tháng**. Mỗi lần chạy ~2 phút, mỗi giờ 1 lần
  ≈ 1400–1500 phút/tháng → vừa khít. Nếu hết phút, giãn lịch ra mỗi 2–3 giờ.
- Repo **Public**: miễn phí **không giới hạn phút**, chạy dày hơn được — nhưng file dữ liệu
  (`data/threads.db`, gồm link bài đã quét + nội dung bình luận của bạn) sẽ nằm trong nhánh
  `state` công khai. Cookie thì KHÔNG bị ghi ra file khi bạn dùng `TA_SESSION_ID`.
- GitHub sẽ tự tắt lịch nếu repo 60 ngày không có hoạt động; tool có tự đẩy dữ liệu lên
  nhánh `state` mỗi lần chạy nên không bị tắt.

---

## Xử lý sự cố

| Log ghi | Nghĩa là | Cách xử lý |
|---|---|---|
| `Chưa đăng nhập được Threads` | cookie sai / hết hạn | lấy lại `sessionid`, sửa Secret |
| `Kho bình luận trống` | chưa có Secret `TA_COMMENTS` | thêm Secret, mỗi dòng 1 bình luận |
| `Bình luận thất bại ...` | giao diện Threads đổi, hoặc bị chặn | xem log chi tiết, giảm số bình luận/giờ |
| `Đã chạm giới hạn .../giờ` | chạm giới hạn an toàn | bình thường, vòng sau tự chạy tiếp |
| workflow báo lỗi ở bước **Lưu dữ liệu** | chưa bật quyền ghi | xem lại Bước 4 |

Khuyên dùng **nick phụ**, đừng dùng nick chính; để khoảng 10–15 bình luận/giờ là an toàn.
