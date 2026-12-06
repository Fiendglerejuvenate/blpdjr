// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
/* app.js —— 对话流、五阶段进度与结果工作区
 *
 * 状态机：
 *   启动 → GET /api/health 填侧栏；GET /api/runs 填历史；
 *          若存在 queued / running 的 run，直接订阅它（刷新恢复，绝不重跑）。
 *   发送 → POST /api/chat（202 返回 run）→ 订阅 SSE。
 *   SSE  → snapshot 全量重绘 / event 增量更新 / done 关连接并取 run 详情。
 *
 * SSE 生命周期（重点）：
 *   - 只有一个 EventSource，开新的之前先关旧的；
 *   - 收到 done 立刻 close()，否则浏览器在服务端断开后会无限重连；
 *   - onerror 只提示「连接中断，正在重试…」，绝不重新 POST；
 *   - done 之后不再显示错误，也不再重连。
 */
(function () {
  "use strict";

  var SA = (window.SA = window.SA || {});
  var md = SA.md || { render: function (text) { return "<p>" + esc(text) + "</p>"; } };

  var PLACEHOLDER = "分析平安银行、深度分析 600519、找几只低估值的银行股…";
  var BUSY_PLACEHOLDER = "分析进行中，完成后再继续提问…";
  var MAX_STREAM_ERRORS = 8;

  /* 深度分析的五个阶段；子行顺序即界面上从上到下的顺序 */
  var STAGES = [
    {
      key: "analysts",
      label: "分析师团队",
      running: "分析师团队分析中…",
      subs: [
        { key: "analyst_technical_report", label: "技术分析" },
        { key: "analyst_fundamental_report", label: "基本面分析" },
        { key: "analyst_news_report", label: "新闻分析" },
        { key: "analyst_sentiment_report", label: "资金面分析" }
      ]
    },
    {
      key: "debate",
      label: "多空辩论",
      running: "多空辩论分析中…",
      subs: [
        { key: "debate_bull", label: "看涨研究员" },
        { key: "debate_bear", label: "看跌研究员" }
      ]
    },
    { key: "trader", label: "交易员决策", running: "交易员制定计划…", subs: [] },
    {
      key: "risk",
      label: "风险评估",
      running: "风险团队评估中…",
      subs: [
        { key: "risk_aggressive", label: "激进观点" },
        { key: "risk_conservative", label: "保守观点" },
        { key: "risk_neutral", label: "中性观点" }
      ]
    },
    { key: "final", label: "最终决策", running: "投资组合经理决策中…", subs: [] }
  ];

  /* stage → { key: 父阶段, sub: 子行 } */
  var STAGE_MAP = {};
  STAGES.forEach(function (stage) {
    STAGE_MAP[stage.key] = { key: stage.key, sub: null };
    stage.subs.forEach(function (sub) {
      STAGE_MAP[sub.key] = { key: stage.key, sub: sub.key };
    });
  });

  var TOOL_LABELS = {
    multi_agent_analyze: "深度分析",
    analyze_stock: "标准分析",
    screen_stocks: "选股筛选",
    compare_stocks: "横向对比",
    get_stock_info: "股票信息",
    get_market_overview: "大盘概览",
    analyze_portfolio: "持仓分析",
    web_search: "联网搜索"
  };

  var INTENT_LABELS = {
    analyze: "个股分析",
    screen: "选股筛选",
    compare: "横向对比",
    info: "股票信息",
    market: "大盘概览",
    portfolio: "持仓分析",
    follow_up: "追问",
    unknown: "未识别"
  };

  var state = {
    runs: [],
    activeRunId: null,
    runsById: {},
    openRunId: null,
    busy: false,
    source: null,
    timer: null,
    turn: null,
    /* 每次 openRun 自增：过期响应（慢的那次请求晚到）直接丢弃，避免右侧被旧结果覆盖 */
    openSeq: 0,
    /* 历史回看：null 或 { runId, node }；非空时右侧归历史所有，实时 run 收尾不抢回 */
    viewing: null,
    /* 最近一次非纯对话的结果：追问收尾时用它把右侧恢复回来，不毁掉正在看的分析 */
    lastRun: null,
    /* 进入历史视图时，dom.conv 里原有的实时子节点整体挪进这个 fragment（保留节点引用，SSE 仍可写入） */
    liveFrag: null
  };

  var dom = {};

  /* 重放历史 run 的事件时置 true：任何缺失的时间戳都不得退化成 Date.now()，
   * 否则回看一条老记录会用「从打开页面起算」的假用时。 */
  var freezeClock = false;

  /* ── 工具函数 ─────────────────────────────────────────────── */

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function pad2(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function fmtDuration(seconds) {
    var total = Math.max(0, Math.round(Number(seconds) || 0));
    var hours = Math.floor(total / 3600);
    var minutes = Math.floor((total % 3600) / 60);
    var rest = total % 60;
    if (hours > 0) return hours + ":" + pad2(minutes) + ":" + pad2(rest);
    return minutes + ":" + pad2(rest);
  }

  function toolLabel(name) {
    if (!name) return "";
    return TOOL_LABELS[name] || String(name);
  }

  function intentLabel(name) {
    if (!name) return "未识别";
    return INTENT_LABELS[name] || String(name);
  }

  function ratingTone(label) {
    var text = String(label || "");
    if (/强烈买入|买入|增持/.test(text)) return "up";
    if (/强烈卖出|卖出|减持/.test(text)) return "down";
    return "flat";
  }

  function describeArgs(args) {
    if (!args || typeof args !== "object") return "";
    var code = args.code || args.stock_code || args.symbol;
    if (code) return String(code);
    if (args.query) return String(args.query).slice(0, 28);
    if (Array.isArray(args.codes) && args.codes.length) return args.codes.join(" / ").slice(0, 28);
    if (args.strategy) return "策略 · " + String(args.strategy);
    var parts = [];
    Object.keys(args).forEach(function (key) {
      var value = args[key];
      if (value == null || value === "") return;
      if (typeof value === "object") return;
      parts.push(key + "=" + value);
    });
    return parts.join(" ").slice(0, 28);
  }

  function requestJSON(path, options) {
    return fetch(path, options || {}).then(function (response) {
      return response.text().then(function (text) {
        var data = null;
        if (text) {
          try { data = JSON.parse(text); } catch (err) { data = null; }
        }
        if (!response.ok) {
          var message = (data && data.error) || ("请求失败（HTTP " + response.status + "）");
          var error = new Error(message);
          error.status = response.status;
          throw error;
        }
        return data;
      });
    });
  }

  function postJSON(path, body) {
    return requestJSON(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    });
  }

  /* ── 主题 ─────────────────────────────────────────────────── */

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme === "dark" ? "dark" : "light");
  }

  function preferredTheme() {
    var saved = null;
    try { saved = localStorage.getItem("sa.theme"); } catch (err) { saved = null; }
    if (saved === "dark" || saved === "light") return saved;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function toggleTheme() {
    var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(next);
    try { localStorage.setItem("sa.theme", next); } catch (err) { /* 隐私模式下写不进去，忽略 */ }
  }

  /* ── 侧栏折叠 ─────────────────────────────────────────────── */

  function currentSidebar() {
    return document.documentElement.getAttribute("data-sidebar") === "collapsed"
      ? "collapsed" : "expanded";
  }

  function applySidebar(mode) {
    var collapsed = mode === "collapsed";
    document.documentElement.setAttribute("data-sidebar", collapsed ? "collapsed" : "expanded");
    if (!dom.btnSide) return;
    dom.btnSide.setAttribute("aria-expanded", collapsed ? "false" : "true");
    dom.btnSide.title = collapsed ? "展开侧栏" : "收起侧栏";
    dom.btnSide.textContent = collapsed ? "⟩" : "⟨";
  }

  function toggleSidebar() {
    var next = currentSidebar() === "collapsed" ? "expanded" : "collapsed";
    applySidebar(next);
    try { localStorage.setItem("sa.sidebar", next); } catch (err) { /* 隐私模式下写不进去，忽略 */ }
  }

  /* ── 结果区折叠 ───────────────────────────────────────────── */

  function currentWorkspace() {
    return document.documentElement.getAttribute("data-ws") === "collapsed"
      ? "collapsed" : "expanded";
  }

  function applyWorkspace(mode) {
    var collapsed = mode === "collapsed";
    document.documentElement.setAttribute("data-ws", collapsed ? "collapsed" : "expanded");
    if (!dom.btnWs) return;
    dom.btnWs.setAttribute("aria-expanded", collapsed ? "false" : "true");
    dom.btnWs.title = collapsed ? "展开结果区" : "收起结果区";
    dom.btnWs.textContent = collapsed ? "⟨" : "⟩";
  }

  function toggleWorkspace() {
    var next = currentWorkspace() === "collapsed" ? "expanded" : "collapsed";
    applyWorkspace(next);
    try { localStorage.setItem("sa.ws", next); } catch (err) { /* 隐私模式下写不进去，忽略 */ }
  }

  /* ── 回合模型 ─────────────────────────────────────────────── */

  function createTurn(text) {
    return {
      text: text,
      runId: null,
      tool: null,
      startedAt: Date.now(),
      finishedAt: null,
      readonly: false,
      chips: [],
      stages: null,
      isDeep: false,
      failed: false,
      failStage: "",
      failMessage: "",
      failError: "",
      finished: false,
      connLost: 0,
      connMessage: "",
      reply: "",
      summary: null,
      followups: [],
      detail: null,
      el: null
    };
  }

  function ensureStages(turn) {
    if (turn.stages) return turn.stages;
    var stages = {};
    STAGES.forEach(function (def) {
      var subs = {};
      def.subs.forEach(function (sub) {
        subs[sub.key] = { key: sub.key, label: sub.label, status: "pending", startedAt: null, elapsed: null };
      });
      stages[def.key] = {
        key: def.key,
        label: def.label,
        running: def.running,
        status: "pending",
        startedAt: null,
        elapsed: null,
        note: "",
        subs: subs
      };
    });
    turn.stages = stages;
    return stages;
  }

  function elapsedOf(turn) {
    var end = turn.finishedAt || Date.now();
    return Math.max(0, (end - turn.startedAt) / 1000);
  }

  function stageLabelOf(target) {
    for (var i = 0; i < STAGES.length; i++) {
      if (STAGES[i].key === target.key) {
        if (!target.sub) return STAGES[i].label;
        for (var j = 0; j < STAGES[i].subs.length; j++) {
          if (STAGES[i].subs[j].key === target.sub) return STAGES[i].subs[j].label;
        }
        return STAGES[i].label;
      }
    }
    return "";
  }

  function markAllStages(turn, status) {
    var stages = ensureStages(turn);
    Object.keys(stages).forEach(function (key) {
      var item = stages[key];
      if (item.status === "fail") return;
      item.status = status;
      item.note = "";
      if (item.elapsed == null && item.startedAt != null && !freezeClock) {
        item.elapsed = Math.max(0, (Date.now() - item.startedAt) / 1000);
      }
      Object.keys(item.subs).forEach(function (subKey) {
        var sub = item.subs[subKey];
        if (sub.status !== "fail") {
          sub.status = status;
          if (sub.elapsed == null && item.elapsed != null) sub.elapsed = item.elapsed;
        }
      });
    });
  }

  function failCurrentStage(turn, message, at) {
    var stages = ensureStages(turn);
    turn.failed = true;
    if (message) turn.failMessage = message;

    // 已经有具体阶段事件标红（如 workflow 之前的 tool 事件）：沿用那个阶段，
    // 不能再把下一个待执行阶段也标成失败。
    for (var i = 0; i < STAGES.length; i++) {
      var item = stages[STAGES[i].key];
      if (item.status === "fail") {
        turn.failStage = item.label;
        return;
      }
      var subKeys = Object.keys(item.subs);
      for (var j = 0; j < subKeys.length; j++) {
        if (item.subs[subKeys[j]].status === "fail") {
          turn.failStage = item.subs[subKeys[j]].label;
          return;
        }
      }
    }

    for (var k = 0; k < STAGES.length; k++) {
      var target = stages[STAGES[k].key];
      if (target.status === "running" || target.status === "pending") {
        target.status = "fail";
        target.note = "";
        if (target.elapsed == null && target.startedAt != null) {
          target.elapsed = Math.max(0, (at - target.startedAt) / 1000);
        }
        turn.failStage = target.label;
        return;
      }
    }
  }

  /* ── 事件应用 ─────────────────────────────────────────────── */

  function applyEvent(turn, event) {
    if (!event || typeof event !== "object") return;
    var stage = String(event.stage || "");
    var status = String(event.status || "");
    var message = String(event.message || "");
    var at = typeof event.timestamp === "number"
      ? event.timestamp * 1000
      : (freezeClock ? turn.startedAt : Date.now());

    if (stage === "intent") {
      var data = event.data || {};
      if (data.tool) turn.tool = String(data.tool);
      if (turn.tool === "multi_agent_analyze") {
        turn.isDeep = true;
        ensureStages(turn);
      }
      turn.chips.push({ kind: "intent", text: "意图 · " + intentLabel(data.intent), status: "ok" });
      if (data.tool) turn.chips.push({ kind: "tool", tool: data.tool, text: toolLabel(data.tool), status: "ok" });
      var args = describeArgs(data.arguments);
      if (args) turn.chips.push({ kind: "args", text: args, status: "ok" });
      return;
    }

    if (stage.indexOf("tool:") === 0) {
      var name = stage.slice("tool:".length);
      var chip = null;
      turn.chips.forEach(function (item) {
        if (item.kind === "tool" && item.tool === name) chip = item;
      });
      if (!chip) {
        chip = { kind: "tool", tool: name, text: toolLabel(name), status: "running" };
        turn.chips.push(chip);
      }
      chip.status = status === "failed" ? "fail" : (status === "completed" ? "ok" : "running");
      if (status === "failed" && message) {
        // 不在这里把整轮判失败：run.result.success 才决定最终横幅
        turn.failMessage = message;
      }
      return;
    }

    if (stage === "reply") return;

    if (stage === "workflow") {
      if (status === "started") {
        turn.isDeep = true;
        ensureStages(turn);
        startTimer(turn);
      } else if (status === "completed") {
        ensureStages(turn);
        markAllStages(turn, "done");
      } else if (status === "failed") {
        turn.isDeep = true;
        failCurrentStage(turn, message, at);
      }
      return;
    }

    var target = STAGE_MAP[stage];
    if (!target) return;
    turn.isDeep = true;
    var stages = ensureStages(turn);
    var item = stages[target.key];
    if (!item) return;

    if (status === "failed") {
      if (target.sub && item.subs[target.sub]) item.subs[target.sub].status = "fail";
      else item.status = "fail";
      turn.failed = true;
      turn.failStage = stageLabelOf(target);
      if (message) turn.failMessage = message;
      return;
    }

    if (target.sub) {
      var sub = item.subs[target.sub];
      if (!sub) return;
      if (item.startedAt == null) item.startedAt = at;
      if (item.status === "pending") item.status = "running";
      if (status === "completed") {
        sub.status = "done";
        if (sub.elapsed == null && sub.startedAt != null) {
          sub.elapsed = Math.max(0, (at - sub.startedAt) / 1000);
        }
      } else {
        sub.status = "running";
        if (sub.startedAt == null) sub.startedAt = at;
      }
      return;
    }

    if (status === "completed") {
      item.status = "done";
      item.note = "";
      if (item.elapsed == null && item.startedAt != null) {
        item.elapsed = Math.max(0, (at - item.startedAt) / 1000);
      }
      Object.keys(item.subs).forEach(function (key) {
        var child = item.subs[key];
        if (child.status === "fail") return;
        child.status = "done";
        if (child.elapsed == null) child.elapsed = item.elapsed;
      });
    } else {
      if (item.status === "pending" || item.startedAt == null) item.startedAt = at;
      item.status = "running";
      if (message) item.note = message;
    }
  }

  function dedupeEvents(events) {
    if (!Array.isArray(events)) return [];
    var seen = {};
    var out = [];
    events.forEach(function (item) {
      if (!item || typeof item !== "object") return;
      var seq = typeof item.seq === "number" ? item.seq : null;
      if (seq !== null) {
        if (seen[seq]) return;
        seen[seq] = true;
      }
      out.push(item);
    });
    out.sort(function (a, b) {
      return (Number(a.seq) || 0) - (Number(b.seq) || 0);
    });
    return out;
  }

  function replaySnapshot(turn, run) {
    turn.chips = [];
    turn.stages = null;
    turn.isDeep = false;
    turn.failed = false;
    turn.failStage = "";
    turn.failMessage = "";
    turn.failError = run.error || "";
    if (run.created_at) turn.startedAt = Number(run.created_at) * 1000;
    dedupeEvents(run.events).forEach(function (item) {
      applyEvent(turn, item);
    });
    if (turn.isDeep) ensureStages(turn);
    turn.connLost = 0;
  }

  /* ── 渲染：对话流 ─────────────────────────────────────────── */

  function dotClass(status) {
    if (status === "ok") return "ok";
    if (status === "fail") return "fail";
    if (status === "running") return "running";
    return "";
  }

  function chipsHtml(turn) {
    return turn.chips.map(function (chip) {
      return '<span class="chip"><span class="dot ' + dotClass(chip.status) + '"></span>' +
        esc(chip.text) + "</span>";
    }).join('<span class="arrow">→</span>');
  }

  function stageIcon(status) {
    if (status === "done") return '<span class="ico ok">✓</span>';
    if (status === "fail") return '<span class="ico fail">✕</span>';
    if (status === "running") return '<span class="spinner"></span>';
    return '<span class="ico">○</span>';
  }

  function whenHtml(state, startedAt, elapsed, level) {
    if (level === "sub") return "";
    if (state === "done" || state === "fail") {
      return elapsed == null ? "" : '<span class="when num">' + esc(fmtDuration(elapsed)) + "</span>";
    }
    if (state === "running" && startedAt) {
      return '<span class="when num" data-elapsed="' + startedAt + '">' +
        esc(fmtDuration((Date.now() - startedAt) / 1000)) + "</span>";
    }
    return "";
  }

  function taskRow(item, label, status, note, level) {
    var cls = status === "done" ? "done" : status === "running" ? "running" : status === "fail" ? "fail" : "";
    var text;
    if (status === "running" && level === "main") {
      text = '<span class="shimmer">' + esc(note || item.running || (label + "中…")) + "</span>";
    } else {
      text = esc(label);
    }
    return '<div class="task ' + (level === "sub" ? "sub " : "") + cls + '">' +
      stageIcon(status) + '<span class="t">' + text + "</span>" +
      whenHtml(status, item.startedAt, item.elapsed, level) + "</div>";
  }

  function tasksHtml(turn) {
    if (!turn.isDeep || !turn.stages) return "";
    var headElapsed;
    if (turn.finished) {
      // 已收尾但拿不到 finishedAt（老数据缺 finished_at）时不显示用时，绝不从打开页面起算
      headElapsed = turn.failed ? "已中止" : (turn.finishedAt ? "用时 " + fmtDuration(elapsedOf(turn)) : "");
    } else {
      headElapsed = fmtDuration(elapsedOf(turn));
    }
    var headAttr = turn.finished ? "" : ' data-elapsed="' + turn.startedAt + '"';
    var rows = STAGES.map(function (def) {
      var item = turn.stages[def.key];
      var html = taskRow(item, item.label, item.status, item.note, "main");
      def.subs.forEach(function (sub) {
        var child = item.subs[sub.key];
        if (!child) return;
        html += taskRow(child, child.label, child.status, "", "sub");
      });
      return html;
    }).join("");
    return '<div class="tasks"><div class="tasks-head"><span>深度分析流程</span>' +
      '<span class="elapsed num"' + headAttr + ">" + esc(headElapsed) + "</span></div>" +
      rows + "</div>";
  }

  function summaryHtml(turn) {
    var summary = turn.summary;
    if (!summary) return "";
    var parts = ['<div class="card summary"><div class="who"><b>' + esc(summary.title) + "</b>"];
    if (summary.sub) parts.push("<small>" + esc(summary.sub) + "</small>");
    parts.push("</div>");
    if (summary.badge) {
      parts.push('<span class="badge ' + summary.badge.tone + '">' + esc(summary.badge.label) + "</span>");
    }
    if (summary.confidence != null) {
      var pct = summary.confidence > 1 ? summary.confidence : summary.confidence * 100;
      pct = Math.max(0, Math.min(100, Math.round(pct)));
      parts.push('<span class="lbl">置信度</span>');
      parts.push('<span class="meter" title="置信度 ' + pct + '%"><i style="width:' + pct + '%"></i></span>');
      parts.push('<span class="num" style="font-weight:600">' + pct + "%</span>");
    }
    parts.push('<button class="btn sm primary" type="button" data-action="open" style="margin-left:auto">在结果区打开</button>');
    parts.push("</div>");

    if (!turn.readonly && turn.followups.length) {
      parts.push('<div class="followups">' + turn.followups.map(function (text) {
        return '<button type="button" data-fill="' + esc(text) + '">' + esc(text) + "</button>";
      }).join("") + "</div>");
    }
    return parts.join("");
  }

  function bannerHtml(turn) {
    var html = "";
    if (!turn.finished && turn.connLost > 0) {
      html += '<div class="banner"><span>连接中断，正在重试…</span></div>';
    }
    if (turn.connMessage) {
      html += '<div class="banner"><span>' + esc(turn.connMessage) + "</span></div>";
    }
    if (turn.failed) {
      var title = turn.failStage ? "分析在「" + turn.failStage + "」阶段中止" : "分析中止";
      var detail = turn.failError || turn.failMessage || "未返回错误详情";
      html += '<div class="banner fail"><details open><summary><b>' + esc(title) +
        "</b></summary><pre>" + esc(detail) + "</pre></details></div>";
    }
    return html;
  }

  /* 历史回看横幅：只读提示 + 回到当前对话的出口；实时回合为空串 */
  function histHtml(turn) {
    if (!turn.readonly) return "";
    return '<div class="hist-banner"><span>正在回看历史分析（只读）</span>' +
      '<button type="button" class="btn sm" data-action="back-live">回到当前对话</button></div>';
  }

  function replyHtml(turn) {
    if (!turn.reply || turn.failed) return "";
    return '<div class="card card-pad reply md">' + md.render(turn.reply) + "</div>";
  }

  function mountTurn(turn) {
    clearEmpty();
    var node = document.createElement("div");
    node.className = "turn anim";
    node.dataset.runId = turn.runId || "";
    node.innerHTML = '<div class="hist-wrap"></div><div class="msg-user"></div><div class="trace"></div>' +
      '<div class="tasks-wrap"></div><div class="reply-wrap"></div>' +
      '<div class="summary-wrap"></div><div class="banner-wrap"></div>';
    node.querySelector(".msg-user").textContent = turn.text;
    turn.el = node;
    dom.conv.appendChild(node);
    updateTurn(turn);
  }

  function updateTurn(turn) {
    if (!turn.el) return;
    turn.el.querySelector(".hist-wrap").innerHTML = histHtml(turn);
    turn.el.querySelector(".trace").innerHTML = chipsHtml(turn);
    turn.el.querySelector(".tasks-wrap").innerHTML = tasksHtml(turn);
    turn.el.querySelector(".reply-wrap").innerHTML = replyHtml(turn);
    turn.el.querySelector(".summary-wrap").innerHTML = summaryHtml(turn);
    turn.el.querySelector(".banner-wrap").innerHTML = bannerHtml(turn);
    scrollToBottom();
  }

  function scrollToBottom() {
    dom.conv.scrollTop = dom.conv.scrollHeight;
  }

  function clearEmpty() {
    var empty = dom.conv.querySelector(".empty");
    if (empty) empty.remove();
  }

  function renderEmpty() {
    dom.conv.innerHTML = '<div class="empty"><h1>今天看哪只股票？</h1>' +
      "<p>用一句话提问，系统会自己判断意图、调用分析工具；深度分析由 4 位分析师、多空辩论、交易员与风控团队协作完成。</p>" +
      '<div class="examples">' +
      '<button type="button" data-fill="分析平安银行"><b>分析平安银行</b><span>标准分析 · 约 20 秒</span></button>' +
      '<button type="button" data-fill="深度分析 600519"><b>深度分析 600519</b><span>多智能体 · 5–10 分钟</span></button>' +
      '<button type="button" data-fill="找几只低估值的银行股"><b>找几只低估值的银行股</b><span>选股筛选 · 无需模型</span></button>' +
      '<button type="button" data-fill="对比茅台和五粮液"><b>对比茅台和五粮液</b><span>横向对比</span></button>' +
      "</div></div>";
  }

  /* ── 渲染：侧栏与工作区 ───────────────────────────────────── */

  function renderHistory() {
    if (!state.runs.length) {
      dom.history.innerHTML = '<div class="side-empty">还没有分析记录</div>';
      return;
    }
    dom.history.innerHTML = state.runs.map(function (item) {
      var status = item.status === "running" || item.status === "queued"
        ? "running" : (item.status === "failed" ? "fail" : "ok");
      var current = item.id === state.openRunId || item.id === state.activeRunId;
      var duration = item.finished_at && item.created_at
        ? fmtDuration(item.finished_at - item.created_at) : "";
      return '<button type="button" class="side-item" data-run="' + esc(item.id) + '"' +
        (current ? ' aria-current="true"' : "") + ">" +
        '<span class="dot ' + status + '"></span>' +
        '<span class="t">' + esc(item.title || item.id) + "</span>" +
        (duration ? '<span class="num" style="font-size:11px">' + esc(duration) + "</span>" : "") +
        "</button>";
    }).join("");
  }

  function refreshHistory() {
    return requestJSON("/api/runs").then(function (data) {
      state.runs = (data && data.runs) || [];
      renderHistory();
      return state.runs;
    }).catch(function () {
      return state.runs;
    });
  }

  function workspacePlaceholder(text) {
    dom.ws.classList.add("empty-ws");
    dom.ws.innerHTML = '<div class="ws-placeholder"><div class="box">▤</div><span>' +
      esc(text) + "</span></div>";
  }

  function renderWorkspace(run) {
    /* 纯对话不进右侧；记住最近一份"可看的分析结果"，供追问收尾时恢复 */
    if (run && !isChatOnly(run.result)) state.lastRun = run;
    // 结构化结果（评级 / K 线 / 辩论 / 指标）交给 result.js；它不在时退回纯文本，
    // 保证静态资源缺一个也不会把整个工作区搞白。
    if (SA.result && typeof SA.result.render === "function") {
      SA.result.render(dom.ws, run, { onPick: fillInput });
      return;
    }

    var result = (run && run.result) || {};
    var payload = result.payload || {};
    var stock = payload.stock || {};
    var title = stock.name || (payload.kind === "deep" ? "深度分析" : (toolLabel(result.tool) || "分析结果"));

    var head = '<div class="ws-head"><h2>' + esc(title) + "</h2>";
    if (stock.code) head += '<span class="code num">' + esc(stock.code) + "</span>";
    var rating = payload.rating;
    if (rating && rating.label) {
      head += '<span class="badge ' + ratingTone(rating.label) + '">' + esc(rating.label) + "</span>";
    }
    head += "</div>";

    var body;
    if (result.text) {
      body = '<div class="card card-pad md">' + md.render(result.text) + "</div>";
    } else if (run && run.status === "failed") {
      body = '<div class="card card-pad"><div class="caption">本次分析未完成，错误详情见对话流。</div></div>';
    } else {
      body = '<div class="card card-pad"><div class="caption">本次运行没有可展示的文本输出。</div></div>';
    }

    dom.ws.classList.remove("empty-ws");
    dom.ws.innerHTML = head + '<div class="ws-body">' + body + "</div>";
  }

  /* ── 历史回看视图 ─────────────────────────────────────────── */

  /* 把 dom.conv 现有的实时子节点整体挪进 state.liveFrag：只做一次，节点引用保持不变，
   * 被挪走的实时 turn 仍可被 SSE 继续写入。 */
  function detachLive() {
    if (state.liveFrag) return;
    var frag = document.createDocumentFragment();
    while (dom.conv.firstChild) frag.appendChild(dom.conv.firstChild);
    state.liveFrag = frag;
  }

  function enterHistoryView(runId, node) {
    detachLive();
    // 已经在回看另一条历史时，先把上一条的节点撤掉，只留这次点的那条
    while (dom.conv.firstChild) dom.conv.removeChild(dom.conv.firstChild);
    dom.conv.appendChild(node);
    state.viewing = { runId: runId, node: node };
  }

  function exitHistoryView() {
    if (!state.liveFrag) {
      state.viewing = null;
      return;
    }
    dom.conv.innerHTML = "";
    dom.conv.appendChild(state.liveFrag);
    state.liveFrag = null;
    state.viewing = null;
    state.openRunId = state.activeRunId || (state.turn && state.turn.runId) || null;
    renderHistory();
    if (state.turn && state.turn.detail) {
      renderWorkspace(state.turn.detail);
    } else {
      workspacePlaceholder("分析结果、K 线、辩论与指标会显示在这里");
    }
  }

  /* 历史 turn 的收尾：仍停在 running 的阶段/子项补成 done，elapsed 一律保持 null
   * （不能用 markAllStages，它会拿 Date.now() 编造用时）。 */
  function settleHistoryStages(turn) {
    if (!turn.stages) return;
    Object.keys(turn.stages).forEach(function (key) {
      var item = turn.stages[key];
      if (item.status === "running") {
        item.status = "done";
        item.note = "";
      }
      Object.keys(item.subs).forEach(function (subKey) {
        var sub = item.subs[subKey];
        if (sub.status === "running") sub.status = "done";
      });
    });
  }

  function showHistoryTurn(run) {
    var text = (run.request && run.request.text) || run.title || run.id;
    var turn = createTurn(text);
    turn.readonly = true;
    turn.runId = run.id;
    if (run.created_at) turn.startedAt = Number(run.created_at) * 1000;
    freezeClock = true;
    try {
      replaySnapshot(turn, run);
    } finally {
      freezeClock = false;
    }
    turn.finished = true;
    turn.finishedAt = run.finished_at ? Number(run.finished_at) * 1000 : null;
    settleHistoryStages(turn);
    // replaySnapshot 遇到 workflow started 事件会起全局计时器：历史回看不需要它，
    // 但也不能把实时那一轮的计时停掉。
    if (state.busy && state.turn && !state.turn.finished) startTimer(state.turn);
    else stopTimer();
    // mountTurn 会 clearEmpty() 并 append，所以必须先 detach 再 mount
    detachLive();
    mountTurn(turn);
    hydrateTurn(turn, run);
    enterHistoryView(run.id, turn.el);
  }

  function openRun(runId) {
    var seq = ++state.openSeq;
    // 用户显式要在结果区看：先展开再渲染，避免点了没反应
    if (currentWorkspace() === "collapsed") {
      applyWorkspace("expanded");
      try { localStorage.setItem("sa.ws", "expanded"); } catch (err) { /* 忽略 */ }
    }
    state.openRunId = runId;
    renderHistory();
    requestJSON("/api/runs/" + encodeURIComponent(runId)).then(function (run) {
      if (seq !== state.openSeq) return;
      if (!run) {
        workspacePlaceholder("没有找到这次运行的结果。");
        return;
      }
      if (run.status === "queued" || run.status === "running") {
        // 进行中的 run 不进历史视图；点的是当前对话那一轮时先回到当前对话
        if (state.turn && state.turn.runId === runId) exitHistoryView();
        workspacePlaceholder("该分析仍在进行中，完成后可在这里查看结果。");
        return;
      }
      if (state.turn && state.turn.runId === runId) {
        // 点的是当前对话那一轮：回到当前对话，不新建 turn
        exitHistoryView();
        renderWorkspace(state.turn.detail || run);
        return;
      }
      showHistoryTurn(run);
      if (isChatOnly(run.result)) {
        // 纯对话的回答在中间对话流里；右侧保留正在看的那份分析结果
        if (state.lastRun) renderWorkspace(state.lastRun);
        else workspacePlaceholder("本次回答已在对话流中");
      } else {
        renderWorkspace(run);
      }
    }).catch(function (err) {
      if (seq !== state.openSeq) return;
      workspacePlaceholder("读取结果失败：" + err.message);
    });
  }

  /* ── 输入状态 ─────────────────────────────────────────────── */

  function setBusy(busy) {
    state.busy = !!busy;
    dom.input.disabled = state.busy;
    dom.btnSend.disabled = state.busy;
    dom.btnReset.disabled = state.busy;
    dom.input.placeholder = state.busy ? BUSY_PLACEHOLDER : PLACEHOLDER;
    if (!state.busy) dom.input.focus();
  }

  function autoGrow() {
    dom.input.style.height = "auto";
    dom.input.style.height = Math.min(132, dom.input.scrollHeight) + "px";
  }

  function fillInput(text) {
    dom.input.value = text;
    autoGrow();
    dom.input.focus();
  }

  /* ── 计时 ─────────────────────────────────────────────────── */

  function startTimer(turn) {
    stopTimer();
    state.timer = setInterval(function () {
      var nodes = document.querySelectorAll("[data-elapsed]");
      for (var i = 0; i < nodes.length; i++) {
        var since = Number(nodes[i].getAttribute("data-elapsed"));
        if (since) nodes[i].textContent = fmtDuration((Date.now() - since) / 1000);
      }
    }, 1000);
    return turn;
  }

  function stopTimer() {
    if (state.timer) {
      clearInterval(state.timer);
      state.timer = null;
    }
  }

  /* ── SSE ──────────────────────────────────────────────────── */

  function closeStream() {
    if (state.source) {
      try { state.source.close(); } catch (err) { /* 已关闭 */ }
      state.source = null;
    }
  }

  function parseFrame(event) {
    try { return JSON.parse(event.data); } catch (err) { return null; }
  }

  function subscribe(runId, turn) {
    closeStream();
    var source = new EventSource("/api/runs/" + encodeURIComponent(runId) + "/events");
    state.source = source;
    turn.connLost = 0;

    source.addEventListener("snapshot", function (event) {
      if (state.source !== source) return;
      var run = parseFrame(event);
      if (!run) return;
      replaySnapshot(turn, run);
      updateTurn(turn);
      if (run.status !== "running" && run.status !== "queued") {
        // 订阅到一个已结束的 run：等价于 done（服务端随后也会发 done）
        finishTurn(turn, run.status || "completed");
      }
    });

    source.addEventListener("event", function (event) {
      if (state.source !== source) return;
      var item = parseFrame(event);
      if (!item) return;
      turn.connLost = 0;
      applyEvent(turn, item);
      updateTurn(turn);
    });

    source.addEventListener("done", function (event) {
      if (state.source !== source) return;
      var payload = parseFrame(event) || {};
      finishTurn(turn, payload.status || "completed");
    });

    source.onerror = function () {
      if (turn.finished || state.source !== source) return;
      turn.connLost += 1;
      updateTurn(turn);
      if (turn.connLost >= MAX_STREAM_ERRORS) {
        // 本地服务大概率已退出：停止重连，但保留已渲染的进度
        closeStream();
        turn.finished = true;
        turn.finishedAt = turn.finishedAt || Date.now();
        stopTimer();
        turn.connMessage = "与本地服务的连接已中断，请确认 serve.py 仍在运行后刷新页面。";
        setBusy(false);
        updateTurn(turn);
      }
    };
  }

  /* ── 完成 ─────────────────────────────────────────────────── */

  function loadRunDetail(runId) {
    return requestJSON("/api/runs/" + encodeURIComponent(runId));
  }

  /* 纯对话/追问：结果里没有可展示的结构化内容（deep/standard/screen）。
   * 按结果形态判而不是判有没有工具——追问有时会查股票信息/联网搜索，
   * 那类 payload 是 generic，右侧也只是把回答原样再印一遍。 */
  function isChatOnly(result) {
    if (!result || !result.text) return false;
    var payload = result.payload || null;
    var kind = payload && payload.kind;
    return !(kind === "deep" || kind === "standard" || kind === "screen");
  }

  function buildSummary(turn, run) {
    var result = run.result || {};
    var payload = result.payload || {};
    var stock = payload.stock || {};
    var elapsed = turn.finishedAt ? "用时 " + fmtDuration((turn.finishedAt - turn.startedAt) / 1000) : "";

    if (payload.kind === "deep") {
      var rating = payload.rating || {};
      var sub = [stock.name, stock.code, elapsed].filter(Boolean).join(" · ");
      return {
        title: turn.failed ? "深度分析未完成" : "深度分析完成",
        sub: sub || "多智能体协作",
        badge: rating.label ? { label: rating.label, tone: ratingTone(rating.label) } : null,
        confidence: typeof rating.confidence === "number" ? rating.confidence : null
      };
    }

    var label = toolLabel(result.tool) || "对话";
    var parts = [elapsed];
    if (result.tool) parts.push("工具 · " + toolLabel(result.tool));
    return {
      title: label + (turn.failed ? "未完成" : "完成"),
      sub: parts.filter(Boolean).join(" · "),
      badge: null,
      confidence: null
    };
  }

  function buildFollowups(run) {
    var payload = (run.result || {}).payload || {};
    var stock = payload.stock || {};
    if (payload.kind === "deep" && stock.code) {
      return ["适合长期持有吗？", "止损位设在哪里？"];
    }
    if (payload.kind === "screen") {
      return ["详细分析第 1 只", "换成低估值的银行股"];
    }
    return [];
  }

  /* 只把 run 详情落到 turn 上：不刷右侧工作区、不碰 SSE、不改 busy。
   * 实时收尾（finishTurn）与历史回看共用这一个落详情入口。 */
  function hydrateTurn(turn, run) {
    turn.detail = run;
    state.runsById[run.id] = run;
    turn.status = run.status;
    if (run.status === "failed" && run.error) {
      turn.failed = true;
      turn.failError = String(run.error);
    }
    var result = run.result || {};
    if (result.success === false) {
      turn.failed = true;
      if (!turn.failError) turn.failError = String(result.error || "");
      if (!turn.failMessage) turn.failMessage = String(result.text || "");
    }
    turn.summary = buildSummary(turn, run);
    turn.followups = buildFollowups(run);
    /* 纯对话的回答直接进对话流（右侧工作区不再重复渲染） */
    turn.reply = isChatOnly(result) ? String(result.text || "") : "";
    updateTurn(turn);
  }

  function finishTurn(turn, status) {
    if (turn.finished) return;
    turn.finished = true;
    turn.finishedAt = Date.now();
    closeStream();
    stopTimer();
    if (status === "failed") turn.failed = true;
    setBusy(false);
    state.activeRunId = null;
    // 成功收尾时把未收到完成事件的阶段补成完成；失败时保留失败阶段，
    // 后续待执行阶段仍显示 ○（与设计稿「中止在当前阶段」一致）。
    if (turn.stages && !turn.failed) markAllStages(turn, "done");
    updateTurn(turn);

    if (!turn.runId) {
      refreshHistory();
      return;
    }

    loadRunDetail(turn.runId).then(function (run) {
      if (!run) return;
      hydrateTurn(turn, run);
      // 用户正在回看另一条历史时，右侧归历史所有：实时 run 跑完不能把结果抢回去。
      // 纯对话则把右侧恢复成上一份分析结果，别让一句追问把它毁掉。
      if (!state.viewing) {
        if (turn.reply) {
          if (state.lastRun) renderWorkspace(state.lastRun);
          else workspacePlaceholder("本次回答已在对话流中");
        } else {
          renderWorkspace(run);
        }
      }
      refreshHistory();
    }).catch(function () {
      updateTurn(turn);
    });
  }

  /* ── 发送 / 新对话 ───────────────────────────────────────── */

  function showSubmitError(text, message, status) {
    var turn = createTurn(text);
    turn.finished = true;
    turn.finishedAt = Date.now();
    turn.connMessage = status === 409
      ? "已有分析在进行，请等待当前任务结束后再提交。"
      : "提交失败：" + message;
    mountTurn(turn);
  }

  function send(text) {
    var message = String(text == null ? dom.input.value : text).trim();
    if (!message || state.busy) return;

    // 发新消息＝回到当前对话：历史视图必须先退掉，不能把消息发进历史上下文
    exitHistoryView();
    dom.input.value = "";
    autoGrow();
    setBusy(true);
    workspacePlaceholder("分析进行中，结果会显示在这里");

    postJSON("/api/chat", { text: message }).then(function (run) {
      if (!run || !run.id) throw new Error("服务未返回 run");
      state.runsById[run.id] = run;
      state.activeRunId = run.id;
      var turn = createTurn(message);
      turn.runId = run.id;
      if (run.created_at) turn.startedAt = Number(run.created_at) * 1000;
      state.turn = turn;
      state.openRunId = run.id;
      mountTurn(turn);
      startTimer(turn);
      refreshHistory();
      subscribe(run.id, turn);
    }).catch(function (err) {
      setBusy(false);
      state.activeRunId = null;
      dom.input.value = message;
      autoGrow();
      showSubmitError(message, err.message, err.status);
      workspacePlaceholder("分析结果、K 线、辩论与指标会显示在这里");
    });
  }

  function resetConversation() {
    if (state.busy) return;
    requestJSON("/api/session/reset", { method: "POST" }).then(function () {
      closeStream();
      stopTimer();
      state.activeRunId = null;
      state.turn = null;
      state.openRunId = null;
      state.runsById = {};
      state.viewing = null;
      state.liveFrag = null;
      state.lastRun = null;
      dom.conv.innerHTML = "";
      renderEmpty();
      workspacePlaceholder("分析结果、K 线、辩论与指标会显示在这里");
      refreshHistory();
      dom.input.focus();
    }).catch(function (err) {
      workspacePlaceholder("重置失败：" + err.message);
    });
  }

  /* ── 启动 ─────────────────────────────────────────────────── */

  function loadHealth() {
    requestJSON("/api/health").then(function (data) {
      var llm = data.llm || {};
      dom.stQuick.textContent = llm.quick ? "正常" : "不可用";
      dom.stDeep.textContent = llm.deep ? "正常" : "不可用";
      var trading = (data.data || {}).latest_trading_date;
      dom.stData.textContent = trading || "数据不足";
    }).catch(function () {
      dom.stQuick.textContent = "不可用";
      dom.stDeep.textContent = "不可用";
      dom.stData.textContent = "数据不足";
    });
  }

  function resumeActive(runs) {
    var active = (runs || []).filter(function (item) {
      return item.status === "queued" || item.status === "running";
    })[0];
    if (!active) return;

    loadRunDetail(active.id).then(function (run) {
      if (!run) return;
      var text = (run.request && run.request.text) || active.title || active.id;
      var turn = createTurn(text);
      turn.runId = run.id;
      if (run.created_at) turn.startedAt = Number(run.created_at) * 1000;
      state.activeRunId = run.id;
      state.openRunId = run.id;
      state.runsById[run.id] = run;
      state.turn = turn;
      mountTurn(turn);
      if (run.status === "queued" || run.status === "running") {
        setBusy(true);
        startTimer(turn);
        workspacePlaceholder("分析进行中，结果会显示在这里");
        subscribe(run.id, turn);
      } else {
        replaySnapshot(turn, run);
        finishTurn(turn, run.status || "completed");
      }
    }).catch(function () { /* 历史读取失败不影响新对话 */ });
  }

  function bindEvents() {
    dom.composer.addEventListener("submit", function (event) {
      event.preventDefault();
      send();
    });

    dom.input.addEventListener("keydown", function (event) {
      if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
      event.preventDefault();
      send();
    });
    dom.input.addEventListener("input", autoGrow);

    dom.conv.addEventListener("click", function (event) {
      var fill = event.target.closest("[data-fill]");
      if (fill) {
        fillInput(fill.getAttribute("data-fill") || "");
        return;
      }
      if (event.target.closest('[data-action="back-live"]')) {
        exitHistoryView();
        return;
      }
      var open = event.target.closest('[data-action="open"]');
      if (!open) return;
      var node = open.closest(".turn");
      var runId = node && node.getAttribute("data-run-id");
      if (runId) openRun(runId);
    });

    dom.history.addEventListener("click", function (event) {
      var item = event.target.closest("[data-run]");
      if (item) openRun(item.getAttribute("data-run"));
    });

    dom.btnTheme.addEventListener("click", toggleTheme);
    dom.btnSide.addEventListener("click", toggleSidebar);
    dom.btnWs.addEventListener("click", toggleWorkspace);
    dom.btnReset.addEventListener("click", resetConversation);
  }

  function boot() {
    dom.conv = document.getElementById("conv");
    dom.ws = document.getElementById("ws");
    dom.history = document.getElementById("history");
    dom.input = document.getElementById("input");
    dom.btnSend = document.getElementById("btnSend");
    dom.btnTheme = document.getElementById("btnTheme");
    dom.btnSide = document.getElementById("btnSide");
    dom.btnWs = document.getElementById("btnWs");
    dom.btnReset = document.getElementById("btnReset");
    dom.composer = document.getElementById("composer");
    dom.stQuick = document.getElementById("stQuick");
    dom.stDeep = document.getElementById("stDeep");
    dom.stData = document.getElementById("stData");

    applyTheme(preferredTheme());
    applySidebar(currentSidebar());
    applyWorkspace(currentWorkspace());
    bindEvents();
    renderEmpty();
    workspacePlaceholder("分析结果、K 线、辩论与指标会显示在这里");
    loadHealth();
    refreshHistory().then(resumeActive);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
