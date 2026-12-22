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


def one(server, db, gid, sid, answer, seen=None):
    m = [{"group_id": gid, "spot_id": sid}]
    return server.SpotAnswer(verdict=_verdict(sid, answer), shown=_shown(db, m, False), seen=seen)


def many(server, db, members, answer):
    ms = [dict(m, verdict=_verdict(m["spot_id"], answer)) for m in members]
    return server.SpotAnswerMany(shown=_shown(db, members, True), members=ms)
