/*
 * What every palaia panel in a chat is built from (shell.py puts it on each
 * page): palaiaPanel(name, render) connects to the host, takes over its theme,
 * colours, typeface and language, and calls render(data, ui) with the result
 * of the tool the panel belongs to.
 */
window.palaiaPanel = function (name, render) {
  "use strict";
  var texts = window.PALAIA_TEXTS;
  var root = document.getElementById("panel");
  var app = new window.McpAppLib.App({ name: name, version: "2.0.0" }, {});
  var locale = pickLocale(navigator.language);
  var last = null;
  var notes = [];

  function pickLocale(tag) {
    var language = String(tag || "").toLowerCase().split(/[-_]/)[0];
    return texts[language] ? { tag: String(tag).replace("_", "-"), texts: texts[language] }
      : { tag: "en", texts: texts.en };
  }

  /* A text of the page's catalog. With params.count the plural form is chosen. */
  function t(key, params) {
    params = params || {};
    var text = locale.texts[key];
    if (text === undefined) {
      var form = new Intl.PluralRules(locale.tag).select(params.count);
      text = locale.texts[key + "_" + (form === "one" ? "one" : "other")];
    }
    return text.replace(/\{(\w+)\}/g, function (_, param) {
      var value = params[param];
      return typeof value === "number" ? number(value) : String(value);
    });
  }

  function number(value) {
    return new Intl.NumberFormat(locale.tag).format(value);
  }

  function size(bytes) {
    var units = ["byte", "kilobyte", "megabyte", "gigabyte"];
    var step = 0;
    while (bytes >= 1000 && step < units.length - 1) { bytes /= 1000; step += 1; }
    return new Intl.NumberFormat(locale.tag, {
      style: "unit", unit: units[step], maximumFractionDigits: 1,
    }).format(bytes);
  }

  /* "2 min ago", or "in 3 hr" for what is still to come. Takes milliseconds. */
  function relative(at) {
    var seconds = Math.round((at - Date.now()) / 1000);
    var steps = [["day", 86400], ["hour", 3600], ["minute", 60]];
    var format = new Intl.RelativeTimeFormat(locale.tag, { numeric: "auto", style: "short" });
    for (var i = 0; i < steps.length; i++) {
      if (Math.abs(seconds) >= steps[i][1]) {
        return format.format(Math.trunc(seconds / steps[i][1]), steps[i][0]);
      }
    }
    return format.format(0, "second");
  }

  /* An element; children are elements or plain text, never markup. */
  function el(tag, className, children) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    [].concat(children === undefined ? [] : children).forEach(function (child) {
      if (child !== null && child !== "") node.append(child);
    });
    return node;
  }

  function show() {
    root.replaceChildren.apply(root, [].slice.call(arguments).filter(Boolean));
  }

  function line(text, error) {
    var node = el("p", "line" + (error ? " line--error" : ""), text);
    if (error) node.setAttribute("role", "alert");
    return node;
  }

  function head(title, side) {
    return el("div", "head", [
      typeof title === "string" ? el("div", "head__title", title) : title,
      side ? el("div", "head__side", side) : null,
    ]);
  }

  function main(title, text) {
    var node = el("div", "row__main", el("div", "row__title", title));
    if (text) {
      var second = el("div", "row__text", text);
      second.title = text;
      node.append(second);
    }
    return node;
  }

  /* One item: a title, at most one line about it, and one thing on the right. */
  function row(title, text, side) {
    return el("div", "row", [
      main(title, text),
      typeof side === "string" && side ? el("div", "row__side", side) : side || null,
    ]);
  }

  function button(label, kind, action) {
    var node = el("button", "btn" + (kind ? " btn--" + kind : ""), label);
    node.type = "button";
    node.addEventListener("click", function () { action(node); });
    return node;
  }

  /* The first items, and one button that shows the rest. */
  function list(items, limit, build) {
    var box = el("div", "", items.slice(0, limit).map(build));
    if (items.length > limit) {
      var rest = button(t("show_all", { count: items.length }), "plain", function () {
        rest.remove();
        items.slice(limit).forEach(function (item, i) { box.append(build(item, limit + i)); });
      });
      box.append(rest);
    }
    return box;
  }

  function disclosure(title, side, children) {
    var summary = el("summary", "", [title, side ? el("div", "row__side", side) : null]);
    return el("details", "", [summary].concat(children));
  }

  /* A link out of the chat: the host opens it where it can. */
  function link(label, kind, href) {
    var node = el("a", "btn" + (kind ? " btn--" + kind : ""), label);
    node.href = href;
    node.target = "_blank";
    node.rel = "noopener";
    node.addEventListener("click", function (event) {
      if (!(app.getHostCapabilities() || {}).openLinks) return;
      event.preventDefault();
      app.openLink({ url: href });
    });
    return node;
  }

  function reasonOf(result) {
    var first = (result.content || [])[0];
    return (first && first.text) || "";
  }

  /* Call a palaia tool. Rejects with a sentence for the person. */
  function call(tool, args) {
    return app.callServerTool({ name: tool, arguments: args }).then(function (result) {
      if (result.isError) throw new Error(reasonOf(result));
      return result.structuredContent || {};
    }).catch(function (error) {
      var reason = (error && error.message) || "";
      throw new Error(reason ? t("action_failed", { reason: reason }) : t("failed"));
    });
  }

  function canTell() {
    return !!(app.getHostCapabilities() || {}).updateModelContext;
  }

  /*
   * Let the assistant know something from the next message on. A host keeps
   * only the latest update, so each one carries everything said so far.
   */
  function tell(text) {
    var next = notes.concat(text);
    return app.updateModelContext({ content: [{ type: "text", text: next.join("\n\n") }] })
      .then(function () { notes = next; });
  }

  var ui = {
    t: t, number: number, size: size, relative: relative, el: el, show: show, line: line,
    head: head, row: row, button: button, list: list, disclosure: disclosure, link: link,
    call: call, canTell: canTell, tell: tell,
  };

  function draw() {
    if (!last) return;
    if (last.isError || !last.structuredContent) {
      show(line(reasonOf(last) || t("failed"), true));
    } else {
      render(last.structuredContent, ui);
    }
  }

  function applyHost(context) {
    if (!context) return;
    var page = document.documentElement;
    if (context.theme) {
      page.dataset.theme = context.theme;
      page.style.colorScheme = context.theme;
    }
    var variables = (context.styles || {}).variables || {};
    Object.keys(variables).forEach(function (key) {
      if (variables[key]) page.style.setProperty(key, variables[key]);
    });
    if (context.locale) {
      var before = locale.tag;
      locale = pickLocale(context.locale);
      page.lang = locale.tag;
      if (before !== locale.tag) draw();
    }
  }

  app.addEventListener("toolresult", function (result) { last = result; draw(); });
  app.addEventListener("hostcontextchanged", applyHost);
  app.connect(new window.McpAppLib.PostMessageTransport(window.parent, window.parent))
    .then(function () { applyHost(app.getHostContext()); });
};
