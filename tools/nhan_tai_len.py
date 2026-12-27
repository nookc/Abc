#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nhận một file IPA do trang tải lên (tai-len/) gửi tới rồi đăng nó thành một release.

GitHub không cho trình duyệt gửi thẳng file vào mục Releases, nên trang tải lên cắt file thành
nhiều khúc nhỏ, lưu tạm vào một nhánh tên tai-len/<mã>, rồi gọi workflow tai-len.yml.
Script này làm phần còn lại:

  1. lấy nhánh tạm về, đọc chi-muc.json, ghép các khúc thành file IPA;
  2. kiểm tra đó đúng là file IPA của iOS;
  3. tạo release, đính file vào, đăng;
  4. xoá nhánh tạm và gọi workflow tạo link (tao-link.yml).

Cách chạy (GitHub Actions gọi tự động):

    NHANH_TAI_LEN=tai-len/<mã> python3 tools/nhan_tai_len.py
"""

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tao_link as T  # noqa: E402

MAU_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
TIEN_TO_NHANH = "tai-len/"
SO_KHUC_TOI_DA = 4000
TEP_TAO_LINK = "tao-link.yml"


class LoiTaiLen(Exception):
    """Nội dung tải lên có vấn đề (không phải lỗi mạng). Lời báo viết cho người dùng đọc."""


def bao_loi(noi_dung):
    """Dòng lỗi màu đỏ trong tab Actions; trang tải lên cũng đọc dòng này để báo cho người dùng."""
    print("::error::" + str(noi_dung).replace("\n", " "), flush=True)


def ten_tep_an_toan(ten, tt):
    """Tên file đính kèm: bỏ dấu tiếng Việt và ký tự lạ để link tải gọn, luôn kết thúc bằng .ipa."""
    goc = os.path.basename(str(ten or "").replace("\\", "/"))
    goc = re.sub(r"(?i)\.ipa$", "", goc).replace("đ", "d").replace("Đ", "D")
    goc = "".join(c for c in unicodedata.normalize("NFKD", goc) if not unicodedata.combining(c))
    goc = re.sub(r"[^A-Za-z0-9._-]+", "-", goc)
    goc = re.sub(r"-{2,}", "-", goc).strip("-._")[:80]
    if not goc:
        goc = T.lam_duong_dan("%s-%s" % (tt.get("bundle_id") or "app", tt.get("phien_ban") or ""), "app")
    return goc + ".ipa"


def doc_chi_muc(tho, nhanh):
    """Kiểm tra chi-muc.json do trang tải lên ghi. Trả về dict đã kiểm."""
    try:
        cm = json.loads(tho)
    except ValueError:
        raise LoiTaiLen("Phần mô tả file tải lên (chi-muc.json) bị hỏng. Hãy tải lại file.")
    if not isinstance(cm, dict) or cm.get("v") != 1:
        raise LoiTaiLen("Phần mô tả file tải lên không đúng định dạng. Hãy mở lại trang tải lên rồi thử lại.")

    def so(khoa, nho, lon):
        x = cm.get(khoa)
        if isinstance(x, bool) or not isinstance(x, int) or not nho <= x <= lon:
            raise LoiTaiLen("Phần mô tả file tải lên có giá trị %s không hợp lệ." % khoa)
        return x

    def chuoi(khoa, dai):
        x = cm.get(khoa, "")
        if x is None:
            x = ""
        if not isinstance(x, str) or len(x) > dai:
            raise LoiTaiLen("Phần mô tả file tải lên có giá trị %s không hợp lệ." % khoa)
        return x

    tag = nhanh[len(TIEN_TO_NHANH):]        # tên bản (tag của release) chính là phần sau của tên nhánh
    if not nhanh.startswith(TIEN_TO_NHANH) or not MAU_TAG.match(tag) or ".." in tag:
        raise LoiTaiLen("Tên bản tải lên không hợp lệ.")
    return {
        "ten": chuoi("ten", 300),
        "co": so("co", 1, T.TAI_LEN_TOI_DA),
        "so_khuc": so("so_khuc", 1, SO_KHUC_TOI_DA),
        "tag": tag,
        "tieu_de": chuoi("tieu_de", 200).strip(),
        "ghi_chu": chuoi("ghi_chu", 5000).strip(),
        "thu_nghiem": cm.get("thu_nghiem") is True,
        "thu": cm.get("thu") is True,
    }


def lay_nhanh(url_git, xac_thuc, nhanh, kho):
    """Lấy nhánh tạm về thư mục kho. Trả về False nếu trên GitHub không có nhánh đó."""
    T._git("init", "-q", str(kho))
    ds = T._git(*xac_thuc, "ls-remote", "--heads", url_git, nhanh, cwd=kho, kiem_tra=False)
    if ds.returncode != 0:
        raise RuntimeError("không hỏi được GitHub về nhánh tải lên: %s" % ds.stderr.strip()[-300:])
    if not any(d.split("\t")[-1] == "refs/heads/" + nhanh for d in ds.stdout.splitlines()):
        return False
    T._git(*xac_thuc, "fetch", "-q", "--depth", "1", url_git, "refs/heads/" + nhanh, cwd=kho)
    return True


def ghep_tep(kho, cm, dich):
    """Ghép các khúc 0000, 0001, ... trong nhánh tạm thành một file. Kiểm tra đủ khúc, đủ dung lượng."""
    ds = T._git("ls-tree", "-l", "FETCH_HEAD", cwd=kho).stdout
    khuc = {}
    for dong in ds.splitlines():
        dau, _, ten = dong.partition("\t")
        phan = dau.split()
        if len(phan) == 4 and phan[1] == "blob" and phan[3].isdigit():
            khuc[ten] = (phan[2], int(phan[3]))
    tong = 0
    thu_tu = []
    for i in range(cm["so_khuc"]):
        ten = "%04d" % i
        if ten not in khuc:
            raise LoiTaiLen("File tải lên thiếu khúc số %d. Hãy tải lại file." % (i + 1))
        thu_tu.append(khuc[ten][0])
        tong += khuc[ten][1]
    if tong != cm["co"]:
        raise LoiTaiLen("File tải lên không đủ dung lượng (nhận %s, cần %s). Hãy tải lại file."
                        % (T.dung_luong(tong), T.dung_luong(cm["co"])))
    with open(str(dich), "wb") as f:
        for sha in thu_tu:
            kq = subprocess.run(["git", "cat-file", "blob", sha], cwd=str(kho), stdout=f, stderr=subprocess.PIPE)
            if kq.returncode != 0:
                raise RuntimeError("không đọc được một khúc của file: %s"
                                   % kq.stderr.decode("utf-8", "replace").strip()[-200:])
    if os.path.getsize(str(dich)) != cm["co"]:
        raise RuntimeError("file ghép xong sai dung lượng")


def xoa_nhanh(gh, nhanh):
    ma, kq = gh.goi("DELETE", "/repos/%s/git/refs/heads/%s" % (gh.repo, urllib.parse.quote(nhanh, safe="/")))
    if ma not in (204, 404, 422):
        T.canh_bao("Không xoá được nhánh tạm %s (lỗi %s). Có thể xoá tay trong mục Branches." % (nhanh, ma))
        return False
    return True


def don_nhanh_cu(gh, tru, qua_ngay=3):
    """Xoá các nhánh tạm tai-len/... bị bỏ dở quá qua_ngay ngày (tải lên rồi không được xử lý).

    Chỉ đụng tới nhánh do trang tải lên tạo ra: tên bắt đầu bằng tai-len/, chỉ có một commit không có
    commit cha, lời ghi bắt đầu bằng "Tải lên ". Trả về số nhánh đã xoá.
    """
    try:
        ma, ds = gh.goi("GET", "/repos/%s/git/matching-refs/heads/%s?per_page=100" % (gh.repo, TIEN_TO_NHANH),
                        thu_lai=1)
        if ma != 200 or not isinstance(ds, list):
            return 0
        moc = time.time() - qua_ngay * 86400
        da_xoa = 0
        for r in ds[:50]:
            ten = str(r.get("ref") or "")
            sha = (r.get("object") or {}).get("sha") if isinstance(r.get("object"), dict) else None
            if not ten.startswith("refs/heads/" + TIEN_TO_NHANH) or ten == "refs/heads/" + tru or not sha:
                continue
            ma, c = gh.goi("GET", "/repos/%s/git/commits/%s" % (gh.repo, sha), thu_lai=1)
            if ma != 200 or not isinstance(c, dict):
                continue
            luc = T.doc_gio(((c.get("committer") or {}).get("date")) if isinstance(c.get("committer"), dict) else None)
            if (luc is None or luc.timestamp() > moc or c.get("parents")
                    or not str(c.get("message") or "").startswith("Tải lên ")):
                continue
            nhanh = ten[len("refs/heads/"):]
            if xoa_nhanh(gh, nhanh):
                da_xoa += 1
                T.ghi_log("Đã dọn nhánh tạm bỏ dở: %s" % nhanh)
        return da_xoa
    except T.LoiGitHub:
        return 0


def don_ban_nhap(gh, tag):
    """Xoá các bản nháp cùng tên còn sót lại từ lần chạy hỏng trước."""
    ma, kq = gh.goi("GET", "/repos/%s/releases?per_page=30" % gh.repo)
    if ma != 200 or not isinstance(kq, list):
        return
    for rl in kq:
        if isinstance(rl, dict) and rl.get("draft") and rl.get("tag_name") == tag:
            gh.goi("DELETE", "/repos/%s/releases/%s" % (gh.repo, rl.get("id")))


def dang_release(gh, cm, ten_tep, tieu_de, nhanh_chinh, duong_dan):
    """Tạo release nháp, đính file, rồi đăng. Trả về thông tin release. Hỏng thì dọn bản nháp."""
    tag = cm["tag"]
    co = os.path.getsize(str(duong_dan))
    ma, cu = gh.goi("GET", "/repos/%s/releases/tags/%s" % (gh.repo, urllib.parse.quote(tag, safe="")))
    if ma == 200 and isinstance(cu, dict):
        for a in cu.get("assets") or []:
            if a.get("name") == ten_tep and a.get("size") == co and a.get("state") in (None, "uploaded"):
                T.ghi_log("Bản %s đã được đăng từ trước, không đăng lại." % tag)
                return cu
        raise LoiTaiLen("Tên bản %s đã có trong mục Releases. Hãy tải lại file để máy đặt tên mới." % tag)
    if ma != 404:
        raise T.LoiGitHub("GitHub trả về lỗi %s khi kiểm tra tên bản" % ma)

    don_ban_nhap(gh, tag)
    ma, rl = gh.goi("POST", "/repos/%s/releases" % gh.repo, {
        "tag_name": tag, "target_commitish": nhanh_chinh, "name": tieu_de, "body": cm["ghi_chu"],
        "draft": True, "prerelease": cm["thu_nghiem"],
    })
    if ma != 201 or not isinstance(rl, dict) or not rl.get("id") or not rl.get("upload_url"):
        raise T.LoiGitHub("không tạo được release (lỗi %s: %s)"
                          % (ma, rl.get("message") if isinstance(rl, dict) else rl))
    rid = rl["id"]
    try:
        loi = None
        for lan in range(3):
            try:
                gh.tai_len_asset(rl["upload_url"], ten_tep, str(duong_dan))
                loi = None
                break
            except T.LoiGitHub as e:
                loi = e
                T.canh_bao("Gửi file vào release chưa được (lần %d): %s" % (lan + 1, e))
                # gỡ phần gửi dở rồi thử lại
                ma_a, ds = gh.goi("GET", "/repos/%s/releases/%s/assets" % (gh.repo, rid))
                if ma_a == 200 and isinstance(ds, list):
                    for a in ds:
                        gh.goi("DELETE", "/repos/%s/releases/assets/%s" % (gh.repo, a.get("id")))
                if lan < 2:
                    time.sleep(_nghi() * 5 * (lan + 1))
        if loi is not None:
            raise loi
        ma, xong = gh.goi("PATCH", "/repos/%s/releases/%s" % (gh.repo, rid), {"draft": False})
        if ma != 200 or not isinstance(xong, dict) or xong.get("draft"):
            raise T.LoiGitHub("không đăng được release (lỗi %s: %s)"
                              % (ma, xong.get("message") if isinstance(xong, dict) else xong))
        return xong
    except (T.LoiGitHub, OSError):
        gh.goi("DELETE", "/repos/%s/releases/%s" % (gh.repo, rid))      # không để lại bản nháp dở
        raise


def _nghi():
    return T._so_thuc_tu_bien("TAI_IPA_NGHI_GHI", 1.0)


def xu_ly(gh, nhanh, url_git, xac_thuc, tam):
    """Làm toàn bộ việc cho một nhánh tải lên. Trả về các dòng tóm tắt."""
    kho = tam / "kho"
    if not lay_nhanh(url_git, xac_thuc, nhanh, kho):
        # Không còn nhánh: nếu bản này đã được đăng thì lượt chạy trước đã làm xong (lượt này bị gọi trùng).
        tag = nhanh[len(TIEN_TO_NHANH):]
        ma, rl = gh.goi("GET", "/repos/%s/releases/tags/%s" % (gh.repo, urllib.parse.quote(tag, safe="")))
        if ma == 200 and isinstance(rl, dict) and not rl.get("draft"):
            T.ghi_log("Bản %s đã được đăng từ lượt chạy trước, không còn gì để làm." % tag)
            goi_tao_link(gh)
            return ["Bản `%s` đã được đăng từ lượt chạy trước. Lượt này không phải làm gì." % tag]
        raise LoiTaiLen("Không thấy file tải lên (nhánh %s). Hãy tải lại file." % nhanh)

    tho = subprocess.run(["git", "show", "FETCH_HEAD:chi-muc.json"], cwd=str(kho),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if tho.returncode != 0 or len(tho.stdout) > 200 * 1024:
        raise LoiTaiLen("File tải lên thiếu phần mô tả (chi-muc.json). Hãy tải lại file.")
    cm = doc_chi_muc(tho.stdout.decode("utf-8", "replace"), nhanh)

    tep = tam / "tai-len.ipa"
    T.ghi_log("Ghép %d khúc thành file %s..." % (cm["so_khuc"], T.dung_luong(cm["co"])))
    ghep_tep(kho, cm, tep)
    shutil.rmtree(str(kho), ignore_errors=True)          # trả lại chỗ trống trên đĩa

    try:
        tt, _icon = T.doc_ipa(str(tep))
    except T.LoiIPA as e:
        raise LoiTaiLen("File tải lên không dùng được: %s." % e)
    except (zipfile.BadZipFile, zlib.error, struct.error, ValueError, KeyError, IndexError, TypeError,
            EOFError) as e:
        raise LoiTaiLen("File tải lên bị hỏng hoặc có cấu trúc lạ (%s)." % type(e).__name__)
    ten_app = "%s %s" % (tt.get("ten") or tt["bundle_id"], T.phien_ban_day_du(tt))
    T.ghi_log("File hợp lệ: %s (%s)." % (ten_app, tt["bundle_id"]))

    if cm["thu"]:
        xoa_nhanh(gh, nhanh)
        T.ghi_log("Đây là lượt chạy thử nên không đăng gì.")
        return ["Chạy thử: ghép đúng file %s của **%s**. Không đăng." % (T.dung_luong(cm["co"]), T.md(ten_app))]

    _ma, tt_repo = gh.goi("GET", "/repos/%s" % gh.repo)
    nhanh_chinh = tt_repo.get("default_branch") if isinstance(tt_repo, dict) and isinstance(
        tt_repo.get("default_branch"), str) else "main"
    ten_tep = ten_tep_an_toan(cm["ten"], tt)
    tieu_de = cm["tieu_de"] or ten_app
    rl = dang_release(gh, cm, ten_tep, tieu_de, nhanh_chinh, tep)
    T.ghi_log("Đã đăng bản %s (%s)." % (cm["tag"], ten_tep))

    xoa_nhanh(gh, nhanh)
    don_nhanh_cu(gh, nhanh)
    tom = ["Đã đăng **%s** (bản `%s`, file %s, %s)." % (T.md(ten_app), cm["tag"], T.md(ten_tep),
                                                         T.dung_luong(cm["co"]))]
    if rl.get("html_url"):
        tom.append("Release: %s" % rl["html_url"])
    if goi_tao_link(gh, nhanh_chinh):
        tom.append("Link cài đặt sẽ có sau khoảng một phút, trong phần mô tả của release.")
    else:
        tom.append("**Chưa gọi được bước tạo link.** Vào tab Actions, chọn Tạo link tải IPA, bấm Run workflow.")
    return tom


def goi_tao_link(gh, nhanh_chinh=None):
    """Gọi workflow tạo link (release do máy đăng không tự kích hoạt workflow đó). Trả về True nếu gọi được."""
    try:
        if not nhanh_chinh:
            _ma, tt_repo = gh.goi("GET", "/repos/%s" % gh.repo)
            nhanh_chinh = tt_repo.get("default_branch") if isinstance(tt_repo, dict) and isinstance(
                tt_repo.get("default_branch"), str) else "main"
        ma, _kq = gh.goi("POST", "/repos/%s/actions/workflows/%s/dispatches" % (gh.repo, TEP_TAO_LINK),
                         {"ref": nhanh_chinh})
    except T.LoiGitHub as e:
        ma = str(e)
    if ma in (200, 204):
        T.ghi_log("Đã gọi bước tạo link.")
        return True
    T.canh_bao("File đã đăng nhưng chưa gọi được bước tạo link (lỗi %s). Vào tab Actions, chọn "
               "Tạo link tải IPA, bấm Run workflow." % ma)
    return False


def main():
    gh, token, may_chu, url_git = T._moi_truong()
    nhanh = (os.environ.get("NHANH_TAI_LEN") or "").strip()
    if (not nhanh.startswith(TIEN_TO_NHANH) or not MAU_TAG.match(nhanh[len(TIEN_TO_NHANH):])
            or ".." in nhanh):
        bao_loi("Tên nhánh tải lên không hợp lệ: %r" % nhanh[:100])
        return 1
    xac_thuc = T.tham_so_xac_thuc(token, url_git, may_chu)
    tam = Path(tempfile.mkdtemp(prefix="tai-len-", dir=os.environ.get("RUNNER_TEMP") or None))
    try:
        try:
            tom = xu_ly(gh, nhanh, url_git, xac_thuc, tam)
        except LoiTaiLen as e:
            # Nội dung tải lên có vấn đề: báo cho người dùng và bỏ nhánh tạm đi.
            bao_loi(e)
            xoa_nhanh(gh, nhanh)
            T._ghi_tep_bien("GITHUB_STEP_SUMMARY", "## Tải lên không thành công\n\n%s\n" % T.md(e))
            return 1
        except (T.LoiGitHub, RuntimeError, OSError) as e:
            # Lỗi mạng hoặc GitHub: giữ nhánh tạm để chạy lại mà không phải tải file lên lần nữa.
            bao_loi("Chưa đăng được file do lỗi kết nối với GitHub (%s). File tải lên vẫn được giữ, "
                    "hãy bấm Thử lại ở trang tải lên." % e)
            T._ghi_tep_bien("GITHUB_STEP_SUMMARY", "## Tải lên chưa xong\n\nLỗi: %s\n\nFile tải lên vẫn được giữ "
                            "ở nhánh `%s`. Chạy lại: tab Actions, chọn **Nhận IPA tải lên**, bấm **Run workflow**, "
                            "điền tên nhánh đó.\n" % (T.md(e), nhanh))
            return 1
    finally:
        shutil.rmtree(str(tam), ignore_errors=True)
    T._ghi_tep_bien("GITHUB_STEP_SUMMARY", "## Tải lên\n\n" + "\n\n".join(tom) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
