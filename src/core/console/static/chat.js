"use strict";

/* The customer's side. What is typed here is handled as a message from the customer. */

const REFRESH_MS = 4000;
const LIST_MS = 12000;
const state = { search: "", pages: 1, selected: location.hash.slice(1) || null, shown: "" };
let sending = null; // the message on its way: { id, text }
let refreshTimer;
let searchTimer;
let listAt = 0;

async function refresh({ list = false } = {}) {
  clearTimeout(refreshTimer);
  try {
    const listDue = list || Date.now() - listAt > LIST_MS;
    await Promise.all([listDue ? loadList() : null, loadThread()]);
    $("connection-error").textContent = "";
  } catch (error) {
    if (error.status === 401) return location.assign("/");
    $("connection-error").textContent = `Could not refresh: ${error.message}`;
  }
  clearTimeout(refreshTimer); // another refresh may have finished first
  refreshTimer = setTimeout(refresh, REFRESH_MS);
}

/* The open conversations */

async function loadList() {
  const { search, pages } = state;
  const rows = [];
  let result;
  for (let page = 0; page < pages; page += 1) {
    const query = new URLSearchParams({ view: "open", search, offset: rows.length });
    result = await request(`/console/conversations?${query}`);
    rows.push(...result.conversations);
    if (!result.has_more) break;
  }
  if (search !== state.search) return; // a newer request is running
  listAt = Date.now();
  $("list").replaceChildren(...(rows.length ? rows.map(listItem) : [
    el("p", {
      className: "muted",
      textContent: search ? "No open conversations match." : "No open conversations yet.",
    }),
  ]));
  $("more").hidden = !result.has_more;
}

function listItem(row) {
  const button = el("button", { type: "button" },
    el("strong", { textContent: row.customer_name }),
    el("small", { textContent: time(row.created_at) }),
    el("small", { textContent: `${row.brand}, ${row.awb}` }),
    el("small", {
      className: row.resolution_status, textContent: RESOLUTIONS[row.resolution_status],
    }));
  button.dataset.id = row.id;
  button.setAttribute("aria-current", row.id === state.selected);
  button.onclick = () => select(row.id);
  return el("li", {}, button);
}

$("search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    Object.assign(state, { search: $("search").value.trim(), pages: 1 });
    $("list").replaceChildren(...skeletonList());
    $("more").hidden = true;
    refresh({ list: true });
  }, 300);
});
$("more").addEventListener("click", () => {
  state.pages += 1;
  refresh({ list: true });
});

/* One conversation */

function select(id) {
  Object.assign(state, { selected: id, shown: "" });
  history.replaceState(null, "", id ? `#${id}` : location.pathname);
  for (const button of $("list").querySelectorAll("button")) {
    button.setAttribute("aria-current", button.dataset.id === id);
  }
  $("detail").replaceChildren(...(id ? skeletonThread() : [
    el("p", { className: "empty", textContent: "Choose a conversation." }),
  ]));
  refresh();
}

async function loadThread() {
  const id = state.selected;
  $("workspace").classList.toggle("open", id !== null);
  if (!id) {
    if (!$("detail").childElementCount) {
      $("detail").append(el("p", { className: "empty", textContent: "Choose a conversation." }));
    }
    return;
  }
  let data;
  try {
    data = await request(`/console/conversations/${encodeURIComponent(id)}`);
  } catch (error) {
    if (error.status !== 404 && error.status !== 422) throw error;
    if (id === state.selected) select(null);
    return;
  }
  if (id !== state.selected) return;
  const messages = data.timeline.filter((entry) => entry.type === "message");
  const waiting = sending?.id === id ? sending.text : null;
  const snapshot = JSON.stringify([data.status, messages, waiting]);
  if (snapshot === state.shown) return; // keeps the scroll position and focus
  const first = !state.shown;
  const draft = $("customer-text")?.value ?? "";
  const typing = document.activeElement?.id === "customer-text";
  state.shown = snapshot;

  const thread = el("div", { className: "thread", tabIndex: 0 }, ...messages.map(messageNode));
  thread.setAttribute("role", "log");
  $("detail").replaceChildren(threadHead(data), thread, composer(data));
  if (waiting !== null) showSending(thread, waiting);
  const input = $("customer-text");
  if (input && !first) input.value = draft;
  if (input && (typing || first)) input.focus();
  thread.scrollTop = thread.scrollHeight;
}

function threadHead(data) {
  const back = el("button", { type: "button", className: "back", textContent: "Back" });
  back.onclick = () => select(null);
  return el("div", { className: "detail-head" },
    el("div", { className: "facts" },
      el("h2", { textContent: data.brand }),
      el("p", { textContent: `Chatting as ${data.customer_name}, about ${data.items.join(", ")} (${data.awb})` })),
    back);
}

function messageNode({ role, channel, content, at }) {
  const mine = role === "user";
  const sender = mine
    ? (channel === "call" ? "You, on the call" : "You")
    : (channel === "desk" ? "Support team" : "Delivery assistant");
  return el("div", { className: mine ? "message outgoing" : "message" },
    el("p", { textContent: content }),
    el("small", { textContent: at ? `${sender}, ${time(at)}` : sender }));
}

function showSending(thread, text) {
  thread.append(
    messageNode({ role: "user", channel: "chat", content: text }),
    el("p", { className: "waiting", textContent: "Sending…" }),
  );
  thread.scrollTop = thread.scrollHeight;
}

function composer(data) {
  if (data.status === "opted_out") {
    return el("div", { className: "reply" },
      el("p", { textContent: "This customer sent STOP. They will not be messaged again." }));
  }
  if (data.status === "closed") {
    return el("div", { className: "reply" },
      el("p", { textContent: "This conversation has ended." }));
  }
  const input = el("textarea", {
    id: "customer-text", rows: 1, maxLength: 4000, required: true, placeholder: "Reply as the customer",
  });
  input.setAttribute("aria-label", "Reply as the customer");
  const button = el("button", { className: "primary", type: "submit", textContent: "Send" });
  const form = el("form", { className: "reply" }, input, button);
  if (data.status === "handed_off") {
    form.append(el("p", {
      className: "muted", textContent: "A person at the desk is handling this chat and will reply here.",
    }));
  }
  input.onkeydown = (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  };
  form.onsubmit = (event) => {
    event.preventDefault();
    send(data.id, input);
  };
  return form;
}

async function send(id, input) {
  const text = input.value.trim();
  if (!text || sending) return;
  sending = { id, text };
  input.value = "";
  showSending($("detail").querySelector(".thread"), text);
  let failure = null;
  try {
    await request(`/console/conversations/${id}/customer-messages`, "POST", { message: text });
  } catch (error) {
    failure = error;
  }
  sending = null;
  if (id === state.selected) state.shown = " "; // draw again, but keep what is typed
  await refresh({ list: true });
  if (failure) {
    $("connection-error").textContent = `Not sent: ${failure.message}`;
    const box = $("customer-text");
    if (box && id === state.selected && !box.value) box.value = text;
  }
}

$("list").append(...skeletonList());
if (state.selected) $("detail").append(...skeletonThread());
refresh({ list: true });
keepPolling();
