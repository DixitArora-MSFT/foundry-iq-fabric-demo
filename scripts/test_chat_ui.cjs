const assert = require("node:assert/strict");
const { createHash, randomUUID } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const staticDir = path.join(__dirname, "..", "chat", "static");
const html = fs.readFileSync(path.join(staticDir, "index.html"), "utf8");
const script = fs.readFileSync(path.join(staticDir, "app.js"), "utf8");

class Element {
  constructor() {
    this.listeners = {};
    this.children = [];
    this.value = "";
    this.textContent = "";
    this.dataset = {};
  }
  addEventListener(name, handler) { this.listeners[name] = handler; }
  append(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  scrollTo() {}
  focus() {}
  click() { return this.listeners.click?.(); }
  submit() { return this.listeners.submit({ preventDefault() {} }); }
  requestSubmit() { return this.submit(); }
}

function boot(fetchResult) {
  const elements = {};
  const calls = [];
  const timers = new Set();
  const get = (selector) => elements[selector] ??= new Element();
  get("#chat-mode").value = html.match(/<option value="([^"]+)" selected>/)[1];
  const suggestions = [...html.matchAll(/<button[^>]*class="[^"]*prompt-suggestion[^"]*"[^>]*>/g)]
    .map(([markup]) => {
      const button = new Element();
      for (const [, name, value] of markup.matchAll(/data-(mode|prompt)="([^"]*)"/g)) {
        button.dataset[name] = value;
      }
      return button;
    });
  const context = vm.createContext({
    crypto: { randomUUID }, AbortController,
    document: {
      querySelector: get,
      querySelectorAll: () => suggestions,
      createElement: () => new Element(),
    },
    window: {
      setInterval: () => { const id = randomUUID(); timers.add(id); return id; },
      clearInterval: (id) => timers.delete(id),
      location: { assign() { throw new Error("Unexpected sign-in navigation"); } },
    },
    fetch: async (url, options) => {
      calls.push({ url, ...options, payload: JSON.parse(options.body) });
      if (fetchResult) return fetchResult(url, options);
      return {
        ok: true, status: 200,
        headers: { get: () => "application/json" },
        text: async () => JSON.stringify({
          text: "Verified answer", citations: [],
          session_id: calls.at(-1).payload.session_id,
          response_id: calls.at(-1).payload.mode === "hr" ? null : "response-1",
        }),
      };
    },
  });
  vm.runInContext(script, context);
  return { get, calls, suggestions, timers };
}

test("HR landing page retains the hosted-agent default without background requests", () => {
  const app = boot();
  assert.match(html, /HR Workforce Intelligence/);
  assert.match(html, /Dataset scope, not live KPI results/);
  assert.match(html, /Simulated labels, not validated predictions/);
  assert.match(html, /<option value="agent" selected>Enterprise briefing<\/option>/);
  assert.match(html, /<option value="hr">HR -- Fabric IQ<\/option>/);
  assert.equal(app.get("#chat-mode").value, "agent");
  assert.equal(app.get("#send").textContent, "Ask for a briefing");
  assert.equal(app.get("#new-chat").textContent, "New briefing");
  assert.equal(app.get("#messages").children.length, 1);
  assert.equal(app.calls.length, 0);
  assert.equal(app.timers.size, 0);
});

test("HTML references the current script and stylesheet cache versions", () => {
  for (const name of ["app.js", "styles.css"]) {
    const hash = createHash("sha256")
      .update(fs.readFileSync(path.join(staticDir, name))).digest("hex").slice(0, 12);
    assert.ok(html.includes(`/${name}?v=${hash}`));
  }
});

test("HR suggestions select the correct path and prepare a draft without submitting", () => {
  const app = boot();
  const suggestion = app.suggestions.find((button) => button.dataset.mode === "hr");
  suggestion.click();
  assert.equal(app.get("#chat-mode").value, "hr");
  assert.equal(app.get("#prompt").value, suggestion.dataset.prompt);
  assert.equal(app.get("#send").textContent, "Ask Live HR");
  assert.equal(app.get("#new-chat").textContent, "New question");
  assert.match(app.get("#mode-help").textContent, /Each question is independent/);
  assert.equal(app.calls.length, 0);
});

test("briefing suggestions and new conversation preserve the chosen mode", () => {
  const app = boot();
  app.suggestions.find((button) => button.dataset.mode === "hr").click();
  app.suggestions.find((button) => button.dataset.mode === "agent").click();
  assert.equal(app.get("#chat-mode").value, "agent");
  app.get("#new-chat").click();
  assert.equal(app.get("#prompt").value, "");
  assert.equal(app.get("#chat-mode").value, "agent");
  assert.equal(app.calls.length, 0);
});

test("hosted follow-up context is preserved and never leaks into Live HR", async () => {
  const app = boot();
  app.get("#prompt").value = "Explain HR definitions";
  await app.get("#chat-form").submit();
  app.get("#prompt").value = "Explain further";
  await app.get("#chat-form").submit();
  assert.equal(app.calls[1].payload.previous_response_id, "response-1");
  const oldSession = app.calls[1].payload.session_id;
  app.suggestions.find((button) => button.dataset.mode === "hr").click();
  await app.get("#chat-form").submit();
  assert.equal(app.calls[2].payload.mode, "hr");
  assert.equal(app.calls[2].payload.previous_response_id, null);
  assert.notEqual(app.calls[2].payload.session_id, oldSession);
  assert.equal(app.get("#send").disabled, false);
  assert.equal(app.timers.size, 0);
});

test("switching mode aborts a pending browser request and ignores its late response", async () => {
  let resolve;
  const app = boot(() => new Promise((done) => { resolve = done; }));
  app.get("#prompt").value = "A pending question";
  const pending = app.get("#chat-form").submit();
  app.get("#chat-mode").value = "hr";
  app.get("#chat-mode").listeners.change();
  assert.equal(app.calls[0].signal.aborted, true);
  resolve({
    ok: true, status: 200,
    headers: { get: () => "application/json" },
    text: async () => JSON.stringify({ text: "Stale answer" }),
  });
  await pending;
  assert.equal(app.get("#messages").children.length, 1);
  assert.equal(app.get("#send").textContent, "Ask Live HR");
  assert.equal(app.get("#send").disabled, false);
  assert.equal(app.timers.size, 0);
});
