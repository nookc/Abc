(function () {
  "use strict";
  var C = window.TAI_IPA || {};
  var d = document;
  var KHOA_TOKEN = "tai-ipa:token:" + C.repo;
  var KHOA_DO = "tai-ipa:dang-do:" + C.repo;
  var KHO = "/repos/" + C.repo;
  var token = "";
  var tep = null;          // file đang chọn
  var dangChay = false;    // đang có một lượt tải lên (gửi file hoặc chờ GitHub xử lý)
  var dangGui = false;     // đang gửi file: không được đóng trang
  var choXuLy = null;      // file đã nằm trên GitHub trong một nhánh tạm: {khoa, tag, nhanh, runCu}
  var viec = null;         // lượt đang được theo dõi
  var hen = null;

  // Không chạy khi bị nhúng vào trang khác (tránh bị lừa bấm)
  if (window.top !== window.self) {
    d.body.textContent = "Trang này không chạy bên trong trang khác. Hãy mở thẳng địa chỉ của trang.";
    return;
  }

  function $(id) { return d.getElementById(id); }
  function hien(pt, co) { pt.hidden = !co; }
  function chu(pt, s) { pt.textContent = s; }
  function tao(the, lop, noiDung) {
    var pt = d.createElement(the);
    if (lop) { pt.className = lop; }
    if (noiDung !== undefined) { pt.textContent = noiDung; }
    return pt;
  }
  function luuKho(k, v) {
    try { if (v === null) { localStorage.removeItem(k); } else { localStorage.setItem(k, v); } } catch (e) { /* trình duyệt chặn lưu */ }
  }
  function docKho(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function dungLuong(n) {
    if (n >= 1073741824) { return (n / 1073741824).toFixed(2).replace(".", ",") + " GB"; }
    if (n >= 1048576) { return (n / 1048576).toFixed(1).replace(".", ",") + " MB"; }
    return Math.max(1, Math.round(n / 1024)) + " KB";
  }
  function hai(n) { return (n < 10 ? "0" : "") + n; }
  function ngay(iso) {
    var t = new Date(iso);
    if (isNaN(t.getTime())) { return ""; }
    return hai(t.getDate()) + "/" + hai(t.getMonth() + 1) + "/" + t.getFullYear() + " " + hai(t.getHours()) + ":" + hai(t.getMinutes());
  }
  function cho(ms) { return new Promise(function (xong) { setTimeout(xong, ms); }); }

  // Lỗi đã có lời giải thích cho người dùng
  function LoiDung(loiChu, link) { this.loiChu = loiChu; this.link = link || ""; }

  // ---------------------------------------------------------------- GitHub API
  // khach = true: gọi không kèm token (GitHub cho ai cũng đọc được phần công khai, nhưng chỉ 60 lần mỗi giờ)
  function goi(cach, duong, than, khach) {
    var dau = { "Accept": "application/vnd.github+json" };
    if (token && !khach) { dau["Authorization"] = "Bearer " + token; }
    var tuy = { method: cach, headers: dau };
    if (than !== undefined && than !== null) {
      dau["Content-Type"] = "application/json";
      tuy.body = JSON.stringify(than);
    }
    var url = C.api + duong;
    if (cach === "GET") { url += (url.indexOf("?") < 0 ? "?" : "&") + "_=" + Date.now(); }  // tránh bản lưu cũ của trình duyệt
    return fetch(url, tuy).then(function (tl) {
      return tl.text().then(function (t) {
        var kq = null;
        try { kq = t ? JSON.parse(t) : null; } catch (e) { kq = null; }
        return { ma: tl.status, kq: kq, nghi: tl.headers.get("Retry-After") };
      });
    });
  }

  function biGioiHan(r) {
    return (r.ma === 403 || r.ma === 429) && (!!r.nghi || /rate limit|abuse/i.test((r.kq && r.kq.message) || ""));
  }

  function loiApi(r) {
    var loiNhan = (r.kq && r.kq.message) ? String(r.kq.message) : "";
    if (r.ma === 401) { return "Token sai hoặc đã hết hạn. Bấm “Quên token trên máy này” ở cuối trang rồi tạo token mới."; }
    if (biGioiHan(r)) { return "GitHub đang giới hạn tốc độ. Chờ vài phút rồi bấm Thử lại."; }
    if (r.ma === 403 || r.ma === 404) {
      return "Token chưa có quyền ghi vào kho " + C.repo + ". Khi tạo token: chọn Only select repositories rồi chọn đúng kho " +
        C.ten + ", và ở Repository permissions, dòng Contents phải là Read and write.";
    }
    return "GitHub trả về lỗi " + r.ma + (loiNhan ? ": " + loiNhan : "") + ".";
  }

  // Gọi API, tự thử lại khi mạng lỗi hoặc GitHub bận. Mã trả về nằm trong dsMa thì coi là xong.
  function goiChac(cach, duong, than, dsMa, lan) {
    lan = lan || 0;
    function thuLai(loiCuoi) {
      if (lan >= 3) { throw loiCuoi; }
      return cho(2000 * (lan + 1)).then(function () { return goiChac(cach, duong, than, dsMa, lan + 1); });
    }
    return goi(cach, duong, than).then(function (r) {
      if (dsMa.indexOf(r.ma) >= 0) { return r; }
      if (r.ma >= 500 || r.ma === 429) { return thuLai(new LoiDung(loiApi(r))); }
      throw new LoiDung(loiApi(r));
    }, function () {
      return thuLai(new LoiDung("Mất kết nối với GitHub. Kiểm tra mạng rồi bấm Thử lại."));
    });
  }

  // ---------------------------------------------------------------- token
  function linkTaoToken() {
    var ten = ("Tai IPA len " + C.ten).substring(0, 40);
    return C.may_chu + "/settings/personal-access-tokens/new?name=" + encodeURIComponent(ten) +
      "&description=" + encodeURIComponent("Cho trang tai IPA len cua kho " + C.repo) +
      "&target_name=" + encodeURIComponent(C.chu) + "&expires_in=366&contents=write";
  }

  function hienPhan() {
    var co = !!token;
    hien($("khoi-token"), !co);
    hien($("khoi-tai"), co);
    hien($("khoi-ds"), co);
    hien($("nut-quen"), co);
    if (co) { taiDanhSach(); }
  }

  // Thử ghi một mẩu nhỏ vào kho: cách chắc chắn nhất để biết token có đủ quyền.
  function kiemToken(t) {
    var cu = token;
    token = t;
    return goi("POST", KHO + "/git/blobs", { content: "kiem tra token", encoding: "utf-8" }).then(function (r) {
      token = cu;
      return r.ma === 201 ? "" : loiApi(r);
    }, function () {
      token = cu;
      return "Không kết nối được với GitHub. Kiểm tra mạng rồi thử lại.";
    });
  }

  $("form-token").addEventListener("submit", function (e) {
    e.preventDefault();
    var t = $("o-token").value.trim();
    var loi = $("loi-token"), nut = $("nut-luu-token");
    hien(loi, false);
    if (!t) { chu(loi, "Hãy dán token vào ô trên."); hien(loi, true); return; }
    nut.disabled = true;
    chu(nut, "Đang kiểm tra token...");
    kiemToken(t).then(function (loiChu) {
      nut.disabled = false;
      chu(nut, "Lưu token");
      if (loiChu) { chu(loi, loiChu); hien(loi, true); return; }
      token = t;
      luuKho(KHOA_TOKEN, $("nho-token").checked ? t : null);
      $("o-token").value = "";
      hienPhan();
    });
  });

  $("nut-quen").addEventListener("click", function () {
    if (dangChay) { return; }
    token = "";
    luuKho(KHOA_TOKEN, null);
    hienPhan();
  });

  // ---------------------------------------------------------------- chọn file
  function khoaTep(f) { return f.name + "|" + f.size + "|" + f.lastModified; }
  // File được cắt thành các khúc nối tiếp nhau. Cỡ khúc tự co giãn theo tốc độ mạng: mạng nhanh thì khúc to
  // (ít lần gửi), mạng chậm thì khúc nhỏ (mỗi lần gửi không quá lâu, đứt thì gửi lại ít). C.khuc là cỡ lớn nhất.
  function khucNho() { return Math.max(1, Math.floor(C.khuc / 8)); }

  // Phần gửi dở của đúng file f (nếu có): {cac: [{d: vị trí đầu, c: vị trí cuối, s: mã của khúc trên GitHub}], ...}
  function docDo(f) {
    try {
      var o = JSON.parse(docKho(KHOA_DO) || "null"), cac = [], truoc = 0, i, x;
      if (!o || o.khoa !== khoaTep(f) || o.lon !== C.khuc || !Array.isArray(o.cac)) { return null; }
      for (i = 0; i < o.cac.length; i++) {
        x = o.cac[i];
        if (!Array.isArray(x) || x[0] !== truoc || !(x[1] > x[0]) || x[1] > f.size || typeof x[2] !== "string") { return null; }
        cac.push({ d: x[0], c: x[1], s: x[2] });
        truoc = x[1];
      }
      return { cac: cac, ghi_chu: o.ghi_chu, thu_nghiem: o.thu_nghiem };
    } catch (e) { return null; }
  }
  function luuDo(o) { luuKho(KHOA_DO, o ? JSON.stringify(o) : null); }

  function baoLoi(loiChu, link, choThuLai) {
    chu($("chu-loi"), loiChu);
    hien($("loi-them"), !!link);
    if (link) { $("link-loi").href = link; }
    hien($("nut-thu-lai"), !!choThuLai);
    hien($("khoi-loi"), true);
  }

  function datLaiVung() {
    $("vung-tha").className = "tha";
    chu($("tha-chinh"), "Chọn file .ipa");
    chu($("tha-phu"), "hoặc kéo thả file vào đây. Tối đa 2 GB.");
  }

  function boNhanhTam(nhanh) {
    goi("DELETE", KHO + "/git/refs/heads/" + nhanh).then(function () {}, function () {});
  }

  function chonTep(f) {
    if (dangChay || !f) { return; }
    hien($("khoi-loi"), false);
    hien($("khoi-xong"), false);
    hien($("khoi-tien-do"), false);
    hien($("khoi-chi-tiet"), false);
    tep = null;
    viec = null;
    datLaiVung();
    if (choXuLy && choXuLy.khoa !== khoaTep(f)) {
      boNhanhTam(choXuLy.nhanh);        // bỏ file dở dang trước đó để không chiếm chỗ trong kho
      choXuLy = null;
    }
    if (!/\.ipa$/i.test(f.name)) { baoLoi("File phải có đuôi .ipa. Bạn vừa chọn: " + f.name, "", false); return; }
    if (f.size <= 0) { baoLoi("File này rỗng (0 byte).", "", false); return; }
    if (f.size > C.toi_da) { baoLoi("File nặng " + dungLuong(f.size) + ", quá mức 2 GB mà GitHub cho phép.", "", false); return; }
    tep = f;
    $("vung-tha").className = "tha co-tep";
    chu($("tha-chinh"), f.name);
    var phu = dungLuong(f.size) + ". Bấm vào đây để chọn file khác.";
    var doCu = docDo(f);
    if (choXuLy) {
      phu = dungLuong(f.size) + ". File này đã gửi xong từ trước, bấm Tải lên để GitHub xử lý lại.";
    } else if (doCu) {
      var xong = 0;
      for (var i = 0; i < doCu.cac.length; i++) { if (doCu.cac[i].s) { xong += doCu.cac[i].c - doCu.cac[i].d; } }
      if (xong > 0) {
        phu = dungLuong(f.size) + ". Lần trước đã gửi được " + Math.floor(xong * 100 / f.size) + "%, bấm Tải lên để gửi tiếp.";
        // điền lại ghi chú đã gõ lần trước
        if (!$("o-ghi-chu").value && typeof doCu.ghi_chu === "string") { $("o-ghi-chu").value = doCu.ghi_chu; }
        if (doCu.thu_nghiem === true) { $("o-thu-nghiem").checked = true; }
      }
    }
    chu($("tha-phu"), phu);
    hien($("khoi-chi-tiet"), true);
  }

  $("o-tep").addEventListener("change", function () {
    var f = this.files && this.files[0];
    this.value = "";
    chonTep(f);
  });
  ["dragenter", "dragover"].forEach(function (ten) {
    $("vung-tha").addEventListener(ten, function (e) {
      e.preventDefault();
      if (!dangChay) { this.classList.add("dang-keo"); }
    });
  });
  ["dragleave", "drop"].forEach(function (ten) {
    $("vung-tha").addEventListener(ten, function (e) {
      e.preventDefault();
      this.classList.remove("dang-keo");
      if (ten === "drop" && e.dataTransfer && e.dataTransfer.files) { chonTep(e.dataTransfer.files[0]); }
    });
  });
  // thả file ra ngoài vùng chọn thì không để trình duyệt mở file đó
  ["dragover", "drop"].forEach(function (ten) { d.addEventListener(ten, function (e) { e.preventDefault(); }); });

  // ---------------------------------------------------------------- tiến độ
  function datBuoc(so, trangThai) {      // trangThai: "", "dang", "xong"
    $("buoc-" + so).className = trangThai;
  }
  function datThanh(phan) {
    var p = Math.max(0, Math.min(100, Math.round(phan * 100)));
    $("thanh-chay").style.width = p + "%";
    $("thanh").setAttribute("aria-valuenow", String(p));
  }
  function khoaGiaoDien(khoa) {
    $("vung-tha").classList.toggle("khoa", khoa);
    $("o-tep").disabled = khoa;
    hien($("khoi-chi-tiet"), !khoa && !!tep);
    if (tep) { chu($("tha-phu"), dungLuong(tep.size) + (khoa ? "." : ". Bấm vào đây để chọn file khác.")); }
  }

  // Giữ màn hình điện thoại sáng trong lúc gửi file (máy khoá màn hình là việc gửi bị ngắt)
  var khoaManHinh = null, canGiuManHinh = false;
  function giuManHinh(bat) {
    canGiuManHinh = bat;
    try {
      if (bat && !khoaManHinh && navigator.wakeLock && d.visibilityState === "visible") {
        navigator.wakeLock.request("screen").then(function (k) {
          if (canGiuManHinh && !khoaManHinh) { khoaManHinh = k; } else { k.release(); }
        }, function () {});
      } else if (!bat && khoaManHinh) {
        khoaManHinh.release();
        khoaManHinh = null;
      }
    } catch (e) { /* trình duyệt không hỗ trợ */ }
  }
  d.addEventListener("visibilitychange", function () {
    if (d.visibilityState === "visible" && canGiuManHinh) { khoaManHinh = null; giuManHinh(true); }
  });

  // ---------------------------------------------------------------- gửi các khúc
  function hex(bo) {
    var b = new Uint8Array(bo), s = "";
    for (var i = 0; i < b.length; i++) { s += (b[i] < 16 ? "0" : "") + b[i].toString(16); }
    return s;
  }
  function docBo(manh) {
    if (manh.arrayBuffer) { return manh.arrayBuffer(); }
    return new Promise(function (xong, loi) {
      var fr = new FileReader();
      fr.onload = function () { xong(fr.result); };
      fr.onerror = function () { loi(new Error("doc")); };
      fr.readAsArrayBuffer(manh);
    });
  }
  // Mã SHA-1 mà git sẽ tính cho khúc này. Dùng để chắc GitHub nhận đúng từng byte.
  function shaGit(bo) {
    if (!(window.crypto && window.crypto.subtle)) { return Promise.resolve(""); }
    var dauDe = "blob " + bo.byteLength + "\u0000", i;
    var ca = new Uint8Array(dauDe.length + bo.byteLength);
    for (i = 0; i < dauDe.length; i++) { ca[i] = dauDe.charCodeAt(i); }
    ca.set(new Uint8Array(bo), dauDe.length);
    return window.crypto.subtle.digest("SHA-1", ca).then(hex);
  }
  function docBase64(manh) {
    return new Promise(function (xong, loi) {
      var fr = new FileReader();
      fr.onload = function () { var s = String(fr.result); xong(s.substring(s.indexOf(",") + 1)); };
      fr.onerror = function () { loi(new Error("doc")); };
      fr.readAsDataURL(manh);
    });
  }
  function guiBlob(b64, tienDo) {
    return new Promise(function (xong, loi) {
      var x = new XMLHttpRequest();
      x.open("POST", C.api + KHO + "/git/blobs");
      x.setRequestHeader("Accept", "application/vnd.github+json");
      x.setRequestHeader("Authorization", "Bearer " + token);
      x.setRequestHeader("Content-Type", "application/json");
      x.timeout = 300000;
      x.upload.onprogress = function (e) { if (e.lengthComputable && e.total > 0) { tienDo(e.loaded / e.total); } };
      x.onload = function () {
        var kq = null;
        try { kq = JSON.parse(x.responseText); } catch (e) { kq = null; }
        xong({ ma: x.status, kq: kq, nghi: x.getResponseHeader("Retry-After") });
      };
      x.onerror = x.ontimeout = x.onabort = function () { loi(new Error("mang")); };
      x.send("{\"content\":\"" + b64 + "\",\"encoding\":\"base64\"}");
    });
  }

  // cac: danh sách khúc đã cắt từ lần trước (rỗng nếu gửi mới). Hàm này cắt tiếp cho tới hết file và gửi đi.
  function guiCacKhuc(cac) {
    var nho = khucNho();
    var coTiep = Math.max(nho, Math.floor(C.khuc / 4 / nho) * nho);      // cỡ của khúc sẽ cắt kế tiếp
    var tienDo = [], dangBan = {}, i;
    var batDauLuc = Date.now(), daCoSan = 0, dangThuLai = 0;
    for (i = 0; i < cac.length; i++) {
      tienDo.push(cac[i].s ? 1 : 0);
      if (cac[i].s) { daCoSan += cac[i].c - cac[i].d; }
    }
    function ve() {
      var gui = 0, k;
      for (k = 0; k < cac.length; k++) { gui += tienDo[k] * (cac[k].c - cac[k].d); }
      datThanh(gui / tep.size * 0.92);     // phần còn lại dành cho việc GitHub ghép file và tạo link
      var dong = "Đã gửi " + Math.floor(gui * 100 / tep.size) + "% (" + dungLuong(gui) + " / " + dungLuong(tep.size) + ")";
      var giay = (Date.now() - batDauLuc) / 1000, moi = gui - daCoSan;
      if (giay > 4 && moi > 0 && gui < tep.size) {
        var con = (tep.size - gui) / (moi / giay);
        dong += con < 90 ? ", còn chưa tới " + Math.max(1, Math.ceil(con / 10)) * 10 + " giây" : ", còn khoảng " + Math.ceil(con / 60) + " phút";
      }
      if (dangThuLai > 0) { dong += ". Mạng chập chờn, đang thử lại"; }
      chu($("chu-tien-do"), dong + ".");
    }
    function luu() {
      luuDo({
        khoa: khoaTep(tep), lon: C.khuc, cac: cac.map(function (x) { return [x.d, x.c, x.s]; }),
        ghi_chu: $("o-ghi-chu").value, thu_nghiem: $("o-thu-nghiem").checked
      });
    }
    // Khúc kế tiếp cần gửi: khúc còn dở trước, hết thì cắt khúc mới. Hết file thì trả về -1.
    function khucKe() {
      var k;
      for (k = 0; k < cac.length; k++) { if (!cac[k].s && !dangBan[k]) { return k; } }
      var dau = cac.length ? cac[cac.length - 1].c : 0;
      if (dau >= tep.size) { return -1; }
      var cuoi = Math.min(tep.size, dau + coTiep);
      if (tep.size - cuoi < nho / 2) { cuoi = tep.size; }      // không để lại một mẩu vụn ở cuối
      cac.push({ d: dau, c: cuoi, s: "" });
      tienDo.push(0);
      return cac.length - 1;
    }
    // Chỉnh cỡ khúc theo thời gian gửi khúc vừa rồi, nhắm mỗi lần gửi khoảng C.giay_khuc giây
    function chinhCo(k, giay, biLoi) {
      var co = cac[k].c - cac[k].d;
      var mucTieu = biLoi ? coTiep / 2 : (coTiep + co * ((C.giay_khuc || 12) / Math.max(0.05, giay))) / 2;
      coTiep = Math.max(nho, Math.min(C.khuc, Math.floor(mucTieu / nho) * nho));
    }

    function guiCoThuLai(k, b64, mongDoi, lan) {
      var luc = Date.now();
      function thuLai(nghi) {
        if (lan >= 6) { throw new LoiDung("Gửi file bị gián đoạn nhiều lần. Kiểm tra mạng rồi bấm Thử lại, phần đã gửi được giữ nguyên."); }
        dangThuLai++;
        tienDo[k] = 0;
        ve();
        return cho(nghi || Math.min(60000, 2000 * Math.pow(2, lan))).then(function () {
          dangThuLai--;
          return guiCoThuLai(k, b64, mongDoi, lan + 1);
        });
      }
      return guiBlob(b64, function (p) { tienDo[k] = p * 0.97; ve(); }).then(function (r) {
        if (r.ma === 201 && r.kq && r.kq.sha && (!mongDoi || r.kq.sha === mongDoi)) {
          cac[k].s = r.kq.sha;
          tienDo[k] = 1;
          chinhCo(k, (Date.now() - luc) / 1000, lan > 0);
          luu();
          ve();
          return null;
        }
        if (r.ma === 201) { return thuLai(1000); }                         // GitHub nhận sai nội dung: gửi lại khúc này
        if (biGioiHan(r)) { return thuLai(Math.min(300000, (parseInt(r.nghi, 10) || 60) * 1000)); }
        if (r.ma >= 500 || r.ma === 408) { return thuLai(0); }
        throw new LoiDung(loiApi(r));
      }, function () { return thuLai(0); });
    }
    function motKhuc(k) {
      var manh = tep.slice(cac[k].d, cac[k].c);
      var mongDoi = "";
      return docBo(manh).then(shaGit).then(function (s) {
        mongDoi = s;
        return docBase64(manh);
      }).then(function (b64) { return guiCoThuLai(k, b64, mongDoi, 0); }, function (e) {
        if (e instanceof LoiDung) { throw e; }
        throw new LoiDung("Không đọc được file trên máy. File có thể đã bị đổi tên, sửa hoặc xoá. Hãy chọn lại file.");
      });
    }

    return new Promise(function (xong, loi) {
      var dangLam = 0, loiDau = null, daXong = false;
      function tiep() {
        var k;
        if (daXong) { return; }
        if (loiDau) {
          if (dangLam === 0) { daXong = true; loi(loiDau); }
          return;
        }
        while (dangLam < 2) {
          k = khucKe();
          if (k < 0) { break; }
          dangBan[k] = true;
          dangLam++;
          chay(k);
        }
        if (dangLam === 0) { daXong = true; xong(); }
      }
      function chay(k) {
        motKhuc(k).then(function () { delete dangBan[k]; dangLam--; tiep(); },
                        function (e) { delete dangBan[k]; dangLam--; loiDau = loiDau || e; tiep(); });
      }
      ve();
      tiep();
    });
  }

  // ---------------------------------------------------------------- báo GitHub ghép file
  function taoTag(lan) {
    var t = new Date();
    return "ban-" + t.getFullYear() + hai(t.getMonth() + 1) + hai(t.getDate()) + "-" + hai(t.getHours()) + hai(t.getMinutes()) + hai(t.getSeconds()) +
      (lan ? "-" + (lan + 1) : "");
  }

  // Tạo nhánh tạm trỏ vào file vừa gửi. Trùng tên với nhánh của lượt khác thì đổi tên.
  function taoNhanh(commit, lan) {
    var tag = taoTag(lan), nhanh = "tai-len/" + tag;
    return goiChac("POST", KHO + "/git/refs", { ref: "refs/heads/" + nhanh, sha: commit }, [201, 422]).then(function (r) {
      if (r.ma === 201) { return { tag: tag, nhanh: nhanh }; }
      return goi("GET", KHO + "/git/ref/heads/" + nhanh).then(function (g) {
        if (g.ma === 200 && g.kq && g.kq.object && g.kq.object.sha === commit) { return { tag: tag, nhanh: nhanh }; }   // chính là nhánh của mình
        if (lan >= 3) { throw new LoiDung(loiApi(r)); }
        return taoNhanh(commit, lan + 1);
      });
    });
  }

  function guiYeuCau(v) {
    return goiChac("POST", KHO + "/dispatches", { event_type: "tai-len", client_payload: { nhanh: v.nhanh } }, [204]).then(function () {
      luuDo(null);
      v.luc = Date.now();
      v.lucDang = 0;
      v.lucXong = 0;
      v.lucMatNhanh = 0;
      v.dem = 0;
      v.runCuoi = null;
      v.xemRun = "token";      // cách xem lượt chạy: "token", "khach" (không kèm token) hoặc "tat" (không xem được)
      return v;
    });
  }

  function dangKy(cac) {
    var khoa = khoaTep(tep), cay = [], truoc = 0, i;
    chu($("chu-tien-do"), "Đã gửi xong file. Đang báo cho GitHub ghép lại...");
    if (choXuLy && choXuLy.khoa === khoa) { return guiYeuCau(choXuLy); }
    for (i = 0; i < cac.length; i++) {
      if (cac[i].d !== truoc || !cac[i].s) { break; }
      truoc = cac[i].c;
      cay.push({ path: ("000" + i).slice(-4), mode: "100644", type: "blob", sha: cac[i].s });
    }
    if (truoc !== tep.size || cay.length !== cac.length) {
      luuDo(null);
      return Promise.reject(new LoiDung("Phần đã gửi không khớp với file. Bấm Thử lại để gửi lại từ đầu."));
    }
    cay.push({
      path: "chi-muc.json", mode: "100644", type: "blob",
      content: JSON.stringify({
        v: 1, ten: tep.name, co: tep.size, so_khuc: cac.length, tieu_de: "",
        ghi_chu: $("o-ghi-chu").value.trim(), thu_nghiem: $("o-thu-nghiem").checked
      })
    });
    return goi("POST", KHO + "/git/trees", { tree: cay }).then(function (r) {
      if (r.ma === 201 && r.kq && r.kq.sha) { return r; }
      if (r.ma === 401 || r.ma === 403 || r.ma === 429 || r.ma >= 500) { throw new LoiDung(loiApi(r)); }
      // GitHub không nhận danh sách khúc: thường do các khúc gửi dở từ lâu đã bị GitHub dọn. Phải gửi lại từ đầu.
      luuDo(null);
      throw new LoiDung("Phần đã gửi không còn dùng được trên GitHub. Bấm Thử lại để gửi lại từ đầu.");
    }, function () {
      throw new LoiDung("Mất kết nối với GitHub. Kiểm tra mạng rồi bấm Thử lại, phần đã gửi được giữ nguyên.");
    }).then(function (r) {
      return goiChac("POST", KHO + "/git/commits", { message: "Tải lên " + tep.name, tree: r.kq.sha, parents: [] }, [201]);
    }).then(function (r) {
      return taoNhanh(r.kq.sha, 0);
    }).then(function (n) {
      choXuLy = { khoa: khoa, tag: n.tag, nhanh: n.nhanh, runCu: {} };
      return guiYeuCau(choXuLy);
    });
  }

  // ---------------------------------------------------------------- theo dõi GitHub xử lý
  // Tìm lượt chạy của GitHub Actions đang xử lý file này. Token không được xem thì thử xem như khách.
  function timRun(v) {
    if (v.xemRun === "tat") { return Promise.resolve(null); }
    var khach = v.xemRun === "khach";
    if (khach && v.dem % 7 !== 1) { return Promise.resolve(v.runCuoi); }      // khách thì hỏi thưa để không hết lượt
    return goi("GET", KHO + "/actions/workflows/" + C.tep_nhan + "/runs?per_page=20", null, khach).then(function (r) {
      if (r.ma === 401 || r.ma === 403 || r.ma === 404 || r.ma === 429) {
        v.xemRun = khach ? "tat" : "khach";
        v.dem = 0;
        return null;
      }
      if (r.ma !== 200 || !r.kq || !Array.isArray(r.kq.workflow_runs)) { return v.runCuoi; }
      var ten = "Tải lên " + v.nhanh, ds = r.kq.workflow_runs, i;
      v.runCuoi = null;
      for (i = 0; i < ds.length; i++) {
        if ((ds[i].display_title === ten || ds[i].name === ten) && !v.runCu[ds[i].id]) { v.runCuoi = ds[i]; break; }
      }
      return v.runCuoi;
    }, function () { return v.runCuoi; });
  }
  function timRelease(v) {
    // xem danh sách thay vì hỏi thẳng theo tên bản: lúc bản chưa có, hỏi thẳng sẽ ra lỗi 404 đầy bảng lỗi của trình duyệt
    return goi("GET", KHO + "/releases?per_page=10").then(function (r) {
      var ds = (r.ma === 200 && Array.isArray(r.kq)) ? r.kq : [], i;
      for (i = 0; i < ds.length; i++) {
        if (ds[i].tag_name === v.tag && !ds[i].draft) { return ds[i]; }
      }
      return null;
    }, function () { return null; });
  }
  // Lý do lỗi do máy ghi lại trong lượt chạy
  function lyDoLoi(run, khach) {
    return goi("GET", KHO + "/actions/runs/" + run.id + "/jobs", null, khach).then(function (r) {
      var ds = (r.ma === 200 && r.kq && r.kq.jobs) || [], job = null, i;
      for (i = 0; i < ds.length; i++) { if (ds[i].conclusion === "failure") { job = ds[i]; break; } }
      job = job || ds[0];
      if (!job) { return ""; }
      var duong = KHO + "/check-runs/" + job.id + "/annotations";
      if (typeof job.check_run_url === "string" && job.check_run_url.indexOf(C.api + "/") === 0) {
        duong = job.check_run_url.substring(C.api.length) + "/annotations";
      }
      return goi("GET", duong, null, khach).then(function (a) {
        var chuThich = (a.ma === 200 && Array.isArray(a.kq)) ? a.kq : [], k, m;
        for (k = 0; k < chuThich.length; k++) {
          m = String(chuThich[k].message || "");
          if (chuThich[k].annotation_level === "failure" && m && !/^Process completed with exit code/.test(m)) { return m; }
        }
        return "";
      });
    }).catch(function () { return ""; });
  }
  function conNhanh(v) {
    return goi("GET", KHO + "/git/ref/heads/" + v.nhanh).then(function (r) { return r.ma === 200; }, function () { return true; });
  }

  function boMd(s) {
    return String(s).replace(/\\([\\`*_\[\]|~])/g, "$1").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
  }
  // Tách các link mà máy đã ghi vào phần mô tả của release (đoạn do tools/tao_link.py viết)
  function tachLink(than) {
    var kq = { co: false, ten: "", trang: "", rieng: "", cai: "", loi: "", nhac: "" };
    var m = String(than || "").replace(/\r/g, "").match(/<!-- tai-ipa:dau -->([\s\S]*?)<!-- tai-ipa:cuoi -->/);
    if (!m) { return kq; }
    var k = m[1], t;
    kq.co = true;
    t = k.match(/^\*\*(.+?)\*\* (.*), [\d,]+ (?:KB|MB|GB)$/m);
    if (t) { kq.ten = boMd(t[1] + " " + t[2]); }
    t = k.match(/luôn là bản mới nhất\): (https:\/\/\S+)/);
    if (t) { kq.trang = t[1]; }
    t = k.match(/Trang riêng của bản này: (https:\/\/\S+)/);
    if (t) { kq.rieng = t[1]; }
    t = k.match(/`(itms-services:\/\/[^`\s]+)`/);
    if (t) { kq.cai = t[1]; }
    t = k.match(/không tạo được link\. Lý do: ([^\n]+)/);
    if (t) { kq.loi = boMd(t[1]); }
    t = k.match(/\n\n([^\n*#-][^\n]+)/);          // lời nhắc đứng đầu đoạn (Pages chưa bật, trang đang dựng, đăng lỗi)
    if (t) { kq.nhac = boMd(t[1]).replace(/\*\*/g, ""); }
    return kq;
  }

  function saoChep(noiDung, nut) {
    var cu = nut.textContent;
    function xong() { chu(nut, "Đã sao chép"); setTimeout(function () { chu(nut, cu); }, 2000); }
    function tay() {
      var o = d.createElement("textarea");
      o.value = noiDung;
      o.setAttribute("readonly", "");
      o.style.position = "fixed";
      o.style.opacity = "0";
      d.body.appendChild(o);
      o.select();
      var duoc = false;
      try { duoc = d.execCommand("copy"); } catch (e) { duoc = false; }
      d.body.removeChild(o);
      if (duoc) { xong(); }
    }
    if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(noiDung).then(xong, tay); } else { tay(); }
  }
  function dongLink(nhan, url, laMa) {
    var khoi = tao("div", "dong-link");
    khoi.appendChild(tao("span", "phu", nhan));
    if (laMa) {
      khoi.appendChild(tao("code", "", url));
    } else {
      var a = tao("a", "", url);
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener";
      khoi.appendChild(a);
    }
    var nut = tao("button", "nut nut-phu", "Sao chép");
    nut.type = "button";
    nut.addEventListener("click", function () { saoChep(url, nut); });
    khoi.appendChild(nut);
    return khoi;
  }

  function ketThuc() {
    dangChay = false;
    dangGui = false;
    giuManHinh(false);
    if (hen) { clearTimeout(hen); hen = null; }
    hien($("nhac-mo-trang"), false);
    khoaGiaoDien(false);
    hien($("khoi-chi-tiet"), false);
  }

  function hoanTat(rl, l) {
    var coLink = !!(l.trang || l.rieng);
    ketThuc();
    datThanh(1);
    datBuoc(1, "xong"); datBuoc(2, "xong"); datBuoc(3, coLink ? "xong" : "");
    chu($("chu-tien-do"), coLink ? "Xong." : "Đã đăng file nhưng chưa có link cài đặt.");
    var khoi = $("xong-link");
    khoi.textContent = "";
    chu($("xong-ten"), "Đã đăng " + (l.ten || rl.name || rl.tag_name) + ".");
    if (l.loi) { khoi.appendChild(tao("p", "loi", "Không tạo được link cài đặt. Lý do: " + l.loi)); }
    if (l.nhac) { khoi.appendChild(tao("p", coLink ? "phu" : "loi", l.nhac)); }
    if (l.cai && l.trang) {
      // bản này đang là bản mới nhất của ứng dụng
      khoi.appendChild(dongLink("Trang cài đặt, gửi link này cho người dùng (luôn là bản mới nhất)", l.trang, false));
      khoi.appendChild(dongLink("Link cài trực tiếp để gắn vào nút tải trên web (chỉ chạy trong Safari trên iPhone)", l.cai, true));
      if (l.rieng) { khoi.appendChild(dongLink("Trang riêng của bản này", l.rieng, false)); }
    } else if (l.rieng) {
      khoi.appendChild(dongLink("Trang cài đặt của riêng bản này", l.rieng, false));
      khoi.appendChild(tao("p", "phu", "Trang cài đặt chung của ứng dụng vẫn là bản chính thức mới nhất, không phải bản này."));
    }
    hien($("khoi-xong"), true);
    chu($("tha-phu"), "Đã đăng xong. Bấm vào đây để chọn file khác.");
    $("o-ghi-chu").value = "";
    $("o-thu-nghiem").checked = false;
    tep = null;
    viec = null;
    choXuLy = null;
    taiDanhSach();
  }

  // Dừng theo dõi và báo lỗi. conFile: file tải lên còn nằm trên GitHub không (còn thì cho bấm Thử lại).
  function dungLai(loiChu, link, conFile) {
    ketThuc();
    datBuoc(2, ""); datBuoc(3, "");
    chu($("chu-tien-do"), "Đã dừng lại vì có lỗi.");
    viec = null;
    if (!conFile) { choXuLy = null; }
    baoLoi(loiChu, link, conFile);
  }

  function theoDoi(v) {
    var linkActions = C.may_chu + "/" + C.repo + "/actions";
    viec = v;
    dangGui = false;
    giuManHinh(false);
    hien($("nhac-mo-trang"), false);
    datBuoc(1, "xong"); datBuoc(2, "dang"); datBuoc(3, "");
    datThanh(0.93);
    chu($("chu-tien-do"), "Đang chờ GitHub nhận file...");
    function conSong() { return dangChay && viec === v; }
    function vong() {
      hen = null;
      if (!conSong()) { return; }
      v.dem++;
      var viecHoi = [timRun(v), timRelease(v)];
      // Không xem được lượt chạy: dựa vào nhánh tạm. Máy xoá nhánh đó khi đăng xong hoặc khi file không dùng được.
      if (v.xemRun === "tat" && v.dem % 4 === 0) { viecHoi.push(conNhanh(v)); }
      Promise.all(viecHoi).then(function (kq) {
        if (!conSong()) { return; }
        var run = kq[0], rl = kq[1], l = rl ? tachLink(rl.body) : null, luc = Date.now();
        if (kq.length > 2 && kq[2] === false) { v.lucMatNhanh = v.lucMatNhanh || luc; }
        if (rl && l.co) { hoanTat(rl, l); return; }
        if (rl) {
          datBuoc(2, "xong"); datBuoc(3, "dang"); datThanh(0.97);
          chu($("chu-tien-do"), "File đã được đăng. Đang tạo link cài đặt...");
          v.lucDang = v.lucDang || luc;
          if (luc - v.lucDang > 8 * 60000) {
            l.nhac = "Link chưa tạo xong. Nó sẽ hiện trong danh sách “Đã đăng” bên dưới khi sẵn sàng (tải lại trang để xem).";
            hoanTat(rl, l);
            return;
          }
        } else if (run && run.status === "completed" && run.conclusion !== "success") {
          v.runCu[run.id] = true;
          v.runCuoi = null;
          Promise.all([lyDoLoi(run, v.xemRun === "khach"), conNhanh(v)]).then(function (x) {
            if (conSong()) { dungLai(x[0] || "GitHub không xử lý được file này.", run.html_url || linkActions, x[1]); }
          });
          return;
        } else if (run && run.status === "completed") {
          v.lucXong = v.lucXong || luc;
          if (luc - v.lucXong > 90000) {
            dungLai("GitHub báo đã xử lý xong nhưng không thấy bản mới trong mục Releases.", run.html_url || linkActions, false);
            return;
          }
        } else if (run && run.status === "in_progress") {
          chu($("chu-tien-do"), "GitHub đang ghép file và kiểm tra...");
        } else if (run) {
          chu($("chu-tien-do"), "GitHub đã nhận, đang xếp hàng chờ xử lý...");
        } else if (v.xemRun !== "tat" && luc - v.luc > 3 * 60000) {
          dungLai("GitHub chưa bắt đầu xử lý file sau 3 phút. Mở tab Actions của kho xem Actions có đang bật không, rồi bấm Thử lại.",
                  linkActions, true);
          return;
        } else if (v.lucMatNhanh && luc - v.lucMatNhanh > 30000) {
          dungLai("GitHub không đăng được file này. Mở tab Actions của kho để xem lý do.", linkActions, false);
          return;
        }
        if (luc - v.luc > 30 * 60000) {
          conNhanh(v).then(function (con) {
            if (conSong()) { dungLai("Chờ quá lâu mà GitHub chưa xử lý xong. Xem tab Actions của kho để biết lý do.", linkActions, con); }
          });
          return;
        }
        hen = setTimeout(vong, 4000);
      }, function () { if (conSong()) { hen = setTimeout(vong, 6000); } });
    }
    hen = setTimeout(vong, 2500);
  }

  function xuLyLoi(e) {
    ketThuc();
    datBuoc(1, choXuLy ? "xong" : ""); datBuoc(2, ""); datBuoc(3, "");
    chu($("chu-tien-do"), "Đã dừng lại vì có lỗi.");
    if (e instanceof LoiDung) {
      baoLoi(e.loiChu, e.link, true);
    } else {
      baoLoi("Có lỗi khi gửi file. Kiểm tra mạng rồi bấm Thử lại, phần đã gửi được giữ nguyên.", "", true);
    }
  }

  function moLuot() {
    dangChay = true;
    hien($("khoi-loi"), false);
    hien($("khoi-xong"), false);
    hien($("khoi-tien-do"), true);
    khoaGiaoDien(true);
  }

  // File đã nằm sẵn trên GitHub: chỉ cần nhờ GitHub xử lý lại
  function chayLai() {
    moLuot();
    datBuoc(1, "xong"); datBuoc(2, "dang"); datBuoc(3, "");
    datThanh(0.92);
    chu($("chu-tien-do"), "Đang báo cho GitHub xử lý lại...");
    guiYeuCau(choXuLy).then(theoDoi).catch(xuLyLoi);
  }

  function batDau() {
    if (dangChay || !tep || !token) { return; }
    if (choXuLy && choXuLy.khoa === khoaTep(tep)) { chayLai(); return; }
    moLuot();
    dangGui = true;
    giuManHinh(true);
    hien($("nhac-mo-trang"), true);
    datBuoc(1, "dang"); datBuoc(2, ""); datBuoc(3, "");
    datThanh(0);
    var doCu = docDo(tep), cac = doCu ? doCu.cac : [];
    guiCacKhuc(cac).then(function () { return dangKy(cac); }).then(theoDoi).catch(xuLyLoi);
  }

  function thuLai() {
    if (dangChay) { return; }
    hien($("khoi-loi"), false);
    if (choXuLy) { chayLai(); } else if (tep) { batDau(); }
  }

  $("nut-tai").addEventListener("click", batDau);
  $("nut-thu-lai").addEventListener("click", thuLai);
  $("nut-file-khac").addEventListener("click", function () {
    hien($("khoi-xong"), false);
    hien($("khoi-tien-do"), false);
    datLaiVung();
    $("o-tep").click();
  });
  window.addEventListener("beforeunload", function (e) {
    if (dangGui) { e.preventDefault(); e.returnValue = ""; }
  });

  // ---------------------------------------------------------------- danh sách đã đăng
  function xoaBan(rl, nut, dong) {
    if (nut.getAttribute("data-chac") !== "1") {
      nut.setAttribute("data-chac", "1");
      chu(nut, "Bấm lần nữa để xoá hẳn");
      setTimeout(function () { nut.removeAttribute("data-chac"); if (!nut.disabled) { chu(nut, "Xoá"); } }, 4000);
      return;
    }
    nut.disabled = true;
    chu(nut, "Đang xoá...");
    hien($("loi-ds"), false);
    goiChac("DELETE", KHO + "/releases/" + rl.id, null, [204, 404]).then(function () {
      if (dong.parentNode) { dong.parentNode.removeChild(dong); }
      hien($("ds-trong"), !$("ds-dang").children.length);
      // bỏ luôn tag của bản đó, rồi nhờ máy dựng lại trang
      return cho(3000).then(function () {
        return goi("DELETE", KHO + "/git/refs/tags/" + encodeURI(rl.tag_name));
      }).then(function () {
        return goi("POST", KHO + "/dispatches", { event_type: "dung-lai" });
      }).then(function () {}, function () {});
    }, function (e) {
      nut.disabled = false;
      nut.removeAttribute("data-chac");
      chu(nut, "Xoá");
      chu($("loi-ds"), (e instanceof LoiDung) ? e.loiChu : "Không xoá được. Kiểm tra mạng rồi thử lại.");
      hien($("loi-ds"), true);
    });
  }

  function taiDanhSach() {
    hien($("loi-ds"), false);
    goi("GET", KHO + "/releases?per_page=30").then(function (r) {
      if (r.ma === 401) {
        token = "";
        luuKho(KHOA_TOKEN, null);
        hienPhan();
        chu($("loi-token"), "Token đã lưu không còn dùng được (sai hoặc hết hạn). Hãy tạo token mới.");
        hien($("loi-token"), true);
        return;
      }
      if (r.ma !== 200 || !Array.isArray(r.kq)) {
        chu($("loi-ds"), "Không tải được danh sách. " + loiApi(r));
        hien($("loi-ds"), true);
        return;
      }
      var ds = $("ds-dang"), so = 0;
      ds.textContent = "";
      r.kq.forEach(function (rl) {
        if (rl.draft) { return; }
        var ipa = (rl.assets || []).filter(function (a) { return /\.ipa$/i.test(a.name || ""); });
        if (!ipa.length) { return; }
        so++;
        var l = tachLink(rl.body), dong = tao("li"), tong = 0;
        ipa.forEach(function (a) { tong += a.size || 0; });
        dong.appendChild(tao("span", "ten", l.ten || rl.name || rl.tag_name));
        var moiNhat = !!(l.cai && l.trang);       // bản đang được trang cài đặt chung của ứng dụng phát
        dong.appendChild(tao("span", "phu", ngay(rl.published_at || rl.created_at) + ", " + dungLuong(tong) +
          (rl.prerelease ? ", bản thử nghiệm" : "") + (moiNhat ? ", đang là bản mới nhất" : "") +
          (l.loi ? ". Không tạo được link: " + l.loi : "")));
        var hang = tao("div", "hang");
        var url = moiNhat ? l.trang : (l.rieng || l.trang);
        if (url) {
          var a = tao("a", "", moiNhat ? "Trang cài đặt" : "Trang của bản này");
          a.href = url;
          a.target = "_blank";
          a.rel = "noopener";
          hang.appendChild(a);
          var nutChep = tao("button", "lien-ket", "Sao chép link");
          nutChep.type = "button";
          nutChep.addEventListener("click", function () { saoChep(url, nutChep); });
          hang.appendChild(nutChep);
        } else if (!l.loi) {
          hang.appendChild(tao("span", "phu", l.nhac || "Đang tạo link..."));
        }
        var nutXoa = tao("button", "lien-ket xoa", "Xoá");
        nutXoa.type = "button";
        nutXoa.addEventListener("click", function () { xoaBan(rl, nutXoa, dong); });
        hang.appendChild(nutXoa);
        dong.appendChild(hang);
        ds.appendChild(dong);
      });
      hien($("ds-trong"), so === 0);
    }, function () {
      chu($("loi-ds"), "Không tải được danh sách. Kiểm tra mạng rồi tải lại trang.");
      hien($("loi-ds"), true);
    });
  }

  // ---------------------------------------------------------------- khởi động
  chu($("ten-kho"), C.ten);
  chu($("ten-kho-2"), C.repo);
  $("link-tao-token").href = linkTaoToken();
  $("link-form").href = C.may_chu + "/" + C.repo + "/releases/new";
  $("link-trang").href = C.site;
  token = docKho(KHOA_TOKEN) || "";
  hienPhan();
})();
