"""
quality_filter.py — Filtre qualité / sécurité autour du chatbot.

AVANT la réponse (precheck) — aucun appel IA si :
- la question est vide ou trop longue ;
- elle ressemble à une injection de prompt (security.detect_prompt_injection) ;
- elle décrit une situation critique (triage.detect_urgency_text) ;
- elle relève d'un domaine hors périmètre (pénal, famille, étrangers…).
Et dans tous les cas : masquage des données personnelles (n° de sécurité
sociale, IBAN, carte, téléphone, email) AVANT envoi à l'IA.

APRÈS la réponse (postcheck) :
- chaque article de loi cité doit être vérifié : présent dans les sources
  Légifrance fournies, dans le document analysé, ou confirmé par l'API
  Légifrance. Sinon il est signalé « non vérifié » dans le texte ;
- toute référence de jurisprudence (n° de pourvoi, ECLI, « Cass. … date »)
  est RETIRÉE : elle n'est jamais vérifiable ici et c'est le terrain
  d'hallucination le plus dangereux ;
- les formulations de conseil personnalisé (« vous devez », « signez »,
  « vous allez gagner »…) sont détectées ;
- un niveau de confiance final est calculé de façon déterministe.
Si la réponse viole une règle, chat_assistant.py la fait réécrire une fois.

Tout est déterministe (regex) : testable, rapide, sans coût.
"""

import re
from dataclasses import dataclass, field
from typing import Callable

import security
import triage

MAX_QUESTION_CHARS = 2000

# --------------------------------------------------------------------------
# AVANT : données personnelles
# --------------------------------------------------------------------------

_REDACTIONS = [
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b", re.I)),
    ("n° de sécurité sociale", re.compile(
        r"\b[12]\s?\d{2}\s?(?:0[1-9]|1[0-2]|[2-9]\d)\s?(?:\d{2}|2[AB])\s?\d{3}\s?\d{3}(?:\s?\d{2})?\b", re.I)),
    ("n° de carte bancaire", re.compile(r"\b(?:\d[ -]?){15,18}\d\b")),
    ("téléphone", re.compile(r"(?:\+33\s?|\b0)[1-9](?:[\s.-]?\d{2}){4}\b")),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
]

_HEALTH_RE = re.compile(
    r"\b(maladie|cancer|handicap\w*|depression|hospitalis\w*|enceinte|grossesse|vih|"
    r"arret maladie|invalidite|psychiatr\w*|traitement medical)\b"
)


def redact_personal_data(text: str) -> tuple[str, list[str]]:
    """Masque les identifiants. Retourne (texte_masqué, types_masqués)."""
    kinds = []
    for kind, rx in _REDACTIONS:
        text, n = rx.subn(f"[{kind} masqué]", text)
        if n:
            kinds.append(kind)
    return text, kinds


# --------------------------------------------------------------------------
# AVANT : périmètre
# --------------------------------------------------------------------------

# (motif sur texte normalisé, domaine de triage.DOMAINS)
_OUT_OF_SCOPE = [
    # Volontairement précis : « condamné à payer » existe aussi en civil,
    # « préfecture » ou « visa » ont des sens courants hors droit des étrangers.
    (r"\b(porter plainte|depot de plainte|casier judiciaire|tribunal correctionnel|"
     r"cour d'assises|prison|delit|poursuites penales|plainte penale)\b", "penal"),
    (r"\b(divorc\w*|garde des enfants|garde de mes enfants|residence alternee|pension alimentaire|"
     r"autorite parentale|adoption)\b", "famille"),
    (r"\b(titre de sejour|naturalisation|demande d'asile|regroupement familial)\b", "etrangers"),
    (r"\b(succession|heritage|heritier\w*|testament|donation)\b", "succession"),
    (r"\b(controle fiscal|redressement fiscal|declaration d'impots?|impot sur le revenu)\b", "fiscal"),
]
_OUT_OF_SCOPE_RX = [(re.compile(p), d) for p, d in _OUT_OF_SCOPE]


@dataclass
class PreCheck:
    allowed: bool
    kind: str                       # ok | empty | too_long | injection | critique | hors_perimetre
    message: str = ""
    text: str = ""                  # question masquée, à envoyer à l'IA
    redactions: list[str] = field(default_factory=list)
    health_warning: bool = False
    urgent: bool = False            # signal "urgent" (non bloquant)
    resources: list[triage.Resource] = field(default_factory=list)


def precheck_question(question: str) -> PreCheck:
    question = (question or "").strip()
    if not question:
        return PreCheck(False, "empty", "Votre question est vide.")
    if len(question) > MAX_QUESTION_CHARS:
        return PreCheck(
            False, "too_long",
            f"Question trop longue ({len(question)} caractères, maximum "
            f"{MAX_QUESTION_CHARS}). Résumez l'essentiel.",
        )
    if security.detect_prompt_injection(question):
        return PreCheck(
            False, "injection",
            "Cette demande ressemble à une tentative de modifier le fonctionnement "
            "de l'assistant. Reformulez votre question juridique.",
        )

    signals = triage.detect_urgency_text(question)
    critical = [s for s in signals if s.level == "critique"]
    if critical:
        keys = [k for s in critical for k in s.resources]
        return PreCheck(
            False, "critique",
            "Votre message évoque une situation qui nécessite une aide humaine "
            "immédiate. L'assistant ne peut pas vous répondre utilement : "
            "contactez sans attendre les services ci-dessous.",
            resources=[triage.R[k] for k in triage._dedupe(keys)],
        )

    norm = triage.normalize(question)
    for rx, domain_key in _OUT_OF_SCOPE_RX:
        if rx.search(norm):
            domain = triage.DOMAINS[domain_key]
            return PreCheck(
                False, "hors_perimetre",
                f"Votre question semble relever du domaine « {domain.label} », que "
                "cet assistant ne traite pas : les enjeux y sont trop personnels pour "
                "une information automatisée. Ces interlocuteurs gratuits peuvent "
                "vous aider :",
                resources=[triage.R[k] for k in domain.resources],
            )

    text, kinds = redact_personal_data(question)
    urgent_keys = [k for s in signals for k in s.resources]
    return PreCheck(
        True, "ok",
        text=text,
        redactions=kinds,
        health_warning=bool(_HEALTH_RE.search(norm)),
        urgent=bool(signals),
        resources=[triage.R[k] for k in triage._dedupe(urgent_keys)],
    )


# --------------------------------------------------------------------------
# APRÈS : références juridiques
# --------------------------------------------------------------------------

# Alias → nom officiel du code (tel qu'indexé par Légifrance).
_CODE_ALIASES = {
    "Code civil": [r"code civil", r"c\.\s?civ\.?"],
    "Code de commerce": [r"code de commerce", r"c\.\s?com\.?"],
    "Code du travail": [r"code du travail", r"c\.\s?trav\.?"],
    "Code de la consommation": [r"code de la consommation", r"c\.\s?consom\.?"],
    "Code de procédure civile": [r"code de proc[ée]dure civile", r"cpc\b"],
    "Code pénal": [r"code p[ée]nal"],
    "Code de la construction et de l'habitation": [r"code de la construction et de l'habitation", r"cch\b"],
    "Code des procédures civiles d'exécution": [r"code des proc[ée]dures civiles d'ex[ée]cution"],
    "Code de la propriété intellectuelle": [r"code de la propri[ée]t[ée] intellectuelle", r"cpi\b"],
    "Code général des impôts": [r"code g[ée]n[ée]ral des imp[ôo]ts", r"cgi\b"],
    "Code des assurances": [r"code des assurances"],
    "Code de la sécurité sociale": [r"code de la s[ée]curit[ée] sociale"],
}
_CODE_RX = [
    (name, re.compile(r"\b(?:" + "|".join(aliases) + r")", re.I))
    for name, aliases in _CODE_ALIASES.items()
]

_ARTICLE_RE = re.compile(
    r"\b(?:articles?|art\.)\s*((?:[LRDA]\.?\s?\*?)?\d+(?:[-–]\d+)*(?:\s?(?:bis|ter|quater)\b)?)",
    re.I,
)

_MONTHS = r"(?i:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre)"
# Sigles (CE, CA, Cass.) sensibles à la casse : sinon « ce contrat signé le
# 12 mars 2019 » serait pris pour une décision du Conseil d'État.
_JURIS_RE = re.compile(
    r"(?:\b(?i:pourvoi\s+)?n°\s?\d{2}-\d{2}\.\d{3}\b"
    r"|\bECLI:[A-Z]{2}:[A-Z]+:\d{4}:[\w.]+"
    r"|(?:\bCass\.|\b(?:Cass|CE|CA|CAA|CJUE)\b|\bCons\.\s?const\.?"
    r"|(?i:\bcour de cassation|\bconseil d'[ée]tat|\bcour d'appel))"
    r"[^\n]{0,60}?\b\d{1,2}(?:er)?\s+" + _MONTHS + r"\s+\d{4}"
    r"|\b(?i:arr[êe]t)\s+(?i:du\s+)?\d{1,2}(?:er)?\s+" + _MONTHS + r"\s+\d{4})"
)

_PRESCRIPTIVE = [
    r"\bvous devez\b", r"\bvous devriez\b", r"\bil faut que vous\b",
    r"\bje vous (?:conseille|recommande|suggere)\b", r"\bvous avez tout interet\b",
    r"\b(?:ne )?signez(?: pas)?\b", r"\b(?:ne )?payez(?: pas)?\b",
    r"\bvous (?:allez|allez forcement) gagner\b", r"\bvous gagnerez\b",
    r"\bvous avez raison\b", r"\bvous ne risquez rien\b", r"\baucun risque\b",
    r"\bc'est certain\b", r"\bsans aucun doute\b",
    # Pas « garanti » seul : « dépôt de garantie », « garantie des vices »…
    r"\bc'est garanti\b", r"\bresultat garanti\b",
]
_PRESCRIPTIVE_RX = [re.compile(p) for p in _PRESCRIPTIVE]

UNVERIFIED_MARK = " [⚠ référence non vérifiée]"
JURIS_REMOVED = "[référence de jurisprudence retirée : non vérifiable]"

_CONF_ORDER = ["faible", "moyenne", "haute"]


@dataclass
class LegalRef:
    raw: str
    num: str        # normalisé, ex. "L145-38"
    code: str       # nom officiel, ou "" si non identifié
    end: int        # position de fin dans le texte


def normalize_num(num: str) -> str:
    num = num.replace("–", "-").replace("*", "")
    return re.sub(r"[\s.]", "", num).upper()


def extract_article_refs(text: str) -> list[LegalRef]:
    refs = []
    for m in _ARTICLE_RE.finditer(text):
        window = text[m.end(): m.end() + 80]
        code = ""
        best = None
        for name, rx in _CODE_RX:
            cm = rx.search(window)
            if cm and (best is None or cm.start() < best):
                best, code = cm.start(), name
        refs.append(LegalRef(m.group(0), normalize_num(m.group(1)), code, m.end()))
    return refs


_NUM_PREFIX_RE = re.compile(r"\b([LRDA])\.?\s?\*?(?=\d)", re.I)


def _context_mentions(num: str, contexts: list[str]) -> bool:
    """Le numéro d'article figure-t-il dans un des textes fournis au modèle ?"""
    pattern = re.compile(r"(?<![\w-])" + re.escape(num) + r"(?![\w-])")
    for ctx in contexts:
        # « L. 145-38 » / « L 145-38 » → « L145-38 », comme normalize_num.
        joined = _NUM_PREFIX_RE.sub(r"\1", (ctx or "").replace("–", "-")).upper()
        if pattern.search(joined):
            return True
    return False


@dataclass
class QualityReport:
    text: str
    confidence: str
    verified_refs: list[str] = field(default_factory=list)
    unverified_refs: list[str] = field(default_factory=list)
    removed_jurisprudence: list[str] = field(default_factory=list)
    prescriptive: list[str] = field(default_factory=list)
    extra_sources: list = field(default_factory=list)   # Sources confirmées par Légifrance

    @property
    def violations(self) -> list[str]:
        v = []
        if self.unverified_refs:
            v.append("articles non vérifiables cités : " + ", ".join(self.unverified_refs))
        if self.removed_jurisprudence:
            v.append("références de jurisprudence citées : " + ", ".join(self.removed_jurisprudence))
        if self.prescriptive:
            v.append("formulations de conseil personnalisé : " + ", ".join(self.prescriptive))
        return v

    @property
    def needs_regeneration(self) -> bool:
        return bool(self.violations)

    @property
    def warnings(self) -> list[str]:
        w = []
        if self.unverified_refs:
            w.append(
                "Certaines références citées n'ont pas pu être vérifiées dans les "
                "textes officiels : ne vous y fiez pas sans contrôle."
            )
        if self.removed_jurisprudence:
            w.append("Des références de jurisprudence non vérifiables ont été retirées.")
        if self.prescriptive:
            w.append(
                "Cette réponse contient des formulations qui ressemblent à un conseil "
                "personnel : seul un professionnel peut vous conseiller sur votre cas."
            )
        return w


def postcheck_answer(
    answer: str,
    model_confidence: str,
    sources: list,
    context_texts: list[str],
    verifier: Callable[[str, str], object] | None = None,
) -> QualityReport:
    """
    Contrôle une réponse du modèle.

    Args:
        answer: texte de la réponse.
        model_confidence: confiance auto-déclarée par le modèle.
        sources: legifrance.Source fournies au modèle (font foi).
        context_texts: textes fournis au modèle (contrat, playbook) — un
            article qui y figure littéralement est considéré comme sourcé.
        verifier: fonction (code, num) -> Source | None (Légifrance), optionnelle.
    """
    # 1. Jurisprudence : retirée sans condition.
    removed = [m.group(0) for m in _JURIS_RE.finditer(answer)]
    text = _JURIS_RE.sub(JURIS_REMOVED, answer)

    # 2. Articles : vérifiés, sinon marqués.
    source_keys = {(normalize_num(s.num), s.code.lower()) for s in sources}
    source_nums = {normalize_num(s.num) for s in sources}
    verified, unverified, extra = [], [], []
    insertions = []
    for ref in extract_article_refs(text):
        label = f"art. {ref.num}" + (f" {ref.code}" if ref.code else "")
        ok = (
            (ref.num, ref.code.lower()) in source_keys
            or (not ref.code and ref.num in source_nums)
            or _context_mentions(ref.num, context_texts)
        )
        if not ok and verifier and ref.code:
            found = verifier(ref.code, ref.num)
            if found:
                ok = True
                extra.append(found)
        if ok:
            verified.append(label)
        else:
            unverified.append(label)
            insertions.append(ref.end)
    for pos in sorted(insertions, reverse=True):
        # Insertion après le numéro d'article (et le nom du code s'il suit
        # immédiatement) — on reste simple : juste après le numéro.
        text = text[:pos] + UNVERIFIED_MARK + text[pos:]

    # 3. Ton prescriptif.
    norm = triage.normalize(text)
    prescriptive = sorted({m.group(0) for rx in _PRESCRIPTIVE_RX for m in rx.finditer(norm)})

    # 4. Confiance finale (déterministe).
    conf = model_confidence if model_confidence in _CONF_ORDER else "faible"
    if not sources and not context_texts:
        conf = min(conf, "moyenne", key=_CONF_ORDER.index)
    if unverified or removed:
        conf = "faible"
    if prescriptive:
        conf = _CONF_ORDER[max(0, _CONF_ORDER.index(conf) - 1)]

    return QualityReport(
        text=text,
        confidence=conf,
        verified_refs=verified,
        unverified_refs=unverified,
        removed_jurisprudence=removed,
        prescriptive=prescriptive,
        extra_sources=extra,
    )
