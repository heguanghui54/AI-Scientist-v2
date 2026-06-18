from __future__ import annotations

from collections import deque
from typing import Any


def reachable_with_inventory(graph: dict[str, Any]) -> tuple[set[str], set[str]]:
    rooms = {room["id"]: room for room in graph.get("rooms", [])}
    edges = graph.get("edges", [])
    start = graph.get("start_room", "start")
    reached: set[str] = set()
    inventory: set[str] = set()
    queue: deque[str] = deque([start])

    while queue:
        room_id = queue.popleft()
        if room_id in reached:
            continue
        reached.add(room_id)
        grant = rooms.get(room_id, {}).get("grants")
        if grant:
            inventory.add(grant)
        for edge in edges:
            if edge.get("from") != room_id:
                continue
            required = set(edge.get("requires", []))
            if required.issubset(inventory):
                queue.append(edge.get("to"))
    return reached, inventory


def check_graph(graph: dict[str, Any]) -> dict[str, Any]:
    rooms = {room["id"]: room for room in graph.get("rooms", [])}
    required_rooms = {room["id"] for room in graph.get("rooms", []) if not room.get("optional", False)}
    reached, inventory = reachable_with_inventory(graph)
    missing_required = sorted(required_rooms - reached)
    endpoint = graph.get("endpoint_room", "exit")
    endpoint_reachable = endpoint in reached
    abilities = set(graph.get("abilities", []))
    acquired_required_abilities = abilities.issubset(inventory)

    critical_path = graph.get("critical_path", [])
    critical_index = {room_id: index for index, room_id in enumerate(critical_path)}
    gate_violations: list[dict[str, Any]] = []
    for lock in graph.get("locks", []):
        ability = lock.get("requires")
        ability_room = next((room_id for room_id, room in rooms.items() if room.get("grants") == ability), None)
        if not ability_room:
            gate_violations.append({"lock": lock.get("id"), "reason": "missing_ability_room", "ability": ability})
            continue
        gate_room = lock.get("before")
        if gate_room == ability_room:
            gate_violations.append({"lock": lock.get("id"), "reason": "ability_behind_own_lock", "ability": ability})
            continue
        if ability_room in critical_index and gate_room in critical_index:
            if critical_index[ability_room] > critical_index[gate_room]:
                gate_violations.append({"lock": lock.get("id"), "reason": "ability_after_gate_on_critical_path", "ability": ability})

    valid = not missing_required and endpoint_reachable and acquired_required_abilities and not gate_violations
    checks = {
        "all_required_rooms_reachable": not missing_required,
        "endpoint_reachable": endpoint_reachable,
        "all_required_abilities_acquired": acquired_required_abilities,
        "no_key_behind_own_lock": not gate_violations,
        "softlock_free_under_legal_actions": valid,
    }
    return {
        "valid": valid,
        "checks": checks,
        "reachable_rooms": sorted(reached),
        "inventory": sorted(inventory),
        "missing_required_rooms": missing_required,
        "gate_violations": gate_violations,
    }
