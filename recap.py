"""
Fiche récapitulative PDF de la session — à emporter chez un professionnel.

Générée en mémoire à la demande, jamais écrite sur disque ni conservée.
Contenu : cadrage de la situation, niveau d'orientation, ressources utiles,
synthèse de l'analyse du contrat (si faite), questions et réponses.
"""

from __future__ import annotations

import os
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

LEVEL_LABEL = {
    "normal": "Information générale",
    "urgent": "Situation urgente : contacter un professionnel en priorité",
    "critique": "Situation critique : contacter les secours ou les services d'urgence",
}

# Police Unicode si disponible (accents étendus, autres alphabets) ;
# sinon Helvetica, limitée au jeu de caractères latin.
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
_font_name: str | None = None


def _font() -> str:
    global _font_name
    if _font_name is None:
        _font_name = "Helvetica"
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        for path in _FONT_CANDIDATES:
            if os.path.exists(path):
                try:
                    pdfmetrics.registerFont(TTFont("RecapSans", path))
                    _font_name = "RecapSans"
                    break
                except Exception:
                    continue
    return _font_name


def _p(text: str) -> str:
    return escape(text or "").replace("\n", "<br/>")


def build_recap_pdf(
    situation_text: str,
    level: str,
    resources: list,
    analysis: dict | None = None,
    contract_label: str = "",
    conversations: dict[str, list[dict]] | None = None,
    partner_name: str = "",
    facts: dict | None = None,
) -> bytes:
    font = _font()
    base = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=base["BodyText"], fontName=font, fontSize=10, leading=14)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=11, textColor=colors.grey)
    h1 = ParagraphStyle("h1", parent=body, fontSize=17, leading=21, textColor=colors.HexColor("#0F2A52"))
    h2 = ParagraphStyle("h2", parent=body, fontSize=12, leading=16, spaceBefore=10,
                        textColor=colors.HexColor("#2D5AA8"))
    q = ParagraphStyle("q", parent=body, textColor=colors.HexColor("#0F2A52"), spaceBefore=6)

    story = [
        Paragraph(_p(f"Fiche récapitulative — {partner_name or 'Assistant juridique'}"), h1),
        Paragraph(_p(f"Générée le {datetime.now().strftime('%d/%m/%Y à %H:%M')}. "
                     "Ce document n'est pas conservé par le service."), small),
        Spacer(1, 0.4 * cm),
        Paragraph("Votre situation", h2),
        Paragraph(_p(situation_text), body),
        Paragraph("Orientation", h2),
        Paragraph(_p(LEVEL_LABEL.get(level, level)), body),
    ]

    if facts:
        story.append(Paragraph("Informations retenues", h2))
        for label, value in facts.items():
            story.append(Paragraph(_p(f"• {label} : {value}"), body))

    if resources:
        story.append(Paragraph("Où trouver de l'aide", h2))
        for r in resources:
            line = f"• {r.name}"
            if getattr(r, "contact", ""):
                line += f" — {r.contact}"
            if getattr(r, "url", ""):
                line += f" — {r.url}"
            story.append(Paragraph(_p(line), body))

    if analysis:
        story.append(Paragraph(_p(f"Analyse du contrat{' — ' + contract_label if contract_label else ''}"), h2))
        story.append(Paragraph(_p(f"Niveau de vigilance : {analysis.get('score_risque_global', '?')}"), body))
        if analysis.get("synthese"):
            story.append(Paragraph(_p(analysis["synthese"]), body))
        for c in analysis.get("clauses", []):
            statut = "trouvée" if c.get("clause_trouvee", True) else "absente"
            story.append(Paragraph(_p(f"• {c.get('nom')} : {c.get('niveau_risque')} ({statut})"), body))
        env = analysis.get("volet_environnemental") or []
        if env:
            story.append(Paragraph("Volet environnemental (informatif)", h2))
            for e in env:
                story.append(Paragraph(_p(f"• {e.get('nom')} : {e.get('statut')}"), body))

    titles = {"general": "Questions générales", "contrat": "Questions sur le contrat"}
    for key, messages in (conversations or {}).items():
        if not messages:
            continue
        story.append(Paragraph(_p(titles.get(key, "Questions")), h2))
        for m in messages:
            if m["role"] == "user":
                story.append(Paragraph(_p("Question : " + m["content"]), q))
            else:
                story.append(Paragraph(_p(m["content"]), body))
                for n, sol in enumerate(m.get("solutions") or [], start=1):
                    line = f"Solution {n} : {sol.get('titre', '')} — {sol.get('explication', '')}"
                    if sol.get("base_legale"):
                        line += f" (base légale : {sol['base_legale']})"
                    story.append(Paragraph(_p(line), body))
                if m.get("next_step"):
                    story.append(Paragraph(_p("Prochaine étape : " + m["next_step"]), body))

    story += [
        Spacer(1, 0.6 * cm),
        Paragraph(_p(
            "Information juridique générale produite avec l'aide d'une intelligence artificielle. "
            "Elle ne remplace pas une consultation personnalisée : présentez cette fiche à un "
            "professionnel (point-justice, ADIL, avocat) pour un avis adapté à votre cas."
        ), small),
    ]

    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                      topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                      title="Fiche récapitulative").build(story)
    return buf.getvalue()
