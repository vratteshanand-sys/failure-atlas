"""Deterministic dependency simulation for fictional infrastructure models."""

import re


class ModelError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ModelError(message)


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", value)


def simulate(model, faults):
    require(isinstance(model, dict), "Provide a topology object.")
    require(model.keys() <= {"nodes", "journeys"}, "Unsupported topology fields.")
    nodes = model.get("nodes")
    require(isinstance(nodes, list) and 1 <= len(nodes) <= 250, "Provide 1–250 services.")
    require(isinstance(faults, list) and len(faults) <= 50, "Provide up to 50 faults.")
    graph = {}
    edges = 0
    for node in nodes:
        require(isinstance(node, dict), "Each service must be an object.")
        require(node.keys() <= {"id", "groups"}, "Unsupported service fields.")
        name = node.get("id")
        require(identifier(name) and name not in graph, "Service IDs must be unique lowercase identifiers.")
        groups = node.get("groups", [])
        require(isinstance(groups, list) and len(groups) <= 20, f"{name}: provide up to 20 dependency groups.")
        validated = []
        for group in groups:
            require(isinstance(group, dict), f"{name}: dependency groups must be objects.")
            require(group.keys() <= {"rule", "members", "minimum"}, "Unsupported dependency fields.")
            rule = group.get("rule")
            members = group.get("members")
            require(isinstance(members, list) and 1 <= len(members) <= 50, f"{name}: groups require 1–50 members.")
            require(all(map(identifier, members)) and len(set(members)) == len(members), f"{name}: use distinct service IDs.")
            require(rule in ("all", "any", "quorum"), f"{name}: use all, any, or quorum.")
            minimum = {"all": len(members), "any": 1}.get(rule, group.get("minimum"))
            require(type(minimum) is int and 1 <= minimum <= len(members), f"{name}: invalid quorum threshold.")
            edges += len(members)
            require(edges <= 2000, "The model exceeds 2,000 dependency edges.")
            validated.append((rule, members, minimum))
        graph[name] = validated
    require(all(identifier(fault) and fault in graph for fault in faults), "Every fault must reference an existing service.")
    require(len(set(faults)) == len(faults), "Duplicate faults are not allowed.")

    active = set()
    results = {}
    failed = set(faults)

    def visit(name):
        require(name in graph, f"Unknown dependency: {name}.")
        require(name not in active, f"Dependency cycle at {name}.")
        if name in results:
            return results[name]
        active.add(name)
        evidence = []
        for rule, members, minimum in graph[name]:
            states = [visit(member)["state"] for member in members]
            evidence.append({
                "rule": rule, "required": minimum,
                "available": sum(state != "unavailable" for state in states),
                "affected": [member for member, state in zip(members, states) if state != "healthy"],
            })
        state = "healthy"
        if name in failed or any(group["available"] < group["required"] for group in evidence):
            state = "unavailable"
        elif any(group["affected"] for group in evidence):
            state = "degraded"
        results[name] = {"id": name, "state": state, "direct": name in failed, "dependencies": evidence}
        active.remove(name)
        return results[name]

    for name in graph:
        visit(name)
    journeys = model.get("journeys", [])
    require(isinstance(journeys, list) and len(journeys) <= 50, "Provide up to 50 journey service IDs.")
    require(all(identifier(name) and name in graph for name in journeys), "Journey IDs must reference existing services.")
    require(len(set(journeys)) == len(journeys), "Journey IDs must be unique.")
    return {"services": list(results.values()), "journeys": [results[name] for name in journeys]}


def demo():
    nodes = [{"id": name} for name in ("orders-east", "orders-west", "identity", "payment-provider")]
    nodes.extend([
        {"id": "order-store", "groups": [{"rule": "all", "members": ["orders-east"]}]},
        {"id": "checkout", "groups": [{"rule": "all", "members": ["order-store", "payment-provider", "identity"]}]},
        {"id": "order-history", "groups": [{"rule": "all", "members": ["identity", "order-store"]}]},
        {"id": "catalogue", "groups": [{"rule": "all", "members": ["identity"]}]},
    ])
    proposed = [
        {"id": node["id"], "groups": [{"rule": "any", "members": ["orders-east", "orders-west"]}]}
        if node["id"] == "order-store" else node for node in nodes
    ]
    journeys = ["checkout", "order-history", "catalogue"]
    return {"baseline": {"nodes": nodes, "journeys": journeys}, "proposal": {"nodes": proposed, "journeys": journeys},
            "faults": ["orders-east"]}
