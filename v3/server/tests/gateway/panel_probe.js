/*
 * Draws one panel page without a browser: just enough of a document for
 * panel.js and the panel's own script, and a host that hands over one tool
 * result. Reads {scripts, locale, result, answers, clicks} from stdin and
 * prints the text on the page, and what the panel asked the host for.
 */
"use strict";
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));

class Element {
  constructor(tag) {
    Object.assign(this, { tag, children: [], parent: null, listeners: {}, dataset: {} });
    this.style = { setProperty() {} };
  }
  append(...nodes) {
    for (const node of nodes) {
      if (node === undefined || node === null || typeof node === "boolean") {
        throw new Error(`"${node}" would be on the page`);
      }
      if (node instanceof Element) node.parent = this;
      this.children.push(node);
    }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  remove() { this.parent.children = this.parent.children.filter((c) => c !== this); }
  setAttribute() {}
  addEventListener(type, listener) { this.listeners[type] = listener; }
  get text() {
    return this.children.map((c) => (c instanceof Element ? c.text : String(c)))
      .filter(Boolean).join(this.tag === "p" ? "" : "\n");
  }
  find(label) {
    if (this.tag === "button" && this.text === label) return this;
    for (const child of this.children) {
      const found = child instanceof Element && child.find(label);
      if (found) return found;
    }
    return null;
  }
}

const panel = new Element("div");
const asked = [];
const handlers = {};
class App {
  addEventListener(type, handler) { handlers[type] = handler; }
  connect() { return Promise.resolve(); }
  getHostContext() { return { locale: input.locale, theme: "dark" }; }
  getHostCapabilities() { return { openLinks: {}, updateModelContext: {} }; }
  callServerTool(call) {
    asked.push(call);
    return Promise.resolve(input.answers[call.name] || { structuredContent: {} });
  }
  updateModelContext(update) { asked.push(update); return Promise.resolve(); }
  openLink(link) { asked.push(link); }
}
global.window = { McpAppLib: { App, PostMessageTransport: class {} } };
Object.defineProperty(global, "navigator", { value: { language: "en" }, configurable: true });
global.document = {
  createElement: (tag) => new Element(tag),
  getElementById: () => panel,
  documentElement: new Element("html"),
};

(async () => {
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  for (const script of input.scripts) {
    (0, eval)(script);
    global.palaiaPanel = global.window.palaiaPanel;
  }
  await settle();
  handlers.toolresult(input.result);
  for (const label of input.clicks || []) {
    const button = panel.find(label);
    if (!button) throw new Error(`no button "${label}" in:\n${panel.text}`);
    button.listeners.click({ preventDefault() {} });
    await settle();
    await settle();
  }
  console.log(JSON.stringify({ text: panel.text, asked }));
})().catch((error) => { console.error(error); process.exit(1); });
