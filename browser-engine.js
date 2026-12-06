const MAX_BYTES = 128 * 1024;
const identifier = value => typeof value === "string" && /^[a-z0-9][a-z0-9-]{0,47}$/.test(value);
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const fields = (value, allowed) => object(value) && Object.keys(value).every(key => allowed.includes(key));
function requireModel(condition, message) {
  if (!condition) throw new Error(message);
}

function simulate(model, faults) {
  requireModel(fields(model, ["nodes", "journeys"]), "Use a topology with nodes and optional journeys.");
  const { nodes, journeys = [] } = model;
  requireModel(Array.isArray(nodes) && nodes.length >= 1 && nodes.length <= 250, "Provide 1–250 services.");
  const graph = new Map();
  let edges = 0;
  for (const node of nodes) {
    requireModel(fields(node, ["id", "groups"]) && identifier(node.id) && !graph.has(node.id), "Provide distinct lowercase service IDs.");
    const groups = node.groups === undefined ? [] : node.groups;
    requireModel(Array.isArray(groups) && groups.length <= 20, "Each service may have up to 20 dependency groups.");
    graph.set(node.id, groups.map(group => {
      requireModel(fields(group, ["rule", "members", "minimum"]), "Invalid dependency group.");
      const { rule, members } = group;
      requireModel(["all", "any", "quorum"].includes(rule), "Use all, any, or quorum.");
      requireModel(Array.isArray(members) && members.length >= 1 && members.length <= 50 &&
        members.every(identifier) && new Set(members).size === members.length, "Provide 1–50 distinct dependency IDs.");
      const required = rule === "all" ? members.length : rule === "any" ? 1 : group.minimum;
      requireModel(Number.isInteger(required) && required >= 1 && required <= members.length, "Invalid quorum threshold.");
      edges += members.length;
      requireModel(edges <= 2000, "The topology exceeds 2,000 dependency edges.");
      return { rule, members, required };
    }));
  }
  for (const [label, ids] of [["Faults", faults], ["Journeys", journeys]]) {
    requireModel(Array.isArray(ids) && ids.length <= 50 && ids.every(id => identifier(id) && graph.has(id)) &&
      new Set(ids).size === ids.length, label + " must contain up to 50 distinct IDs from the topology.");
  }
  const results = new Map();
  const visiting = new Set();
  const failed = new Set(faults);

  function visit(id) {
    requireModel(graph.has(id), "Unknown dependency: " + id);
    requireModel(!visiting.has(id), "Dependency cycle at " + id);
    if (results.has(id)) return results.get(id);
    visiting.add(id);
    const dependencies = graph.get(id).map(({ rule, required, members }) => {
      const states = members.map(visit);
      return {
        rule, required,
        available: states.filter(item => item.state !== "unavailable").length,
        affected: states.filter(item => item.state !== "healthy").map(item => item.id),
      };
    });
    const direct = failed.has(id);
    let state = "healthy";
    if (direct || dependencies.some(group => group.available < group.required)) state = "unavailable";
    else if (dependencies.some(group => group.affected.length)) state = "degraded";
    const result = { id, state, direct, dependencies };
    visiting.delete(id);
    results.set(id, result);
    return result;
  }

  for (const id of graph.keys()) visit(id);
  return { services: [...results.values()], journeys: journeys.map(id => results.get(id)) };
}

function canonical(value) {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (object(value)) return "{" + Object.keys(value).sort()
    .map(key => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
  return JSON.stringify(value);
}

export async function compareInBrowser(source) {
  const encoder = new TextEncoder();
  requireModel(encoder.encode(source).byteLength <= MAX_BYTES, "The model exceeds 128 KiB.");
  const evidence = JSON.parse(source);
  requireModel(fields(evidence, ["baseline", "proposal", "faults"]), "Use baseline, proposal, and faults.");
  const baseline = simulate(evidence.baseline, evidence.faults);
  const proposal = simulate(evidence.proposal, evidence.faults);
  const modelDigest = await crypto.subtle.digest("SHA-256", encoder.encode(canonical(evidence)));
  const hex = Array.from(new Uint8Array(modelDigest), byte => byte.toString(16).padStart(2, "0")).join("");
  return { engine: "1.0.0-browser", model_digest: hex, evidence, baseline, proposal };
}
