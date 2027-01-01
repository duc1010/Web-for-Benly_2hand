> **Bản mới nhất V4.9.6:** xem [README-V49.md](README-V49.md). Các phần mô tả V4.1–V4.6 bên dưới là lịch sử; COD đã bỏ và thời gian giữ QR mới là 2 phút.

# BENLY V4.6 — nâng cấp từ V3.9
Nhánh thử nghiệm develop/v4-commerce. Không merge main, không tự deploy. Các migration chỉ thêm bảng/cột; không xóa hoặc seed lại sản phẩm. Giữ nguyên project Compose benly_v3 và các volume db_data, media_data, ollama_data.

## Trước khi cập nhật
Chạy trong thư mục Docker hiện tại; xác minh project bằng docker compose ls. Sao lưu DB và media, lưu ngoài máy chủ. PowerShell (Windows):
```powershell
docker compose -p benly_v3 exec -T db pg_dump -U benly -d benly -Fc -f /tmp/benly-before-v4.dump
docker compose -p benly_v3 cp db:/tmp/benly-before-v4.dump ./benly-before-v4.dump
docker compose -p benly_v3 exec -T web tar -czf /tmp/benly-media.tar.gz -C /data media
docker compose -p benly_v3 cp web:/tmp/benly-media.tar.gz ./benly-media.tar.gz
```
Không chạy down -v, volume rm hoặc docker system prune --volumes. Kiểm tra bản sao bằng pg_restore --list và thử khôi phục vào database riêng. Đừng ghi đè .env hiện tại; thêm biến mới từ .env.example. Chỉ nâng cấp tại môi trường thử nghiệm trước. Sau đó build bằng docker compose -p benly_v3 up -d --build (thêm --profile ai nếu đã dùng Ollama). Kiểm tra /api/health, đối chiếu số lượng trạng thái sản phẩm, ảnh, đơn cũ. Quay lại nhánh cũ và build lại nếu cần (cột bổ sung vẫn còn).
## V4.1–4.6
1. Mobile, hàng nổi bật >300000 VND, chỉ còn hàng; danh sách tăng dần 36.
2. Đăng ký email/mật khẩu, session cookie, một địa chỉ giao hàng 2 cấp, số điện thoại. Chưa có xác minh email, quên mật khẩu.
3. COD, payOS QR ký HMAC, ghi nhận webhook, khóa hàng đồng thời, giữ QR 30 phút. Ví nội bộ mặc định tắt. Trước khi bật ví phải xác nhận tính hợp pháp của mô hình, cơ chế hoàn tiền, đối soát và điều khoản. Không coi ví này là ví điện tử có giấy phép. Thanh toán trễ/sai tiền vào review; admin đối chiếu nhà cung cấp và xử lý thủ công, không tự trả tiền. Không dùng môi trường thật để test.
4. GHN địa chỉ mới, báo phí, tạo vận đơn sau xác nhận COD hoặc thanh toán thành công, polling định kỳ. Kích hoạt GHN_ENABLED sau staging. Cấu hình kích thước và cân nặng kiện theo nghiệp vụ; hiện dùng ước lượng mỗi món, chưa có cân nặng riêng. Nếu chưa bật GHN, dùng BENLY_FLAT_SHIPPING_FEE do chủ shop xác định; không có mã vận đơn giả.
5. Vertex AI virtual-try-on-001, tùy chọn, tối đa 3 lượt/tài khoản/ngày, cần tài khoản và đồng ý xử lý ảnh; không lưu ảnh khách vào DB. Cần thiết lập chính sách lưu dữ liệu phía nhà cung cấp. Không tư vấn kích cỡ AI. Ollama phân loại quản trị giữ nguyên.
6. Admin xem đơn, mã vận đơn, số dư tổng và trạng thái payOS. Hạn chế auth, bảo vệ media chưa công khai, hướng dẫn sao lưu.

## Tích hợp
- PAYOS_CLIENT_ID, PAYOS_API_KEY, PAYOS_CHECKSUM_KEY, BENLY_PUBLIC_URL=https://ten-mien; webhook POST /api/v4/payos/webhook. Đăng ký webhook trong payOS, thử chữ ký, số tiền, gửi lặp, thanh toán muộn, hủy, kết nối bị gián đoạn.
- GHN_TOKEN, GHN_SHOP_ID, GHN_BASE=https://dev-online-gateway.ghn.vn/shiip/public-api trên staging; cấu hình GHN_PARCEL_WEIGHT (g), LENGTH/WIDTH/HEIGHT (cm), xác nhận địa chỉ lấy hàng trên GHN. Sau khi test mới chuyển production. Mã vận đơn có thể chờ worker 30 giây hoặc retry sau lỗi; COD cần admin xác nhận.
- GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_REGION, quyền Vertex AI và thông tin xác thực ứng dụng; mount credential read-only qua compose override hoặc dùng workload identity. Tuyệt đối không để key JSON trong repo. BENLY_VTO_ENABLED=true sau khi kiểm tra chi phí.
- BENLY_SECURE_COOKIE=true và BENLY_PUBLIC_URL chính xác tại HTTPS. Giữ backend bind localhost, dùng reverse proxy HTTPS giới hạn body (15 MB cho try-on), giới hạn request rate tổng, giới hạn admin theo IP/VPN, chỉ trust proxy do mình quản lý. Dùng VPS hoạt động liên tục, cảnh báo uptime, disk, database, webhook, chi phí AI; backup định kỳ mã hóa và thử restore. Đổi toàn bộ mật khẩu/token đã xuất hiện trong ảnh/chat. Không commit .env.
- Tài liệu: https://payos.vn/docs/api/ ; https://developer.ghn.dev/vi/docs/order/create ; https://developer.ghn.dev/vi/docs/order/calculate-fee ; https://docs.cloud.google.com/gemini/platform/models/capabilities/generate-virtual-try-on-images

## Kiểm thử trước mở bán
- Mobile iPhone/Android 360–430px, menu, giỏ, form, ảnh, không cuộn ngang.
- Đăng ký, đăng nhập, đăng xuất, truy cập trái phép, địa chỉ sai, số điện thoại sai.
- Hai khách mua cùng món; checkout sai giá, QR lặp webhook, sai chữ ký, trễ, ví thiếu số dư.
- GHN staging báo phí đúng, tạo đơn lặp không tạo vận đơn thứ hai, theo dõi trạng thái.
- VTO thử ảnh được phép, ảnh quá lớn, xóa ảnh, quota, lỗi AI; không đưa ra tư vấn size.
- Admin phân quyền và ảnh ẩn, nhập/sync Instagram không ghi đè trạng thái giữ hàng, so sánh sản phẩm và media trước/sau.
Chưa đủ điều kiện production nếu chưa chạy tất cả test tích hợp; không bật tiền thật hoặc tạo vận đơn thật chỉ để kiểm thử.

Chạy test helper không tạo giao dịch: `docker compose -p benly_v3 exec web python -m unittest discover -s tests -p test_commerce_v4.py`. Các test này không thay thế kiểm thử DB và API staging.

## V4.7 — giao diện và thanh toán trước
- Cửa hàng dùng nền sáng trơn, thanh điều hướng ngang, sản phẩm nổi bật đan xen còn hàng và SOLD (giá >300.000đ). Không sửa dữ liệu sản phẩm.
- Bỏ COD khỏi checkout và từ chối endpoint đặt hàng COD cũ. GHN chỉ tạo vận đơn cho đơn QR/ví đã paid, cod_amount=0. Đơn COD cũ chỉ có thể hủy; không tự đổi hoặc xóa dữ liệu cũ.
- Hiện báo giá tiền hàng + phí giao trước khi trả tiền; nếu payOS chưa cấu hình thì khóa nút mua và thông báo. Link thanh toán do payOS cung cấp; không tạo QR giả. Public URL vẫn cần HTTPS, tên miền/proxy, webhook, GHN và kiểm thử trước mở bán.

## V4.8 — bố cục dễ mua hàng
- Giữ nguyên nền denim và canvas, không sửa tài sản ảnh hoặc dữ liệu. Không còn mục/trang Đã bán riêng; liên kết cũ #sold chuyển tới cửa hàng còn hàng. Các thẻ đã bán vẫn hiện trong mục nổi bật, chi tiết và yêu thích; không cho mua.
- Mục nổi bật giá trên 300.000đ, chọn theo giá cao nhất, giữ tối đa một phần ba mỗi trạng thái nếu đủ, sau đó bổ sung món giá cao; sắp giá giảm dần. 18 thẻ ban đầu desktop, 12 trên mobile, có nút thêm 12.
- Cửa hàng có banner nhỏ, thanh tìm kiếm, sắp xếp, loại áo/quần, số kết quả và bộ lọc chi tiết đóng mặc định. Lưới 6/5/4/3/2 cột theo độ rộng màn hình.

## V4.8.1 — lọc theo tình trạng và loại sản phẩm
- Bộ lọc trạng thái Tất cả / Còn hàng / Đã bán, độc lập với loại Tất cả / Áo / Quần. Mặc định Còn hàng, trong Tất cả ưu tiên hàng còn mua được nếu đang sắp xếp mặc định; khi chọn giá thì sắp xếp theo giá trên toàn bộ kết quả. Nhãn Đã bán vẫn hiện, không cho thêm giỏ. Không mở lại menu Đã bán riêng. Phân loại áo/quần ưu tiên số đo, sau đó từ khóa rõ ràng trong tên/danh mục; không đoán món mơ hồ.
