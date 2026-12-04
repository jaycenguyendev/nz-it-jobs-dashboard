# NZ IT Jobs Dashboard

Crawl hằng ngày các tin tuyển dụng IT ở New Zealand (Adzuna API + Seek), đối chiếu nhà tuyển dụng với danh sách accredited employer của Immigration NZ (có thể xin visa work), rồi hiển thị trên một dashboard tĩnh (`index.html`) host bằng GitHub Pages.

Output: `data/jobs.json` và `data/employers.json`, được GitHub Actions cập nhật và commit mỗi ngày lúc 07:00 giờ Việt Nam (`0 0 * * *` UTC).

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

- ✅ Nhà tuyển dụng nằm trong danh sách accredited employer.
- ⚠️ Chưa xác định được (tên không khớp chắc chắn hoặc thiếu dữ liệu).
- ❌ Không nằm trong danh sách.

Lưu ý: tin đăng bởi recruiter/agency thường hiện tên công ty môi giới, không phải công ty thuê thật, nên trạng thái có thể không phản ánh đúng nhà tuyển dụng cuối.
