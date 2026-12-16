"""
Modèles de courriers à compléter — texte fixe, aucune IA.

Les modèles sont volontairement simples et neutres. Ils doivent être relus et
validés par un avocat avant toute mise en production (voir README). Chaque
document généré rappelle qu'il s'agit d'un modèle d'information générale.

Rien n'est conservé : le courrier est généré en mémoire et téléchargé.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

DISCLAIMER = (
    "Modèle d'information générale fourni sans garantie : vérifiez qu'il correspond à votre "
    "situation et faites-vous conseiller en cas de doute (point-justice, ADIL, association de "
    "consommateurs, avocat)."
)

SENDING_TIP = (
    "Envoyez ce courrier en lettre recommandée avec accusé de réception et gardez-en une copie, "
    "avec la preuve de dépôt."
)


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    multiline: bool = False
    help: str = ""


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    when: str
    fields: tuple[Field, ...]
    subject: str
    body: str


_SENDER = (
    Field("expediteur", "Vos nom et prénom"),
    Field("adresse_expediteur", "Votre adresse", multiline=True),
    Field("destinataire", "Nom du destinataire (entreprise ou propriétaire)"),
    Field("adresse_destinataire", "Adresse du destinataire", multiline=True),
    Field("ville", "Ville d'envoi"),
)

TEMPLATES: dict[str, Template] = {
    "retractation": Template(
        key="retractation",
        title="Rétractation d'un achat ou d'un contrat",
        when="Achat en ligne, par téléphone ou à domicile, dans les 14 jours.",
        fields=_SENDER + (
            Field("objet", "Bien ou service concerné"),
            Field("reference", "Numéro de commande ou de contrat"),
            Field("date_contrat", "Date de la commande ou de la réception", help="ex. : 3 décembre 2026"),
        ),
        subject="Exercice de mon droit de rétractation",
        body=(
            "Madame, Monsieur,\n\n"
            "Par la présente, je vous notifie ma rétractation du contrat portant sur {objet} "
            "(référence {reference}), conclu ou reçu le {date_contrat}, conformément aux "
            "articles L221-18 et suivants du Code de la consommation.\n\n"
            "Je vous demande de me rembourser l'intégralité des sommes versées, y compris les "
            "frais de livraison initiaux, dans un délai de 14 jours à compter de la réception "
            "de ce courrier.\n\n"
            "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées."
        ),
    ),
    "remboursement": Template(
        key="remboursement",
        title="Demande de remboursement",
        when="Produit non livré, défectueux ou service non rendu.",
        fields=_SENDER + (
            Field("objet", "Bien ou service concerné"),
            Field("reference", "Numéro de commande ou de facture"),
            Field("montant", "Montant demandé (€)"),
            Field("faits", "Ce qui s'est passé (dates, échanges)", multiline=True),
        ),
        subject="Demande de remboursement",
        body=(
            "Madame, Monsieur,\n\n"
            "Je reviens vers vous au sujet de {objet} (référence {reference}).\n\n"
            "{faits}\n\n"
            "En conséquence, je vous demande de me rembourser la somme de {montant} € dans un "
            "délai de 15 jours à compter de la réception de ce courrier.\n\n"
            "À défaut de réponse satisfaisante, je me réserve la possibilité de saisir le "
            "médiateur de la consommation compétent ou la juridiction compétente.\n\n"
            "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées."
        ),
    ),
    "conge_locataire": Template(
        key="conge_locataire",
        title="Résiliation du bail par le locataire (congé)",
        when="Vous quittez votre logement loué.",
        fields=_SENDER + (
            Field("adresse_logement", "Adresse du logement loué", multiline=True),
            Field("preavis", "Durée du préavis", help="1 mois ou 3 mois — voir l'onglet Calculs"),
            Field("motif", "Motif du préavis réduit (sinon laissez vide)",
                  help="ex. : logement en zone tendue, mutation, perte d'emploi…"),
        ),
        subject="Congé du logement loué",
        body=(
            "Madame, Monsieur,\n\n"
            "Je vous informe par la présente de ma décision de mettre fin au bail du logement "
            "situé {adresse_logement}.\n\n"
            "Mon préavis est de {preavis}{motif_phrase}. Il court à compter de la réception de "
            "ce courrier.\n\n"
            "Je vous propose de convenir ensemble d'une date pour l'état des lieux de sortie et "
            "la remise des clés. Je vous remercie de me restituer le dépôt de garantie dans les "
            "délais prévus par l'article 22 de la loi du 6 juillet 1989.\n\n"
            "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées."
        ),
    ),
    "depot_garantie": Template(
        key="depot_garantie",
        title="Mise en demeure : restitution du dépôt de garantie",
        when="Le propriétaire ne vous a pas rendu votre dépôt dans les délais.",
        fields=_SENDER + (
            Field("adresse_logement", "Adresse du logement loué", multiline=True),
            Field("date_cles", "Date de remise des clés"),
            Field("montant", "Montant du dépôt de garantie (€)"),
        ),
        subject="Mise en demeure — restitution du dépôt de garantie",
        body=(
            "Madame, Monsieur,\n\n"
            "J'ai quitté le logement situé {adresse_logement} et vous en ai remis les clés le "
            "{date_cles}. À ce jour, le dépôt de garantie de {montant} € ne m'a pas été restitué, "
            "alors que le délai prévu par l'article 22 de la loi n° 89-462 du 6 juillet 1989 est "
            "expiré.\n\n"
            "Je vous mets en demeure de me restituer cette somme dans un délai de 8 jours à compter "
            "de la réception de ce courrier. Je vous rappelle que la loi prévoit une majoration de "
            "10 % du loyer mensuel hors charges pour chaque mois de retard commencé.\n\n"
            "À défaut, je saisirai la commission départementale de conciliation ou le juge "
            "compétent.\n\n"
            "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées."
        ),
    ),
    "mise_en_demeure": Template(
        key="mise_en_demeure",
        title="Mise en demeure (litige général)",
        when="Une entreprise ou une personne ne respecte pas un engagement.",
        fields=_SENDER + (
            Field("engagement", "Ce qui était prévu (contrat, devis, commande…)", multiline=True),
            Field("manquement", "Ce qui n'a pas été fait", multiline=True),
            Field("demande", "Ce que vous demandez", multiline=True),
            Field("delai", "Délai accordé", help="ex. : 15 jours"),
        ),
        subject="Mise en demeure",
        body=(
            "Madame, Monsieur,\n\n"
            "{engagement}\n\n"
            "Or, à ce jour : {manquement}\n\n"
            "Par la présente, je vous mets en demeure de : {demande}, dans un délai de {delai} à "
            "compter de la réception de ce courrier.\n\n"
            "À défaut, je me réserve le droit d'engager toute démarche utile, amiable ou "
            "judiciaire, pour faire valoir mes droits.\n\n"
            "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées."
        ),
    ),
}


_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _clean(value: str) -> str:
    # Les champs sont du texte libre : on retire seulement les caractères de contrôle.
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", (value or "").strip())


def missing_fields(template: Template, values: dict) -> list[str]:
    optional = {"motif"}
    return [f.label for f in template.fields if f.key not in optional and not _clean(values.get(f.key, ""))]


def render_text(template: Template, values: dict, today: str) -> str:
    """Courrier complet en texte brut. Les champs vides restent visibles « [à compléter] »."""
    v = {k: _clean(x) for k, x in values.items()}
    v["date_jour"] = today
    motif = v.get("motif", "")
    v["motif_phrase"] = f", en raison du motif suivant : {motif} (justificatif joint)" if motif else ""

    def fill(text: str) -> str:
        return _PLACEHOLDER.sub(lambda m: v.get(m.group(1)) or "[à compléter]", text)

    lines = [
        v.get("expediteur") or "[Vos nom et prénom]",
        v.get("adresse_expediteur") or "[Votre adresse]",
        "",
        v.get("destinataire") or "[Destinataire]",
        v.get("adresse_destinataire") or "[Adresse du destinataire]",
        "",
        f"{v.get('ville') or '[Ville]'}, le {today}",
        "",
        "Lettre recommandée avec accusé de réception",
        f"Objet : {template.subject}",
        "",
        fill(template.body),
        "",
        v.get("expediteur") or "[Signature]",
    ]
    return "\n".join(lines)


def render_docx(text: str) -> bytes:
    """Même courrier au format Word, avec l'avertissement en pied de page."""
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    for line in text.split("\n"):
        p = doc.add_paragraph(line)
        if line.startswith("Objet :"):
            for run in p.runs:
                run.bold = True
    footer = doc.sections[0].footer.paragraphs[0]
    footer.text = DISCLAIMER
    for run in footer.runs:
        run.font.size = Pt(8)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
