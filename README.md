# SmartOrder - ASM giai đoạn 2

Ứng dụng FastAPI quản lý đơn hàng, có tìm kiếm/lọc, đăng nhập và đặt lại mật khẩu qua Supabase Auth, dashboard biểu đồ, cùng mô hình TF-IDF + Logistic Regression để dự đoán mức ưu tiên và gợi ý xử lý đơn.

## Chạy local

1. Dùng Python 3.11 trở lên, mở terminal tại thư mục project:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

2. Tạo project Supabase. Trong Authentication, bật Email provider và tạo tài khoản đăng nhập cho người dùng. Ứng dụng không có public sign-up; tài khoản được quản lý trong Supabase.
3. Điền `.env` với `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` và `SUPABASE_AUTH_REDIRECT_URL`. Lấy publishable key trong Project Settings → API Keys; chỉ dùng key `sb_publishable_...`, không dùng secret/service-role key. Thêm URL reset (`http://127.0.0.1:8000/reset-password`) vào Supabase Auth → URL Configuration → Redirect URLs.
4. Nạp dữ liệu mẫu: `python seed_data.py`.
5. Chạy ứng dụng:

   ```powershell
   python -m uvicorn main:app --reload
   ```

6. Mở `http://127.0.0.1:8000`. Endpoint `/api/health` báo trạng thái database, model, email và cấu hình Supabase Auth.

## Kiểm thử

```powershell
python -m unittest discover -s tests -v
```

## Chức năng

- Xem sản phẩm và đơn hàng; tìm theo mã đơn/tên khách, lọc theo mức ưu tiên, trạng thái, sản phẩm và khoảng ngày; phân trang.
- Đăng nhập bằng Supabase Auth, đăng xuất, gửi email đặt lại mật khẩu và cập nhật mật khẩu theo liên kết khôi phục.
- Xem thống kê tổng đơn/doanh thu và biểu đồ mức ưu tiên, trạng thái, doanh thu theo tháng; có thể lọc thống kê theo ngày.
- Dự đoán High/Medium/Low khi tạo đơn hoặc thử trực tiếp trên trang; hiển thị độ tin cậy và gợi ý xử lý.
- Xem độ chính xác, precision, recall và F1 trên tập test. Các mô tả trùng lặp được gom vào cùng một split để giảm rò rỉ dữ liệu.
- Tạo, cập nhật, xóa đơn và xem email log. Đơn High được soạn email nền qua OpenAI nếu cấu hình `OPENAI_API_KEY`; ứng dụng chỉ lưu bản nháp/log, không tự gửi email thật.

## Triển khai Vercel + Supabase

1. Push riêng thư mục project này lên một repository GitHub mới. Đặt Root Directory của Vercel tại thư mục chứa `vercel.json`.
2. Tạo Supabase project. Lấy `DATABASE_URL` tại **Connect → Transaction pooler** (shared pooler, cổng `6543`) vì Vercel chạy serverless; thay phần mật khẩu mẫu bằng database password. Lấy `SUPABASE_URL` và `SUPABASE_PUBLISHABLE_KEY` trong **Project Settings → API Keys**. Đặt các giá trị này trong Vercel Environment Variables; không dùng `service_role`/secret key.
3. Sau lần deploy đầu tiên, đặt `SUPABASE_AUTH_REDIRECT_URL=https://<domain>/reset-password` trong Vercel. Trong Supabase Auth → URL Configuration, đặt Site URL là URL production của ứng dụng và cho phép cùng URL trong Redirect URLs.
4. Nạp dữ liệu mẫu một lần bằng `python seed_data.py` với `DATABASE_URL` production trong môi trường tin cậy. Không chạy seed script trên mỗi request.
5. Deploy trên Vercel, kiểm tra `/api/health`, trang đăng nhập và luồng khôi phục mật khẩu. Vercel/Supabase cần tài khoản và secrets do chủ tài khoản cấu hình; không commit `.env`, connection string hoặc service-role key.

Vercel filesystem không phù hợp để lưu dữ liệu lâu dài; dùng PostgreSQL/Supabase thay vì SQLite trên production.

## API chính

| Method | Đường dẫn | Chức năng |
|---|---|---|
| GET | `/api/health` | Trạng thái dịch vụ |
| POST | `/api/auth/login` | Đăng nhập |
| POST | `/api/auth/forgot-password` | Gửi email khôi phục |
| PUT | `/api/auth/password` | Cập nhật mật khẩu bằng recovery token |
| GET | `/api/products` | Danh sách sản phẩm |
| GET | `/api/orders` | Danh sách đơn và bộ lọc |
| GET | `/api/stats` | Số liệu thống kê |
| GET | `/api/model/evaluation` | Metrics tập test |
| POST | `/api/model/predict` | Dự đoán và gợi ý |
| POST/PUT/DELETE | `/api/orders...` | Quản lý đơn hàng |

Các endpoint đơn hàng, thống kê và model yêu cầu phiên đăng nhập hợp lệ.
