# Tải IPA: up file IPA đã ký, tự có link cài

Repo này biến mục **Releases** của GitHub thành nơi phát hành app iOS.
Bạn up file `.ipa` đã ký vào một release, khoảng 1–2 phút sau máy tự tạo:

- một **trang cài đặt** cho từng app (có nút Cài đặt, mã QR, hướng dẫn tin cậy chứng chỉ);
- **link cài trực tiếp** (`itms-services://…`) để gắn vào nút trên web của bạn;
- phần ghi chú ngay trong release, có sẵn các link để sao chép.

Không cần máy chủ riêng. File IPA nằm ở Releases, trang cài đặt nằm ở GitHub Pages.

Trang danh sách của repo này: https://nookc.github.io/Abc/

## Up một file IPA

1. Mở repo, bấm **Releases** (cột bên phải), bấm **Draft a new release**.
2. Bấm **Choose a tag**, gõ một tên chưa dùng, ví dụ `avatar-74`, rồi bấm **Create new tag**.
3. Kéo file `.ipa` vào ô **Attach binaries by dropping them here**. Chờ thanh tải chạy xong.
4. Bấm **Publish release**.
5. Chờ 1–2 phút rồi tải lại trang release. Phần mô tả sẽ có mục **Link tải cho iPhone, iPad**.

Mỗi lần có bản mới thì tạo một release mới như trên. Tiêu đề và mô tả release ghi gì cũng được, máy chỉ thêm đoạn link ở cuối và giữ nguyên chữ của bạn.

Up nhanh bằng dòng lệnh (nếu máy đã cài GitHub CLI và đã `gh auth login`):

```
gh release create avatar-74 "D:\AvatarHD.ipa" -R nookc/Abc --title "Avatar HD 74" --notes ""
```

## Các link nhận được

Ví dụ app có bundle id `com.vidu.game`:

| Link | Dùng để |
| --- | --- |
| `https://nookc.github.io/Abc/com.vidu.game/` | Trang cài đặt của app. **Luôn là bản mới nhất**, link không đổi khi bạn up bản mới. Gửi link này cho người dùng. |
| `itms-services://?action=download-manifest&url=https://nookc.github.io/Abc/com.vidu.game/manifest.plist` | Link cài trực tiếp, luôn là bản mới nhất. Gắn vào nút "Tải iOS" trên web. Chỉ chạy khi mở bằng Safari trên iPhone. |
| `https://nookc.github.io/Abc/v/123456/` | Trang riêng của đúng một bản (số là mã file do GitHub đặt). |
| `https://nookc.github.io/Abc/` | Danh sách tất cả app. |

Link chính xác của từng bản nằm trong phần mô tả của release, và trong tab **Actions** (bấm vào lượt chạy mới nhất, xem mục Summary).

## Việc hay gặp

- **Bản thử nghiệm:** khi tạo release, tick **Set as a pre-release**. Bản đó có trang riêng nhưng không thay trang cài đặt chính.
- **Gỡ một bản:** xoá release đó. Trang tự cập nhật, trang chính quay về bản liền trước. Nếu vài phút sau trang chưa đổi, vào tab **Actions**, chọn **Tạo link tải IPA**, bấm **Run workflow**.
- **Nhiều app:** cứ up, máy tự tách theo bundle id. Một release chứa nhiều file `.ipa` cũng được.
- **Thêm hoặc đổi file trong release cũ:** GitHub không phải lúc nào cũng báo cho máy biết. Sau khi sửa, bấm **Run workflow** như trên cho chắc.
- **Bản nháp (draft)** không được tạo link cho tới khi bạn Publish.

## Cấu hình (file `cau-hinh.json`)

```json
{
  "tieu_de": "Tải ứng dụng",
  "hien_danh_sach": true,
  "duong_dan": { "com.vidu.game": "game" },
  "ipa_trong_trang": false
}
```

- `tieu_de`: tên hiện ở trang danh sách.
- `hien_danh_sach`: để `false` nếu không muốn người lạ xem được danh sách tất cả app. Link từng app vẫn chạy.
- `duong_dan`: đặt link ngắn cho app. Ví dụ trên cho link `…/Abc/game/` thay vì `…/Abc/com.vidu.game/`. Chỉ dùng chữ thường, số, dấu gạch.
- `ipa_trong_trang`: xem mục xử lý lỗi bên dưới. Bình thường để `false`.

Sửa file này ngay trên GitHub (bấm vào file, bấm hình cây bút, sửa, **Commit changes**). Trang tự dựng lại.

## Khi có trục trặc

**Up xong mà release không hiện link.**
Vào tab **Actions** xem lượt chạy mới nhất của **Tạo link tải IPA**.
- Có dấu vàng hoặc đỏ: bấm vào, đọc dòng thông báo ở mục Summary.
- Không có lượt chạy nào: vào **Settings**, **Actions**, **General**, kiểm tra Actions đang được bật. Rồi bấm **Run workflow**.

**Thông báo "GitHub Pages chưa bật" hoặc "lấy trang từ chỗ khác".**
Vào **Settings**, **Pages**. Ở mục **Source** chọn **Deploy from a branch**, ô **Branch** chọn **gh-pages** và **/ (root)**, bấm **Save**. Rồi bấm **Run workflow**.

**Mục mô tả ghi "không tạo được link".**
File up lên không phải IPA hợp lệ, thường do up nhầm file hoặc file tải dở. Xoá file đó khỏi release, up lại, rồi bấm **Run workflow**.

**Bấm Cài đặt trên iPhone không thấy gì.**
Phải mở bằng **Safari**. Zalo, Messenger, Facebook, Chrome mở link bằng trình duyệt riêng nên không cài được; trang cài đặt đã có sẵn lời nhắc và nút sao chép link. Sau khi bấm Cài đặt, app tải ở màn hình chính chứ không hiện trong Safari.

**iPhone báo "Không thể cài đặt" hoặc "Không thể tải về ứng dụng".**
- Chứng chỉ ký IPA đã hết hạn hoặc bị thu hồi: phải ký lại.
- IPA ký kiểu Ad Hoc hoặc Development: chỉ máy có UDID đã đăng ký mới cài được.
- IPA ký kiểu App Store hoặc chưa ký: không cài qua link được. Phần mô tả release có ghi rõ kiểu ký và ngày hết hạn của từng bản.
- Nếu mọi thứ đều đúng mà vẫn không tải về được: đổi `ipa_trong_trang` thành `true` trong `cau-hinh.json`. Khi đó bản mới nhất của mỗi app được chép thẳng vào trang web, iPhone tải cùng chỗ với trang cài đặt. Cách này chỉ dùng được cho file IPA dưới 95 MB, và GitHub Pages giới hạn tổng trang khoảng 1 GB, lưu lượng khoảng 100 GB mỗi tháng.

**Vừa up bản mới mà trang vẫn là bản cũ.**
Trình duyệt có thể giữ bản cũ khoảng 10 phút. Chờ một chút rồi tải lại trang.

## Giới hạn cần biết

- Mỗi file IPA tối đa 2 GB (giới hạn của GitHub Releases).
- Repo phải để **Public** thì iPhone mới tải được file IPA, nên ai có link cũng tải được.
- Tên chứng chỉ (tên nhà phát triển) hiện trong hướng dẫn tin cậy trên trang cài đặt. Đây cũng là tên iPhone hiện cho người dùng.

## Dùng tên miền riêng (không bắt buộc)

Vào **Settings**, **Pages**, mục **Custom domain**, nhập tên miền của bạn và bật **Enforce HTTPS**. Lần chạy sau máy tự dùng địa chỉ mới cho mọi link. iPhone chỉ nhận link `https`.

## Trong repo có gì

- `.github/workflows/tao-link.yml`: việc tự chạy trên GitHub mỗi khi có release.
- `tools/tao_link.py`: đọc IPA (tên, phiên bản, icon, chứng chỉ), tạo `manifest.plist` và trang cài đặt, đăng trang, ghi link vào release.
- `tools/mau/`: giao diện trang cài đặt.
- `tools/vendor/segno/`: thư viện vẽ mã QR (giấy phép BSD, xem file LICENSE trong đó).
- `cau-hinh.json`: cấu hình.
- Nhánh `gh-pages` (máy tự tạo): chính là trang web. Mỗi lần chạy máy thay toàn bộ nội dung nhánh này, nên đừng sửa tay.
- Nhánh `ipa-data` (máy tự tạo): ghi nhớ thông tin các IPA đã đọc để lần sau khỏi tải lại. Đừng sửa tay.
