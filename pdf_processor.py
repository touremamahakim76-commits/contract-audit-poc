"""
Traitement des fichiers PDF : validation de sécurité à l'upload, extraction
de texte page par page, et découpage en morceaux (chunks) exploitables par
le moteur d'analyse IA.

Le fichier téléversé n'est jamais écrit sur disque : `PdfReader` et les
contrôles ci-dessous opèrent directement sur l'objet file-like en mémoire
fourni par Streamlit (`UploadedFile`).
"""

from pypdf import PdfReader
from pypdf.errors import PdfReadError

# Approximation grossière : ~4 caractères par token (français/anglais).
# Suffisant pour décider quand découper un contrat avant envoi à l'API.
CHARS_PER_TOKEN_ESTIMATE = 4
DEFAULT_MAX_TOKENS_PER_CHUNK = 3000

# --------------------------------------------------------------------------
# Contrôles de sécurité à l'upload.
# --------------------------------------------------------------------------

MAX_PDF_SIZE_BYTES = 20 * 1024 * 1024  # 20 Mo (version complète)
# Plafond de la version complète. La démo applique en plus une limite de
# 2 Mo (security.MAX_PDF_BYTES_DEMO), vérifiée avant d'arriver ici. Doit
# rester synchronisé avec `maxUploadSize` dans .streamlit/config.toml et
# avec security.MAX_PDF_BYTES_FULL. Le vrai plafond de sécurité contre un
# document pathologique est MAX_CHUNKS_PER_DOCUMENT dans analyzer.py, pas
# cette limite de taille brute.
PDF_MAGIC_BYTES = b"%PDF-"

# Marqueurs PDF forts et rares en usage légitime, associés à des vecteurs
# d'attaque connus (JavaScript embarqué, lancement de programme externe).
# Détection heuristique par recherche d'octets — ce n'est pas un antivirus
# et cela ne garantit pas l'absence de toute menace. Volontairement limité
# à des marqueurs à faible taux de faux positifs : des indicateurs plus
# larges comme les pièces jointes (/EmbeddedFile) ou les actions à
# l'ouverture (/OpenAction) sont courants dans des contrats légitimes
# (annexes, formulaires) et ne sont donc pas bloqués ici.
SUSPICIOUS_PDF_MARKERS = (b"/JavaScript", b"/JS", b"/Launch")


class PDFProcessingError(Exception):
    """Levée lorsque le PDF est illisible, vide, corrompu, ou rejeté par les contrôles de sécurité."""


def validate_pdf_upload(
    uploaded_file, max_size_bytes: int = MAX_PDF_SIZE_BYTES
) -> None:
    """
    Contrôles de sécurité effectués AVANT tout traitement du fichier :
    1. Taille maximale.
    2. Type réel du fichier via sa signature binaire (magic bytes), pas
       seulement son extension ou son type MIME déclaré par le navigateur
       (tous deux falsifiables côté client).
    3. Recherche de marqueurs PDF à risque (JavaScript embarqué, actions
       de lancement de programme).

    Le curseur du fichier est remis à zéro après lecture pour que
    `extract_text_from_pdf` puisse ensuite le relire depuis le début.

    Raises:
        PDFProcessingError: si le fichier est trop volumineux, n'est pas
            un PDF valide, ou contient un marqueur à risque.
    """
    size = getattr(uploaded_file, "size", None)
    if size is not None and size > max_size_bytes:
        raise PDFProcessingError(
            "Le fichier dépasse la taille maximale autorisée "
            f"({max_size_bytes // (1024 * 1024)} Mo)."
        )

    raw_bytes = uploaded_file.read()
    uploaded_file.seek(0)

    # Filet de sécurité si `size` n'était pas disponible (objet file-like
    # autre que Streamlit UploadedFile, ex. lors de tests).
    if len(raw_bytes) > max_size_bytes:
        raise PDFProcessingError(
            "Le fichier dépasse la taille maximale autorisée "
            f"({max_size_bytes // (1024 * 1024)} Mo)."
        )

    if not raw_bytes.startswith(PDF_MAGIC_BYTES):
        raise PDFProcessingError(
            "Ce fichier n'est pas un PDF valide (signature de fichier incorrecte). "
            "Renommer un fichier en .pdf ne suffit pas à en faire un PDF."
        )

    found_markers = [
        marker.decode() for marker in SUSPICIOUS_PDF_MARKERS if marker in raw_bytes
    ]
    if found_markers:
        raise PDFProcessingError(
            "Ce PDF contient des éléments potentiellement dangereux "
            f"({', '.join(found_markers)}) et a été rejeté par précaution. "
            "Si vous êtes certain de sa provenance, faites-le d'abord vérifier "
            "par un antivirus avant de réessayer."
        )


def extract_text_from_pdf(uploaded_file) -> str:
    """
    Valide puis extrait le texte d'un PDF téléversé, page par page.

    Args:
        uploaded_file: fichier téléversé (objet file-like, ex. Streamlit UploadedFile).

    Returns:
        Le texte complet du contrat, pages concaténées.

    Raises:
        PDFProcessingError: si le fichier échoue aux contrôles de sécurité
            (taille, type, contenu suspect), est corrompu, vide, ou si
            aucun texte n'a pu être extrait (ex. PDF scanné sans couche texte).
    """
    validate_pdf_upload(uploaded_file)

    try:
        reader = PdfReader(uploaded_file)
    except PdfReadError as e:
        raise PDFProcessingError("Le fichier PDF semble corrompu ou illisible.") from e
    except Exception as e:
        raise PDFProcessingError(f"Impossible d'ouvrir le fichier PDF : {e}") from e

    if len(reader.pages) == 0:
        raise PDFProcessingError("Le fichier PDF ne contient aucune page.")

    pages_text = []
    for page in reader.pages:
        try:
            page_text = page.extract_text() or ""
        except Exception:
            # Une page corrompue ne doit pas bloquer l'extraction des autres.
            page_text = ""
        pages_text.append(page_text)

    full_text = "\n\n".join(pages_text).strip()

    if not full_text:
        raise PDFProcessingError(
            "Aucun texte n'a pu être extrait de ce PDF. "
            "Il s'agit probablement d'un document scanné sans couche de texte (OCR requis)."
        )

    return full_text


def estimate_token_count(text: str) -> int:
    """Estimation approximative du nombre de tokens d'un texte."""
    return len(text) // CHARS_PER_TOKEN_ESTIMATE


def split_text_into_chunks(
    text: str, max_tokens: int = DEFAULT_MAX_TOKENS_PER_CHUNK
) -> list[str]:
    """
    Découpe un texte en morceaux dont la taille estimée ne dépasse pas
    `max_tokens`, en respectant les frontières de paragraphes.

    Args:
        text: le texte complet à découper.
        max_tokens: taille maximale estimée (en tokens) par morceau.

    Returns:
        Une liste de morceaux de texte. Contient un seul élément si le
        texte tient déjà sous la limite.
    """
    if estimate_token_count(text) <= max_tokens:
        return [text]

    paragraphs = text.split("\n\n")
    max_chars = max_tokens * CHARS_PER_TOKEN_ESTIMATE

    chunks: list[str] = []
    current_chunk: list[str] = []
    current_length = 0

    for paragraph in paragraphs:
        paragraph_length = len(paragraph) + 2  # + séparateur "\n\n"

        if current_length + paragraph_length > max_chars and current_chunk:
            chunks.append("\n\n".join(current_chunk))
            current_chunk = []
            current_length = 0

        # Paragraphe isolé plus grand que la limite : découpage brut par caractères.
        if paragraph_length > max_chars:
            for i in range(0, len(paragraph), max_chars):
                chunks.append(paragraph[i : i + max_chars])
            continue

        current_chunk.append(paragraph)
        current_length += paragraph_length

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks
