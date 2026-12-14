# ASM2 - Chức năng SmartOrder

## Yêu cầu và chức năng

- **Xem thông tin:** sản phẩm và đơn hàng; chi tiết khách, sản phẩm, giá, ngày đặt, mức ưu tiên và trạng thái.
- **Tìm kiếm/lọc:** tìm theo mã đơn hoặc tên khách; lọc mức ưu tiên, trạng thái, sản phẩm và khoảng ngày; có phân trang.
- **Đăng nhập/quên mật khẩu:** Supabase Auth xử lý đăng nhập, xác thực phiên, làm mới token và gửi email khôi phục. Không lưu mật khẩu trong database ứng dụng; tài khoản được tạo/quản lý trong Supabase.
- **Thống kê/biểu đồ:** tổng số đơn, doanh thu, phân bố mức ưu tiên/trạng thái và doanh thu theo tháng; lọc ngày cho thống kê.
- **Dự đoán/đánh giá/gợi ý:** TF-IDF + Logistic Regression dự đoán High/Medium/Low; giao diện hiển thị độ tin cậy, gợi ý thao tác và metrics trên tập test.
- **Triển khai online:** cấu hình Vercel và PostgreSQL/Supabase theo README; Vercel dùng Transaction pooler cho database; email khôi phục mật khẩu cần cho phép URL callback production trong Supabase Auth.

## Mô hình học máy

- Dữ liệu huấn luyện: `orders_dataset.csv`.
- Pipeline: `TfidfVectorizer` và `LogisticRegression`.
- Đánh giá: Accuracy, precision, recall và F1 trên split `StratifiedGroupKFold`; các mô tả giống nhau được giữ cùng một nhóm để hạn chế rò rỉ.
- Khi tạo đơn, mô hình dùng tên sản phẩm kết hợp mô tả/ghi chú. Ứng dụng trả về nhãn dự đoán, xác suất theo từng lớp và gợi ý xử lý theo mức ưu tiên.
- Accuracy từng đo được trên tập test mẫu là **100% (240 mẫu)**. Đây là kết quả trên dữ liệu tổng hợp, không đảm bảo độ chính xác tương tự dữ liệu thực tế.

## Database

Ứng dụng dùng 5 bảng SQLAlchemy: `customers`, `products`, `orders`, `order_items` và `order_logs`. Tài khoản đăng nhập được quản lý riêng bởi Supabase Auth.

## API chính

| Method | Đường dẫn | Chức năng |
|---|---|---|
| GET | `/` | Giao diện đăng nhập và ứng dụng |
| GET | `/forgot-password`, `/reset-password` | Trang khôi phục/cập nhật mật khẩu |
| POST | `/api/auth/login` | Đăng nhập qua Supabase Auth |
| POST | `/api/auth/forgot-password` | Gửi email khôi phục |
| PUT | `/api/auth/password` | Cập nhật mật khẩu bằng recovery token |
| GET | `/api/health` | Kiểm tra database, model và cấu hình |
| GET | `/api/products` | Lấy danh sách sản phẩm |
| GET | `/api/orders` | Tìm, lọc và phân trang đơn hàng |
| GET | `/api/stats` | Thống kê theo khoảng ngày |
| GET | `/api/model/evaluation` | Metrics đánh giá mô hình |
| POST | `/api/model/predict` | Dự đoán ưu tiên và gợi ý |
| POST | `/api/orders` | Tạo đơn và dự đoán ưu tiên |
| PUT | `/api/orders/{order_id}/status` | Cập nhật trạng thái |
| GET | `/api/orders/{order_id}/logs` | Xem log soạn email |
| DELETE | `/api/orders/{order_id}` | Xóa đơn |

Các API quản lý đơn, thống kê và model yêu cầu phiên đăng nhập hợp lệ. Không commit `.env` hay thông tin kết nối.
