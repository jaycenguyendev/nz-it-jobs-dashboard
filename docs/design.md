# NZ IT Jobs × Accredited Employer — Dashboard

## Mục đích
Mỗi sáng biết **công ty nào ở New Zealand đang tuyển vị trí IT** và **công ty đó có phải accredited employer (AEWV) không**, để ứng tuyển đúng nơi có thể bảo lãnh visa.

## Goals
- Lấy tin tuyển IT ở NZ hằng ngày từ **Adzuna API** và **Seek**.
- Đối chiếu tên công ty với danh sách accredited employer của INZ.
- Dashboard: danh sách tin, lọc "chỉ accredited", tìm kiếm, link tới tin gốc, đánh dấu tin mới hôm nay.

## Non-goals
- Không crawl toàn bộ danh sách accredited employer của INZ (chỉ tra tên công ty xuất hiện trong tin tuyển).
- Không tự nộp đơn, không gửi thông báo (có thể thêm sau).
- Không crawl LinkedIn (bắt buộc đăng nhập, chặn rất gắt).

## Anti-goals
- Không được gây tải lớn cho INZ hay Seek: mỗi tên công ty chỉ tra INZ 1 lần rồi cache; Seek chỉ vài trang/ngày, có delay.
- Không báo sai "accredited" khi tên chỉ khớp lỏng — khớp không chắc thì đánh dấu "cần kiểm tra".

## Ràng buộc
- Seek cấm scrape trong điều khoản sử dụng → module Seek là tùy chọn, có thể tắt bằng 1 biến; có thể hỏng khi Seek đổi trang. Người dùng chấp nhận rủi ro này.
- Adzuna cần `app_id` / `app_key` miễn phí — người dùng tự đăng ký tại developer.adzuna.com.
- Chạy miễn phí, không server riêng.

## Approaches đã cân nhắc
| | Nguồn | Đánh đổi | Chọn |
|---|---|---|---|
| A | Adzuna API (category `it-jobs`, country `nz`) | Hợp lệ, ổn định; không đủ 100% tin | ✅ |
| B | Career page từng công ty (Greenhouse/Lever) | Chính xác nhưng không phát hiện công ty mới | ❌ (để sau) |
| C | Seek (API JSON nội bộ của trang tìm kiếm, nhóm "Information & Communication Technology") | Đầy đủ nhất; vi phạm ToS, dễ vỡ | ✅ theo lựa chọn của người dùng, low-volume |

## Thiết kế
- **Ngôn ngữ:** Python 3.12, chỉ dùng `requests` (quyết định của Claude).
- **Lịch chạy:** GitHub Actions cron mỗi ngày 7:00 sáng giờ Việt Nam (00:00 UTC); commit dữ liệu mới vào repo.
- **Hosting dashboard:** GitHub Pages, trang tĩnh `index.html` đọc `data/jobs.json`.
- **Luồng:**
  1. `fetch_adzuna.py` → tin IT NZ (tối đa ~10 trang × 50 tin).
  2. `fetch_seek.py` → tin nhóm ICT NZ (tối đa ~5 trang, delay 2s), bật/tắt bằng `ENABLE_SEEK`.
  3. Gộp, bỏ trùng (công ty + tiêu đề).
  4. Chuẩn hóa tên công ty (bỏ "Limited/Ltd/NZ/New Zealand", chữ thường) → tra INZ `POST /list-api/getAPIResults/` (`query`, `collection=2`, `page=1`), delay 1s.
  5. Cache kết quả INZ trong `data/employers.json`, tái kiểm tra sau 7 ngày.
  6. Khớp: `exact` (tên chuẩn hóa trùng employerName/tradingName) → ✅; `partial` → ⚠️ cần kiểm tra; không có → ❌.
  7. Ghi `data/jobs.json` (tin còn hiệu lực + `first_seen`).
- **Dashboard:** bảng tin (tiêu đề, công ty, địa điểm, lương nếu có, nguồn, trạng thái accredited, hạn công nhận, ngày thấy lần đầu); bộ lọc: chỉ ✅, nguồn, thành phố; ô tìm kiếm; thẻ tổng: tổng tin / tin ở công ty accredited / tin mới hôm nay. Chạy được cả trên điện thoại.
- **Recruiter:** tin do công ty tuyển dụng trung gian đăng sẽ tra INZ theo tên recruiter → thường ❌/⚠️; ghi chú trên dashboard.

## Phần để builder tự quyết
- Cấu trúc file, test, cách parse chi tiết Seek, giao diện cụ thể.
