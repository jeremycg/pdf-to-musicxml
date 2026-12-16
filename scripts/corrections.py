"""Apply explicit local review decisions to the exact material reviewed."""
from copy import deepcopy

from inference import canonical, digest
import review_tasks as tasks

FORMAT = "piano-decisions-v1"


def binding(data, queue):
    pairs = [(item["ordinal"], item["A"], item["B"]) for item in queue]
    return digest(canonical([data, pairs]).encode())


def template(data, queue):
    return dict(format=FORMAT, source_sha256=binding(data, queue),
                decisions=[dict(ordinal=item["ordinal"], verdict="pending",
                                issue="", evidence="", events=[]) for item in queue])


def apply(data, queue, plan):
    if plan["format"] != FORMAT or plan["source_sha256"] != binding(data, queue):
        raise ValueError("Review belongs to different input or candidates")
    if "engraving" in data:
        raise ValueError("Edit imported engraving in a notation application")
    expected = [item["ordinal"] for item in queue]
    if not expected or [d["ordinal"] for d in plan["decisions"]] != expected:
        raise ValueError("Keep every disputed measure once, in its original order")
    corrected = deepcopy(data)
    accepted = []
    pending = []
    for item, choice in zip(queue, plan["decisions"], strict=True):
        i = item["ordinal"]
        answer = choice["verdict"]
        if choice["events"] and answer != "neither":
            raise ValueError(f"Bar {i}: use neither for a replacement event list")
        if answer in ("uncertain", "pending"):
            pending.append(i)
            continue
        decision = {k: choice[k] for k in ("verdict", "issue", "evidence")}
        tasks.check_shape(decision, tasks.DECISION)
        tasks.validate_review(decision)
        bar = corrected["measures"][i-1]
        if i != bar["ordinal"] or item["A"] != bar["events"]:
            raise ValueError(f"Bar {i}: candidate A no longer matches")
        if answer == "B":
            bar["events"] = deepcopy(item["B"])
        elif answer == "neither":
            if not choice["events"]:
                raise ValueError(f"Bar {i}: replacement events are missing")
            bar["events"] = deepcopy(choice["events"])
        accepted.append(dict(ordinal=i, result=decision))
    return corrected, accepted, pending
