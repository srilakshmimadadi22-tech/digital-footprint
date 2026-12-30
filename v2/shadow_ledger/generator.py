"""Generate random murder cases that are guaranteed to have one answer.

How it works:
    1. Pick people, weapons, places and a hidden solution from a seed.
    2. Write down many clues that are true in that solution.
    3. Add clues until the solver finds exactly one assignment.
    4. Remove any clue that turned out not to be needed.
    5. Lock some clues, and put one of them behind a warrant.

The same seed always gives the same case (with the same Faker version),
which is what lets a generated game be saved and continued.
"""

import math
import random

from . import solver
from .loader import case_from_dict

WEAPONS = [
    ("Knife", "a deep wound from a blade"), ("Rope", "marks around the neck"),
    ("Pistol", "a gunshot wound"), ("Poison vial", "toxins in the blood"),
    ("Crowbar", "a fractured skull"), ("Flare gun", "severe burns"),
    ("Boat hook", "a puncture wound"), ("Brass lamp", "a heavy blow"),
]
PLACES = ["Docks", "Casino", "Old Hotel", "Harbour Office", "Lighthouse",
          "Fish Market", "Ferry Terminal", "Cathedral Steps"]
JOBS = ["dock worker", "receptionist", "casino manager", "assistant",
        "ferry captain", "journalist", "pharmacist", "antique dealer"]
RELATIONS = ["owed the victim money", "argued with the victim last week",
             "knew the victim's schedule", "was being sued by the victim",
             "shared an office with the victim", "was the victim's ex-partner"]
FALLBACK_NAMES = {
    "he": ["Hugo Martin", "Jules Bernard", "Louis Thomas", "Arthur Robert",
           "Adam Richard", "Paul Moreau", "Victor Simon", "Gabriel Laurent"],
    "she": ["Emma Lefebvre", "Alice Michel", "Chloe Garcia", "Lina David",
            "Rose Bertrand", "Anna Morel", "Julia Fournier", "Ines Girard"],
}


def _names(rng, seed, pronouns):
    """Return one full name per pronoun plus one for the victim."""
    try:
        from faker import Faker
    except ImportError:
        pools = {k: rng.sample(v, len(v)) for k, v in FALLBACK_NAMES.items()}
        return [pools[p].pop() for p in pronouns]
    fake = Faker("fr_FR")
    fake.seed_instance(seed)
    names = []
    while len(names) < len(pronouns):
        male = pronouns[len(names)] == "he"
        first = fake.first_name_male() if male else fake.first_name_female()
        name = f"{first} {fake.last_name()}"
        if all(first != n.split()[0] for n in names):
            names.append(name)
    return names


def _holder(name_of, item):
    if item.startswith("W"):
        return f"the person with the {name_of[item].lower()}"
    if item.startswith("P"):
        return f"the person at the {name_of[item]}"
    return name_of[item]


def _sentence(logic, name_of):
    """Turn a machine-readable clue into something a player can read."""
    h = lambda key: _holder(name_of, logic[key])
    kind = logic["kind"]
    if kind == "is":
        text = f"{h('a')} and {h('b')} are one and the same."
    elif kind == "not":
        text = f"{h('a')} is not {h('b')}."
    elif kind == "either":
        text = f"{h('a')} is either {h('b')} or {h('c')}."
    elif kind == "if_then":
        text = f"if {h('a')} is {h('b')}, then {h('c')} is {h('d')}."
    elif kind == "has_pronoun":
        who = "a man" if logic["pronoun"] == "he" else "a woman"
        text = f"{h('b')} is {who}."
    else:
        who = "a man" if logic["pronoun"] == "he" else "a woman"
        text = f"{h('b')} is not {who}."
    return text[0].upper() + text[1:]


LABELS = {"is": "Surveillance match", "not": "Alibi check",
          "either": "Partial witness", "if_then": "Informant's tip",
          "has_pronoun": "Eyewitness", "not_pronoun": "Eyewitness"}


def _candidates(rng, sol, suspects, weapons, places):
    """Return a shuffled list of clue logic that is true in ``sol``."""
    owner = {}
    for s, (w, p) in sol.items():
        owner[s] = owner[w] = owner[p] = s
    pronoun = {s["id"]: s["pronoun"] for s in suspects}
    S = [s["id"] for s in suspects]
    out = []
    for s in S:
        w, p = sol[s]
        out += [{"kind": "is", "a": s, "b": w}, {"kind": "is", "a": w, "b": p}]
        for other in weapons + places:
            if owner[other] != s:
                out.append({"kind": "not", "a": s, "b": other})
        wrong = rng.choice([x for x in places if x != p])
        pair = [p, wrong]
        rng.shuffle(pair)
        out.append({"kind": "either", "a": w, "b": pair[0], "c": pair[1]})
        other = rng.choice([x for x in S if x != s])
        out.append({"kind": "if_then", "a": s, "b": w,
                    "c": other, "d": sol[other][1]})
        out.append({"kind": "has_pronoun", "b": w, "pronoun": pronoun[s]})
        flip = "she" if pronoun[s] == "he" else "he"
        out.append({"kind": "not_pronoun", "b": p, "pronoun": flip})
    rng.shuffle(out)
    return out


TITLES = ("Death at the {place}", "The {place} murder", "Blood at the {place}",
          "Last call at the {place}", "A body at the {place}",
          "Silence at the {place}", "Night shift at the {place}",
          "The {place} affair")


def _title(seed, place):
    """A newspaper-style title for a generated case, e.g. "Death at the
    Lighthouse". Uses its own random stream so the puzzle is unchanged."""
    return random.Random(seed * 31 + 7).choice(TITLES).format(place=place)



def time_limit_for(free_answers):
    """Seconds on the clock for a case, from how hard it is.

    ``free_answers`` is how many answers are still possible with only the
    free clues: the more the player has to work out, the more time they get.
    4 or fewer possible answers gives 8 minutes, 108 or more gives 15.
    """
    low, high = math.log(4), math.log(108)
    share = (math.log(max(free_answers, 1)) - low) / (high - low)
    minutes = 8 + 7 * min(1.0, max(0.0, share))
    return int(minutes + 0.5) * 60


def case_label(case):
    """How the game names a case: "Case 4" for the 10 story cases and
    "Cold case PV-98668" for a generated one."""
    if 1 <= case.level <= 10:
        return f"Case {case.level}"
    return f"Cold case PV-{case.level}"


VICTIM_JOBS = ["harbour clerk", "night watchman", "bookkeeper", "croupier",
               "fishmonger", "notary", "ferry ticket seller", "hotel cleaner",
               "insurance agent", "bartender"]


def _victim_details(seed):
    """Age and job for a generated victim, from their own random stream so
    the same seed still gives exactly the same puzzle."""
    rng = random.Random(seed * 17 + 3)
    return {"age": rng.randint(24, 71), "job": rng.choice(VICTIM_JOBS)}


LEAD_NAMES = ["Search warrant", "Interview a witness", "Pull the phone records",
              "Send evidence to the lab"]


def generate_case(seed):
    """Return a fair random :class:`~shadow_ledger.models.Case` for ``seed``."""
    rng = random.Random(seed)
    pronouns = ["he", "he", "she", "she"]
    rng.shuffle(pronouns)
    names = _names(rng, seed, pronouns + [rng.choice(["he", "she"])])
    victim_name = names.pop()
    jobs, relations = rng.sample(JOBS, 4), rng.sample(RELATIONS, 4)
    suspects = [{
        "id": f"G{i + 1}", "name": names[i], "pronoun": pronouns[i],
        "initials": "".join(x[0] for x in names[i].split()[:2]),
        "job": jobs[i], "relation": relations[i],
    } for i in range(4)]
    weapons = [{"id": f"W{i + 1}", "name": n, "forensic_sign": f}
               for i, (n, f) in enumerate(rng.sample(WEAPONS, 4))]
    places = [{"id": f"P{i + 1}", "name": n}
              for i, n in enumerate(rng.sample(PLACES, 4))]
    S = [s["id"] for s in suspects]
    W = [w["id"] for w in weapons]
    P = [p["id"] for p in places]
    sol = dict(zip(S, zip(rng.sample(W, 4), rng.sample(P, 4))))
    killer = rng.choice(S)
    murder_w, murder_p = sol[killer]
    name_of = {x["id"]: x["name"] for x in suspects + weapons + places}
    # The forensic report names the murder place and two possible weapons,
    # so the player still has to work out which one was used. The second
    # weapon comes from its own random stream so the puzzle stays the same.
    decoy = random.Random(seed * 13 + 5).choice([w for w in W if w != murder_w])
    pair = sorted([murder_w, decoy], key=lambda w: name_of[w])
    sign_of = {w["id"]: w["forensic_sign"] for w in weapons}

    # Two clues are always free: the murder itself, and one alibi. The
    # alibi is what the player needs to answer the warrant question.
    alibi = rng.choice([s for s in S if s != killer])
    free = [
        {"label": "Forensic report", "logic": {"kind": "either", "a": murder_p, "b": murder_w, "c": decoy},
         "text": f"{victim_name} was killed at the {name_of[murder_p]}. The body shows {sign_of[pair[0]]} or {sign_of[pair[1]]}; "
                 f"the lab cannot yet say which, so the weapon was either the {name_of[pair[0]].lower()} or the {name_of[pair[1]].lower()}."},
        {"label": "Phone record", "logic": {"kind": "is", "a": alibi, "b": sol[alibi][1]},
         "text": f"{name_of[alibi]}'s phone stayed connected at the {name_of[sol[alibi][1]]} all evening."},
    ]

    base = {
        "level": seed, "title": _title(seed, name_of[murder_p]),
        "victim": {"name": victim_name, "found_at": name_of[murder_p],
                   "cause_of_death": f"{sign_of[pair[0]]} or {sign_of[pair[1]]} (not yet confirmed)",
                   **_victim_details(seed)},
        "story": {
            "intro": f"{victim_name} was found dead at the {name_of[murder_p]} shortly after dawn. Four people were out that night, each in a different place and each carrying a different item. One of them is the killer.",
            "rules": "Every suspect was in exactly one place with exactly one item, and no two shared. Use the evidence to fill the grid, then name the killer, the weapon and the place.",
        },
        "suspects": suspects, "weapons": weapons, "places": places,
        "solution": {
            "assignments": {s: {"weapon": w, "place": p} for s, (w, p) in sol.items()},
            "killer": killer, "weapon": murder_w, "place": murder_p},
    }

    def build(items):
        clues = [dict(id=f"C{i + 1}", type=c["logic"]["kind"], **c)
                 for i, c in enumerate(items)]
        return case_from_dict(dict(base, clues=clues))

    def solutions(items):
        return solver.count_solutions(build(items))

    chosen = []
    count = solutions(free)
    for logic in _candidates(rng, sol, suspects, W, P):
        if count == 1:
            break
        if logic["kind"] == "is" and {logic["a"], logic["b"]} == {murder_w, murder_p}:
            continue  # never give away the murder weapon and place together
        item = {"label": LABELS[logic["kind"]], "logic": logic,
                "text": _sentence(logic, name_of)}
        new = solutions(free + chosen + [item])
        if new < count:
            chosen.append(item)
            count = new
    for item in list(chosen):
        rest = [c for c in chosen if c is not item]
        if solutions(free + rest) == 1:
            chosen = rest

    locked_total = min(4, max(1, len(chosen) // 2))
    for n, item in enumerate(chosen[-locked_total:]):
        item.update(locked=True, cost=1,
                    unlock_label=LEAD_NAMES[n % len(LEAD_NAMES)])
        if n == 0:
            item.update(warrant=alibi, unlock_label="Search warrant")

    still_free = [c for c in free + chosen if not c.get("locked")]
    base["settings"] = {"actions": locked_total,
                        "time_limit_seconds": time_limit_for(solutions(still_free))}

    statements = []
    for s in S:
        place = sol[s][1]
        if s == killer:
            place = rng.choice([p for p in P if p != place])
        statements.append({"suspect": s, "claims_place": place,
                           "is_lie": s == killer,
                           "text": f"I was at the {name_of[place]} all night."})

    base.update(
        statements=statements,
        statement_rule="The innocent tell the truth. The killer always lies.",
        hints=[
            f"Start with the forensic report: the murder happened at the {name_of[murder_p]}, with either "
            f"the {name_of[pair[0]].lower()} or the {name_of[pair[1]].lower()}. The other clues tell you which.",
            f"The phone record fixes where {name_of[alibi]} was. Cross out that place for everyone else.",
            f"{name_of[alibi]} was carrying the {name_of[sol[alibi][0]].lower()}.",
            f"The {name_of[murder_w].lower()} was carried by " + ("a man." if next(s['pronoun'] for s in suspects if s['id'] == killer) == "he" else "a woman."),
        ],
        ending={
            "win": f"{name_of[killer]} killed {victim_name} with the {name_of[murder_w].lower()} at the {name_of[murder_p]}.",
            "lose": "Three wrong accusations. The killer boarded the night ferry and the case went cold.",
            "lose_time": "The clock ran out. The killer boarded the night ferry and the case went cold.",
        },
        headlines=[f"{victim_name} found dead at the {name_of[murder_p]}",
                   "Four people questioned overnight"],
    )
    return build(free + chosen)
