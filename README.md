> **Lưu ý cho repo public:** GitHub Actions hiện chỉ kiểm tra cú pháp, không đăng nhập hoặc bình luận. Không đưa cookie, mật khẩu, OTP hay cơ sở dữ liệu lên GitHub. Xem [hướng dẫn GitHub Actions đã cập nhật](HUONG-DAN-GITHUB-ACTIONS.md).

# Threads Auto — quét bài theo thẻ & bình luận tự động

Tool chạy trên web (dashboard) + trình duyệt tự động:

- Đăng nhập **threads.com** bằng username / mật khẩu (có ô nhập mã 2FA nếu Threads hỏi).
- Quét bài đăng theo **thẻ / từ khoá** (ví dụ `AIThreads`, `AI THREADS`).
- **Xoay vòng** nhiều bình luận soạn sẵn, **khoảng cách ngẫu nhiên** giữa các bình luận.
- Giới hạn số bình luận mỗi vòng / mỗi giờ để tránh bị khóa.
- Chạy **24/7** trên máy chủ miễn phí.

---

## 1. Chạy 24/7 miễn phí — Oracle Cloud Always Free

Oracle cho **máy ảo miễn phí vĩnh viễn** (Always Free): 4 CPU ARM + 24GB RAM, chạy 24/7 thật, không tự trừ tiền.
Chỉ cần thẻ Visa/Mastercard để xác minh (Oracle tạm giữ ~1 USD rồi hoàn lại; không có phí).

### Bước 1 — Đăng ký
1. Vào https://www.oracle.com/cloud/free/ → **Start for free**.
2. Điền thông tin, chọn **Home Region** gần Việt Nam (Singapore / Nhật / Hàn) — chọn kỹ, sau này không đổi được.
3. Xác minh thẻ (miễn phí). Chờ email kích hoạt (vài phút tới vài giờ).

### Bước 2 — Tạo máy ảo
1. Vào **Menu → Compute → Instances → Create instance**.
2. **Image**: chọn **Canonical Ubuntu 22.04** (hoặc 24.04).
3. **Shape**: chọn **VM.Standard.A1.Flex** (ARM, Always Free) → 1 OCPU / 6 GB RAM là đủ; hoặc **VM.Standard.E2.1.Micro** (AMD Always Free, chỉ 1 GB RAM — vẫn chạy được nhưng hơi chật).
4. **Add SSH keys** → **Generate a key pair** → tải file private key về máy (dùng để SSH).
5. **Create**. Đợi vài phút, chép **Public IP address** của máy.

### Bước 3 — Mở cổng 8000
1. Vào trang chi tiết instance → bấm vào **Virtual Cloud Network** → **Security Lists** → **Default Security List** → **Add Ingress Rules**.
2. Điền: Source CIDR `0.0.0.0/0`, IP Protocol `TCP`, Destination Port Range `8000` → **Add Ingress Rule**.

### Bước 4 — Đưa code lên máy và cài đặt
Trên máy tính của bạn (thay `IP` và đường dẫn file key):

```bash
scp -i /đường/dẫn/key.pem -r threads-auto ubuntu@IP:~/threads-auto
ssh -i /đường/dẫn/key.pem ubuntu@IP
cd ~/threads-auto
bash deploy/install.sh
```

Script sẽ tự cài Python, Chromium, và tạo dịch vụ systemd chạy 24/7 (tự khởi động lại khi reboot).
Cuối script in ra **mật khẩu dashboard** và **địa chỉ** `http://IP:8000`.

### Bước 5 — Dùng dashboard
Mở `http://IP:8000` trên trình duyệt:

1. Đăng nhập bằng mật khẩu quản trị (in ra ở bước trên, hoặc xem lại: `cat ~/threads-auto/data/admin_password.txt`).
2. **Tài khoản Threads**: nhập username + mật khẩu → Lưu cài đặt.
3. **Thẻ / từ khoá**: mỗi dòng một thẻ (ví dụ `AIThreads`, `AI THREADS`).
4. **Kho bình luận**: mỗi dòng một nội dung bạn đã soạn sẵn → Lưu kho bình luận.
5. **Thời gian & giới hạn**: đặt khoảng nghỉ và giới hạn cho hợp lý.
6. Bấm **Bật hoạt động**. → Trạng thái chuyển sang "đang chạy" / "chờ vòng sau".
7. Nếu Threads hỏi mã 2FA, log sẽ báo → nhập mã vào ô **Xác minh 2FA** → Gửi mã.

Lệnh quản lý dịch vụ trên máy:

```bash
sudo systemctl status threads-auto     # xem trạng thái
sudo systemctl restart threads-auto    # khởi động lại
sudo journalctl -u threads-auto -f     # xem log trực tiếp
```

---

## 2. Cấu hình trong dashboard

| Mục | Ý nghĩa |
|---|---|
| username / password | tài khoản Threads dùng để đăng nhập trên trình duyệt của máy chủ |
| Thẻ / từ khoá | thẻ không dấu cách → tìm hashtag (`#AIThreads`); có dấu cách → tìm cụm từ (`AI THREADS`) |
| Kho bình luận | mỗi dòng 1 bình luận; tool xoay vòng đều (ưu tiên bình luận ít dùng nhất) |
| Nghỉ ngẫu nhiên min / max | thời gian chờ ngẫu nhiên giữa 2 bình luận (giây) |
| Giữa 2 vòng quét | sau khi xong 1 vòng, nghỉ bao lâu rồi quét lại (giây) |
| Bình luận tối đa mỗi vòng / mỗi giờ | giới hạn an toàn |
| Hiển thị trình duyệt | "Ẩn" = chạy nền; "Hiện cửa sổ" chỉ hữu ích khi debug |

Khuyến nghị để tránh bị chặn: dùng tài khoản phụ (không dùng nick chính), giới hạn ~10–15 bình luận/giờ, nghỉ ngẫu nhiên 60–240 giây, nội dung bình luận đa dạng.

---

## 3. Nếu không có thẻ Visa/Mastercard

- **Điện thoại Android cũ** (cắm sạc, để trong góc): cài Termux + chạy tool (tương tự máy Linux). Cần một cái điện thoại bất kỳ có RAM ≥ 2GB.
- **GitHub Actions** (miễn phí, không cần thẻ): chạy theo nhịp cron (mỗi giờ 1 vòng), tự lưu cookie + dữ liệu giữa các lần chạy. Làm sẵn rồi — xem hướng dẫn từng bước trong **[HUONG-DAN-GITHUB-ACTIONS.md](HUONG-DAN-GITHUB-ACTIONS.md)**.

---

## 4. Lưu ý kỹ thuật

- Tool dùng trình duyệt Chromium thật (Playwright) trên máy chủ → cần ~1 GB RAM.
- Giao diện Threads có thể thay đổi; nếu log báo lỗi tìm nút Reply / Post, cần chỉnh selector trong `app/threads_bot.py`.
- Dashboard dùng HTTP thường (không có HTTPS). Nên đặt `ADMIN_PASSWORD` mạnh trong `deploy/threads-auto.service` hoặc chỉ mở cổng cho IP của bạn.
- Lần đăng nhập đầu tiên Threads có thể yêu cầu xác minh (Email/SMS/2FA) — nhập mã ở ô 2FA trong dashboard.
- Dữ liệu (DB bài đã quét, comment đã dùng, profile trình duyệt) nằm ở `data/` — không xóa nếu muốn giữ lịch sử.

---

## 5. Chạy thử ở máy local (tuỳ chọn)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
playwright install chromium --with-deps
python run.py
# mở http://localhost:8000
```

Chạy một vòng duy nhất (dùng cho cron):

```bash
python run_once.py
# hoặc truyền cấu hình qua biến môi trường:
TA_USERNAME=... TA_PASSWORD=... TA_TAGS="AIThreads" TA_COMMENTS="câu 1
câu 2" python run_once.py
```
