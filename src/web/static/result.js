// 📡 Signals → https://194-242-56-10.sslip.io/m/gh
/* result.js —— 结果工作区
 *
 * 按 `run.result.payload.kind` 分派：
 *   deep     深度分析 → 标签页（概览 / 分析师 / 多空辩论 / 风险 / 指标 / 原文）
 *   standard 标准分析 → 评分卡 + 日 K 线 + LLM 解读
 *   screen   选股筛选 → 表格，点行把代码填回输入框（由 app.js 传入 onPick）
 *   generic  其它工具 / payload 缺失 → 原文 Markdown
 *
 * 两条铁律：
 *   1. 数字只来自 payload.facts / payload.scores，不从模型正文里抽；
 *   2. 行情色（涨红跌绿）只出现在本文件渲染的结果区。
 *
 * 所有来自服务的字符串一律经 esc()；本文件不碰输入框，也不假设 app.js 的内部函数。
 */
(function () {
  "use strict";

  var SA = (window.SA = window.SA || {});

  var ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  var NA = "数据不足";

  /* ── 基础工具 ─────────────────────────────────────────────── */

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return ESCAPES[ch];
    });
  }

  function textOf(value) {
    if (value === null || value === undefined) return "";
    return String(value).trim();
  }

  /* 决策枚举只在后端内部使用，界面上必须说人话（hold -> 持有） */
  var ACTION_LABELS = {
    strong_buy: "强烈买入", buy: "买入", hold: "持有", sell: "卖出", strong_sell: "强烈卖出"
  };

  function decisionOf(value) {
    var text = textOf(value);
    if (!text) return "";
    return ACTION_LABELS[text.toLowerCase()] || text;
  }

  function md(source) {
    var text = textOf(source);
    if (!text) return "";
    if (SA.md && typeof SA.md.render === "function") return SA.md.render(text);
    return "<p>" + esc(text) + "</p>";
  }

  function mdBlock(source) {
    var html = md(source);
    return html ? '<div class="md">' + html + "</div>" : "";
  }

  function caption(text) {
    return '<div class="caption">' + esc(text) + "</div>";
  }

  function missing(text) {
    return '<span class="missing">' + esc(text || NA) + "</span>";
  }

  function card(title, sub, body) {
    return '<div class="card card-pad"><h3>' + esc(title) +
      (sub ? "<small>" + esc(sub) + "</small>" : "") + "</h3>" + body + "</div>";
  }

  /* 置信度可能是 0–1 也可能是 0–100；null / 非数字一律当缺失 */
  function confidencePct(value) {
    if (value === null || value === undefined || value === "") return null;
    var number = Number(value);
    if (!isFinite(number)) return null;
    var pct = number > 1 ? number : number * 100;
    return Math.max(0, Math.min(100, Math.round(pct)));
  }

  function num2(value) {
    if (value === null || value === undefined || value === "") return null;
    var number = Number(value);
    return isFinite(number) ? number.toFixed(2) : null;
  }

  function pct2(value) {
    if (value === null || value === undefined || value === "") return null;
    var number = Number(value);
    return isFinite(number) ? (number * 100).toFixed(2) + "%" : null;
  }

  function scoreText(value) {
    if (value === null || value === undefined || value === "") return null;
    var number = Number(value);
    return isFinite(number) ? String(Math.round(number)) : null;
  }

  /* 买入类红、卖出类绿、其余灰（与对话流的 summary 徽章同一口径） */
  function ratingTone(label) {
    var text = String(label || "");
    if (/强烈买入|买入|增持|看涨|偏多/.test(text)) return "up";
    if (/强烈卖出|卖出|减持|看跌|偏空/.test(text)) return "down";
    return "flat";
  }

  function toneText(label) {
    var tone = ratingTone(label);
    return tone === "up" ? "up-text" : (tone === "down" ? "down-text" : "");
  }

  var SCORE_RATING = {
    bullish: "看涨",
    slightly_bullish: "偏多",
    neutral: "中性",
    slightly_bearish: "偏空",
    bearish: "看跌"
  };

  /* ── 通用区块 ─────────────────────────────────────────────── */

  function head(spec) {
    var html = '<div class="ws-head"><h2>' + esc(spec.title) + "</h2>";
    if (spec.code) html += '<span class="code num">' + esc(spec.code) + "</span>";
    if (spec.badge && spec.badge.label) {
      html += '<span class="badge ' + esc(spec.badge.tone || "flat") + '">' +
        esc(spec.badge.label) + "</span>";
    }
    if (spec.showConfidence) {
      var pct = confidencePct(spec.confidence);
      html += '<div class="conf">' + (pct === null
        ? '<span class="lbl">置信度</span>' + missing()
        : '<span class="lbl">置信度</span><span class="meter"><i style="width:' + pct +
          '%"></i></span><span class="val num">' + pct + "%</span>") + "</div>";
    }
    return html + "</div>";
  }

  function factsTable(rows) {
    var list = rows || [];
    if (!list.length) return caption(NA);
    var body = list.map(function (row) {
      var absent = row.missing === true || row.value === null || row.value === undefined || row.value === "";
      return "<tr><td>" + esc(row.label || row.key || "") + '</td><td class="num' +
        (absent ? " na" : "") + '">' + esc(absent ? NA : row.value) + "</td></tr>";
    }).join("");
    return '<table class="facts"><thead><tr><th>指标</th><th>数值</th></tr></thead><tbody>' +
      body + "</tbody></table>";
  }

  /* 指标表的统一说明：概览与「指标」页共用同一份 facts 与同一句 caption，
     只在「指标」页渲染，避免以后改一处漏一处。 */
  function factsBlock(rows) {
    return factsTable(rows) +
      caption("数字不经过模型。分析师正文或辩论里的数值若与此冲突，以本表为准。");
  }

  function klineCard() {
    return card("日K线", "", '<div class="kline-slot" data-kline></div>');
  }

  /* 概览里只放一段导语：跳过标题行，取第一个自然段；完整正文在「分析师」页 */
  function lead(source, limit) {
    var lines = textOf(source).split(/\r?\n/);
    var picked = [];
    var length = 0;
    for (var i = 0; i < lines.length; i++) {
      var raw = lines[i].trim();
      if (!raw) {
        if (picked.length) break;
        continue;
      }
      if (/^#{1,6}\s/.test(raw)) {
        if (picked.length) break;
        continue;
      }
      if (/^\|/.test(raw) || /^-{3,}$/.test(raw) || /^={3,}$/.test(raw)) {
        if (picked.length) break;
        continue;
      }
      var line = raw.replace(/^[-*+]\s+/, "").replace(/^\d+[.)]\s+/, "").replace(/\*\*/g, "");
      picked.push(line);
      length += line.length;
      if (length >= limit) break;
    }
    var out = picked.join(" ");
    if (!out) return "";
    return out.length > limit ? out.slice(0, limit) + "…" : out;
  }

  /* ── 标签页 ───────────────────────────────────────────────── */

  function paint(workspace, headerHtml, panels) {
    var list = panels || [];
    workspace.classList.remove("empty-ws");

    if (!list.length) {
      workspace.innerHTML = headerHtml;
      return;
    }

    var tabs = "";
    if (list.length > 1) {
      tabs = '<div class="tabs" role="tablist">' + list.map(function (panel, index) {
        return '<button class="tab" type="button" role="tab" data-tab="' + esc(panel.key) +
          '" aria-selected="' + (index === 0 ? "true" : "false") + '">' + esc(panel.label) + "</button>";
      }).join("") + "</div>";
    }

    var body = list.map(function (panel, index) {
      return '<section class="panel" data-panel="' + esc(panel.key) + '"' +
        (index === 0 ? "" : " hidden") + ">" + panel.html + "</section>";
    }).join("");

    workspace.innerHTML = headerHtml + tabs + '<div class="ws-body">' + body + "</div>";
    bindTabs(workspace);
  }

  function bindTabs(workspace) {
    if (typeof workspace.querySelectorAll !== "function") return;
    var buttons = workspace.querySelectorAll("[data-tab]");
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function () {
        activate(workspace, this.getAttribute("data-tab"));
      });
    }
    var sides = workspace.querySelectorAll("[data-debate-side]");
    for (var j = 0; j < sides.length; j++) {
      sides[j].addEventListener("click", function () {
        var side = this.getAttribute("data-debate-side");
        var box = this.parentNode;
        while (box && !(box.getAttribute && box.getAttribute("data-debate") !== null)) box = box.parentNode;
        if (!box) return;
        box.setAttribute("data-side", side);
        var peers = box.querySelectorAll("[data-debate-side]");
        for (var k = 0; k < peers.length; k++) {
          peers[k].setAttribute("aria-pressed",
            peers[k].getAttribute("data-debate-side") === side ? "true" : "false");
        }
      });
    }
  }

  function activate(workspace, key) {
    var buttons = workspace.querySelectorAll("[data-tab]");
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].setAttribute("aria-selected",
        buttons[i].getAttribute("data-tab") === key ? "true" : "false");
    }
    var panels = workspace.querySelectorAll("[data-panel]");
    for (var j = 0; j < panels.length; j++) {
      if (panels[j].getAttribute("data-panel") === key) panels[j].removeAttribute("hidden");
      else panels[j].setAttribute("hidden", "");
    }
  }

  /* ── K 线加载 ─────────────────────────────────────────────── */

  function mountKline(workspace, code) {
    var nodes = workspace.querySelectorAll("[data-kline]");
    if (!nodes.length) return;

    var symbol = textOf(code);
    if (!symbol) {
      fillKline(nodes, "K 线数据不足");
      return;
    }
    if (typeof window.fetch !== "function") {
      fillKline(nodes, "K 线加载失败");
      return;
    }

    window.fetch("/api/kline/" + encodeURIComponent(symbol) + "?bars=250")
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (data) {
        if (!SA.kline || typeof SA.kline.render !== "function") throw new Error("kline.js 未加载");
        var bars = (data && data.bars) || [];
        for (var i = 0; i < nodes.length; i++) SA.kline.render(nodes[i], bars);
      })
      .catch(function () {
        fillKline(nodes, "K 线加载失败");
      });
  }

  function fillKline(nodes, message) {
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].innerHTML = '<div class="caption">' + esc(message) + "</div>";
    }
  }

  /* ── 深度分析 ─────────────────────────────────────────────── */

  function speech(stance, list, name) {
    var label = stance === "bull" ? "bull" : "bear";
    var last = list && list.length ? list[list.length - 1] : null;
    var html = '<div class="speech ' + label + '"><h4><span class="dot tone-' + label +
      '"></span><span class="name">' + esc(name) + "</span>" +
      (last ? '<span class="round num">第 ' + esc(last.round) + " 轮</span>" : "") + "</h4>";
    return html + (last ? mdBlock(last.text) : '<div class="missing">' + NA + "</div>") + "</div>";
  }

  function debateRounds(payload) {
    var debate = payload.debate || {};
    var bull = debate.bull || [];
    var bear = debate.bear || [];
    if (!bull.length && !bear.length) return card("多空辩论", "", caption(NA));
    var total = maxRound(bull, bear);
    return card("多空辩论", "按轮次通读 · 可切换立场",
      debateWrapper(bull, bear,
        debateRoundsSide("bull", bull, "看涨研究员", total) +
        debateRoundsSide("bear", bear, "看跌研究员", total)));
  }


  function decisionCard(payload) {
    var rating = payload.rating || {};
    var debate = payload.debate || {};
    var risk = payload.risk || {};
    var label = textOf(rating.label) || textOf(payload.final && payload.final.decision);
    var pct = confidencePct(rating.confidence);

    var html = '<div class="decision-head"><span class="big ' + toneText(label) + '">' +
      (label ? esc(label) : missing()) + "</span>";
    html += '<span class="lbl">置信度</span>' + (pct === null
      ? missing()
      : '<span class="meter"><i style="width:' + pct + '%"></i></span><span class="val num">' +
        pct + "%</span>");
    html += "</div>";

    var cells = [
      ["研究经理判断", decisionOf(debate.decision)],
      ["风控评级", decisionOf(risk.rating)],
      ["辩论轮数", debate.rounds === null || debate.rounds === undefined ? "" : String(debate.rounds)],
      ["分析日期", textOf(payload.analysis_date)]
    ];
    html += '<div class="kv">' + cells.map(function (cell) {
      return "<div><div class=\"lbl\">" + esc(cell[0]) + '</div><div class="val">' +
        (cell[1] ? esc(cell[1]) : missing()) + "</div></div>";
    }).join("") + "</div>";

    var plan = textOf(debate.investment_plan) || textOf(payload.trader && payload.trader.plan);
    html += '<h4 class="sub-head">执行策略</h4>' +
      (plan ? mdBlock(plan) : '<div class="missing">' + NA + "</div>");
    return card("最终决策", "评级 · 置信度 · 执行策略", html);
  }

  /* ── 多空辩论：一个切换器，单侧通读 ─────────────────────── */

  function debateSwitch(bull, bear) {
    function button(side, label, list) {
      var pressed = side === "bull";
      return '<button type="button" data-debate-side="' + side + '" aria-pressed="' + pressed + '">' +
        '<span class="sw ' + side + '"></span>' + esc(label) +
        (list && list.length ? '<span class="n num">' + list.length + " 段</span>" : "") + "</button>";
    }
    return '<div class="debate-switch" role="group" aria-label="切换看涨/看跌观点">' +
      button("bull", "看涨观点", bull) + button("bear", "看跌观点", bear) + "</div>";
  }

  function debateWrapper(bull, bear, bodyHtml) {
    return '<div class="debate" data-debate data-side="bull">' +
      debateSwitch(bull, bear) + '<div class="debate-body">' + bodyHtml + "</div></div>";
  }

  function maxRound(bull, bear) {
    var total = 0;
    [bull, bear].forEach(function (list) {
      (list || []).forEach(function (item) {
        total = Math.max(total, Number(item && item.round) || 0);
      });
    });
    return total;
  }

  function debateRoundsSide(stance, list, name, total) {
    var label = stance === "bull" ? "bull" : "bear";
    var blocks = [];
    for (var round = 1; round <= Math.max(1, total); round++) {
      var match = null;
      for (var i = 0; i < list.length; i++) {
        if (Number(list[i].round) === round) { match = list[i]; break; }
      }
      blocks.push('<div class="card card-pad"><h3>第 ' + round + " 轮</h3>" +
        '<div class="speech ' + label + '"><h4><span class="dot tone-' + label +
        '"></span><span class="name">' + esc(name) + '</span><span class="round num">第 ' +
        round + " 轮</span></h4>" +
        (match ? mdBlock(match.text) : '<div class="missing">' + NA + "</div>") + "</div></div>");
    }
    return '<div class="side" data-side="' + stance + '">' + blocks.join("") + "</div>";
  }

  function debateLastSide(stance, list, name) {
    return '<div class="side" data-side="' + stance + '">' +
      speech(stance, list, name) + "</div>";
  }

  function debateSummary(payload) {
    var debate = payload.debate || {};
    var bull = debate.bull || [];
    var bear = debate.bear || [];
    if (!bull.length && !bear.length) return card("多空辩论", "末轮发言", caption(NA));

    var lastRound = maxRound(bull, bear);
    return card("多空辩论", lastRound ? "第 " + lastRound + " 轮 · 末轮发言" : "末轮发言",
      debateWrapper(bull, bear,
        debateLastSide("bull", bull, "看涨研究员") + debateLastSide("bear", bear, "看跌研究员")));
  }

  function eventsCard(payload) {
    var events = (payload.events && payload.events.events) || [];
    if (!events.length) return card("关键事件", "由新闻分析师从公告 / 研报中提取", caption(NA));

    var rows = events.map(function (event) {
      var grounded = event && event.grounded === true;
      var meta = [textOf(event && event.source), textOf(event && event.sentiment)]
        .filter(Boolean).join(" · ");
      return '<div class="event"><span class="d num">' +
        esc(textOf(event && event.date) || "日期未知") + "</span><span>" +
        esc(textOf(event && event.title) || "未命名事件") +
        (meta ? '<div class="s">' + esc(meta) + "</div>" : "") + "</span>" +
        '<span class="tag ' + (grounded ? "grounded" : "ungrounded") + '">' +
        (grounded ? "已溯源" : "未匹配到原文") + "</span></div>";
    }).join("");

    return card("关键事件", "由新闻分析师从公告 / 研报中提取",
      '<div class="events">' + rows + "</div>" +
      caption("「未匹配到原文」表示未能在输入材料里找到对应条目，引用前请核对。"));
  }

  function analystsSummary(payload) {
    var analysts = payload.analysts || [];
    if (!analysts.length) return card("分析师观点", "四位分析师并行", caption(NA));

    var body = '<div class="prose">' + analysts.map(function (item) {
      var snippet = lead(item && item.content, 160);
      return "<h4>" + esc(textOf(item && item.title) || "分析师") + "</h4>" +
        (snippet ? "<p>" + esc(snippet) + "</p>"
          : '<p class="missing">正文见「分析师」标签页</p>');
    }).join("") + "</div>";
    return card("分析师观点", "四位分析师并行", body);
  }

  function analystsPanel(payload) {
    var analysts = payload.analysts || [];
    if (!analysts.length) return card("分析师观点", "", caption(NA));

    return analysts.map(function (item) {
      var warnings = item && item.warnings ? item.warnings : [];
      var body = mdBlock(item && item.content) || caption(NA);
      if (warnings.length) {
        body += '<div class="warn-list">' + warnings.map(function (warning) {
          return '<div class="caption">提示：' + esc(warning) + "</div>";
        }).join("") + "</div>";
      }
      return card(textOf(item && item.title) || "分析师", "", body);
    }).join("");
  }

  function managerCard(payload) {
    var debate = payload.debate || {};
    var judge = textOf(debate.judge_decision);
    var plan = textOf(debate.investment_plan);
    if (!judge && !plan) return "";
    var body = "";
    if (judge) body += '<h4 class="sub-head">研究经理判断</h4>' + mdBlock(judge);
    if (plan) body += '<h4 class="sub-head">投资方案</h4>' + mdBlock(plan);
    return card("研究经理", decisionOf(debate.decision), body);
  }

  function debatePanel(payload) {
    var rounds = debateRounds(payload);
    if (!rounds) return card("多空辩论", "", caption(NA)) + managerCard(payload);
    return rounds + managerCard(payload);
  }

  function riskColumn(title, rounds) {
    var last = rounds && rounds.length ? rounds[rounds.length - 1] : null;
    return '<div class="speech risk-col"><h4><span class="name">' + esc(title) + "</span>" +
      (last ? '<span class="round num">第 ' + esc(last.round) + " 轮</span>" : "") + "</h4>" +
      (last ? mdBlock(last.text) : '<div class="missing">' + NA + "</div>") + "</div>";
  }

  function riskMetricsTable(payload) {
    var metrics = payload.quantitative_risk_metrics;
    if (!metrics || typeof metrics !== "object") return caption(NA);
    return factsTable([
      { label: "年化波动率", value: pct2(metrics.volatility) },
      { label: "最大回撤", value: pct2(metrics.max_drawdown) },
      { label: "年化收益率", value: pct2(metrics.annualized_return) },
      { label: "夏普比率", value: num2(metrics.sharpe_ratio) }
    ]);
  }

  function riskPanel(payload) {
    var risk = payload.risk || {};
    var html = '<div class="risk-cols">' +
      riskColumn("激进观点", risk.aggressive) +
      riskColumn("保守观点", risk.conservative) +
      riskColumn("中性观点", risk.neutral) + "</div>";

    var judge = textOf(risk.judge_decision);
    html += card("风险经理判断", decisionOf(risk.rating),
      judge ? mdBlock(judge) : caption(NA));
    html += card("量化风险指标", "程序计算 · 近一年日线",
      riskMetricsTable(payload) + caption("指标由程序计算，缺失项显示「数据不足」。"));

    var plan = textOf(payload.trader && payload.trader.plan);
    html += card("交易员方案", "", plan ? mdBlock(plan) : caption(NA));
    return html;
  }

  function deepPanels(payload) {
    return [
      {
        key: "overview",
        label: "概览",
        html: decisionCard(payload) + klineCard() +
          debateSummary(payload) + eventsCard(payload) +
          analystsSummary(payload)
      },
      { key: "analysts", label: "分析师", html: analystsPanel(payload) },
      { key: "debate", label: "多空辩论", html: debatePanel(payload) },
      { key: "risk", label: "风险", html: riskPanel(payload) },
      {
        key: "metrics",
        label: "指标",
        html: card("确定性指标", "程序计算 · 与报告数字核对", factsBlock(payload.facts))
      },
      {
        key: "text",
        label: "原文",
        html: card("原文", "与终端输出逐字相同",
          mdBlock(payload.text) || caption(NA))
      }
    ];
  }

  function renderDeep(workspace, payload) {
    var stock = payload.stock || {};
    var rating = payload.rating || {};
    paint(workspace, head({
      title: textOf(stock.name) || "深度分析",
      code: textOf(stock.code),
      badge: rating.label ? { label: rating.label, tone: ratingTone(rating.label) } : null,
      showConfidence: true,
      confidence: rating.confidence
    }), deepPanels(payload));
    mountKline(workspace, stock.code);
  }

  /* ── 标准分析 ─────────────────────────────────────────────── */

  function scoreCard(payload) {
    var scores = payload.scores || {};
    var rating = SCORE_RATING[scores.rating] || textOf(scores.rating);
    var cells = [
      ["技术面", scoreText(scores.technical_score)],
      ["基本面", scoreText(scores.fundamental_score)],
      ["K线形态", scoreText(scores.pattern_score)],
      ["量价关系", scoreText(scores.volume_price_score)],
      ["综合", scoreText(scores.overall_score)]
    ];
    var body = '<div class="scores">' + cells.map(function (cell) {
      return '<div class="score"><div class="lbl">' + esc(cell[0]) + '</div><div class="val num' +
        (cell[1] === null ? " na" : "") + '">' + (cell[1] === null ? NA : esc(cell[1])) + "</div></div>";
    }).join("") + "</div>";
    if (rating) body += caption("量化引擎评级：" + rating);
    return card("评分卡", "技术 · 基本面 · 形态 · 量价 · 综合", body);
  }

  function renderStandard(workspace, payload) {
    var stock = payload.stock || {};
    var rating = SCORE_RATING[(payload.scores || {}).rating] || "";
    var body = '<div class="grid2">' + scoreCard(payload) + klineCard() + "</div>";

    var interpretation = textOf(payload.interpretation);
    var advice = textOf(payload.advice);
    body += card("解读", "LLM 解读 · 数字以指标表为准",
      (interpretation ? mdBlock(interpretation) : caption(NA)) +
      (advice ? '<h4 class="sub-head">投资建议</h4>' + mdBlock(advice) : ""));

    paint(workspace, head({
      title: textOf(stock.name) || "标准分析",
      code: textOf(stock.code),
      badge: rating ? { label: rating, tone: ratingTone(rating) } : null
    }), [{ key: "standard", html: body }]);

    mountKline(workspace, stock.code);
  }

  /* ── 选股筛选 ─────────────────────────────────────────────── */

  function rowValues(row, columns) {
    if (row && typeof row === "object" && typeof row.length !== "number") {
      return columns.map(function (column) { return row[column]; });
    }
    return row || [];
  }

  function pickCode(values, columnIndex) {
    if (columnIndex >= 0) {
      var direct = textOf(values[columnIndex]);
      if (direct) return direct;
    }
    for (var i = 0; i < values.length; i++) {
      var cell = textOf(values[i]);
      if (/^\d{6}$/.test(cell)) return cell;
    }
    return "";
  }

  function renderScreen(workspace, payload, options) {
    var columns = payload.columns || [];
    var rows = payload.rows || [];
    var codeIndex = -1;
    for (var i = 0; i < columns.length; i++) {
      if (/代码|code/i.test(textOf(columns[i]))) {
        codeIndex = i;
        break;
      }
    }

    var body = '<div class="card card-pad"><h3>筛选结果<small>共 ' + rows.length + " 只</small></h3>" +
      (rows.length ? '<table class="data-table"><thead><tr>' + columns.map(function (column) {
        return "<th>" + esc(column) + "</th>";
      }).join("") + "</tr></thead><tbody>" + rows.map(function (row) {
        var values = rowValues(row, columns);
        return '<tr data-code="' + esc(pickCode(values, codeIndex)) + '">' + columns.map(function (_, index) {
          return '<td class="num">' + esc(values[index] == null ? "" : values[index]) + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody></table>" + caption("点击任意一行，把代码填入输入框继续分析。")
        : caption(NA)) + "</div>";

    paint(workspace, head({
      title: "筛选结果",
      code: ""
    }), [{ key: "screen", html: body }]);

    var tbody = workspace.querySelector("table.data-table tbody");
    if (!tbody) return;
    tbody.addEventListener("click", function (event) {
      var row = event.target.closest("tr[data-code]");
      if (!row) return;
      var code = row.getAttribute("data-code");
      if (code && options && typeof options.onPick === "function") options.onPick(code);
    });
  }

  /* ── 原文（generic / payload 缺失） ───────────────────────── */

  function renderText(workspace, run, result) {
    var payload = result.payload || {};
    var stock = payload.stock || {};
    var body;
    if (textOf(result.text)) {
      body = card("回复", "", mdBlock(result.text));
    } else if (run && run.status === "failed") {
      body = card("分析中止", "", caption("本次分析未完成，错误详情见对话流。"));
    } else {
      body = card("分析结果", "", caption("本次运行没有可展示的文本输出。"));
    }

    paint(workspace, head({
      title: textOf(stock.name) || "分析结果",
      code: textOf(stock.code)
    }), [{ key: "text", html: body }]);
  }

  /* ── 入口 ─────────────────────────────────────────────────── */

  function render(workspace, run, options) {
    if (!workspace) return;
    var opts = options || {};
    var result = (run && run.result) || {};
    var payload = result.payload || null;
    var kind = payload && payload.kind;

    if (kind === "deep") {
      renderDeep(workspace, payload);
      return;
    }
    if (kind === "standard") {
      renderStandard(workspace, payload);
      return;
    }
    if (kind === "screen") {
      renderScreen(workspace, payload, opts);
      return;
    }
    renderText(workspace, run, result);
  }

  SA.result = { render: render };
})();
