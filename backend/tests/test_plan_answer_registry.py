"""EVERY PLAN COLLECTION SAYS WHETHER IT HOLDS A PERSON'S ANSWER. The takeoff summary is cached against a fingerprint
that hashes the collections of lib.plan_answers.ANSWER_COLLECTIONS; a new one that is named nowhere fails here.

A collection that stores a person's answer is also FOUND from the code, so calling it "no answer" cannot hide it: its
own module speaks of who answered (`answered_by`), or server.py writes it from a function that serves a person.
Run alone: python -m pytest tests/test_plan_answer_registry.py
"""
from __future__ import annotations

import ast
import importlib
import re
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from lib.plan_answers import ANSWER_COLLECTIONS  # noqa: E402

#: plan collections that hold what a PASS read or worked out, not what a person answered
NO_ANSWER = {"plan_walls", "plan_areas", "plan_structural", "plan_stacks", "plan_stairs", "plan_model3d", "plan_clash", "plan_clash_answers", "plan_place_answers",
             "plan_legend_counts", "plan_light_fixture_counts", "plan_plumbing_counts", "plan_set_health",
             "plan_opening_schedules", "plan_ocr_reads",
             "plan_sleeve_drawings",  # what a reading keeps for the sleeve pages (lib.plan_sleeve_store)
             "plan_note_boxes"}      # where a slab note is printed on its sheet (lib.plan_note_locate): pictures only
#: hashed by the fingerprint on its own, whether or not the takeoff answers are
HASHED_APART = {"plan_set_questions"}
NAME = re.compile(r"^(?:\w*_)?COLLECTION(?:_\w+)?\s*=\s*[\"'](\w+)[\"']", re.M)


WRITES = ("insert_one", "insert_many", "update_one", "update_many", "replace_one", "find_one_and_update",
          "find_one_and_replace", "bulk_write", "_store_answer")
#: the words of a function that a person's own request reaches
A_PERSON = ("current_user", "answered_by")


def declared(modules):
    """{module name: {constant: collection}} of every `..COLLECTION.. = "plan_.."` of the lib modules."""
    pat = re.compile(r"^(\w*COLLECTION\w*)\s*=\s*[\"'](plan_\w+)[\"']", re.M)
    return {m: dict(pat.findall(src)) for m, src in modules.items() if pat.search(src)}


def answer_collections_in(modules, server_src):
    """{collection: why} of every plan collection the code stores a person's answer in. `modules`: {name: source}."""
    decl = declared(modules)
    found = {}
    for m, consts in decl.items():
        if "answered_by" in modules[m]:
            for name in consts.values():
                found.setdefault(name, f"lib/{m}.py records who answered")
    tree = ast.parse(server_src)
    lines = server_src.split("\n")

    def aliases(node):
        out = {}
        for n in ast.walk(node):
            if isinstance(n, ast.ImportFrom) and n.module == "lib":
                out.update({a.asname or a.name: a.name for a in n.names})
            elif isinstance(n, ast.ImportFrom) and str(n.module).startswith("lib."):
                mod = n.module[4:]
                for a in n.names:
                    if a.name in decl.get(mod, {}):
                        out[a.asname or a.name] = ("=", decl[mod][a.name])
            elif isinstance(n, ast.Import):
                out.update({a.asname: a.name[4:] for a in n.names if a.asname and a.name.startswith("lib.")})
        return out
    top = {}
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            top.update(aliases(n))
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        src = "\n".join(lines[fn.lineno - 1:fn.end_lineno])
        if not any(w in src for w in A_PERSON) or not any(w in src for w in WRITES):
            continue
        names = {**top, **aliases(fn)}
        used = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                if n.value.id == "db" and n.attr.startswith("plan_"):
                    used.add(n.attr)
                mod = names.get(n.value.id)
                if isinstance(mod, str) and n.attr in decl.get(mod, {}):
                    used.add(decl[mod][n.attr])
            elif isinstance(n, ast.Name) and isinstance(names.get(n.id), tuple):
                used.add(names[n.id][1])
            elif isinstance(n, ast.Subscript) and getattr(n.value, "id", "") == "db" \
                    and isinstance(n.slice, ast.Constant) and str(n.slice.value).startswith("plan_"):
                used.add(n.slice.value)
        for name in used:
            found.setdefault(name, f"server.{fn.name} writes it for a person")
    return found


#: written from a person's request, and what they hold is not their answer about the drawings. Say why.
WRITTEN_BUT_NO_ANSWER = {"plan_sleeve_answers": "a person's hole rule and answers for the sleeve pages: no takeoff number reads them",
                          "plan_clash_answers": "what a person said of a line of the problems list: it stands beside the list and changes no number",
                          "plan_place_answers": "the same of the drawings that disagree and of what an engineer must decide: it changes no number"}


def lib_sources():
    return {f.stem: f.read_text(encoding="utf-8") for f in sorted((BACKEND / "lib").glob("*.py"))}


class EveryStoredAnswerIsFoundByItself(unittest.TestCase):
    def test_every_collection_that_stores_an_answer_is_hashed(self):
        found = answer_collections_in(lib_sources(), (BACKEND / "server.py").read_text(encoding="utf-8"))
        self.assertTrue(set(ANSWER_COLLECTIONS) <= set(found), (set(ANSWER_COLLECTIONS) - set(found), sorted(found)))
        missing = {n: w for n, w in found.items()
                   if n not in set(ANSWER_COLLECTIONS) | HASHED_APART | set(WRITTEN_BUT_NO_ANSWER)}
        self.assertEqual(missing, {}, "a person's answer is stored there: add it to lib.plan_answers.ANSWER_COLLECTIONS")

    def test_it_finds_an_answer_kept_in_a_module_of_its_own(self):
        mod = {"plan_sheet_check": 'COLLECTION = "plan_sheet_checks"\nKEYS = ("answer", "answered_by")\n'}
        self.assertEqual(list(answer_collections_in(mod, "")), ["plan_sheet_checks"])

    def test_it_finds_one_the_server_writes_for_a_person_whatever_its_fields_are_called(self):
        mod = {"plan_marks": 'COLLECTION = "plan_marks"\n'}
        server_src = ("async def say(body, current_user=None):\n    from lib import plan_marks as pm\n"
                      "    await db[pm.COLLECTION].update_one({}, {'$set': {'said_by': current_user}})\n")
        self.assertEqual(list(answer_collections_in(mod, server_src)), ["plan_marks"])
        reader = "async def read(current_user=None):\n    return await db.plan_marks.find({}).to_list(1)\n"
        self.assertEqual(answer_collections_in(mod, reader), {})


class EveryPlanCollectionIsClassified(unittest.TestCase):
    def found(self):
        out = {}
        for f in sorted((BACKEND / "lib").glob("plan_*.py")):
            for name in NAME.findall(f.read_text(encoding="utf-8")):
                out[name] = f.name
        return out

    def test_every_collection_is_an_answer_or_says_it_is_not(self):
        found = self.found()
        self.assertTrue(set(ANSWER_COLLECTIONS) <= set(found))
        unknown = {n: f for n, f in found.items() if n not in set(ANSWER_COLLECTIONS) | NO_ANSWER | HASHED_APART}
        self.assertEqual(unknown, {}, "add it to lib.plan_answers if a person's answer is stored there, else to NO_ANSWER")

    def test_the_fingerprint_reads_the_registry_and_names_no_answer_collection_itself(self):
        src = (BACKEND / "server.py").read_text(encoding="utf-8")
        body = src[src.index("async def _takeoff_summary_fingerprint"):src.index("async def _takeoff_summary_build")]
        self.assertRegex(body, r"for \w+ in ANSWER_COLLECTIONS\b")


if __name__ == "__main__":
    unittest.main()
