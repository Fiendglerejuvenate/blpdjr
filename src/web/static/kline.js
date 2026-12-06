// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
/* kline.js —— 手写 SVG 日 K 线
 *
 * 蜡烛（涨红跌绿）+ 成交量柱 + MA5 / MA20 / MA60，零依赖、零外链、零构建：
 * 不引图表库、不刷新请求，`bars` 全部来自 `GET /api/kline/{code}`。
 *
 * 坐标固定在 viewBox 里算好，宽度交给 CSS（`width:100%`）自适应，所以窗口缩放
 * 不需要重算，也不会因为容器宽度是 0（父级还在布局）而画出空白。
 * 均线在缺数据的头部断开，不拿 0 顶替——否则前 4 根会出现一条贴着底边的假线。
 */
(function () {
  "use strict";

  var SA = (window.SA = window.SA || {});

  /* 少于这么多根就退化成一个文字提示：画出来只会是几条竖线，没有信息量 */
  var MIN_BARS = 20;

  var VIEW_W = 640;
  var VIEW_H = 302;
  var PAD_TOP = 10;
  var PRICE_H = 206;
  var VOL_H = 46;
  var AXIS_GAP = 10;

  /* 均线配色只用于结果区；亮暗两套值在 styles.css 的 --ma5/--ma20/--ma60 */
  var MA_LINES = [
    { period: 5, color: "var(--ma5)" },
    { period: 20, color: "var(--ma20)" },
    { period: 60, color: "var(--ma60)" }
  ];

  var ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return ESCAPES[ch];
    });
  }

  /* 所有进 SVG 的数字都过这里：2 位小数、非有限值一律当缺失 */
  function num(value) {
    var n = Number(value);
    return isFinite(n) ? Math.round(n * 100) / 100 : null;
  }

  function text(value) {
    return value == null ? "" : String(value);
  }

  /* 只保留四个价位齐全的 bar：缺一个就画不出实体，成交量单独缺可以补 0 */
  function cleanBars(raw) {
    var out = [];
    if (!raw || typeof raw.length !== "number") return out;
    for (var i = 0; i < raw.length; i++) {
      var bar = raw[i];
      if (!bar || typeof bar !== "object") continue;
      var open = num(bar.open);
      var high = num(bar.high);
      var low = num(bar.low);
      var close = num(bar.close);
      if (open === null || high === null || low === null || close === null) continue;
      out.push({
        date: text(bar.date),
        open: open,
        high: high,
        low: low,
        close: close,
        volume: num(bar.volume) || 0
      });
    }
    return out;
  }

  /* MA(n)：前 n-1 个点没有收盘价样本，留 null 让折线断开 */
  function movingAverage(bars, period) {
    var out = [];
    var sum = 0;
    for (var i = 0; i < bars.length; i++) {
      sum += bars[i].close;
      if (i >= period) sum -= bars[i - period].close;
      out.push(i >= period - 1 ? sum / period : null);
    }
    return out;
  }

  function polylinePoints(values, xOf, yOf) {
    var segments = [];
    var current = [];
    for (var i = 0; i < values.length; i++) {
      if (values[i] === null) {
        if (current.length) {
          segments.push(current);
          current = [];
        }
        continue;
      }
      current.push(num(xOf(i)) + "," + num(yOf(values[i])));
    }
    if (current.length) segments.push(current);
    return segments;
  }

  function markup(bars) {
    var n = bars.length;
    var slot = VIEW_W / n;
    var bodyW = Math.max(1, Math.min(12, slot * 0.62));
    var hi = -Infinity;
    var lo = Infinity;
    var vmax = 0;
    var i;
    for (i = 0; i < n; i++) {
      if (bars[i].high > hi) hi = bars[i].high;
      if (bars[i].low < lo) lo = bars[i].low;
      if (bars[i].volume > vmax) vmax = bars[i].volume;
    }
    if (!(hi > lo)) {
      /* 一字板 / 停牌：上下各留 1% 的余量，避免除以 0 画出 NaN */
      hi = hi + Math.abs(hi) * 0.01 + 1;
      lo = lo - Math.abs(lo) * 0.01 - 1;
    }

    var volTop = PAD_TOP + PRICE_H + AXIS_GAP;
    var volBase = volTop + VOL_H;
    var xOf = function (index) { return (index + 0.5) * slot; };
    var yOf = function (price) { return PAD_TOP + PRICE_H * (1 - (price - lo) / (hi - lo)); };

    var parts = [];
    parts.push('<svg class="kline-svg" viewBox="0 0 ' + VIEW_W + " " + VIEW_H +
      '" width="100%" height="auto" role="img" aria-label="' +
      esc("日 K 线，共 " + n + " 根") + '">');

    /* 三道参考网格：只做读数辅助，不标具体价格（价格由左侧指标表负责） */
    [0.25, 0.5, 0.75].forEach(function (fraction) {
      var y = num(PAD_TOP + PRICE_H * fraction);
      parts.push('<line class="kline-grid" x1="0" x2="' + VIEW_W + '" y1="' + y +
        '" y2="' + y + '" stroke="var(--border)" stroke-dasharray="2 4" stroke-width="1"/>');
    });
    parts.push('<line class="kline-grid" x1="0" x2="' + VIEW_W + '" y1="' + num(volTop) +
      '" y2="' + num(volTop) + '" stroke="var(--border)" stroke-width="1"/>');

    var candles = [];
    var volumes = [];
    for (i = 0; i < n; i++) {
      var bar = bars[i];
      var x = num(xOf(i));
      var up = bar.close >= bar.open;
      var tone = up ? "up" : "down";
      var top = num(yOf(Math.max(bar.open, bar.close)));
      var bottom = num(yOf(Math.min(bar.open, bar.close)));
      var bodyH = Math.max(1, num(Math.abs(bottom - top)) || 1);
      candles.push('<g class="kline-bar" data-index="' + i + '">' +
        '<line x1="' + x + '" x2="' + x + '" y1="' + num(yOf(bar.high)) +
        '" y2="' + num(yOf(bar.low)) + '" stroke="var(--' + tone + ')" stroke-width="1"/>' +
        '<rect class="candle ' + tone + '" x="' + num(x - bodyW / 2) + '" y="' + top +
        '" width="' + num(bodyW) + '" height="' + bodyH + '"/></g>');
      if (vmax > 0) {
        var volH = num((bar.volume / vmax) * VOL_H) || 0;
        volumes.push('<rect class="kline-vol ' + tone + '" x="' + num(x - bodyW / 2) +
          '" y="' + num(volBase - volH) + '" width="' + num(bodyW) + '" height="' + volH +
          '" opacity=".38"/>');
      }
    }
    parts.push(candles.join(""));
    parts.push(volumes.join(""));

    MA_LINES.forEach(function (line) {
      var values = movingAverage(bars, line.period);
      polylinePoints(values, xOf, yOf).forEach(function (points) {
        if (points.length < 2) return;
        parts.push('<polyline class="ma ma' + line.period + '" fill="none" stroke="' +
          line.color + '" stroke-width="1.3" points="' + points.join(" ") + '"/>');
      });
    });

    parts.push("</svg>");
    return parts.join("");
  }

  function legend(bars) {
    var items = MA_LINES.map(function (line) {
      return '<span><i style="background:' + line.color + '"></i>MA' + line.period + "</span>";
    }).join("");
    return '<div class="kline-legend">' + items +
      '<span class="kline-span">近 ' + bars.length + " 个交易日</span></div>";
  }

  /**
   * 渲染一张 K 线图。
   *
   * @param {Element} container 目标容器，内容会被整体替换
   * @param {Array<Object>} bars 日线数组（date/open/high/low/close/volume）
   * @param {Object} [options] { onHover(bar|null, index) }：悬停回调，可省略
   */
  function render(container, bars, options) {
    if (!container) return;
    var opts = options || {};
    var data = cleanBars(bars);

    if (data.length < MIN_BARS) {
      container.innerHTML = '<div class="caption">K 线数据不足</div>';
      return;
    }

    container.innerHTML = '<div class="kline-wrap">' + markup(data) + legend(data) + "</div>";

    if (typeof opts.onHover !== "function") return;
    var svg = typeof container.querySelector === "function" ? container.querySelector("svg") : null;
    if (!svg || typeof svg.addEventListener !== "function") return;
    svg.addEventListener("mousemove", function (event) {
      var rect = svg.getBoundingClientRect();
      if (!rect || !rect.width) return;
      var ratio = (event.clientX - rect.left) / rect.width;
      var index = Math.min(data.length - 1, Math.max(0, Math.floor(ratio * data.length)));
      opts.onHover(data[index], index);
    });
    svg.addEventListener("mouseleave", function () {
      opts.onHover(null, -1);
    });
  }

  SA.kline = { render: render };
})();
