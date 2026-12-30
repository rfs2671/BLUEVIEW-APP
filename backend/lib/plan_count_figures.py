"""WHOSE COUNT IS A FIGURE IN AN ANSWER? (for lib.plan_chat_counts: a count the take-off is not sure of must keep its "at least")

An answer is read figure by figure, not phrase by phrase. A figure is a number however it is written: digits, number words in the
languages the chat answers in (English, Spanish, Yiddish), a Roman numeral, "x5". For each one two things are asked:

  WHAT IT COUNTS. Not a count at all when it names or measures something: a floor, sheet or note number, a date or an hour, a size, an
  area, a price, the number of a list's line. A count of something else when the noun at it says so: floors, sheets, days, people, or a
  thing the person also asked about, or that another look-up of the same turn returned with that very number.
  WHOSE IT IS. The mark (or kind of thing) named at it, else in its clause, else in its sentence, else the one being talked about.

What is left has no owner that can be told (`Figure.owner` UNKNOWN); the caller decides, by what was asked. The lists below are of what a
number can be when it is NOT a count of the mark. A phrase nobody thought of is therefore read as a count, never waved through."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

UNKNOWN: FrozenSet[str] = frozenset()


class Figure(NamedTuple):
    value: int
    least: bool             # "at least" stands directly at it
    owner: FrozenSet[str]   # the marks it is said of; UNKNOWN: none is named
    named: bool             # named in its own clause or right at it; False: only by what was talked about before
    goes_on: bool           # its sentence only goes on about what came before ("- Roof: 2", "There are 5 of them")
    soft: bool = False      # it says the same in other words ("5 or more", "minimum 5", "5+"): right only where 5 is the take-off's own number
    where: str = ""         # the words that can say of which floor or apartment it is said
    holds: bool = False     # a number of the rooms or apartments that have one, not of the marks ("5 rooms have one")
    digits: bool = True     # written in digits


class Mark(NamedTuple):
    key: str
    tag: str
    figures: Optional[FrozenSet[int]]       # every number that is a count of it; None: not known


# ── numbers ────────────────────────────────────────────────────────────────

_EN = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_ES = ("uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte "
       "veintiuno veintidos veintitres veinticuatro veinticinco veintiseis veintisiete veintiocho veintinueve").split()
_YI = ("\u05d0\u05d9\u05d9\u05e0\u05e1 \u05e6\u05d5\u05d5\u05d9\u05d9 \u05d3\u05e8\u05d9\u05d9 \u05e4\u05d9\u05e8 \u05e4\u05d9\u05e0\u05e3 \u05d6\u05e2\u05e7\u05e1 "
       "\u05d6\u05d9\u05d1\u05df \u05d0\u05db\u05d8 \u05e0\u05d9\u05d9\u05df \u05e6\u05e2\u05df \u05e2\u05dc\u05e3 \u05e6\u05d5\u05d5\u05e2\u05dc\u05e3 "
       "\u05d3\u05e8\u05d9\u05d9\u05e6\u05df \u05e4\u05e2\u05e8\u05e6\u05df \u05e4\u05d5\u05e4\u05e6\u05df \u05d6\u05e2\u05db\u05e6\u05df "
       "\u05d6\u05d9\u05d1\u05e6\u05df \u05d0\u05db\u05e6\u05df \u05e0\u05d9\u05d9\u05e0\u05e6\u05df").split()
_YL = "eyns tsvey dray fir finf zeks zibn akht nayn tsen elf tsvelf".split()
_TENS = {w: 10 * i for ws in ("twenty thirty forty fifty sixty seventy eighty ninety", "veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa",
                              "\u05e6\u05d5\u05d5\u05d0\u05e0\u05e6\u05d9\u05e7 \u05d3\u05e8\u05d9\u05d9\u05e1\u05d9\u05e7 \u05e4\u05e2\u05e8\u05e6\u05d9\u05e7 "
                              "\u05e4\u05d5\u05e4\u05e6\u05d9\u05e7 \u05d6\u05e2\u05db\u05e6\u05d9\u05e7 \u05d6\u05d9\u05d1\u05e6\u05d9\u05e7 "
                              "\u05d0\u05db\u05e6\u05d9\u05e7 \u05e0\u05d9\u05d9\u05e0\u05e6\u05d9\u05e7") for i, w in enumerate(ws.split(), 2)}
_ONES = {w: i for ws in (_EN, _ES, _YI, _YL) for i, w in enumerate(ws, 1)}
_ONES.update({"\u05e4\u05d9\u05e0\u05e2\u05e3": 5, "\u05e4\u05d5\u05e0\u05e3": 5, "una": 1, "un": 1, "\u05d0\u05d9\u05d9\u05df": 1, "par": 2, "couple": 2, "pair": 2,
              "\u05e4\u05d0\u05e8": 2, "docena": 12, "dozen": 12, "\u05d8\u05d5\u05e5": 12, "single": 1})
_HUNDRED = {"hundred", "cien", "ciento", "\u05d4\u05d5\u05e0\u05d3\u05e2\u05e8\u05d8"}
#: words that are a number only where the sentence makes them one ("which one", "un calentador", "once" in English, "fir" the wood)
_ARTICLES = {"one", "uno", "una", "un", "\u05d0\u05d9\u05d9\u05df", "single"}
_HAS = {"only", "just", "exactly", "is", "are", "has", "have", "hay", "solo", "total", "necesita", "need", "\u05d3\u05d0"}
_JOIN = {"and", "y", "\u05d0\u05d5\u05df", "un"}
_ROMAN = re.compile(r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})")

_LETTER = r"[^\W\d_]"
_WORD = rf"{_LETTER}+(?:'{_LETTER}+)?"
_TOKEN = re.compile(rf"\d[\d,]*(?:\.\d+)?|{_WORD}|[\ue000-\uf8ff]|\S")


def fold(text: Any) -> str:
    """accents, keycaps, wide digits and bold marks gone; case kept"""
    t = re.sub(r"(?<=\d)(?=[\u00bc-\u00be\u2150-\u215e])", " ", str(text or ""))
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c) and c not in "\ufe0f\u200b\u200e\u200f")
    return re.sub(r"[*_~`]+", " ", t.replace("\u2019", "'").replace("\u2018", "'").replace("\u05f1", "\u05d5\u05d9").replace("\u05f0", "\u05d5\u05d5").replace("\u05f2", "\u05d9\u05d9"))


# ── what a number can be when it is no count of a mark ─────────────────────

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
          r"|enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre)")
_MEASURE = (r"(?:sq\.?\s*(?:ft|feet|in|m)\b|square\s+\w+|s\.?f\.?\b|c\.?f\.?m\b|cu\.?\s*ft|gpm|btuh?|mbh|k?w\b(?!/)|kilowatts?|watts?|kva|k?v\b|volts?|amps?\b|a\b(?=\s*[,.;)]|$)"
            r"|hp\b|tons?\b|lbs?\b|pounds?|kg\b|psi|ft\b|feet|foot|inch(?:es)?|in\.|yards?|yds?\b|cy\b|lf\b|mm\b|cm\b|m\b|m2|ft2|deg(?:rees)?|dollars?|bucks|percent"
            r"|a\.?\s?m\b|p\.?\s?m\b|o'clock|hours?|hrs?\b|minutes?|mins?\b|days?|weeks?|months?|years?"
            r"|pies?\b|pulgadas?|toneladas?|vatios|voltios|metros?|dolares|horas?|minutos?|dias?|semanas?|mes(?:es)?|anos?"
            r"|\u05e4\u05d9\u05e1|\u05d0\u05d9\u05e0\u05d8\u05e9|\u05e9\u05e2\u05d4|\u05de\u05d9\u05e0\u05d5\u05d8|\u05d8\u05e2\u05d2|\u05d5\u05d5\u05d0\u05db\u05df|\u05d3\u05d0\u05dc\u05d0\u05e8|[%'\"\u2032\u2033\u00b0$\u20ac])")
#: "floor 2", "note 3": the number is the name
_NAMING = (r"(?:floor|flr?|level|lvl|story|storey|apartment|apt|unit|suite|room|bedroom|bathroom|bath|office|stair|elevator|riser|building|house|street|avenue|ave|lot|block|bin"
           r"|job|permit|rfi|submittal|drawing|item|note|detail|section|sec|type|phase|class|group|zone|option|step|question|line|column|col|grid|rev|revision|addendum|bulletin|version|page|pg"
           r"|sheet|table|chapter|figure|fig|article|part|division|day|week"
           r"|piso|planta|nivel|apartamento|unidad|cuarto|habitacion|hoja|pagina|plano|nota|tipo|fase|detalle|seccion|dia|semana"
           r"|\u05e9\u05d8\u05d0\u05e7|\u05d3\u05d9\u05e8\u05d4|\u05e6\u05d9\u05de\u05e2\u05e8|\u05d1\u05dc\u05d0\u05d8|\u05d6\u05d9\u05d9\u05d8)")
_NAMINGS = (r"(?:floors|levels|stories|storeys|apartments|apts|rooms|bedrooms|lots|blocks|items|notes|details|sections|types|phases|options|lines|grids|pages|sheets|steps"
            r"|pisos|plantas|niveles|apartamentos|cuartos|hojas|paginas|planos|notas|\u05e9\u05d8\u05d0\u05e7\u05df|\u05d3\u05d9\u05e8\u05d5\u05ea)")
#: which floor, room or type is already said before the word, so the number after it is not its name: "the first floor 3", "per unit 2"
_SAID_WHICH = re.compile(r"(?:\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|top|ground|last|main|upper|lower|same|the|whole|entire|this|that|each|every|per|any|one"
                         r"|roof|cellar|basement|mezzanine|bulkhead|penthouse|attic|\d+(?:st|nd|rd|th|er|do|to|mo|vo|no|o)"
                         r"|primer|segundo|tercer|cuarto|quinto|sexto|septimo|octavo|noveno|decimo|ultimo|cada|este|ese|mismo|por)|\ue8ff"
                         r"|(?<!\w)(?:\u05d9\u05e2\u05d3\w*|\u05e2\u05e8\u05e9\u05d8\w*|\u05e6\u05d5\u05d5\u05d9\u05d9\u05d8\w*|\u05d3\u05e8\u05d9\u05d8\w*|\u05e4\u05e2\u05e8\u05d8\w*"
                         r"|\u05e4\u05d9\u05e0\u05e4\u05d8\w*))\s*$", re.I)
#: "3 floors", "2 sheets": what is counted is no equipment
_THINGS = frozenset(("floors levels stories storeys apartments apts rooms bedrooms bathrooms offices corridors stairs elevators buildings houses lots blocks sheets pages plans drawings "
                     "schedules pdfs files versions revisions details sections types kinds sizes models options ways questions answers photos pictures messages notes jobs projects people "
                     "persons workers men guys subs crews trades companies manufacturers inspections permits violations issues reasons lines columns rows colors "
                     "electricians plumbers carpenters laborers masons roofers painters helpers foremen engineers dwelling "
                     # what no mechanical schedule lists (only those have a count that is "at least" or in doubt)
                     "drains toilets sinks lavatories lavs tubs bathtubs showers urinals faucets doors windows sprinklers receptacles outlets switches lights breakers wires "
                     "pisos plantas niveles apartamentos cuartos habitaciones banos edificios hojas paginas planos dibujos archivos tipos modelos preguntas fotos mensajes notas personas "
                     "trabajadores hombres electricistas plomeros puertas ventanas inodoros lavamanos obras proyectos inspecciones permisos "
                     "\u05e9\u05d8\u05d0\u05e7 \u05e9\u05d8\u05d0\u05e7\u05df \u05d3\u05d9\u05e8\u05d5\u05ea \u05d1\u05dc\u05e2\u05d8\u05e2\u05e8 \u05d6\u05d9\u05d9\u05d8\u05df "
                     "\u05e6\u05d9\u05de\u05e2\u05e8\u05df \u05de\u05e2\u05e0\u05d8\u05e9\u05df \u05d0\u05e8\u05d1\u05e2\u05d8\u05e2\u05e8 \u05e4\u05dc\u05e2\u05e0\u05e2\u05e8 "
                     "\u05e4\u05e8\u05d0\u05d2\u05e2\u05e1").split())
#: "Apartments: 5" may be how many of the mark are in them
_HOLDS_IT = frozenset("apartments apts rooms bedrooms bathrooms apartamentos cuartos habitaciones banos \u05d3\u05d9\u05e8\u05d5\u05ea \u05e6\u05d9\u05de\u05e2\u05e8\u05df".split())
#: the words between a figure and what it counts end here
_STOP = frozenset(("on in at per for and or but with from to by as is are was were have has had so vs plus minus than that which who if when where while because about "
                   "en por para con y o e pero de_ que son es hay esta estan al "
                   "\u05d0\u05d5\u05d9\u05e3 \u05d0\u05d5\u05d9\u05e4\u05df \u05d0\u05d9\u05e0\u05e2\u05dd \u05d0\u05d9\u05df \u05d0\u05d5\u05df \u05e4\u05d0\u05e8 \u05de\u05d9\u05d8 \u05d6\u05e2\u05e0\u05e2\u05df \u05d0\u05d9\u05d6 \u05d1\u05d9\u05d9").split())
#: words that say nothing about whose the figure is
_PLAIN = frozenset(("of the them these those it its a an total totals count counts number numbers quantity qty amount units unit pieces piece pcs pc ea each items places locations spots all "
                    "altogether x exactly only just confirmed shown located counted found in whole building roof floor level cellar basement mezzanine bulkhead penthouse there here we you i "
                    "need order answer yes no they plans drawings says say said first second third fourth fifth sixth more less new "
                    "de del la el los las ellos ellas en total cantidad unidades unidad piezas pieza todo todos edificio techo azotea sotano "
                    "\u05e4\u05d5\u05df \u05d3\u05d9 \u05d3\u05e2\u05e8 \u05d6\u05d9\u05d9 \u05e1\u05da \u05d4\u05db\u05dc \u05e9\u05d8\u05d9\u05e7 \u05d2\u05d0\u05e0\u05e6\u05e2 "
                    "\u05d1\u05d9\u05dc\u05d3\u05d9\u05e0\u05d2 \u05d3\u05d0").split())
_COUNTING = re.compile(r"\b(?:total|count|number|quantity|qty|amount|units?|pieces|cantidad|\u05e1\u05da|\u05e6\u05d0\u05dc)\b", re.I)
_GOES_ON = re.compile(r"\b(?:floor|level|roof|cellar|basement|mezzanine|bulkhead|penthouse|apartment|apartments|apt|unit|units|total|altogether|in\s+all|all\s+together|of\s+them|each"
                      r"|there\s+(?:is|are)|they|piso|planta|techo|azotea|sotano|hay|son|edificio|building|\u05e9\u05d8\u05d0\u05e7|\u05d3\u05d0\u05da|\u05d6\u05e2\u05e0\u05e2\u05df"
                      r"|\u05e1\u05da|\d{1,2}[A-Z])\b", re.I)
_LEAST_BEFORE = re.compile(r"(?:\bat\s+least|\b(?:no|not)\s+(?:fewer|less)\s+than|\ba\s+minimum\s+of|\bal\s+menos|\bpor\s+lo\s+menos|\bcomo\s+minimo|\bun\s+minimo\s+de|\bno\s+menos\s+de"
                           r"|(?<!\w)(?:\u05dc\u05e4\u05d7\u05d5\u05ea|\u05db\u05d0\u05d8\u05e9|\u05d5\u05d5\u05d9\u05d9\u05e0\u05d9[\u05d2\u05e7]\u05e1\u05d8\u05e0\u05e1"
                           r"|\u05de\u05d9\u05e0\u05d3\u05e1\u05d8\u05e0\u05e1))\s*$", re.I)
_LEAST_AFTER = re.compile(r"\s+(?:at\s+least|al\s+menos|por\s+lo\s+menos|como\s+minimo|\u05dc\u05e4\u05d7\u05d5\u05ea)(?!\w)(?!\s*\d)", re.I)

#: the same said another way: it is let through only where the number is the take-off's own (lib.plan_chat_counts)
_SOFT_BEFORE = re.compile(r"(?:\u2265|>=|=>|\bmin(?:imum|imo)?\b\.?(?:\s+(?:of|de))?\s*[:=]?|(?<!\w)\u05de\u05d9\u05e0\u05d9\u05de\u05d5\u05dd(?:\s+\u05e4\u05d5\u05df)?\s*[:=]?)\s*$", re.I)
_SOFT_AFTER = re.compile(r"\s?\+(?!\s*\d)|(?:\s+(?:[^\W\d_]+|[\ue000-\uf8fe])){0,3}?\s+(?:or\s+more|o\s+mas|\u05d0\u05d3\u05e2\u05e8\s+\u05de\u05e2\u05e8)(?!\w)", re.I)
#: "the building has 5 apartments" is about the building; "... 5 apartments with one" is not
_BUILDING = re.compile(r"\b(?:building|house|project|job|tower|property|edificio|casa|proyecto|torre)\b|\u05d1\u05d9\u05dc\u05d3\u05d9\u05e0\u05d2|\u05d4\u05d5\u05d9\u05d6", re.I)
_WITH_ONE = re.compile(r"\b(?:with|have|has|get|gets|need|needs|that|which|where|con|tienen?|necesitan?|que|llevan?)\b|(?<!\w)(?:\u05de\u05d9\u05d8|\u05d4\u05d0\u05d1\u05df|\u05d4\u05d0\u05d8|\u05d5\u05d5\u05d0\u05e1)(?!\w)", re.I)
_WHEN = frozenset("today tomorrow tonight sharp monday tuesday wednesday thursday friday saturday sunday hoy manana lunes martes miercoles jueves viernes sabado domingo "
                  "\u05d4\u05f2\u05e0\u05d8 \u05d4\u05d9\u05d9\u05e0\u05d8 \u05de\u05d0\u05e8\u05d2\u05df".split())

#: written so that no figure in it is a count: blanked before the figures are read
_NAME_WORD = re.compile(_NAMING + r"(?!\w)", re.I)
_N = r"\d[\d,]*(?:\.\d+)?"
_NOT_COUNTS = [re.compile(p, re.I) for p in (
    r"https?://\S+|\S+\.pdf\b",
    r"\b\d{4}-\d{2}-\d{2}(?:T\S+)?|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{1,2}:\d{2}(?:\s*[ap]\.?m\b\.?)?",
    rf"\b{_MONTH}\.?\s+\d{{1,2}}\b(?:,?\s+\d{{4}}\b)?|\b\d{{1,2}}\s+(?:de\s+)?{_MONTH}\b(?:,?\s+(?:de\s+)?\d{{4}}\b)?",
    r"(?<![\d/])\d*[13579]\s*[/\u2044]\s*(?:2|4|8|16|32|64)\b(?!\s*[/\u2044])"
    r"(?!\s*(?:$|[.,;!)\n]|confirmed|found|counted|shown|installed|done|on\b|confirmad|encontrad))",               # a half, 13/16
    r"(?:\b(?:on|by|since|until|till|before|after|from|dated?|issued|due|updated|uploaded|revised|scheduled|revision|inspection|meeting|delivery|inspeccion|reunion|cita|entrega|of|el|del|desde|hasta|fechad[oa]|fecha|scale|scale\s+is|escala)|\u05e4\u05d5\u05df|\u05d1\u05d9\u05d6)"
    r"\s*:?\s+\d{1,2}\s*[/\u2044]\s*\d+\b",                                                                 # by 5/3, scale 1/5 ("5/5 confirmed" is a count)
    r"\d+\s*'\s*-?\s*\d+(?:\s+\d+\s*[/\u2044]\s*\d+)?\s*\"?",                                               # 12'-6"
    rf"(?<![\w.]){_N}\s*[\"']?\s*x\s*{_N}(?:\s*[\"'])?(?!\w)",                                              # 12 x 14
    r"[$\u20ac#]\s*\d[\d,.]*",
    rf"\b{_NAMINGS}\s+(?:nos?\.?\s*)?\d+[A-Z]?(?:\s*,\s*\d+[A-Z]?)*\s*(?:,?\s*(?:and|&|or|to|thru|through|y|a|\u05d0\u05d5\u05df)|[-\u2013])\s*\d+[A-Z]?\b",     # floors 2, 3 and 4
    rf"\b{_NAMING}\.?\s*(?:nos?\.?\s*)?\d+[A-Z]?\b(?!\s*%)|\b{_NAMING}\s+(?=[IVX])[IVX]+\b",                  # floor 2, type V
    r"\b\d+(?:st|nd|rd|th|er|ro|do|to|mo|vo|no|o)\b",                             # the 2nd
    r"\b[A-Z]{1,4}-?\d{3,}(?:\.\d+)*\b|\b\d{1,3}[A-WYZ]\b")]                                                  # a sheet, an apartment


def _blank(m: "re.Match[str]") -> str:
    if _NAME_WORD.match(m.group(0)) and _SAID_WHICH.search(m.string[:m.start()]):
        return m.group(0)
    return "\ue8ff" + " " * (len(m.group(0)) - 1)            # (one mark that is no word: a noun is not looked for across it)


def _numbers(sentence: str, toks: List[Tuple[str, int, int]], spanish: bool) -> List[Tuple[int, int, int, bool]]:
    """(value, first token, one past the last, whether it may only be an article) of every number of a sentence, words of one number together ("treinta y dos", "a hundred five")"""
    out, i = [], 0

    def word(k: int) -> Optional[Tuple[str, int]]:
        w = toks[k][0].lower() if 0 <= k < len(toks) else ""
        if w in _HUNDRED:
            return "hundred", 100
        if w in _TENS:
            return "ten", _TENS[w]
        if w not in _ONES or w == "once" and not spanish or w == "un" and not spanish or w == "fir" and not re.search(r"\b(?:zenen|zaynen|iz|do)\b", sentence, re.I):
            return None
        return "one", _ONES[w]
    while i < len(toks):
        t, a, _b = toks[i]
        if t[0].isdigit():
            try:
                v = float(unicodedata.normalize("NFKC", t).replace(",", ""))
            except ValueError:
                v = 0.5
            before, after = sentence[:a], sentence[toks[i][2]:]
            joined = bool(re.search(r"[\w\ue000-\uf8ff][-.]$|(?:^|\W)[^\W\d_x]$", before) and not re.search(r"\d-$|\s$", before)) or bool(re.match(rf"-{_LETTER}", after))
            if v == int(v) and not joined:
                out.append((int(v), i, i + 1, False))
            i += 1
            continue
        got = word(i)
        if got is None:
            m = _ROMAN.fullmatch(t)
            if m and t and t.isupper() and (len(t) > 1 or t == "V") and not (i and toks[i - 1][0][0].isdigit()):
                vals = [{"I": 1, "V": 5, "X": 10}[c] for c in t]
                out.append((sum(-v if v < max(vals[k + 1:], default=0) else v for k, v in enumerate(vals)), i, i + 1, False))
            i += 1
            continue
        start, (kind, v) = i, got
        i += 1
        if kind == "hundred":
            v = 100
        while True:
            j = i + 1 if i < len(toks) and (toks[i][0].lower() in _JOIN or toks[i][0] == "-") else i
            nxt = word(j)
            if nxt is None:
                break
            if nxt[0] == "hundred" and j == i and v < 10:
                v, i = v * 100, j + 1
            elif toks[j][0].lower() in ("dozen", "docena", "docenas") and j == i:
                v, i = v * 12, j + 1
            elif v >= 100 and v % 100 == 0 and nxt[1] < 100 or v >= 20 and v % 10 == 0 and nxt[1] < 10 and nxt[0] == "one":
                v, i = v + nxt[1], j + 1
            elif j > i and toks[i][0] == "\u05d0\u05d5\u05df" and v < 10 and nxt[0] == "ten":                 # five-and-twenty
                v, i = v + nxt[1], j + 1
            else:
                break
        words = [x[0].lower() for x in toks[start:i]]
        if start and toks[start - 1][0].lower() in ("half", "media"):
            v //= 2
        article = False
        if len(words) == 1 and words[0] in _ARTICLES:
            prev, nxt_w = toks[start - 1][0].lower() if start else "", toks[i][0].lower() if i < len(toks) else "."
            alone = not re.match(_LETTER, nxt_w)
            if nxt_w in ("of", "de", "\u05e4\u05d5\u05df") and prev not in ("only", "just", "exactly", "solo"):
                continue                                                                                      # "one of the ..."
            article = not (prev in _HAS or alone and (prev in ("of", "de", "a", "un") or not re.match(_LETTER, prev)))
        if re.match(rf"-{_LETTER}", sentence[toks[i - 1][2]:]):
            continue                                                                                          # "five-story"
        if words == ["\u05e0\u05d9\u05d9\u05df"] and start == 0 and i < len(toks) and toks[i][0] in ",.":
            continue                                                                                          # "no, ..."
        out.append((v, start, i, article))
    return out


def _stem(w: str) -> str:
    from lib import plan_search as S
    return S._stem(w)


def things_asked(question: str) -> List[str]:
    """what a question asks the count of, one phrase each ("how many workers and how many WH-1": "workers", "WH-1")"""
    q = fold(question)
    out = []
    for m in ASKS.finditer(q):
        words = []
        for w in re.findall(rf"[A-Z]+-\d+[A-Z]?|{_WORD}|\S", q[m.end():])[:5]:
            if w.lower() in _STOP or not re.match(_LETTER, w):
                break
            words.append(w)
        out.append(" ".join(words))
    return [x for x in out if x]


ASKS = re.compile(r"\bhow\s+many\b|\bhow\s+much\b|\bnumber\s+of\b|\b(?:count|total|quantity|qty)(?:\s+of)?\b|\bcuant[oa]s?\b|\bcantidad(?:\s+de)?\b|\bvi?fi?l\b"
                  r"|(?<!\w)\u05d5\u05d5\u05d9\u05e4[\u05d9]?\u05dc(?!\w)", re.I)


def read(text: str, marks: Sequence[Mark], kind_of: Any = None, others: Iterable[str] = (), elsewhere: Sequence[str] = ()) -> List[Figure]:
    """Every figure of `text` that can be a count of equipment, and whose. `marks`: the marks that are known, each with a key; `kind_of(clause)`:
    the keys a clause names by its words alone ("wall heaters"); `others`: stems of the nouns of other things this turn is about; `elsewhere`:
    what else was returned this turn: "3 drains" there makes "3 drains" here a count of drains."""
    t = fold(text)
    char: Dict[str, str] = {}
    known = {m.key: m.figures for m in marks}
    for m in sorted(marks, key=lambda m: len(m.tag), reverse=True)[:2000]:
        if len(m.tag) < 2 or m.tag.isdigit():
            continue                                       # (a door called "5" cannot be told from a five)
        c = next((c for c, key in char.items() if key == m.key), None) or chr(0xE000 + len(char))
        char[c] = m.key
        tag = r"[-\u2010-\u2015\s]?".join(re.escape(p) for p in re.split(r"[-\s]+", fold(m.tag)))
        t = re.sub(rf"(?<![^\W\d])(?<![_-]){tag}(?:'?s)?(?!\w|[.,]\d|-\w)", f" {c} ", t, flags=re.I if re.search(r"\d", m.tag) else 0)
    whole = t
    for p in _NOT_COUNTS:
        t = p.sub(_blank, t)

    def stranger(m: "re.Match[str]") -> str:
        c = next((c for c, key in char.items() if key == m.group(0).upper()), None) or chr(0xE000 + len(char))
        char[c] = m.group(0).upper()
        return c + " " * (len(m.group(0)) - 1)
    t = re.sub(r"(?<![\w-])[A-Z]{1,5}-\d{1,2}[A-Z]?(?!\w|-\w|\.\d)", stranger, t)
    # the numbers of a list's lines: 1., 2., 3. one after another, each with words after it
    want = 1
    for m in list(re.finditer(r"(?m)^\s*(\d{1,2})[.)]\s+(?=\S)", t)):
        if int(m.group(1)) == want:
            t, want = t[:m.start(1)] + " " * (m.end() - m.start(1)) + t[m.end():], want + 1
    said = [fold(x).lower() for x in elsewhere if x]
    others = set(others) - _bare()
    out: List[Figure] = []
    talk: FrozenSet[str] = UNKNOWN
    foreign = False                                        # the talk is about something else that is known to this turn
    ends = [m.span() for m in re.finditer(r"(?<=[.!?])(?<!\bmin\.)(?<!\bapt\.)(?<!approx\.)\s+|\n+|;", t, re.I)]
    heading = ""                                           # "First floor:" on the line before
    for start, end in zip([0] + [e for _s, e in ends], [s for s, _e in ends] + [len(t)]):
        sentence, full = t[start:end], re.sub(r"[\ue000-\uf8ff]", " ", whole[start:end])
        toks = [(m.group(0), m.start(), m.end()) for m in _TOKEN.finditer(sentence)]
        if not toks:
            continue
        spanish = bool(re.search(r"\b(?:hay|son|el|la|los|las|en|de|del|total|piso|para|edificio|necesita|que|tienen?|uno|cuartos|habitaciones|apartamentos|lugares|calentadores|unidades|cuantos|cuantas|muestran|planos)\b", sentence, re.I)
                       or re.search(r"[\u00bf\u00a1\u00f1\u00e1\u00e9\u00ed\u00f3\u00fa]", str(text)))
        # clauses, as (first token, one past the last); ":" and "(" keep a label with its figure
        cuts = [0] + [k + 1 for k, (w, _a, _b) in enumerate(toks) if w == ","] + [len(toks)]
        clauses = [(a, b) for a, b in zip(cuts, cuts[1:]) if b > a]
        named: List[Tuple[int, FrozenSet[str]]] = [(k, frozenset({char[w]})) for k, (w, _a, _b) in enumerate(toks) if w in char]
        for a, b in clauses:
            if kind_of is not None and not any(a <= k < b for k, _ in named):
                keys = frozenset(kind_of(sentence[toks[a][1]:toks[b - 1][2]]))
                if keys:
                    named.append((a, keys))
        named.sort(key=lambda x: x[0])
        words = {_stem(w.lower().split("'")[0]) for w, _a, _b in toks if re.match(_LETTER, w)}
        alien = bool(words & others) and not named
        numbers = _numbers(sentence, toks, spanish)
        for v, i, j, article in numbers:
            part = next(k for k, (a, b) in enumerate(clauses) if a <= i < b)
            a, b = clauses[part]
            before, after = sentence[:toks[i][1]], sentence[toks[j - 1][2]:]
            if after[:1] in "\"'" and after[:1] and before.count(after[0]) % 2:
                after = after[1:]                          # (the end of a quotation, no inches)
            if re.match(rf"\s?-?\s?{_MEASURE}", after, re.I) and not re.match(r"\s+(?:in|a|m|v)\s+\w", after, re.I):
                continue
            noun: List[str] = []
            at = None
            for k in range(j, min(j + 7, b)):
                w = toks[k][0]
                if w in char:
                    at = k
                    break
                if not re.match(_LETTER, w) or w.lower() in _STOP or w.lower() in _ONES and w.lower() not in _ARTICLES:
                    break
                noun.append(w.lower())
            own = frozenset(kind_of(" ".join(noun))) if noun and kind_of is not None else UNKNOWN
            if article and at is None and not own:
                continue                                                                                      # "un calentador" may be any one
            thing = next((w for w in noun[:1 if own else 3] if w in _THINGS), "") if at is None else ""
            holds = thing in _HOLDS_IT and "dwelling" not in noun and not (
                _BUILDING.search(before[toks[a][1]:]) and not _WITH_ONE.search(sentence[toks[j - 1][2]:toks[b - 1][2]]))
            if thing and not holds:
                continue
            if not toks[i][0][0].isdigit() and re.search(rf"\b{_MONTH}\.?\s+$", before, re.I):
                continue                                                                                      # "December five"
            label = re.fullmatch(rf"\W*((?:{_LETTER}+\s+){{0,2}}{_LETTER}+)\s*[:=]\s*", before)
            label = label.group(1).lower().split() if label else []
            if label and label[-1] in _THINGS - _HOLDS_IT and not (kind_of is not None and kind_of(" ".join(label))) and not set(label) & (set(_ONES) | {"per"}):
                continue                                                                                      # "Roof drains: 3"
            name = re.search(rf"(?<!\w){_NAMING}\s+(?:no\.?\s*)?$", before, re.I)
            if name and not toks[i][0][0].isdigit() and not _SAID_WHICH.search(before[:name.start()]):
                continue                                                                                      # "floor five"
            strange = [w for w in noun if w not in _PLAIN] if at is None and not own and not holds else []
            if strange and (any(_stem(w) in others for w in strange)
                            or any(re.search(rf"(?<![\w.-]){v}\s+(?:\w+\s+)?{re.escape(strange[0])}\b|\b{re.escape(strange[0])}\W{{1,3}}{v}\b(?![.,:]\d)", x) for x in said)):
                continue
            here = [(k, m) for k, m in named if a <= k < b]
            if not named and (not noun or noun[0] in _WHEN) and words - _bare() - {"at"} and not _COUNTING.search(sentence) and re.search(r"(?:\bat|\ba\s+las?|\bat\s+around|\bum)\s*$", before, re.I):
                continue                                                                                      # "the meeting is at 3"
            owner, close = UNKNOWN, False
            if at is not None:
                owner, close = frozenset({char[toks[at][0]]}), True
            elif own:                                      # "5 wall heaters", or "5 wall heaters (WH-2)"
                owner, close = own & frozenset().union(*(m for _k, m in here)) or own, True
            elif here:
                left = [x for x in here if x[0] < i]
                k, owner = left[-1] if left else here[0]
                close = True
                step = -1 if left else 1                   # "WH-1 and WH-2: 5": said of both
                n = [x[0] for x in named].index(k) + step
                while 0 <= n < len(named):
                    lo, hi = sorted((named[n][0], k))
                    if re.search(rf"\d|{_LETTER}{{4,}}", sentence[toks[lo][2]:toks[hi][1]]):
                        break
                    owner, k, n = owner | named[n][1], named[n][0], n + step
            elif alien and not strange:
                continue
            else:
                far = [x for x in named if x[0] < i][-1:] or named[:1]
                owner = far[0][1] if far else talk
                if not far and foreign:
                    continue
                if owner and all(known.get(o) is not None and v not in known[o] or not far and known.get(o) is None for o in owner):
                    owner = UNKNOWN                        # another mark was spoken of, and this is no number of it
            soft = bool(_SOFT_BEFORE.search(before) or _SOFT_AFTER.match(after))
            out.append(Figure(v, bool(_LEAST_BEFORE.search(before) or _LEAST_AFTER.match(after)), owner, close, bool(_GOES_ON.search(sentence)) or not words - _bare(),
                              soft, _where(full, toks, clauses, part, numbers, i, heading), holds, toks[i][0][0].isdigit()))
        heading = full if sentence.rstrip().endswith(":") else ""
        if named:
            talk, foreign = named[-1][1], False
        elif alien:
            talk, foreign = UNKNOWN, True
        elif not _GOES_ON.search(sentence) and words - _bare():
            foreign = False
    return out


def _where(full: str, toks: List[Tuple[str, int, int]], clauses: List[Tuple[int, int]], n: int, numbers: Sequence[Tuple[int, int, int, bool]], i: int, heading: str) -> str:
    """The words that can say of which place a figure is said: its clause (its own part of it, where more figures stand in it), the clauses
    beside it that have no figure, and the heading over it."""
    def text(k: int) -> str:
        return full[toks[clauses[k][0]][1]:toks[clauses[k][1]][1] if clauses[k][1] < len(toks) else len(full)]       # (a blanked name at its end too)

    def figures(k: int) -> int:
        return sum(clauses[k][0] <= x[1] < clauses[k][1] for x in numbers)
    here = text(n)
    if figures(n) > 1:
        first = toks[clauses[n][0]][1]
        at, off = toks[i][1] - first, 0
        colons = [k for k in (m.end() for m in re.finditer(":", here)) if any(toks[x[1]][1] - first < k for x in numbers if clauses[n][0] <= x[1])]
        if colons:                                         # "at least 5: at least 3 on floor 1 ..." is two parts, "Floor 1: 3 ..." one
            cut = [0, *colons, len(here)]
            a, b = next((a, b) for a, b in zip(cut, cut[1:]) if a <= at < b)
            here, at = here[a:b], at - a
        for part in re.split(r"(\b(?:and|y)\b|&|\u05d0\u05d5\u05df|\()", here):
            if off <= at < off + len(part):
                here = part
                break
            off += len(part)
    beside = [text(k) for k in (n - 1, n + 1) if 0 <= k < len(clauses) and not figures(k)]
    return ", ".join([heading, *beside, here])


#: a place in Spanish or Yiddish, as the drawings' English has it
_ORDINAL = {"primer": "1st", "primero": "1st", "segundo": "2nd", "tercer": "3rd", "tercero": "3rd", "cuarto": "4th", "quinto": "5th", "sexto": "6th", "septimo": "7th", "octavo": "8th",
            "noveno": "9th", "decimo": "10th", "\u05e2\u05e8\u05e9\u05d8\u05df": "1st", "\u05e6\u05d5\u05d5\u05d9\u05d9\u05d8\u05df": "2nd", "\u05d3\u05e8\u05d9\u05d8\u05df": "3rd",
            "\u05e4\u05e2\u05e8\u05d8\u05df": "4th", "\u05e4\u05d9\u05e0\u05e4\u05d8\u05df": "5th"}
_PLACES = [(r"piso|planta|nivel|\u05e9\u05d8\u05d0\u05e7", "floor"), (r"pisos|plantas|niveles", "floors"), (r"techo|azotea|cubierta|\u05d3\u05d0\u05da", "roof"),
           (r"sotano|\u05e7\u05e2\u05dc\u05e2\u05e8", "cellar"), (r"apartamento|departamento|\u05d3\u05d9\u05e8\u05d4", "apartment"),
           (r"cada|\u05d9\u05e2\u05d3\u05e2\u05e8|\u05d9\u05e2\u05d3\u05df", "each")]


def place(where: str) -> Optional[str]:
    """`where` with its places in English; None when it says "each" or "per": then the figure is of no one place"""
    for w, en in _ORDINAL.items():
        where = re.sub(rf"(?<!\w){w}(?!\w)", en, where, flags=re.I)
    for p, en in _PLACES:
        where = re.sub(rf"(?<!\w)(?:{p})(?!\w)", en, where, flags=re.I)
    where = re.sub(r"\b(?:floor|level)\s+(\d{1,2})\b", r"\1th floor", where, flags=re.I)
    where = re.sub(rf"(?<!\w)(?:\d+|{'|'.join(map(re.escape, _ONES))})\s+(?:floors|levels|apartments|rooms)\b", " ", where, flags=re.I)       # "on 2 floors"
    return None if re.search(r"\b(?:each|every|per)\b", where, re.I) else where


#: weight, size and power, directly at a figure; and a figure in digits that is said as the lowest it can be (for the group's gate)
PROPERTY = re.compile(rf"(?<![\w.,/-])({_N})\s?-?\s?(lbs?|pounds?|kg|k?w|kilowatts?|watts?|kva|k?v|volts?|amps?|hp|tons?|btuh?|mbh|cfm|gpm|psi|sq\.?\s?ft|s\.?f|ft|feet|inch(?:es)?|mm|cm"
                      r"|libras?|kilos?|vatios|voltios|toneladas?|pies|pulgadas?|\u05e4\u05d5\u05e0\u05d8|\u05e4\u05d9\u05e1)\b(?!/)\.?", re.I)


#: the number of a floor
FLOOR_NAME = re.compile(r"(?<!\w)(?:floor|level|piso|planta|nivel|\u05e9\u05d8\u05d0\u05e7)\s+(\d{1,2})(?!\w|[.,]\d)", re.I)


def lowest_in_digits(text: str) -> List[Tuple[int, int, int]]:
    """(value, start, end) in `text` itself of each figure in digits that `read` finds "least" or "soft" """
    out = []
    for m in re.finditer(rf"(?<![\w.,/-]){_N}(?!\w)", text):
        before = fold(text[:m.start()])
        after = fold(text[m.end():])
        if m.group(0).replace(",", "").isdigit() and (_LEAST_BEFORE.search(before) or _LEAST_AFTER.match(after) or _SOFT_BEFORE.search(before) or _SOFT_AFTER.match(after)):
            out.append((int(m.group(0).replace(",", "")), m.start(), m.end()))
    return out


_BARE: Set[str] = set()


def _bare() -> Set[str]:
    if not _BARE:
        _BARE.update(_stem(w) for w in _PLAIN)
        _BARE.update(_stem(w) for w in (*_ONES, *_TENS, *_HUNDRED))
    return _BARE


__all__ = ["Figure", "Mark", "UNKNOWN", "ASKS", "fold", "read", "things_asked", "place", "lowest_in_digits", "PROPERTY"]
