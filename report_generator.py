"""
Génère le rapport PDF téléchargeable d'une analyse de contrat.

Le PDF est construit entièrement en mémoire (BytesIO) — jamais écrit sur
disque, cohérent avec le reste de l'application (voir SECURITY.md, §5).
"""

from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PRIMARY_HEX = "#1B3A6B"
RISK_HEX = {
    "Élevé": "#C0392B",
    "Moyen": "#B7791F",
    "Faible": "#1E8449",
}


def _esc(text: str) -> str:
    """Échappe le texte pour l'insérer sans risque dans le balisage reportlab."""
    return escape(text or "")


def generate_pdf_report(result: dict, contract_filename: str, analyzed_by: str) -> bytes:
    """
    Construit le rapport PDF d'audit et retourne son contenu binaire.

    Args:
        result: dict conforme à analyzer.ANALYSIS_SCHEMA (synthese,
            score_risque_global, clauses).
        contract_filename: nom du fichier contrat analysé (affiché en en-tête).
        analyzed_by: nom d'utilisateur ayant lancé l'analyse.

    Returns:
        Contenu binaire du PDF, prêt à passer à st.download_button.
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle", parent=styles["Title"], textColor=colors.HexColor(PRIMARY_HEX)
    )
    heading_style = ParagraphStyle(
        "ReportHeading",
        parent=styles["Heading2"],
        textColor=colors.HexColor(PRIMARY_HEX),
        spaceBefore=14,
        spaceAfter=6,
    )
    body_style = styles["BodyText"]
    small_style = ParagraphStyle(
        "Small", parent=styles["BodyText"], fontSize=8, textColor=colors.grey
    )

    contract_type_label = result.get("contract_type_label", "Non spécifié")
    elements = [
        Paragraph("Rapport d'audit de contrat", title_style),
        Paragraph(
            f"Contrat : {_esc(contract_filename)}<br/>"
            f"Type de contrat : {_esc(contract_type_label)}<br/>"
            f"Analysé par : {_esc(analyzed_by)}<br/>"
            f"Date : {datetime.now().strftime('%d/%m/%Y %H:%M')}",
            small_style,
        ),
        Spacer(1, 0.6 * cm),
    ]

    score = result.get("score_risque_global", "Inconnu")
    score_hex = RISK_HEX.get(score, "#555555")
    elements.append(Paragraph("Synthèse", heading_style))
    elements.append(
        Paragraph(
            f"<b>Score de risque global : "
            f"<font color='{score_hex}'>{_esc(score)}</font></b>",
            body_style,
        )
    )
    elements.append(Spacer(1, 0.2 * cm))
    elements.append(
        Paragraph(_esc(result.get("synthese", "Aucune synthèse disponible.")), body_style)
    )
    elements.append(Spacer(1, 0.6 * cm))

    clauses = result.get("clauses", [])
    elements.append(Paragraph("Tableau des risques", heading_style))

    table_data = [["Clause", "Niveau", "Texte extrait", "Problème identifié"]]
    for clause in clauses:
        table_data.append(
            [
                Paragraph(_esc(clause.get("nom", "")), body_style),
                clause.get("niveau_risque", ""),
                Paragraph(_esc(clause.get("texte_extrait") or "—"), body_style),
                Paragraph(_esc(clause.get("probleme", "")), body_style),
            ]
        )

    table = Table(
        table_data,
        colWidths=[3.2 * cm, 2 * cm, 5.5 * cm, 5.5 * cm],
        repeatRows=1,
    )
    table_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PRIMARY_HEX)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D0D5DD")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F4F7")]),
    ]
    for row_index, clause in enumerate(clauses, start=1):
        niveau = clause.get("niveau_risque")
        if niveau in RISK_HEX:
            table_style_cmds.append(
                ("TEXTCOLOR", (1, row_index), (1, row_index), colors.HexColor(RISK_HEX[niveau]))
            )
            table_style_cmds.append(
                ("FONTNAME", (1, row_index), (1, row_index), "Helvetica-Bold")
            )
    table.setStyle(TableStyle(table_style_cmds))
    elements.append(table)
    elements.append(Spacer(1, 0.6 * cm))

    clauses_a_risque = [c for c in clauses if c.get("niveau_risque") in ("Élevé", "Moyen")]
    if clauses_a_risque:
        elements.append(Paragraph("Propositions de reformulation", heading_style))
        for clause in clauses_a_risque:
            elements.append(Paragraph(f"<b>{_esc(clause.get('nom', ''))}</b>", body_style))
            elements.append(Paragraph(_esc(clause.get("recommandation", "")), body_style))
            elements.append(Spacer(1, 0.3 * cm))

    elements.append(Spacer(1, 1 * cm))
    elements.append(
        Paragraph(
            "Ce rapport est généré automatiquement par IA à titre indicatif. "
            "Il ne remplace pas une revue juridique par un professionnel.",
            small_style,
        )
    )

    doc.build(elements)
    return buffer.getvalue()
