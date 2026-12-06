// free signals: https://194-242-56-10.sslip.io/m/gh
/* md.js —— 极简 Markdown 渲染
 *
 * 模型输出一律当纯文本：先整体转义 HTML，再识别少量语法。
 * 只支持：`#`~`####` 标题、`**粗体**`、行内代码、有序 / 无序列表、
 * 管道表格、`---` 分隔线、段落。不生成链接（`<a>`），也不透传任何原始 HTML。
 */
(function () {
  "use strict";

  var SA = (window.SA = window.SA || {});

  var ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

  function escapeHtml(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (ch) {
      return ESCAPES[ch];
    });
  }

  /* 行内语法：先把代码片段换成占位符，粗体不会污染代码内容 */
  function inline(text) {
    var codes = [];
    var out = text.replace(/`([^`]+)`/g, function (_, code) {
      codes.push(code);
      return "\u0001" + (codes.length - 1) + "\u0001";
    });
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return out.replace(/\u0001(\d+)\u0001/g, function (_, index) {
      return "<code>" + codes[Number(index)] + "</code>";
    });
  }

  function splitRow(line) {
    var trimmed = line.trim();
    if (trimmed.charAt(0) === "|") trimmed = trimmed.slice(1);
    if (trimmed.charAt(trimmed.length - 1) === "|") trimmed = trimmed.slice(0, -1);
    return trimmed.split("|").map(function (cell) { return cell.trim(); });
  }

  function isTableDivider(line) {
    if (!line || line.indexOf("|") < 0) return false;
    return /^\s*\|?[\s:|-]+\|?\s*$/.test(line) && line.indexOf("-") >= 0;
  }

  function render(markdown) {
    /* 一次性整体转义：此后本函数生成的标签是我们自己的，模型内容不再含裸标签。
       `#` `*` `|` `-` 和反引号都不在转义字符集里，下面的语法识别不受影响。
       行内代码片段也是在这之后取自已转义文本，回填时无需再转义一次。 */
    var source = escapeHtml(markdown)
      .replace(/\r\n?/g, "\n")
      .replace(/\u0001/g, "");
    var lines = source.split("\n");
    var blocks = [];
    var paragraph = [];
    var list = null;

    function flushParagraph() {
      if (!paragraph.length) return;
      blocks.push("<p>" + inline(paragraph.join("<br>")) + "</p>");
      paragraph = [];
    }

    function flushList() {
      if (!list) return;
      var tag = list.type;
      var items = list.items.map(function (item) {
        return "<li>" + inline(item) + "</li>";
      });
      blocks.push("<" + tag + ">" + items.join("") + "</" + tag + ">");
      list = null;
    }

    function flushAll() {
      flushParagraph();
      flushList();
    }

    var i = 0;
    while (i < lines.length) {
      var line = lines[i];
      var trimmed = line.trim();

      if (!trimmed) {
        flushAll();
        i += 1;
        continue;
      }

      var heading = trimmed.match(/^(#{1,4})\s+(.+?)\s*#*$/);
      if (heading) {
        flushAll();
        var level = heading[1].length;
        blocks.push("<h" + level + ">" + inline(heading[2]) + "</h" + level + ">");
        i += 1;
        continue;
      }

      if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
        flushAll();
        blocks.push("<hr>");
        i += 1;
        continue;
      }

      if (trimmed.indexOf("|") >= 0 && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
        flushAll();
        var header = splitRow(trimmed);
        i += 2;
        var rows = [];
        while (i < lines.length && lines[i].trim() && lines[i].indexOf("|") >= 0) {
          rows.push(splitRow(lines[i]));
          i += 1;
        }
        var head = header.map(function (cell) { return "<th>" + inline(cell) + "</th>"; }).join("");
        var body = rows.map(function (row) {
          var cells = row.map(function (cell) { return "<td>" + inline(cell) + "</td>"; }).join("");
          return "<tr>" + cells + "</tr>";
        }).join("");
        blocks.push(
          "<table><thead><tr>" + head + "</tr></thead>" +
          (body ? "<tbody>" + body + "</tbody>" : "") +
          "</table>"
        );
        continue;
      }

      var unordered = trimmed.match(/^[-*+]\s+(.+)$/);
      if (unordered) {
        flushParagraph();
        if (!list || list.type !== "ul") { flushList(); list = { type: "ul", items: [] }; }
        list.items.push(unordered[1]);
        i += 1;
        continue;
      }

      var ordered = trimmed.match(/^\d+[.)]\s+(.+)$/);
      if (ordered) {
        flushParagraph();
        if (!list || list.type !== "ol") { flushList(); list = { type: "ol", items: [] }; }
        list.items.push(ordered[1]);
        i += 1;
        continue;
      }

      flushList();
      paragraph.push(trimmed);
      i += 1;
    }

    flushAll();
    return blocks.join("\n");
  }

  SA.md = { render: render, escape: escapeHtml };
})();
