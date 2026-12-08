/* 玄学议会 · 3:4 玄墨古金分享海报生成器（纯前端 Canvas，零后端算力）
 *
 * 导出：
 *   window.MysticPoster.renderCouncilPoster(data, locale) -> HTMLCanvasElement  // 1080×1440
 *   window.MysticPoster.renderStarPathPoster(data, locale) -> HTMLCanvasElement  // 1080×1440
 *   window.MysticPoster.downloadPoster(canvas, filename)
 *   window.MysticPoster.openPosterPreview(canvas, filename)
 *
 * 设计令牌：玄墨 #0c1519 / 古金 #d4b77b / 米金 #e9cb92 / 暗红 #8a2f28
 */
(function () {
  "use strict";

  var W = 1080, H = 1440;
  var INK = "#0c1519", INK2 = "#131f23", GOLD = "#d4b77b", GOLD2 = "#e9cb92";
  var PAPER = "#ede6d6", DIM = "#a9aa9f", RED = "#8a2f28", RED_BG = "#2a1517";
  var FONT_UI = '"Microsoft YaHei","PingFang SC","Noto Sans SC","Segoe UI",sans-serif';
  var FONT_SERIF = '"Songti SC","Noto Serif SC","SimSun",Georgia,serif';
  var FONT_EN = 'Georgia,"Palatino Linotype","Times New Roman",serif';

  function isEn(locale) { return locale === "en"; }
  function font(locale, size, weight, serif) {
    var family = isEn(locale) ? FONT_EN : (serif ? FONT_SERIF : FONT_UI);
    return (weight || "normal") + " " + size + "px " + family;
  }
  function brandDomain(data) { return (data && data.domain) || "mystic-council.app"; }

  function createCanvas() {
    var canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    return canvas;
  }

  /* ---------- 底纹与边框 ---------- */
  function lcg(seed) {
    var state = seed >>> 0;
    return function () {
      state = (state * 1664525 + 1013904223) >>> 0;
      return state / 4294967296;
    };
  }

  function drawBackground(ctx) {
    var bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, "#0c1519");
    bg.addColorStop(0.55, "#101d21");
    bg.addColorStop(1, "#0a1215");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    var glow = ctx.createRadialGradient(W / 2, 210, 40, W / 2, 240, 760);
    glow.addColorStop(0, "rgba(212,183,123,0.16)");
    glow.addColorStop(0.5, "rgba(212,183,123,0.04)");
    glow.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, W, H);

    var rand = lcg(20261209);
    for (var i = 0; i < 150; i++) {
      var x = rand() * W, y = rand() * H, r = rand() * 1.8 + 0.3;
      ctx.fillStyle = "rgba(237,230,214," + (rand() * 0.4 + 0.08).toFixed(2) + ")";
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function drawFrame(ctx) {
    ctx.strokeStyle = GOLD;
    ctx.lineWidth = 4;
    ctx.strokeRect(26, 26, W - 52, H - 52);
    ctx.strokeStyle = "rgba(212,183,123,0.55)";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(44, 44, W - 88, H - 88);
  }

  function drawCompass(ctx, cx, cy, radius, alpha) {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.globalAlpha = alpha == null ? 0.5 : alpha;
    ctx.strokeStyle = GOLD;
    ctx.fillStyle = GOLD;
    ctx.lineWidth = 2;
    [1, 0.78, 0.56].forEach(function (k) {
      ctx.beginPath();
      ctx.arc(0, 0, radius * k, 0, Math.PI * 2);
      ctx.stroke();
    });
    for (var i = 0; i < 24; i++) {
      var a = (Math.PI * 2 * i) / 24;
      var inner = radius * (i % 6 === 0 ? 0.84 : 0.92);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * inner, Math.sin(a) * inner);
      ctx.lineTo(Math.cos(a) * radius, Math.sin(a) * radius);
      ctx.stroke();
    }
    // 中央八角星
    ctx.beginPath();
    for (var j = 0; j < 8; j++) {
      var ang = (Math.PI * 2 * j) / 8 - Math.PI / 2;
      var rr = j % 2 === 0 ? radius * 0.34 : radius * 0.12;
      var px = Math.cos(ang) * rr, py = Math.sin(ang) * rr;
      if (j === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.restore();
  }

  function divider(ctx, y, width) {
    var w = width || 640;
    var grad = ctx.createLinearGradient((W - w) / 2, 0, (W + w) / 2, 0);
    grad.addColorStop(0, "rgba(212,183,123,0)");
    grad.addColorStop(0.5, GOLD);
    grad.addColorStop(1, "rgba(212,183,123,0)");
    ctx.strokeStyle = grad;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo((W - w) / 2, y);
    ctx.lineTo((W + w) / 2, y);
    ctx.stroke();
  }

  /* ---------- 文本排版 ---------- */
  function tokenize(text) {
    var raw = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
    if (!raw) return [];
    if (/\s/.test(raw)) return raw.split(" ");
    return raw.split("");
  }

  function wrapLines(ctx, text, maxWidth, maxLines) {
    var tokens = tokenize(text);
    var lines = [], line = "";
    var joiner = tokens.length && /\s/.test(String(text).trim()) ? " " : "";
    for (var i = 0; i < tokens.length; i++) {
      var candidate = line ? line + joiner + tokens[i] : tokens[i];
      if (ctx.measureText(candidate).width > maxWidth && line) {
        lines.push(line);
        line = tokens[i];
        if (maxLines && lines.length >= maxLines) { line = ""; break; }
      } else {
        line = candidate;
      }
    }
    if (line) lines.push(line);
    if (maxLines && lines.length > maxLines) lines = lines.slice(0, maxLines);
    return lines;
  }

  function drawParagraph(ctx, text, x, y, maxWidth, lineHeight, maxLines) {
    var lines = wrapLines(ctx, text, maxWidth, maxLines);
    lines.forEach(function (line, i) {
      ctx.fillText(line, x, y + i * lineHeight);
    });
    return y + lines.length * lineHeight;
  }

  function drawBrand(ctx, locale, y, domain) {
    divider(ctx, y - 26, 720);
    ctx.textAlign = "center";
    ctx.fillStyle = GOLD2;
    ctx.font = font(locale, 26, "600", true);
    ctx.fillText(isEn(locale) ? "MYSTIC COUNCIL" : "玄学议会", W / 2, y);
    ctx.fillStyle = DIM;
    ctx.font = font(locale, 17, "normal", false);
    ctx.fillText((isEn(locale)
      ? "Ink & Gold · Stargazing for Life · "
      : "玄墨古金 · 观星问命 · ") + (domain || brandDomain({})), W / 2, y + 34);
    ctx.textAlign = "left";
  }

  function drawChip(ctx, text, x, y, locale) {
    ctx.font = font(locale, 17, "600", false);
    var w = ctx.measureText(text).width + 34;
    ctx.strokeStyle = "rgba(212,183,123,0.65)";
    ctx.fillStyle = "rgba(212,183,123,0.10)";
    ctx.lineWidth = 1.5;
    roundRect(ctx, x, y - 22, w, 34, 17);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = GOLD;
    ctx.fillText(text, x + 17, y + 1);
    return w;
  }

  function roundRect(ctx, x, y, w, h, r) {
    var radius = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + w, y, x + w, y + h, radius);
    ctx.arcTo(x + w, y + h, x, y + h, radius);
    ctx.arcTo(x, y + h, x, y, radius);
    ctx.arcTo(x, y, x + w, y, radius);
    ctx.closePath();
  }

  /* ---------- 议会裁决卡 ---------- */
  function renderCouncilPoster(data, locale) {
    data = data || {};
    var en = isEn(locale);
    var canvas = createCanvas();
    var ctx = canvas.getContext("2d");
    drawBackground(ctx);
    drawCompass(ctx, W / 2, 330, 210, 0.20);
    drawFrame(ctx);

    ctx.textAlign = "center";
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 19, "600", false);
    ctx.fillText(en ? "MYSTIC COUNCIL · VERDICT" : "玄学议会 · 议会裁决书", W / 2, 118);
    ctx.fillStyle = PAPER;
    ctx.font = font(locale, 62, "600", true);
    ctx.fillText(en ? "Council Verdict" : "议会裁决", W / 2, 202);
    divider(ctx, 240, 520);
    ctx.textAlign = "left";

    // 问题
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 20, "600", false);
    ctx.fillText(en ? "THE QUESTION" : "所问之事", 120, 306);
    ctx.fillStyle = PAPER;
    ctx.font = font(locale, 40, "600", true);
    drawParagraph(ctx, data.question || (en ? "A question for the council" : "一问待决"), 120, 366, W - 240, 58, 3);

    // 票仓
    var votes = data.votes || {};
    var yes = Math.max(0, Number(votes.yes) || 0);
    var abstain = Math.max(0, Number(votes.abstain) || 0);
    var no = Math.max(0, Number(votes.no) || 0);
    var total = yes + abstain + no || 1;
    var barY = 566, barW = W - 240;
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 20, "600", false);
    ctx.fillText(en ? "VOTE TALLY" : "立场票仓", 120, barY - 22);
    ctx.textAlign = "right";
    ctx.fillStyle = DIM;
    ctx.font = font(locale, 17, "normal", false);
    ctx.fillText((yes + abstain + no) + (en ? " votes" : " 席"), W - 120, barY - 22);
    ctx.textAlign = "left";

    ctx.save();
    roundRect(ctx, 120, barY, barW, 30, 15);
    ctx.clip();
    var segments = [
      { value: yes, color: "#5f9a78" },
      { value: abstain, color: "#b99b5c" },
      { value: no, color: "#b45a4c" }
    ];
    var offset = 120;
    segments.forEach(function (seg) {
      var w = (barW * seg.value) / total;
      if (w > 0) {
        ctx.fillStyle = seg.color;
        ctx.fillRect(offset, barY, Math.max(w, 3), 30);
        offset += w;
      }
    });
    ctx.restore();

    var labels = [
      { label: en ? "In favor" : "赞成", value: yes, color: "#7fc39a", x: 120 },
      { label: en ? "Abstain" : "观望", value: abstain, color: GOLD2, x: 420 },
      { label: en ? "Against" : "反对", value: no, color: "#e08d7e", x: 720 }
    ];
    labels.forEach(function (item) {
      ctx.fillStyle = item.color;
      ctx.font = font(locale, 22, "600", false);
      ctx.fillText(item.label + "  " + item.value, item.x, barY + 76);
    });
    ctx.fillStyle = DIM;
    ctx.font = font(locale, 17, "normal", false);
    ctx.fillText(en ? "Live positions of every seated school" : "各派立论与交锋立场实时归仓", 120, barY + 110);

    // 议长判词
    var verdictY = 742, verdictH = 212;
    ctx.fillStyle = "rgba(19,31,35,0.88)";
    ctx.strokeStyle = "rgba(212,183,123,0.8)";
    ctx.lineWidth = 2;
    roundRect(ctx, 104, verdictY, W - 208, verdictH, 18);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 19, "600", false);
    ctx.fillText(en ? "MODERATOR'S VERDICT" : "议长判词", 140, verdictY + 50);
    ctx.fillStyle = GOLD2;
    ctx.font = font(locale, 40, "600", true);
    drawParagraph(ctx, data.verdict || (en ? "The council has reached its verdict." : "议会已达成裁决。"),
      140, verdictY + 112, W - 280, 54, 2);

    // 少数派警示录
    var dissentY = 992, dissentH = 286;
    ctx.fillStyle = RED_BG;
    ctx.strokeStyle = "rgba(212,183,123,0.85)";
    ctx.lineWidth = 2;
    roundRect(ctx, 104, dissentY, W - 208, dissentH, 16);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = RED;
    ctx.fillRect(104, dissentY, 10, dissentH);
    ctx.fillStyle = "#e1a195";
    ctx.font = font(locale, 19, "600", false);
    ctx.fillText(en ? "DISSENTING OPINION · THE MINORITY RECORD" : "少数派警示录 · 异见存档", 144, dissentY + 48);
    ctx.fillStyle = "#f0d9c9";
    ctx.font = font(locale, 25, "normal", false);
    var claims = [];
    (data.dissents || []).forEach(function (item) {
      if (typeof item === "string") claims.push(item);
      else if (item && item.claim) claims.push(item.claim);
      if (claims.length >= 3) return;
    });
    var dissentText = claims.length
      ? claims.slice(0, 3).map(function (claim, i) { return (i + 1) + ". " + claim; }).join("\n")
      : (en ? "No dissent was recorded — the council spoke with one voice."
            : "本次议会未留下少数派异见——诸派同声。");
    drawParagraph(ctx, dissentText, 144, dissentY + 96, W - 292, 44, 4);

    // 门派落款
    if ((data.schools || []).length) {
      ctx.fillStyle = DIM;
      ctx.font = font(locale, 17, "normal", false);
      ctx.fillText((en ? "Schools in session: " : "参断门派：") +
        data.schools.slice(0, 8).join(en ? ", " : "、"), 120, 1316);
    }
    ctx.textAlign = "center";
    ctx.fillStyle = "rgba(212,183,123,0.75)";
    ctx.font = font(locale, 15, "normal", false);
    ctx.fillText(data.date || new Date().toISOString().slice(0, 10), W / 2, 1310);

    drawBrand(ctx, locale, 1362, data.domain);
    return canvas;
  }

  /* ---------- 5 年星轨卡 ---------- */
  function renderStarPathPoster(data, locale) {
    data = data || {};
    var en = isEn(locale);
    var canvas = createCanvas();
    var ctx = canvas.getContext("2d");
    drawBackground(ctx);
    drawCompass(ctx, W / 2, 360, 220, 0.16);
    drawFrame(ctx);

    ctx.textAlign = "center";
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 19, "600", false);
    ctx.fillText(en ? "DIGITAL TWIN · STAR PATH" : "赛博分身 · 行运星轨", W / 2, 118);
    ctx.fillStyle = PAPER;
    ctx.font = font(locale, 58, "600", true);
    var title = data.title || (en ? "The Path You Chose" : "你所选择的道路");
    var titleLines = wrapLines(ctx, title, W - 280, 2);
    titleLines.forEach(function (line, i) { ctx.fillText(line, W / 2, 202 + i * 66); });
    divider(ctx, titleLines.length > 1 ? 306 : 252, 520);
    ctx.textAlign = "left";

    var subtitleY = titleLines.length > 1 ? 360 : 310;
    ctx.fillStyle = DIM;
    ctx.font = font(locale, 22, "normal", false);
    drawParagraph(ctx, data.subtitle || "", 120, subtitleY, W - 240, 34, 2);

    // 曲线星轨
    var years = (data.years || []).slice(0, 5);
    if (!years.length) {
      years = [{ year: new Date().getFullYear(), title: en ? "Start" : "起点", keyword: "" }];
    }
    var left = 148, right = W - 148, top = 520, bottom = 760;
    ctx.strokeStyle = "rgba(212,183,123,0.18)";
    ctx.lineWidth = 2;
    ctx.setLineDash([4, 12]);
    for (var g = 0; g < 3; g++) {
      var gy = top + (bottom - top) * (g + 1) / 4;
      ctx.beginPath();
      ctx.moveTo(left - 30, gy);
      ctx.lineTo(right + 30, gy);
      ctx.stroke();
    }
    ctx.setLineDash([]);

    var points = years.map(function (year, i) {
      var t = years.length === 1 ? 0.5 : i / (years.length - 1);
      var x = left + (right - left) * t;
      var wave = [0.42, 0.22, 0.55, 0.16, 0.38][i % 5];
      var y = top + (bottom - top) * wave;
      return { x: x, y: y, year: year };
    });

    var path = ctx.createLinearGradient(left, 0, right, 0);
    path.addColorStop(0, "rgba(212,183,123,0.25)");
    path.addColorStop(0.5, GOLD);
    path.addColorStop(1, "rgba(233,203,146,0.9)");
    ctx.strokeStyle = path;
    ctx.lineWidth = 4;
    ctx.beginPath();
    points.forEach(function (p, i) {
      if (i === 0) ctx.moveTo(p.x, p.y);
      else {
        var prev = points[i - 1];
        var cx = (prev.x + p.x) / 2;
        ctx.bezierCurveTo(cx, prev.y, cx, p.y, p.x, p.y);
      }
    });
    ctx.stroke();

    points.forEach(function (p, i) {
      var glow = ctx.createRadialGradient(p.x, p.y, 2, p.x, p.y, 26);
      glow.addColorStop(0, "rgba(233,203,146,0.95)");
      glow.addColorStop(1, "rgba(233,203,146,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(p.x, p.y, 26, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = INK;
      ctx.strokeStyle = GOLD2;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(p.x, p.y, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.textAlign = "center";
      ctx.fillStyle = GOLD2;
      ctx.font = font(locale, 24, "600", false);
      ctx.fillText(String(p.year.year || ""), p.x, bottom + 70);
      var keyword = p.year.keyword || p.year.title || "";
      ctx.fillStyle = DIM;
      ctx.font = font(locale, 16, "normal", false);
      ctx.save();
      ctx.textAlign = "center";
      var lines = wrapLines(ctx, keyword, 168, 2);
      lines.forEach(function (line, li) {
        ctx.fillText(line, p.x, p.y - 52 - (lines.length - 1 - li) * 22);
      });
      ctx.restore();
    });
    ctx.textAlign = "left";

    // 年度关键词卡
    var listY = 930;
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 20, "600", false);
    ctx.fillText(en ? "YEAR BY YEAR" : "逐年星轨", 120, listY);
    years.forEach(function (year, i) {
      var y = listY + 48 + i * 62;
      ctx.fillStyle = "rgba(19,31,35,0.85)";
      ctx.strokeStyle = "rgba(212,183,123,0.35)";
      ctx.lineWidth = 1.5;
      roundRect(ctx, 104, y - 30, W - 208, 50, 10);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = GOLD2;
      ctx.font = font(locale, 22, "600", false);
      ctx.fillText(String(year.year || ""), 132, y + 4);
      ctx.fillStyle = PAPER;
      ctx.font = font(locale, 20, "normal", false);
      var text = year.title || "";
      var keyword = year.keyword ? " · " + year.keyword : "";
      var line = text + keyword;
      while (ctx.measureText(line).width > W - 360 && line.length > 4) {
        line = line.slice(0, -2);
      }
      ctx.fillText(line, 250, y + 4);
    });

    // 综合气运
    var fortuneY = 1242;
    ctx.fillStyle = "rgba(42,21,23,0.65)";
    ctx.strokeStyle = "rgba(212,183,123,0.7)";
    ctx.lineWidth = 2;
    roundRect(ctx, 104, fortuneY - 6, W - 208, 94, 14);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = GOLD;
    ctx.font = font(locale, 18, "600", false);
    ctx.fillText(en ? "OVERALL FORTUNE" : "综合气运签文", 132, fortuneY + 32);
    ctx.fillStyle = GOLD2;
    ctx.font = font(locale, 22, "normal", false);
    drawParagraph(ctx, data.summary || data.fortune || "—", 132, fortuneY + 66, W - 300, 30, 2);

    drawBrand(ctx, locale, 1388, data.domain);
    return canvas;
  }

  /* ---------- 导出与预览 ---------- */
  function downloadPoster(canvas, filename) {
    var name = filename || "mystic-council-poster.png";
    function save(url) {
      var link = document.createElement("a");
      link.download = name;
      link.href = url;
      document.body.appendChild(link);
      link.click();
      setTimeout(function () { link.remove(); }, 0);
    }
    if (canvas.toBlob) {
      canvas.toBlob(function (blob) {
        if (!blob) { save(canvas.toDataURL("image/png")); return; }
        var url = URL.createObjectURL(blob);
        save(url);
        setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
      }, "image/png");
    } else {
      save(canvas.toDataURL("image/png"));
    }
  }

  var STYLE_ID = "mystic-poster-style";
  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent =
      ".mystic-poster-overlay{position:fixed;inset:0;z-index:10000;display:flex;align-items:center;" +
      "justify-content:center;padding:24px;background:rgba(5,10,12,.82);backdrop-filter:blur(6px)}" +
      ".mystic-poster-overlay *{box-sizing:border-box}" +
      ".mystic-poster-card{position:relative;display:flex;flex-direction:column;gap:12px;align-items:center;" +
      "max-height:94vh;max-width:min(620px,94vw)}" +
      ".mystic-poster-card img{max-height:74vh;max-width:100%;border:1px solid #d4b77b;" +
      "border-radius:12px;box-shadow:0 28px 80px rgba(0,0,0,.65);background:#0c1519}" +
      ".mystic-poster-actions{display:flex;gap:10px;flex-wrap:wrap;justify-content:center}" +
      ".mystic-poster-actions button{background:linear-gradient(135deg,#9a7b34,#d4b77b);color:#14100a;" +
      "border:0;border-radius:9px;padding:10px 22px;font:inherit;font-weight:700;cursor:pointer}" +
      ".mystic-poster-actions button.ghost{background:transparent;color:#e9cb92;border:1px solid #d4b77b66}" +
      ".mystic-poster-tip{color:#a9aa9f;font-size:12px;margin:0}" +
      ".mystic-poster-close{position:absolute;top:-14px;right:-14px;width:36px;height:36px;border-radius:50%;" +
      "border:1px solid #d4b77b;background:#0c1519;color:#d4b77b;font-size:20px;line-height:1;cursor:pointer}";
    document.head.appendChild(style);
  }

  function openPosterPreview(canvas, filename) {
    ensureStyle();
    var overlay = document.getElementById("mystic-poster-overlay");
    if (!overlay) {
      overlay = document.createElement("div");
      overlay.id = "mystic-poster-overlay";
      overlay.className = "mystic-poster-overlay";
      document.body.appendChild(overlay);
    }
    var en = document.documentElement.lang === "en";
    var url = canvas.toDataURL("image/png");
    overlay.innerHTML = "";
    var card = document.createElement("div");
    card.className = "mystic-poster-card";
    var close = document.createElement("button");
    close.className = "mystic-poster-close";
    close.type = "button";
    close.setAttribute("aria-label", en ? "Close preview" : "关闭预览");
    close.textContent = "×";
    var img = document.createElement("img");
    img.alt = en ? "Share poster preview" : "分享海报预览";
    img.src = url;
    var actions = document.createElement("div");
    actions.className = "mystic-poster-actions";
    var download = document.createElement("button");
    download.type = "button";
    download.textContent = en ? "Download PNG" : "下载高清 PNG";
    var cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "ghost";
    cancel.textContent = en ? "Close" : "关闭";
    var tip = document.createElement("p");
    tip.className = "mystic-poster-tip";
    tip.textContent = en ? "1080 × 1440 · 3:4 · ready to share" : "1080 × 1440 · 3:4 · 可直接分享";
    actions.appendChild(download);
    actions.appendChild(cancel);
    card.appendChild(close);
    card.appendChild(img);
    card.appendChild(actions);
    card.appendChild(tip);
    overlay.appendChild(card);

    function hide() { overlay.remove(); }
    close.onclick = hide;
    cancel.onclick = hide;
    overlay.onclick = function (event) { if (event.target === overlay) hide(); };
    download.onclick = function () { downloadPoster(canvas, filename); };
    document.addEventListener("keydown", function escape(event) {
      if (event.key === "Escape") { hide(); document.removeEventListener("keydown", escape); }
    });
  }

  window.MysticPoster = {
    renderCouncilPoster: renderCouncilPoster,
    renderStarPathPoster: renderStarPathPoster,
    downloadPoster: downloadPoster,
    openPosterPreview: openPosterPreview
  };
})();
