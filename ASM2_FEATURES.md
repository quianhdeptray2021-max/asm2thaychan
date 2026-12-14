# ASM2 - Các chức năng đã thực hiện

Tài liệu này tóm tắt các phần hiện có trong project ASM2 để xem lại và giới thiệu bài.

## Tổng quan

- **13 chức năng chính** trong ứng dụng.
- **8 API endpoints**.
- **5 bảng cơ sở dữ liệu** có liên kết.
- Backend: FastAPI và SQLAlchemy.
- Giao diện: HTML, CSS và JavaScript.
- Mô hình phân loại: TF-IDF kết hợp Logistic Regression.

## 13 chức năng chính

1. **Hiển thị sản phẩm**: xem tên, loại, giá, mô tả và hình ảnh.
2. **Tạo đơn hàng**: chọn sản phẩm, nhập số lượng, tên khách hàng và ghi chú.
3. **Quản lý thông tin khách hàng khi đặt hàng**: tìm khách theo tên; nếu chưa có thì tạo khách hàng mới.
4. **Tính tổng tiền đơn hàng** từ giá sản phẩm và số lượng.
5. **Tự động phân loại mức ưu tiên** High, Medium hoặc Low từ tên sản phẩm và mô tả đơn hàng bằng mô hình ML.
6. **Xem danh sách đơn hàng** với mã đơn, khách hàng, sản phẩm, tổng tiền, mức ưu tiên và trạng thái.
7. **Tìm kiếm đơn hàng** theo mã đơn hoặc tên khách hàng.
8. **Lọc đơn hàng** theo High, Medium, Low hoặc xem tất cả.
9. **Phân trang danh sách đơn hàng**.
10. **Cập nhật trạng thái đơn hàng**: Pending, Processing, Completed hoặc Cancelled.
11. **Xóa đơn hàng**.
12. **Soạn email nền cho đơn High và xem email log**: lưu nội dung email thành công hoặc lý do thất bại, ví dụ chưa cấu hình OpenAI.
13. **Bảo vệ thao tác và kiểm tra tình trạng hệ thống**: API key bắt buộc cho tạo/cập nhật/xóa đơn và xem email log; health endpoint báo cáo trạng thái database, model và cấu hình.

## Mô hình học máy

- Dữ liệu huấn luyện đọc từ `orders_dataset.csv`.
- Pipeline gồm `TfidfVectorizer` và `LogisticRegression`.
- Chương trình train in accuracy và classification report, sau đó lưu mô hình vào `priority_model.pkl`.
- Các mô tả đơn hàng lặp lại được gom cùng nhóm khi chia train/test để hạn chế rò rỉ dữ liệu.
- Khi tạo đơn, backend dùng mô tả sản phẩm và ghi chú đơn hàng để dự đoán mức ưu tiên.

## Các bảng cơ sở dữ liệu

| Bảng | Dữ liệu chính |
|---|---|
| `customers` | Mã khách, tên, số điện thoại, địa chỉ |
| `products` | Mã sản phẩm, tên, danh mục, giá, mô tả, URL hình ảnh |
| `orders` | Mã đơn, khách hàng, tổng tiền, ngày đặt, trạng thái, mức ưu tiên, mô tả |
| `order_items` | Sản phẩm trong đơn, số lượng và giá tại thời điểm đặt |
| `order_logs` | Đơn liên quan, loại sự kiện, trạng thái, nội dung và thời gian ghi log |

Liên kết chính: một khách hàng có thể có nhiều đơn; một đơn có các dòng chi tiết trong `order_items`; mỗi dòng chi tiết tham chiếu sản phẩm; `order_logs` lưu các sự kiện email của đơn.

## API endpoints

| Method | Đường dẫn | Chức năng |
|---|---|---|
| GET | `/` | Trả về giao diện web |
| GET | `/api/health` | Kiểm tra database, model và cấu hình |
| GET | `/api/products` | Lấy danh sách sản phẩm |
| GET | `/api/orders` | Lấy danh sách đơn; hỗ trợ tìm kiếm, lọc và phân trang |
| POST | `/api/orders` | Tạo đơn và dự đoán mức ưu tiên |
| PUT | `/api/orders/{order_id}/status` | Cập nhật trạng thái đơn |
| GET | `/api/orders/{order_id}/logs` | Xem email log của đơn |
| DELETE | `/api/orders/{order_id}` | Xóa đơn |

## Dữ liệu mẫu

Lệnh `python seed_data.py` đọc dữ liệu từ CSV và nạp dữ liệu mẫu. Trong lần kiểm tra gần đây, script nạp **12 khách hàng, 8 sản phẩm và 1.200 đơn hàng** vào database tạm.

## Trạng thái kiểm thử

Đã kiểm tra trên database SQLite tạm: khởi động ứng dụng, trang chính, model, sản phẩm, danh sách đơn, tạo đơn, dự đoán ưu tiên, tìm kiếm, lọc, phân trang, cập nhật trạng thái, xóa đơn, API key và email log khi thiếu OpenAI key đều hoạt động theo mong đợi.

Chưa kiểm tra gửi email thật qua OpenAI và chưa deploy lên Vercel. Project đã có `vercel.json` và hướng dẫn deploy trong `README.md`; việc kết nối tài khoản, cấu hình secrets và deploy vẫn cần thực hiện.

## Giới thiệu ngắn khi báo cáo

> ASM2 của em là ứng dụng SmartOrder quản lý sản phẩm và đơn hàng. Ứng dụng có 13 chức năng chính, gồm tạo và quản lý đơn, tìm kiếm, lọc, phân trang, phân loại ưu tiên bằng TF-IDF và Logistic Regression, cùng với soạn email nền cho đơn ưu tiên cao. Database gồm 5 bảng có liên kết: customers, products, orders, order_items và order_logs. Backend viết bằng FastAPI, giao diện HTML/CSS/JavaScript; các thao tác thay đổi dữ liệu được bảo vệ bằng API key.
