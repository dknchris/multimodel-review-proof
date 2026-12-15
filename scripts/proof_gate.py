"""Proof versions 3 and 4. Compare observed outcomes with a plan frozen on the reviewed revision.

Never execute a check from a record. The fixer runs it and judges its relevance.
"""
import hashlib
import json
import re


def require(ok, why):
    if not ok:
        raise ValueError(why)


def text(value):
    return (isinstance(value, str) and value.strip().strip(".").lower() not in
            {"", "-", "?", "unknown", "todo", "n/a", "tbd", "none", "pass", "passed", "fail", "failed",
             "skipped", "not run", "same", "as expected", "works"})


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON key. Keep one entry per behavior.")
    return obj


def read(path):
    require(path.is_file(), f"Missing {path.name}. Run plan and record the actual checks.")
    data = json.loads(path.read_text(), object_pairs_hook=unique)
    require(isinstance(data, dict), f"{path.name} needs an object keyed by behavior.")
    return data


def digest(intent):
    return hashlib.sha256(intent.encode()).hexdigest()


def key_for(evidence):
    key = evidence["guard"].partition(" passed ")[0]
    require(re.fullmatch(r"[a-z][a-z0-9-]{1,79}", key),
            "Guard needs a stable behavior key, e.g. config-restore passed <result>.")
    return key


ROLES = {"simple": {"control"}, "state": {"control", "recovery"},
         "concurrent": {"control", "recovery", "competing", "reverse"}}


# v4. Declare what the change touches, independently of the chosen mode.
# Effects come from the original intent AND the fix. Never infer them from
# natural language keywords, a file extension or a reviewer's severity.
EFFECTS = {"pure", "persistence", "failure", "lifecycle", "fallback", "order", "concurrent"}
BOUNDARY = {"fallback": "exhausted", "order": "conflict", "failure": "opposite"}


def effects_for(tags):
    effects = set(tags.split(","))
    require(effects <= EFFECTS and ("pure" not in effects or len(effects) == 1),
            "List effects separated by commas: " + ", ".join(sorted(EFFECTS)) + ". Use pure alone.")
    return effects


def outcomes(intent):
    result = {}
    for line in intent.splitlines():
        line = line.strip()
        if not line.startswith("Outcome "):
            continue
        header, _, body = line.partition(" | ")
        parts = header.split()
        trigger, sep, target = body.partition(" => ")
        require(len(parts) == 3 and re.fullmatch(r"[a-z][a-z0-9-]{1,79}", parts[1])
                and text(trigger) and sep and text(target) and " => " not in target,
                "Use Outcome <behavior> <effects> | <supported case> => <complete observable result>.")
        _, key, tags = parts
        result.setdefault(key, []).append((line, effects_for(tags), target))
    return result


def risk_v4(evidence, intent, old):
    key = key_for(evidence)
    header, *items = [part.strip() for part in evidence["risk"].split("|")]
    mode, _, tags = header.partition(" ")
    require(mode in ROLES and tags, "Use Risk: <mode> <effects> | control ... e.g. state fallback.")
    effects = effects_for(tags)
    rules = outcomes(intent).get(key, [])
    matched = [r for r in rules if r[2] == evidence["expected"]]
    require(not rules or matched or old.get("tests") or old.get("legacy"),
            f"{key}: Expected must equal the complete frozen outcome. Use choice for a smaller result.")
    prior = set(old.get("effects", [])) - {"pure"}
    applicable = matched or rules
    needed = prior.union(*(r[1] - {"pure"} for r in applicable))
    require(needed <= effects, f"{key}: include the effects {sorted(needed - effects)}.")
    minimum = "concurrent" if "concurrent" in effects else "simple" if effects == {"pure"} else "state"
    require(ROLES[minimum] <= ROLES[mode], f"{key}: the declared effects require {minimum} checks.")
    if mode == "simple":
        require(text(evidence.get("reason")), f"{key}: explain in Reason: why only a pure transformation changes.")
    roles = set()
    normalized = [mode]
    identifiers = set()
    for item in items:
        role, _, rest = item.partition(" ")
        identifier = rest.split(" ", 1)[0]
        if role in BOUNDARY.values():
            require(role not in roles or rest != "repro", "Do not reuse a boundary role as the reproduction.")
            if rest == "repro":
                require(role != "opposite" and "primary" not in roles,
                        "The reproduction may cover only one exhausted or conflict case.")
                roles.update([role, "primary"])
                continue
            # Preserve extra scenarios in the same comparison as ordinary controls.
            normalized.append("control " + rest)
        else:
            normalized.append(item)
        require(identifier not in identifiers, f"{key}: use distinct test identifiers for different checks.")
        identifiers.add(identifier)
        roles.add(role)
    extra = {role for tag, role in BOUNDARY.items() if tag in effects}
    missing = (ROLES[mode] | extra) - roles
    require(not missing, f"{key}: add distinct checks for {sorted(missing)} under the same constraint.")
    return dict(evidence, risk=" | ".join(normalized)), sorted(effects), [r[0] for r in matched]


def isolation(data, commit):
    require(set(data) == {"commit", "mode", "target", "writes", "protect"} and data["commit"] == commit,
            "Run preflight for this revision before testing.")
    require(data["mode"] in ("temporary", "disposable") and data["writes"] in ("disabled", "isolated")
            and text(data["target"]) and text(data["protect"]) and data["target"] != data["protect"],
            "Name a disposable target and the mechanism that prevents writes to real data.")
    return data


def disposable_cleanup(value, writes):
    state, _, observed = value.partition(" | ")
    require(state == writes and text(observed),
            f"Confirm {writes} | <observed destinations and job cleanup> for the disposable environment. "
            "Stop and report any escaped or uncertain writes.")


def rejection(note):
    """Return both citations for an unchanged claim. Other reasons disprove a different premise."""
    if note.startswith("Unchanged | "):
        parts = [s.strip() for s in note.split("|")]
        require(len(parts) == 8 and all(map(text, parts)),
                "Use Unchanged | configuration | access | data and action | base result | head result | "
                "base file:line explanation | head file:line explanation.")
        require(parts[4] == parts[5], "The same configuration has different results. Investigate changed exposure.")
        for ref in parts[6:]:
            require(not ref.startswith("old@") and re.match(r".+?:[1-9]\d*\s+\S", ref),
                    "Explain each result with a citation on that revision.")
        return parts[6:]
    reason, _, detail = note.partition(": ")
    require(reason in {"Guarded", "Unsupported", "Duplicate", "Scope", "No impact"} and text(detail),
            "Use Unchanged with the same configuration on both revisions, or Guarded:, Unsupported:, "
            "Duplicate:, Scope: or No impact: with specific evidence.")
    return []


def scenarios(evidence):
    mode, *items = [item.strip() for item in evidence["risk"].split("|")]
    require(mode in ROLES, "Risk needs simple, state or concurrent, then | control <scenario> => <outcome>.")
    roles = set()
    cases = {}
    for item in items:
        trigger, sep, want = item.partition(" => ")
        role, _, name = trigger.partition(" ")
        name, want = name.strip(), want.strip()
        require(role in ROLES["concurrent"] and sep and " => " not in want and text(name) and text(want),
                f"Invalid risk {item!r}. Use <role> <scenario> => <observable outcome>.")
        require(name not in cases and name != "repro" and not name.startswith("prior/"),
                f"Duplicate or reserved risk scenario {name}.")
        cases[name] = want
        roles.add(role)
    missing = ROLES[mode] - roles
    require(not missing, f"{mode} needs separate checks for {', '.join(sorted(missing))}.")
    return mode, cases


def contracts(evidence, old, withdrawal=False):
    mode, cases = scenarios(evidence)
    # Each earlier passing case remains a guard. A prior defect now reproduced may
    # be the new failure itself. Never require that failure to pass before editing.
    carry = {} if withdrawal else old.get("tests", {})
    return mode, cases, carry


def template(cases, carry):
    return {"promise": "", "before": [["repro", "", ""]] + [[name, "", ""] for name in cases]
            + [[name, command, ""] for name, (command, _) in carry.items()], "after": []}


def observations(rows, expected, label):
    require(isinstance(rows, list), f"Use an array for {label}.")
    data = {}
    for row in rows:
        require(isinstance(row, list) and len(row) == 3 and all(text(part) for part in row),
                f"{label} needs [scenario, exact test or steps, observed value] for each case.")
        name, command, actual = row
        require(name not in data, f"{label} repeats {name}.")
        data[name] = [command, actual]
    require(set(data) == set(expected),
            f"{label} scenario mismatch. Missing {sorted(set(expected)-set(data))}, "
            f"unexpected {sorted(set(data)-set(expected))}.")
    return data


def inspect_case(evidence, record, intent, old, closing, withdrawal=False):
    key = key_for(evidence)
    mode, cases, carry = contracts(evidence, old, withdrawal)
    require(isinstance(record, dict) and set(record) == {"promise", "before", "after"},
            f"{key}: use the checks.json form from plan.")
    quote = record["promise"]
    require(text(quote) and quote in intent,
            f"{key}: quote the relevant user promise verbatim from the original intent.md.")
    require(text(evidence["expected"]) and text(evidence["actual"]), "Record concrete before and target values.")
    want = {"repro": evidence["expected"], **cases}
    require(not set(want).intersection(carry), "A risk name collides with an inherited check.")
    want.update({name: pair[1] for name, pair in carry.items()})
    before = observations(record["before"], want, f"{key} before")
    # A correction may reproduce a formerly passing test. Require the exact new
    # failure and the original result as the target in that case.
    repro = before["repro"][0]
    kind, _, detail = evidence["proof"].partition(" ")
    require(detail.startswith(repro + (" failed" if kind.lower() == "test" else " observed")),
            f"{key}: repro steps or test name must match Proof.")
    require(before["repro"][1] == evidence["actual"], f"{key}: repro must show Actual, not a setup failure.")
    for name, (cmd, actual) in before.items():
        if name == "repro":
            continue
        if name in cases:
            identifier = name.split()[0]
            require(re.search(r"(?<![\w-])" + re.escape(identifier) + r"(?![\w-])", cmd),
                    f"{key}: {name} needs its own exact test ID or run label in the recorded steps.")
        if name in carry:
            require(cmd == carry[name][0], f"Rerun the original check for {name}.")
            if cmd == repro and want[name] == want["repro"] and actual == before["repro"][1]:
                continue
        require(actual == want[name], f"{key}: {name} did not preserve the required value before editing.")
    require(len({before[n][0] for n in ["repro", *cases]}) == len(cases)+1,
            f"{key}: identify the exact subcase or parameters for each test, including timing order.")
    if closing:
        after = observations(record["after"], want, f"{key} after")
        for name, (cmd, actual) in after.items():
            require(cmd == before[name][0], f"{key}: different test or steps for {name}.")
            require(actual == want[name], f"{key}: {name} missed its promised outcome. Stop and inspect the fix.")
    else:
        require(record["after"] == [], "Leave after empty until the edit has been tested.")
    return {"key": key, "promise": quote, "mode": mode, "before": before,
            "targets": {name: [before[name][0], outcome] for name, outcome in want.items()}}


def form_v4(evidence, intent, old, withdrawal):
    normalized, effects, promises = risk_v4(evidence, intent, old)
    mode, cases, carry = contracts(normalized, old, withdrawal)
    form = template(cases, carry)
    if promises:
        form["promise"] = promises[0] if len(promises) == 1 else ""
    else:
        # An unanticipated regression needs an independent source for the full
        # expected value. A previous revision cannot define a new feature.
        form["baseline"] = ["", "", "", ""]
    form.update(constraint="", vary={k: "" for k in cases}, cleanup="")
    return normalized, effects, promises, form


def inspect_v4(evidence, record, intent, old, closing, withdrawal, revisions):
    normalized, effects, promises, form = form_v4(evidence, intent, old, withdrawal)
    key = key_for(evidence)
    require(isinstance(record, dict) and set(record) == set(form),
            f"{key}: use the v4 checks.json form from plan.")
    selected = {k: record[k] for k in ("promise", "before", "after")}
    if promises:
        require(record["promise"] in promises, f"{key}: quote the matching Outcome line in full.")
    checked = inspect_case(normalized, selected, intent, old, closing, withdrawal)
    # The same execution cannot simultaneously demonstrate incompatible results
    # when a correction reuses a test from a previous round.
    for phase in ("before", "targets"):
        seen = {}
        for command, result in checked[phase].values():
            require(seen.setdefault(command, result) == result,
                    f"{key}: conflicting values for the same {phase} check. Keep the earlier outcome.")
    if not promises:
        base = record["baseline"]
        require(isinstance(base, list) and len(base) == 4 and all(map(text, base))
                and base[0] in revisions and base[1:3] == checked["targets"]["repro"]
                and not base[3].startswith("old@") and re.match(r".+?:[1-9]\d*\s+\S", base[3]),
                f"{key}: establish the same repro and full target on the base or pre-fix revision "
                "with [full revision, exact repro, result, file:line explanation].")
        checked["baseline"] = base
    vary = record["vary"]
    require(text(record["constraint"]) and isinstance(vary, dict) and set(vary) == set(form["vary"])
            and all(text(v) and v != record["constraint"] for v in vary.values()),
            f"{key}: name the fixed constraint and what varies in each neighboring case.")
    require(text(record["cleanup"]) if closing else record["cleanup"] == "",
            f"{key}: keep cleanup empty until tested, then describe the observed isolation and cleanup result.")
    checked.update(effects=effects, constraint=record["constraint"], vary=vary)
    return checked


def history_entry(name, row, evidence, frozen, previous):
    """Carry concrete tests forward once per original case, including old versions."""
    item = dict(previous)
    item.update(location=row["loc"], summary=row["summary"], origin=name, status=row["status"])
    if row.get("corrects") or row.get("prior_fix"):
        item["corrected"] = True
    if row.get("withdraws") or row["status"] == "blocked":
        item["locked"] = True
        item["status"] = "blocked"
    if frozen:
        item["promise"] = frozen["promise"]
        item["mode"] = frozen["mode"]
        if "effects" in frozen:
            item["effects"] = frozen["effects"]
        item["tests"] = {k if k.startswith("prior/") else f"prior/{name}/{k}": pair
                         for k, pair in frozen["targets"].items()}
    elif row["status"] == "accepted":
        # A legacy grouped guard has no separate machine-checkable observations.
        item["legacy"] = (previous.get("legacy", []) +
                          [f"{name} {evidence.get('proof', '')} / {evidence.get('guard', '')}"])
    return item
