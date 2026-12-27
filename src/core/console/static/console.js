"use strict";

const REFRESH_MS = 10000;
const VIEWS = {
  desk: "Needs the desk",
  agent: "With the agent",
  resolved: "Resolved",
  opted_out: "Opted out",
  all: "All",
};
const RESOLUTIONS = {
  returned: "Returned",
  rescheduled: "Rescheduled",
  address_updated: "Address updated",
  switched_to_prepaid: "Switched to prepaid",
  waiting_for_customer: "Waiting for customer",
  with_desk: "Needs the desk",
  opted_out: "Opted out",
  no_open_ndr: "No open NDR",
};
const REASONS = {
  CUSTOMER_NOT_REACHABLE: "Not reachable",
  COD_NOT_READY: "Cash not ready",
  CUSTOMER_REFUSED: "Refused",
  FUTURE_DELIVERY_REQUESTED: "Asked for later",
  ADDRESS_ISSUE: "Address issue",
};
const CALLS = {
  placed: "Call in progress",
  transcribing: "Call answered, transcribing",
  answered: "Call answered",
  no_answer: "Call not answered",
  failed: "Call failed",
};

const EVENTS = {
  delivery_failed: "Delivery failed",
  started: "Conversation started",
  reminder_sent: "Reminder sent",
  handed_off: "Handed to the desk",
  returned_to_agent: "Given back to the agent",
  opted_out: "Customer opted out",
  opt_out_saved: "Opt-out saved in the TMS",
};

const $ = (id) => document.getElementById(id);
const state = { view: "desk", reason: "", search: "", pages: 1, selected: null, shown: "" };
let refreshTimer;
let searchTimer;

// Text is only ever set through textContent, so a customer's message cannot run code.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child !== null));
  return node;
}

function time(value) {
  return new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
  });
}

async function api(path, method = "GET", body) {
  const response = await fetch(`/api/console${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body && JSON.stringify(body),
  });
  if (response.ok) return response.status === 204 ? null : response.json();
  const detail = (await response.json().catch(() => ({}))).detail;
  const error = new Error(typeof detail === "string" ? detail : "Something went wrong. Try again.");
  error.status = response.status;
  throw error;
}

/* Sign in */

function showSignIn() {
  clearTimeout(refreshTimer);
  Object.assign(state, { view: "desk", reason: "", search: "", pages: 1, selected: null, shown: "" });
  $("search").value = "";
  $("reason").value = "";
  for (const id of ["summary", "list", "detail"]) $(id).replaceChildren();
  $("workspace").classList.remove("open");
  $("console").hidden = true;
  $("sign-in").hidden = false;
  $("api-key").focus();
}

$("sign-in-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  button.disabled = true;
  $("sign-in-error").textContent = "";
  try {
    await api("/session", "POST", { api_key: $("api-key").value.trim() });
    $("api-key").value = "";
    await refresh();
  } catch (error) {
    $("sign-in-error").textContent =
      error.status === 422 ? "That is not a valid API key." : error.message;
  } finally {
    button.disabled = false;
  }
});

$("sign-out").addEventListener("click", async () => {
  try {
    await api("/session", "DELETE");
    showSignIn();
  } catch (error) {
    $("connection-error").textContent = `Not signed out: ${error.message}`;
  }
});

/* Loading */

async function refresh() {
  clearTimeout(refreshTimer);
  try {
    await Promise.all([loadSummary(), loadList(), loadDetail()]);
    $("sign-in").hidden = true;
    $("console").hidden = false;
    $("connection-error").textContent = "";
  } catch (error) {
    if (error.status === 401) return showSignIn();
    $("console").hidden = false;
    $("sign-in").hidden = true;
    $("connection-error").textContent = `Could not refresh: ${error.message}`;
  }
  clearTimeout(refreshTimer); // another refresh may have finished first
  refreshTimer = setTimeout(refresh, REFRESH_MS);
}

async function loadSummary() {
  const data = await api("/summary");
  const percent = (share) => (share === null ? "–" : `${Math.round(share * 100)}%`);
  const minutes = data.median_minutes_to_resolve;
  const cost = data.cost_per_rescue_inr;
  const figures = [
    ["contacted", data.contacted],
    ["resolved", data.resolved],
    ["rescued", data.rescued],
    ["rescue rate", percent(data.rescue_rate)],
    ["within 30 min", percent(data.contacted_within_30_minutes)],
    ["median to resolve", minutes === null ? "–" : `${Math.round(minutes)} min`],
    ["per rescue", cost === null ? "–" : `₹${cost.toFixed(2)}`],
  ];
  $("summary").replaceChildren(
    ...figures.map(([label, value]) =>
      el("div", {}, el("dt", { textContent: label }), el("dd", { textContent: value }))),
  );
}

async function loadList() {
  const { view, reason, search, pages } = state;
  let result;
  const rows = [];
  for (let page = 0; page < pages; page += 1) {
    const query = new URLSearchParams({ view, reason, search, offset: rows.length });
    result = await api(`/conversations?${query}`);
    rows.push(...result.conversations);
    if (!result.has_more) break;
  }
  if (view !== state.view || reason !== state.reason || search !== state.search) return; // a newer request is running
  $("views").replaceChildren(
    ...Object.entries(VIEWS).map(([name, label]) => {
      const button = el("button", { type: "button", textContent: `${label} ${result.counts[name]}` });
      button.setAttribute("aria-pressed", name === view);
      button.onclick = () => changeList({ view: name });
      return button;
    }),
  );
  $("list").replaceChildren(...(rows.length ? rows.map(listItem) : [emptyList()]));
  $("more").hidden = !result.has_more;
}

function emptyList() {
  const text = state.search || state.reason
    ? "No conversations match these filters."
    : state.view === "desk" ? "Nothing is waiting for the desk." : "No conversations here yet.";
  return el("p", { className: "muted", textContent: text });
}

function listItem(row) {
  const button = el("button", { type: "button" },
    el("strong", { textContent: row.customer_name }),
    el("small", { textContent: time(row.created_at) }),
    el("small", { textContent: `${row.brand}, ${row.awb}` }),
    el("small", {
      className: row.resolution_status,
      textContent: RESOLUTIONS[row.resolution_status],
    }));
  button.setAttribute("aria-current", row.id === state.selected);
  button.dataset.id = row.id;
  button.onclick = () => select(row.id);
  return el("li", {}, button);
}

async function changeList(change) {
  Object.assign(state, { pages: 1 }, change);
  await refresh();
}

$("reason").append(
  el("option", { value: "", textContent: "All failure reasons" }),
  ...Object.entries(REASONS).map(([value, textContent]) => el("option", { value, textContent })),
);
$("reason").addEventListener("change", () => changeList({ reason: $("reason").value }));
$("search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => changeList({ search: $("search").value.trim() }), 300);
});
$("more").addEventListener("click", () => changeList({ pages: state.pages + 1 }));

/* One conversation */

async function select(id) {
  state.selected = id;
  state.shown = "";
  $("workspace").classList.toggle("open", id !== null);
  for (const button of $("list").querySelectorAll("button")) {
    button.setAttribute("aria-current", button.dataset.id === id);
  }
  await refresh();
}

async function loadDetail() {
  const id = state.selected;
  if (!id) {
    $("detail").replaceChildren(el("p", { className: "empty", textContent: "Choose a conversation." }));
    return;
  }
  const data = await api(`/conversations/${id}`);
  if (id !== state.selected) return;
  const snapshot = JSON.stringify(data);
  if (snapshot === state.shown) return; // keeps the scroll position and focus
  const draft = state.shown ? $("reply-text")?.value : "";
  const typing = document.activeElement?.id === "reply-text";
  state.shown = snapshot;

  const thread = el("div", { className: "thread", tabIndex: 0 }, ...data.timeline.map(timelineNode));
  $("detail").replaceChildren(detailHead(data), thread, replyArea(data));
  if (draft && $("reply-text")) $("reply-text").value = draft;
  if (typing) $("reply-text")?.focus();
  thread.scrollTop = thread.scrollHeight;
}

function detailHead(data) {
  const back = el("button", { type: "button", className: "back", textContent: "Back" });
  back.onclick = () => select(null);
  const actions = el("div", { className: "actions" }, back);
  if (data.status === "active") {
    actions.append(actionButton("Take over", "take-over", "primary"));
  } else if (data.status === "handed_off") {
    actions.append(actionButton("Give back to the agent", "give-back"));
  }
  const reason = REASONS[data.reason_code] ?? data.reason_code;
  const lines = [
    `${data.phone}, ${data.city}`,
    `${data.items.join(", ")} from ${data.brand}, ₹${data.cod_amount} COD, ${data.awb}`,
    `${reason}: ${data.courier_remark}. Failed attempt ${time(data.attempted_at)}.`,
    RESOLUTIONS[data.resolution_status] + (data.handoff_reason ? `. ${data.handoff_reason}` : ""),
  ];
  return el("div", { className: "detail-head" },
    el("div", { className: "facts" },
      el("h2", { textContent: data.customer_name }),
      ...lines.map((textContent) => el("p", { textContent }))),
    actions);
}

function actionButton(label, action, className = "") {
  const button = el("button", { type: "button", textContent: label, className });
  button.onclick = () => run(button, `/conversations/${state.selected}/${action}`);
  return button;
}

async function run(button, path, body) {
  button.disabled = true;
  try {
    await api(path, "POST", body);
  } catch (error) {
    button.disabled = false;
    if (error.status === 401) return showSignIn();
    await refresh();
    $("connection-error").textContent = error.message;
    return false;
  }
  await refresh();
  return true;
}

function timelineNode(entry) {
  if (entry.type === "message") return messageNode(entry);
  if (entry.type === "call") return eventNode(CALLS[entry.status], entry.at);
  if (entry.type === "change") {
    return eventNode(`Saved in the TMS: ${describeChange(entry)}`, entry.at);
  }
  const detail = entry.detail ? `: ${entry.detail}` : "";
  return eventNode(EVENTS[entry.kind] + detail, entry.at);
}

function describeChange({ action, details }) {
  if (action === "reattempt") return `delivery on ${details.delivery_date}, ${details.slot}`;
  if (action === "address") {
    return `address ${details.line1}, near ${details.landmark}, ${details.city} ${details.pincode}`;
  }
  return action === "prepaid" ? "switched to prepaid" : `return to seller (${details.reason})`;
}

function messageNode(message) {
  const outgoing = message.role === "assistant";
  const sender = outgoing
    ? (message.channel === "desk" ? "Desk" : "Agent")
    : (message.channel === "call" ? "Customer, on the call" : "Customer");
  return el("div", { className: outgoing ? "message outgoing" : "message" },
    el("p", { textContent: message.content }),
    el("small", { textContent: `${sender}, ${time(message.at)}` }));
}

function eventNode(text, at) {
  return el("p", { className: "event", textContent: `${text}, ${time(at)}` });
}

function replyArea(data) {
  if (data.status === "opted_out") {
    return el("div", { className: "reply" },
      el("p", { textContent: "This customer sent STOP and must not be messaged." }));
  }
  if (data.status !== "handed_off") return el("div");
  const input = el("textarea", { id: "reply-text", rows: 2, maxLength: 4000, required: true });
  input.setAttribute("aria-label", "Reply to the customer");
  const button = el("button", { className: "primary", type: "submit", textContent: "Save reply" });
  const form = el("form", { className: "reply" }, input, button,
    el("p", {
      className: "muted",
      textContent: "WhatsApp is not connected yet, so replies are saved here but not sent.",
    }));
  form.onsubmit = async (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    input.value = "";
    const saved = await run(button, `/conversations/${data.id}/messages`, { message });
    if (saved === false && $("reply-text")) $("reply-text").value = message;
  };
  return form;
}

refresh();
