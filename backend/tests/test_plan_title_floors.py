"""One title-floor parser (lib.plan_title_floors): what levels a sheet title names.

Three kinds of test:
  * named cases: every reviewed failure and each grammar rule, with its title written out
  * a corpus of REAL sheet titles from three projects, kept as a hash of the title text -> the reading a person checked by
    hand (no title text is committed)
  * a grammar property test over prefixes, ordinals, separators, ranges, SIMILAR clauses and qualifiers
"""
import hashlib
import itertools
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import plan_title_floors as P  # noqa: E402


def tok(title):
    return P.parse(title)["tokens"]


def fl(*ns):
    return [f"FLOOR_{n}" for n in ns]


def lv(*ns):
    return [f"LEVEL_{n}" for n in ns]


NAMED = [
    # a number that follows a non-floor noun is not a floor
    
    # "/" lists
    ("2ND/3RD FLOOR FRAMING PLAN", fl(2, 3)), 
    ("ROOF/BULKHEAD FRAMING PLAN", ["ROOF", "BULKHEAD"]), ("PROPOSED TYP.2ND/3RD FLOOR", fl(2, 3)),
    # ranges are inclusive, floor word on one end or both
    ("2ND FLOOR THRU 6TH FLOOR FRAMING PLAN", fl(2, 3, 4, 5, 6)), 
    ("2ND THRU 6TH FLOOR", fl(2, 3, 4, 5, 6)), ("2ND - 6TH FLOOR", fl(2, 3, 4, 5, 6)), ("3RD TO 7TH FLOOR", fl(3, 4, 5, 6, 7)),
    
    ("LEVEL 02 FRAMING PLAN", lv(2)), 
    ("5TH, 6TH, & 7TH FLOOR PLAN", fl(5, 6, 7)), ("FIRST & SECOND FLOOR PLANS", fl(1, 2)),
    ("1ST FLOOR AND 2ND THRU 3RD FLOOR PLAN", fl(1, 2, 3)), ("3RD-7TH FLOOR & ROOF FRAMING PLAN", fl(3, 4, 5, 6, 7) + ["ROOF"]),
    
    # SIMILAR / TYP add floors
    
    
    # a roof with a DESCRIBING word is the roof
    ("STRUCTURAL ROOF FRAMING PLAN", ["ROOF"]), ("PARTIAL ROOF FRAMING PLAN", ["ROOF"]),
    ("MAIN ROOF FRAMING PLAN", ["ROOF"]), 
    ("ROOF FRAMING PLAN", ["ROOF"]), 
    ("PLUMBING - ROOF PLAN", ["ROOF"]),
    # a roof with an own-level word is that level, not the roof
    ("BULKHEAD ROOF FRAMING PLAN", ["BULKHEAD"]), ("STAIR BULKHEAD ROOF FRAMING", ["STAIR_BULKHEAD"]),
    ("BULKHEAD & ELEVATOR BULKHEAD FRAMING PLAN", ["BULKHEAD", "ELEVATOR_BULKHEAD"]), ("LOW ROOF & BULKHEAD FRAMING PLAN", ["BULKHEAD"]),
    ("UPPER ROOF & ROOF FRAMING PLAN", ["ROOF"]), ("7TH FLOOR / LOW ROOF FRAMING PLAN", fl(7)),
    ("ROOF AND BULKHEAD ROOF FRAMING PLAN", ["ROOF", "BULKHEAD"]),
    # a drawing scale is not a floor
    
    
    
]
DELETED_NO_WITNESS = ['FRAMING PLAN AT ROOF', 'FRAMING PLAN @ ROOF'] + ['2ND FLOOR 3-7-24', '2ND FLOOR 12/15/24', '2ND FLOOR PLAN 12/15/2024', 'LEVEL 4 EL. 45\'-6"', 'LEVEL 4 EL 45.5', 'FLOOR 4 T.O.S. 32', '2ND FLOOR PLAN SCALE 1/8"=1\'-0"', '1/4" = 1\'-0" 3RD FLOOR', 'L2', 'L02 FRAMING PLAN', 'FL2', 'FL-2', 'LVL-2', 'LEVEL II', 'LEVEL III', 'FLOOR III FRAMING PLAN', 'SECOND STORY', 'SECOND STOREY', 'FLOOR 2/3', '3RD FLOOR (TYP. 4-7)', '3RD FLOOR TYP. 4-7', 'FLOOR 2 (3-5 SIM)', 'FLOOR 2 (3-5 SIMILAR)', 'LOWER LEVEL', 'LEVEL B1', 'B2 FLOOR PLAN', 'P1 LEVEL', 'P-1 LEVEL', 'LEVEL P-2', 'B-1 LEVEL', '3RD FLOOR FRAMING PLAN SCALE: 1/8" = 1\'-0"', '2ND FLR FRMG PLN', '3RD FLOOR FRAMING PLAN (4TH-6TH SIMILAR)', 'TYP. 3RD-6TH FLR FRAMING PLAN', 'L2', 'L02 FRAMING PLAN', 'B1', 'LEVEL B1', 'P2 LEVEL', 'FLOORS 3 & 5', 'FLOORS 3-5', '3RD FLOOR (4TH-6TH SIMILAR)', '2ND FLOOR (4TH SIM.)', 'TYP. 3RD-6TH FLR FRAMING PLAN'] + ['S-1 - 6TH FLOOR FRAMING', 'S-102 3RD FLOOR FRAMING PLAN', '2ND FLR./3RD FLR.', '2ND FL.-6TH FL. FRAMING PLAN', 'FLOOR 2-6', 'FLOORS 3 & 5-7', 'LEVELS 2 THRU 5', 'LVL 3-5 FRAMING', 'FRAMING PLAN - LEVELS 3, 4 & 5', 'TYPICAL FLOOR (3-7) FRAMING PLAN', '3RD FLOOR (4TH-6TH SIMILAR) FRAMING PLAN', '2ND FLOOR (4TH SIM.) FRAMING PLAN', 'TYP. 3RD-6TH FLR FRAMING PLAN', 'TYPICAL ROOF FRAMING PLAN', 'S-101 ROOF FRAMING PLAN', '5TH FLR & ROOF FRAMING PLAN', '3-7 FLOORS FRAMING PLAN', '3 & 5 FLOOR PLAN', 'BUILDING 2 FLOOR PLAN', 'TOWER 3-7 FLOORS', '2ND FLOOR FRAMING PLAN 1/8"=1\'-0"', '3RD FLOOR FRAMING PLAN 3/16" = 1\'-0"', 'GROUND FLOOR FRAMING PLAN']
OTHER = ["LOW ROOF FRAMING PLAN", "PH ROOF FRAMING PLAN", "MECH ROOF FRAMING PLAN", "UPPER ROOF FRAMING PLAN", "PENTHOUSE ROOF FRAMING"]
NONE = ["FOUNDATION PLAN", "FLOOR PLAN", "FLOOR SCHEDULES", "WALLS AND FLOOR SCHEDULE", "TYPICAL DETAILS", "EAST 176TH STREET ELEVATION",
        "GENERAL NOTES", "EAST 4TH STREET FRAMING", "THE FIRST ONE WRITTEN ABOVE"]
UNPARSED = ["6TH-2ND FLOOR FRAMING PLAN", "2ND FLOOR TO ROOF COLUMN SCHEDULE", "FIRST UNDERGROUND FLOOR PLAN",
            "BUILDING A ROOF FRAMING PLAN"]


class Named(unittest.TestCase):
    def test_a_form_with_no_witness_in_the_corpus_is_unparsed(self):
        for t in DELETED_NO_WITNESS:
            self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_every_named_title(self):
        bad = [(t, tok(t), want) for t, want in NAMED if tok(t) != want]
        self.assertEqual(bad, [])

    def test_a_level_we_do_not_model_is_other_not_a_floor(self):
        for t in OTHER:
            p = P.parse(t)
            self.assertEqual((p["status"], p["tokens"]), ("other", []), t)

    def test_a_title_naming_no_level_is_none(self):
        for t in NONE:
            self.assertEqual(P.parse(t)["status"], "none", t)

    def test_a_title_that_names_a_level_it_cannot_read_is_unparsed_never_silently_empty(self):
        for t in UNPARSED:
            p = P.parse(t)
            self.assertEqual((p["status"], p["tokens"]), ("unparsed", []), t)
            self.assertTrue(p["unparsed"], t)

    def test_a_bare_typical_floor_is_typical_and_takes_the_floors_no_other_sheet_names(self):
        parsed = {"S-1": P.parse("TYPICAL FLOOR FRAMING PLAN"), "S-2": P.parse("2ND FLOOR FRAMING PLAN"),
                  "S-3": P.parse("ROOF FRAMING PLAN")}
        self.assertEqual(parsed["S-1"]["status"], "typical")
        got = P.derive_typical(parsed, fl(2, 3, 4, 5))
        self.assertEqual(got, {"S-1": fl(3, 4, 5)})
        # nothing else named, or every floor named elsewhere: not derivable
        self.assertEqual(P.derive_typical({"S-1": parsed["S-1"]}, fl(2, 3)), {"S-1": None})
        self.assertEqual(P.derive_typical({"S-1": parsed["S-1"], "S-2": P.parse("2ND-3RD FLOOR")}, fl(2, 3)), {"S-1": None})


CORPUS = {
    "008b75d9764c": "none|",
    "01db5711542f": "none|",
    "031016d0e7f1": "named|1,2,3",
    "043c373f1da1": "none|",
    "05c47dd3b72d": "none|",
    "06415ce94c6b": "named|1",
    "06e6a3cfc330": "none|",
    "079227d2e888": "named|4",
    "086b80ce87b6": "named|1",
    "086f1ecfead1": "none|",
    "08ba6f9ae97a": "named|MEZZANINE",
    "09ed9e4b021a": "none|",
    "0b4bfdd15d8b": "none|",
    "0b7af19dd8d5": "none|",
    "0b8f101330f6": "none|",
    "0c02ab36d855": "named|4",
    "0cb34eb488f3": "named|3",
    "0eabc7b12304": "none|",
    "0ebd7d17534d": "none|",
    "108339f04202": "none|",
    "10f068f38972": "none|",
    "115cb610bfdd": "none|",
    "1359aba0432c": "named|4",
    "15d058c65fc7": "named|ROOF",
    "168757ac7ce0": "none|",
    "16ecac965377": "named|4",
    "1757696f8f85": "none|",
    "17bf1834e1e5": "named|2",
    "180a62f424c8": "none|",
    "18fbc1882bb7": "none|",
    "1933d4d1d457": "named|1",
    "19fd39824b81": "none|",
    "1a201c2e90a6": "none|",
    "1ae4d2ef90ed": "none|",
    "1d66e43d8e5e": "none|",
    "1e487fee7321": "none|",
    "1ef12a9d81ce": "none|",
    "22ae779165d8": "none|",
    "235b222fbd71": "none|",
    "24ae6f82988e": "none|",
    "26442a5448f5": "named|4",
    "268d138fb970": "none|",
    "283978da4538": "named|4",
    "28eddfe62ca9": "named|4",
    "295da73fee61": "none|",
    "296ff0339f27": "none|",
    "2af1c91e8790": "named|3",
    "2b0201a0b1f8": "none|",
    "2b0e6318e0c2": "none|",
    "2d569abdbad2": "named|4",
    "2e3e11b6f5e8": "named|ROOF",
    "2e425ba38edd": "named|3",
    "2e4546e2aa3b": "none|",
    "2f58690d3709": "none|",
    "2fe3780a3891": "none|",
    "2fec4a2c7adb": "none|",
    "303894cc7948": "none|",
    "312a3580a0cc": "named|4",
    "315de3627496": "none|",
    "3245f4f6ab15": "named|1,2,3",
    "32f1ecec72b7": "named|4",
    "333c98e7786d": "none|",
    "36eac85b6bd8": "none|",
    "383d2e17af76": "none|",
    "384b0f8f0543": "none|",
    "3bb4651dc20c": "named|ROOF,MEZZANINE",
    "3bdc1a4a5a9e": "named|2",
    "3d51d895479d": "none|",
    "3e56d255c9cb": "none|",
    "3ebf43559c02": "none|",
    "3f7fe5c7d3ef": "none|",
    "3fdb6b1bbd78": "named|3",
    "403a6aa6930b": "none|",
    "41dc7e09429d": "named|1",
    "42c131e9ca98": "named|3",
    "42e5644e8d90": "none|",
    "42ee9972b841": "none|",
    "4552ded60dd3": "none|",
    "46455f534e3a": "none|",
    "4649427679ce": "named|ROOF",
    "481bd0cd3a75": "none|",
    "496ac5a055b6": "none|",
    "49c165682af9": "named|4",
    "4b81aaf7e5cd": "none|",
    "4d5e7067f92f": "none|",
    "516174a75e2d": "none|",
    "52016d940b71": "named|3",
    "52af1fe44090": "none|",
    "52e40f070706": "named|2",
    "5419e55792e2": "named|1",
    "5432d6275245": "named|5,6,7",
    "55110792055f": "named|ROOF",
    "552d32b6f6aa": "named|2",
    "5708b2e707f1": "none|",
    "581e1a1c3b6a": "named|3",
    "592f742a4394": "named|3",
    "5a013895da18": "named|1,2",
    "5a5526fd4c11": "named|BULKHEAD",
    "5ae60839446d": "none|",
    "5b335a9f38b3": "named|MEZZANINE",
    "5bd42053feb4": "named|2",
    "5d9b1487775a": "none|",
    "5ef255b6cae0": "none|",
    "5f5abfd867e9": "named|2",
    "5fd112a9c03b": "none|",
    "610c70146620": "named|ROOF",
    "611fc2a6e13c": "none|",
    "61c0ff171b96": "named|2",
    "6241b4d68cfa": "none|",
    "62fc486ae095": "none|",
    "638db13ee8dc": "named|3,4",
    "64122c648644": "none|",
    "642b273ca074": "none|",
    "65873e3574fe": "named|5,6,7",
    "66229128a65a": "none|",
    "668aba5a8cab": "other|",
    "66990c5c57bd": "none|",
    "6760a64a9ae9": "none|",
    "6760db0bed67": "named|MEZZANINE",
    "6c321bda50d3": "none|",
    "6d23a16989a8": "named|3",
    "6d8a721abeb1": "named|1",
    "71c3292399dd": "none|",
    "728d316d09a7": "none|",
    "75489987b8c6": "none|",
    "7552301baba3": "named|1",
    "7869def1dc54": "none|",
    "78a111f76020": "none|",
    "78ddcf80a6d6": "none|",
    "793fdd36b6f0": "none|",
    "799fda17654c": "none|",
    "79efa1487017": "none|",
    "7b1e91580114": "named|7",
    "7b90c3124710": "named|ROOF,BULKHEAD",
    "7bfda3b678fb": "none|",
    "7ce2c69d0767": "named|MEZZANINE",
    "7f145ac96873": "unparsed|",
    "7f54450727df": "named|ROOF",
    "80040f216ff8": "other|",
    "800b6145d443": "named|1",
    "82961bd0c5c6": "none|",
    "83e778554fee": "none|",
    "843078ea1711": "none|",
    "846f19b4da51": "none|",
    "8768940d81ac": "none|",
    "877a1d70edc4": "named|1",
    "87fb511b6451": "none|",
    "898d5222c8e1": "other|",
    "89f8d673bde0": "named|5,6,7",
    "8a12536e5ad3": "none|",
    "8a32d158490e": "none|",
    "8a7a57b3dadb": "none|",
    "8a972f05de14": "none|",
    "8a9894ccbeb5": "none|",
    "8abf6416aeb3": "named|ROOF,BULKHEAD",
    "8c7b28f83d97": "named|2",
    "8d1d6ab62c4a": "named|1,2,3",
    "8ddb8fed6942": "none|",
    "8ef3bcac2fa1": "none|",
    "8f3db8a2eadb": "none|",
    "8fca39289e9e": "none|",
    "8ff43bf22775": "none|",
    "9026eb554f21": "named|1",
    "90ad11338150": "none|",
    "9120423983b0": "none|",
    "920e6bcf8600": "none|",
    "928f3128f75c": "named|5,6,7",
    "92c79e05ac9d": "none|",
    "99f725911a76": "none|",
    "9a15cbc471f2": "none|",
    "9a9f9c3be962": "none|",
    "9ade2682d140": "named|1",
    "9afdf27d157e": "named|4",
    "9da5cb2d1598": "none|",
    "a0aa8481fd22": "named|4",
    "a20e3a826733": "none|",
    "a22e4a42644f": "named|2,3",
    "a37f66a42336": "none|",
    "a5678ee4acbf": "named|6",
    "a57265e48a50": "named|MEZZANINE",
    "a75fd5b2b620": "named|BULKHEAD",
    "aaf983579a79": "named|2",
    "ab67ea8dfd7e": "none|",
    "ab853d5130a1": "none|",
    "ac574e5f403b": "none|",
    "ac6e1755c88f": "none|",
    "acd1a78dba63": "none|",
    "adda609f83e7": "none|",
    "ae41f444757f": "named|3",
    "af69cda5c0ff": "none|",
    "afb5d602208e": "none|",
    "b0c641dba46f": "none|",
    "b23ee53b30f6": "none|",
    "b2ee3c7e7317": "none|",
    "b4558dde7f90": "none|",
    "b61d5d2274cf": "none|",
    "b80ac59a5946": "none|",
    "bb7733847014": "named|4",
    "bc8b0c586a26": "none|",
    "bcdfc9ecd73f": "none|",
    "c1c561dc1a5d": "named|2",
    "c203fa36e450": "none|",
    "c52abd7bbb79": "none|",
    "c703cc7f0bc4": "none|",
    "c8b0048fa00a": "named|2",
    "cb7d19ba0bca": "none|",
    "ccc170516eaa": "named|ROOF",
    "cde172207bcb": "named|4",
    "ce6f6ce461c2": "none|",
    "d0274daf7df1": "none|",
    "d0626be9bb95": "named|3",
    "d33fc2912609": "none|",
    "d491c541d314": "none|",
    "d5d1df0134d1": "none|",
    "d97a2c775869": "none|",
    "db3974b59b3d": "none|",
    "dbf24aface76": "none|",
    "dd175f87a0f7": "none|",
    "de8bc97fe4ee": "none|",
    "dfda98d7a6ce": "named|BULKHEAD,ELEVATOR_BULKHEAD",
    "e0c2b0703c0c": "named|2",
    "e105715aa952": "none|",
    "e11e8224d3e8": "none|",
    "e144960b8c0b": "none|",
    "e1fbfc4c0d6f": "none|",
    "e3f19288dd31": "none|",
    "e48d24ceb774": "none|",
    "e57dc046f6b6": "named|ROOF",
    "e663d58bcdc3": "none|",
    "e66428f72906": "none|",
    "e69fc18a6972": "none|",
    "e8ccef1d62d4": "none|",
    "e959730faa80": "none|",
    "ebb514b719f1": "none|",
    "ebb8ac3e5953": "none|",
    "ecb81c2cfc5f": "none|",
    "edd8b5785cdc": "named|3",
    "f17bb017c622": "none|",
    "f23b02dcd50e": "none|",
    "f267b51fd84f": "named|MEZZANINE",
    "f282c59354aa": "named|ROOF",
    "f406d916644f": "named|4",
    "f452f5630611": "none|",
    "f4568be137d1": "named|4,BULKHEAD",
    "f54a1630242b": "named|4",
    "f787d5e3577e": "named|ROOF",
    "f80c95228bf7": "named|ROOF",
    "f82cfff66ae3": "named|5,6,7",
    "f99aeff44e83": "none|",
    "fe8574dd7ec5": "named|5,6,7",
    "ff87666b4435": "none|",
}


class RealTitles(unittest.TestCase):
    """251 sheet titles from three real projects (architect, structural, MEP): the reading of each was checked by hand."""

    def test_every_real_title_reads_as_checked(self):
        # the titles themselves are not committed: titles live in the project dumps, which the test reads when they exist
        import json
        import os
        d = os.environ.get("PLAN_TITLE_DUMPS", "C:/Users/asddd/bv-worktrees/ship/heldout_pdfs/dump")
        files = sorted(Path(d).glob("*.json")) if Path(d).is_dir() else []
        if not files:
            self.skipTest("no project dumps here")
        seen = {}
        from bson import json_util
        for f in files:
            try:
                doc = json_util.loads(f.read_text(encoding="utf8"))
            except Exception:
                continue
            for p in (doc.get("document_page_index") or []) if isinstance(doc, dict) else []:
                t = p.get("sheet_title")
                if t and len(t) <= 120:
                    seen[hashlib.sha1(re.sub(r"\s+", " ", t.upper()).strip().encode()).hexdigest()[:12]] = t
        bad = []
        hit = 0
        for h, t in seen.items():
            if h in CORPUS:
                hit += 1
                p = P.parse(t)
                got = p["status"] + "|" + ",".join(x.replace("FLOOR_", "") for x in p["tokens"])
                if got != CORPUS[h]:
                    bad.append((h, got, CORPUS[h]))
        self.assertGreater(hit, 100)
        self.assertEqual(bad, [])

    def test_the_corpus_has_every_shape_we_checked(self):
        self.assertGreater(len(CORPUS), 240)
        kinds = {v.split("|")[0] for v in CORPUS.values()}
        self.assertTrue({"named", "other", "none", "unparsed"} <= kinds, kinds)


ORDS = {1: "1ST", 2: "2ND", 3: "3RD", 4: "4TH", 5: "5TH", 6: "6TH", 7: "7TH", 8: "8TH", 9: "9TH", 10: "10TH", 11: "11TH", 12: "12TH"}
WORDS = {1: "FIRST", 2: "SECOND", 3: "THIRD", 4: "FOURTH", 5: "FIFTH", 6: "SIXTH"}
FLOORW = ["FLOOR"]
FLOORW_DELETED = ["FLR", "FLR.", "FL.", "FL"]       # no witness in the corpus: unparsed
NOUNS = ["BUILDING", "TOWER", "PHASE", "AREA", "UNIT", "WING", "BLDG", "S-1", "SK-2", "A-301.00"]
SUFFIX = ["FRAMING PLAN", "PLAN", "SLAB PLAN", "- PART A", "STRUCTURAL PLAN"]


class Grammar(unittest.TestCase):
    def test_prefix_noun_numbers_are_never_floors(self):
        n = 0
        for noun, k, sep, a, fw, suf in itertools.product(NOUNS, (1, 2, 3, 9), (" - ", "-", " "), (4, 6, 8), FLOORW, SUFFIX):
            title = f"{noun} {k}{sep}{ORDS[a]} {fw} {suf}" if not noun[0] in "SA" or "-" not in noun else f"{noun}{sep}{ORDS[a]} {fw} {suf}"
            if suf == "- PART A":
                self.assertEqual(P.parse(title)["status"], "unparsed", title)        # PART is only "PART n OF m"
            elif noun in ("S-1", "SK-2", "A-301.00"):
                self.assertEqual(P.parse(title)["status"], "unparsed", title)      # a sheet number in a title has no witness: deleted
            else:
                self.assertEqual(P.parse(title)["status"], "unparsed", title)      # BUILDING/TOWER/PHASE/AREA/UNIT/WING/BLDG: not vocabulary
            n += 1
        self.assertGreater(n, 1000)

    def test_ranges_are_inclusive_with_the_floor_word_on_either_or_both_ends(self):
        n = 0
        for a, b, sep, fw, both in itertools.product(range(1, 8), range(1, 12), (" - ", "-", " TO ", " THRU ", " THROUGH "), FLOORW, (0, 1, 2)):
            if b <= a:
                continue
            first = f"{ORDS[a]} {fw}" if both == 2 else ORDS[a]
            second = f"{ORDS[b]} {fw}" if both else f"{ORDS[b]} {fw}"
            title = f"{first}{sep}{second} FRAMING PLAN"
            self.assertEqual(tok(title), fl(*range(a, b + 1)), title)
            n += 1
        self.assertGreater(n, 500)

    def test_a_backwards_range_names_nothing_and_says_so(self):
        for a, b in itertools.permutations(range(2, 8), 2):
            if a > b:
                p = P.parse(f"{ORDS[a]}-{ORDS[b]} FLOOR FRAMING PLAN")
                self.assertEqual((p["status"], p["tokens"]), ("unparsed", []))

    def test_lists_name_exactly_the_floors_listed_in_any_separator_and_order(self):
        for combo in itertools.combinations(range(1, 9), 3):
            for sep in (", ", " & ", " AND ", "/", ", & ", ", AND "):
                title = sep.join(ORDS[c] for c in combo) + " FLOOR FRAMING PLAN"
                self.assertEqual(tok(title), fl(*combo), title)
            # word ordinals
        for a, b in itertools.combinations(range(1, 7), 2):
            self.assertEqual(tok(f"{WORDS[a]} & {WORDS[b]} FLOOR FRAMING PLAN"), fl(a, b))

    def test_floor_word_first_takes_one_plain_number_and_never_a_noun_number(self):
        for a, b in itertools.combinations(range(2, 10), 2):
            for fw in ("LEVEL", "FLOOR"):
                self.assertEqual(tok(f"{fw} {a} FRAMING PLAN"), (lv if fw == "LEVEL" else fl)(a), (fw, a))
                for bad in (f"{fw} {a}-{b} FRAMING PLAN", f"{fw} {a} & {b} FRAMING PLAN", f"{fw}S {a}-{b} FRAMING PLAN", f"{fw} {a} & ROOF",
                            f"BUILDING 2 - {fw} {a}-{b} FRAMING PLAN"):
                    self.assertEqual(P.parse(bad)["status"], "unparsed", bad)   # a range or list of bare numbers has no witness
            for fw in ("LVL", "FL", "FLR"):
                self.assertEqual(P.parse(f"{fw} {a} FRAMING PLAN")["status"], "unparsed", (fw, a))

    def test_deleted_floor_abbreviations_are_unparsed(self):
        for a, fw in itertools.product(range(1, 9), FLOORW_DELETED):
            self.assertEqual(P.parse(f"{ORDS[a]} {fw} FRAMING PLAN")["status"], "unparsed", (a, fw))

    def test_similar_clauses_are_deleted(self):
        for a, b, c, w in itertools.product(range(1, 4), range(4, 7), range(6, 9), ("SIMILAR", "SIM.", "SIM", "TYP.", "TYPICAL")):
            for t in (f"{ORDS[a]} FLOOR ({ORDS[b]}-{ORDS[c]} {w}) FRAMING PLAN", f"{ORDS[a]} FLOOR ({ORDS[b]} {w}) FRAMING PLAN"):
                self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_roof_qualifiers_in_both_directions(self):
        describing = ["STRUCTURAL", "PARTIAL", "MAIN"]
        own = ["BULKHEAD", "LOW", "UPPER", "MECH", "MECHANICAL", "PENTHOUSE", "ELEVATOR", "STAIR", "SETBACK", "PH"]
        for q in describing:
            self.assertEqual(tok(f"{q} ROOF FRAMING PLAN"), ["ROOF"], q)
        for q in ("TYPICAL", "TYP."):
            self.assertEqual(P.parse(f"{q} ROOF FRAMING PLAN")["status"], "unparsed", q)    # TYPICAL needs two or more named floors
        self.assertEqual(P.parse("FRAMING PLAN AT ROOF")["status"], "unparsed")      # AT ROOF has no witness
        for q in own:
            t = tok(f"{q} ROOF FRAMING PLAN")
            self.assertNotIn("ROOF", set(t), q)
            self.assertEqual(t, ["BULKHEAD"] if q == "BULKHEAD" else [], q)
        for after in ("TERRACE", "PENTHOUSE"):
            self.assertNotIn("ROOF", set(tok(f"ROOF {after} FRAMING PLAN")), after)
        # a qualifier on either side of a roof in a list leaves the plain roof alone
        self.assertEqual(tok("LOW ROOF & ROOF FRAMING PLAN"), ["ROOF"])
        self.assertEqual(tok("ROOF & LOW ROOF FRAMING PLAN"), ["ROOF"])

    def test_the_output_order_is_floors_then_roof_then_bulkhead(self):
        self.assertEqual(tok("BULKHEAD, ROOF & 3RD-4TH FLOOR FRAMING PLAN"), fl(3, 4) + ["ROOF", "BULKHEAD"])

    def test_case_spacing_and_dash_style_do_not_matter(self):
        self.assertEqual(tok("  3rd  \u2013 5th   floor  framing plan "), fl(3, 4, 5))
        self.assertEqual(tok("3RD\u20145TH FLOOR"), fl(3, 4, 5))


class FourBulkheadLevels(unittest.TestCase):
    """BULKHEAD, ELEVATOR BULKHEAD, STAIR BULKHEAD and TOP OF BULKHEAD are four levels: two plans of different ones never compete."""

    FOUR = {"BULKHEAD FRAMING PLAN": "BULKHEAD", "ELEVATOR BULKHEAD FRAMING PLAN": "ELEVATOR_BULKHEAD",
            "STAIR BULKHEAD FRAMING PLAN": "STAIR_BULKHEAD", "TOP OF BULKHEAD FLOOR PLAN": "BULKHEAD_TOP"}

    def test_each_is_its_own_level_for_every_reader(self):
        from lib import plan_sheet_roles as roles
        for title, token in self.FOUR.items():
            self.assertEqual(P.parse(title)["tokens"], [token], title)
            self.assertEqual(roles.title_levels(title), [token.lower()], title)
        for a in self.FOUR.values():
            for b in self.FOUR.values():
                self.assertEqual(P.same_floor(a, b)[0] == "same", a == b, (a, b))

    def test_fuzzed_spellings_never_cross(self):
        import random
        rng = random.Random(7)
        for _ in range(2000):
            word, token = rng.choice((("ELEVATOR", "ELEVATOR_BULKHEAD"), ("ELEV.", "ELEVATOR_BULKHEAD"), ("ELEV", "ELEVATOR_BULKHEAD"),
                                      ("STAIR", "STAIR_BULKHEAD"), ("", "BULKHEAD")))
            title = f"{rng.choice(('', 'PROPOSED '))}{word} BULKHEAD {rng.choice(('', 'ROOF '))}{rng.choice(('', 'FRAMING ', 'FLOOR '))}PLAN"
            got = P.parse(" ".join(title.split()))
            if got["status"] == "named":
                self.assertEqual(got["tokens"], [token], title)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------------------------------------------------------
# Round 19: safe by design. EVERY NUMBER IS EXPLAINED: a title is "named" only if each number in it is a floor in the grammar or
# a recognised non-floor form. A wrong floor set is impossible; "unparsed -> ask with the picture" is always acceptable.
# ---------------------------------------------------------------------------------------------------------------------------
import random  # noqa: E402

#: title -> the floors it names (exactly): a number that is not a floor never joins the set
EXPLAINED = [
    
    ("LEVEL 1 - 2 OF 2", lv(1)), ("3RD FLOOR 1 OF 2", fl(3)), ("3 BEDROOM 2ND FLOOR", fl(2)), ("2ND FLOOR 6\" SLAB", fl(2)), ("8 IN SLAB 2ND FLOOR", fl(2)),
    
    
    ("3RD TO 7TH FLOOR", fl(3, 4, 5, 6, 7)), ]
#: a number nothing in the grammar explains, or an explained form that could also be a floor list: never a floor set
NEVER_A_SET = [
    "3RD FLOOR 2", "LEVEL 2 - 4 1/2\" TOPPING", "FLOOR 2 & 3 1/2\" SLAB", "LEVEL 2 - 8 IN SLAB", "LEVEL 3 - 12\" SLAB",
    "LEVEL 2A", "LEVEL 2.5", "FLOOR 1 1/2", "1-1/2 FLOOR", "FLOOR 1/2", "2F", "STREET LEVEL", "ROOF 2", "LEVEL 3 UNIT 2",
    "FLOOR 3-STORY", "FLOOR 1A", "FLOOR 2 - 4 HR", "LEVEL 2, 3 HR", "SECOND FLOOR - 3 HOUR", "LEVEL 3 UNIT 2",
]
UNPARSED_19 = [
    # a range that ends at a level the parser does not number: the levels between are not ours to list
    "GROUND - 3RD FLOORS", "CELLAR THRU 3RD FLOOR", "MEZZANINE - 3RD FLOOR", "1ST FLOOR TO MEZZANINE", "BASEMENT - 2ND FLOOR",
    "B1 TO 3RD FLOOR",
    # ordinal words past FIFTEENTH are compounds, never the last word
    "TWENTY-FIRST FLOOR 2",
    # a roof with an own-level word anywhere in its clause, before or after
    "ROOF (LOW)", "ROOF - UPPER", "ROOF - LOW", "UPPER LEVEL ROOF", "1ST FLOOR ROOF", "2ND FLOOR / 1ST FLOOR ROOF",
    "3RD FLOOR (TYPICAL FOR 4-7)", "LEVEL 3 ROOF", "2FL",
]
UNREADABLE_BUT_CERTAIN = [
    
    ("NINETY-NINTH FLOOR", None),
    
    
    ("LEVEL.2", lv(2)),
    
    
]
#: levels of their own: named, each with its own token, never a numbered floor
OWN_LEVELS = [
    ("MEZZ.", ["MEZZANINE"]), ("MEZZANINE LEVEL", ["MEZZANINE"]), ("MEZZANINE PLAN", ["MEZZANINE"]),
    
    
    
    ("2ND FLOOR / MEZZANINE", fl(2) + ["MEZZANINE"]),
]


class SafeByDesign(unittest.TestCase):
    def test_every_number_is_explained(self):
        bad = [(t, tok(t)) for t, want in EXPLAINED if tok(t) != want]
        self.assertEqual(bad, [])

    def test_an_unexplained_number_is_unparsed_never_a_set(self):
        for t in NEVER_A_SET:
            p = P.parse(t)
            self.assertIn(p["status"], ("unparsed", "none"), t)
            self.assertEqual(p["tokens"], [], t)
        for t in NEVER_A_SET[:-1]:
            if t not in ("2F",):
                self.assertNotEqual(P.parse(t)["status"], "named", t)

    def test_a_range_through_a_level_it_does_not_number_is_unparsed(self):
        for t in UNPARSED_19:
            p = P.parse(t)
            self.assertEqual((p["status"], p["tokens"]), ("unparsed", []), t)

    def test_ordinal_words_compounds_and_level_forms(self):
        bad = [(t, tok(t), want) for t, want in UNREADABLE_BUT_CERTAIN if want is not None and tok(t) != want]
        self.assertEqual(bad, [])
        # written numbers 1 to 99 are one number, never the last word's (ruled 2026-12-23)
        self.assertEqual(P.parse("NINETY-NINTH FLOOR")["tokens"], ["FLOOR_99"])
        for t, n in (("TWENTY-FIRST FLOOR", 21), ("THIRTY-SECOND FLOOR PLAN", 32), ("SIXTEENTH FLOOR", 16),
                     ("TWENTIETH FLOOR PLAN", 20)):
            self.assertEqual(P.parse(t)["tokens"], [f"FLOOR_{n}"], t)

    def test_a_floors_ceiling_names_no_slab(self):
        for t in ("2ND FLOOR CEILING PLAN", "2ND FLOOR REFLECTED CEILING PLAN", "FIRST FLOOR CEILING"):
            self.assertEqual(P.parse(t)["tokens"], [], t)
        self.assertEqual(tok("2ND FLOOR (1ST FLOOR CEILING)"), [])      # a ceiling anywhere: not a slab plan

    def test_levels_of_their_own_are_named_with_their_own_token(self):
        bad = [(t, tok(t), want) for t, want in OWN_LEVELS if tok(t) != want]
        self.assertEqual(bad, [])
        for t, _ in OWN_LEVELS:
            self.assertEqual(P.parse(t)["status"], "named", t)

    def test_a_sheet_pairs_with_the_plan_of_the_same_level_through_the_parser(self):
        """a structural MEZZANINE framing plan and the architect's MEZZANINE plan name the same level token, so a caller can
        pair like with like instead of a hand-written label"""
        structural = tok("MEZZANINE FRAMING PLAN")
        architect = tok("MEZZANINE PLAN")
        self.assertTrue(structural and structural == architect)
        self.assertEqual(tok("MEZZANINE FLOOR FRAMING PLAN"), tok("MEZZ. PLAN"))
        self.assertNotEqual(tok("MEZZANINE PLAN"), tok("2ND FLOOR PLAN"))

    def test_the_typical_derivation_is_a_proposal_that_counts_only_plans(self):
        parsed = {"a": P.parse("2ND FLOOR FRAMING PLAN"), "b": P.parse("TYPICAL FLOOR FRAMING PLAN"),
                  "c": P.parse("7TH FLOOR FRAMING PLAN"), "d": P.parse("STAIR SECTIONS - 1ST TO 3RD FLOOR")}
        storeys = fl(2, 3, 4, 5, 6, 7)
        parsed["d"] = P.parse("1ST TO 3RD FLOOR")           # a clean title that is NOT a plan sheet (a section): only a and c count
        got = P.derive_typical(parsed, storeys, counts={"a", "c"})
        self.assertEqual(got, {"b": fl(3, 4, 5, 6)})
        # with the section counted the proposal would wrongly drop floors 3
        wrong = P.derive_typical(parsed, storeys)
        self.assertNotEqual(wrong, got)
        self.assertEqual(P.sheet_role("STAIR SECTIONS - 1ST TO 3RD FLOOR"), "section")
        self.assertEqual(P.sheet_role("2ND FLOOR FRAMING PLAN & DETAILS"), "plan")
        self.assertEqual(P.sheet_role("LEVEL 3 PLAN"), "plan")
        self.assertEqual(P.sheet_role("4TH FLOOR FRAMING PLAN, NOTES & SCHEDULES"), "plan")
        self.assertEqual(P.sheet_role("COLUMN SCHEDULE"), "schedule")

    def test_the_invariant_holds_over_random_titles(self):
        """a title built from a floor phrase of a KNOWN set plus distractor numbers reads as exactly that set or unparsed, never
        any other set"""
        rng = random.Random()
        rng.seed(int(__import__('os').environ.get('TITLE_SEED', '1141')))
        phrases = [("{o} FLOOR", 1), ("FLOOR {n}", 1), ("{o}-{o2} FLOOR", 2), ("LEVELS {n}-{n2}", 2), ("{o} & {o2} FLOORS", 2),
                   ("L{n}", 1), ("{o} FLOOR FRAMING PLAN", 1)]
        distract = ["3-7-24", "12/15/2024", "2 HR", "3 HOUR", "4 1/2\"", "8 IN", "10'-0\"", "1 OF 2", "PART 1", "3 BEDROOM", "S-102",
                    "A2", "2A", "2.5", "EL. 45.5", "SCALE 1/8\"=1'-0\"", "2", "7", "12"]
        sep = [" ", " - ", ", ", " & "]
        checked = 0
        for _ in range(3000):
            tpl, k = rng.choice(phrases)
            n = rng.randint(2, 9)
            n2 = n + rng.randint(1, 3)
            o = f"{n}{'ST' if n == 1 else 'ND' if n == 2 else 'RD' if n == 3 else 'TH'}"
            o2 = f"{n2}TH"
            phrase = tpl.format(n=n, n2=n2, o=o, o2=o2)
            want = set(range(n, n2 + 1)) if ("-" in tpl) else ({n, n2} if "&" in tpl else {n})
            d = rng.choice(distract)
            if d.isdigit():            # "FLOOR 8 & 7" IS a list: a bare number is only a distractor when nothing lists it
                sep_use = [" "]
            else:
                sep_use = sep
            title = rng.choice([phrase + rng.choice(sep_use) + d, d + rng.choice(sep_use) + phrase, phrase])
            p = P.parse(title)
            if p["status"] == "named":
                got = {int(x.split("_")[1]) for x in p["tokens"] if x.startswith("FLOOR_")}
                self.assertEqual(got, want, title)
                checked += 1
            else:
                self.assertEqual(p["tokens"], [], title)
        self.assertGreater(checked, 500)


# ---------------------------------------------------------------------------------------------------------------------------
# Round 20: a CLOSED VOCABULARY. A title is named only if every word in it is vocabulary; any other word may change what a
# number means ("EXCEPT 5TH", "SEE 2ND", "SIMILAR TO 5TH", "ROOF OVER 2ND FLOOR"), so the title is unparsed.
# ---------------------------------------------------------------------------------------------------------------------------
REVIEW_UNPARSED = [
    "3RD FLOOR FRAMING PLAN - EXCEPT 5TH", "TYPICAL FLOOR FRAMING PLAN (EXCEPT 5TH FLOOR)", "SEE 2ND FLOOR FRAMING PLAN",
    "3RD FLOOR FRAMING PLAN - SEE 5TH FLOOR", "3RD FLOOR FRAMING PLAN - SIMILAR TO 5TH", "3RD FLOOR FRAMING PLAN (SIM. TO LEVEL 5)",
    "3RD FLOOR FRAMING PLAN - OPP. HAND OF 5TH", "3RD FLOOR FRAMING PLAN AT 2ND", "ROOF OVER 2ND FLOOR", "ROOF LEVEL 2", "ROOF ABOVE 2ND FLOOR",
    "2ND CELLAR", "CELLAR LEVEL 2", "PENTHOUSE LEVEL 2", "1ST MEZZANINE", "2ND FLOOR MEZZANINE", "MEZZANINE 2ND FLOOR",
    "PARKING PLAN - 4 LEVELS", "4 LEVELS", "TYPE B1 FRAMING PLAN", "GRID B-2 FRAMING PLAN", "AREA L2 FRAMING PLAN", "3RD FLOOR FRAMING PLAN B1",
    "3RD FLOOR PLAN - L2", "B1 & P2 FRAMING", "3RD FLOOR FRAMING PLAN # 4TH", "3RD FLOOR FRAMING PLAN * 4TH", "UNIT 3 - 4TH FLOOR PLAN",
    "2ND FLOOR FRAMING PLAN SCALE", "2ND FLOOR FRAMING PLAN MIRROR OF 5TH", "3RD FLOOR FRAMING PLAN FOR 5TH",
    "LEVEL 02 - BAY 3RD", "LEVEL 3 UNIT 4TH",
]
REVIEW_NAMED = [
    ("3RD FLOOR STRUCTURAL", fl(3)), 
    
    ("MEZZANINE", ["MEZZANINE"]), ("PLUMBING - 2ND FLOOR PLAN", fl(2)),
]
REVIEW_ROLES = [("3RD FLOOR STRUCTURAL", "plan"), ("LEVEL 3 REINFORCING", "plan"), ("LEVEL 3 PT LAYOUT", "plan"), ("2ND FLR FRMG PLN", "plan"),
                ("LEVEL 3 DETAILS", "detail"), ("2ND FLOOR SECTIONS", "section"), ("3RD FLOOR FRAMING PLAN & DETAILS", "plan"),
                ("GENERAL NOTES", "notes"), ("LEVEL 3 UNITS 4", "unsure"), ("COVER SHEET", "other")]


class ClosedVocabulary(unittest.TestCase):
    def test_every_review_title_with_an_unlisted_word_or_character_is_unparsed(self):
        bad = [(t, P.parse(t)["status"], P.parse(t)["tokens"]) for t in REVIEW_UNPARSED if P.parse(t)["status"] == "named"]
        self.assertEqual(bad, [])

    def test_the_readable_review_titles_still_read_exactly(self):
        bad = [(t, tok(t), want) for t, want in REVIEW_NAMED if tok(t) != want]
        self.assertEqual(bad, [])

    def test_the_vocabulary_is_listed_in_the_module(self):
        for w in ("FRAMING", "PLAN", "STRUCTURAL", "SLAB", "FOUNDATION", "PARTIAL", "OVERALL", "ENLARGED", "TYPICAL", "TYP", "NEW",
                  "PROPOSED", "EXISTING"):
            self.assertIn(w, P.VOCABULARY)
        for w in ("EXCEPT", "SEE", "ABOVE", "OVER", "BELOW", "AS", "OF", "HAND", "MIRROR", "AREA", "ZONE", "GRID", "TYPE", "UNIT", "APT",
                  "CORE", "HOUSE", "PARKING", "GARAGE", "AT", "PART"):
            self.assertNotIn(w, P.VOCABULARY)

    def test_the_role_rule(self):
        bad = [(t, P.sheet_role(t), want) for t, want in REVIEW_ROLES if P.sheet_role(t) != want]
        self.assertEqual(bad, [])

    def test_bad_input_never_raises(self):
        for bad in (None, 3, b"x", {"a": 1}, ""):
            P.parse(bad)
            P.sheet_role(bad)

    def test_fuzz_100k_titles_are_the_exact_intended_set_or_unparsed(self):
        """Titles built from floor phrases of a KNOWN set, with random words (vocabulary and not) added at the phrase's edges and
        between two phrases: named means the exact intended set (plus own levels listed in the phrase), never any other set."""
        rng = random.Random(int(__import__("os").environ.get("TITLE_SEED", "20261222")))
        phrases = [("3RD FLOOR", fl(3)), ("LEVEL 3", lv(3)), ("5TH-7TH FLOOR", fl(5, 6, 7)), ("ROOF", ["ROOF"]),
                   ("SECOND FLOOR", fl(2)), ("12TH FLOOR", fl(12)), ("L4", fl(4)), ("LEVEL 02", lv(2)), ("2ND, 3RD & 4TH FLOORS", fl(2, 3, 4)),
                   ("CELLAR", ["CELLAR"]), ("MEZZANINE", ["MEZZANINE"]), ("LEVEL B1", ["BASEMENT_1"]), ("ROOF & BULKHEAD", ["ROOF", "BULKHEAD"]),
                   ("FLOOR 4-6", fl(4, 5, 6)), ("TYPICAL 3RD-5TH FLOOR", fl(3, 4, 5))]
        vocab = sorted(P.VOCABULARY - {"PT"} - P.OWN_LEVEL)
        english = ("EXCEPT SEE ABOVE OVER BELOW AS OF HAND MIRROR AREA ZONE GRID TYPE UNIT APT CORE HOUSE PARKING GARAGE UNDER BETWEEN FROM "
                   "MATCH OPP OPPOSITE SAME LIKE UNLESS WITH WITHOUT FOR BY IN ON OR NOT NO ONLY ALL EACH BOTH EITHER NEITHER ALSO THEN THAN "
                   "WALL COLUMN BEAM GIRDER JOIST DECK TOPPING STAIR ELEVATOR SHAFT CORE LOBBY TOWER BUILDING BLDG WING ANNEX PHASE STAGE "
                   "SECTION DETAIL DETAILS SCHEDULE NOTES LEGEND KEY INDEX DIAGRAM RISER ELEVATION REV REVISION ISSUE ADDENDUM BULLETIN "
                   "SHEET PAGE SET DRAWING DWG VIEW SCHEME OPTION ALT BID PACKAGE CONTRACT POUR SECTOR QUADRANT SEGMENT PARCEL SITE MODULE "
                   "NORTH SOUTH EAST WEST LEFT RIGHT UPPER LOWER LOW HIGH MAIN SUB INNER OUTER FRONT REAR SIDE TOP BOTTOM CENTER "
                   "AMENITY TERRACE BALCONY CANOPY PODIUM POOL GYM LAUNDRY STORAGE RETAIL OFFICE RESIDENTIAL COMMERCIAL TENANT SHELL "
                   "DEMO RENOVATION ADDITION ALTERATION INTERIOR EXTERIOR FACADE CURTAIN WINDOW DOOR STAIRS ESCALATOR RAMP DOCK TRUSS "
                   "CONNECTION WELD BOLT ANCHOR REBAR MESH TENDON PRESTRESSED POST TENSIONED CAST PRECAST TILT UP MASONRY CMU BRICK "
                   "STONE TIMBER WOOD LUMBER PLYWOOD OSB GLULAM CLT COMPOSITE METAL MTL DK DECKING JOISTS OPEN WEB BRIDGING BRACING "
                   "LATERAL GRAVITY SHEAR MOMENT FRAME BRACED OUTRIGGER BELT TRANSFER PODIUM CORE WALLS PIER CAISSON PILE CAP FOOTING "
                   "GRADE BEAMS RETAINING UNDERPINNING SHORING EXCAVATION SOE DEWATERING WATERPROOFING INSULATION ROOFING FLASHING "
                   "COPING PARAPET SCREEN LOUVER DUNNAGE EQUIPMENT RTU AHU CHILLER BOILER GENERATOR TANK PUMP FAN DUCT PIPING CONDUIT").split()
        words_pool = [w for w in set(english) if w not in P.VOCABULARY and w not in P.LEVEL_NOUNS and w not in P.OWN_LEVEL and w not in
                      ("ROOF", "BULKHEAD", "TO", "THRU", "THROUGH", "AND", "FLOOR", "LEVEL", "FL", "LVL", "ELEV", "MEZZ", "LOWER", "SUB", "SCALE",
                       "NTS", "SIM", "SIMILAR", "TYP", "TYPICAL", "AT", "CEILING", "PLAN", "FRAMING")]
        checked = named = 0
        for _ in range(100_000):
            (ph, want) = rng.choice(phrases)
            title = ph
            used_foreign = False
            for _k in range(rng.randint(0, 3)):
                if rng.random() < 0.5:
                    w = rng.choice(vocab)
                    if w in ("TYPICAL", "TYP", "SIMILAR", "SIM"):
                        continue
                else:
                    w = rng.choice(words_pool)
                    used_foreign = True
                pos = rng.choice(("pre", "post", "pre2", "post2"))
                if pos == "pre":
                    title = f"{w} {title}"
                elif pos == "post":
                    title = f"{title} {w}"
                elif pos == "pre2":
                    title = f"{w} - {title}"
                else:
                    title = f"{title} ({w})"
            p = P.parse(title)
            checked += 1
            if used_foreign:
                self.assertNotEqual(p["status"], "named", title)       # a word that is not vocabulary can change a number's meaning
            elif p["status"] == "named":
                named += 1
                self.assertEqual(p["tokens"], want, title)
            else:
                self.assertEqual(p["tokens"], [], title)
        self.assertGreater(named, 10_000)


# ---------------------------------------------------------------------------------------------------------------------------
# Round 21: plan-PURPOSE words (SITE, FIRE SEPARATION, LIFE SAFETY, EGRESS ...) say what a plan is for. They are vocabulary and never
# change which floors the title covers; purpose() reports them so a caller can prefer the plain floor plan.
# ---------------------------------------------------------------------------------------------------------------------------
PURPOSE_TITLES = [
    ("FIRST FLOOR & SITE PLAN", fl(1), "primary"), ("SECOND FLOOR FIRE SEPARATION PLAN", fl(2), "secondary"),
    ("LIFE SAFETY PLAN - 3RD FLOOR", fl(3), "secondary"), ("2ND FLOOR FIRE-RATED PLAN", fl(2), "secondary"),
    ("2ND FLOOR FIRE RATED PLAN", fl(2), "secondary"), ("1ST FLOOR EGRESS & ACCESSIBILITY PLAN", fl(1), "secondary"),
    ("KEY PLAN - 4TH FLOOR", fl(4), "secondary"), ("5TH FLOOR SMOKE PLAN", fl(5), "secondary"), ("6TH FLOOR OCCUPANCY PLAN", fl(6), "secondary"),
    ("3RD-5TH FLOOR LIFE SAFETY PLAN", fl(3, 4, 5), "secondary"), ("SITE PLAN", [], "secondary"),
    ("3RD FLOOR FRAMING PLAN", fl(3), "primary"), ("FLOOR 2 PLAN", fl(2), "primary"),
]


class PurposeWords(unittest.TestCase):
    def test_purpose_words_are_vocabulary_and_never_change_the_floors(self):
        bad = []
        for t, want, _ in PURPOSE_TITLES:
            p = P.parse(t)
            if want and (p["status"] != "named" or p["tokens"] != want):
                bad.append((t, p["status"], p["tokens"]))
        self.assertEqual(bad, [])

    def test_purpose_is_reported(self):
        self.assertEqual([(t, P.purpose(t)) for t, _, w in PURPOSE_TITLES if P.purpose(t) != w], [])

    def test_a_purpose_word_does_not_hide_a_foreign_word(self):
        self.assertNotEqual(P.parse("2ND FLOOR FIRE SEPARATION EXCEPT 5TH")["status"], "named")
        self.assertEqual(P.sheet_role("SECOND FLOOR FIRE SEPARATION PLAN"), "plan")

    def test_a_purpose_word_beside_a_number_is_unparsed(self):
        # "KEY 4TH", "SITE 2ND - 3RD FLOOR": the word names something numbered (a key, a site), so the number may not be a floor
        for t in ("3RD FLOOR FRAMING PLAN - KEY 4TH", "SITE 2ND - 3RD FLOOR FRAMING PLAN", "KEY 4 - 3RD FLOOR PLAN", "3RD FLOOR PLAN - SITE 4TH",
                  "LIFE SAFETY 2ND - 3RD FLOOR PLAN", "3RD FLOOR PLAN - EGRESS 5TH"):
            self.assertNotEqual(P.parse(t)["status"], "named", t)


# ---------------------------------------------------------------------------------------------------------------------------
# Round 22: a CLOSED GRAMMAR. EXACTLY ONE floor expression per title: a level, a list of levels, one range of two numbered
# floors, each optionally followed by one SIMILAR clause. Everything else (a second expression anywhere, mixed LEVEL n with
# ordinal FLOOR, doubled separators, a range with a missing end or ending at ROOF/BULKHEAD/an own level, TYPICAL beside a
# named level) is unparsed.
# ---------------------------------------------------------------------------------------------------------------------------
GRAMMAR_UNPARSED = [
    "LEVEL 2 - 3RD FLOOR", "LEVEL 2 - 3RD FLOOR FRAMING PLAN", "2ND FLOOR (LEVEL 3)", "ROOF THRU 5TH FLOOR", "8TH FLOOR TO BULKHEAD",
    "2ND -- 4TH FLOOR", "THRU 6TH FLOOR", "TO 6TH FLOOR FRAMING PLAN", "TYPICAL FLOOR & ROOF", "TYPICAL FLOOR & 3RD FLOOR", "TYPICAL UPPER FLOOR",
    "2ND FLOOR / TYPICAL FLOOR FRAMING PLAN", "3RD FLOOR - 5TH FLOOR - 7TH FLOOR",
    "2ND FLOOR (3RD FLOOR)", "FLOOR 2 & 3RD FLOOR", "2ND - - 4TH FLOOR", "2ND THRU - 4TH FLOOR", "2ND FLOOR FRAMING PLAN - 3RD FLOOR FRAMING PLAN",
    "BULKHEAD - 8TH FLOOR", "2ND FLOOR THRU CELLAR", "ROOF TO 3RD FLOOR", "2ND FLOOR (LEVEL 3 SIMILAR)", 
    "3RD FLOOR PLAN & ROOF PLAN", "REFLECTED CEILING PLAN - 3RD FLOOR", "3RD FLOOR CEILING PLAN", "CEILING 3RD FLOOR FRAMING PLAN",
    "MECHANICAL ROOF PLAN",
]
GRAMMAR_NAMED = [
    ("3RD FLOOR FRAMING PLAN", fl(3)), ("FLOOR 3 FRAMING PLAN", fl(3)), ("LEVEL 3 - FRAMING PLAN", lv(3)), ("ROOF", ["ROOF"]),
    ("2ND & 4TH FLOOR", fl(2, 4)), ("2ND FLOOR & 4TH FLOOR", fl(2, 4)),
    ("3RD-5TH FLOOR", fl(3, 4, 5)), ("3RD FLOOR THRU 5TH FLOOR", fl(3, 4, 5)), ("2ND FLOOR & ROOF", ["ROOF"] and fl(2) + ["ROOF"]),
    ("ROOF & BULKHEAD", ["ROOF", "BULKHEAD"]), ("FRAMING PLAN - 3RD FLOOR", fl(3)), ("3RD FLOOR FRAMING PLAN, SITE", fl(3)),
    
    ("TYPICAL FLOOR FRAMING PLAN", []), ("2ND FLOOR MECHANICAL PLAN", fl(2)),
    ("3RD-5TH & 7TH FLOOR", fl(3, 4, 5, 7)), ("5TH, 6TH, & 7TH FLOOR", fl(5, 6, 7)), ("1ST FLOOR AND 2ND THRU 3RD FLOOR", fl(1, 2, 3)),
]


class ClosedGrammar(unittest.TestCase):
    def test_every_review_title_is_unparsed(self):
        bad = [(t, P.parse(t)["status"], P.parse(t)["tokens"]) for t in GRAMMAR_UNPARSED if P.parse(t)["status"] in ("named",)]
        self.assertEqual(bad, [])

    def test_the_four_forms_still_read_exactly(self):
        bad = []
        for t, want in GRAMMAR_NAMED:
            p = P.parse(t)
            if want and (p["status"] != "named" or p["tokens"] != want):
                bad.append((t, p["status"], p["tokens"], want))
            if not want and p["status"] == "named":
                bad.append((t, p["status"], p["tokens"], want))
        self.assertEqual(bad, [])

    def test_a_typical_floor_with_an_unknown_word_is_not_a_typical_proposal(self):
        for t in ("TYPICAL UPPER FLOOR PLAN", "TYPICAL TOWER FLOOR FRAMING PLAN", "TYPICAL AMENITY FLOOR FRAMING PLAN"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        self.assertEqual(P.parse("TYPICAL FLOOR FRAMING PLAN")["status"], "typical")

    def test_ceiling_anywhere_is_never_a_slab_plan(self):
        for t in ("3RD FLOOR REFLECTED CEILING PLAN", "REFLECTED CEILING PLAN - 3RD FLOOR", "CEILING PLAN 3RD FLOOR", "3RD FLOOR CLG PLAN"):
            self.assertNotEqual(P.parse(t)["status"], "named", t)

    def test_mechanical_is_in_one_list_only(self):
        self.assertIn("MECHANICAL", P.VOCABULARY)
        self.assertNotIn("MECHANICAL", P.OWN_LEVEL)

    def test_a_framing_sheet_of_details_or_sections_is_not_a_plan(self):
        for t, want in (("3RD FLOOR FRAMING DETAILS", "detail"), ("FRAMING SECTIONS", "section"), ("3RD FLOOR FRAMING PLAN & DETAILS", "plan"),
                        ("3RD FLOOR FRAMING", "plan")):
            self.assertEqual(P.sheet_role(t), want, t)

    def test_fuzz_100k_valid_and_broken_titles(self):
        """VOCABULARY x ordinal forms x separators x parentheses. A title built from ONE valid floor expression reads as exactly its
        set (or is unparsed when a random vocabulary word sits inside the expression); a title with a defect injected (a second
        expression, a doubled separator, a mixed kind, a range ending at ROOF, a missing end) is never named."""
        rng = random.Random(int(__import__("os").environ.get("TITLE_SEED", "20261223")))
        voc = sorted((P.VOCABULARY - {"PT", "TYPICAL", "TYP", "SIMILAR", "SIM", "CEILING", "CLG", "CEILINGS", "REFLECTED", "SITE", "KEY"}) - P.OWN_LEVEL)
        ordw = lambda n, st: {"suf": {1: "1ST", 2: "2ND", 3: "3RD"}.get(n, f"{n}TH"),
                              "word": (["", "FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH"] + [f"{n}TH"] * 9)[n]}[st]
        floorw = ["FLOOR", "FLR", "FL.", "LEVEL", "LVL"]
        listsep = [", ", " & ", " AND ", "/", " / "]
        rangesep = ["-", " - ", " TO ", " THRU ", " THROUGH "]

        def valid():
            kind = rng.choice(["one", "ordlist", "plainlist", "range", "roof", "rooflist"])
            st = rng.choice(["suf", "word"])
            fw = rng.choice(floorw)
            a = rng.randint(1, 5)
            b = rng.randint(a + 1, 9)
            c = rng.randint(b + 1, 12)
            own = lv if fw == "LEVEL" else fl       # 5TH LEVEL is LEVEL 5 (ruled 2026-12-24): it may be floor 4, as LEVEL 5 may
            if kind == "one":
                if rng.random() < .6:
                    return f"{ordw(a, st)} {fw}", own(a)
                return f"{fw} {a}", (lv if fw == "LEVEL" else fl)(a)
            if kind == "ordlist":
                s = rng.choice(listsep)
                return f"{ordw(a, st)}{s}{ordw(b, st)}{s}{ordw(c, st)} {fw}", fl(a, b, c)
            if kind == "plainlist":
                s = rng.choice(listsep)
                return f"FLOORS {a}{s}{b}", fl(a, b)
            if kind == "range":
                s = rng.choice(rangesep)
                if rng.random() < .5:
                    return f"{ordw(a, st)}{s}{ordw(b, st)} {fw}", fl(*range(a, b + 1))
                return f"{fw} {a}{s}{b}", fl(*range(a, b + 1))
            if kind == "roof":
                return "ROOF", ["ROOF"]
            return f"{ordw(a, st)} {fw}{rng.choice(listsep)}ROOF", own(a) + ["ROOF"]

        def broken(expr):
            a = rng.randint(1, 9)
            d = rng.choice(["second", "paren", "double", "mix", "roofrange", "open", "typical"])
            if d == "second":
                return f"{expr} PLAN - {rng.choice(['ROOF', 'BULKHEAD'])}"
            if d == "paren":
                return f"{expr} ({rng.choice(['LEVEL', 'FLOOR'])} {a})"
            if d == "double":
                return f"{ordw(a, 'suf')} -- {ordw(a + 2, 'suf')} FLOOR"
            if d == "mix":
                return f"LEVEL {a} - {ordw(a + 1, 'suf')} FLOOR"
            if d == "roofrange":
                return rng.choice([f"ROOF{rng.choice(rangesep)}{ordw(a, 'suf')} FLOOR", f"{ordw(a, 'suf')} FLOOR{rng.choice(rangesep)}BULKHEAD"])
            if d == "open":
                return f"{rng.choice(['THRU', 'TO', 'THROUGH'])} {ordw(a, 'suf')} FLOOR"
            return f"TYPICAL FLOOR{rng.choice(listsep)}{rng.choice(['ROOF', ordw(a, 'suf') + ' FLOOR'])}"

        named = 0
        for _ in range(100_000):
            expr, want = valid()
            words = [rng.choice(voc) for _k in range(rng.randint(0, 3))]
            if rng.random() < .5:
                title = " ".join(words + [expr]) if rng.random() < .5 else " ".join([expr] + words)
                p = P.parse(title)
                if p["status"] == "named":
                    named += 1
                    self.assertEqual(p["tokens"], want, title)
                else:
                    self.assertEqual(p["tokens"], [], title)
            else:
                bt = broken(expr)
                title = " ".join(([rng.choice(voc)] if rng.random() < .5 else []) + [bt])
                self.assertNotEqual(P.parse(title)["status"], "named", title)
        self.assertGreater(named, 10_000)


class BulkheadQualifiers(unittest.TestCase):
    """MECHANICAL / MECH. / ELEVATOR / ELEV. / STAIR directly before BULKHEAD are part of that level: no floor, no change to the set."""

    def test_a_qualifier_directly_before_bulkhead_is_part_of_the_level(self):
        for t, want in (("ROOF & MECHANICAL BULKHEAD PLAN", ["ROOF", "BULKHEAD"]), ("MEZZANINE & MECHANICAL BULKHEAD PLAN", ["BULKHEAD", "MEZZANINE"]),
                        ("ELEVATOR BULKHEAD PLAN", ["ELEVATOR_BULKHEAD"]), ("ROOF & ELEV. BULKHEAD PLAN", ["ROOF", "ELEVATOR_BULKHEAD"]),
                        ("ROOF & MECH. BULKHEAD PLAN", ["ROOF", "BULKHEAD"]), ("ROOF & STAIR BULKHEAD PLAN", ["ROOF", "STAIR_BULKHEAD"]),
                        ("MECHANICAL BULKHEAD PLAN", ["BULKHEAD"]), ("ROOF & BULKHEAD PLAN", ["ROOF", "BULKHEAD"]),
                        ("ROOF & MECHANICAL & STAIR BULKHEAD PLAN", None)):
            p = P.parse(t)
            if want is None:
                self.assertNotEqual(p["status"], "named", t)
            else:
                self.assertEqual((p["status"], p["tokens"]), ("named", want), t)

    def test_elsewhere_the_words_behave_as_before(self):
        # a mechanical ROOF is not THE roof, and the qualifier does not carry across the list to "ROOF & BULKHEAD"
        self.assertEqual(P.parse("MECHANICAL ROOF")["status"], "other")
        self.assertEqual(P.parse("MECHANICAL ROOF & BULKHEAD")["status"], "unparsed")
        self.assertEqual(P.parse("2ND FLOOR MECHANICAL PLAN")["tokens"], fl(2))
        self.assertNotEqual(P.parse("MECHANICAL BULKHEAD - 3RD FLOOR")["status"], "named")


class SixthReview(unittest.TestCase):
    def test_f1_f2_every_similar_clause_and_every_bare_typical_word_is_unparsed(self):
        for t in ("2ND FLOOR FRAMING PLAN (4TH-6TH-8TH SIMILAR)", "2ND FLOOR (4TH-6TH & 8TH SIMILAR)", "2ND FLOOR FRAMING PLAN (4TH-6TH SIMILAR)",
                  "2ND FLOOR FRAMING PLAN (TYPICAL)", "2ND FLOOR FRAMING PLAN - TYPICAL", "FLOOR 3 TYP", "3RD FLOOR PLAN (SIM)", "2ND FLOOR (TYP.)",
                  "3RD FLOOR FRAMING PLAN SIMILAR", "3RD FLOOR FRAMING PLAN (SIMILAR)", "ROOF FRAMING PLAN - TYP.", "TYPICAL ROOF FRAMING PLAN",
                  "TYPICAL PARTIAL ROOF FRAMING PLAN", "TYP. 3RD-6TH FLR FRAMING PLAN"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        self.assertEqual(P.parse("TYPICAL FLOOR FRAMING PLAN")["status"], "typical")
        self.assertEqual(tok("TYP. 3RD-6TH FLOOR FRAMING PLAN"), fl(3, 4, 5, 6))

    def test_typical_after_two_or_more_named_floors_is_a_descriptor(self):
        self.assertEqual(tok("SPRINKLER 5TH THRU 7TH FLOOR PLAN (TYPICAL)"), fl(5, 6, 7))
        self.assertEqual(tok("2ND & 4TH FLOOR PLAN (TYP.)"), fl(2, 4))

    def test_plan_as_a_modifier_of_details_is_a_detail_sheet(self):
        for t, want in (("PLAN DETAILS", "detail"), ("TYPICAL PLAN DETAILS", "detail"), ("3RD FLOOR PLAN SECTIONS", "section"),
                        ("3RD FLOOR FRAMING PLAN & DETAILS", "plan"), ("3RD FLOOR FRAMING PLAN", "plan")):
            self.assertEqual(P.sheet_role(t), want, t)


class AreaQualifiers(unittest.TestCase):
    """A plan split by wing: NORTH/SOUTH/EAST/WEST/NE/NW/SE/SW (and the long corners) after the floor expression or the plan word
    (optionally after "-"), or before the floor word. It never changes the floor set; area(title) says the plan covers PART of the floor.
    The single letters N/S/E/W could be grid or unit labels: they count only after a "-" at the very END of the title."""

    def test_an_area_qualifier_never_changes_the_floor_set(self):
        for t, want, area in (("FIRST FLOOR PLAN - EAST", fl(1), "EAST"), ("FIRST FLOOR PLAN - WEST", fl(1), "WEST"),
                              ("2ND FLOOR FRAMING PLAN NORTHWEST", fl(2), "NORTHWEST"),
                              ("3RD-5TH FLOOR PLAN - SE", fl(3, 4, 5), "SE"), ("1ST FLOOR PLAN - E", fl(1), "E"), ("ROOF PLAN - NORTH", ["ROOF"], "NORTH"),
                              ("1ST FLOOR PLAN", fl(1), None)):
            p = P.parse(t)
            self.assertEqual((p["status"], p["tokens"]), ("named", want), t)
            self.assertEqual(P.area(t), area, t)

    def test_an_area_word_anywhere_but_the_end_is_unparsed_and_is_no_area(self):
        for t in ("1ST FLOOR EAST PLAN", "EAST 1ST FLOOR PLAN", "NORTH 2ND FLOOR FRAMING PLAN", "2ND FLOOR EAST FRAMING PLAN - SOUTH"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        self.assertIsNone(P.area("EAST 176TH STREET ELEVATION"))
        self.assertIsNone(P.area("2ND FLOOR PLAN - EAST 176TH STREET"))
        self.assertEqual(P.parse("2ND FLOOR PLAN - EAST 176TH STREET")["status"], "unparsed")

    def test_single_letters_count_only_after_a_hyphen_at_the_end(self):
        for t in ("E 1ST FLOOR PLAN", "1ST FLOOR E PLAN", "1ST FLOOR PLAN E", "1ST FLOOR PLAN - E PLAN", "1ST FLOOR PLAN - W - 2ND", "N 2ND FLOOR", "1ST FLOOR (E)"):
            self.assertNotEqual(P.parse(t)["status"], "named", t)

    def test_an_area_word_that_could_read_as_a_range_or_a_list_is_unparsed(self):
        for t in ("1ST - EAST - 3RD FLOOR PLAN", "1ST, EAST, 2ND FLOOR", "1ST EAST 2ND FLOOR", "2ND FLOOR - EAST 3RD", "1ST FLOOR - EAST - 2ND FLOOR"):
            self.assertNotEqual(P.parse(t)["status"], "named", t)

    def test_at_most_one_area_word_and_never_inside_a_list(self):
        for t in ("EAST & WEST 2ND & 3RD FLOOR", "EAST 2ND & WEST 3RD FLOOR", "1ST FLOOR PLAN - EAST & WEST", "1ST FLOOR PLAN - EAST, WEST",
                  "2ND & EAST 3RD FLOOR PLAN", "1ST FLOOR EAST PLAN - WEST", "NORTH EAST 1ST FLOOR PLAN", "2ND, 3RD FLOOR PLAN - EAST / WEST"):
            self.assertNotEqual(P.parse(t)["status"], "named", t)
        self.assertEqual(tok("1ST FLOOR PLAN - NORTHEAST"), fl(1))

    def test_the_vocabulary_lists_the_closed_set(self):
        self.assertEqual(set(P.AREA_QUALIFIERS), {"NORTH", "SOUTH", "EAST", "WEST", "N", "S", "E", "W", "NE", "NW", "SE", "SW", "NORTHEAST", "NORTHWEST",
                                                  "SOUTHEAST", "SOUTHWEST"})
        for w in P.AREA_QUALIFIERS:
            if len(w) > 1:
                self.assertIn(w, P.VOCABULARY)
            else:
                self.assertNotIn(w, P.VOCABULARY)


class OneNamingSystem(unittest.TestCase):
    """FLOOR family (FLOOR n / FL n / FLR n / 2ND FLOOR) and LEVEL family (LEVEL n / LVL n / L n): both ends of a range and every member of
    a list use ONE of them. Mixing is unparsed (LEVEL 3 may be the 2ND FLOOR)."""

    def test_mixing_the_two_families_is_never_named(self):
        for t in ("FL 1 - LEVEL 3 FRAMING PLAN", "FLOOR 2 - LEVEL 3 FRAMING PLAN", "LEVEL 1 - FL 3 FRAMING PLAN", "FL 2ND - LEVEL 3 FRAMING PLAN",
                  "FLOOR 2 & LEVEL 3 FRAMING PLAN", "LEVEL 2, FL 4 FRAMING PLAN", "2ND FLOOR - LEVEL 3 FRAMING PLAN", "LEVEL 2 - 3RD FLOOR FRAMING PLAN",
                  "LVL 2 & FLR 4 FRAMING PLAN", "L3 & 4TH FLOOR FRAMING PLAN", "LEVEL 2 - FLOOR 3 FRAMING PLAN"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_one_family_still_reads(self):
        for t, want in (("LEVEL 3 FRAMING PLAN", lv(3)), ("FLOOR 3 FRAMING PLAN", fl(3)), ("1ST - 3RD FLOOR FRAMING PLAN", fl(1, 2, 3)),
                        ("2ND FLOOR & ROOF FRAMING PLAN", fl(2) + ["ROOF"])):
            self.assertEqual(tok(t), want, t)


# ---------------------------------------------------------------------------------------------------------------------------
# Round 8: THE MINIMAL GRAMMAR. Every form the module reads has a witness among the real titles of three projects, or is a constant of
# the trade named below with its reason. A form with no witness is deleted and a title that uses it is unparsed. Total functions.
# ---------------------------------------------------------------------------------------------------------------------------
class MinimalGrammar(unittest.TestCase):
    def test_t1_a_count_in_a_typ_or_sim_clause_is_never_a_floor(self):
        for t in ("5TH FLOOR FRAMING PLAN (TYP. 4 FLOORS)", "2ND FLOOR FRAMING PLAN (3 FLOORS SIMILAR)", "3RD FLOOR FRAMING PLAN (5 TYP.)",
                  "TYP. 5 FLOORS FRAMING PLAN", "TYPICAL FLOORS (4) FRAMING PLAN", "5TH FLOOR (4 FLOORS)"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_t2_the_naming_family_sees_every_form_the_tokenizer_turns_into_a_floor(self):
        for t in ("2ND STORY - 5TH LEVEL", "2ND FLOOR - ELEVENTH LEVEL", "TWELFTH FLOOR & 14TH LEVEL", "2ND FLOOR - 5TH LEVEL", "SECOND STORY",
                  "LEVEL 2 - 3RD FLOOR", "FIFTEENTH FLOOR & LEVEL 3"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_t3_only_the_closed_set_counts_before_bulkhead_and_a_bulkhead_is_never_dropped(self):
        for t in ("LOW BULKHEAD FRAMING PLAN", "UPPER BULKHEAD & ROOF", "BULKHEAD (LOW)", "PENTHOUSE BULKHEAD", "HIGH BULKHEAD & 3RD FLOOR"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        self.assertEqual(tok("BULKHEAD & ELEVATOR BULKHEAD FRAMING PLAN"), ["BULKHEAD", "ELEVATOR_BULKHEAD"])      # a real title: two levels
        self.assertEqual(tok("ROOF & MECHANICAL BULKHEAD PLAN"), ["ROOF", "BULKHEAD"])

    def test_t4_typical_needs_two_or_more_named_floors(self):
        for t in ("TYPICAL 3RD FLOOR FRAMING PLAN", "3RD FLOOR FRAMING PLAN TYPICAL", "TYP. 3RD FLOOR", "TYPICAL ROOF FRAMING PLAN"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        self.assertEqual(tok("PROPOSED TYP.2ND/3RD FLOOR"), fl(2, 3))                            # a real title
        self.assertEqual(tok("SPRINKLER / STANDPIPE 5TH THRU 7TH FLOOR PLAN (TYPICAL)"), fl(5, 6, 7))       # a real title

    def test_t5_no_clause_on_a_roof_or_bulkhead_plan(self):
        for t in ("ROOF FRAMING PLAN (5TH SIM.)", "BULKHEAD PLAN (TYP.)", "ROOF PLAN (TYPICAL)", "ROOF & 5TH FLOOR (SIMILAR)"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_t6_the_oxford_form_with_fewer_than_two_floors_never_raises(self):
        for t in ("ROOF, & BULKHEAD FRAMING PLAN TYP.", "ROOF, & BULKHEAD PLAN - TYPICAL", "4TH FLOOR, ROOF, & BULKHEAD TYP. PLAN",
                  "MAIN ROOF, & BULKHEAD ROOF FRAMING PLAN TYPICAL", "2ND FLOOR, & ROOF FRAMING PLAN TYPICAL", "TYPICAL ROOF, & BULKHEAD"):
            p = P._parse(t)                                    # the inner function itself, not the total wrapper
            self.assertEqual(p["status"], "unparsed", t)

    def test_t7_a_title_that_names_a_level_but_cannot_be_read_is_never_none(self):
        for t in ("FLOOR II-IV FRAMING PLAN", "2 FL", "TYPICAL FLOOR PLAN (4)", "L2", "B1", "SECOND STORY", "LOWER LEVEL",
                  "LEVEL B1", "B2 FLOOR PLAN", "P1 LEVEL", "GROUND FLOOR PLAN"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        for t in ("FLOOR PLAN", "FOUNDATION PLAN", "GENERAL NOTES", "TYPICAL DETAILS"):
            self.assertEqual(P.parse(t)["status"], "none", t)

    def test_a_forms_with_no_witness_are_listed_with_their_counts_and_reasons(self):
        self.assertTrue(P.PRODUCTIONS)
        for name, (count, reason) in P.PRODUCTIONS.items():
            if count == 0:
                self.assertGreater(len(reason), 20, name)           # a kept form with no witness must say why
        for gone in ("ordinal + FL/FLR", "ordinal + LEVEL/LVL", "STORY", "FL n / FLR n / LVL n", "L n", "roman numeral", "B1/P1 label", "bare-number list",
                     "FLOOR n/m", "SIMILAR clause", "TYP clause on one floor", "date", "scale", "sheet number", "cellar/basement level"):
            self.assertNotIn(gone, P.PRODUCTIONS)

    def test_the_declared_witness_counts_are_the_measured_ones(self):
        import json
        import os
        d = os.environ.get("PLAN_TITLE_DUMPS", "C:/Users/asddd/bv-worktrees/ship/heldout_pdfs/dump")
        files = sorted(Path(d).glob("*.json")) if Path(d).is_dir() else []
        if not files:
            self.skipTest("no project dumps here")
        from bson import json_util
        titles = set()
        for f in files:
            doc = json_util.loads(f.read_text(encoding="utf8"))
            for p in ((doc.get("document_page_index") or []) if isinstance(doc, dict) else []):
                if p.get("sheet_title") and len(p["sheet_title"]) <= 120:
                    titles.add(re.sub(r"\s+", " ", p["sheet_title"].upper()).strip())
        self.assertGreater(len(titles), 240)
        bad = {}
        for name, (count, _reason) in P.PRODUCTIONS.items():
            rx = P.PRODUCTION_PATTERNS[name]
            got = sum(1 for t in titles if re.search(rx, t))
            if got != count:
                bad[name] = (got, count)
        self.assertEqual(bad, {})
        # no title of the corpus that is read as named uses a form that is not in PRODUCTIONS
        for t in titles:
            if P.parse(t)["status"] == "named":
                self.assertEqual(P.undeclared_forms(t), [], t)


class TotalFunctions(unittest.TestCase):
    def test_nothing_in_the_module_raises_on_any_title(self):
        rng = random.Random(int(__import__("os").environ.get("TITLE_SEED", "1141")))
        atoms = ["1ST", "2ND", "3RD", "10TH", "FIRST", "SECOND", "FLOOR", "FLOORS", "LEVEL", "FL", "ROOF", "BULKHEAD", "MECHANICAL", "LOW", "TYP.", "TYPICAL",
                 "SIM", "SIMILAR", "(", ")", "-", "--", "&", ",", ", &", "/", "+", ";", "AND", "TO", "THRU", "EAST", "N", "PLAN", "FRAMING", "PARTIAL", "1/2",
                 "1 OF 2", "3", "12", "99", "0", "II", "L2", "B1", "\u00e9", "\u4e2d\u6587", "\u2013", "\u2014", "\u00a7LV:", "\u00a7OK", "\u00a7LEVELW", "#", "*", "?",
                 "\"", "'", "=", "@", "...", ".", ":", "\t", "\x00", "\u202e", "TWENTY-FIRST", "MEZZ.", "PH", "B", "P", "ATTIC", "STORY"]
        funcs = (P.parse, P.tokens_of, P.purpose, P.area, P.sheet_role, P.coverage)
        for _ in range(100_000):
            title = " ".join(rng.choice(atoms) for _ in range(rng.randint(0, 9)))
            if rng.random() < 0.2:
                title = title.replace(" ", rng.choice(["", "  ", "\n", "-"]))
            for fn in funcs:
                fn(title)                                          # must not raise
        for weird in (None, 5, 3.5, b"2ND FLOOR", [], {}, "", " ", "\x00" * 50, "A" * 100_000):
            for fn in funcs:
                fn(weird)

    def test_an_internal_error_reads_as_unparsed(self):
        from unittest.mock import patch
        P._parse_cached.cache_clear()
        with patch.object(P, "_tokens", side_effect=RuntimeError("boom")):
            p = P.parse("2ND FLOOR")
            self.assertEqual((p["status"], p["unparsed"]), ("unparsed", ["internal error reading the title"]))
            self.assertEqual(P.tokens_of("2ND FLOOR"), [])
            self.assertEqual(P.coverage("2ND FLOOR")[0], "unknown")


class Coverage(unittest.TestCase):
    """coverage(title) -> (whole | partial | unknown, reason). A caller that needs a WHOLE floor refuses partial and unknown."""

    def test_partial_forms(self):
        for t in ("PARTIAL SECOND FLOOR PLAN", "2ND FLOOR PLAN (PARTIAL)", "SECOND FLOOR PLAN (1 OF 2)", "ENLARGED 2ND FLOOR PLAN", "2ND FLOOR PLAN - PART 1 OF 2",
                  "2ND FLOOR PLAN - EAST", "1ST FLOOR PLAN - NORTHWEST", "2ND FLOOR PLAN PART A", "2ND FLOOR PLAN 1 OF 2", "ENLARGED PARTIAL 3RD FLOOR PLAN"):
            v, why = P.coverage(t)
            self.assertEqual(v, "partial", (t, v, why))
            self.assertTrue(why)

    def test_unknown_forms(self):
        for t in ("SECOND FLOOR PLAN 1/2", "2ND FLOOR PLAN PART", "FOUNDATION PLAN", "TYPICAL FLOOR PLAN",
                  "REFLECTED CEILING PLAN"):
            v, why = P.coverage(t)
            self.assertEqual(v, "unknown", (t, v, why))
            self.assertTrue(why)
        self.assertEqual(P.coverage("2ND FLOOR KITCHEN PLAN")[0], "partial")      # one room of its floor: said so, in every trade

    def test_whole_forms(self):
        # the last three hold words the closed parser has no meaning for: they hide no clean floor (one grammar, ruling 1c)
        for t in ("2ND FLOOR FRAMING PLAN", "SECOND FLOOR PLAN", "3RD-5TH FLOOR PLAN", "ROOF FRAMING PLAN", "1ST FLOOR - FIRE ALARM PLAN",
                  "2ND FLOOR PLAN (TYP.)", "2ND FLOOR FRAMING PLAN SEE SHEET S-2", "2ND FLOOR STEEL FRAMING PLAN"):
            self.assertEqual(P.coverage(t), ("whole", "names its floors and nothing that limits them"), t)

    def test_a_trailing_n_over_m_is_never_a_list_of_floors(self):
        for t in ("SECOND FLOOR PLAN 1/2", "2ND FLOOR PLAN 2/3", "3RD FLOOR FRAMING PLAN 1/4"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
            self.assertEqual(P.coverage(t)[0], "unknown", t)

    def test_a_whole_floor_holds_no_word_of_a_part(self):
        rng = random.Random(7)
        words = ["2ND", "FLOOR", "PLAN", "PARTIAL", "EAST", "(1 OF 2)", "ENLARGED", "-", "&", "3RD", "ROOF", "TYP.", "SIM.", "1/2", "PART", "A"]
        for _ in range(20_000):
            t = " ".join(rng.choice(words) for _ in range(rng.randint(1, 7)))
            v, _why = P.coverage(t)
            if v == "whole":
                self.assertTrue(P.parse(t)["status"] == "named" or P.levels_said(t), t)
                for w in ("PARTIAL", "ENLARGED", "OF", "EAST", "PART", "1/2"):
                    self.assertNotIn(w, t.replace("(", " ").replace(")", " ").split(), t)


class SitePurpose(unittest.TestCase):
    """A sheet that joins a floor with SITE draws the whole floor plus the site: primary. A bare SITE PLAN is not a floor plan. The other
    purposes stay secondary."""

    def test_a_floor_joined_with_site_is_primary(self):
        for t in ("FIRST FLOOR & SITE PLAN", "SITE & FIRST FLOOR PLAN", "FIRST FLOOR - SITE PLAN", "1ST FLOOR & SITE PLAN", "SITE PLAN - 2ND FLOOR",
                  "SITE & 1ST FLOOR FRAMING PLAN", "ROOF & SITE PLAN", "SITE & ROOF PLAN", "ROOF - SITE PLAN"):
            self.assertEqual(P.parse(t)["status"], "named", t)
            self.assertEqual(P.purpose(t), "primary", t)

    def test_site_alone_and_every_other_purpose_stay_secondary(self):
        for t in ("SITE PLAN", "SITE", "FIRE SEPARATION PLAN", "1ST FLOOR FIRE SEPARATION PLAN", "1ST FLOOR LIFE SAFETY PLAN",
                  "1ST FLOOR SMOKE CONTROL PLAN", "1ST FLOOR OCCUPANCY PLAN", "1ST FLOOR EGRESS PLAN", "1ST FLOOR ACCESSIBILITY PLAN", "1ST FLOOR KEY PLAN",
                  "1ST FLOOR & SITE LIFE SAFETY PLAN", "1ST FLOOR SITE EGRESS PLAN", "SITE PLAN 1ST FLOOR KEY"):
            self.assertEqual(P.purpose(t), "secondary", t)

    def test_a_plain_floor_plan_is_primary(self):
        for t in ("1ST FLOOR PLAN", "FIRST FLOOR FRAMING PLAN", "ROOF PLAN"):
            self.assertEqual(P.purpose(t), "primary", t)


class CellarBasement(unittest.TestCase):
    """CELLAR, BASEMENT and SUB-CELLAR are levels of their own (a constant of the trade in New York: nearly every building has a cellar,
    though the corpus has no witness): alone, in & / AND / comma / slash lists; never a range end, never with an ordinal or a number."""

    def test_alone(self):
        for t, want in (("CELLAR PLAN", ["CELLAR"]), ("CELLAR FLOOR PLAN", ["CELLAR"]), ("BASEMENT FLOOR PLAN", ["BASEMENT"]),
                        ("BASEMENT PLAN", ["BASEMENT"]), ("SUB-CELLAR PLAN", ["SUBCELLAR"]), ("CELLAR LEVEL PLAN", ["CELLAR"])):
            r = P.parse(t)
            self.assertEqual((r["status"], r["tokens"]), ("named", want), t)

    def test_in_lists(self):
        for t, want in (("CELLAR & 1ST FLOOR PLAN", {"CELLAR", "FLOOR_1"}), ("CELLAR AND 1ST FLOOR PLAN", {"CELLAR", "FLOOR_1"}),
                        ("CELLAR, 1ST FLOOR & ROOF PLAN", {"CELLAR", "FLOOR_1", "ROOF"}), ("1ST FLOOR & CELLAR PLAN", {"CELLAR", "FLOOR_1"}),
                        ("BASEMENT & 1ST FLOOR PLAN", {"BASEMENT", "FLOOR_1"}), ("CELLAR & BULKHEAD PLAN", {"CELLAR", "BULKHEAD"})):
            r = P.parse(t)
            self.assertEqual((r["status"], set(r["tokens"])), ("named", want), t)

    def test_never_a_range_end_never_ordinal_never_numbered(self):
        for t in ("CELLAR - 3RD FLOOR PLAN", "CELLAR THRU 2ND FLOOR PLAN", "CELLAR TO 2ND FLOOR PLAN", "1ST FLOOR - CELLAR PLAN", "2ND CELLAR PLAN",
                  "CELLAR LEVEL 2 PLAN", "CELLAR 2ND FLOOR PLAN", "BASEMENT 2 PLAN", "SUB-BASEMENT PLAN"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
            self.assertEqual(P.tokens_of(t), [], t)

    def test_the_zero_witness_exception_is_declared_with_its_reason(self):
        k = [n for n in P.PRODUCTIONS if n.startswith("CELLAR")]
        self.assertEqual(len(k), 1)
        self.assertEqual(P.PRODUCTIONS[k[0]][0], 0)
        self.assertIn("New York", P.PRODUCTIONS[k[0]][1])


class EighthReview(unittest.TestCase):
    """Eighth review: a production id on every named title, bare ordinals, LEVEL n kept apart from FLOOR n, full street forms only,
    KEY PLAN, own-level joins, FOUNDATION, long titles, internal markers."""

    def test_every_named_title_carries_one_declared_production_id(self):
        import json
        import os
        titles = set(["2ND FLOOR PLAN", "ROOF PLAN", "3RD-5TH FLOOR PLAN", "CELLAR & 1ST FLOOR PLAN", "LEVEL 2 FRAMING PLAN", "FLOOR 3 PLAN",
                      "MEZZANINE PLAN", "BULKHEAD PLAN", "TYP. 3RD-6TH FLOOR PLAN", "ROOF & BULKHEAD PLAN"])
        d = os.environ.get("PLAN_TITLE_DUMPS", "C:/Users/asddd/bv-worktrees/ship/heldout_pdfs/dump")
        if Path(d).is_dir():
            from bson import json_util
            for f in sorted(Path(d).glob("*.json")):
                doc = json_util.loads(f.read_text(encoding="utf8"))
                for p in ((doc.get("document_page_index") or []) if isinstance(doc, dict) else []):
                    if p.get("sheet_title"):
                        titles.add(p["sheet_title"])
        named = 0
        for t in titles:
            r = P.parse(t)
            if r["status"] == "named":
                named += 1
                self.assertTrue(isinstance(r.get("production"), str) and r["production"], t)
                self.assertTrue(all(x in P.LEVEL_PRODUCTIONS for x in r["production"].split("; ")), (t, r["production"]))
            else:
                self.assertIsNone(r.get("production"), t)
        self.assertGreater(named, 8)

    def test_every_named_result_of_the_fuzz_carries_a_production_id(self):
        rng = random.Random(int(__import__("os").environ.get("TITLE_SEED", "1141")) + 8)
        atoms = ["1ST", "2ND", "3RD", "FIRST", "FLOOR", "LEVEL", "ROOF", "BULKHEAD", "CELLAR", "MEZZANINE", "TYP.", "&", ",", "-", "TO", "/", "PLAN",
                 "FRAMING", "EAST", "3", "(", ")", "KEY", "SITE", "AND", "PH", "FOUNDATION"]
        n = 0
        for _ in range(60_000):
            t = " ".join(rng.choice(atoms) for _ in range(rng.randint(1, 8)))
            r = P.parse(t)
            if r["status"] == "named":
                n += 1
                self.assertTrue(r.get("production"), t)
        self.assertGreater(n, 100)

    def test_a_bare_ordinal_with_no_floor_word_is_unparsed(self):
        for t in ("2ND PLAN", "SECOND PLAN", "FRAMING PLAN - 2ND", "2ND & 3RD", "2ND & 3RD ELECTRICAL PLAN", "STRUCTURAL 2ND", "2ND-4TH PLAN",
                  "& & SLAB 3RD", "FOURTH"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
            self.assertEqual(P.tokens_of(t), [], t)
        for t, want in (("2ND & 3RD FLOOR PLAN", fl(2, 3)), ("2ND FLOOR & 3RD FLOOR PLAN", fl(2, 3)), ("ROOF & 3RD-4TH FLOOR", fl(3, 4) + ["ROOF"]),
                        ("5TH THRU 7TH FLOOR PLAN (TYPICAL)", fl(5, 6, 7))):
            self.assertEqual(tok(t), want, t)

    def test_level_n_is_never_floor_n(self):
        self.assertEqual(tok("LEVEL 2 FRAMING PLAN"), ["LEVEL_2"])
        self.assertEqual(tok("LEVEL 02"), ["LEVEL_2"])
        self.assertEqual(tok("FLOOR 2 PLAN"), ["FLOOR_2"])
        self.assertEqual(P.same_floor("LEVEL_2", "FLOOR_2")[0], "unknown")
        self.assertEqual(P.same_floor("FLOOR_2", "LEVEL_2")[0], "unknown")
        self.assertEqual(P.same_floor("FLOOR_2", "FLOOR_2")[0], "same")
        self.assertEqual(P.same_floor("LEVEL_2", "LEVEL_2")[0], "same")
        self.assertEqual(P.same_floor("FLOOR_2", "FLOOR_3")[0], "different")
        self.assertEqual(P.same_floor("ROOF", "ROOF")[0], "same")
        self.assertEqual(P.same_floor("ROOF", "LEVEL_9")[0], "different")

    def test_a_street_is_read_only_in_its_full_form_and_never_after_a_separator(self):
        for t in ("2ND-4TH PL", "2ND & 4TH PLACE", "1ST, 2ND & 3RD PL", "2ND FLOOR & 3RD ST", "2ND FLOOR - 3RD PLACE", "1ST FLOOR PLAN - 5TH AVENUE",
                  "2ND FLOOR, 3RD STREET"):
            self.assertEqual(P.parse(t)["status"], "unparsed", t)
        self.assertEqual(tok("1ST FLOOR PLAN 5TH AVENUE"), fl(1))
        self.assertEqual(P.parse("EAST 176TH STREET ELEVATION")["status"], "none")

    def test_a_key_plan_anywhere_is_unknown_coverage(self):
        for t in ("2ND FLOOR PLAN - KEY PLAN", "2ND FLOOR KEY PLAN", "KEY PLAN 2ND FLOOR", "2ND FLOOR PLAN (KEY PLAN)", "ROOF PLAN KEY PLAN"):
            v, why = P.coverage(t)
            self.assertEqual(v, "unknown", t)
            self.assertIn("key plan", why, t)

    def test_two_own_levels_joined_by_a_slash_and_foundation_are_never_silent(self):
        self.assertEqual(P.parse("BASEMENT/CELLAR PLAN")["status"], "unparsed")
        self.assertEqual(P.parse("CELLAR/MEZZANINE PLAN")["status"], "unparsed")
        for t in ("FOUNDATION & 1ST FLOOR FRAMING PLAN", "1ST FLOOR & FOUNDATION PLAN", "FOUNDATION/1ST FLOOR PLAN"):
            r = P.parse(t)
            self.assertTrue(r["status"] == "unparsed" or "FOUNDATION" in r["other_levels"], (t, r))
            self.assertNotEqual(r["tokens"], fl(1), t)

    def test_a_long_title_is_unparsed_and_every_function_is_fast(self):
        import time
        r = P.parse("2ND FLOOR " * 30)
        self.assertEqual(r["status"], "unparsed")
        self.assertIn("too long", r["unparsed"][0])
        cases = {"4 BR": "4 BR " * 4000, "amp": "2ND & " * 5000, "paren": "(" * 20000 + "2ND FLOOR", "dash": "2ND" + "-" * 50000, "A": "A" * 100000,
                 "ones": "1 " * 20000, "typ": "TYP " * 5000 + "FLOOR", "east": "EAST " * 5000, "roof": "ROOF " * 5000}
        for name, t in cases.items():
            for fn in (P.parse, P.coverage, P.purpose, P.sheet_role, P.area, P.tokens_of):
                a = time.time()
                fn(t)
                self.assertLess(time.time() - a, 0.5, (name, fn.__name__))

    def test_internal_markers_in_the_input_are_stripped(self):
        for t in ("\u00a7LB:FLOOR_7 PLAN", "\u00a7LV:CELLAR PLAN", "\u00a7OK 2ND FLOOR", "\u00a7LEVELW 3"):
            r = P.parse(t)
            self.assertNotEqual(r["status"], "named" if "FLOOR_7" in t or "CELLAR" in t else "xx", t)
        self.assertEqual(tok("\u00a7LB:FLOOR_7 PLAN"), [])
        self.assertEqual(tok("\u00a7LV:CELLAR PLAN"), [])
        self.assertEqual(tok("2ND \u00a7 FLOOR PLAN"), fl(2))

    def test_the_one_misspelling_a_real_title_prints_is_still_named(self):
        self.assertEqual(tok("ROOF AND BULKEAD PLAN"), ["ROOF", "BULKHEAD"])


class NinthReview(unittest.TestCase):
    """Ninth review: the LEVEL family comes only from the word attached to a number; a list separator needs its own production;
    parse never calls sheet_role."""

    def test_a_stray_level_word_never_renames_the_title(self):
        for t in ["2ND FLOOR LEVEL PLAN", "FIRST FLOOR LEVEL FRAMING PLAN", "2ND FLOOR PLAN - LEVEL", "4TH FLOOR & ROOF LEVEL FRAMING PLAN",
                  "ROOF LEVEL FRAMING PLAN", "2ND FLOOR & ROOF LEVEL", "2ND FLOOR (LEVEL) PLAN", "ROOF & 7TH FLOOR LEVEL"]:
            r = P.parse(t)
            self.assertEqual(r["status"], "unparsed", t)
            self.assertEqual(r["tokens"], [], t)
            self.assertFalse([x for x in r["partial_tokens"] if x.startswith("LEVEL_")], t)

    def test_a_level_attached_to_a_number_is_still_read(self):
        self.assertEqual(tok("LEVEL 2 FRAMING PLAN"), lv(2))
        self.assertEqual(tok("LEVEL 01"), lv(1))
        self.assertEqual(tok("2ND FLOOR PLAN"), fl(2))
        self.assertEqual(tok("LEVEL 3 FRAMING PLAN"), lv(3))

    def test_the_family_is_never_both(self):
        for t in ["FLOOR 2 & LEVEL 3 PLAN", "2ND FLOOR & LEVEL 3 PLAN", "LEVEL 3 & 2ND FLOOR"]:
            self.assertEqual(P.parse(t)["status"], "unparsed", t)

    def test_a_list_separator_with_no_production_is_never_named(self):
        for t in ["2ND; 3RD FLOOR PLAN", "2ND + 3RD FLOOR PLAN", "2ND FLOOR; 3RD FLOOR PLAN", "2ND FLOOR + 3RD FLOOR", "FIRST + SECOND FLOOR PLAN",
                  "2ND FLOOR + ROOF PLAN", "2ND; ROOF PLAN", "ROOF; BULKHEAD PLAN", "ROOF + BULKHEAD PLAN", "CELLAR; 1ST FLOOR PLAN"]:
            r = P.parse(t)
            self.assertEqual(r["status"], "unparsed", t)
            self.assertEqual(r["tokens"], [], t)

    def test_two_floors_need_a_production_that_joins_floors(self):
        for t in ["2ND FLOOR 3RD FLOOR PLAN", "2ND FLOOR. 3RD FLOOR PLAN"]:
            r = P.parse(t)
            self.assertNotEqual(sorted(r["tokens"]), fl(2, 3), t)
        for t, want in [("2ND & 3RD FLOOR PLAN", fl(2, 3)), ("2ND, 3RD FLOOR PLAN", fl(2, 3)), ("2ND/3RD FLOOR PLAN", fl(2, 3)),
                        ("2ND FLOOR, 3RD FLOOR PLAN", fl(2, 3)), ("2ND FLOOR & 3RD FLOOR PLAN", fl(2, 3)), ("2ND-4TH FLOOR PLAN", fl(2, 3, 4)),
                        ("2ND TO 4TH FLOOR PLAN", fl(2, 3, 4)), ("2ND FLOOR TO 4TH FLOOR", fl(2, 3, 4)), ("1ST, 2ND, & 3RD FLOOR", fl(1, 2, 3))]:
            self.assertEqual(tok(t), want, t)

    def test_parse_never_calls_sheet_role(self):
        calls = []
        orig = P._sheet_role
        P._sheet_role = lambda t: calls.append(t) or orig(t)
        try:
            P._parse_cached.cache_clear()
            for t in ["SECOND STAGE FRAMING WORK", "SECOND STAGE WORK ITEMS", "2ND FLOOR PLAN", "THIRD PARTY REVIEW PLAN", "FIRST AID PLAN"]:
                P.parse(t)
        finally:
            P._sheet_role = orig
            P._parse_cached.cache_clear()
        self.assertEqual(calls, [])

    def test_parse_does_one_uncached_pass_per_title(self):
        n = {"c": 0}
        orig = P._parse_uncached

        def counting(t):
            n["c"] += 1
            return orig(t)
        saved = P._parse_cached
        P._parse_cached = __import__("functools").lru_cache(maxsize=64)(counting)
        try:
            P.parse("SECOND STAGE FRAMING WORK")
        finally:
            P._parse_cached = saved
        self.assertEqual(n["c"], 1)


# ---------------------------------------------------------------------------------------------------------------------------
# Titles a person reads at once: PROPOSED / NEW between the ordinal and FLOOR, and the plan of the top of the bulkhead.
# ---------------------------------------------------------------------------------------------------------------------------
class ProposedAndTopOfBulkhead(unittest.TestCase):
    def test_proposed_or_new_between_the_ordinal_and_floor_changes_nothing(self):
        for t, want in (("1ST PROPOSED FLOOR PLAN", fl(1)), ("FIRST NEW FLOOR PLAN", fl(1)), ("4TH-6TH PROPOSED FLOOR PLAN", fl(4, 5, 6)),
                        ("2ND & 3RD NEW FLOOR PLAN", fl(2, 3))):
            self.assertEqual((P.parse(t)["status"], P.parse(t)["tokens"]), ("named", want), t)

    def test_the_top_of_the_bulkhead_is_its_own_level(self):
        for t in ("TOP OF BULKHEAD", "TOP OF BULKHEAD PLAN", "T.O. BULKHEAD PLAN", "T.O BULKHEAD PLAN",
                  "PROPOSED TOP OF BULKHEAD FLOOR PLAN", "PROPOSED T.O. BULKHEAD PLAN"):
            self.assertEqual(P.parse(t)["tokens"], ["BULKHEAD_TOP"], t)
        self.assertEqual(P.parse("PROPOSED ROOF/BULKHEAD FLOOR PLAN")["tokens"], ["ROOF", "BULKHEAD"])

    def test_nothing_else_is_opened(self):
        for t in ("TOP OF ROOF PLAN", "TOP FLOOR PLAN", "1ST EXISTING FLOOR PLAN", "1ST PROPOSED PLAN", "1ST PROPOSED MAIN FLOOR PLAN",
                  "BOTTOM OF BULKHEAD PLAN", "TOP OF 3RD FLOOR", "TO BULKHEAD PLAN", "3RD FLOOR TO BULKHEAD PLAN"):
            self.assertNotEqual(P.parse(t)["status"], "named", t)

    def test_fuzz_a_foreign_word_between_the_ordinal_and_floor_is_never_named(self):
        rng = random.Random(int(__import__("os").environ.get("TITLE_SEED", "20261223")))
        ords = (("1ST", 1), ("FIRST", 1), ("3RD", 3), ("12TH", 12))
        foreign = "EXCEPT SEE ABOVE OVER BELOW AS HALF MIRROR AREA UNIT TOP BOTTOM UPPER LOWER MAIN SUB FRONT REAR NOT ONLY EXISTING".split()
        for _ in range(20_000):
            (o, n), mid = rng.choice(ords), [rng.choice(("PROPOSED", "NEW"))]
            tail = rng.choice(("FLOOR PLAN", "FLOOR", "FLOOR FRAMING PLAN"))
            self.assertEqual(P.parse(" ".join([o] + mid + [tail]))["tokens"], fl(n))
            mid.insert(rng.randint(0, 1), rng.choice(foreign))
            title = " ".join([o] + mid + [tail])
            self.assertNotEqual(P.parse(title)["status"], "named", title)
