"""Version 3. Compare observed outcomes with a plan frozen on the reviewed revision.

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
        item["tests"] = {k if k.startswith("prior/") else f"prior/{name}/{k}": pair
                         for k, pair in frozen["targets"].items()}
    elif row["status"] == "accepted":
        # A legacy grouped guard has no separate machine-checkable observations.
        item["legacy"] = (previous.get("legacy", []) +
                          [f"{name} {evidence.get('proof', '')} / {evidence.get('guard', '')}"])
    return item
