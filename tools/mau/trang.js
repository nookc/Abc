(function () {
  "use strict";
  var d = document, goc = d.documentElement, ua = navigator.userAgent || "";

  function lay(id) { return d.getElementById(id); }

  // iPad đời mới tự nhận là máy Mac, phải xem thêm màn hình cảm ứng
  var laIOS = /iPhone|iPad|iPod/.test(ua) ||
    (/Macintosh/.test(ua) && (navigator.maxTouchPoints || 0) > 1);

  // Link cài (itms-services) chỉ chạy trong Safari. Nhận ra các app hay mở link bằng trình duyệt riêng.
  var cacApp = [
    [/Zalo/i, "Zalo"],
    [/Messenger/i, "Messenger"],
    [/FBAN|FBAV|FB_IAB/, "Facebook"],
    [/Instagram/i, "Instagram"],
    [/musical_ly|BytedanceWebview|TikTok/i, "TikTok"],
    [/Telegram/i, "Telegram"],
    [/Line\//, "LINE"],
    [/MicroMessenger/i, "WeChat"],
    [/coc_coc_browser/i, "Cốc Cốc"],
    [/CriOS/, "Chrome"],
    [/FxiOS/, "Firefox"],
    [/EdgiOS/, "Edge"],
    [/OPiOS|OPT\//, "Opera"],
    [/GSA\//, "ứng dụng Google"]
  ];
  var tenApp = null;
  for (var i = 0; i < cacApp.length; i++) {
    if (cacApp[i][0].test(ua)) { tenApp = cacApp[i][1]; break; }
  }
  var laSafari = laIOS && !tenApp && /Safari\//.test(ua) && /Version\//.test(ua);
  if (laIOS && !tenApp && !laSafari) { tenApp = "ứng dụng khác"; }

  goc.className += laIOS ? " la-ios" : " khong-ios";

  var baoSafari = lay("bao-safari"), goiY = lay("goi-y"), nutCai = lay("nut-cai"), buoc = lay("buoc");
  if (laIOS && !laSafari && baoSafari) {
    var cho = lay("ten-app");
    if (cho) { cho.textContent = tenApp; }
    baoSafari.hidden = false;
    if (goiY) { goiY.textContent = "Nếu bấm Cài đặt mà không thấy gì, hãy mở trang này bằng Safari."; }
  } else if (laIOS && goiY) {
    goiY.textContent = "iPhone sẽ hỏi có cài không. Bấm Cài đặt rồi về màn hình chính chờ app tải xong.";
  }

  // Chứng chỉ hết hạn thì báo ngay, khỏi để người dùng bấm rồi mới lỗi
  var han = lay("han");
  if (han) {
    var luc = Date.parse(han.getAttribute("data-het-han") || "");
    if (!isNaN(luc) && Date.now() > luc) {
      goc.className += " het-han";
      han.textContent += " (đã hết hạn)";
      var bao = lay("bao-het-han");
      if (bao) { bao.hidden = false; }
    }
  }

  // Bấm Cài đặt xong thì hiện các bước tiếp theo
  if (nutCai && buoc) {
    nutCai.addEventListener("click", function () {
      setTimeout(function () {
        buoc.hidden = false;
        if (goiY) { goiY.hidden = true; }
      }, 700);
    });
  }

  // Nút sao chép link
  function saoChep(chu) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(chu);
    }
    return new Promise(function (xong, loi) {
      var o = d.createElement("textarea");
      o.value = chu;
      o.setAttribute("readonly", "");
      o.style.position = "fixed";
      o.style.opacity = "0";
      d.body.appendChild(o);
      o.select();
      o.setSelectionRange(0, chu.length);
      var duoc = false;
      try { duoc = d.execCommand("copy"); } catch (e) { duoc = false; }
      d.body.removeChild(o);
      if (duoc) { xong(); } else { loi(); }
    });
  }
  var cacNut = d.querySelectorAll("[data-sao-chep]");
  Array.prototype.forEach.call(cacNut, function (nut) {
    var chuGoc = nut.textContent;
    nut.addEventListener("click", function () {
      var link = location.href.split("#")[0];
      saoChep(link).then(function () {
        nut.textContent = "Đã sao chép link";
        setTimeout(function () { nut.textContent = chuGoc; }, 2200);
      }, function () {
        // Máy không cho chép tự động: hiện link ra để người dùng nhấn giữ và chép
        var o = d.createElement("input");
        o.className = "o-link";
        o.readOnly = true;
        o.value = link;
        o.setAttribute("aria-label", "Link trang này");
        nut.parentNode.replaceChild(o, nut);
        o.focus();
        o.select();
      });
    });
  });
})();
