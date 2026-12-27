"use strict";

/* Shared by the start, chat and desk pages. */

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
const $ = (id) => document.getElementById(id);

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

async function request(path, method = "GET", body) {
  const response = await fetch(`/api${path}`, {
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

// A serverless host has no background worker, so open pages ask it to read the next
// NDRs and send due reminders. The server decides how often the TMS is really called.
async function keepPolling(onUpdate = () => {}) {
  let wait = 15000;
  try {
    const feed = await request("/intake/poll", "POST");
    if (feed.started && !feed.caught_up) wait = 1500;
    onUpdate(feed, null);
  } catch (error) {
    onUpdate(null, error);
  }
  setTimeout(keepPolling, wait, onUpdate);
}
