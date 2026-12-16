"""
Détection automatique du type de contrat à partir du texte extrait, par
recherche de mots-clés caractéristiques — aucun appel API, résultat immédiat
dès l'upload du PDF (voir app.py).

Choix assumé : une heuristique simple par mots-clés plutôt qu'un appel IA de
classification. Avantages : gratuit, instantané ("dès l'upload"), et
transparent — on peut expliquer à l'utilisateur QUELS mots-clés ont motivé
la détection, ce qu'un appel modèle ne permettrait pas aussi facilement.
En cas de doute, l'utilisateur peut toujours forcer le type manuellement
avant de lancer l'analyse (voir app.py).
"""

from dataclasses import dataclass, field

from analyzer import CONTRACT_TYPES, DEFAULT_CONTRACT_TYPE

# Mots-clés caractéristiques par type, recherchés en minuscules dans le texte
# extrait. Choisis pour leur spécificité (peu de risque de faux positif d'un
# type vers un autre) plutôt que pour leur exhaustivité.
KEYWORDS = {
    "bail_commercial": [
        "bail commercial", "preneur", "bailleur", "pas-de-porte",
        "renouvellement du bail", "local commercial", "révision triennale",
        "déplafonnement", "loi pinel",
    ],
    "nda": [
        "accord de confidentialité", "non-disclosure", "nda",
        "partie divulgatrice", "partie réceptrice", "informations confidentielles",
        "obligation de confidentialité", "secret des affaires",
    ],
    "prestation": [
        "contrat de prestation", "prestataire", "cahier des charges",
        "livrables", "maîtrise d'œuvre", "bon de commande",
        "prestation de services", "maître d'ouvrage",
    ],
    "cgv_cgu": [
        "conditions générales de vente", "conditions générales d'utilisation",
        "cgv", "cgu", "consommateur", "code de la consommation",
        "droit de rétractation", "données personnelles", "rgpd",
    ],
    "bail_habitation": [
        "bail d'habitation", "résidence principale", "6 juillet 1989", "89-462",
        "logement meublé", "locaux d'habitation", "indice de référence des loyers",
        "état des lieux", "dépôt de garantie", "locataire",
    ],
    "contrat_travail": [
        "contrat de travail", "salarié", "employeur", "période d'essai",
        "convention collective", "rémunération brute", "durée du travail",
        "contrat à durée indéterminée", "contrat à durée déterminée",
        "heures supplémentaires",
    ],
    "devis_travaux": [
        "devis", "assurance décennale", "siret", "main d'œuvre", "main d'oeuvre",
        "chantier", "validité du devis", "bon pour accord", "travaux", "acompte",
    ],
}


@dataclass
class DetectionResult:
    contract_type: str
    label: str
    confidence: str  # "haute" | "moyenne" | "faible" | "aucune"
    matched_keywords: list[str] = field(default_factory=list)
    scores: dict[str, int] = field(default_factory=dict)


def detect(text: str) -> DetectionResult:
    """
    Détecte le type de contrat le plus probable à partir de son texte.

    Retourne DEFAULT_CONTRACT_TYPE ("general") avec confidence="aucune" si
    aucun mot-clé ne matche — le playbook générique reste applicable à tout
    contrat qui ne correspond à aucun des 4 types spécifiques.
    """
    text_lower = text.lower()

    scores: dict[str, int] = {}
    matches_by_type: dict[str, list[str]] = {}
    for contract_type, keywords in KEYWORDS.items():
        matched = [kw for kw in keywords if kw in text_lower]
        scores[contract_type] = len(matched)
        matches_by_type[contract_type] = matched

    best_type = max(scores, key=scores.get)
    best_score = scores[best_type]

    if best_score == 0:
        return DetectionResult(
            contract_type=DEFAULT_CONTRACT_TYPE,
            label=CONTRACT_TYPES[DEFAULT_CONTRACT_TYPE]["label"],
            confidence="aucune",
            matched_keywords=[],
            scores=scores,
        )

    sorted_scores = sorted(scores.values(), reverse=True)
    second_best = sorted_scores[1] if len(sorted_scores) > 1 else 0

    if best_score >= 3 and best_score > second_best:
        confidence = "haute"
    elif best_score > second_best:
        confidence = "moyenne"
    else:
        confidence = "faible"  # égalité entre au moins deux types

    return DetectionResult(
        contract_type=best_type,
        label=CONTRACT_TYPES[best_type]["label"],
        confidence=confidence,
        matched_keywords=matches_by_type[best_type],
        scores=scores,
    )
