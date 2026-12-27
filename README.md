# Tải IPA: up file IPA đã ký, tự có link cài

Repo này là nơi phát hành app iOS của bạn. Bạn đưa file `.ipa` đã ký lên, khoảng 1–2 phút sau máy tự tạo:

- một **trang cài đặt** cho từng app (có nút Cài đặt, mã QR, hướng dẫn tin cậy chứng chỉ);
- **link cài trực tiếp** (`itms-services://…`) để gắn vào nút trên web của bạn;
- phần ghi chú ngay trong release, có sẵn các link để sao chép.

Không cần máy chủ riêng. File IPA nằm ở mục Releases của GitHub, trang cài đặt nằm ở GitHub Pages.

- Trang tải lên (dành cho bạn): https://nookc.github.io/Abc/tai-len/
- Trang danh sách app (dành cho người dùng): https://nookc.github.io/Abc/

## Up một file IPA bằng trang tải lên

Mở https://nookc.github.io/Abc/tai-len/ trên máy tính hoặc điện thoại.

**Lần đầu trên mỗi trình duyệt: kết nối với GitHub (khoảng 1 phút)**

1. Bấm link **trang tạo token của GitHub** ngay trên trang. Tên, thời hạn và quyền đã được điền sẵn.
2. Ở mục **Repository access**, chọn **Only select repositories** rồi chọn đúng repo **Abc**.
3. Ở mục **Permissions** phải có dòng **Contents** với quyền **Read and write**. Nếu chưa có: bấm **Add permissions**, chọn Contents, đổi thành Read and write.
4. Bấm **Generate token** ở cuối trang, sao chép dòng bắt đầu bằng `github_pat_`.
5. Dán vào ô Token trên trang tải lên, bấm **Lưu token**.

**Mỗi lần up**

1. Bấm vào ô **Chọn file .ipa** (hoặc kéo thả file vào).
2. Nếu muốn, gõ ghi chú. Tick **Bản thử nghiệm** nếu không muốn bản này thay trang cài đặt chính.
3. Bấm **Tải lên** và giữ trang mở cho tới khi gửi file xong. Sau đó trang tự chờ GitHub xử lý rồi hiện các link để sao chép.

Mục **Đã đăng** ở dưới liệt kê các bản đang có, kèm link và nút **Xoá**.

Vài điều nên biết:

- Mỗi file tối đa 2 GB. Đây là mức cao nhất GitHub cho phép với một file trong Releases.
- Đứt mạng hoặc lỡ đóng trang giữa chừng: mở lại trang, chọn lại đúng file đó, bấm Tải lên. Trang gửi tiếp phần còn thiếu chứ không gửi lại từ đầu.
- Token chỉ nằm trong trình duyệt của bạn và chỉ được gửi tới GitHub. Nó chỉ có quyền với repo này. Đừng dán token trên máy lạ. Muốn thu hồi: vào GitHub, **Settings**, **Developer settings**, **Personal access tokens**, **Fine-grained tokens**, xoá token đó. Token hết hạn theo thời hạn ghi lúc tạo (trang điền sẵn khoảng một năm), khi đó trang sẽ báo và bạn tạo token mới.
- Trang tải lên ai cũng mở được, nhưng không có token thì không làm được gì.

## Up bằng trang của GitHub (cách khác)

1. Mở repo, bấm **Releases** (cột bên phải), bấm **Draft a new release**.
2. Bấm **Choose a tag**, gõ một tên chưa dùng, ví dụ `avatar-74`, rồi bấm **Create new tag**.
3. Kéo file `.ipa` vào ô **Attach binaries by dropping them here**. Chờ thanh tải chạy xong.
4. Bấm **Publish release**.
5. Chờ 1–2 phút rồi tải lại trang release. Phần mô tả sẽ có mục **Link tải cho iPhone, iPad**.

Tiêu đề và mô tả release ghi gì cũng được, máy chỉ thêm đoạn link ở cuối và giữ nguyên chữ của bạn.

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

Link chính xác của từng bản hiện ngay trên trang tải lên sau khi up, trong phần mô tả của release, và trong tab **Actions** (bấm vào lượt chạy mới nhất, xem mục Summary).

## Việc hay gặp

- **Bản thử nghiệm:** tick **Bản thử nghiệm** ở trang tải lên (hoặc **Set as a pre-release** khi tạo release trên GitHub). Bản đó có trang riêng nhưng không thay trang cài đặt chính.
- **Gỡ một bản:** bấm **Xoá** ở mục Đã đăng của trang tải lên (hoặc xoá release đó trên GitHub). Trang tự cập nhật, trang chính quay về bản liền trước. Nếu vài phút sau trang chưa đổi, vào tab **Actions**, chọn **Tạo link tải IPA**, bấm **Run workflow**.
- **Nhiều app:** cứ up, máy tự tách theo bundle id. Một release chứa nhiều file `.ipa` cũng được.
- **Thêm hoặc đổi file trong release cũ:** GitHub không phải lúc nào cũng báo cho máy biết. Sau khi sửa, bấm **Run workflow** như trên cho chắc.
- **Bản nháp (draft)** không được tạo link cho tới khi bạn Publish.

## Cấu hình (file `cau-hinh.json`)

```json
{
  "tieu_de": "Tải ứng dụng",
  "hien_danh_sach": true,
  "duong_dan": { "com.vidu.game": "game" },
  "ipa_trong_trang": false,
  "trang_tai_len": true
}
```

- `tieu_de`: tên hiện ở trang danh sách.
- `hien_danh_sach`: để `false` nếu không muốn người lạ xem được danh sách tất cả app. Link từng app vẫn chạy.
- `duong_dan`: đặt link ngắn cho app. Ví dụ trên cho link `…/Abc/game/` thay vì `…/Abc/com.vidu.game/`. Chỉ dùng chữ thường, số, dấu gạch.
- `ipa_trong_trang`: xem mục **File lớn** bên dưới. Bình thường để `false`.
- `trang_tai_len`: để `false` nếu muốn bỏ trang tải lên.

Sửa file này ngay trên GitHub (bấm vào file, bấm hình cây bút, sửa, **Commit changes**). Trang tự dựng lại.

## File lớn

Bình thường không phải làm gì: iPhone tải file IPA thẳng từ mục Releases, mỗi file tới 2 GB.

Mục này chỉ dành cho trường hợp dự phòng, khi iPhone không chịu tải từ Releases và bạn bật `ipa_trong_trang` để chép bản mới nhất của mỗi app vào chính trang web. Khi đó có hai mức:

| Cách GitHub Pages nhận trang | Mỗi file IPA | Tổng các file chép vào trang |
| --- | --- | --- |
| Từ nhánh `gh-pages` (đang dùng) | tới 99 MB, vì GitHub chặn file trên 100 MB trong một nhánh | khoảng 900 MB |
| Từ GitHub Actions | không giới hạn từng file | khoảng 900 MB, vì GitHub Pages giới hạn cả trang 1 GB |

Muốn dùng mức thứ hai: vào **Settings**, **Pages**, ở mục **Source** đổi thành **GitHub Actions**. Rồi vào tab **Actions**, chọn **Tạo link tải IPA**, bấm **Run workflow**. Từ đó mỗi lượt chạy có thêm bước **Đăng trang**. Muốn quay lại: đổi **Source** về **Deploy from a branch**, nhánh **gh-pages**, **/ (root)**, rồi cũng bấm **Run workflow**.

File nào vượt mức thì máy không chép, vẫn dùng link Releases cho file đó và ghi cảnh báo trong tab Actions. GitHub Pages còn giới hạn lưu lượng khoảng 100 GB mỗi tháng.

## Khi có trục trặc

**Trang tải lên báo token chưa có quyền ghi.**
Tạo lại token: phải chọn **Only select repositories** và chọn đúng repo **Abc**, dòng **Contents** phải là **Read and write**.

**Trang tải lên báo GitHub chưa bắt đầu xử lý file.**
Vào **Settings**, **Actions**, **General**, kiểm tra Actions đang được bật, rồi bấm **Thử lại** trên trang. File đã gửi vẫn còn, không phải gửi lại.

**Trang tải lên báo file không dùng được.**
File không phải IPA của iOS (không có `Payload/<tên>.app/Info.plist`), thường do chọn nhầm file hoặc file bị hỏng. Chọn lại file đúng.

**Up xong mà release không hiện link.**
Vào tab **Actions** xem lượt chạy mới nhất của **Tạo link tải IPA**.
- Có dấu vàng hoặc đỏ: bấm vào, đọc dòng thông báo ở mục Summary.
- Không có lượt chạy nào: vào **Settings**, **Actions**, **General**, kiểm tra Actions đang được bật. Rồi bấm **Run workflow**.

**Thông báo "GitHub Pages chưa bật" hoặc "lấy trang từ chỗ khác".**
Vào **Settings**, **Pages**. Ở mục **Source** chọn **Deploy from a branch**, ô **Branch** chọn **gh-pages** và **/ (root)**, bấm **Save**. Rồi bấm **Run workflow**.

**Mục mô tả ghi "không tạo được link".**
File up lên không phải IPA hợp lệ, thường do up nhầm file hoặc file tải dở. Xoá bản đó, up lại.

**Bấm Cài đặt trên iPhone không thấy gì.**
Phải mở bằng **Safari**. Zalo, Messenger, Facebook, Chrome mở link bằng trình duyệt riêng nên không cài được; trang cài đặt đã có sẵn lời nhắc và nút sao chép link. Sau khi bấm Cài đặt, app tải ở màn hình chính chứ không hiện trong Safari.

**iPhone báo "Không thể cài đặt" hoặc "Không thể tải về ứng dụng".**
- Chứng chỉ ký IPA đã hết hạn hoặc bị thu hồi: phải ký lại.
- IPA ký kiểu Ad Hoc hoặc Development: chỉ máy có UDID đã đăng ký mới cài được.
- IPA ký kiểu App Store hoặc chưa ký: không cài qua link được. Phần mô tả release có ghi rõ kiểu ký và ngày hết hạn của từng bản.
- Nếu mọi thứ đều đúng mà vẫn không tải về được: đổi `ipa_trong_trang` thành `true` trong `cau-hinh.json` (xem mục **File lớn**).

**Vừa up bản mới mà trang vẫn là bản cũ.**
Trình duyệt có thể giữ bản cũ khoảng 10 phút. Chờ một chút rồi tải lại trang.

## Giới hạn cần biết

- Mỗi file IPA tối đa 2 GB (giới hạn của GitHub Releases), up bằng cách nào cũng vậy.
- Repo phải để **Public** thì iPhone mới tải được file IPA, nên ai có link cũng tải được.
- Tên chứng chỉ (tên nhà phát triển) hiện trong hướng dẫn tin cậy trên trang cài đặt. Đây cũng là tên iPhone hiện cho người dùng.
- Trang tải lên gửi file qua một nhánh tạm tên `tai-len/…` trong repo rồi xoá nhánh đó ngay khi đăng xong. GitHub tự dọn phần dữ liệu tạm này sau một thời gian, trong lúc chờ thì dung lượng repo mà GitHub hiển thị có thể lớn hơn thực tế. Nếu bạn up file rất nặng hằng ngày và thấy điều này phiền, hãy up bằng trang của GitHub.

## Dùng tên miền riêng (không bắt buộc)

Vào **Settings**, **Pages**, mục **Custom domain**, nhập tên miền của bạn và bật **Enforce HTTPS**. Lần chạy sau máy tự dùng địa chỉ mới cho mọi link. iPhone chỉ nhận link `https`. Đổi tên miền thì phải nhập lại token ở trang tải lên, vì trình duyệt lưu token theo từng địa chỉ.

## Trong repo có gì

- `.github/workflows/tao-link.yml`: việc tự chạy trên GitHub mỗi khi có release, tạo trang và link.
- `.github/workflows/tai-len.yml`: việc tự chạy khi trang tải lên gửi file tới, ghép file và đăng thành release.
- `tools/tao_link.py`: đọc IPA (tên, phiên bản, icon, chứng chỉ), tạo `manifest.plist` và trang cài đặt, đăng trang, ghi link vào release.
- `tools/nhan_tai_len.py`: ghép các khúc của file tải lên, kiểm tra đúng là IPA, đăng release.
- `tools/mau/`: giao diện trang cài đặt và trang tải lên.
- `tools/vendor/segno/`: thư viện vẽ mã QR (giấy phép BSD, xem file LICENSE trong đó).
- `cau-hinh.json`: cấu hình.
- Nhánh `gh-pages` (máy tự tạo): chính là trang web. Mỗi lần chạy máy thay toàn bộ nội dung nhánh này, nên đừng sửa tay.
- Nhánh `ipa-data` (máy tự tạo): ghi nhớ thông tin các IPA đã đọc để lần sau khỏi tải lại. Đừng sửa tay.
- Nhánh `tai-len/…` (trang tải lên tự tạo, tự xoá): chỗ để tạm file đang tải lên. Nhánh nào bị bỏ dở quá 3 ngày sẽ được dọn ở lần up thành công kế tiếp. Đừng đặt tên nhánh của riêng bạn bắt đầu bằng `tai-len/`.
