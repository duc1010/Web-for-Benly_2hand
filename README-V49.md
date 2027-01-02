# BENLY V4.9.1–V4.9.6 — chuẩn bị mở bán

Nhánh develop/v4-commerce. Không chạy seed/reimport, không xóa volume. Nền denim/canvas, ảnh hero, ảnh sản phẩm và bảng products hiện có giữ nguyên. Các migration chỉ thêm cột/bảng/index và sao chép địa chỉ mặc định vào sổ địa chỉ. Không merge main. Không tự bật tiền thật.

## V4.9.1 — 120 giây độc quyền
- Khi backend chấp nhận checkout (đúng địa chỉ, giá và tồn kho), khóa row sản phẩm theo thứ tự ID bằng FOR UPDATE trong transaction. Chỉ giỏ hàng không giữ tồn kho. Mỗi tài khoản chỉ có một đơn QR đang xử lý; tối đa ba phiên bỏ thanh toán trong 15 phút trước khi tạm giới hạn.
- Lưu reserve_until = thời điểm khóa hàng + 120 giây, truyền expiredAt vào payOS. Chữ ký tạo link dùng đúng năm trường theo tài liệu payOS. Giới hạn trạng thái từ DB, không dựa vào đồng hồ của trình duyệt.
- /api/stock chỉ trả ID, trạng thái và hạn giữ hàng, không trả người mua hoặc mã đơn. Khách khác thấy tag “Đợi người khác thanh toán · mm:ss”, countdown mỗi giây, đồng bộ tồn kho mỗi 3 giây (nếu mạng hoạt động). Nút thêm giỏ bị khóa. Mục nổi bật, cửa hàng, chi tiết vẫn thấy ảnh món đang giữ.
- Khi hết hạn 2 phút thì QR không còn được tiếp tục trên BENLY. Worker kiểm tra GET/cancel link payOS; chỉ mở bán khi đã xác minh hết hạn/hủy và tiền thực nhận = 0 hoặc chưa hề gửi yêu cầu tạo link. Nếu có tiền, xác nhận đúng đơn còn giữ hoặc đưa vào đối soát; nếu API tạm lỗi hiển thị “Đang đối soát thanh toán”, không mở bán mù. Do network, thời điểm mở bán lại có thể chậm hơn 120 giây; cố ý chọn an toàn tiền và tồn kho. Giao dịch đã đến sau khi món được giải phóng không được tác động đến đơn mới.
- Webhook xác thực HMAC và đối soát qua API payOS; ghi nhận tham chiếu giao dịch, không tin redirect từ trình duyệt. Cần kiểm thử đặc biệt với thanh toán đúng hạn, chuyển thiếu/thừa/muộn, link bị hủy và webhook lặp. Không coi mã QR giả hoặc ảnh biên lai là thanh toán.
- Các đơn QR cũ giữ deadline đã lưu (không tự cắt ngắn/hủy khi nâng cấp).

## V4.9.2 — GHN
- Chỉ tạo vận đơn sau paid + confirmed, cod_amount=0. Mã client_order_code là UUID đơn, retry tra cứu theo mã shop. Kiểm tra cấu hình trọng lượng (g), kích thước (cm), shop lấy hàng, phí và vùng giao trên staging. Service type 2 giới hạn kiện 20kg; ước lượng, không phải cân thực tế.
- Admin đánh dấu đóng gói, yêu cầu đồng bộ, in nhãn GHN A5 qua token ngắn hạn. Theo dõi trạng thái, chênh lệch phí, lỗi. Khách xem mã vận đơn, liên kết GHN và trạng thái tiếng Việt. Không tự mở bán sản phẩm đã giao hoặc hoàn về; phải đối chiếu hàng vật lý.
- GHN_REQUIRED_NOTE mặc định giữ chính sách cũ KHONGCHOXEMHANG. Chủ shop xác định chính sách thực tế trước mở bán. Không tạo vận đơn thật để test.

## V4.9.3 — tài khoản
- Email verify/reset dùng token ngẫu nhiên lưu hash, một lần, 15 phút; reset thu hồi session. SMTP outbox gửi email xác thực, đổi mật khẩu, biên nhận thanh toán và mã vận đơn cho email đã xác thực; lỗi có retry. Nếu chưa cấu hình SMTP, chưa gửi email. BENLY_REQUIRE_VERIFIED_EMAIL mặc định false cho local; bắt buộc true khi bán production.
- Lịch sử đơn hiển thị mặt hàng, địa chỉ đã chốt, phí, thanh toán, thời hạn, nút tiếp tục/hủy phiên, theo dõi GHN. Trở về từ payOS hiển thị dữ liệu server, không tin URL.
- V4.9.6 sổ nhiều địa chỉ, giữ mặc định hiện tại. Lưu địa chỉ 2 cấp từ GHN; chọn địa chỉ cũ trước checkout.

## V4.9.4 — admin
- Xem giao dịch nhận/chưa nhận/đối soát/hết hạn/hoàn tiền, tiền dự kiến và thực nhận; đối soát payOS chủ động; nhật ký giao dịch và hành động.
- Ghi nhận đã hoàn tiền chỉ SAU khi chủ shop thực sự hoàn tại ngân hàng, nhập mã giao dịch và bằng chứng; hệ thống không tự chuyển tiền. Không tự restock đồ đã SOLD. Chỉ xác nhận không nhận tiền nếu đã kiểm tra link hết hạn/hủy, ngân hàng không nhận tiền và không có webhook nhận tiền; tuyệt đối không dùng để bỏ qua xác minh.
- Ví nội bộ mặc định tắt. Cần nghiệp vụ riêng cho lưu số dư, bảo vệ tiền khách, hoàn tiền và nghĩa vụ pháp lý trước khi bật.

## V4.9.5 — mobile, privacy, production
- Giữ UI denim, các breakpoint cũ, làm tag giữ hàng và biên nhận dễ dùng trên mobile; không xóa tag SOLD. Tối ưu gzip, stock polling gọn, cache địa chỉ 5 phút. Không trả caption Instagram thô/media metadata ra public (dữ liệu trong DB/Admin không thay đổi). Vẫn cần đo tốc độ trên dữ liệu thật và test Safari iPhone.
- Production: HTTPS, secure cookie, allowlist IP admin, hạn chế Host, CSP, giới hạn body và rate limit. Cấu hình cho reverse proxy đáng tin cậy. Không mở PostgreSQL/Ollama ra Internet. BENLY_CHECKOUT_ENABLED mặc định false ở production nếu chưa đặt; webhook vẫn hoạt động. Tắt API docs production.
- Bật production checkout chỉ sau payOS, GHN, SMTP và email verified được cấu hình; còn cần chủ shop tự duyệt chính sách, test và xác minh các dịch vụ. AI thử đồ tùy chọn mặc định tắt, không có tư vấn kích cỡ.
- Admin /api/admin/readiness trả trạng thái cấu hình, không trả key. Không phải chứng nhận kiểm thử API live.

## V4.9.6 — kiểm thử
- Test Python helper/route, JS DOM harness, ba test PostgreSQL cô lập (hai khách mua một món, hết hạn, late payment, webhook lặp, outage).
- Database test phải có POSTGRES_DB=benly_test và BENLY_TEST_DATABASE=1; tuyệt đối không dùng DB thật. CI dùng PostgreSQL 16 riêng và fake payOS, không tạo tiền/vận đơn thật. Chỉ đánh dấu đạt khi workflow xanh.
- Kiểm tra thủ công iPhone/Android, GHN staging, SMTP, payOS với tài khoản thử nghiệm riêng do chủ shop phê duyệt, mất kết nối, backup/restore. CI mô phỏng không thay thế thử nghiệm dịch vụ thực tế.

## Cập nhật Windows đang dùng Docker
1. Mở PowerShell, vào D:\BENLY_V3. Kiểm tra git status, git branch --show-current, docker compose ls; đúng develop/v4-commerce và project benly_v3.
2. Giữ .env, volume db_data/media_data/ollama_data. Sao lưu DB + media và kiểm tra có thể restore. Nếu compose.yaml có thay đổi GPU Ollama, chỉ stash compose.yaml, không stash/xóa toàn bộ thư mục. Sau pull, apply stash; nếu conflict, dừng để xử lý.
3. git pull --ff-only origin develop/v4-commerce
4. docker compose -p benly_v3 --profile ai up -d --build
5. docker compose -p benly_v3 ps; mở http://localhost:8001 và http://localhost:8001/admin. Ctrl+F5 để tải JS mới.
6. So sánh thống kê số sản phẩm, ảnh, hàng đã bán, hàng còn và dữ liệu khách, không chạy lại importer. Không dùng down -v hoặc volume rm.
7. Test Docker web bằng python -m unittest discover -s tests (không bật BENLY_TEST_DATABASE trên DB thật).

## Khi chuyển VPS (V5.0, chưa tự deploy)
- Chọn VPS, DNS tên miền, firewall chỉ 22 từ IP quản trị/VPN, 80 và 443; reverse proxy TLS Caddy/Nginx. Giữ web bind 127.0.0.1:8001.
- Sao chép bản dump PostgreSQL và media backup vào volume mới, thử phục hồi trên staging. Không dùng Instagram tải lại thay backup vì Admin/đơn/số dư và ảnh đã chỉnh không được khôi phục đầy đủ.
- Dùng deploy/Caddyfile.example, thay domain/IP tài liệu bằng giá trị thật. Caddy host -> Docker gateway: kiểm tra IP socket thực tế từ backend và chỉ trust đúng một IP proxy trong FORWARDED_ALLOW_IPS, không dùng '*'. Caddy phải tự ghi X-Forwarded-For từ client, không tin header giả. BENLY_ADMIN_CIDRS là IP/VPN thực của admin; nếu chưa cấu hình đúng thì admin 404 (fail closed).
- BENLY_PRODUCTION=true; BENLY_SECURE_COOKIE=true; BENLY_PUBLIC_URL=https://tên-miền; BENLY_CHECKOUT_ENABLED=false khi preview; BENLY_TOPUP_ENABLED=false; BENLY_REQUIRE_VERIFIED_EMAIL=true; BENLY_ADMIN_CIDRS=<IP/VPN thật>. Giữ toàn bộ khóa trong .env không commit, đổi các khóa từng bị lộ. Cập nhật file compose local bằng merge, không ghi đè .env.
- Cấu hình payOS Client ID/API Key/Checksum Key, webhook URL https://tên-miền/api/v4/payos/webhook; GHN token/shop id/parcel; SMTP TLS host/port/from/user/password; Instagram token và đồng bộ. Kiểm thử staging khi chưa mở cho khách. Khi tất cả đạt, chủ shop mới bật BENLY_CHECKOUT_ENABLED=true.
- Đặt giám sát uptime, ổ đĩa, backlog payment/mail, lỗi GHN, Instagram; backup DB/media hàng ngày mã hóa ngoài VPS, thử restore. Cần hoàn thiện thông tin kinh doanh, liên hệ, giao hàng/đổi trả/quyền riêng tư và thông báo website theo quy định.
- Ollama/VTO tách khỏi luồng thanh toán. Có thể tắt AI trong production nếu không cần.

Tài liệu provider: https://payos.vn/docs/api/ ; https://developer.ghn.vn/vi/docs/order/info-by-client-code ; https://developer.ghn.vn/en/docs/order/print .

## V5.0
Xem [README-V5.md](README-V5.md) cho overlay production, preflight và quy trình chuyển VPS. Không dùng Caddyfile.example host khi dùng overlay.
