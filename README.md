# SmartOrder - Assignment giai đoạn 2

Ứng dụng tiếp nối module 1: trưng bày sản phẩm, quản lý đơn hàng trên FastAPI và SQLAlchemy; Logistic Regression phân loại `High/Medium/Low` từ mô tả bằng TF-IDF; BackgroundTasks dùng OpenAI bất đồng bộ để soạn email cho đơn `High` và lưu kết quả/lỗi vào `order_logs`. Tập mẫu có các mô tả tổng hợp lặp lại, nên bước chia train/test gom các mô tả giống nhau để tránh rò rỉ giữa hai tập.

## Chạy local

1. Dùng Python 3.11 trở lên, mở terminal tại thư mục này và chạy:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

2. Sửa `.env`, đặt `API_KEY` của riêng bạn. Có thể để trống `OPENAI_API_KEY` khi chỉ chạy quản lý đơn hàng; email sẽ ghi trạng thái lỗi cấu hình vào log.
3. Train model: `python train_model.py`
4. Nạp dữ liệu mẫu vào SQLite: `python seed_data.py`
5. Chạy web: `python -m uvicorn main:app --reload`
6. Mở `http://127.0.0.1:8000`; `/api/health` cho biết model, database và OpenAI đã sẵn sàng chưa.

Các thao tác tạo/cập nhật/xóa và xem email log yêu cầu `X-API-Key`. Giao diện sẽ hỏi API key khi thực hiện thao tác đó.

## Triển khai Vercel + Supabase

1. Tạo project Supabase và lấy **Session pooler** connection string (port `6543`). Đặt `DATABASE_URL` trong Vercel; dùng URL dạng `postgresql://...` với `sslmode=require`, không đưa chuỗi này vào mã nguồn.
2. Đẩy toàn bộ thư mục `asmGD02thaychan` lên repository Git của bạn, gồm `priority_model.pkl` sau khi chạy `python train_model.py`.
3. Import repository vào Vercel, chọn Python project, đặt Root Directory là `asmGD02thaychan`.
4. Trong Vercel → Settings → Environment Variables, cấu hình `DATABASE_URL`, `API_KEY` (chuỗi ngẫu nhiên dài), `OPENAI_API_KEY`; có thể đặt thêm `OPENAI_MODEL=gpt-4o-mini`.
5. Deploy. Schema được tạo tự động khi ứng dụng khởi động. Nạp dữ liệu mẫu **một lần** bằng cách chạy `python seed_data.py` với `DATABASE_URL` của Supabase trong môi trường tin cậy; không chạy script này trên mỗi request.
6. Kiểm tra `/api/health` và mở đường dẫn `.vercel.app`.

Không commit `.env`, API key hoặc connection string. Vercel/Supabase cần tài khoản và khóa do chủ tài khoản cung cấp; các bước trên giúp triển khai mà không nhúng bí mật vào mã.

## API chính

- `GET /api/products`, `GET /api/orders`: đọc sản phẩm/đơn hàng; lọc đơn theo `priority`, tìm theo mã hoặc tên khách.
- `POST /api/orders`: truyền `customer_name`, `product_id`, `quantity` và ghi chú tùy chọn `product_description`; hệ thống tự dự đoán priority.
- `PUT /api/orders/{order_id}/status`, `DELETE /api/orders/{order_id}`.
- `GET /api/orders/{order_id}/logs`: xem bản nháp email hoặc lỗi OpenAI.
- Các thao tác ghi và xem log cần header `X-API-Key`.
