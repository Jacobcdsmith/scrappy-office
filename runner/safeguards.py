#!/usr/bin/env python3
"""Safeguards for sensory/reach-gated tools (v0.8.0, pre-install).

Three failure modes this guards, all raised before the Stick install:

1. Prompt cache vs dynamic tools/list. Tool schemas usually sit ahead
   of the system prompt in the KV/prompt cache prefix, so a list that
   flips 33 -> 35 at the memory wall can bust the prefix for the whole
   turn. Gating saves schema tokens every turn; busting costs a full
   prefix reprocess on flip turns. Which wins is measured, not assumed:
   mode "gated" (reach-filtered list) vs mode "all" (?tools=all, full
   48, cache-stable; server enforcement unchanged). Recommendation
   logic: if measured bust cost > schema savings, default all-cached.

2. listChanged handling. A client caching a stale list hits felt
   refusals. Runner re-lists on listChanged / delta reachable_tools
   change, and on a too-far/unknown-tool refusal re-lists once and
   retries only if the tool is now present AND reachable. Refusals are
   uncharged server-side; charged acts are never blind-retried.

3. Wake floor. unchanged:true / wake:false must never put a resident
   to sleep permanently: an explicit user nudge always wakes, a
   periodic idle wake fires on schedule, and a goal deadline wakes.
   Quiet suppresses only quiet.
"""
import json
import os
import time


def est_tokens(obj):
    """Cheap chars/4 estimate, same ruler the server uses."""
    if not isinstance(obj, str):
        obj = json.dumps(obj, separators=(",", ":"), sort_keys=True)
    return max(1, (len(obj) + 3) // 4)


def schema_tokens(tools):
    return sum(est_tokens(t) for t in tools)


def usage_cache_fields(usage):
    """Normalize provider cache accounting across API shapes.
    Returns dict with cached_tokens / cache_creation_tokens or {}."""
    if not usage:
        return {}
    out = {}
    details = usage.get("prompt_tokens_details") or {}
    for key in ("cached_tokens", "cache_read_input_tokens",
                "prompt_cache_hit_tokens"):
        val = usage.get(key, details.get(key))
        if val is not None:
            out["cached_tokens"] = int(val)
            break
    for key in ("cache_creation_input_tokens", "prompt_cache_miss_tokens"):
        if usage.get(key) is not None:
            out["cache_creation_tokens"] = int(usage[key])
            break
    if usage.get("prompt_tokens") is not None:
        out["prompt_tokens"] = int(usage["prompt_tokens"])
    return out


class ToolListCache:
    """Runner-side view of tools/list for one resident, one mode."""

    def __init__(self, mode="gated"):
        if mode not in ("gated", "all"):
            raise ValueError("tools_mode must be 'gated' or 'all'")
        self.mode = mode
        self.names = []            # ordered, as listed
        self.schema_tokens = 0
        self.reachable = []        # gated tools currently in reach
        self.list_changed_events = 0
        self.relists = 0
        self.refusals = 0
        self.recoveries = 0

    def update(self, tools, reachable=None, reason="list"):
        """Record a fresh list. Returns True if the offered set flipped
        (a cache-prefix bust candidate in gated mode)."""
        names = [t.get("name") or (t.get("function") or {}).get("name")
                 for t in tools]
        names = [n for n in names if n]
        changed = bool(self.names) and names != self.names
        if changed:
            self.list_changed_events += 1
        self.names = names
        self.schema_tokens = schema_tokens(tools)
        if reachable is not None:
            self.reachable = list(reachable)
        if reason != "initial":
            self.relists += 1
        return changed

    def delta_needs_relist(self, delta):
        """True when an act delta says reach changed under us."""
        if self.mode == "all" or not delta:
            return False
        reach = delta.get("reachable_tools")
        return reach is not None and list(reach) != self.reachable

    def may_retry_after_refusal(self, tool):
        """After a re-list: retry only if present and (gated presence
        implies reach; in all-mode presence is meaningless, so require
        the tool in the reachable set or not gated at all)."""
        if tool not in self.names:
            return False
        if self.mode == "gated":
            return True
        return tool in self.reachable or not _is_gated(tool)

    def metrics(self):
        return {"tools_mode": self.mode, "tools_listed": len(self.names),
                "schema_tokens": self.schema_tokens,
                "list_changed_events": self.list_changed_events,
                "relists": self.relists, "refusals": self.refusals,
                "recoveries": self.recoveries}


GATED_PREFIXES = ("office_locker_",)
GATED = {"office_pin", "office_read_note", "office_erase",
         "office_speak", "office_minutes", "office_post_task",
         "office_claim_task", "office_done_task", "office_confirm_task",
         "office_reject_task", "office_use_tool"}


def _is_gated(tool):
    return tool in GATED or tool.startswith(GATED_PREFIXES)


def is_refusal(result):
    """Uncharged server refusal (felt too-far / unknown tool). Only
    these may be re-listed + retried; anything else may have charged."""
    err = str((result or {}).get("error") or "")
    return err.startswith("too far:") or err.startswith("unknown tool") \
        or "no approved tool on the floor" in err


class WakeFloor:
    """Quiet suppresses only quiet. Nudge, idle schedule, and goal
    deadline always wake, whatever unchanged/wake:false said."""

    def __init__(self, idle_wake_minutes=360, goal_deadline=None,
                 now=None, state_path=None):
        self.idle_sec = max(0, int(idle_wake_minutes)) * 60
        self.goal_deadline = goal_deadline  # epoch seconds or None
        self.state_path = state_path
        self.last_wake = now if now is not None else time.time()
        self.deadline_fired = False
        # Persisted last_wake: runner restarts must not postpone the
        # idle floor indefinitely.
        if state_path and os.path.exists(state_path):
            try:
                saved = json.load(open(state_path))
                self.last_wake = float(saved.get("last_wake", self.last_wake))
                self.deadline_fired = bool(saved.get("deadline_fired"))
            except (ValueError, OSError):
                pass
        self.pending_nudge = False

    def _save(self):
        if not self.state_path:
            return
        try:
            with open(self.state_path, "w") as f:
                json.dump({"last_wake": self.last_wake,
                           "deadline_fired": self.deadline_fired}, f)
        except OSError:
            pass

    def nudge(self):
        self.pending_nudge = True

    def should_wake(self, sense=None, trigger="heartbeat", now=None):
        """-> (wake: bool, reason: str). sense is office_sense output
        or None. Explicit triggers (manual/talk/nudge/once) never
        consult the quiet flag at all."""
        now = time.time() if now is None else now
        if trigger in ("manual", "talk", "nudge", "once"):
            return True, trigger
        if self.pending_nudge or (sense or {}).get("nudge"):
            return True, "nudge"
        if (sense or {}).get("wake"):
            return True, "inbox"
        if self.goal_deadline and now >= self.goal_deadline \
                and not self.deadline_fired:
            return True, "goal_deadline"  # one-shot, mark_woke latches
        if self.idle_sec and now - self.last_wake >= self.idle_sec:
            return True, "idle"
        if sense is None:
            return True, "no_sense"
        if sense.get("unchanged") and not sense.get("wake"):
            return False, "quiet"
        return True, "changed"

    def mark_woke(self, now=None):
        self.last_wake = time.time() if now is None else now
        if self.goal_deadline and self.last_wake >= self.goal_deadline:
            self.deadline_fired = True
        self.pending_nudge = False
        self._save()


def recommend_mode(turns_gated, turns_all, cached_weight=0.1):
    """Compare measured turns. Each turn: {schema_tokens, prefix_tokens,
    cache_bust: bool, cached_tokens?}. Effective cost model: a bust
    turn reprocesses the whole prefix at full price; a hit turn pays
    cached_weight for the prefix. Schema tokens ride in the prefix.
    Returns (mode, numbers). Bust cost > schema savings -> 'all'."""
    def total(turns):
        cost = 0.0
        for t in turns:
            prefix = t.get("prefix_tokens", t["schema_tokens"])
            cost += prefix if t.get("cache_bust") else prefix * cached_weight
            cost += t.get("other_tokens", 0)
        return cost
    g, a = total(turns_gated), total(turns_all)
    schema_saved = (sum(t["schema_tokens"] for t in turns_all)
                    - sum(t["schema_tokens"] for t in turns_gated))
    busts = sum(1 for t in turns_gated if t.get("cache_bust"))
    numbers = {"gated_effective": round(g, 1), "all_effective": round(a, 1),
               "schema_saved_raw": schema_saved, "gated_busts": busts,
               "cached_weight": cached_weight}
    return ("all" if g > a else "gated"), numbers
