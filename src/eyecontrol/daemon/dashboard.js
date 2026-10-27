"use strict";
const token = location.hash.slice(1);
history.replaceState(null, "", "/");
const byId = (id) => document.getElementById(id);
let connected = false;
let sending = false;
let dwellTimer;
let dwelledButton;
let eventSignature = "";
const buttons = [...document.querySelectorAll("button[data-action]")];
const paths = {
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8",
  pause: "M8 5v14M16 5v14",
  play: "m8 4 12 8-12 8Z",
  pointer: "m4 3 6 17 3-7 7-3ZM16 16l5 5",
  center: "M12 2v4M12 18v4M2 12h4M18 12h4M7 7h10v10H7Z",
  code: "m8 6-6 6 6 6M16 6l6 6-6 6M14 3l-4 18",
  check: "m4 12 5 5L20 6",
  search: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM15 15l7 7",
  message: "M3 3h18v14H8l-5 4Z",
  notes: "M5 2h10l4 4v16H5ZM14 2v5h5M8 11h8M8 15h8M8 19h5",
  activity: "M2 12h4l3-8 5 16 3-8h5"
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [key, value] of Object.entries({
    viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
    "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round",
    class: "icon", "aria-hidden": "true"
  })) svg.setAttribute(key, value);
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[name] || paths.activity);
  svg.append(path);
  return svg;
}
const actionIcons = {record:"mic",pause:"pause",resume:"play",tracking_off:"pointer",tracking_on:"pointer",
  recenter_tracking:"center",explain:"code",tests:"check",review:"search"};
for (const button of buttons) {
  const title = document.createElement("span");
  title.className = "button-title";
  const label = document.createElement("span");
  label.className = "action-label";
  label.textContent = button.firstChild.textContent.trim();
  button.firstChild.remove();
  title.append(icon(actionIcons[button.dataset.action]), label);
  button.prepend(title);
}
document.querySelectorAll("h2").forEach((heading, index) => {
  heading.prepend(icon(["pointer", "activity", "code", "message", "activity"][index]));
});
byId("response-tab").prepend(icon("message"));
byId("notes-tab").prepend(icon("notes"));
for (const view of ["response", "notes"]) {
  byId(`${view}-tab`).addEventListener("click", () => {
    for (const other of ["response", "notes"]) {
      byId(`${other}-tab`).setAttribute("aria-selected", String(other === view));
      byId(`${other}-view`).hidden = other !== view;
    }
  });
}
let notesSignature = "";
function renderNotes(notes) {
  byId("notes-count").textContent = String(notes.length);
  const signature = JSON.stringify(notes);
  if (signature === notesSignature) return;
  notesSignature = signature;
  if (!notes.length) {
    byId("notes-list").textContent = "No notes yet. Ask Bob to teach you from a public webpage and save notes.";
    return;
  }
  byId("notes-list").replaceChildren(...notes.map((note) => {
    const card = document.createElement("article");
    card.className = "note-card";
    const title = document.createElement("h3");
    title.textContent = note.title;
    const date = document.createElement("time");
    date.textContent = new Date(note.created * 1000).toLocaleString();
    const body = document.createElement("p");
    body.textContent = note.body;
    card.append(title, date, body);
    if (note.source_url) {
      try {
        const url = new URL(note.source_url);
        if (url.protocol === "https:" && !url.username && !url.password) {
          const link = document.createElement("a");
          link.href = url.href;
          link.textContent = `Source: ${url.hostname}`;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          card.append(link);
        }
      } catch { /* Invalid persisted source URLs are displayed as text, never executed. */
        const source = document.createElement("p");
        source.textContent = note.source_url;
        card.append(source);
      }
    }
    return card;
  }));
}

function resetDwell() {
  clearTimeout(dwellTimer);
  if (dwelledButton) dwelledButton.classList.remove("dwelling");
  dwelledButton = null;
}

async function control(action) {
  if (sending || !connected) return;
  sending = true;
  byId("error").textContent = "";
  try {
    const response = await fetch("/api/control", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dashboard-Token": token },
      body: JSON.stringify({ action })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  } catch (error) {
    byId("error").textContent = error.message;
  } finally { sending = false; }
}

for (const button of buttons) {
  button.addEventListener("click", () => { resetDwell(); control(button.dataset.action); });
  button.addEventListener("pointerenter", () => {
    if (!byId("dwell").checked || button.disabled || !connected) return;
    resetDwell();
    dwelledButton = button;
    button.classList.add("dwelling");
    dwellTimer = setTimeout(() => {
      button.classList.remove("dwelling");
      if (!button.disabled && connected && document.visibilityState === "visible")
        control(button.dataset.action);
    }, 1500);
  });
  button.addEventListener("pointerleave", resetDwell);
}
byId("dwell").addEventListener("change", resetDwell);
document.addEventListener("visibilitychange", resetDwell);

function list(id, values) {
  byId(id).replaceChildren(...values.map((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  }));
}

async function refresh() {
  try {
    if (!token) throw new Error("Open the full dashboard link printed by the daemon.");
    const response = await fetch("/api/state", { headers: { "X-Dashboard-Token": token } });
    if (!response.ok) throw new Error(`Dashboard unavailable (${response.status})`);
    const { daemon, task, voice_enabled, notes = [] } = await response.json();
    connected = true;
    byId("connection").textContent = "Connected / local";
    byId("mode").textContent = `Mode: ${daemon.mode} / tracking ${daemon.tracking_enabled ? "ON" : "OFF"}`;
    byId("calibration").textContent = daemon.tracking_mode === "head" ?
      (daemon.head_ready ? "Head neutral captured" : "Face forward: hold neutral 1s") :
      (daemon.calibrated ? "Calibration loaded" : "Gaze unavailable");
    byId("tracking").textContent = `${daemon.blink_state} / closure ${daemon.closure_seconds.toFixed(1)}s`;
    byId("stage").textContent = task.stage.toUpperCase();
    byId("message").textContent = daemon.last_error ||
      (daemon.paused ? `Paused: ${daemon.pause_reason || "Pause requested"}. F8 / P or Resume to continue.` :
        `${daemon.last_command}: ${task.message}`);
    byId("transcript").textContent = task.transcript || "No request yet.";
    byId("result").textContent = task.result || "No Bob result yet.";
    byId("tool-calls").textContent = task.tool_calls === null ?
      "Tool calls: not reported yet" : `Tool calls reported by Bob: ${task.tool_calls} (not proof of edits)`;
    byId("record").querySelector(".action-label").textContent = daemon.mode === "listening" ? "Stop and transcribe" : "Start recording";
    byId("approval").classList.toggle("active", daemon.approval_pending);
    byId("approval").textContent = daemon.approval_pending ?
      "Review the request above. Close both eyes for about 1 second and reopen to approve. Hold 3 seconds to cancel." :
      "Head steers; mouth open/close clicks. Voice: tracking on / tracking off / recenter tracking. Blink 2s to record.";
    const busy = ["running", "transcribing", "prompting", "queued", "speaking"].includes(task.stage);
    renderNotes(notes);
    for (const button of buttons) {
      const action = button.dataset.action;
      button.disabled = action === "tracking_off" ? !daemon.tracking_enabled :
        action === "tracking_on" ? daemon.tracking_enabled || busy :
        action === "pause" ? false :
        ["tracking_on", "recenter_tracking"].includes(action) ? busy :
        action === "resume" ?
        busy || !daemon.paused : !voice_enabled || busy || daemon.paused ||
        daemon.approval_pending || (action !== "record" && daemon.mode === "listening");
    }
    list("files", task.changed_files.length ? task.changed_files : ["No demo file changes observed."]);
    const signature = JSON.stringify(task.events);
    if (signature !== eventSignature) {
      list("events", [...task.events].reverse().map((event) =>
        `${new Date(event.time * 1000).toLocaleTimeString()} — ${event.message}`));
      eventSignature = signature;
    }
  } catch (error) {
    connected = false;
    resetDwell();
    buttons.forEach((button) => { button.disabled = true; });
    byId("connection").textContent = "Disconnected";
    byId("error").textContent = error.message;
  } finally { setTimeout(refresh, 400); }
}
refresh();
