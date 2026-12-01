const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const messages = document.querySelector("#messages");
const status = document.querySelector("#status");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const suggestions = document.querySelector("#suggestions");
const initialMessages = messages.innerHTML;

function setBusy(busy) {
  input.disabled = busy;
  send.disabled = busy;
  reset.disabled = busy;
  suggestions.querySelectorAll("button").forEach((button) => { button.disabled = busy; });
  form.setAttribute("aria-busy", String(busy));
}

function addMessage(role, text) {
  const article = document.createElement("article");
  article.className = `message ${role}`;
  const avatar = document.createElement("span");
  avatar.className = "avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = role === "user" ? "Y" : "M";
  const content = document.createElement("div");
  const label = document.createElement("span");
  label.className = "label";
  label.textContent = role === "user" ? "YOU" : "MEAL PLANNER";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  content.append(label, bubble);
  article.append(avatar, content);
  messages.append(article);
  article.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

window.addEventListener("pywebviewready", () => {
  status.textContent = "";
  setBusy(false);
  input.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message) return;
  input.value = "";
  suggestions.hidden = true;
  addMessage("user", message);
  setBusy(true);
  status.textContent = "Thinking about your request...";
  try {
    const result = await window.pywebview.api.chat(message);
    if (result.error) throw new Error(result.error);
    addMessage("assistant", result.response);
    status.textContent = "";
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "Could not reach the agent.";
  } finally {
    setBusy(false);
    input.focus();
  }
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

suggestions.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-prompt]");
  if (!button) return;
  input.value = button.dataset.prompt;
  form.requestSubmit();
});

reset.addEventListener("click", async () => {
  setBusy(true);
  status.textContent = "Starting a new chat...";
  try {
    const result = await window.pywebview.api.reset();
    if (result.error) throw new Error(result.error);
    messages.innerHTML = initialMessages;
    suggestions.hidden = false;
    input.value = "";
    status.textContent = "New chat started.";
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "Could not reset the chat.";
  } finally {
    setBusy(false);
    input.focus();
  }
});
