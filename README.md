# NZ IT Jobs Dashboard

Crawl hằng ngày các tin tuyển dụng IT ở New Zealand (Adzuna API + Seek), đối chiếu nhà tuyển dụng với danh sách accredited employer của Immigration NZ (có thể xin visa work), rồi hiển thị trên một dashboard tĩnh (`index.html`) host bằng GitHub Pages.

Output: `data/jobs.json`, `data/employers.json` (cache tra cứu INZ 7 ngày) và `data/seen.json` (ngày thấy tin lần đầu/lần cuối, giữ 30 ngày), được GitHub Actions cập nhật và commit mỗi ngày lúc 07:00 giờ Việt Nam (`0 0 * * *` UTC).

## Nguồn dữ liệu

- **Adzuna API**: API chính thức, cần key miễn phí.
- **Seek**: lưu ý điều khoản của Seek cấm scraping. Ở đây chỉ crawl với lượng rất thấp; nếu không muốn dùng, xoá `ENABLE_SEEK: "1"` trong `.github/workflows/daily.yml`.
- **Accredited employer list** của Immigration NZ.

## Setup

1. Đăng ký key Adzuna miễn phí tại https://developer.adzuna.com
2. Repo: Settings → Secrets and variables → Actions → thêm `ADZUNA_APP_ID` và `ADZUNA_APP_KEY`.
3. Settings → Pages → Deploy from a branch → `main` / `(root)`.
4. Actions → "Daily crawl" → Run workflow để chạy lần đầu.

## Chạy local

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q
ENABLE_SEEK=1 .venv/bin/python -m crawler.run   # thêm ADZUNA_APP_ID / ADZUNA_APP_KEY nếu có
python3 -m http.server                           # mở http://localhost:8000
```

## Ý nghĩa trạng thái

Tên công ty được chuẩn hoá (bỏ dấu/macron, dấu câu, "Limited"/"Ltd"/"NZ"/"New Zealand") rồi so với kết quả tra cứu của Immigration NZ.

- ✅ **Accredited**: tên khớp chính xác với `employerName` trong danh sách, hoặc khớp chính xác `tradingName` khi tên dài từ 5 ký tự trở lên và có nhiều hơn một từ; công ty không phải recruiter; ngày hết hạn công nhận chưa qua.
- ⚠️ **Cần kiểm tra**, khi một trong các trường hợp sau xảy ra:
  - tên chỉ khớp một phần (cả cụm từ nằm trong tên kia, tối thiểu 4 ký tự);
  - tên ngắn (dưới 5 ký tự) hoặc chỉ một từ mà chỉ khớp `tradingName`;
  - tin do recruiter/agency đăng (có nhãn "Recruiter") và agency khớp danh sách;
  - công ty ẩn danh/không có tên ("Confidential", "Private Advertiser"...);
  - tra cứu INZ bị lỗi và không có kết quả cũ trong cache (nếu có kết quả cũ thì dùng lại kết quả đó);
  - công ty accredited nhưng ngày công nhận đã hết hạn (dashboard hiện "Hết hạn công nhận").
- ❌ **Không có trong danh sách**: INZ không trả về công ty nào khớp tên.

Lưu ý: tin của recruiter được tra theo tên agency, nên ✅/⚠️/❌ phản ánh agency chứ không phải công ty tuyển thật.

## Khi crawl lỗi

- Nếu không nguồn nào trả về tin, lượt chạy dừng với lỗi và giữ nguyên dữ liệu cũ.
- Khi một nguồn lỗi/không có tin, thiếu Adzuna key, hoặc phần lớn tra cứu INZ lỗi, dashboard hiện cảnh báo ở đầu trang.
- Nếu dữ liệu cũ hơn 36 giờ, dashboard hiện cảnh báo "Dữ liệu đã cũ".
