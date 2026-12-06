import { compareInBrowser } from "./browser-engine.js";

const hostedDemo = document.documentElement.dataset.mode === "browser";
const element = id => document.getElementById(id);
const scenario = element("scenario");
const model = element("model");
const status = element("status");
const exportButton = element("export");
let sample;
let report;
let runId = 0;

function node(tag, text, className) {
  const item = document.createElement(tag);
  item.textContent = text;
  if (className) item.className = className;
  return item;
}

function explain(name, versions) {
  const panel = element("reason");
  panel.replaceChildren(node("h3", name));
  for (const [label, item] of versions) {
    panel.append(node("h4", label));
    if (!item) {
      panel.append(node("p", "Absent from this model"));
      continue;
    }
    if (item.direct) panel.append(node("p", "Initiating fault"));
    if (!item.dependencies.length && !item.direct) panel.append(node("p", "No upstream dependencies"));
    for (const group of item.dependencies) {
      const affected = group.affected.length ? " · affected: " + group.affected.join(", ") : "";
      panel.append(node("p", group.rule.toUpperCase() + " · " + group.available + " available / " + group.required + " required" + affected));
    }
  }
}

function render(result) {
  const versions = [["Baseline", result.baseline], ["Proposal", result.proposal]];
  const rows = element("services");
  rows.replaceChildren();
  const metrics = element("metrics");
  metrics.replaceChildren();
  for (const [label, data] of versions) {
    const card = node("div", "", "metric");
    const unavailable = data.journeys.filter(item => item.state === "unavailable").length;
    card.append(node("span", label), node("strong", unavailable + " / " + data.journeys.length), node("span", "customer journeys unavailable"));
    metrics.append(card);
  }
  const journeyIds = new Set(versions.flatMap(([, data]) => data.journeys.map(item => item.id)));
  const ids = new Set([...journeyIds, ...versions.flatMap(([, data]) => data.services.map(item => item.id))]);
  const indexed = versions.map(([label, data]) => [label, new Map(data.services.map(item => [item.id, item]))]);
  for (const name of ids) {
    const row = node("tr", "");
    const title = node("th", "");
    title.scope = "row";
    const details = node("button", name, "service");
    details.type = "button";
    const states = indexed.map(([label, index]) => [label, index.get(name)]);
    details.addEventListener("click", () => explain(name, states));
    title.append(details);
    if (journeyIds.has(name)) title.append(node("span", "Journey", "journey"));
    row.append(title);
    for (const [, item] of states) row.append(node("td", item?.state ?? "absent", item?.state));
    rows.append(row);
  }
  const first = ids.values().next().value;
  if (first) explain(first, indexed.map(([label, index]) => [label, index.get(first)]));
}

async function compareOnServer() {
  const response = await fetch("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: model.value,
    signal: AbortSignal.timeout(10000),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

async function run() {
  const current = ++runId;
  exportButton.disabled = true;
  status.textContent = "Running model…";
  try {
    const result = hostedDemo ? await compareInBrowser(model.value) : await compareOnServer();
    if (current !== runId) return;
    report = result;
    render(result);
    exportButton.disabled = false;
    status.textContent = "Comparison complete · " + result.model_digest.slice(0, 12);
  } catch (error) {
    if (current !== runId) return;
    exportButton.disabled = !report;
    status.textContent = "Comparison failed. " + error.message + " The last successful comparison remains displayed.";
  }
}

function loadDemo() {
  model.value = JSON.stringify({ ...sample, faults: scenario.value ? [scenario.value] : [] }, null, 2);
}

document.querySelector("form").addEventListener("submit", event => {
  event.preventDefault();
  void run();
});
scenario.addEventListener("change", () => { if (sample) loadDemo(); });
element("use-demo").addEventListener("click", () => { if (sample) loadDemo(); });
exportButton.addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = node("a", "");
  link.href = url;
  link.download = "failure-atlas-comparison.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
fetch(hostedDemo ? "./demo.json" : "/api/demo").then(response => {
  if (!response.ok) throw new Error("Demo unavailable.");
  return response.json();
}).then(data => {
  sample = data;
  loadDemo();
  return run();
}).catch(error => { status.textContent = error.message; });
