"""
triage.py — Cadrage de la situation AVANT toute réponse de l'IA.

Logique 100 % déterministe (aucun appel IA) : instantanée, gratuite et
testable. Elle décide, à partir d'un court questionnaire, si l'assistant peut
répondre, et vers qui orienter l'utilisateur.

Trois niveaux :
- "critique" : danger immédiat (violences, garde à vue, détresse…).
               L'IA est BLOQUÉE ; seuls les numéros d'urgence s'affichent.
- "urgent"   : délai qui court, audience, expulsion, saisie… L'orientation
               vers un professionnel passe EN PREMIER ; l'information
               générale n'est accessible qu'après confirmation explicite.
- "normal"   : l'assistant peut répondre (information générale).

Indépendamment du niveau, un domaine hors périmètre (pénal, famille,
étrangers…) n'ouvre pas l'IA : orientation directe.
"""

import re
import unicodedata
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Ressources d'orientation (services publics et gratuits)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Resource:
    name: str
    description: str
    contact: str = ""
    url: str = ""


R = {
    "urgence_112": Resource("Urgences", "Danger immédiat (police, secours)", "17 ou 112 — SMS 114"),
    "violences": Resource(
        "Violences Femmes Info", "Écoute anonyme et gratuite, 24h/24", "3919"
    ),
    "enfance": Resource("Enfance en danger", "Gratuit, 24h/24", "119"),
    "suicide": Resource(
        "Prévention du suicide", "Écoute professionnelle, gratuite, 24h/24", "3114"
    ),
    "garde_a_vue": Resource(
        "Garde à vue — droit à un avocat",
        "Toute personne gardée à vue peut demander un avocat dès le début de la "
        "mesure, y compris un avocat commis d'office (gratuit) : il suffit de le "
        "demander à l'officier de police judiciaire.",
    ),
    "point_justice": Resource(
        "Point-justice (accès au droit)",
        "Consultations juridiques gratuites avec des professionnels, près de chez vous",
        "3039",
        "https://www.justice.fr",
    ),
    "avocat": Resource(
        "Trouver un avocat",
        "Annuaire national des avocats (Conseil national des barreaux)",
        url="https://www.cnb.avocat.fr",
    ),
    "aide_juridictionnelle": Resource(
        "Aide juridictionnelle",
        "Prise en charge totale ou partielle des frais d'avocat selon vos ressources",
        url="https://www.service-public.fr",
    ),
    "adil": Resource(
        "ADIL (logement)",
        "Conseil juridique gratuit sur le logement (bail, loyer, expulsion)",
        url="https://www.anil.org",
    ),
    "defenseur_droits": Resource(
        "Défenseur des droits",
        "Discriminations, relations avec les services publics, droits de l'enfant",
        "09 69 39 00 00",
        "https://www.defenseurdesdroits.fr",
    ),
    "signalconso": Resource(
        "SignalConso",
        "Signaler un problème avec une entreprise (consommation)",
        url="https://signal.conso.gouv.fr",
    ),
    "service_public": Resource(
        "Service-public.fr",
        "Fiches pratiques officielles sur vos droits et démarches",
        "3939",
        "https://www.service-public.fr",
    ),
    # --- Environnement et énergie ---
    "intoxication_co": Resource(
        "Suspicion d'intoxication au monoxyde de carbone",
        "Maux de tête, nausées, plusieurs personnes malades dans le même logement : "
        "aérez, arrêtez les appareils à combustion, sortez et appelez les secours.",
        "18 ou 112",
    ),
    "france_renov": Resource(
        "France Rénov'",
        "Service public de la rénovation de l'habitat : DPE, travaux, aides "
        "(conseil gratuit, prix d'un appel local)",
        "0 808 800 700",
        "https://france-renov.gouv.fr",
    ),
    "urbanisme_mairie": Resource(
        "Service urbanisme de la mairie",
        "Permis de construire, déclaration préalable de travaux et règlement "
        "d'urbanisme (PLU) applicable à votre terrain",
    ),
    "mairie": Resource(
        "Mairie",
        "Nuisances (bruit, odeurs), insalubrité ou pollution locale : le maire "
        "exerce des pouvoirs de police en matière de tranquillité et de salubrité",
    ),
}

# --------------------------------------------------------------------------
# Questionnaire
# --------------------------------------------------------------------------

PROFILES = {
    "particulier": "Particulier",
    "professionnel": "Professionnel / entreprise",
    "association": "Association",
}


@dataclass(frozen=True)
class Domain:
    label: str
    in_scope: bool
    resources: tuple[str, ...]


DOMAINS = {
    "contrat_pro": Domain(
        "Contrat professionnel (bail commercial, prestation, NDA, CGV)", True,
        ("avocat", "point_justice"),
    ),
    "logement": Domain("Logement (location, voisinage, copropriété)", True, ("adil", "point_justice")),
    "consommation": Domain(
        "Consommation (achat, abonnement, litige avec une entreprise)", True,
        ("signalconso", "point_justice", "service_public"),
    ),
    "travail": Domain("Travail (contrat, salaire, rupture)", True, ("point_justice", "avocat")),
    "environnement": Domain(
        "Environnement et énergie (DPE, rénovation, nuisances, pollution)", True,
        ("france_renov", "adil", "mairie", "point_justice"),
    ),
    "urbanisme": Domain(
        "Urbanisme et construction (permis, travaux, litige avec un artisan)", True,
        ("urbanisme_mairie", "adil", "point_justice"),
    ),
    "autre_contrat": Domain("Autre contrat ou obligation", True, ("point_justice", "avocat")),
    # Hors périmètre : enjeux trop lourds ou trop personnels pour une
    # information générale automatisée. Orientation directe.
    "famille": Domain(
        "Famille (divorce, garde d'enfants, pension)", False,
        ("point_justice", "avocat", "aide_juridictionnelle"),
    ),
    "penal": Domain(
        "Pénal (plainte, poursuites, garde à vue)", False,
        ("avocat", "point_justice", "aide_juridictionnelle"),
    ),
    "etrangers": Domain(
        "Droit des étrangers (titre de séjour, OQTF)", False,
        ("point_justice", "avocat", "defenseur_droits"),
    ),
    "succession": Domain("Succession, donation", False, ("point_justice", "avocat")),
    "fiscal": Domain("Impôts, contrôle fiscal", False, ("point_justice", "avocat", "service_public")),
    "autre": Domain("Autre / je ne sais pas", False, ("point_justice", "service_public")),
}

STAKES = {
    "faible": "Moins de 1 000 €",
    "moyen": "Entre 1 000 € et 10 000 €",
    "eleve": "Plus de 10 000 €",
    "non_financier": "Pas d'enjeu financier direct",
    "inconnu": "Je ne sais pas",
}

DEADLINES = {
    "aucun": "Non, aucune date limite",
    "plus_1_mois": "Oui, dans plus d'un mois",
    "moins_1_mois": "Oui, dans moins d'un mois",
    "moins_8_jours": "Oui, dans moins de 8 jours",
    "depasse": "Oui, et elle est peut-être déjà passée",
    "inconnu": "Je ne sais pas",
}

# Cases à cocher : situations qui imposent une orientation prioritaire.
URGENT_FLAGS = {
    "garde_a_vue": ("Moi ou un proche sommes en garde à vue", "critique", ("garde_a_vue", "avocat")),
    "violences": ("Je subis ou un proche subit des violences", "critique", ("urgence_112", "violences", "enfance")),
    "expulsion": ("Une expulsion de mon logement est prévue", "urgent", ("adil", "point_justice", "aide_juridictionnelle")),
    "audience": ("J'ai reçu une convocation au tribunal / une assignation", "urgent", ("avocat", "point_justice", "aide_juridictionnelle")),
    "saisie": ("Saisie sur salaire ou compte, commissaire de justice (huissier)", "urgent", ("point_justice", "avocat")),
    "licenciement": ("Licenciement ou rupture de contrat de travail en cours", "urgent", ("point_justice", "avocat")),
}

MAX_SUMMARY_CHARS = 1000

# --------------------------------------------------------------------------
# Détection d'urgence dans le texte libre
# --------------------------------------------------------------------------


def normalize(text: str) -> str:
    """Minuscules, sans accents, espaces simples — pour une recherche robuste."""
    text = unicodedata.normalize("NFD", text or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


# (motif regex sur texte normalisé, niveau, ressources, motif affiché)
_TEXT_SIGNALS = [
    (r"\b(suicid\w*|me tuer|en finir avec la vie|mettre fin a mes jours)\b", "critique",
     ("suicide", "urgence_112"), "détresse exprimée"),
    (r"\b(frapp\w*|violen\w*|me bat\b|nous bat\b|battue?s?\b|menace de mort)", "critique",
     ("urgence_112", "violences", "enfance"), "violences ou menaces"),
    # Signes d'intoxication seulement : une question sur l'obligation
    # d'installer un détecteur de monoxyde ne doit pas être bloquée.
    (r"\bintoxi\w*.{0,40}\b(monoxyde|co)\b"
     r"|\bmonoxyde\b.{0,60}\b(malades?|maux de tete|mal a la tete|nausee\w*|vomi\w*|evanoui\w*|"
     r"sonne\w*|declench\w*)\b", "critique",
     ("intoxication_co", "urgence_112"), "risque d'intoxication au monoxyde de carbone"),
    (r"\bharcel\w*", "urgent",
     ("point_justice", "defenseur_droits", "avocat"), "harcèlement"),
    (r"\bgarde a vue\b|\bgav\b|\bdefere\w*\b", "critique",
     ("garde_a_vue", "avocat"), "garde à vue"),
    (r"\bexpuls\w*|commandement de quitter", "urgent",
     ("adil", "point_justice", "aide_juridictionnelle"), "expulsion"),
    (r"\b(assignation|assigne\w*|convocation au tribunal|convoque\w* (au|devant le) tribunal|audience)\b", "urgent",
     ("avocat", "point_justice", "aide_juridictionnelle"), "procédure judiciaire en cours"),
    (r"\b(huissier|commissaire de justice|saisie|injonction de payer)\b", "urgent",
     ("point_justice", "avocat"), "recouvrement forcé"),
    (r"\b(licencie\w*|licenciement|entretien prealable|mise a pied)\b", "urgent",
     ("point_justice", "avocat"), "rupture du contrat de travail"),
    (r"\b(oqtf|obligation de quitter le territoire|reconduite a la frontiere)\b", "critique",
     ("avocat", "point_justice", "defenseur_droits"), "mesure d'éloignement"),
    # Volontairement restreint aux voies de recours : un « délai de
    # rétractation de 14 jours » (question conso banale) ne doit pas alerter.
    (r"\b(recours|faire appel|interjeter appel|former opposition|contester)\b.{0,60}"
     r"\b(demain|aujourd'hui|ce soir|expire\w*|[1-8] jours?)\b", "urgent",
     ("avocat", "point_justice"), "délai de recours qui court"),
]
_COMPILED_SIGNALS = [(re.compile(p), lvl, res, why) for p, lvl, res, why in _TEXT_SIGNALS]

_LEVEL_RANK = {"normal": 0, "urgent": 1, "critique": 2}


@dataclass
class UrgencySignal:
    level: str
    reason: str
    resources: tuple[str, ...]


def detect_urgency_text(text: str) -> list[UrgencySignal]:
    """Signaux d'urgence repérés dans un texte libre (résumé ou question)."""
    norm = normalize(text)
    return [
        UrgencySignal(level, why, res)
        for rx, level, res, why in _COMPILED_SIGNALS
        if rx.search(norm)
    ]


# --------------------------------------------------------------------------
# Évaluation
# --------------------------------------------------------------------------


@dataclass
class Situation:
    profile: str = "particulier"
    domain: str = "autre"
    summary: str = ""
    has_document: bool = False
    stakes: str = "inconnu"
    deadline: str = "inconnu"
    flags: list[str] = field(default_factory=list)


@dataclass
class TriageResult:
    level: str                      # "normal" | "urgent" | "critique"
    in_scope: bool
    reasons: list[str]
    resources: list[Resource]
    ai_allowed: bool                # l'IA peut répondre sans autre condition
    ai_allowed_after_ack: bool      # l'IA peut répondre si l'utilisateur confirme

    @property
    def blocked(self) -> bool:
        return not self.ai_allowed and not self.ai_allowed_after_ack


def _dedupe(keys) -> list[str]:
    seen, out = set(), []
    for key in keys:
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def assess(situation: Situation) -> TriageResult:
    level = "normal"
    reasons: list[str] = []
    resource_keys: list[str] = []

    def raise_to(new_level: str, reason: str, keys) -> None:
        nonlocal level
        if _LEVEL_RANK[new_level] > _LEVEL_RANK[level]:
            level = new_level
        reasons.append(reason)
        resource_keys.extend(keys)

    for flag in situation.flags:
        if flag in URGENT_FLAGS:
            label, flag_level, keys = URGENT_FLAGS[flag]
            raise_to(flag_level, label, keys)

    for signal in detect_urgency_text(situation.summary):
        raise_to(signal.level, f"Votre description évoque : {signal.reason}", signal.resources)

    if situation.deadline in ("moins_8_jours", "depasse"):
        raise_to("urgent", "Une date limite est très proche ou peut-être dépassée", ("avocat", "point_justice"))

    if situation.stakes == "eleve" and situation.deadline == "moins_1_mois":
        raise_to("urgent", "Enjeu financier important avec une échéance proche", ("avocat", "point_justice"))

    domain = DOMAINS.get(situation.domain, DOMAINS["autre"])
    if not domain.in_scope:
        reasons.append(
            f"Le domaine « {domain.label} » dépasse ce que cet assistant peut "
            "traiter de façon fiable."
        )
    resource_keys.extend(domain.resources)

    if situation.stakes == "eleve" and level == "normal":
        resource_keys.insert(0, "avocat")

    resources = [R[k] for k in _dedupe(resource_keys) if k in R]

    ai_allowed = domain.in_scope and level == "normal"
    ai_allowed_after_ack = domain.in_scope and level == "urgent"

    return TriageResult(
        level=level,
        in_scope=domain.in_scope,
        reasons=reasons,
        resources=resources,
        ai_allowed=ai_allowed,
        ai_allowed_after_ack=ai_allowed_after_ack,
    )


def situation_context(situation: Situation) -> str:
    """Résumé compact du cadrage, transmis à l'IA comme DONNÉE de contexte."""
    domain = DOMAINS.get(situation.domain, DOMAINS["autre"])
    return (
        f"Profil : {PROFILES.get(situation.profile, situation.profile)}\n"
        f"Domaine : {domain.label}\n"
        f"Enjeu financier : {STAKES.get(situation.stakes, situation.stakes)}\n"
        f"Échéance : {DEADLINES.get(situation.deadline, situation.deadline)}\n"
        f"Description : {situation.summary[:MAX_SUMMARY_CHARS] or '(non renseignée)'}"
    )
