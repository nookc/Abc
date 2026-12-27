#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tạo link cài đặt (OTA) cho các file .ipa đã up vào mục Releases của repo này.

Cách chạy (GitHub Actions gọi tự động, xem .github/workflows/tao-link.yml):

    python3 tools/tao_link.py tao

Lệnh này làm lần lượt:
  1. đọc các file .ipa trong mục Releases (tên app, phiên bản, icon, chứng chỉ);
  2. dựng trang cài đặt + manifest.plist vào thư mục _site;
  3. đẩy trang lên nhánh gh-pages (GitHub Pages lấy trang từ nhánh này) và chờ trang lên;
  4. ghi các link vào phần mô tả của từng release.

Nếu trong Settings, mục Pages đang chọn nguồn "GitHub Actions" thì bước 3 và 4 do
workflow làm (đóng gói _site, deploy-pages), rồi gọi:

    python3 tools/tao_link.py ghi          # ghi link sau khi trang đã đăng xong
    python3 tools/tao_link.py ghi --loi    # báo lỗi nếu đăng trang hỏng

Chỉ dùng thư viện có sẵn của Python, cộng thư viện vẽ mã QR "segno" để sẵn
trong tools/vendor (giấy phép BSD, xem tools/vendor/segno/LICENSE).
"""

import argparse
import base64
import datetime as dt
import hashlib
import html
import http.client
import io
import json
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent          # thư mục gốc của repo
THU_MUC_MAU = Path(__file__).resolve().parent / "mau"   # css, js của trang
sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))

PHIEN_BAN_DU_LIEU = 2            # tăng số này để buộc đọc lại mọi IPA
NHANH_DU_LIEU = "ipa-data"       # nhánh lưu thông tin đã đọc (để khỏi tải lại IPA)
NHANH_TRANG = "gh-pages"         # nhánh chứa trang web, GitHub Pages lấy trang từ đây
TEP_DAU_VET = "ban-dung.txt"     # mã của lần dựng trang, dùng để biết trang mới đã lên chưa
DAU_KHOI = "<!-- tai-ipa:dau -->"
CUOI_KHOI = "<!-- tai-ipa:cuoi -->"
GIO_VN = dt.timezone(dt.timedelta(hours=7))
GIOI_HAN_TEP_NHO = 8 * 1024 * 1024        # Info.plist, icon, mobileprovision
GIOI_HAN_TRANG = 900 * 1024 * 1024         # tổng dung lượng IPA chép vào trang
GIOI_HAN_TEP_GIT = 99 * 1024 * 1024        # GitHub chặn file trên 100 MB trong một nhánh
KHUC_TAI_LEN = 8 * 1024 * 1024             # trang tải lên chia file thành các khúc, lớn nhất cỡ này
TAI_LEN_TOI_DA = 2 * 1024 ** 3 - 1         # GitHub Releases nhận mỗi file dưới 2 GB
CHO_TRANG_LEN = 300                        # chờ GitHub dựng trang tối đa bấy nhiêu giây


# --------------------------------------------------------------------------
# Tiện ích chung
# --------------------------------------------------------------------------

def ghi_log(*phan):
    print(*phan, flush=True)


def canh_bao(noi_dung):
    """Hiện dòng cảnh báo màu vàng trong tab Actions."""
    print("::warning::" + str(noi_dung).replace("\n", " "), flush=True)


def esc(gia_tri):
    return html.escape("" if gia_tri is None else str(gia_tri), quote=True)


def doc_gio(chuoi):
    """'2026-12-27T08:27:36Z' -> datetime có múi giờ UTC. Sai định dạng -> None."""
    if not chuoi:
        return None
    try:
        s = str(chuoi).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d
    except ValueError:
        return None


def ngay_vn(chuoi):
    d = doc_gio(chuoi)
    return d.astimezone(GIO_VN).strftime("%d/%m/%Y") if d else ""


def dung_luong(so_byte):
    try:
        n = float(so_byte)
    except (TypeError, ValueError):
        return ""
    if n >= 1024 ** 3:
        return ("%.2f" % (n / 1024 ** 3)).replace(".", ",") + " GB"
    if n >= 1024 ** 2:
        return ("%.1f" % (n / 1024 ** 2)).replace(".", ",") + " MB"
    return ("%.0f" % max(1.0, n / 1024)) + " KB"


def url_ascii(url):
    """Đổi dấu cách và chữ có dấu trong link thành dạng %XX (link đã mã hoá sẵn thì giữ nguyên)."""
    return urllib.parse.quote(str(url), safe="%/:=&?~#+!$,;'@()*[]-._")


def lam_duong_dan(chuoi, mac_dinh="ung-dung"):
    """Đổi một chuỗi bất kỳ thành tên thư mục an toàn cho link."""
    s = re.sub(r"[^a-z0-9._-]+", "-", str(chuoi or "").strip().lower())
    s = re.sub(r"\.{2,}", ".", s).strip("-._")
    return s or mac_dinh


def md(chuoi):
    """Làm sạch chữ trước khi chèn vào ghi chú Markdown của GitHub."""
    s = "" if chuoi is None else str(chuoi)
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = re.sub(r"([\\`*_\[\]|~])", r"\\\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _so_thuc_tu_bien(ten, mac_dinh):
    """Đọc một số từ biến môi trường (chỉ dùng khi chạy thử để rút ngắn thời gian chờ)."""
    try:
        return float(os.environ.get(ten) or mac_dinh)
    except ValueError:
        return float(mac_dinh)


def phien_ban_day_du(tt):
    v = str(tt.get("phien_ban") or "").strip()
    b = str(tt.get("build") or "").strip()
    if v and b and b != v:
        return "%s (%s)" % (v, b)
    return v or b or "?"


# --------------------------------------------------------------------------
# Ảnh PNG: icon trong IPA thường bị Xcode nén kiểu riêng (CgBI), trình duyệt
# không hiện được, nên phải chuyển về PNG thường.
# --------------------------------------------------------------------------

DAU_PNG = b"\x89PNG\r\n\x1a\n"


class LoiAnh(Exception):
    pass


def _cac_khuc_png(du_lieu):
    if du_lieu[:8] != DAU_PNG:
        raise LoiAnh("không phải PNG")
    vt = 8
    while vt + 8 <= len(du_lieu):
        dai, loai = struct.unpack(">I4s", du_lieu[vt:vt + 8])
        than = du_lieu[vt + 8:vt + 8 + dai]
        if len(than) != dai:
            raise LoiAnh("PNG bị cụt")
        yield loai, than
        vt += 12 + dai
        if loai == b"IEND":
            return


def kich_thuoc_png(du_lieu):
    """Trả về (rộng, cao) hoặc None nếu không phải PNG."""
    try:
        for loai, than in _cac_khuc_png(du_lieu[:4096] if len(du_lieu) > 4096 else du_lieu):
            if loai == b"IHDR" and len(than) >= 8:
                return struct.unpack(">II", than[:8])
            if loai not in (b"CgBI",):
                break
    except (LoiAnh, struct.error):
        pass
    return None


def _khuc(loai, than):
    return struct.pack(">I", len(than)) + loai + than + struct.pack(">I", zlib.crc32(loai + than) & 0xFFFFFFFF)


def _du_doan_paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def chuan_hoa_png(du_lieu):
    """Nhận PNG (thường hoặc CgBI của Apple), trả về PNG thường.

    Ném LoiAnh nếu không đọc được.
    """
    ihdr = None
    idat = []
    la_cgbi = False
    for loai, than in _cac_khuc_png(du_lieu):
        if loai == b"CgBI":
            la_cgbi = True
        elif loai == b"IHDR":
            ihdr = than
        elif loai == b"IDAT":
            idat.append(than)
    if ihdr is None or len(ihdr) != 13 or not idat:
        raise LoiAnh("PNG thiếu dữ liệu")
    if not la_cgbi:
        return du_lieu

    rong, cao, sau, kieu_mau, _nen, _loc, xen_ke = struct.unpack(">IIBBBBB", ihdr)
    if sau != 8 or kieu_mau not in (2, 6) or xen_ke != 0:
        raise LoiAnh("kiểu PNG CgBI chưa hỗ trợ")
    if rong == 0 or cao == 0 or rong > 2048 or cao > 2048:
        raise LoiAnh("kích thước icon bất thường")
    so_kenh = 4 if kieu_mau == 6 else 3
    dai_dong = rong * so_kenh

    nen = b"".join(idat)
    try:
        tho = zlib.decompress(nen, -15)          # CgBI: deflate trần, không có đầu zlib
    except zlib.error:
        try:
            tho = zlib.decompress(nen)
        except zlib.error as e:
            raise LoiAnh("không giải nén được icon: %s" % e)
    if len(tho) < (dai_dong + 1) * cao:
        raise LoiAnh("dữ liệu icon thiếu")

    # Bỏ bộ lọc từng dòng để có điểm ảnh thật
    diem = bytearray(dai_dong * cao)
    truoc = bytearray(dai_dong)
    vt = 0
    for y in range(cao):
        kieu_loc = tho[vt]
        dong = bytearray(tho[vt + 1:vt + 1 + dai_dong])
        vt += 1 + dai_dong
        if kieu_loc == 1:
            for i in range(so_kenh, dai_dong):
                dong[i] = (dong[i] + dong[i - so_kenh]) & 255
        elif kieu_loc == 2:
            for i in range(dai_dong):
                dong[i] = (dong[i] + truoc[i]) & 255
        elif kieu_loc == 3:
            for i in range(dai_dong):
                trai = dong[i - so_kenh] if i >= so_kenh else 0
                dong[i] = (dong[i] + ((trai + truoc[i]) >> 1)) & 255
        elif kieu_loc == 4:
            for i in range(dai_dong):
                trai = dong[i - so_kenh] if i >= so_kenh else 0
                cheo = truoc[i - so_kenh] if i >= so_kenh else 0
                dong[i] = (dong[i] + _du_doan_paeth(trai, truoc[i], cheo)) & 255
        elif kieu_loc != 0:
            raise LoiAnh("bộ lọc PNG lạ")
        diem[y * dai_dong:(y + 1) * dai_dong] = dong
        truoc = dong

    # CgBI lưu BGR(A) thay vì RGB(A): đổi chỗ kênh xanh dương và đỏ
    kenh_0 = diem[0::so_kenh]
    diem[0::so_kenh] = diem[2::so_kenh]
    diem[2::so_kenh] = kenh_0

    # CgBI nhân sẵn màu với độ trong suốt: chia lại cho đúng màu gốc
    if so_kenh == 4:
        alpha = diem[3::4]
        if alpha.count(255) != len(alpha):
            for p, a in enumerate(alpha):
                if 0 < a < 255:
                    i = p * 4
                    diem[i] = min(255, (diem[i] * 255 + a // 2) // a)
                    diem[i + 1] = min(255, (diem[i + 1] * 255 + a // 2) // a)
                    diem[i + 2] = min(255, (diem[i + 2] * 255 + a // 2) // a)

    dong_moi = bytearray()
    for y in range(cao):
        dong_moi.append(0)
        dong_moi += diem[y * dai_dong:(y + 1) * dai_dong]
    return (DAU_PNG + _khuc(b"IHDR", ihdr)
            + _khuc(b"IDAT", zlib.compress(bytes(dong_moi), 9))
            + _khuc(b"IEND", b""))


# --------------------------------------------------------------------------
# Đọc file IPA
# --------------------------------------------------------------------------

class LoiIPA(Exception):
    """File không phải IPA hợp lệ. Nội dung lỗi viết cho người dùng đọc."""


def _doc_tep_trong_zip(z, ten, gioi_han=GIOI_HAN_TEP_NHO):
    tt = z.getinfo(ten)
    if tt.file_size > gioi_han:
        raise LoiIPA("tệp %s trong IPA lớn bất thường" % ten)
    with z.open(tt) as f:
        du_lieu = f.read(gioi_han + 1)
    if len(du_lieu) > gioi_han:
        raise LoiIPA("tệp %s trong IPA lớn bất thường" % ten)
    return du_lieu


def _ten_icon_trong_plist(plist):
    ten = []

    def them(x):
        if isinstance(x, str) and x.strip():
            ten.append(x.strip())
        elif isinstance(x, (list, tuple)):
            for y in x:
                them(y)

    for khoa in ("CFBundleIcons", "CFBundleIcons~ipad"):
        nhom = plist.get(khoa)
        if isinstance(nhom, dict):
            chinh = nhom.get("CFBundlePrimaryIcon")
            if isinstance(chinh, dict):
                them(chinh.get("CFBundleIconFiles"))
                them(chinh.get("CFBundleIconName"))
            else:
                them(chinh)
    them(plist.get("CFBundleIconFiles"))
    them(plist.get("CFBundleIconFile"))
    ket_qua = []
    for t in ten:
        t = re.sub(r"\.png$", "", t, flags=re.I)
        if t and t not in ket_qua:
            ket_qua.append(t)
    return ket_qua


def _tim_icon(z, ten_tep, goc_app, plist):
    """Trả về bytes PNG thường của icon lớn nhất tìm được, hoặc None."""
    trong_goc = [t for t in ten_tep
                 if t.startswith(goc_app) and "/" not in t[len(goc_app):]
                 and t.lower().endswith(".png")]
    ten_icon = _ten_icon_trong_plist(plist)
    ung_vien = []
    for t in trong_goc:
        ten_ngan = t[len(goc_app):]
        if any(ten_ngan.startswith(n) for n in ten_icon):
            ung_vien.append(t)
    if not ung_vien:
        ung_vien = [t for t in trong_goc
                    if re.match(r"(?i)(app)?icon", t[len(goc_app):])]
    # IPA đời cũ có ảnh iTunesArtwork ở ngoài cùng
    for t in ten_tep:
        if t in ("iTunesArtwork@2x", "iTunesArtwork"):
            ung_vien.append(t)

    xep = []
    for t in ung_vien:
        try:
            if z.getinfo(t).file_size > GIOI_HAN_TEP_NHO:
                continue
            with z.open(t) as f:
                dau = f.read(64)
        except (KeyError, zipfile.BadZipFile, OSError, RuntimeError):
            continue
        kt = kich_thuoc_png(dau)
        if not kt:
            continue
        rong, cao = kt
        if rong < 40 or cao < 40 or rong > 1024 or cao > 1024:
            continue
        # ưu tiên ảnh vuông, rồi tới ảnh to; icon quá to (trên 512) không cần
        diem = (1 if rong == cao else 0, min(rong, 512), -rong)
        xep.append((diem, t))
    xep.sort(reverse=True)
    for _diem, t in xep[:6]:
        try:
            return chuan_hoa_png(_doc_tep_trong_zip(z, t))
        except (LoiAnh, LoiIPA, zipfile.BadZipFile, OSError, RuntimeError, zlib.error, struct.error):
            continue
    return None


def doc_chung_chi(du_lieu):
    """Đọc embedded.mobileprovision. Trả về dict hoặc None."""
    a = du_lieu.find(b"<?xml")
    if a < 0:
        a = du_lieu.find(b"<plist")
    b = du_lieu.find(b"</plist>", a if a >= 0 else 0)
    if a < 0 or b < 0:
        return None
    try:
        p = plistlib.loads(du_lieu[a:b + len(b"</plist>")])
    except Exception:
        return None
    if not isinstance(p, dict):
        return None

    quyen = p.get("Entitlements") if isinstance(p.get("Entitlements"), dict) else {}
    may = p.get("ProvisionedDevices")
    if p.get("ProvisionsAllDevices") is True:
        loai = "enterprise"
    elif isinstance(may, list) and may:
        loai = "development" if quyen.get("get-task-allow") else "adhoc"
    else:
        loai = "appstore"

    het_han = p.get("ExpirationDate")
    if isinstance(het_han, dt.datetime):
        if het_han.tzinfo is None:
            het_han = het_han.replace(tzinfo=dt.timezone.utc)
        het_han = het_han.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        het_han = None

    def chuoi(x):
        return x.strip() if isinstance(x, str) else ""

    return {
        "loai": loai,
        "het_han": het_han,
        "ten_nhom": chuoi(p.get("TeamName")),
        "ten_ho_so": chuoi(p.get("Name")),
        "so_may": len(may) if isinstance(may, list) else 0,
    }


def doc_ipa(duong_dan):
    """Đọc thông tin cần thiết từ file IPA.

    Trả về (thong_tin: dict, icon_png: bytes hoặc None). Ném LoiIPA nếu hỏng.
    """
    try:
        z = zipfile.ZipFile(duong_dan)
    except (zipfile.BadZipFile, OSError) as e:
        raise LoiIPA("file không phải IPA hợp lệ (không mở được như file zip): %s" % e)
    with z:
        try:
            ten_tep = z.namelist()
        except Exception as e:
            raise LoiIPA("file IPA bị hỏng: %s" % e)
        tep_plist = None
        for t in ten_tep:
            if re.match(r"(?i)^(?:\./)?payload/[^/]+\.app/Info\.plist$", t):
                tep_plist = t
                break
        if not tep_plist:
            raise LoiIPA("trong file không có Payload/<tên>.app/Info.plist, đây không phải file IPA của iOS")
        goc_app = tep_plist[:-len("Info.plist")]
        try:
            plist = plistlib.loads(_doc_tep_trong_zip(z, tep_plist))
        except LoiIPA:
            raise
        except Exception as e:
            raise LoiIPA("không đọc được Info.plist trong IPA: %s" % e)
        if not isinstance(plist, dict):
            raise LoiIPA("Info.plist trong IPA sai định dạng")

        def chuoi(khoa):
            x = plist.get(khoa)
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                x = str(x)
            return x.strip() if isinstance(x, str) else ""

        bundle_id = chuoi("CFBundleIdentifier")
        if not bundle_id:
            raise LoiIPA("Info.plist trong IPA thiếu CFBundleIdentifier")
        thu_muc_app = goc_app.rstrip("/").split("/")[-1]
        ten = (chuoi("CFBundleDisplayName") or chuoi("CFBundleName")
               or chuoi("CFBundleExecutable") or re.sub(r"(?i)\.app$", "", thu_muc_app))
        phien_ban = chuoi("CFBundleShortVersionString") or chuoi("CFBundleVersion") or "1.0"
        build = chuoi("CFBundleVersion")

        thiet_bi = []
        ho = plist.get("UIDeviceFamily")
        if not isinstance(ho, (list, tuple)):
            ho = [ho]
        for x in ho:
            try:
                x = int(x)
            except (TypeError, ValueError):
                continue
            if x in (1, 2) and x not in thiet_bi:
                thiet_bi.append(x)

        co_chu_ky = any(t.startswith(goc_app + "_CodeSignature/") for t in ten_tep)
        chung_chi = None
        tep_cc = goc_app + "embedded.mobileprovision"
        if tep_cc in ten_tep:
            try:
                chung_chi = doc_chung_chi(_doc_tep_trong_zip(z, tep_cc))
            except (LoiIPA, zipfile.BadZipFile, OSError, RuntimeError):
                chung_chi = None

        try:
            icon = _tim_icon(z, ten_tep, goc_app, plist)
        except Exception:
            icon = None

    return {
        "bundle_id": bundle_id,
        "ten": ten,
        "phien_ban": phien_ban,
        "build": build,
        "ios_toi_thieu": chuoi("MinimumOSVersion"),
        "thiet_bi": thiet_bi,
        "co_chu_ky": bool(co_chu_ky),
        "chung_chi": chung_chi,
    }, icon


# --------------------------------------------------------------------------
# GitHub API
# --------------------------------------------------------------------------

class LoiGitHub(Exception):
    pass


class _KhongTuChuyen(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class GitHub:
    def __init__(self, api, repo, token):
        self.api = api.rstrip("/")
        self.repo = repo
        self.token = token

    def _dau_de(self, them=None):
        h = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "tai-ipa",
        }
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        if them:
            h.update(them)
        return h

    def goi(self, cach, duong, than=None, thu_lai=3):
        """Gọi API. Trả về (mã trạng thái, dữ liệu JSON hoặc None)."""
        url = duong if duong.startswith("http") else self.api + duong
        du_lieu = json.dumps(than).encode("utf-8") if than is not None else None
        loi_cuoi = None
        for lan in range(thu_lai):
            yc = urllib.request.Request(url, data=du_lieu, method=cach, headers=self._dau_de(
                {"Content-Type": "application/json"} if du_lieu is not None else None))
            try:
                with urllib.request.urlopen(yc, timeout=60) as tl:
                    tho = tl.read()
                    return tl.status, (json.loads(tho.decode("utf-8")) if tho.strip() else None)
            except urllib.error.HTTPError as e:
                tho = e.read()
                try:
                    kq = json.loads(tho.decode("utf-8")) if tho.strip() else None
                except ValueError:
                    kq = {"message": tho.decode("utf-8", "replace")[:300]}
                if e.code in (429, 500, 502, 503, 504) and lan + 1 < thu_lai:
                    time.sleep(3 * (lan + 1))
                    loi_cuoi = e
                    continue
                return e.code, kq
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
                loi_cuoi = e
                if lan + 1 < thu_lai:
                    time.sleep(3 * (lan + 1))
                    continue
        raise LoiGitHub("không gọi được GitHub (%s %s): %s" % (cach, duong, loi_cuoi))

    def lay_het(self, duong):
        """Lấy toàn bộ danh sách (tự lật trang)."""
        tat_ca = []
        trang = 1
        while True:
            noi = "&" if "?" in duong else "?"
            ma, kq = self.goi("GET", "%s%sper_page=100&page=%d" % (duong, noi, trang))
            if ma != 200 or not isinstance(kq, list):
                raise LoiGitHub("GitHub trả về lỗi %s khi đọc %s: %s" % (
                    ma, duong, (kq or {}).get("message") if isinstance(kq, dict) else kq))
            tat_ca.extend(kq)
            if len(kq) < 100 or trang >= 50:
                return tat_ca
            trang += 1

    def tai_asset(self, asset, dich):
        """Tải một file trong release về đĩa. Trả về số byte đã tải."""
        loi = None
        for lan in range(3):
            try:
                return self._tai(asset, dich)
            except (urllib.error.URLError, http.client.HTTPException, OSError, LoiGitHub) as e:
                loi = e
                if lan < 2:
                    time.sleep(3 * (lan + 1))
        raise LoiGitHub("không tải được %s: %s" % (asset.get("name"), loi))

    def _tai(self, asset, dich):
        url = asset.get("browser_download_url")
        tl = None
        if url:
            try:
                tl = urllib.request.urlopen(
                    urllib.request.Request(url_ascii(url), headers={"User-Agent": "tai-ipa"}), timeout=120)
            except urllib.error.HTTPError as e:
                if e.code not in (401, 403, 404):
                    raise
                tl = None
        if tl is None:
            # Repo riêng tư: phải đi qua API kèm token, rồi tự theo link chuyển hướng
            # (không được gửi token sang máy chủ lưu file).
            if not asset.get("url"):
                raise LoiGitHub("không có link tải")
            mo = urllib.request.build_opener(_KhongTuChuyen)
            yc = urllib.request.Request(asset["url"], headers=self._dau_de(
                {"Accept": "application/octet-stream"}))
            try:
                tl = mo.open(yc, timeout=120)
            except urllib.error.HTTPError as e:
                dich_moi = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
                if not dich_moi:
                    raise LoiGitHub("GitHub trả về lỗi %s khi tải file" % e.code)
                tl = urllib.request.urlopen(
                    urllib.request.Request(url_ascii(dich_moi), headers={"User-Agent": "tai-ipa"}), timeout=120)
        tong = 0
        with tl, open(dich, "wb") as f:
            while True:
                khuc = tl.read(1024 * 1024)
                if not khuc:
                    break
                f.write(khuc)
                tong += len(khuc)
        can = asset.get("size")
        if isinstance(can, int) and can > 0 and tong != can:
            raise LoiGitHub("tải thiếu dữ liệu (%d/%d byte)" % (tong, can))
        return tong

    def tai_len_asset(self, upload_url, ten, duong_dan):
        """Gửi một file vào release (đính kèm). Trả về thông tin asset GitHub trả lại."""
        goc = str(upload_url).split("{")[0]
        u = urllib.parse.urlsplit(goc + "?name=" + urllib.parse.quote(ten, safe=""))
        co = os.path.getsize(duong_dan)
        lop = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        ket_noi = lop(u.netloc, timeout=600, blocksize=1024 * 1024)
        try:
            with open(duong_dan, "rb") as f:
                ket_noi.request("POST", u.path + "?" + u.query, body=f, headers=self._dau_de({
                    "Content-Type": "application/octet-stream", "Content-Length": str(co)}))
                tl = ket_noi.getresponse()
                tho = tl.read()
        except (http.client.HTTPException, OSError) as e:
            raise LoiGitHub("không gửi được file lên GitHub: %s" % e)
        finally:
            ket_noi.close()
        try:
            kq = json.loads(tho.decode("utf-8")) if tho.strip() else {}
        except ValueError:
            kq = {"message": tho.decode("utf-8", "replace")[:300]}
        if tl.status != 201 or not isinstance(kq, dict):
            raise LoiGitHub("GitHub không nhận file (lỗi %s: %s)" % (
                tl.status, kq.get("message") if isinstance(kq, dict) else kq))
        return kq


# --------------------------------------------------------------------------
# Kho dữ liệu: nhánh ipa-data lưu thông tin đã đọc của từng IPA
# --------------------------------------------------------------------------

def _git(*doi_so, cwd=None, kiem_tra=True):
    kq = subprocess.run(["git"] + list(doi_so), cwd=str(cwd) if cwd else None,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if kiem_tra and kq.returncode != 0:
        raise RuntimeError("git %s lỗi: %s" % (doi_so[0] if doi_so else "", kq.stderr.strip()[-400:]))
    return kq


NGUOI_GHI = ["-c", "user.name=github-actions[bot]",
             "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
             "-c", "commit.gpgsign=false"]


def tham_so_xac_thuc(token, url, may_chu):
    """Tham số để git gửi kèm token khi nói chuyện với GitHub (giống cách actions/checkout làm)."""
    if not (token and url.startswith("http")):
        return []
    ma = base64.b64encode(("x-access-token:%s" % token).encode()).decode()
    print("::add-mask::" + ma, flush=True)       # che chuỗi này trong nhật ký
    return ["-c", "http.%s/.extraheader=AUTHORIZATION: basic %s" % (may_chu.rstrip("/"), ma)]


class Kho:
    """Thư mục làm việc của nhánh ipa-data."""

    def __init__(self, thu_muc):
        self.thu_muc = Path(thu_muc)
        self.day_duoc = False       # có được phép đẩy lên GitHub không
        self._xac_thuc = []
        self.url = None

    # ---- git ----
    def mo(self, url, xac_thuc):
        """Lấy nhánh dữ liệu về. Không có nhánh thì bắt đầu từ thư mục trống."""
        self.url = url
        self._xac_thuc = list(xac_thuc or [])
        if self.thu_muc.exists():
            shutil.rmtree(str(self.thu_muc))
        self.thu_muc.mkdir(parents=True)
        try:
            _git("init", "-q", cwd=self.thu_muc)
            _git("remote", "add", "origin", url, cwd=self.thu_muc)
            ds = _git(*self._xac_thuc, "ls-remote", "--heads", "origin", NHANH_DU_LIEU,
                      cwd=self.thu_muc, kiem_tra=False)
            if ds.returncode != 0:
                canh_bao("Không đọc được nhánh %s (%s). Lần này sẽ đọc lại toàn bộ IPA."
                         % (NHANH_DU_LIEU, ds.stderr.strip()[-200:]))
                return
            if ds.stdout.strip():
                _git(*self._xac_thuc, "fetch", "-q", "--depth", "1", "origin",
                     "refs/heads/" + NHANH_DU_LIEU, cwd=self.thu_muc)
                _git("checkout", "-q", "-B", NHANH_DU_LIEU, "FETCH_HEAD", cwd=self.thu_muc)
            else:
                _git("checkout", "-q", "--orphan", NHANH_DU_LIEU, cwd=self.thu_muc)
            self.day_duoc = True
        except (RuntimeError, OSError) as e:
            canh_bao("Không mở được kho dữ liệu: %s. Lần này sẽ đọc lại toàn bộ IPA." % e)
            # dọn sạch để không dùng nhầm dữ liệu dở dang
            shutil.rmtree(str(self.thu_muc), ignore_errors=True)
            self.thu_muc.mkdir(parents=True, exist_ok=True)

    def day(self):
        """Lưu thay đổi lên nhánh dữ liệu. Lỗi thì chỉ cảnh báo (kho chỉ là bộ nhớ đệm)."""
        if not self.day_duoc:
            return False
        try:
            gt = self.thu_muc / "README.md"
            noi_dung = ("Nhánh này do máy tự tạo để nhớ thông tin các file IPA đã đọc.\n"
                        "Đừng sửa tay. Xoá nhánh này cũng không sao: lần chạy sau máy sẽ tự đọc lại.\n")
            if not gt.exists() or gt.read_text(encoding="utf-8") != noi_dung:
                gt.write_text(noi_dung, encoding="utf-8")
            _git("add", "-A", cwd=self.thu_muc)
            if not _git("status", "--porcelain", cwd=self.thu_muc).stdout.strip():
                return False
            _git(*NGUOI_GHI, "commit", "-q", "-m", "Cập nhật thông tin IPA", cwd=self.thu_muc)
            _git(*self._xac_thuc, "push", "-q", "origin", "HEAD:refs/heads/" + NHANH_DU_LIEU,
                 cwd=self.thu_muc)
            return True
        except (RuntimeError, OSError) as e:
            canh_bao("Không lưu được kho dữ liệu (%s). Link vẫn được tạo bình thường." % e)
            return False

    # ---- dữ liệu ----
    def _tm(self, asset_id):
        return self.thu_muc / "v" / str(int(asset_id))

    def doc(self, asset):
        """Trả về thông tin đã lưu nếu còn khớp với file trên GitHub, không thì None."""
        tep = self._tm(asset["id"]) / "info.json"
        try:
            tt = json.loads(tep.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(tt, dict):
            return None
        if (tt.get("phien_ban_du_lieu") != PHIEN_BAN_DU_LIEU
                or tt.get("asset_updated_at") != asset.get("updated_at")
                or tt.get("size") != asset.get("size")):
            return None
        return tt

    def icon(self, asset_id):
        tep = self._tm(asset_id) / "icon.png"
        return tep if tep.is_file() else None

    def ghi(self, asset, tt, icon):
        tm = self._tm(asset["id"])
        if tm.exists():
            shutil.rmtree(str(tm))
        tm.mkdir(parents=True)
        tt = dict(tt)
        tt.update({
            "phien_ban_du_lieu": PHIEN_BAN_DU_LIEU,
            "asset_id": asset["id"],
            "asset_updated_at": asset.get("updated_at"),
            "size": asset.get("size"),
            "co_icon": bool(icon),
        })
        if icon:
            (tm / "icon.png").write_bytes(icon)
        (tm / "info.json").write_text(
            json.dumps(tt, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return tt

    def xoa_thua(self, cac_id_con):
        goc = self.thu_muc / "v"
        if not goc.is_dir():
            return
        con = {str(int(i)) for i in cac_id_con}
        for tm in goc.iterdir():
            if tm.is_dir() and tm.name not in con:
                shutil.rmtree(str(tm), ignore_errors=True)


# --------------------------------------------------------------------------
# Gom danh sách IPA từ các release
# --------------------------------------------------------------------------

def thu_thap(gh, kho):
    """Đọc mọi file .ipa trong các release đã đăng.

    Trả về (danh sách mục, danh sách release). Mỗi mục = {release, asset, tt}.
    IPA nào chưa có trong kho thì tải về đọc rồi ghi vào kho.
    """
    cac_release = [rl for rl in gh.lay_het("/repos/%s/releases" % gh.repo) if isinstance(rl, dict)]
    muc = []
    con = []
    for rl in cac_release:
        if rl.get("draft"):
            continue
        for a in rl.get("assets") or []:
            ten = str(a.get("name") or "")
            if not ten.lower().endswith(".ipa"):
                continue
            if a.get("state") not in (None, "uploaded"):
                continue
            con.append(a["id"])
            tt = kho.doc(a)
            if tt is None:
                tt = _doc_asset_moi(gh, kho, a)
            muc.append({"release": rl, "asset": a, "tt": tt})
    kho.xoa_thua(con)
    return muc, cac_release


def _doc_asset_moi(gh, kho, asset):
    ten = asset.get("name")
    ghi_log("Đọc file mới: %s (%s)" % (ten, dung_luong(asset.get("size"))))
    tam = tempfile.NamedTemporaryFile(prefix="tai-ipa-", suffix=".ipa", delete=False)
    tam.close()
    try:
        try:
            gh.tai_asset(asset, tam.name)
            tt, icon = doc_ipa(tam.name)
            tt["ok"] = True
            tt["loi"] = None
        except LoiIPA as e:
            canh_bao("%s: %s" % (ten, e))
            tt, icon = {"ok": False, "loi": str(e)}, None
        except (zipfile.BadZipFile, zlib.error, struct.error, ValueError, KeyError,
                IndexError, TypeError, RuntimeError, MemoryError, EOFError) as e:
            canh_bao("%s: lỗi khi đọc file (%s: %s)" % (ten, type(e).__name__, e))
            tt, icon = {"ok": False, "loi": "file IPA bị hỏng hoặc có cấu trúc lạ (%s)" % type(e).__name__}, None
        except LoiGitHub as e:
            # lỗi mạng tạm thời: không ghi vào kho để lần sau thử lại
            canh_bao("%s: %s" % (ten, e))
            return {"ok": False, "loi": str(e), "tam_thoi": True,
                    "asset_id": asset["id"], "size": asset.get("size")}
    finally:
        try:
            os.unlink(tam.name)
        except OSError:
            pass
    return kho.ghi(asset, tt, icon)


def luc_dang(m):
    """Thời điểm một bản tới tay người dùng: lúc up file hoặc lúc đăng release, lấy mốc muộn hơn."""
    a, rl = m["asset"], m["release"]
    return max(str(a.get("created_at") or a.get("updated_at") or ""), str(rl.get("published_at") or ""))


def xep_ung_dung(muc, cau_hinh):
    """Gom các bản theo bundle id. Trả về danh sách ứng dụng, mới nhất đứng đầu."""
    theo_id = {}
    for m in muc:
        if not m["tt"].get("ok"):
            continue
        theo_id.setdefault(m["tt"]["bundle_id"], []).append(m)

    def khoa(m):
        return (luc_dang(m), m["asset"]["id"])

    rieng = {str(k).strip().lower(): v for k, v in (cau_hinh.get("duong_dan") or {}).items()}
    da_dung = {"v", "assets", "tai-len"}
    ung_dung = []
    for bundle_id in sorted(theo_id):
        cac_ban = sorted(theo_id[bundle_id], key=khoa, reverse=True)
        chinh_thuc = [m for m in cac_ban if not m["release"].get("prerelease")]
        moi_nhat = (chinh_thuc or cac_ban)[0]
        goc = lam_duong_dan(rieng.get(bundle_id.lower()) or bundle_id)
        duong = goc
        so = 2
        while duong in da_dung:
            duong = "%s-%d" % (goc, so)
            so += 1
        da_dung.add(duong)
        for m in cac_ban:
            m["duong_dan_app"] = duong
            m["la_moi_nhat"] = m is moi_nhat
            m["ban_moi_nhat"] = moi_nhat
        ung_dung.append({"bundle_id": bundle_id, "duong_dan": duong,
                         "moi_nhat": moi_nhat, "cac_ban": cac_ban})
    ung_dung.sort(key=lambda u: khoa(u["moi_nhat"]), reverse=True)
    return ung_dung


# --------------------------------------------------------------------------
# Cấu hình và địa chỉ trang
# --------------------------------------------------------------------------

CAU_HINH_MAC_DINH = {
    "tieu_de": "Tải ứng dụng",
    "hien_danh_sach": True,
    "duong_dan": {},
    "ipa_trong_trang": False,
    "trang_tai_len": True,
}


def doc_cau_hinh(tep):
    ch = dict(CAU_HINH_MAC_DINH)
    try:
        doc = json.loads(Path(tep).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return ch
    except (OSError, ValueError) as e:
        canh_bao("File cau-hinh.json viết sai (%s). Tạm dùng cấu hình mặc định." % e)
        return ch
    if not isinstance(doc, dict):
        canh_bao("File cau-hinh.json viết sai. Tạm dùng cấu hình mặc định.")
        return ch
    if isinstance(doc.get("tieu_de"), str) and doc["tieu_de"].strip():
        ch["tieu_de"] = doc["tieu_de"].strip()[:80]
    if isinstance(doc.get("hien_danh_sach"), bool):
        ch["hien_danh_sach"] = doc["hien_danh_sach"]
    if isinstance(doc.get("ipa_trong_trang"), bool):
        ch["ipa_trong_trang"] = doc["ipa_trong_trang"]
    if isinstance(doc.get("trang_tai_len"), bool):
        ch["trang_tai_len"] = doc["trang_tai_len"]
    if isinstance(doc.get("duong_dan"), dict):
        ch["duong_dan"] = {str(k): str(v) for k, v in doc["duong_dan"].items()
                           if isinstance(v, str) and v.strip()}
    return ch


def trang_thai_pages(gh):
    """Hỏi GitHub xem Pages đang đặt thế nào.

    Trả về (trạng thái, địa chỉ trang hoặc None, tên miền riêng hoặc None). Trạng thái:
      "bat"        đã bật và lấy trang từ nhánh gh-pages (cách mặc định)
      "actions"    đã bật và nhận trang do GitHub Actions đăng lên (cách dành cho file lớn)
      "sai-nguon"  đã bật nhưng lấy trang từ nhánh hoặc thư mục khác
      "tat"        chưa bật
      "khong-ro"   không hỏi được
    """
    ma, kq = gh.goi("GET", "/repos/%s/pages" % gh.repo)
    if ma == 200 and isinstance(kq, dict):
        dia_chi = kq.get("html_url") if isinstance(kq.get("html_url"), str) else None
        ten_mien = kq.get("cname") if isinstance(kq.get("cname"), str) and kq.get("cname").strip() else None
        ten_mien = ten_mien.strip() if ten_mien else None
        if kq.get("build_type") == "workflow":
            return "actions", dia_chi, ten_mien
        nguon = kq.get("source") if isinstance(kq.get("source"), dict) else {}
        dung = nguon.get("branch") == NHANH_TRANG and nguon.get("path") in ("/", "", None)
        return ("bat" if dung else "sai-nguon"), dia_chi, ten_mien
    if ma == 404:
        return "tat", None, None
    return "khong-ro", None, None


def dia_chi_trang(gh, tu_pages):
    """Địa chỉ gốc của trang, luôn là https và kết thúc bằng dấu /."""
    url = (os.environ.get("SITE_URL") or "").strip() or tu_pages
    if not url:
        chu, _, ten = gh.repo.partition("/")
        if ten.lower() == chu.lower() + ".github.io":
            url = "https://%s.github.io/" % chu.lower()
        else:
            url = "https://%s.github.io/%s/" % (chu.lower(), ten)
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    if not url.startswith("https://"):
        url = "https://" + url
    return url.rstrip("/") + "/"


def link_cai(url_manifest):
    return "itms-services://?action=download-manifest&url=" + url_manifest


# --------------------------------------------------------------------------
# Dựng trang web
# --------------------------------------------------------------------------

TEN_LOAI = {
    "enterprise": "Doanh nghiệp (máy nào cũng cài được)",
    "adhoc": "Ad Hoc (chỉ máy đã đăng ký)",
    "development": "Development (chỉ máy đã đăng ký)",
    "appstore": "App Store (không cài qua link được)",
}


def da_het_han(chuoi, luc=None):
    d = doc_gio(chuoi)
    if not d:
        return False
    return (luc or dt.datetime.now(dt.timezone.utc)) > d


def tao_manifest(url_ipa, tt, url_icon):
    """File manifest.plist mà iPhone đọc khi bấm link cài (itms-services)."""
    tai_san = [
        {"kind": "software-package", "url": url_ipa},
        {"kind": "display-image", "url": url_icon},
        {"kind": "full-size-image", "url": url_icon},
    ]
    return plistlib.dumps({
        "items": [{
            "assets": tai_san,
            "metadata": {
                "bundle-identifier": tt["bundle_id"],
                "bundle-version": tt.get("phien_ban") or "1.0",
                "kind": "software",
                "platform-identifier": "com.apple.platform.iphoneos",
                "title": tt.get("ten") or tt["bundle_id"],
            },
        }],
    }, fmt=plistlib.FMT_XML, sort_keys=False)


def icon_chu(tt):
    """Icon thay thế (SVG) khi IPA không có icon đọc được."""
    ten = (tt.get("ten") or "?").strip() or "?"
    mau = int(hashlib.sha1(tt.get("bundle_id", ten).encode("utf-8")).hexdigest()[:6], 16) % 360
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
            '<rect width="120" height="120" fill="hsl(%d 62%% 46%%)"/>'
            '<text x="60" y="60" dy=".35em" text-anchor="middle" fill="#fff" '
            'font-family="system-ui,-apple-system,sans-serif" font-size="64" font-weight="700">%s</text>'
            '</svg>') % (mau, esc(ten[0].upper()))


def icon_png_thay_the(tt, co=180):
    """Ảnh PNG đơn giản (nền màu + vòng tròn trắng) dùng khi IPA không có icon đọc được.

    iOS cần ảnh trong manifest để cài qua link, nên luôn phải có một ảnh PNG.
    """
    import colorsys
    ten = (tt.get("ten") or "?").strip() or "?"
    mau = int(hashlib.sha1(tt.get("bundle_id", ten).encode("utf-8")).hexdigest()[:6], 16) % 360
    r, g, b = [int(round(x * 255)) for x in colorsys.hls_to_rgb(mau / 360.0, 0.46, 0.62)]
    tam = (co - 1) / 2.0
    ngoai, trong = co * 0.30, co * 0.19
    dong = bytearray()
    for y in range(co):
        dong.append(0)
        for x in range(co):
            d = ((x - tam) ** 2 + (y - tam) ** 2) ** 0.5
            # độ phủ của vòng trắng tại điểm này (làm mềm mép 1 điểm ảnh)
            phu = max(0.0, min(1.0, ngoai - d + 0.5)) * max(0.0, min(1.0, d - trong + 0.5))
            dong.append(int(round(r + (255 - r) * phu)))
            dong.append(int(round(g + (255 - g) * phu)))
            dong.append(int(round(b + (255 - b) * phu)))
    ihdr = struct.pack(">IIBBBBB", co, co, 8, 2, 0, 0, 0)
    return (DAU_PNG + _khuc(b"IHDR", ihdr) + _khuc(b"IDAT", zlib.compress(bytes(dong), 9))
            + _khuc(b"IEND", b""))


def ma_qr(url):
    """Mã QR dạng SVG chèn thẳng vào trang. Lỗi thì trả về chuỗi rỗng."""
    try:
        import segno
        dem = io.BytesIO()
        segno.make(url, error="m").save(dem, kind="svg", scale=1, border=2, xmldecl=False,
                                        svgns=True, nl=False, omitsize=True, dark="#000", light=None)
        svg = dem.getvalue().decode("utf-8")
        return svg.replace("<svg ", '<svg role="img" aria-label="Mã QR mở trang này" ', 1)
    except Exception as e:      # mã QR chỉ là tiện ích thêm
        canh_bao("Không vẽ được mã QR: %s" % e)
        return ""


_BO_MAU = {}


def _mau(ten):
    if ten not in _BO_MAU:
        _BO_MAU[ten] = (THU_MUC_MAU / ten).read_text(encoding="utf-8")
    return _BO_MAU[ten]


def _khung(tieu_de, mo_ta, than, og_anh=None, icon=None, icon_may=None, nen_quang=None, an_khoi_google=True):
    dau = [
        '<!doctype html>',
        '<html lang="vi">',
        '<head>',
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        '<title>%s</title>' % esc(tieu_de),
        '<meta name="description" content="%s">' % esc(mo_ta),
        '<meta name="format-detection" content="telephone=no">',
        '<meta property="og:type" content="website">',
        '<meta property="og:title" content="%s">' % esc(tieu_de),
        '<meta property="og:description" content="%s">' % esc(mo_ta),
    ]
    if an_khoi_google:
        dau.append('<meta name="robots" content="noindex">')
    if og_anh:
        dau.append('<meta property="og:image" content="%s">' % esc(og_anh))
    if icon:
        dau.append('<link rel="icon" href="%s">' % esc(icon))
    if icon_may:
        dau.append('<link rel="apple-touch-icon" href="%s">' % esc(icon_may))
    dau.append('<style>%s</style>' % _mau("kieu.css"))
    dau.append('</head>')
    dau.append('<body>')
    if nen_quang:
        dau.append('<div class="nen-quang" aria-hidden="true"><i style="background-image:url(%s)"></i></div>'
                   % esc(nen_quang))
    return "\n".join(dau) + "\n" + than + "\n<script>%s</script>\n</body>\n</html>\n" % _mau("trang.js")


def trang_cai_dat(m, ung_dung, site, cau_hinh, la_trang_app, url_trang, ten_icon):
    """HTML của trang cài đặt cho một bản (m). la_trang_app: trang chung của ứng dụng."""
    tt = m["tt"]
    a = m["asset"]
    rl = m["release"]
    cc = tt.get("chung_chi") or {}
    ten = tt.get("ten") or tt["bundle_id"]
    goc = "../" if la_trang_app else "../../"
    url_manifest = "%sv/%d/manifest.plist" % (site, a["id"])
    het_han = cc.get("het_han")
    da_het = da_het_han(het_han)
    loai = cc.get("loai")

    p = []
    p.append('<main class="trang">')

    if not la_trang_app and not m.get("la_moi_nhat"):
        moi = m["ban_moi_nhat"]
        p.append('<p class="luu-y">Đây là bản cũ. Bản mới nhất là <a href="%s%s/">%s</a>.</p>'
                 % (goc, esc(m["duong_dan_app"]), esc(phien_ban_day_du(moi["tt"]))))
    elif not la_trang_app and rl.get("prerelease"):
        p.append('<p class="luu-y">Đây là bản thử nghiệm.</p>')

    p.append('<header class="dau">')
    p.append('<img class="bieu-tuong" src="%s" width="104" height="104" alt="">' % esc(ten_icon))
    p.append('<div class="ten-khoi"><h1>%s</h1><p class="phu">Phiên bản %s</p></div>'
             % (esc(ten), esc(phien_ban_day_du(tt))))
    p.append('</header>')

    # --- cảnh báo cố định ---
    p.append('<p class="luu-y do" id="bao-het-han"%s>Chứng chỉ của bản này đã hết hạn nên không cài được nữa. '
             'Hãy xin link bản mới.</p>' % ("" if da_het else " hidden"))
    if loai == "appstore":
        p.append('<p class="luu-y do">Bản này ký kiểu App Store nên không cài qua link được.</p>')
    elif not tt.get("co_chu_ky"):
        p.append('<p class="luu-y do">File này chưa được ký nên iPhone sẽ không cho cài.</p>')

    # --- khối hành động ---
    p.append('<section class="hanh-dong">')
    p.append('<div class="luu-y" id="bao-safari" hidden>'
             '<p><b>Trang đang mở trong <span id="ten-app">ứng dụng khác</span>, chưa cài được ở đây.</b> '
             'Bấm nút ba chấm hoặc nút chia sẻ rồi chọn “Mở bằng Safari”. '
             'Hoặc sao chép link, mở Safari và dán vào.</p>'
             '<button class="nut nut-phu" type="button" data-sao-chep>Sao chép link</button></div>')
    p.append('<a class="nut" id="nut-cai" href="%s">Cài đặt</a>' % esc(link_cai(url_manifest)))
    p.append('<p class="goi-y" id="goi-y">Mở trang này bằng Safari trên iPhone hoặc iPad rồi bấm Cài đặt.</p>')

    buoc = ['Bấm “Cài đặt” trong bảng iPhone vừa hiện.',
            'Về màn hình chính và chờ %s tải xong.' % esc(ten)]
    if loai == "enterprise":
        nhom = ' có tên “%s”' % esc(cc["ten_nhom"]) if cc.get("ten_nhom") else ""
        buoc.append('Lần đầu mở, nếu iPhone báo nhà phát triển không đáng tin cậy: vào Cài đặt, '
                    'Cài đặt chung, Quản lý VPN &amp; Thiết bị, bấm vào dòng%s rồi bấm Tin cậy.' % nhom)
    elif loai in ("adhoc", "development"):
        buoc.append('Nếu iPhone báo không thể cài đặt: máy của bạn chưa được đăng ký cho bản này, '
                    'hãy báo người gửi link.')
    p.append('<div class="luu-y" id="buoc" hidden><p><b>Đã gửi yêu cầu cài cho iPhone.</b></p><ol>%s</ol></div>'
             % "".join("<li>%s</li>" % b for b in buoc))

    qr = ma_qr(url_trang)
    p.append('<div class="may-khac" id="may-khac">')
    if qr:
        p.append('<div class="qr">%s</div>' % qr)
    p.append('<div><p><b>Link này dành cho iPhone và iPad.</b> %s</p>'
             '<button class="nut nut-phu" type="button" data-sao-chep>Sao chép link</button></div>'
             % ('Quét mã bằng camera iPhone để mở trang này trên máy.' if qr
                else 'Hãy mở trang này bằng Safari trên iPhone.'))
    p.append('</div>')
    p.append('</section>')

    # --- thông tin ---
    hang = [("Phiên bản", esc(phien_ban_day_du(tt))),
            ("Dung lượng", esc(dung_luong(a.get("size"))))]
    if tt.get("ios_toi_thieu"):
        hang.append(("Cần", "iOS %s trở lên" % esc(tt["ios_toi_thieu"])))
    tb = tt.get("thiet_bi") or []
    if tb:
        hang.append(("Chạy trên", " và ".join({1: "iPhone", 2: "iPad"}[x] for x in tb if x in (1, 2))))
    ngay = ngay_vn(luc_dang(m))
    if ngay:
        hang.append(("Cập nhật", esc(ngay)))
    if het_han:
        hang.append(("Chứng chỉ dùng đến",
                     '<span id="han" data-het-han="%s">%s</span>' % (esc(het_han), esc(ngay_vn(het_han)))))
    p.append('<dl class="thong-tin">%s</dl>'
             % "".join("<div><dt>%s</dt><dd>%s</dd></div>" % h for h in hang))

    # --- trợ giúp ---
    p.append('<section class="tro-giup">')
    p.append('<h2>Cài không được?</h2>')
    p.append('<details><summary>Bấm Cài đặt mà không thấy gì</summary>'
             '<p>Sau khi bấm, app tải ở màn hình chính chứ không hiện trong Safari. Hãy về màn hình chính xem.</p>'
             '<p>Link cài chỉ chạy trong Safari. Nếu bạn đang mở trong Zalo, Messenger, Facebook hay Chrome: '
             'sao chép link trang này, mở Safari rồi dán vào.</p></details>')
    ly_do = ['Mạng yếu: thử lại bằng Wi-Fi.', 'Máy sắp hết dung lượng: xoá bớt rồi thử lại.']
    if tt.get("ios_toi_thieu"):
        ly_do.append('Máy đang chạy iOS thấp hơn %s.' % esc(tt["ios_toi_thieu"]))
    if loai in ("adhoc", "development"):
        ly_do.append('Máy chưa được đăng ký cho bản này: báo người gửi link.')
    ly_do.append('Chứng chỉ đã hết hạn hoặc bị thu hồi: báo người gửi link để lấy bản mới.')
    p.append('<details><summary>iPhone báo không thể cài đặt hoặc không thể tải về</summary><ul>%s</ul></details>'
             % "".join("<li>%s</li>" % x for x in ly_do))
    if loai == "enterprise" or not loai:
        nhom = ' có tên “%s”' % esc(cc["ten_nhom"]) if cc.get("ten_nhom") else " của nhà phát triển"
        p.append('<details><summary>Mở app thì báo nhà phát triển không đáng tin cậy</summary>'
                 '<p>Vào Cài đặt, Cài đặt chung, Quản lý VPN &amp; Thiết bị. Bấm vào dòng%s, '
                 'bấm Tin cậy rồi mở lại app.</p></details>' % nhom)
    p.append('<p class="tai-tep"><a href="%s" rel="nofollow">Tải file .ipa (%s)</a></p>'
             % (esc(m["url_ipa"]), esc(dung_luong(a.get("size")))))
    p.append('</section>')

    # --- bản cũ ---
    if la_trang_app:
        cu = [x for x in ung_dung["cac_ban"] if x is not m]
        if cu:
            p.append('<section><h2>Bản khác</h2><ul class="ban-cu">')
            for x in cu[:30]:
                nhan = "Phiên bản " + phien_ban_day_du(x["tt"])
                if x["release"].get("prerelease"):
                    nhan += ", bản thử nghiệm"
                p.append('<li><a href="../v/%d/"><span>%s</span><span class="phu">%s</span></a></li>'
                         % (x["asset"]["id"], esc(nhan), esc(ngay_vn(luc_dang(x)))))
            p.append('</ul></section>')
    if cau_hinh.get("hien_danh_sach"):
        p.append('<p class="chan"><a href="%s">Tất cả ứng dụng</a></p>' % goc)
    p.append('</main>')

    tieu_de = "Tải %s cho iPhone, iPad" % ten
    mo_ta = "Phiên bản %s, %s. Mở bằng Safari trên iPhone để cài." % (
        phien_ban_day_du(tt), dung_luong(a.get("size")))
    return _khung(tieu_de, mo_ta, "\n".join(p), og_anh=url_trang + "icon.png", icon=ten_icon,
                  icon_may=url_trang + "icon.png", nen_quang=ten_icon)


def trang_danh_sach(cac_ung_dung, cau_hinh):
    p = ['<main class="trang">', '<header class="dau dau-ds"><h1>%s</h1></header>' % esc(cau_hinh["tieu_de"])]
    if not cau_hinh.get("hien_danh_sach"):
        p.append('<p class="phu">Hãy mở đúng link cài đặt bạn được gửi.</p>')
    elif not cac_ung_dung:
        p.append('<p class="phu">Chưa có ứng dụng nào. Chủ trang cần up file .ipa đã ký vào mục Releases '
                 'của repo, link cài sẽ tự hiện ở đây.</p>')
    else:
        p.append('<ul class="ds">')
        for u in cac_ung_dung:
            m = u["moi_nhat"]
            tt = m["tt"]
            p.append('<li><a href="%s/"><img src="%s/%s" width="60" height="60" alt="" loading="lazy">'
                     '<span><b>%s</b><span class="phu">Phiên bản %s, cập nhật %s</span></span></a></li>'
                     % (esc(u["duong_dan"]), esc(u["duong_dan"]), esc(m["ten_icon"]),
                        esc(tt.get("ten") or tt["bundle_id"]), esc(phien_ban_day_du(tt)),
                        esc(ngay_vn(luc_dang(m)))))
        p.append('</ul>')
    p.append('</main>')
    return _khung(cau_hinh["tieu_de"], "Link cài đặt ứng dụng cho iPhone và iPad.", "\n".join(p))


def trang_404(cau_hinh, site):
    # GitHub Pages hiện trang này cho mọi đường dẫn sai, nên link về trang chủ phải là link đầy đủ
    than = ('<main class="trang"><header class="dau dau-ds"><h1>Không tìm thấy trang này</h1></header>'
            '<p class="phu">Link có thể đã bị gỡ hoặc gõ sai. Hãy xin lại link từ người gửi.</p>%s</main>'
            % ('<p class="chan"><a href="%s">Tất cả ứng dụng</a></p>' % esc(site)
               if cau_hinh.get("hien_danh_sach") else ""))
    return _khung("Không tìm thấy trang", "Link không tồn tại.", than)


def trang_tai_len(thong_tin):
    """Trang tải IPA lên thẳng từ trình duyệt.

    Trang dùng token do chủ repo dán vào (chỉ lưu trong trình duyệt của họ) để gửi file lên GitHub
    theo từng khúc; workflow tai-len.yml ghép lại và đăng. thong_tin: cấu hình đưa cho phần JS.
    """
    doan_cau_hinh = "window.TAI_IPA = %s;" % json.dumps(thong_tin, ensure_ascii=False).replace("</", "<\\/")
    doan_chinh = _mau("tai-len.js")

    def bam(doan):
        return "'sha256-%s'" % base64.b64encode(hashlib.sha256(doan.encode("utf-8")).digest()).decode("ascii")

    # Trang này giữ token của chủ repo, nên khoá chặt: chỉ đúng hai đoạn mã dưới đây được chạy,
    # và trang chỉ được phép nói chuyện với máy chủ API của GitHub.
    u = urllib.parse.urlsplit(str(thong_tin.get("api") or ""))
    nguon_api = "%s://%s" % (u.scheme, u.netloc)
    chinh_sach = ("default-src 'none'; script-src %s %s; style-src 'unsafe-inline'; connect-src %s; "
                  "img-src 'self' data:; base-uri 'none'; form-action 'none'"
                  % (bam(doan_cau_hinh), bam(doan_chinh), nguon_api))
    dau = [
        '<!doctype html>',
        '<html lang="vi">',
        '<head>',
        '<meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" content="%s">' % esc(chinh_sach),
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        '<title>Tải IPA lên</title>',
        '<link rel="icon" href="data:,">',
        '<meta name="robots" content="noindex, nofollow">',
        '<meta name="referrer" content="no-referrer">',
        '<meta name="format-detection" content="telephone=no">',
        '<style>%s\n%s</style>' % (_mau("kieu.css"), _mau("tai-len.css")),
        '</head>',
        '<body>',
    ]
    return ("\n".join(dau) + "\n" + _mau("tai-len.html")
            + "\n<script>%s</script>\n<script>%s</script>\n</body>\n</html>\n" % (doan_cau_hinh, doan_chinh))


def ma_noi_dung(thu_muc):
    """Mã băm của toàn bộ nội dung trang: nội dung không đổi thì mã không đổi."""
    thu_muc = Path(thu_muc)
    bam = hashlib.sha256()
    for tep in sorted(t for t in thu_muc.rglob("*") if t.is_file()):
        ten = tep.relative_to(thu_muc).as_posix()
        if ten == TEP_DAU_VET or ten == ".git" or ten.startswith(".git/"):
            continue
        bam.update(ten.encode("utf-8") + b"\0")
        with open(str(tep), "rb") as f:
            for khuc in iter(lambda: f.read(1024 * 1024), b""):
                bam.update(khuc)
        bam.update(b"\0")
    return bam.hexdigest()[:24]


def dung_trang(cac_ung_dung, site, cau_hinh, kho, dich, gh=None, ten_mien=None,
               gioi_han_tep=None, tai_len_html=None):
    """Ghi toàn bộ trang web vào thư mục dich.

    ten_mien: tên miền riêng đang gắn với trang (nếu có), để giữ lại file CNAME.
    gioi_han_tep: cỡ lớn nhất của một file IPA được chép vào trang (None = không giới hạn từng file).
    tai_len_html: nội dung trang tải lên (None = không tạo trang đó).
    Trả về (số byte IPA đã chép vào trang, mã của lần dựng này).
    """
    dich = Path(dich)
    if dich.exists():
        shutil.rmtree(str(dich))
    (dich / "v").mkdir(parents=True)
    da_chep = 0

    for u in cac_ung_dung:
        for m in u["cac_ban"]:
            a = m["asset"]
            tt = m["tt"]
            tm_ban = dich / "v" / str(a["id"])
            tm_ban.mkdir(parents=True)

            # icon
            nguon_icon = kho.icon(a["id"])
            if nguon_icon:
                m["ten_icon"] = "icon.png"
                shutil.copyfile(str(nguon_icon), str(tm_ban / "icon.png"))
            else:
                # trang web dùng icon chữ (SVG); manifest và ảnh xem trước link dùng PNG
                m["ten_icon"] = "icon.svg"
                (tm_ban / "icon.svg").write_text(icon_chu(tt), encoding="utf-8")
                (tm_ban / "icon.png").write_bytes(icon_png_thay_the(tt))

            # link tới file IPA: mặc định là link của GitHub Releases
            m["url_ipa"] = url_ascii(a["browser_download_url"])
            if (cau_hinh.get("ipa_trong_trang") and m["la_moi_nhat"] and gh is not None
                    and isinstance(a.get("size"), int)):
                if gioi_han_tep is not None and a["size"] > gioi_han_tep:
                    canh_bao("%s nặng %s, quá mức %s của cách đăng trang hiện tại nên không chép vào trang, "
                             "dùng link Releases thay thế. Muốn chép file lớn hơn: xem mục “File lớn” trong README."
                             % (a.get("name"), dung_luong(a["size"]), dung_luong(gioi_han_tep)))
                elif da_chep + a["size"] <= GIOI_HAN_TRANG:
                    ten_tep = lam_duong_dan(re.sub(r"(?i)\.ipa$", "", a.get("name") or "app"), "app") + ".ipa"
                    try:
                        gh.tai_asset(a, str(tm_ban / ten_tep))
                        da_chep += a["size"]
                        m["url_ipa"] = "%sv/%d/%s" % (site, a["id"], ten_tep)
                    except LoiGitHub as e:
                        canh_bao("Không chép được %s vào trang (%s). Dùng link Releases thay thế."
                                 % (a.get("name"), e))
                        try:
                            (tm_ban / ten_tep).unlink()
                        except OSError:
                            pass
                else:
                    canh_bao("%s quá lớn để chép vào trang (GitHub Pages giới hạn khoảng 1 GB). "
                             "Dùng link Releases thay thế." % a.get("name"))

            url_ban = "%sv/%d/" % (site, a["id"])
            (tm_ban / "manifest.plist").write_bytes(tao_manifest(m["url_ipa"], tt, url_ban + "icon.png"))
            (tm_ban / "index.html").write_text(
                trang_cai_dat(m, u, site, cau_hinh, False, url_ban, m["ten_icon"]), encoding="utf-8")

        # trang chung của ứng dụng = bản mới nhất
        m = u["moi_nhat"]
        tm_app = dich / u["duong_dan"]
        tm_app.mkdir(parents=True)
        for ten_tep in {m["ten_icon"], "icon.png"}:
            shutil.copyfile(str(dich / "v" / str(m["asset"]["id"]) / ten_tep), str(tm_app / ten_tep))
        shutil.copyfile(str(dich / "v" / str(m["asset"]["id"]) / "manifest.plist"), str(tm_app / "manifest.plist"))
        (tm_app / "index.html").write_text(
            trang_cai_dat(m, u, site, cau_hinh, True, "%s%s/" % (site, u["duong_dan"]), m["ten_icon"]),
            encoding="utf-8")

    (dich / "index.html").write_text(trang_danh_sach(cac_ung_dung, cau_hinh), encoding="utf-8")
    (dich / "404.html").write_text(trang_404(cau_hinh, site), encoding="utf-8")
    if tai_len_html:
        (dich / "tai-len").mkdir()
        (dich / "tai-len" / "index.html").write_text(tai_len_html, encoding="utf-8")
    (dich / ".nojekyll").write_bytes(b"")       # bảo GitHub Pages đưa file lên nguyên trạng
    if ten_mien:
        # GitHub lưu tên miền riêng trong file CNAME của nhánh; thiếu file này là mất tên miền
        (dich / "CNAME").write_text(ten_mien + "\n", encoding="utf-8")
    ma = ma_noi_dung(dich)
    (dich / TEP_DAU_VET).write_text(ma + "\n", encoding="utf-8")
    return da_chep, ma


# --------------------------------------------------------------------------
# Đăng trang lên GitHub Pages (nhánh gh-pages)
# --------------------------------------------------------------------------

def day_nhanh_trang(thu_muc, url, xac_thuc):
    """Đẩy thư mục trang lên nhánh gh-pages thành một commit duy nhất, thay cho bản cũ.

    Không giữ lịch sử để repo không phình ra. Lỗi thì ném RuntimeError.
    """
    tm = Path(thu_muc)
    shutil.rmtree(str(tm / ".git"), ignore_errors=True)
    _git("init", "-q", cwd=tm)
    _git("checkout", "-q", "--orphan", NHANH_TRANG, cwd=tm)
    _git("add", "-A", cwd=tm)
    _git(*NGUOI_GHI, "commit", "-q", "-m", "Cập nhật trang tải", cwd=tm)
    _git(*xac_thuc, "push", "-q", "--force", url, "HEAD:refs/heads/" + NHANH_TRANG, cwd=tm)


def doc_dau_vet(url_kiem):
    """Đọc mã lần dựng mà trang web đang chạy. Không đọc được thì trả về None."""
    try:
        yc = urllib.request.Request(
            "%s%s?t=%d" % (url_kiem, TEP_DAU_VET, int(time.time() * 1000)),
            headers={"User-Agent": "tai-ipa", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(yc, timeout=20) as tl:
            return tl.read(200).decode("utf-8", "replace").strip()
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return None


def cho_trang_len(gh, url_kiem, ma, toi_da, duoc_nhac=True):
    """Chờ GitHub Pages dựng xong. Trả về True khi trang web đã chạy đúng bản vừa đẩy lên.

    duoc_nhac: nếu chờ lâu chưa thấy thì nhắc GitHub dựng lại một lần.
    """
    bat_dau = time.time()
    da_nhac = not duoc_nhac
    while True:
        if doc_dau_vet(url_kiem) == ma:
            return True
        da_qua = time.time() - bat_dau
        if da_qua >= toi_da:
            return False
        if not da_nhac and da_qua >= min(90.0, toi_da / 2.0):
            # Thường GitHub tự dựng lại ngay khi nhánh đổi. Nếu chưa thấy thì nhắc một lần.
            da_nhac = True
            try:
                ma_tl, _kq = gh.goi("POST", "/repos/%s/pages/builds" % gh.repo, thu_lai=1)
                ghi_log("Trang chưa lên, đã nhắc GitHub dựng lại (mã trả về %s)." % ma_tl)
            except LoiGitHub:
                pass
        time.sleep(max(0.5, min(6.0, toi_da / 30.0)))


# --------------------------------------------------------------------------
# Ghi link vào phần mô tả release
# --------------------------------------------------------------------------

DONG_TRANG_RIENG = "- Trang riêng của bản này: "      # có dòng này nghĩa là release đã được ghi link

HUONG_DAN_BAT_PAGES = ("Vào **Settings** của repo, chọn **Pages**. Ở mục **Source** chọn "
                       "**Deploy from a branch**, ô **Branch** chọn **gh-pages** và **/ (root)**, bấm **Save**. "
                       "Sau đó vào tab **Actions**, chọn **Tạo link tải IPA**, bấm **Run workflow**.")


GOI_Y_MOI_TRUONG = ("Nếu lỗi ghi “not allowed to deploy to github-pages”: vào **Settings**, **Environments**, "
                    "**github-pages**, mục **Deployment branches and tags**, thêm nhánh chính (main).")


def khoi_ghi_chu(cac_muc, site, tinh_trang, url_lan_chay=None, goi_y=None):
    """Đoạn chữ chèn vào mô tả của một release. cac_muc: các IPA trong release đó."""
    d = ["### Link tải cho iPhone, iPad", ""]
    if tinh_trang == "loi":
        d.append("Đăng trang bị lỗi nên link chưa cập nhật."
                 + (" Xem chi tiết: %s" % url_lan_chay if url_lan_chay else "")
                 + (" " + goi_y if goi_y else ""))
        return "\n".join(d)
    if tinh_trang == "tat":
        d.append("Chưa tạo được link vì GitHub Pages chưa bật. " + HUONG_DAN_BAT_PAGES)
        return "\n".join(d)
    if tinh_trang == "sai-nguon":
        d.append("Chưa tạo được link vì GitHub Pages đang lấy trang từ chỗ khác, không phải nhánh gh-pages. "
                 + HUONG_DAN_BAT_PAGES)
        return "\n".join(d)
    if tinh_trang == "cho":
        d.append("GitHub đang dựng trang. Nếu link chưa mở được, chờ vài phút rồi thử lại.")
        d.append("")

    for m in cac_muc:
        tt = m["tt"]
        a = m["asset"]
        if not tt.get("ok"):
            d.append("**%s**: không tạo được link. Lý do: %s"
                     % (md(a.get("name")), md(tt.get("loi") or "không rõ")))
            d.append("")
            continue
        cc = tt.get("chung_chi") or {}
        d.append("**%s** %s, %s" % (md(tt.get("ten") or tt["bundle_id"]), md(phien_ban_day_du(tt)),
                                   dung_luong(a.get("size"))))
        url_app = "%s%s/" % (site, m["duong_dan_app"])
        url_ban = "%sv/%d/" % (site, a["id"])
        if m.get("la_moi_nhat"):
            d.append("- Trang cài đặt, gửi link này cho người dùng (luôn là bản mới nhất): %s" % url_app)
            d.append("- Link cài trực tiếp để gắn vào nút trên web (luôn là bản mới nhất, chỉ chạy trong "
                     "Safari trên iPhone): `%s`" % link_cai(url_app + "manifest.plist"))
            d.append(DONG_TRANG_RIENG + url_ban)
        else:
            d.append(DONG_TRANG_RIENG + url_ban)
            d.append("- Đã có bản mới hơn. Trang cài đặt chung (luôn là bản mới nhất): %s" % url_app)
        if cc.get("loai"):
            dong = "- Kiểu ký: %s" % TEN_LOAI.get(cc["loai"], cc["loai"])
            if cc.get("het_han"):
                dong += ", chứng chỉ dùng đến %s" % ngay_vn(cc["het_han"])
                if da_het_han(cc["het_han"]):
                    dong += " (**đã hết hạn**)"
            d.append(dong)
            if cc["loai"] == "appstore":
                d.append("- **Lưu ý:** IPA ký kiểu App Store không cài qua link được. Cần ký lại bằng "
                         "chứng chỉ Enterprise hoặc Ad Hoc.")
        elif not tt.get("co_chu_ky"):
            d.append("- **Lưu ý:** file này chưa được ký nên iPhone sẽ không cho cài.")
        else:
            d.append("- Không đọc được thông tin chứng chỉ trong IPA.")
        d.append("")
    return "\n".join(d).rstrip()


def ghep_ghi_chu(than_cu, khoi):
    than_cu = than_cu or ""
    moi = DAU_KHOI + "\n" + khoi.strip() + "\n" + CUOI_KHOI
    mau = re.compile(re.escape(DAU_KHOI) + r".*?" + re.escape(CUOI_KHOI), re.S)
    if mau.search(than_cu):
        return mau.sub(lambda _m: moi, than_cu, count=1)
    if than_cu.strip():
        return than_cu.rstrip() + "\n\n" + moi
    return moi


def go_ghi_chu(than_cu):
    """Bỏ đoạn link khỏi mô tả (dùng khi release không còn file .ipa nào)."""
    than_cu = than_cu or ""
    mau = re.compile(r"\n*" + re.escape(DAU_KHOI) + r".*?" + re.escape(CUOI_KHOI) + r"\n?", re.S)
    return mau.sub("", than_cu, count=1)


def nhom_theo_release(muc):
    """{id release (chuỗi): [các mục IPA của release đó]}, giữ thứ tự."""
    theo_rl = {}
    for m in muc:
        theo_rl.setdefault(str(m["release"]["id"]), []).append(m)
    return theo_rl


def lap_ke_hoach(muc, cac_release, site, ket_qua):
    """Đoạn link mỗi release cần mang: {id release (chuỗi): đoạn chữ}. Đoạn rỗng nghĩa là gỡ đoạn cũ."""
    theo_rl = nhom_theo_release(muc)
    than_cu = {str(rl.get("id")): (rl.get("body") or "") for rl in cac_release}
    ke_hoach = {}
    for rid, cac_muc in theo_rl.items():
        if ket_qua == "cho":
            # Trang mới chưa lên nhưng trang cũ vẫn chạy: release nào đã có đúng link thì để yên,
            # chỉ release mới hoặc vừa đổi mới kèm lời nhắc chờ.
            binh_thuong = khoi_ghi_chu(cac_muc, site, "bat")
            cu = than_cu.get(rid, "")
            ke_hoach[rid] = binh_thuong if ghep_ghi_chu(cu, binh_thuong) == cu \
                else khoi_ghi_chu(cac_muc, site, "cho")
        else:
            ke_hoach[rid] = khoi_ghi_chu(cac_muc, site, ket_qua)
    # release không còn file .ipa nào mà vẫn mang đoạn link cũ: gỡ đoạn đó đi
    for rl in cac_release:
        rid = str(rl.get("id"))
        if not rl.get("draft") and rid not in ke_hoach and DAU_KHOI in (rl.get("body") or ""):
            ke_hoach[rid] = ""
    return ke_hoach


def chi_phan_doi(ke_hoach, cac_release):
    """Giữ lại những release mà mô tả hiện tại chưa đúng với kế hoạch."""
    than_cu = {str(rl.get("id")): (rl.get("body") or "") for rl in cac_release}
    con = {}
    for rid, khoi in ke_hoach.items():
        cu = than_cu.get(rid, "")
        moi = go_ghi_chu(cu) if khoi == "" else ghep_ghi_chu(cu, khoi)
        if moi != cu:
            con[rid] = khoi
    return con


def ma_hoa_ke_hoach(ke_hoach, toi_da=100000):
    """Nén kế hoạch thành một dòng chữ để chuyển sang bước đăng trang của workflow.

    Một biến môi trường Linux chứa được khoảng 128 KB, nên nếu dài quá thì bớt dần các release
    ở cuối (chúng sẽ được ghi ở lượt chạy sau).
    """
    ghi = dict(ke_hoach.get("ghi") or {})
    while True:
        goi = dict(ke_hoach, ghi=ghi)
        ma = base64.b64encode(zlib.compress(
            json.dumps(goi, ensure_ascii=False, sort_keys=True).encode("utf-8"), 9)).decode("ascii")
        if len(ma) <= toi_da or not ghi:
            return ma
        for rid in sorted(ghi)[-max(1, len(ghi) // 4):]:
            del ghi[rid]


def giai_ma_ke_hoach(chuoi):
    if not chuoi or not str(chuoi).strip():
        return None
    try:
        kq = json.loads(zlib.decompress(base64.b64decode(str(chuoi).strip())).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(kq, dict) or not isinstance(kq.get("ghi"), dict):
        return None
    kq["ghi"] = {str(k): v for k, v in kq["ghi"].items() if isinstance(v, str)}
    return kq


def cap_nhat_release(gh, cac_release, khoi_theo_id, giu_link_cu=False):
    """Ghi (hoặc sửa) đoạn link trong mô tả các release. Trả về số release đã sửa.

    khoi_theo_id: {id release (chuỗi): đoạn chữ cần chèn}. Release không có trong đó thì không đụng tới.
    Đoạn chữ rỗng nghĩa là gỡ đoạn link cũ khỏi release đó.
    giu_link_cu: release nào đã có link từ lần trước thì để nguyên (dùng khi báo lỗi).
    """
    da_sua = 0
    da_goi = 0
    nghi = _so_thuc_tu_bien("TAI_IPA_NGHI_GHI", 1.0)
    da_xem = set()
    for rl in cac_release:
        if not isinstance(rl, dict) or rl.get("draft"):
            continue
        rid = str(rl.get("id"))
        khoi = khoi_theo_id.get(rid)
        if khoi is None or rid in da_xem:
            continue
        da_xem.add(rid)
        cu = rl.get("body") or ""
        if giu_link_cu and DAU_KHOI in cu and DONG_TRANG_RIENG in cu:
            continue
        moi = go_ghi_chu(cu) if khoi == "" else ghep_ghi_chu(cu, khoi)
        if moi == cu:
            continue
        if da_goi:
            time.sleep(nghi)        # GitHub khuyên cách nhau khoảng 1 giây giữa các lần ghi
        da_goi += 1
        ma, kq = gh.goi("PATCH", "/repos/%s/releases/%s" % (gh.repo, rid), {"body": moi})
        if ma == 200:
            da_sua += 1
        else:
            canh_bao("Không ghi được link vào release %s (lỗi %s: %s)"
                     % (rl.get("tag_name"), ma, (kq or {}).get("message") if isinstance(kq, dict) else kq))
    return da_sua


# --------------------------------------------------------------------------
# Lệnh chính
# --------------------------------------------------------------------------

def _moi_truong():
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo or "/" not in repo:
        sys.exit("Thiếu biến GITHUB_REPOSITORY (script này chạy trong GitHub Actions).")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    api = os.environ.get("GITHUB_API_URL") or "https://api.github.com"
    may_chu = os.environ.get("GITHUB_SERVER_URL") or "https://github.com"
    url_git = os.environ.get("TAI_IPA_GIT_URL") or "%s/%s.git" % (may_chu.rstrip("/"), repo)
    return GitHub(api, repo, token), token, may_chu, url_git


def _ghi_tep_bien(ten_bien, noi_dung):
    tep = os.environ.get(ten_bien)
    if tep:
        with open(tep, "a", encoding="utf-8") as f:
            f.write(noi_dung)


def _url_lan_chay():
    may_chu = os.environ.get("GITHUB_SERVER_URL") or "https://github.com"
    if os.environ.get("GITHUB_RUN_ID") and os.environ.get("GITHUB_REPOSITORY"):
        return "%s/%s/actions/runs/%s" % (may_chu.rstrip("/"), os.environ["GITHUB_REPOSITORY"],
                                          os.environ["GITHUB_RUN_ID"])
    return None


def lenh_tao(dich):
    gh, token, may_chu, url_git = _moi_truong()
    cau_hinh = doc_cau_hinh(GOC / "cau-hinh.json")
    xac_thuc = tham_so_xac_thuc(token, url_git, may_chu)

    _ma, tt_repo = gh.goi("GET", "/repos/%s" % gh.repo)
    tt_repo = tt_repo if isinstance(tt_repo, dict) else {}
    rieng_tu = bool(tt_repo.get("private"))

    # ---- 1. đọc IPA ----
    kho = Kho(GOC / "_kho")
    kho.mo(url_git, xac_thuc)
    muc, cac_release = thu_thap(gh, kho)
    kho.day()

    # ---- 2. dựng trang ----
    tinh_trang, tu_pages, ten_mien = trang_thai_pages(gh)
    ghi_log("GitHub Pages: %s." % {
        "bat": "đang bật, lấy trang từ nhánh %s" % NHANH_TRANG,
        "actions": "đang bật, nhận trang do GitHub Actions đăng lên",
        "sai-nguon": "đang bật nhưng lấy trang từ chỗ khác",
        "tat": "chưa bật",
        "khong-ro": "không hỏi được cấu hình, sẽ kiểm tra bằng cách mở trang",
    }[tinh_trang])
    kieu_actions = tinh_trang == "actions"
    site = dia_chi_trang(gh, tu_pages)
    cac_ung_dung = xep_ung_dung(muc, cau_hinh)
    tai_len_html = None
    if cau_hinh.get("trang_tai_len"):
        chu, _, ten_repo = gh.repo.partition("/")
        tai_len_html = trang_tai_len({
            "repo": gh.repo, "chu": chu, "ten": ten_repo,
            "api": gh.api, "may_chu": may_chu.rstrip("/"), "site": site,
            "khuc": int(_so_thuc_tu_bien("TAI_IPA_KHUC", KHUC_TAI_LEN)), "giay_khuc": 12, "toi_da": TAI_LEN_TOI_DA,
            "tep_nhan": "tai-len.yml",
        })
    da_chep, ma_ban_dung = dung_trang(
        cac_ung_dung, site, cau_hinh, kho, dich, gh, ten_mien,
        gioi_han_tep=None if kieu_actions else GIOI_HAN_TEP_GIT, tai_len_html=tai_len_html)
    ghi_log("Đã dựng trang: %d ứng dụng, %d file IPA. Địa chỉ: %s" % (
        len(cac_ung_dung), len([m for m in muc if m["tt"].get("ok")]), site))

    # ---- 3. đăng trang ----
    url_kiem = (os.environ.get("TAI_IPA_URL_KIEM") or site).rstrip("/") + "/"
    toi_da = _so_thuc_tu_bien("TAI_IPA_CHO_TOI_DA", CHO_TRANG_LEN)
    loi_day = None
    da_len = doc_dau_vet(url_kiem) == ma_ban_dung
    if da_len:
        ghi_log("Trang web không có gì đổi, giữ nguyên.")
        ket_qua = "bat"
    elif kieu_actions:
        ket_qua = "giao"        # phần còn lại do các bước sau của workflow làm
    else:
        try:
            day_nhanh_trang(dich, url_git, xac_thuc)
            ghi_log("Đã đẩy trang lên nhánh %s." % NHANH_TRANG)
        except (RuntimeError, OSError) as e:
            loi_day = str(e)
        if loi_day is None and tinh_trang != "sai-nguon":
            ghi_log("Chờ GitHub dựng trang...")
            if tinh_trang == "tat":
                # Pages chưa bật: chỉ chờ một lát phòng khi GitHub tự bật lúc nhánh gh-pages vừa xuất hiện
                da_len = cho_trang_len(gh, url_kiem, ma_ban_dung, min(toi_da, 45.0), duoc_nhac=False)
            else:
                da_len = cho_trang_len(gh, url_kiem, ma_ban_dung, toi_da)
            if da_len:
                ghi_log("Trang đã lên.")
        if da_len:
            ket_qua = "bat"
        elif loi_day is not None:
            ket_qua = "loi"
        elif tinh_trang in ("tat", "sai-nguon"):
            ket_qua = tinh_trang
        else:
            ket_qua = "cho"

    # ---- 4. ghi link vào mô tả các release ----
    if ket_qua == "giao":
        ke_hoach = chi_phan_doi(lap_ke_hoach(muc, cac_release, site, "bat"), cac_release)
        _ghi_tep_bien("GITHUB_OUTPUT", "kieu=actions\nghi_chu=%s\n"
                      % ma_hoa_ke_hoach({"site": site, "ma": ma_ban_dung, "ghi": ke_hoach}))
        ghi_log("Trang sẽ được đăng bằng GitHub Actions ở bước tiếp theo, link ghi sau khi đăng xong.")
    else:
        _ghi_tep_bien("GITHUB_OUTPUT", "kieu=nhanh\n")
        if ket_qua == "loi":
            theo_rl = nhom_theo_release(muc)
            loi = khoi_ghi_chu([], site, "loi", _url_lan_chay())
            da_sua = cap_nhat_release(gh, cac_release, {rid: loi for rid in theo_rl}, giu_link_cu=True)
        else:
            da_sua = cap_nhat_release(gh, cac_release, lap_ke_hoach(muc, cac_release, site, ket_qua))
        if da_sua:
            ghi_log("Đã cập nhật phần mô tả của %d release." % da_sua)

    # ---- tóm tắt hiện trong tab Actions ----
    tom = ["## Link tải IPA", ""]
    if ket_qua == "loi":
        tom += ["**Không đẩy được trang lên nhánh %s.** Lỗi: %s" % (NHANH_TRANG, md(loi_day)), ""]
        print("::error::Không đẩy được trang lên nhánh %s: %s" % (NHANH_TRANG, str(loi_day).replace("\n", " ")),
              flush=True)
    elif ket_qua == "giao":
        tom += ["Trang được đăng bằng GitHub Actions ở bước **Đăng trang**. " + GOI_Y_MOI_TRUONG, ""]
    elif ket_qua == "tat":
        tom += ["**GitHub Pages chưa bật nên link chưa chạy.** " + HUONG_DAN_BAT_PAGES, ""]
        canh_bao("GitHub Pages chưa bật: vào Settings, Pages, chọn Deploy from a branch, nhánh gh-pages, "
                 "rồi chạy lại.")
    elif ket_qua == "sai-nguon":
        tom += ["**GitHub Pages đang lấy trang từ chỗ khác nên link chưa chạy.** " + HUONG_DAN_BAT_PAGES, ""]
        canh_bao("GitHub Pages đang lấy trang từ chỗ khác: vào Settings, Pages, chọn Deploy from a branch, "
                 "nhánh gh-pages, rồi chạy lại.")
    elif ket_qua == "cho":
        tom += ["**GitHub chưa dựng xong trang sau %d giây.** Link đã được ghi, thường vài phút nữa sẽ mở được. "
                "Nếu vẫn không được, xem lượt chạy “pages build and deployment” trong tab Actions." % int(toi_da), ""]
        canh_bao("GitHub chưa dựng xong trang sau %d giây. Link thường sẽ mở được sau vài phút." % int(toi_da))
    if rieng_tu:
        tom += ["**Repo đang để Private nên iPhone không tải được file IPA.** "
                "Vào Settings, kéo xuống cuối, đổi repo sang Public.", ""]
        canh_bao("Repo đang để Private nên iPhone không tải được file IPA. Hãy đổi repo sang Public.")
    if cac_ung_dung:
        tom.append("Trang danh sách: %s" % site)
        tom.append("")
        for u in cac_ung_dung:
            m = u["moi_nhat"]
            tom.append("- **%s** %s: %s%s/" % (md(m["tt"].get("ten")), md(phien_ban_day_du(m["tt"])),
                                               site, u["duong_dan"]))
    else:
        tom.append("Chưa có file .ipa nào trong mục Releases. Trang danh sách: %s" % site)
    if tai_len_html:
        tom += ["", "Trang tải lên: %stai-len/" % site]
    hong = [m for m in muc if not m["tt"].get("ok")]
    if hong:
        tom += ["", "Không tạo được link cho:"]
        for m in hong:
            tom.append("- %s: %s" % (md(m["asset"].get("name")), md(m["tt"].get("loi"))))
    if da_chep:
        tom += ["", "Đã chép %s file IPA vào trang." % dung_luong(da_chep)]
    _ghi_tep_bien("GITHUB_STEP_SUMMARY", "\n".join(tom) + "\n")
    for dong in tom[2:]:
        if dong:
            ghi_log(dong)
    return 1 if ket_qua == "loi" else 0


def lenh_ghi(bi_loi):
    """Chạy sau bước deploy-pages (chỉ khi Pages nhận trang từ GitHub Actions): ghi link vào các release."""
    gh, _token, _may_chu, _url_git = _moi_truong()
    ke_hoach = giai_ma_ke_hoach(os.environ.get("GHI_CHU"))
    if ke_hoach is None:
        canh_bao("Không nhận được danh sách link cần ghi. Bấm Run workflow để chạy lại.")
        return 0
    cac_release = gh.lay_het("/repos/%s/releases" % gh.repo)
    site = str(ke_hoach.get("site") or "")
    if bi_loi:
        loi = khoi_ghi_chu([], site, "loi", _url_lan_chay(), GOI_Y_MOI_TRUONG)
        da_sua = cap_nhat_release(gh, cac_release, {rid: loi for rid, khoi in ke_hoach["ghi"].items() if khoi},
                                  giu_link_cu=True)
    else:
        url_kiem = (os.environ.get("TAI_IPA_URL_KIEM") or site).rstrip("/") + "/"
        toi_da = min(_so_thuc_tu_bien("TAI_IPA_CHO_TOI_DA", CHO_TRANG_LEN), 120.0)
        if cho_trang_len(gh, url_kiem, str(ke_hoach.get("ma") or ""), toi_da, duoc_nhac=False):
            ghi_log("Trang đã lên.")
        else:
            canh_bao("Chưa thấy trang mới sau %d giây. Link vẫn được ghi, thường vài phút nữa sẽ mở được."
                     % int(toi_da))
        da_sua = cap_nhat_release(gh, cac_release, ke_hoach["ghi"])
    ghi_log("Đã cập nhật phần mô tả của %d release." % da_sua)
    return 0


def main():
    ph = argparse.ArgumentParser(description="Tạo link cài đặt cho IPA trong mục Releases.")
    con = ph.add_subparsers(dest="lenh")
    p_tao = con.add_parser("tao", help="đọc IPA, dựng trang, đăng trang và ghi link")
    p_tao.add_argument("--ra", default=str(GOC / "_site"), help="thư mục dựng trang (mặc định _site)")
    p_ghi = con.add_parser("ghi", help="ghi link vào các release sau khi GitHub Actions đăng trang xong")
    p_ghi.add_argument("--loi", action="store_true", help="báo là bước đăng trang bị lỗi")
    a = ph.parse_args()
    try:
        if a.lenh == "tao":
            return lenh_tao(a.ra)
        if a.lenh == "ghi":
            return lenh_ghi(a.loi)
    except LoiGitHub as e:
        print("::error::%s" % e, flush=True)
        return 1
    ph.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
