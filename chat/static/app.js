const form = document.querySelector("#chat-form");
const prompt = document.querySelector("#prompt");
const send = document.querySelector("#send");
const status = document.querySelector("#status");
const messages = document.querySelector("#messages");
const newChat = document.querySelector("#new-chat");
const chatMode = document.querySelector("#chat-mode");
const experienceTitle = document.querySelector("#experience-title");
const experienceEyebrow = document.querySelector("#experience-eyebrow");
const modeHelp = document.querySelector("#mode-help");

const modeCopy = {
  hr: {
    title: "Ask about your workforce",
    eyebrow: "Live HR analytics",
    welcome: "Explore the fictional workforce through 10 curated HR tables. Ask about headcount, departments, performance, skills, learning, or simulated risk flags. Live HR returns Fabric evidence; each question is independent.",
    help: "Live HR queries Fabric using your signed-in access. Each question is independent; no query runs until you submit.",
    placeholder: "For example: How many active employees are in each department?",
    ready: "Ready for an HR question",
    send: "Ask Live HR",
    reset: "New question",
  },
  agent: {
    title: "Explore HR context and definitions",
    eyebrow: "HR knowledge briefing",
    welcome: "Ask about the HR dataset catalogue, metric definitions, demo architecture, or product documentation. This hosted-agent briefing can use enterprise documents, Microsoft Learn, and web sources. For verified workforce table results, choose HR -- Fabric IQ.",
    help: "Hosted-agent briefings support follow-up questions and cited background sources. Public documentation is not evidence of live HR metrics; use HR -- Fabric IQ for workforce queries.",
    placeholder: "For example: Explain the HR dataset definitions and retrieval architecture.",
    ready: "Ready for a cited briefing",
    send: "Ask for a briefing",
    reset: "New briefing",
  },
};

let sessionId = crypto.randomUUID();
let previousResponseId = null;
let statusTimer = null;
let activeRequest = null;

function scrollChatToBottom() {
  messages.scrollTo({
    top: messages.scrollHeight,
    behavior: "smooth",
  });
}

function addMessage(role, text, citations = []) {
  const article = document.createElement("article");
  article.className = `message ${role}`;

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "YOU" : chatMode.value === "hr" ? "HR" : "IQ";
  article.append(avatar);

  const body = document.createElement("div");
  body.className = "message-body";

  const roleLabel = document.createElement("div");
  roleLabel.className = "role";
  roleLabel.textContent = role === "user"
    ? chatMode.value === "hr" ? "HR question" : "Briefing question"
    : chatMode.value === "hr" ? "Workforce analytics" : "Foundry IQ briefing";
  body.append(roleLabel);

  const content = document.createElement("p");
  content.textContent = text;
  body.append(content);

  if (citations.length) {
    const heading = document.createElement("div");
    heading.className = "citation-heading";
    heading.textContent = "Sources";
    body.append(heading);

    const list = document.createElement("ol");
    list.className = "citations";
    citations.forEach((citation) => {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = citation.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = citation.title;
      item.append(link);
      list.append(item);
    });
    body.append(list);
  }

  article.append(body);
  messages.append(article);
  scrollChatToBottom();
}

prompt.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!send.disabled) form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = prompt.value.trim();
  if (!message || send.disabled) return;

  const requestController = new AbortController();
  const mode = chatMode.value;
  activeRequest = requestController;

  addMessage("user", message);
  prompt.value = "";
  prompt.disabled = true;
  send.disabled = true;
  let elapsed = 0;
  status.textContent = mode === "hr" ? "Connecting to HR data… 0s" : "Connecting to briefing sources… 0s";
  statusTimer = window.setInterval(() => {
    elapsed += 1;
    const phase =
      mode === "hr"
        ? elapsed < 8
          ? "Connecting to HR data"
          : elapsed < 20
            ? "Querying selected HR tables"
            : "Waiting for Fabric evidence"
        : elapsed < 8
          ? "Connecting to briefing sources"
          : elapsed < 20
            ? "Retrieving background evidence"
            : "Preparing a cited briefing";
    status.textContent = `${phase}… ${elapsed}s`;
  }, 1000);

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      signal: requestController.signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        session_id: sessionId,
        previous_response_id: previousResponseId,
        mode,
      }),
    });
    if (activeRequest !== requestController) return;
    if (mode !== "hr" && (response.status === 401 || response.status === 403)) {
      window.location.assign("/.auth/login/aad?post_login_redirect_uri=/");
      return;
    }
    const contentType = response.headers.get("Content-Type") || "";
    if (contentType.includes("text/html")) {
      window.location.assign("/.auth/login/aad?post_login_redirect_uri=/");
      return;
    }

    const responseBody = await response.text();
    if (activeRequest !== requestController) return;
    if (!responseBody) {
      throw new Error(`The server returned an empty response (${response.status})`);
    }
    const result = JSON.parse(responseBody);
    if (mode === "hr" && response.status === 401 && result.reauthenticate) {
      addMessage("assistant", `${result.error} Use Sign out, sign in again, then choose HR -- Fabric IQ.`);
      status.textContent = "New sign-in required for HR -- Fabric IQ";
      return;
    }
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);

    sessionId = result.session_id;
    previousResponseId = result.response_id;
    addMessage("assistant", result.text, result.citations);
    status.textContent = mode === "hr"
      ? "Answer returned with Fabric evidence"
      : "Briefing returned with retrieved evidence";
  } catch (error) {
    if (activeRequest !== requestController || requestController.signal.aborted) return;
    addMessage("assistant", `Error: ${error.message}`);
    status.textContent = "Request failed";
  } finally {
    if (activeRequest === requestController) {
      activeRequest = null;
      window.clearInterval(statusTimer);
      statusTimer = null;
      prompt.disabled = false;
      send.disabled = false;
      prompt.focus({ preventScroll: true });
    }
  }
});

function resetConversation({ focus = true } = {}) {
  activeRequest?.abort();
  activeRequest = null;
  window.clearInterval(statusTimer);
  statusTimer = null;
  sessionId = crypto.randomUUID();
  previousResponseId = null;
  prompt.value = "";
  prompt.disabled = false;
  send.disabled = false;
  messages.replaceChildren();
  const copy = modeCopy[chatMode.value];
  experienceTitle.textContent = copy.title;
  experienceEyebrow.textContent = copy.eyebrow;
  modeHelp.textContent = copy.help;
  prompt.placeholder = copy.placeholder;
  send.textContent = copy.send;
  newChat.textContent = copy.reset;
  addMessage("assistant", copy.welcome);
  status.textContent = copy.ready;
  if (focus) prompt.focus({ preventScroll: true });
}

chatMode.addEventListener("change", () => resetConversation());
newChat.addEventListener("click", () => resetConversation());

document.querySelectorAll(".prompt-suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    if (chatMode.value !== button.dataset.mode || activeRequest) {
      chatMode.value = button.dataset.mode;
      resetConversation({ focus: false });
    }
    prompt.value = button.dataset.prompt;
    prompt.focus({ preventScroll: true });
  });

  resetConversation({ focus: false });
});
