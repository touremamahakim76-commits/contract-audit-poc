"""
Génère le rapport Word (.docx) complet d'une analyse en mode Approfondi.

Contrairement au rapport PDF (report_generator.py, disponible pour les deux
modes, format court), ce rapport est réservé au mode Approfondi : il exploite
les champs spécifiques à APPROFONDI_SCHEMA (reformulations complètes, repères
juridiques, clauses standards, clauses additionnelles, score pondéré) qui
n'existent pas en mode Rapide.

Construit entièrement en mémoire (BytesIO) — jamais écrit sur disque,
cohérent avec le reste de l'application (voir SECURITY.md, §5).
"""

from datetime import datetime
from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

PRIMARY_RGB = RGBColor(0x1B, 0x3A, 0x6B)
RISK_RGB = {
    "Élevé": RGBColor(0xC0, 0x39, 0x2B),
    "Moyen": RGBColor(0xB7, 0x79, 0x1F),
    "Faible": RGBColor(0x1E, 0x84, 0x49),
}


def _add_title(doc: Document, text: str) -> None:
    heading = doc.add_heading(text, level=0)
    for run in heading.runs:
        run.font.color.rgb = PRIMARY_RGB


def _add_heading(doc: Document, text: str) -> None:
    heading = doc.add_heading(text, level=1)
    for run in heading.runs:
        run.font.color.rgb = PRIMARY_RGB


def _add_labeled_paragraph(doc: Document, label: str, value: str, risk: str | None = None) -> None:
    p = doc.add_paragraph()
    run_label = p.add_run(f"{label} : ")
    run_label.bold = True
    run_value = p.add_run(value or "—")
    if risk and risk in RISK_RGB:
        run_value.font.color.rgb = RISK_RGB[risk]
        run_value.bold = True


def generate_docx_report(result: dict, contract_filename: str, analyzed_by: str) -> bytes:
    """
    Construit le rapport Word d'audit approfondi et retourne son contenu binaire.

    Args:
        result: dict conforme à analyzer.APPROFONDI_SCHEMA, avec la clé
            supplémentaire "score_pondere" (ajoutée par ContractAnalyzer.analyze).
        contract_filename: nom du fichier contrat analysé.
        analyzed_by: nom d'utilisateur ayant lancé l'analyse.

    Returns:
        Contenu binaire du .docx, prêt à passer à st.download_button.
    """
    doc = Document()

    _add_title(doc, "Rapport d'audit approfondi de contrat")

    contract_type_label = result.get("contract_type_label", "Non spécifié")
    meta = doc.add_paragraph()
    meta.add_run(f"Contrat : {contract_filename}\n").italic = True
    meta.add_run(f"Type de contrat : {contract_type_label}\n").italic = True
    meta.add_run(f"Analysé par : {analyzed_by}\n").italic = True
    meta.add_run(f"Date : {datetime.now().strftime('%d/%m/%Y %H:%M')}").italic = True

    # --- Synthèse et scores -------------------------------------------------
    _add_heading(doc, "Synthèse")
    score_global = result.get("score_risque_global", "Inconnu")
    _add_labeled_paragraph(doc, "Score de risque global", score_global, risk=score_global)
    score_pondere = result.get("score_pondere")
    if score_pondere is not None:
        _add_labeled_paragraph(
            doc, "Score de risque pondéré", f"{score_pondere} / 100"
        )
    doc.add_paragraph(result.get("synthese", "Aucune synthèse disponible."))

    # --- Analyse détaillée des clauses du playbook --------------------------
    _add_heading(doc, "Analyse détaillée des clauses du playbook")
    for clause in result.get("clauses", []):
        niveau = clause.get("niveau_risque", "Inconnu")
        sub = doc.add_heading(f"{clause.get('nom', 'Clause')} — {niveau}", level=2)
        for run in sub.runs:
            run.font.color.rgb = RISK_RGB.get(niveau, PRIMARY_RGB)

        _add_labeled_paragraph(doc, "Texte extrait", clause.get("texte_extrait") or "Non trouvé dans le contrat")
        _add_labeled_paragraph(doc, "Problème identifié", clause.get("probleme", ""))
        _add_labeled_paragraph(doc, "Recommandation", clause.get("recommandation", ""))

        doc.add_paragraph().add_run("Reformulation complète proposée :").bold = True
        reformulation_p = doc.add_paragraph(clause.get("reformulation_complete", ""))
        reformulation_p.paragraph_format.left_indent = Pt(18)

        doc.add_paragraph().add_run("Repère de pratique juridique française :").bold = True
        ref_p = doc.add_paragraph(clause.get("reference_juridique", ""))
        ref_p.paragraph_format.left_indent = Pt(18)
        ref_note = ref_p.add_run(" (repère général généré par IA — à vérifier par un juriste)")
        ref_note.italic = True
        ref_note.font.size = Pt(8)

    # --- Clauses standards ---------------------------------------------------
    clauses_standards = result.get("clauses_standards", [])
    if clauses_standards:
        _add_heading(doc, "Clauses standards généralement attendues")
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr = table.rows[0].cells
        hdr[0].text = "Clause"
        hdr[1].text = "Présente ?"
        hdr[2].text = "Observation"
        for clause in clauses_standards:
            row = table.add_row().cells
            row[0].text = clause.get("nom", "")
            row[1].text = "Oui" if clause.get("presente") else "Non"
            row[2].text = clause.get("observation", "")

    # --- Volet environnemental (informatif, hors score) ----------------------
    volet_env = result.get("volet_environnemental", [])
    if volet_env:
        _add_heading(doc, "Volet environnemental (informatif, hors score)")
        table = doc.add_table(rows=1, cols=3)
        table.style = "Light Grid Accent 1"
        hdr = table.rows[0].cells
        hdr[0].text = "Point"
        hdr[1].text = "Statut"
        hdr[2].text = "Observation"
        for item in volet_env:
            row = table.add_row().cells
            row[0].text = item.get("nom", "")
            row[1].text = item.get("statut", "")
            row[2].text = item.get("observation", "")

    # --- Clauses additionnelles détectées ------------------------------------
    clauses_additionnelles = result.get("clauses_additionnelles_detectees", [])
    if clauses_additionnelles:
        _add_heading(doc, "Autres clauses notables détectées")
        for clause in clauses_additionnelles:
            niveau = clause.get("niveau_risque", "Inconnu")
            sub = doc.add_heading(f"{clause.get('nom', 'Clause')} — {niveau}", level=2)
            for run in sub.runs:
                run.font.color.rgb = RISK_RGB.get(niveau, PRIMARY_RGB)
            _add_labeled_paragraph(doc, "Texte extrait", clause.get("texte_extrait", ""))
            _add_labeled_paragraph(doc, "Observation", clause.get("observation", ""))

    # --- Avertissement --------------------------------------------------------
    doc.add_paragraph()
    disclaimer = doc.add_paragraph()
    disclaimer.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = disclaimer.add_run(
        "Ce rapport est généré automatiquement par IA à titre indicatif, y compris "
        "les repères de pratique juridique. Il ne remplace pas une revue juridique "
        "par un professionnel et ne constitue pas une consultation juridique."
    )
    run.italic = True
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    buffer = BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
