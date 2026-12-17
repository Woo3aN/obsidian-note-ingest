"""Course progress and source disagreements from reviewed manifest evidence."""
from collections import Counter
import re


def progress(doc, locations, courseware, transcript, through=None):
    def refs(source):
        found = [r for r in locations if r.split(".")[0] == source]
        if not found:
            raise ValueError(f"清单中没有来源 {source}")
        return found

    pages, recording = refs(courseware), set(refs(transcript))
    if courseware == transcript or (through is not None and through not in pages):
        raise ValueError("课件与录音须不同，截止编号必须属于指定课件")
    positions = {p:i for i,p in enumerate(pages)}
    linked, used, skipped = set(), set(), set()
    states, changes, over = [], [], []
    for point in doc["points"]:
        topic = point.get("topic")
        status = point.get("status")
        ids = point.get("refs")
        if not isinstance(ids,list) or any(not isinstance(r,str) or r not in locations for r in ids):
            raise ValueError("清单来源编号无效")
        related = sorted(set(ids) & positions.keys(), key=positions.get)
        spoken = bool(recording.intersection(ids))
        if status == "ignored":
            skipped.update(related)
        if status in ("included","existing"):
            used.update(related)
            if spoken:
                linked.update(related)
            if through and status == "included" and any(positions[r]>positions[through] for r in related):
                over.append(topic)
        states.append(dict(topic=topic, status=status, section=point.get("section"),
                           courseware=related, transcript=spoken, reason=point.get("reason")))
        claims = point.get("claims")
        if isinstance(claims,dict) and all(isinstance(c,str) for c in claims.values()):
            groups = {}
            for r, value in claims.items():
                groups.setdefault(value.strip(),[]).append(r)
            if len(groups)>1:
                notes = point.get("resolution")
                numbers = {tuple(re.findall(r"\d+(?:\.\d+)?",c)) for c in groups}
                changes.append(dict(topic=topic, claims=groups, resolution=notes,
                                    numeric_difference=len(numbers)>1,
                                    resolved=isinstance(notes,str) and bool(notes.strip())))
    last = max(linked,key=positions.get,default=None)
    boundary = through or last
    later = pages[positions[boundary]+1:] if boundary else []
    return dict(courseware=courseware, transcript=transcript, total=len(pages),
                linked_through=last, confirmed_through=through,
                next_candidate=next((p for p in later if p not in used and
                                     (through or p not in skipped)),None),
                after_linked=pages[positions[last]+1] if last and positions[last]+1 < len(pages) else None,
                deferred=[p for p in later if p in skipped and p not in used],
                beyond_confirmed=over, covered=len(used),
                topics=states, counts=dict(Counter(x["status"] for x in states)),
                disagreements=changes)
