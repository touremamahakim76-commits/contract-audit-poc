"""
Catégories « situations de vie » de l'accueil.

Le grand public ne pense pas en branches du droit (« droit des obligations »)
mais en situations (« mon propriétaire ne me rend pas ma caution »). Chaque
catégorie affiche la branche du droit en second plan et renvoie vers un
domaine du questionnaire de cadrage (triage.DOMAINS), qui décide si
l'assistant peut répondre ou s'il oriente directement vers un professionnel.
"""

from __future__ import annotations

from dataclasses import dataclass

import triage


@dataclass(frozen=True)
class Category:
    key: str
    title: str
    branch: str          # branche du droit, affichée en petit
    icon: str            # nom d'icône ui_theme.ICONS
    domain: str          # clé triage.DOMAINS
    examples: tuple[str, ...]


CATEGORIES: tuple[Category, ...] = (
    Category("logement", "Logement", "Droit immobilier, baux", "home", "logement",
             ("Mon propriétaire ne me rend pas mon dépôt de garantie.",
              "Mon logement est classé G au DPE : peut-on encore me le louer ?")),
    Category("travail", "Travail", "Droit du travail", "briefcase", "travail",
             ("Mon employeur ne m'a pas payé mes heures supplémentaires.",
              "Combien de temps peut durer ma période d'essai ?")),
    Category("achats", "Achats et argent", "Droit de la consommation", "cart", "consommation",
             ("Un site refuse de me rembourser un achat en ligne.",
              "Puis-je annuler un contrat signé à domicile ?")),
    Category("projets", "Projets et construction", "Urbanisme, construction", "hammer", "urbanisme",
             ("Je veux construire une extension de 30 m² : quelles démarches ?",
              "Mon artisan n'a pas terminé les travaux prévus au devis.")),
    Category("entreprise", "Entreprise", "Droit des affaires", "building", "contrat_pro",
             ("Un client refuse de payer ma facture.",
              "Que doit contenir un accord de confidentialité ?")),
    Category("environnement", "Environnement et voisinage", "Droit de l'environnement", "leaf",
             "environnement",
             ("Mon voisin fait du bruit toutes les nuits.",
              "Une marque écrit « 100 % écologique » : est-ce autorisé ?")),
    Category("famille", "Famille", "Droit de la famille", "family", "famille", ()),
    Category("justice", "Police et justice", "Droit pénal", "gavel", "penal", ()),
    Category("international", "Étranger et international", "Droit des étrangers", "globe",
             "etrangers", ()),
    Category("administration", "Impôts et administration", "Droit fiscal et administratif",
             "landmark", "fiscal", ()),
)

BY_KEY = {c.key: c for c in CATEGORIES}


def is_orientation_only(category: Category) -> bool:
    """Catégorie hors périmètre de l'IA : orientation directe vers un professionnel."""
    return not triage.DOMAINS[category.domain].in_scope


# Exemples mis en avant sur l'accueil : un clic remplit le questionnaire.
FEATURED_EXAMPLES: tuple[tuple[str, str], ...] = (
    ("logement", CATEGORIES[0].examples[0]),
    ("achats", CATEGORIES[2].examples[0]),
    ("projets", CATEGORIES[3].examples[0]),
)
