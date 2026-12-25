"""What the screen posts for a spot question: the verdict its button says and the hash of the question it showed
(lib.plan_spot_questions.VERDICTS / shown_hash), for tests that call the answer routes directly."""
from lib import plan_spot_questions as Q


def _docs(db):
    return {d["_id"]: d for d in db[Q.COLLECTION].docs}


def _verdict(spot_id, answer):
    table = Q.FLOOR_ANSWER if spot_id == Q.COMPLETE else Q.PLACE_ANSWER
    return next(v for v, a in table.items() if a == answer)


def _shown(db, members, many):
    posted = Q.posted_kind(_docs(db), members, many=many)
    return Q.shown_hash(*posted) if posted else "not-a-question"


def circled(db, gid, sid, seen):
    """a floor question's `seen` as the list sends it: with the circles its picture shows (server._spot_say_circles)"""
    doc = next((d for c in (Q.COLLECTION, "plan_sheet_checks") for d in db[c].docs if d["_id"] == gid), None)
    if sid != Q.COMPLETE or doc is None or "~" in (seen or ""):
        return seen
    mine = [d for d in db[Q.COLLECTION].docs + db["plan_sheet_checks"].docs
            if d.get("sheet_number") == doc.get("sheet_number") and (d.get("track") or "filed") == (doc.get("track") or "filed")
            and d.get("page_hash") == doc.get("page_hash")]
    groups = [d for d in mine if "spots" in d and d.get("status") == Q.READY]
    return f"{seen or ''}~{Q.circles(groups, next((d for d in mine if 'places' in d), None))}"


def one(server, db, gid, sid, answer, seen=None):
    seen = circled(db, gid, sid, seen)
    m = [{"group_id": gid, "spot_id": sid}]
    return server.SpotAnswer(verdict=_verdict(sid, answer), shown=_shown(db, m, False), seen=seen)


def many(server, db, members, answer):
    ms = [dict(m, verdict=_verdict(m["spot_id"], answer), seen=circled(db, m["group_id"], m["spot_id"], m.get("seen")) or "") for m in members]
    return server.SpotAnswerMany(shown=_shown(db, members, True), members=ms)
