"use strict";

const TEST_WAIT_MS = 90000;
let polling = false;

function showForm() {
  rememberSignIn(false);
  $("loading").hidden = true;
  $("running").hidden = true;
  $("start-form").hidden = false;
  $("api-key").focus();
}

function showFeed(feed, error) {
  if (error?.status === 401) return showForm();
  $("error").textContent = error ? error.message : "";
  if (!feed?.started) return;
  rememberSignIn(true);
  $("loading").hidden = true;
  $("start-form").hidden = true;
  $("running").hidden = false;

  const { open_ndrs: total, read, conversations } = feed;
  $("poll-title").textContent = feed.demo_until
    ? "Demo running" : feed.caught_up ? "Running" : "Reading open NDRs";
  $("sign-out").textContent = feed.demo_until ? "End demo" : "Use another key";
  $("progress").hidden = feed.caught_up;
  $("progress").value = total ? Math.min(read / total, 1) : 0;
  const count = conversations.toLocaleString("en-IN");
  $("poll-status").textContent = feed.caught_up
    ? `${count} conversations started. Last checked the TMS ${time(feed.last_polled_at)}.`
    : `${count} conversations started${total ? `, ${total.toLocaleString("en-IN")} open NDRs in the TMS` : ""}. Keep this page, the chat or the desk open.`;
  if (feed.demo_until) {
    $("poll-status").textContent =
      `${count} sample chats. Everything is deleted when you end the demo, or at ${time(feed.demo_until)}.`;
  }
  $("webhook-status").textContent = !feed.webhook_registered
    ? "The webhook is not registered, so new NDRs arrive by polling only."
    : feed.last_webhook_at
      ? `Webhook registered. Last event ${time(feed.last_webhook_at)}.`
      : "Webhook registered. No events yet.";
}

function begin(feed) {
  showFeed(feed, null);
  if (polling) return;
  polling = true;
  keepPolling(showFeed);
}

$("start-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  button.disabled = true;
  $("error").textContent = "";
  try {
    await request("/console/session", "POST", { api_key: $("api-key").value.trim() });
    const feed = await request("/intake", "POST");
    $("api-key").value = "";
    begin(feed);
  } catch (error) {
    $("error").textContent = error.status === 422 ? "That is not a valid API key." : error.message;
  } finally {
    button.disabled = false;
  }
});

$("demo").addEventListener("click", async () => {
  const buttons = $("start-form").querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  $("demo").textContent = "Setting up the demo…";
  $("error").textContent = "";
  try {
    begin(await request("/demo", "POST"));
  } catch (error) {
    $("error").textContent = error.message;
  } finally {
    for (const button of buttons) button.disabled = false;
    $("demo").textContent = "Try the demo";
  }
});

$("sign-out").addEventListener("click", async () => {
  try {
    await request("/console/session", "DELETE");
    location.reload();
  } catch (error) {
    $("error").textContent = `Not signed out: ${error.message}`;
  }
});

$("test-reason").append(
  ...Object.entries(REASONS).map(([value, textContent]) => el("option", { value, textContent })),
);

$("test-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  button.disabled = true;
  try {
    const { awb } = await request("/intake/test-ndr", "POST", {
      reason_code: $("test-reason").value, language: $("test-language").value,
    });
    $("test-result").textContent = `Created ${awb}. Waiting for it to arrive…`;
    await waitFor(awb);
  } catch (error) {
    $("test-result").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

async function waitFor(awb) {
  const deadline = Date.now() + TEST_WAIT_MS;
  while (Date.now() < deadline) {
    const result = await request(`/console/conversations?view=all&search=${encodeURIComponent(awb)}`);
    if (result.conversations.length) {
      $("test-result").replaceChildren(
        `${awb} has arrived. `,
        el("a", { href: `/chat#${result.conversations[0].id}`, textContent: "Open its chat" }),
      );
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
  $("test-result").textContent = `${awb} has not arrived yet. Polling will pick it up.`;
}

if (wasSignedIn()) $("loading").hidden = false;
else showForm();

// Someone who is already signed in goes straight on. Starting twice is harmless.
request("/intake", "POST").then(begin, (error) => {
  if (error.status === 401 && !$("start-form").hidden) return; // already shown, maybe in use
  showForm();
  if (error.status !== 401) $("error").textContent = error.message;
});
