# BENLY V5.0 — triển khai Internet
V5.0 bổ sung overlay Docker + Caddy TLS, chế độ preview/pilot, kiểm tra cấu hình và quy trình chuyển dữ liệu. Không thay ảnh, nền denim, sản phẩm, giá, tình trạng tồn kho. Migration duy nhất là orders.is_pilot (bổ sung, mặc định false); không reimport Instagram, không xóa DB hoặc media. Không dùng ví/COD ở cấu hình production. Đơn pilot được gắn cờ vĩnh viễn, không tự tạo vận đơn GHN dù sau này mở bán. Không coi test mô phỏng là giao dịch thật.

## 1. Chuẩn bị trước khi mua
- VPS Linux (Ubuntu 24.04 LTS), 2–4 vCPU, RAM ≥ 4 GB, ổ NVMe đủ cho dữ liệu và backup tạm; kiểm tra kích thước bằng lệnh ở mục 2. Có IPv4 public, IP quản trị cố định/VPN, SSH key, firewall nhà cung cấp. Chỉ mở 80/443 public, SSH cho IP/VPN quản trị. Không mở 8001, 5432, 11434. GPU/Ollama chạy riêng nếu cần, không yêu cầu GPU VPS cơ bản.
- Tên miền chưa đăng ký (kiểm tra trước khi mua), DNS record A trỏ tới VPS IPv4. Chỉ AAAA nếu IPv6 thực sự hoạt động. DNS trực tiếp, không bật CDN/proxy ở giai đoạn đầu. Dùng một hostname chính cho cookie/webhook.
- payOS: https://my.payos.vn/ ; đăng ký, xác thực tổ chức/cá nhân, liên kết tài khoản nhận đúng chủ sở hữu, tạo kênh BENLY, lấy Client ID / API Key / Checksum Key. Sau khi HTTPS hoạt động, khai webhook https://TEN-MIEN/api/v4/payos/webhook trong kênh. Không gửi key, OTP, CCCD, mật khẩu hoặc bản dump qua chat/GitHub. Kiểm tra phí và điều khoản của gói thực tế.
- GHN: https://khachhang.ghn.vn/ ; khai địa chỉ lấy/trả hàng 2 cấp, SĐT, thông tin shop, lấy Token/Shop ID trong cài đặt. Staging riêng https://5sao.ghn.dev/ ; staging token khác live token. Cân đo kiện thật, xác nhận người gửi trả phí, chính sách kiểm hàng và phí phát sinh.
- SMTP TLS: email gửi (ví dụ dịch vụ email giao dịch), host/port/from/user/password (không dùng mật khẩu email cá nhân trong mã nguồn). Kiểm tra email xác thực, quên mật khẩu, biên nhận, mã vận đơn. Chuẩn bị liên hệ, chính sách đổi trả/giao hàng/quyền riêng tư và nghĩa vụ kinh doanh/thông báo website phù hợp.

## 2. Cập nhật local, không đổi project/volumes
PowerShell, thư mục D:\BENLY_V3, nhánh develop/v4-commerce. Nếu compose.yaml đang được chỉnh (GPU Ollama) thì stash riêng file này; nếu không có stash mới thì bỏ lệnh apply. Không ghi đè .env.
~~~powershell
cd D:\BENLY_V3
git status
git stash push -m "Giu cau hinh Docker BENLY" -- compose.yaml
git pull --ff-only origin develop/v4-commerce
git stash apply "stash@{0}"
docker compose -p benly_v3 --profile ai up -d --build
docker compose -p benly_v3 ps
Invoke-RestMethod http://localhost:8001/api/health
docker compose -p benly_v3 exec -T web python -m backend.deploy_check
docker compose -p benly_v3 exec -T web du -sh /data/media
docker compose -p benly_v3 exec -T db psql -U benly -d benly -c "SELECT pg_size_pretty(pg_database_size(current_database()));"
~~~
Nếu pull hoặc stash báo conflict, dừng. Tại /admin, tổng quan kiểm tra phiên bản và số lượng dữ liệu. Không dùng down -v, volume rm, reset --hard, seed hoặc import lại.

## 3. Chuyển dữ liệu PC -> VPS
Chọn thời điểm ngừng nhận đơn; đối soát hết đơn chờ/tiền cần kiểm tra trước. Tắt web local để snapshot nhất quán; không để cả hai bản chạy lịch đồng bộ/nhận thanh toán cùng lúc. Bản sao lưu mới vẫn cần dù Instagram có API: API không lưu các chỉnh sửa, order, khách hàng, ảnh local và số dư của BENLY.
~~~powershell
cd D:\BENLY_V3
$backup = "D:\BENLY_V5_TRANSFER_$(Get-Date -Format yyyyMMdd_HHmmss)"
New-Item -ItemType Directory -Path $backup
docker compose -p benly_v3 stop web
docker compose -p benly_v3 exec -T db pg_dump -U benly -d benly -Fc -f /tmp/benly-v5.dump
docker compose -p benly_v3 cp db:/tmp/benly-v5.dump "$backup\benly.dump"
docker compose -p benly_v3 run --rm --no-deps -v "${backup}:/backup" web tar -czf /backup/benly-media.tar.gz -C /data media
Get-ChildItem $backup
Get-FileHash "$backup\benly.dump","$backup\benly-media.tar.gz"
~~~
Kiểm tra mỗi lệnh thành công và checksum; nếu bất kỳ lệnh nào thất bại, dừng. Chuyển hai file qua SCP/SFTP bằng SSH tới thư mục riêng trên VPS, ngoài repository và web root. Không đưa lên GitHub; bản dump chứa dữ liệu cá nhân. Giữ thêm bản sao mã hóa ngoài VPS.

Cài Docker Engine và Compose plugin từ tài liệu chính thức https://docs.docker.com/engine/install/ubuntu/ . Dùng tài khoản SSH không phải root, kiểm tra SSH key và quyền Docker trước (Docker group có đặc quyền tương đương root). Clone repository public:
~~~bash
git clone -b develop/v4-commerce https://github.com/duc1010/Web-for-Benly_2hand.git ~/benly
cd ~/benly
cp deploy/production.env.example .env
chmod 600 .env
# Generate two independent secrets locally (do not paste into chat):
openssl rand -hex 32
openssl rand -hex 32
nano .env
~~~
Điền tên miền thực, IP quản trị dạng /32 (hoặc VPN), hai mật khẩu mạnh khác nhau. Giữ cờ mở bán/pilot/tạo vận đơn false; ban đầu GHN_ENABLED=false và IG token chưa nhập. Các cờ mặc định overlay bắt buộc HTTPS, verified email, tắt ví. Không copy .env Windows đè lên .env VPS. Xoay mọi khóa đã từng xuất hiện trong ảnh/chat. Nếu đang có thanh toán từ kênh cũ, xử lý hết trước khi thay khóa.
~~~bash
cd ~/benly
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml config --quiet
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml up -d db
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml exec -T db pg_isready -U benly -d benly
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml exec -T db psql -U benly -d benly -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';"
~~~
**Chỉ tiếp tục nếu DB mới hoàn toàn chưa có bảng (count=0)** và hai file nằm trong ~/benly-transfer. Không chạy restore vào DB đang bán, không --clean. Xác minh checksum trước khi restore.
~~~bash
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml cp ~/benly-transfer/benly.dump db:/tmp/benly.dump
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml exec -T db pg_restore -U benly -d benly --no-owner --exit-on-error /tmp/benly.dump
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml build web
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml run --rm --no-deps -v "$HOME/benly-transfer:/backup:ro" web tar -xzf /backup/benly-media.tar.gz -C /data
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml up -d
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml ps
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml exec -T web python -m backend.deploy_check --providers
~~~
So sánh count/status và ảnh với PC; nếu có sai lệch giữ checkout false. DNS/80/443 phải hoạt động để Caddy cấp TLS. Caddy/web trên mạng riêng; Uvicorn chỉ trust IP cố định của Caddy. Nếu subnet trùng mạng VPS, chọn subnet khác và đổi cả BENLY_EDGE_SUBNET và BENLY_EDGE_PROXY_IP đồng bộ. Admin dựa trên IP thật sau Caddy; không mở 0.0.0.0/0 để chữa 404. Dùng một hostname (không proxy Cloudflare khi chưa cấu hình trust). Kiểm tra https://TEN-MIEN/api/health từ thiết bị ngoài WiFi và /admin từ IP cho phép; bên ngoài allowlist admin phải 404.
Giữ local web tắt sau cutover; nếu cần phục hồi/rollback phải đối soát dữ liệu mới phát sinh, không copy DB cũ đè DB mới.

## 4. Kết nối thử từng dịch vụ
Sửa .env VPS bằng nano, không echo secrets, không chạy compose config không có --quiet vì có thể in key. Dùng cùng lệnh compose up -d để nạp cấu hình mới. 
- payOS: PAYOS_CLIENT_ID/PAYOS_API_KEY/PAYOS_CHECKSUM_KEY; portal lưu webhook URL HTTPS thực. Không gửi tiền thử trước khi xác minh nhà cung cấp cho phép. Webhook phải được xác thực và đối soát GET, không dựa vào trang redirect.
- GHN: GHN_TOKEN/GHN_SHOP_ID/GHN_ENABLED=true; GHN_BASE tương ứng môi trường; GHN_PARCEL_* đúng kiện, GHN_REQUIRED_NOTE đúng chính sách. Dùng staging và dữ liệu giả để tính phí/tạo thử mã ngay trên GHN; không dùng token production trong staging, không nhập đơn khách thật lên staging. Đơn pilot BENLY không tự gửi GHN, kể cả khi cờ tạo vận đơn được bật sau này.
- SMTP: BENLY_SMTP_HOST/PORT/FROM/USER/PASSWORD/SECURITY; chạy --providers để kiểm tra TLS/auth, không gửi email. Đăng ký tài khoản của chính bạn, mở email xác thực và thử quên mật khẩu.
- Instagram: đưa token mới vào VPS sau khi đối chiếu dữ liệu và tắt local; có thể bật đồng bộ riêng sau. AI phân loại phụ thuộc Ollama; không chạy GPU trên VPS nhỏ. VTO mặc định tắt cho tới khi có API và thử quyền riêng tư.
- --providers chỉ thực hiện kiểm tra read-only GHN shop active, HTTPS health, SMTP handshake/login. Nó không kiểm chứng payOS key hoặc email gửi thực tế, không tạo vận đơn, không nhận tiền.
- Pilot (nếu cần test QR thật và bạn chủ động chấp thuận): BENLY_CHECKOUT_ENABLED=false, BENLY_PILOT_ENABLED=true, BENLY_PILOT_EMAILS=email đã xác thực của bạn, BENLY_SHIPPING_CREATE_ENABLED=false. Chỉ dùng món thử nghiệm riêng trên môi trường cô lập hoặc món dành riêng đã được chủ shop xác nhận; không mua thử sản phẩm khách đang cần. Các giao dịch có thể là tiền thật. Pilot vẫn ghi nhận giao dịch và chuyển món thành SOLD nếu trả đúng; không tự hoàn tiền, không tự tạo GHN. Đối soát, hoàn tiền thực sự nếu cần và xử lý món thử rồi mới mở bán.
- Test hai tài khoản tranh một món, kiểm tra tag 120 giây, hết hạn, webhook lặp, chuyển thiếu/thừa/muộn, email, địa chỉ 2 cấp, cước, GHN staging và iPhone/Android. Khi payOS chưa xác minh hết hạn/không nhận tiền, hàng giữ ở đối soát, không bán trùng. Thử tạo vận đơn production chỉ khi chủ shop đồng ý phát sinh vận chuyển/cước.
- GHN tạo vận đơn live: không COD, người gửi chịu phí GHN (khách trả đủ tiền hàng + phí trên QR). Mã vận đơn xuất hiện khi GHN trả kết quả thành công; thường worker chạy mỗi 30s, lỗi chờ xử lý/retry, không hứa tức thời.

## 5. Mở bán thật (chỉ sau checklist đạt)
Trong .env VPS, BENLY_PILOT_ENABLED=false, BENLY_CHECKOUT_ENABLED=true, BENLY_SHIPPING_CREATE_ENABLED=true, GHN_ENABLED=true, GHN_BASE=https://online-gateway.ghn.vn/shiip/public-api. GHN token/shop live, payOS đã kiểm thử, SMTP thật. Overlay vẫn tắt top-up. Recreate web:
~~~bash
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml up -d
docker compose -p benly_prod -f compose.yaml -f compose.production.yaml exec -T web python -m backend.deploy_check --providers
~~~
Nếu sự cố: đặt BENLY_CHECKOUT_ENABLED=false và BENLY_PILOT_ENABLED=false, giữ webhook/đối soát hoạt động. Nếu vấn đề GHN, đặt BENLY_SHIPPING_CREATE_ENABLED=false; không hủy DB/đơn, không tự mở khóa khi chưa biết tiền. Sau khi sửa, đối soát và bật lại có chủ đích. Giám sát uptime, dung lượng, TLS, mail/Instagram, ghế giữ hàng quá hạn, backlog GHN và lỗi tiền. Sao lưu mã hóa DB/media ngoài VPS mỗi ngày, định kỳ thực hành restore trên DB riêng; không lưu bản backup trong web root hoặc Git.

Tài liệu chính thức: https://payos.vn/docs/ ; https://developer.ghn.vn/vi/ ; https://caddyserver.com/docs/automatic-https ; https://docs.docker.com/engine/install/ubuntu/


## Cấu hình kiện hàng BENLY (đã duyệt)
- Một quần đóng gói: 500g, 30 × 25 × 5cm. Mỗi món tiếp theo cộng 300g và 5cm chiều cao, giữ dài/rộng. Ví dụ 2 món = 800g, 30 × 25 × 10cm; 3 món = 1.100g, 30 × 25 × 15cm. Đây là ước lượng tuyến tính, không nhân lũy thừa. Các loại đồ khác tạm dùng chung ước lượng, cần đo lại nếu kiện cồng kềnh.
- GHN_PARCEL_WEIGHT=500, GHN_PARCEL_EXTRA_WEIGHT=300, GHN_PARCEL_LENGTH=30, GHN_PARCEL_WIDTH=25, GHN_PARCEL_HEIGHT=5. Báo giá và tạo vận đơn dùng cùng hàm parcel_info.
- Để thử cước thật trên máy local đã cập nhật V5.0, đặt GHN_ENABLED=true, BENLY_QUOTE_PREVIEW_ENABLED=true, BENLY_CHECKOUT_ENABLED=false, BENLY_PILOT_ENABLED=false, BENLY_SHIPPING_CREATE_ENABLED=false. Recreate web bằng Compose và mở giỏ hàng đã đăng nhập/lưu địa chỉ. Chỉ báo giá, không tạo thanh toán, không tạo vận đơn. Cờ quote preview bị vô hiệu trong production.

## Thử thanh toán payOS tiền thật trên localhost (chỉ chủ shop)
Chỉ chạy Compose local bind 127.0.0.1, không tunnel/share port. payOS chạy tiền thật, không có sandbox. Chọn món hàng thử nghiệm riêng, không lấy món khách đang cần. Dùng tài khoản bạn sở hữu đã đăng ký BENLY và ghi đúng email vào allowlist.
~~~env
BENLY_PUBLIC_URL=http://localhost:8001
BENLY_PRODUCTION=false
BENLY_CHECKOUT_ENABLED=false
BENLY_PILOT_ENABLED=true
BENLY_LOCAL_PILOT_ENABLED=true
BENLY_PILOT_EMAILS=email-cua-ban
BENLY_REQUIRE_VERIFIED_EMAIL=false
BENLY_SECURE_COOKIE=false
BENLY_TOPUP_ENABLED=false
GHN_ENABLED=true
BENLY_SHIPPING_CREATE_ENABLED=false
BENLY_QUOTE_PREVIEW_ENABLED=true
~~~
Cấu hình payOS/GHN thật đã có trong .env, không ghi đè key. Local pilot chỉ bỏ yêu cầu xác thực email đối với account allowlist đã đăng nhập, khi production=false, cờ tạo vận đơn tắt và origin là HTTP loopback. Production overlay ép cờ local pilot false và bắt buộc xác thực email. Đơn tạo lúc pilot luôn có is_pilot=true và không tự gửi GHN kể cả sau khi mở bán. Mở đúng http://localhost:8001, không dùng IP/hostname khác. Nếu payOS từ chối return URL localhost, dừng và chuyển sang HTTPS thử nghiệm chính thức; không mở tunnel công khai để lách bảo mật. Webhook chưa thể gọi vào localhost, worker vẫn đối soát API GET theo orderCode. Không tắt web khi còn đơn chưa đối soát. Chỉ thanh toán giá trị nhỏ nếu bạn chủ động chấp thuận, đối chiếu giao dịch ngân hàng, mã đơn và SOLD; khi thử xong đặt BENLY_PILOT_ENABLED=false và BENLY_LOCAL_PILOT_ENABLED=false, giữ CHECKOUT/SHIPPING_CREATE false. Tiền hoàn phải hoàn thật trước khi ghi nhận admin.
