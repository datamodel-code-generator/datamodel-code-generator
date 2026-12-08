"""The singular of a plural noun, as inflect 7.5.0 finds it, or with the two rules inflect 7.6.0 added.

This is a port of the ``singular_noun`` path of inflect 7.5.0 (https://github.com/jaraco/inflect, ``engine``'s
``singular_noun``, ``_sinoun`` and the tables they read) and two rules of 7.6.0, which keep a word that has no plural
form (``keep_singular_words``): a word ending in ``ss`` has no singular, and seven more uncountable endings are their
own singular. inflect is MIT licensed, Copyright (C) 2010 Paul Dyson;
its licence text is in ``LICENSES/inflect.txt`` at the root of this project and in the installed distribution's
licence files.

The port answers what a new ``inflect.engine()`` answers: no user-defined nouns, the neuter gender, inflect's default
classical modes (only ``names`` on) and no count. The tables hold the values inflect's module computes for them
(the pronouns resolved for the neuter gender), and the rules run in inflect's order, so every text gets the singular
inflect 7.5.0 returns, or ``False`` where it has none. A rule inflect only reaches under other settings is left out.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TypeAlias

    SingularNoun: TypeAlias = Callable[[str], str | Literal[False]]
    """A function giving the singular of a plural noun, or ``False`` where it has none."""

_SI_SB_OIS_OI_CASE: Final = frozenset({"Bolshois", "Hanois"})
_PL_SB_UNINFLECTED_COMPLETE: Final = frozenset({
    "tuna",
    "salmon",
    "mackerel",
    "trout",
    "bream",
    "sea-bass",
    "sea bass",
    "carp",
    "cod",
    "flounder",
    "whiting",
    "moose",
    "graffiti",
    "djinn",
    "samuri",
    "offspring",
    "pence",
    "quid",
    "hertz",
    "breeches",
    "britches",
    "pajamas",
    "pyjamas",
    "clippers",
    "gallows",
    "hijinks",
    "headquarters",
    "pliers",
    "scissors",
    "testes",
    "herpes",
    "pincers",
    "shears",
    "proceedings",
    "trousers",
    "cantus",
    "coitus",
    "nexus",
    "contretemps",
    "corps",
    "debris",
    "siemens",
    "mumps",
    "diabetes",
    "jackanapes",
    "series",
    "species",
    "subspecies",
    "rabies",
    "chassis",
    "innings",
    "news",
    "mews",
    "haggis",
})
_PL_SB_UNINFLECTED_CAPS: Final = frozenset({
    "Portuguese",
    "Amoyese",
    "Borghese",
    "Congoese",
    "Faroese",
    "Foochowese",
    "Genevese",
    "Genoese",
    "Gilbertese",
    "Hottentotese",
    "Kiplingese",
    "Kongoese",
    "Lucchese",
    "Maltese",
    "Nankingese",
    "Niasese",
    "Pekingese",
    "Piedmontese",
    "Pistoiese",
    "Sarawakese",
    "Shavese",
    "Vermontese",
    "Wenchowese",
    "Yengeese",
})
_PL_SB_C_US_US: Final = frozenset({"status", "apparatus", "prospectus", "sinus", "hiatus", "impetus", "plexus"})
_PL_PREP_LIST_DA: Final = frozenset({
    "about",
    "above",
    "across",
    "after",
    "among",
    "around",
    "at",
    "athwart",
    "before",
    "behind",
    "below",
    "beneath",
    "beside",
    "besides",
    "between",
    "betwixt",
    "beyond",
    "but",
    "by",
    "during",
    "except",
    "for",
    "from",
    "in",
    "into",
    "near",
    "of",
    "off",
    "on",
    "onto",
    "out",
    "over",
    "since",
    "till",
    "to",
    "under",
    "until",
    "unto",
    "upon",
    "with",
    "de",
    "du",
    "da",
})
_SI_SB_USES_USE_CASE: Final = frozenset({"Betelgeuses", "Duses", "Meuses", "Syracuses", "Toulouses"})
_SI_SB_USES_USE: Final = frozenset({
    "abuses",
    "applauses",
    "blouses",
    "carouses",
    "causes",
    "chartreuses",
    "clauses",
    "contuses",
    "douses",
    "excuses",
    "fuses",
    "grouses",
    "hypotenuses",
    "masseuses",
    "menopauses",
    "misuses",
    "muses",
    "overuses",
    "pauses",
    "peruses",
    "profuses",
    "recluses",
    "reuses",
    "ruses",
    "souses",
    "spouses",
    "suffuses",
    "transfuses",
    "uses",
})
_SI_SB_IES_IE_CASE: Final = frozenset({
    "Addies",
    "Aggies",
    "Allies",
    "Amies",
    "Angies",
    "Annies",
    "Annmaries",
    "Archies",
    "Arties",
    "Aussies",
    "Barbies",
    "Barries",
    "Basies",
    "Bennies",
    "Bernies",
    "Berties",
    "Bessies",
    "Betties",
    "Billies",
    "Blondies",
    "Bobbies",
    "Bonnies",
    "Bowies",
    "Brandies",
    "Bries",
    "Brownies",
    "Callies",
    "Carnegies",
    "Carries",
    "Cassies",
    "Charlies",
    "Cheries",
    "Christies",
    "Connies",
    "Curies",
    "Dannies",
    "Debbies",
    "Dixies",
    "Dollies",
    "Donnies",
    "Drambuies",
    "Eddies",
    "Effies",
    "Ellies",
    "Elsies",
    "Eries",
    "Ernies",
    "Essies",
    "Eugenies",
    "Fannies",
    "Flossies",
    "Frankies",
    "Freddies",
    "Gillespies",
    "Goldies",
    "Gracies",
    "Guthries",
    "Hallies",
    "Hatties",
    "Hetties",
    "Hollies",
    "Jackies",
    "Jamies",
    "Janies",
    "Jannies",
    "Jeanies",
    "Jeannies",
    "Jennies",
    "Jessies",
    "Jimmies",
    "Jodies",
    "Johnies",
    "Johnnies",
    "Josies",
    "Julies",
    "Kalgoorlies",
    "Kathies",
    "Katies",
    "Kellies",
    "Kewpies",
    "Kristies",
    "Laramies",
    "Lassies",
    "Lauries",
    "Leslies",
    "Lessies",
    "Lillies",
    "Lizzies",
    "Lonnies",
    "Lories",
    "Lorries",
    "Lotties",
    "Louies",
    "Mackenzies",
    "Maggies",
    "Maisies",
    "Mamies",
    "Marcies",
    "Margies",
    "Maries",
    "Marjories",
    "Matties",
    "McKenzies",
    "Melanies",
    "Mickies",
    "Millies",
    "Minnies",
    "Mollies",
    "Mounties",
    "Nannies",
    "Natalies",
    "Nellies",
    "Netties",
    "Ollies",
    "Ozzies",
    "Pearlies",
    "Pottawatomies",
    "Reggies",
    "Richies",
    "Rickies",
    "Robbies",
    "Ronnies",
    "Rosalies",
    "Rosemaries",
    "Rosies",
    "Roxies",
    "Rushdies",
    "Ruthies",
    "Sadies",
    "Sallies",
    "Sammies",
    "Scotties",
    "Selassies",
    "Sherries",
    "Sophies",
    "Stacies",
    "Stefanies",
    "Stephanies",
    "Stevies",
    "Susies",
    "Sylvies",
    "Tammies",
    "Terries",
    "Tessies",
    "Tommies",
    "Tracies",
    "Trekkies",
    "Valaries",
    "Valeries",
    "Valkyries",
    "Vickies",
    "Virgies",
    "Willies",
    "Winnies",
    "Wylies",
    "Yorkies",
})
_SI_SB_IES_IE: Final = frozenset({
    "aeries",
    "baggies",
    "belies",
    "biggies",
    "birdies",
    "bogies",
    "bonnies",
    "boogies",
    "bookies",
    "bourgeoisies",
    "brownies",
    "budgies",
    "caddies",
    "calories",
    "camaraderies",
    "cockamamies",
    "collies",
    "cookies",
    "coolies",
    "cooties",
    "coteries",
    "crappies",
    "curies",
    "cutesies",
    "dogies",
    "eyries",
    "floozies",
    "footsies",
    "freebies",
    "genies",
    "goalies",
    "groupies",
    "hies",
    "jalousies",
    "junkies",
    "kiddies",
    "laddies",
    "lassies",
    "lies",
    "lingeries",
    "magpies",
    "menageries",
    "mommies",
    "movies",
    "neckties",
    "newbies",
    "nighties",
    "oldies",
    "organdies",
    "overlies",
    "pies",
    "pinkies",
    "pixies",
    "potpies",
    "prairies",
    "quickies",
    "reveries",
    "rookies",
    "rotisseries",
    "softies",
    "sorties",
    "species",
    "stymies",
    "sweeties",
    "ties",
    "underlies",
    "unties",
    "veggies",
    "vies",
    "yuppies",
    "zombies",
})
_SI_SB_OES_OE_CASE: Final = frozenset({
    "Chloes",
    "Crusoes",
    "Defoes",
    "Faeroes",
    "Ivanhoes",
    "Joes",
    "McEnroes",
    "Moes",
    "Monroes",
    "Noes",  # codespell:ignore noes
    "Poes",
    "Roscoes",
    "Tahoes",
    "Tippecanoes",
    "Zoes",
})
_SI_SB_OES_OE: Final = frozenset({
    "aloes",
    "backhoes",
    "canoes",
    "does",
    "floes",
    "foes",
    "hoes",
    "mistletoes",
    "oboes",
    "pekoes",
    "roes",
    "sloes",
    "throes",
    "tiptoes",
    "toes",
    "woes",
})
_SI_SB_SSES_SSE_CASE: Final = frozenset({"Hesses", "Jesses", "Larousses", "Matisses"})
_SI_SB_SSES_SSE: Final = frozenset({"bouillabaisses", "crevasses", "demitasses", "impasses", "mousses", "posses"})
_SI_SB_SINGULAR_S_COMPLETE: Final = frozenset({
    "acropolises",
    "aegises",
    "aliases",
    "asbestoses",
    "bathoses",
    "biases",
    "bronchitises",
    "bursitises",
    "caddises",
    "cannabises",
    "canvases",
    "chaoses",
    "cosmoses",
    "daises",
    "digitalises",
    "epidermises",
    "ethoses",
    "eyases",
    "gases",
    "glottises",
    "hubrises",
    "ibises",
    "lenses",
    "mantises",
    "marquises",
    "metropolises",
    "pathoses",
    "pelvises",
    "polises",
    "rhinoceroses",
    "sassafrases",
    "trellises",
    "ephemerises",
    "irises",
    "clitorises",
    "chrysalises",
    "epididymises",
})
_SI_SB_Z_ZES: Final = frozenset({"quartzes", "topazes"})
_SI_SB_ZZES_ZZ: Final = frozenset({"buzzes", "fizzes", "frizzes", "razzes"})
_SI_SB_CHES_CHE_CASE: Final = frozenset({
    "Andromaches",
    "Apaches",
    "Blanches",
    "Comanches",
    "Nietzsches",
    "Porsches",
    "Roches",
})
_SI_SB_CHES_CHE: Final = frozenset({
    "aches",
    "avalanches",
    "backaches",
    "bellyaches",
    "caches",
    "cloches",
    "creches",
    "douches",
    "earaches",
    "fiches",
    "headaches",
    "heartaches",
    "microfiches",
    "niches",
    "pastiches",
    "psyches",
    "quiches",
    "stomachaches",
    "toothaches",
    "tranches",
})
_SI_SB_XES_XE: Final = frozenset({"annexes", "axes", "deluxes", "pickaxes"})
_SI_SB_VES_VE_CASE: Final = frozenset({"Clives", "Palmolives"})
_SI_SB_VES_VE: Final = frozenset({
    "interweaves",
    "weaves",
    "olives",
    "bivalves",
    "dissolves",
    "resolves",
    "salves",
    "twelves",
    "valves",
})
_SI_SB_U_O_OS_COMPLETE: Final = frozenset({"ISOs", "NATOs", "NCOs", "NGOs", "ados", "otos"})
_SI_SB_ES_IS: Final = frozenset({
    "amanuenses",
    "amniocenteses",
    "analyses",
    "antitheses",
    "apotheoses",
    "arterioscleroses",
    "atheroscleroses",
    "axes",
    "catalyses",
    "catharses",
    "chasses",
    "cirrhoses",
    "cocces",
    "crises",
    "diagnoses",
    "dialyses",
    "diereses",
    "electrolyses",
    "emphases",
    "exegeses",
    "geneses",
    "halitoses",
    "hydrolyses",
    "hypnoses",
    "hypotheses",
    "hystereses",
    "metamorphoses",
    "metastases",
    "misdiagnoses",
    "mitoses",
    "mononucleoses",
    "narcoses",
    "necroses",
    "nemeses",
    "neuroses",
    "oases",
    "osmoses",
    "osteoporoses",
    "paralyses",
    "parentheses",
    "parthenogeneses",
    "periphrases",
    "photosyntheses",
    "probosces",
    "prognoses",
    "prophylaxes",
    "prostheses",
    "preces",
    "psoriases",
    "psychoanalyses",
    "psychokineses",
    "psychoses",
    "scleroses",
    "scolioses",
    "sepses",
    "silicoses",
    "symbioses",
    "synopses",
    "syntheses",
    "taxes",
    "telekineses",
    "theses",  # codespell:ignore theses
    "thromboses",
    "tuberculoses",
    "urinalyses",
})
_SI_SB_U_LOUSE_LICE: Final = frozenset({"booklice", "grapelice", "lice", "woodlice"})
_PL_SB_UNINFLECTED_ENDINGS: Final = (
    "butter",
    "cash",
    "furniture",
    "information",
    "fish",
    "deer",
    "sheep",
    "nese",
    "rese",
    "lese",
    "mese",
    "pox",
    "craft",
    "ois",  # codespell:ignore ois
    "measles",
)
_UNCOUNTABLE_ENDINGS: Final = ("equipment", "luggage", "baggage", "jewelry", "machinery", "cutlery", "livestock")
"""The uncountable endings inflect 7.6.0 adds to ``_PL_SB_UNINFLECTED_ENDINGS``."""
_KEPT_UNINFLECTED_ENDINGS: Final = (*_PL_SB_UNINFLECTED_ENDINGS, *_UNCOUNTABLE_ENDINGS)
_SI_SB_U_MAN_MANS: Final = (
    "atamans",
    "caimans",
    "caymans",
    "cerimans",
    "desmans",
    "dolmans",
    "farmans",
    "harmans",
    "hetmans",
    "humans",
    "lemans",
    "ottomans",
    "shamans",
    "talismans",
)
_SI_SB_U_MAN_MANS_CAPS: Final = (
    "Alabamans",
    "Bahamans",
    "Burmans",
    "Germans",
    "Hiroshimans",
    "Limans",
    "Nakayamans",
    "Normans",
    "Oklahomans",
    "Panamans",
    "Romans",
    "Selmans",
    "Sonamans",
    "Tacomans",
    "Yakimans",
    "Yokohamans",
    "Yumans",
)
_SI_SB_U_CH_CHS: Final = ("czechs", "eunuchs", "stomachs")
_SI_SB_U_EX_ICES: Final = ("codices", "murices", "silices")
_SI_SB_U_IX_ICES: Final = ("radices", "helices")
_SI_SB_U_UM_A: Final = ("bacteria", "agenda", "desiderata", "errata", "strata", "data", "ova", "extrema", "candelabra")
_SI_SB_U_US_I: Final = ("alumni", "alveoli", "bacilli", "bronchi", "loci", "nuclei", "stimuli", "menisci", "sarcophagi")
_SI_SB_U_ON_A: Final = (
    "criteria",
    "perihelia",
    "aphelia",
    "phenomena",
    "prolegomena",
    "noumena",
    "organa",
    "asyndeta",
    "hyperbata",
)
_SI_SB_U_A_AE: Final = ("alumnae", "algae", "vertebrae", "personae", "vitae")
_SI_SB_SINGULAR_S_ENDINGS: Final = ("sses", "uses", "itises")
_SI_SB_U_O_OS_ENDINGS: Final = (
    "aficionados",
    "aggros",
    "albinos",
    "allegros",
    "ammos",
    "Antananarivos",
    "archipelagos",
    "armadillos",
    "autos",
    "avocados",
    "Bamakos",
    "Barquisimetos",
    "bimbos",
    "bingos",
    "Biros",
    "boleros",
    "Bolzanos",
    "bongos",
    "Botos",
    "burros",
    "Cairos",
    "cantos",
    "cappuccinos",
    "casinos",
    "cellos",
    "Chicagos",
    "Chimangos",
    "cilantros",
    "cochitos",
    "cocos",
    "Colombos",
    "Colorados",
    "commandos",
    "concertinos",
    "contangos",
    "credos",
    "crescendos",
    "cyanos",
    "demos",
    "dittos",
    "Dracos",
    "dynamos",
    "embryos",
    "Esperantos",
    "espressos",
    "euros",
    "falsettos",
    "Faros",
    "fiascos",
    "Filipinos",
    "flamencos",
    "furiosos",
    "generalissimos",
    "Gestapos",
    "ghettos",
    "gigolos",
    "gizmos",
    "Greensboros",
    "gringos",
    "Guaiaberos",
    "guanos",
    "gumbos",
    "gyros",
    "hairdos",
    "hippos",
    "Idahos",
    "impetigos",
    "infernos",
    "infos",
    "intermezzos",
    "intertrigos",
    "Iquicos",
    "jumbos",
    "juntos",
    "Kakapos",
    "kilos",
    "Kinkimavos",
    "Kokakos",
    "Kosovos",
    "Lesothos",
    "liberos",
    "libidos",
    "librettos",
    "lidos",
    "Lilos",
    "limbos",
    "limos",
    "linenos",
    "lingos",
    "linos",
    "livedos",
    "locos",
    "logos",
    "lumbagos",
    "machos",
    "macros",
    "mafiosos",
    "magnetos",
    "magnificos",
    "Majuros",
    "Malabos",
    "manifestos",
    "Maputos",
    "Maracaibos",
    "medicos",
    "memos",
    "metros",
    "Mexicos",
    "micros",
    "Milanos",
    "Monacos",
    "monos",
    "Montenegros",
    "Moroccos",
    "Muqdishos",
    "myos",
    "neutrinos",
    "Ningbos",
    "octavos",
    "oreganos",
    "Orinocos",
    "Orlandos",
    "Oslos",
    "pantos",
    "Paramaribos",
    "Parduscos",
    "pedalos",
    "photos",
    "pimentos",
    "pintos",
    "plecos",
    "Plutos",
    "pogos",
    "polos",
    "ponchos",
    "Porto-Novos",
    "Portos",
    "pros",
    "psychos",
    "pueblos",
    "quartos",
    "Quitos",
    "repos",
    "rhinos",
    "risottos",
    "rococos",
    "rondos",
    "Sacramentos",
    "saddos",
    "sagos",
    "salvos",
    "Santiagos",
    "Sapporos",
    "Sarajevos",
    "scherzandos",
    "scherzos",
    "silos",
    "siroccos",
    "sombreros",
    "staccatos",
    "sternos",
    "stuccos",
    "stylos",
    "sumos",
    "Taikos",
    "technos",
    "terrazzos",
    "testudos",
    "timpanos",
    "tiros",
    "tobaccos",
    "Togos",
    "Tokyos",
    "toreros",
    "Torinos",
    "Torontos",
    "torsos",
    "tremolos",
    "typos",
    "tyros",
    "ufos",
    "UNESCOs",
    "vaqueros",
    "vermicellos",
    "versos",
    "vibratos",
    "violoncellos",
    "Virgos",
    "weirdos",
    "WHOs",  # codespell:ignore whos
    "WTOs",
    "Yamoussoukros",
    "yo-yos",
    "zeros",
    "Zibos",
    "solos",
    "sopranos",
    "bassos",
    "altos",
    "contraltos",
    "tempos",
    "pianos",
    "virtuosos",
)
_SI_SB_IRREGULAR_CAPS: Final = {"Romanies": "Romany", "Jerrys": "Jerry", "Marys": "Mary", "Roma": "Rom"}
_SI_SB_IRREGULAR: Final = {
    "children": "child",
    "loaves": "loaf",
    "monies": "money",
    "mongooses": "mongoose",
    "oxen": "ox",
    "graffiti": "graffito",
    "trilbys": "trilby",
    "numina": "numen",
    "atmas": "atman",
    "sabretooths": "sabretooth",
    "sabertooths": "sabertooth",
    "lowlifes": "lowlife",
    "flatfoots": "flatfoot",
    "tenderfoots": "tenderfoot",
    "romanies": "romany",
    "jerries": "jerry",
    "maries": "mary",
    "talouses": "talouse",
    "roma": "rom",
    "carmina": "carmen",
    "genera": "genus",
    "mythoi": "mythos",
    "testes": "testis",
    "yeses": "yes",
    "chilis": "chili",
    "chilies": "chili",
    "brothers": "brother",
    "brethren": "brother",
    "infinities": "infinity",
    "infinity": "infinity",
    "lores": "lore",
    "lore": "lore",
    "hoofs": "hoof",
    "hooves": "hoof",
    "beefs": "beef",
    "beeves": "beef",
    "thiefs": "thief",
    "thieves": "thief",
    "cows": "cow",
    "kine": "cow",
    "octopuses": "octopus",
    "octopodes": "octopus",
    "genies": "genie",
    "genii": "genie",
    "ganglions": "ganglion",
    "ganglia": "ganglion",
    "turfs": "turf",
    "turves": "turf",
    "occiputs": "occiput",
    "occipita": "occiput",
    "corpuses": "corpus",
    "corpora": "corpus",
    "opuses": "opus",
    "opera": "opus",
    "penises": "penis",
    "penes": "penis",
    "atlases": "atlas",
    "atlantes": "atlas",
}
_SI_SB_IRREGULAR_COMPOUND: Final = {"prima donnas": "prima donna", "prime donne": "prima donna"}
_SI_PRON_NOM: Final = {
    "we": "I",
    "ourselves": "myself",
    "you": "you",
    "yourselves": "yourself",
    "they": "it",
    "themselves": "itself",
    "ours": "mine",
    "yours": "yours",
    "theirs": "its",
}
_SI_PRON_ACC: Final = {
    "us": "me",
    "ourselves": "myself",
    "you": "you",
    "yourselves": "yourself",
    "them": "it",
    "themselves": "itself",
}
_PL_SB_POSTFIX_ADJ_STEMS_RE: Final = re.compile(
    r"^(?:((?:(?:(?!major|lieutenant|brigadier|adjutant|.*star)\S+)(?=(?:-|\s+)general))|(?:(?:court)(?=(?:-|\s+)martial))|(?:(?:pound)(?=(?:-|\s+)force)))(.*))$",
    re.IGNORECASE,
)
_PARTITION_WORD: Final = re.compile(r"\A(\s*)(.+?)(\s*)\Z")

_LONG_COMPOUND_WORDS: Final = 3
"""A compound ending in an uninflected noun has its first word before a preposition singularized from this length."""
_PREPOSITIONAL_PARTS: Final = 3
"""A prepositional phrase has at least this many parts: a word, the preposition and what follows."""
_PREPOSITION_AND_PRONOUN: Final = 2
"""A pronoun after a preposition (``to them``) is a phrase of exactly two words."""

_UNASSIMILATED: Final = (
    (_SI_SB_U_CH_CHS, -1, ""),
    (_SI_SB_U_EX_ICES, -4, "ex"),
    (_SI_SB_U_IX_ICES, -4, "ix"),
    (_SI_SB_U_UM_A, -1, "um"),
    (_SI_SB_U_US_I, -1, "us"),
    (_SI_SB_U_ON_A, -1, "on"),
    (_SI_SB_U_A_AE, -1, ""),
)
"""The plurals of unassimilated imports, with the end of the plural to keep and the singular ending to append."""
_SILENT_E_CASE: Final = _SI_SB_USES_USE_CASE | _SI_SB_IES_IE_CASE | _SI_SB_OES_OE_CASE | _SI_SB_SSES_SSE_CASE
"""Plurals that lose their ``s`` as written: inflect's ``-uses``, ``-ies``, ``-oes`` and ``-sses`` case tables."""
_SILENT_E: Final = _SI_SB_USES_USE | _SI_SB_IES_IE | _SI_SB_OES_OE | _SI_SB_SSES_SSE
"""Plurals that lose their ``s`` in lower case: inflect's ``-uses``, ``-ies``, ``-oes`` and ``-sses`` tables."""
_SIBILANT_ES: Final = _SI_SB_SINGULAR_S_COMPLETE | _SI_SB_Z_ZES | _SI_SB_ZZES_ZZ
"""Plurals that lose their ``es`` in lower case: inflect's ``-s`` singulars and ``-z`` tables."""


class _Words:
    """A word with its lower-cased form, its whitespace-separated parts and the last of them (inflect's ``Words``).

    ``keep_singular_words`` says whether the rules of inflect 7.6.0 that keep a word with no plural form apply. A word
    of whitespace only raises ``IndexError`` as inflect's does.
    """

    __slots__ = ("keep_singular_words", "last", "lowered", "split_")

    def __init__(self, word: str, *, keep_singular_words: bool) -> None:
        self.lowered = word.lower()
        self.split_ = word.split()
        self.last = self.split_[-1]
        self.keep_singular_words = keep_singular_words


def singular_noun(text: str, *, keep_singular_words: bool = False) -> str | Literal[False]:
    """Return the singular of the plural noun ``text`` with its surrounding whitespace, or ``False`` where it has none.

    Under ``keep_singular_words`` a word ending in ``ss`` has none (``Address``) and the uncountable endings of
    inflect 7.6.0 are their own singular (``Equipment``), as inflect 7.6.0 answers. A text of whitespace only (or
    none) comes back unchanged.
    """
    if (found := _PARTITION_WORD.search(text)) is None:
        return text
    word = found.group(2)
    if (singular := _sinoun(word, keep_singular_words=keep_singular_words)) is False:
        return False
    return f"{found.group(1)}{_postprocess(word, singular)}{found.group(3)}"


def singular_noun_keeping_singular_words(text: str) -> str | Literal[False]:
    """Return the singular of ``text`` as inflect 7.6.0 finds it: ``singular_noun`` under ``keep_singular_words``."""
    return singular_noun(text, keep_singular_words=True)


def _postprocess(orig: str, inflected: str) -> str:
    """Return ``inflected`` with the first of its ``a|b`` forms, each word in the case of the word of ``orig`` it is."""
    if "|" in inflected:
        forms = inflected.split("|")
        if len(forms[0].split(" ")) == len(forms[1].split(" ")):
            result = forms[0].split(" ")
        else:
            result = [part.split("|")[0] for part in inflected.split(" ")]
    else:
        result = inflected.split(" ")
    for index, word in enumerate(orig.split(" ")):
        if word == "I":
            continue
        if word.capitalize() == word:
            result[index] = result[index].capitalize()
        if word == word.upper():
            result[index] = result[index].upper()
    return " ".join(result)


def _sinoun(word: str, *, keep_singular_words: bool) -> str | Literal[False]:
    """Return the singular of ``word`` (its case fixed by the caller) or ``False``; the first rule answering decides."""
    if not word:
        return word
    if word in _SI_SB_OIS_OI_CASE:
        return word[:-1]
    words = _Words(word, keep_singular_words=keep_singular_words)
    for rule in _RULES:
        if (singular := rule(word, words)) is not None:
            return singular
    return False


def _uninflected(word: str, words: _Words) -> str | Literal[False] | None:
    """Uninflected plurals stay (``sheep``, ``Chinese``, ``-pox``); classical ``-us`` plurals have no singular."""
    if words.last.lower() in _PL_SB_UNINFLECTED_COMPLETE:
        if len(words.split_) >= _LONG_COMPOUND_WORDS:
            return _long_compound(words) or word
        return word
    endings = _KEPT_UNINFLECTED_ENDINGS if words.keep_singular_words else _PL_SB_UNINFLECTED_ENDINGS
    if word in _PL_SB_UNINFLECTED_CAPS or words.lowered.endswith(endings):
        return word
    if words.last.lower() in _PL_SB_C_US_US:
        return False
    return None


def _long_compound(words: _Words) -> str | None:
    """Return the compound with the word before its first preposition singularized (``men beyond sheep``).

    A word without a singular there raises ``TypeError`` as inflect's ``str.join`` does.
    """
    parts = words.split_
    for index in range(len(parts) - 1):
        if parts[index + 1] in _PL_PREP_LIST_DA:
            if (singular := _sinoun(parts[index], keep_singular_words=words.keep_singular_words)) is False:
                msg = f"sequence item {index}: expected str instance, bool found"
                raise TypeError(msg)
            return " ".join([*parts[:index], singular, *parts[index + 1 :]])
    return None


def _compound(word: str, words: _Words) -> str | None:
    """Compounds: a postfix adjective (``Governors General``) or a prepositional phrase (``mothers-in-law``)."""
    if (found := _PL_SB_POSTFIX_ADJ_STEMS_RE.search(word)) and found.group(2):
        return f"{_sinoun(found.group(1), keep_singular_words=words.keep_singular_words)}{found.group(2)}"
    for separator in (" ", "-"):
        if (
            singular := _prepositional_phrase(words.lowered, separator, keep_singular_words=words.keep_singular_words)
        ) is not None:
            return singular
    return None


def _prepositional_phrase(phrase: str, separator: str, *, keep_singular_words: bool) -> str | None:
    """Return ``phrase`` with the word before its first preposition singularized, or ``None`` without one.

    The parts before that word are joined by spaces, as inflect joins them.
    """
    parts = phrase.split(separator)
    if len(parts) < _PREPOSITIONAL_PARTS:
        return None
    pivot = next((index for index in range(1, len(parts) - 1) if parts[index] in _PL_PREP_LIST_DA), None)
    if pivot is None:
        return None
    transformed = _sinoun(parts[pivot - 1], keep_singular_words=keep_singular_words) or parts[pivot - 1]
    head = " ".join([*parts[: pivot - 1], separator.join([transformed, parts[pivot], ""])])
    return head + " ".join(parts[pivot + 1 :])


def _pronoun(_word: str, words: _Words) -> str | None:
    """Pronouns, also after a preposition (``to them``), in the neuter gender: lower case like inflect's."""
    lowered = words.lowered
    parts = lowered.split()
    if (
        len(parts) == _PREPOSITION_AND_PRONOUN
        and parts[0] in _PL_PREP_LIST_DA
        and parts[1] in _SI_PRON_ACC
        and lowered.startswith(parts[0])
        and lowered.endswith(parts[1])
    ):
        return f"{lowered[: -len(parts[1])]}{_SI_PRON_ACC[parts[1]]}"
    return _SI_PRON_NOM.get(lowered, _SI_PRON_ACC.get(lowered))


def _irregular(word: str, words: _Words) -> str | None:
    """Isolated irregular plurals (``children``, ``Romanies``, ``prime donne``)."""
    if (last := words.last) in _SI_SB_IRREGULAR_CAPS:
        return f"{word[: -len(last)]}{_SI_SB_IRREGULAR_CAPS[last]}"
    if (lowered_last := last.lower()) in _SI_SB_IRREGULAR:
        return f"{word[: -len(lowered_last)]}{_SI_SB_IRREGULAR[lowered_last]}"
    joined = " ".join(words.lowered.split("-")[-2:])
    if (key := joined.lower()) in _SI_SB_IRREGULAR_COMPOUND:
        return f"{word[: -len(joined)]}{_SI_SB_IRREGULAR_COMPOUND[key]}"
    return None


def _person(word: str, words: _Words) -> str | None:
    """``-quies``, ``-persons`` and ``-people``."""
    if words.lowered.endswith("quies"):
        return f"{word[:-3]}y"
    if words.lowered.endswith("persons"):
        return word[:-1]
    if words.lowered.endswith("people"):
        return f"{word[:-4]}rson"
    return None


def _irregular_family(word: str, words: _Words) -> str | None:
    """Families of irregular plurals: ``-mans`` of words like ``German``, ``-men``, ``-mice`` and ``-lice``."""
    lowered = words.lowered
    if lowered.endswith("mans") and (lowered.endswith(_SI_SB_U_MAN_MANS) or word.endswith(_SI_SB_U_MAN_MANS_CAPS)):
        return word[:-1]
    if lowered.endswith("men"):
        return f"{word[:-3]}man"
    if lowered.endswith("mice"):
        return f"{word[:-4]}mouse"
    if lowered in _SI_SB_U_LOUSE_LICE and len(lowered) == len(word):
        return f"{word[:-4]}louse"
    return None


def _irregular_body(word: str, words: _Words) -> str | None:
    """``-geese``, ``-teeth``, ``-feet`` and ``dice``."""
    lowered = words.lowered
    if lowered.endswith("geese"):
        return f"{word[:-5]}goose"
    if lowered.endswith("teeth"):
        return f"{word[:-5]}tooth"
    if lowered.endswith("feet"):
        return f"{word[:-4]}foot"
    if lowered == "dice":
        return "die"
    return None


def _unassimilated(word: str, words: _Words) -> str | None:
    """Unassimilated imports (``forceps``, ``protozoa``, ``codices``, ``data``)."""
    if words.lowered.endswith("ceps"):
        return word
    if words.lowered.endswith("zoa"):
        return f"{word[:-1]}on"
    for plurals, keep, ending in _UNASSIMILATED:
        if words.lowered.endswith(plurals):
            return f"{word[:keep]}{ending}"
    return None


def _silent_e(word: str, words: _Words) -> str | None:
    """Plurals of ``-use``, ``-ie``, ``-oe`` and ``-sse`` words lose their ``s``."""
    if words.lowered.endswith(("houses", "shoes")) or word in _SILENT_E_CASE or words.last.lower() in _SILENT_E:
        return word[:-1]
    return None


def _sibilant(word: str, words: _Words) -> str | None:
    """Plurals of words ending in ``s``, ``z``, ``ch`` or ``sh``."""
    lowered = words.lowered
    last = words.last.lower()
    if (
        last in _SIBILANT_ES
        or lowered.endswith(_SI_SB_SINGULAR_S_ENDINGS)
        or (lowered.endswith("eses") and word[0] == word[0].upper())
    ):
        return word[:-2]
    if lowered.endswith("zzes"):
        return word[:-3]
    if word in _SI_SB_CHES_CHE_CASE or last in _SI_SB_CHES_CHE:
        return word[:-1]
    if lowered.endswith(("ches", "shes")):
        return word[:-2]
    return None


def _x(word: str, words: _Words) -> str | None:
    """Plurals of ``-x`` and ``-xe`` words, and the ``-ves`` plurals of ``-ve`` words."""
    last = words.last.lower()
    if last in _SI_SB_XES_XE:
        return word[:-1]
    if words.lowered.endswith("xes"):
        return word[:-2]
    if word in _SI_SB_VES_VE_CASE or last in _SI_SB_VES_VE:
        return word[:-1]
    return None


def _ves(word: str, words: _Words) -> str | None:
    """``-ves`` plurals of ``-f`` and ``-fe`` words."""
    lowered = words.lowered
    if not lowered.endswith("ves"):
        return None
    if lowered[-5:-3] in {"el", "al", "ol", "ar"} or (lowered[-5:-3] == "ea" and word[-6:-5] != "d"):
        return f"{word[:-3]}f"
    if lowered[-5:-3] in {"ni", "li", "wi"}:
        return f"{word[:-3]}fe"
    return None


def _y(word: str, words: _Words) -> str | None:
    """Plurals of ``-y`` words: a vowel or a capital (a name) before ``ys``, else ``-ies``."""
    lowered = words.lowered
    if lowered.endswith(("ays", "eys", "iys", "oys", "uys")) or (lowered.endswith("ys") and word[0] == word[0].upper()):
        return word[:-1]
    if lowered.endswith("ies"):
        return f"{word[:-3]}y"
    return None


def _o(word: str, words: _Words) -> str | Literal[False] | None:
    """Plurals of ``-o`` words, the ``-es`` plurals of ``-is`` words and, at last, any other ``s``.

    Under ``keep_singular_words`` a word ending in ``ss`` has no singular.
    """
    lowered = words.lowered
    if lowered.endswith("os") and (
        words.last.lower() in _SI_SB_U_O_OS_COMPLETE
        or lowered.endswith((*_SI_SB_U_O_OS_ENDINGS, "aos", "eos", "ios", "oos", "uos"))
    ):
        return word[:-1]
    if lowered.endswith("oes"):
        return word[:-2]
    if word in _SI_SB_ES_IS:
        return f"{word[:-2]}is"
    if words.keep_singular_words and lowered.endswith("ss"):
        return False
    if lowered.endswith("s"):
        return word[:-1]
    return None


_RULES: Final[tuple[Callable[[str, _Words], str | Literal[False] | None], ...]] = (
    _uninflected,
    _compound,
    _pronoun,
    _irregular,
    _person,
    _irregular_family,
    _irregular_body,
    _unassimilated,
    _silent_e,
    _sibilant,
    _x,
    _ves,
    _y,
    _o,
)
"""The rules in inflect's order: a singular, ``False`` for none, or ``None`` to leave the word to the next rule."""
