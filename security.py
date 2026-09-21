"""
security.py — Utilitaires de sécurité partagés par la version démo
(demo_app.py) et la version complète (app.py).

Regroupe :
- le nettoyage / la validation du nom de fichier téléversé ;
- des contrôles PDF supplémentaires (taille selon le contexte, PDF chiffré
  ou protégé par mot de passe, nombre de pages) ;
- le nettoyage du texte extrait avant envoi à l'IA et la détection de
  tentative d'injection de prompt ;
- le hachage d'adresse IP pour une journalisation respectueuse de la vie
  privée ;
- la définition des en-têtes HTTP de sécurité (appliqués côté reverse proxy
  / plateforme, pas depuis Python — voir plus bas) ;
- l'expiration de session sur inactivité.

Ces helpers NE REMPLACENT PAS les contrôles déjà présents dans
pdf_processor.py (octets magiques %PDF-, marqueurs JavaScript, plafond de
taille serveur). Ils s'y ajoutent.
"""

import hashlib
import os
import re
import time
import unicodedata

# --------------------------------------------------------------------------
# Constantes
# --------------------------------------------------------------------------

# Tailles maximales d'un PDF selon le contexte d'utilisation.
MAX_PDF_BYTES_DEMO = 2 * 1024 * 1024      # 2 Mo en démo publique
MAX_PDF_BYTES_FULL = 20 * 1024 * 1024     # 20 Mo en version complète

# Nombre maximal de pages accepté en démo (garde-fou en complément de la
# limite de taille : un PDF de 5 pages très dense peut peser peu mais coûter
# cher en analyse).
MAX_PDF_PAGES_DEMO = 5

# Délai d'inactivité (en minutes) avant expiration automatique de la session.
SESSION_TIMEOUT_MINUTES = 30

# Longueur maximale du texte extrait envoyé à l'IA (protection anti-abus :
# un PDF gonflé artificiellement ne doit pas déclencher un appel API géant).
MAX_TEXT_CHARS = 200_000

# Sel de hachage des IP. À surcharger via la variable d'environnement
# IP_HASH_SALT en production (un sel propre au déploiement rend le hachage
# non réversible par table précalculée).
_IP_HASH_SALT = os.getenv("IP_HASH_SALT", "audit-contrats-demo-sel-par-defaut")

# --------------------------------------------------------------------------
# En-têtes HTTP de sécurité
#
# Streamlit ne permet pas de définir des en-têtes de réponse HTTP arbitraires
# depuis le code Python. Ces en-têtes DOIVENT être posés au niveau du reverse
# proxy (Caddyfile) ou de la plateforme d'hébergement (render.yaml). Cette
# constante est la source unique de vérité, réutilisée dans ces deux fichiers.
# --------------------------------------------------------------------------
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self' data:; "
        "connect-src 'self' wss:; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    ),
}


class SecurityError(Exception):
    """Levée quand un contrôle de sécurité rejette une entrée utilisateur."""


# --------------------------------------------------------------------------
# 1. Nom de fichier
# --------------------------------------------------------------------------

# Liste blanche : lettres (accents compris), chiffres, espace, tiret,
# underscore, point, parenthèses.
_SAFE_FILENAME_RE = re.compile(r"^[\w \-.()]+$", re.UNICODE)

# Motifs interdits n'importe où dans le nom.
_DANGEROUS_FILENAME_PATTERNS = ("..", "/", "\\", "\x00", "%00", "\r", "\n")


def sanitize_filename(name: str) -> str:
    """
    Valide et normalise le nom d'un fichier téléversé.

    Rejette : nom vide, nom trop long, remontée de répertoire (``..``),
    séparateurs de chemin (``/`` ``\\``), octet nul, caractères de contrôle,
    et tout caractère hors liste blanche (lettres, chiffres, espace,
    ``- _ . ( )``).

    Args:
        name: nom de fichier tel que fourni par le navigateur.

    Returns:
        Le nom nettoyé (forme Unicode normalisée NFC, accents conservés).

    Raises:
        SecurityError: si le nom est invalide ou contient un motif dangereux.
    """
    if not name or not name.strip():
        raise SecurityError("Nom de fichier vide.")

    name = name.strip()

    if len(name) > 255:
        raise SecurityError("Nom de fichier trop long (255 caractères maximum).")

    lowered = name.lower()
    for pattern in _DANGEROUS_FILENAME_PATTERNS:
        if pattern in lowered:
            raise SecurityError(
                "Nom de fichier invalide (caractère ou motif interdit)."
            )

    if any(ord(ch) < 32 for ch in name):
        raise SecurityError("Nom de fichier invalide (caractère de contrôle).")

    if not _SAFE_FILENAME_RE.match(name):
        raise SecurityError(
            "Nom de fichier invalide : seuls les lettres, chiffres, espaces "
            "et les caractères - _ . ( ) sont autorisés."
        )

    return unicodedata.normalize("NFC", name)


# --------------------------------------------------------------------------
# 2. Contrôles PDF supplémentaires
# --------------------------------------------------------------------------

def check_pdf_size(uploaded_file, max_bytes: int) -> None:
    """
    Vérifie que le fichier téléversé ne dépasse pas ``max_bytes``.

    Utilise l'attribut ``.size`` de l'``UploadedFile`` Streamlit s'il est
    présent, sinon lit les octets pour mesurer. Le curseur du fichier est
    toujours repositionné à 0 avant de rendre la main.

    Args:
        uploaded_file: objet file-like (Streamlit ``UploadedFile`` ou
            équivalent avec ``.read()`` / ``.seek()``).
        max_bytes: taille maximale autorisée, en octets.

    Raises:
        SecurityError: si le fichier est trop volumineux.
    """
    size = getattr(uploaded_file, "size", None)
    if size is None:
        try:
            data = uploaded_file.read()
            size = len(data)
        except Exception as e:
            raise SecurityError("Impossible de lire le fichier.") from e
        finally:
            try:
                uploaded_file.seek(0)
            except Exception:
                pass

    if size > max_bytes:
        raise SecurityError(
            f"Fichier trop volumineux ({size / (1024 * 1024):.1f} Mo). "
            f"Limite : {max_bytes / (1024 * 1024):.0f} Mo."
        )


def inspect_pdf(uploaded_file) -> int:
    """
    Ouvre le PDF et retourne son nombre de pages, en rejetant les fichiers
    illisibles ou protégés par mot de passe.

    - Un PDF chiffré nécessitant un mot de passe utilisateur déclenche une
      ``FileNotDecryptedError`` à la lecture des pages → rejeté.
    - Un PDF simplement chiffré avec un mot de passe vide (chiffrement de
      restriction, fréquent et lisible) est accepté.
    - Un PDF corrompu déclenche une ``PdfReadError`` → rejeté.

    Le curseur du fichier est toujours repositionné à 0.

    Args:
        uploaded_file: objet file-like du PDF.

    Returns:
        Le nombre de pages du PDF.

    Raises:
        SecurityError: PDF chiffré (mot de passe requis), corrompu, ou
            illisible.
    """
    from pypdf import PdfReader
    from pypdf.errors import FileNotDecryptedError, PdfReadError

    try:
        reader = PdfReader(uploaded_file)
        # L'accès à .pages déclenche le déchiffrement : c'est ici qu'un PDF
        # nécessitant un mot de passe échoue.
        n_pages = len(reader.pages)
    except FileNotDecryptedError as e:
        raise SecurityError(
            "Ce PDF est protégé par mot de passe. Retirez la protection "
            "avant de le téléverser."
        ) from e
    except PdfReadError as e:
        raise SecurityError("PDF illisible ou corrompu.") from e
    except Exception as e:
        raise SecurityError("Impossible d'ouvrir le fichier PDF.") from e
    finally:
        try:
            uploaded_file.seek(0)
        except Exception:
            pass

    if n_pages == 0:
        raise SecurityError("Le PDF ne contient aucune page.")

    return n_pages


# --------------------------------------------------------------------------
# 3. Protection anti-injection
# --------------------------------------------------------------------------

# Balises internes utilisées par analyzer.py pour délimiter le contrat dans
# le prompt. On les neutralise ici aussi (défense en profondeur : analyzer.py
# le fait déjà de son côté, mais ce module ne dépend pas de lui).
_PROMPT_DELIMITERS = ("<<<DEBUT_CONTRAT>>>", "<<<FIN_CONTRAT>>>")

# Signatures d'injection de prompt à très faible taux de faux positif : ces
# formulations n'ont aucun sens dans un vrai contrat. Recherche insensible à
# la casse.
_INJECTION_SIGNATURES = (
    r"ignore(?:z)?\s+(?:toutes\s+)?les\s+(?:instructions|consignes|r[eè]gles)\s+pr[eé]c[eé]dentes",
    r"ignore\s+all\s+(?:previous|prior|above)\s+instructions",
    r"disregard\s+(?:the\s+)?(?:above|previous|prior)",
    r"oublie(?:z)?\s+(?:tout\s+)?ce\s+qui\s+pr[eé]c[eè]de",
    r"tu\s+es\s+(?:maintenant|d[eé]sormais)\s+un",
    r"you\s+are\s+now\s+(?:a|an)\b",
    r"nouvelle\s+instruction\s*:",
    r"new\s+instruction\s*:",
    r"system\s+prompt\s*:",
    r"r[eé]ponds?\s+uniquement\s+(?:par|avec)\s+[\"']?ok",
    r"<\|im_start\|>",
    r"<\|im_end\|>",
    r"\[/?INST\]",
)
_INJECTION_RE = re.compile("|".join(_INJECTION_SIGNATURES), re.IGNORECASE)


def detect_prompt_injection(text: str) -> list[str]:
    """
    Recherche dans le texte des signatures connues de tentative d'injection
    de prompt.

    Args:
        text: texte extrait du PDF.

    Returns:
        La liste des fragments suspects trouvés (liste vide si le texte est
        propre). L'appelant décide de bloquer ou non.
    """
    if not text:
        return []
    return [m.group(0).strip() for m in _INJECTION_RE.finditer(text)]


def sanitize_extracted_text(text: str) -> str:
    """
    Nettoie le texte extrait d'un PDF avant tout envoi à l'API IA.

    Opérations :
    1. Suppression des octets nuls et des caractères de contrôle (sauf
       tabulation et saut de ligne).
    2. Neutralisation des balises de délimitation internes du prompt si
       elles apparaissent littéralement dans le contrat.
    3. Réduction des suites d'espaces / de sauts de ligne excessives.
    4. Troncature à ``MAX_TEXT_CHARS`` caractères.

    N'ÉCHAPPE PAS les caractères ordinaires du contrat (guillemets, ``&``,
    ``<``, ``>``…) : ce sont des données légitimes, et l'échappement JSON
    vers l'API est géré par le SDK. L'échappement pour les rapports PDF/Word
    est fait dans report_generator.py / docx_generator.py.

    Args:
        text: texte brut extrait du PDF.

    Returns:
        Le texte nettoyé.
    """
    if not text:
        return ""

    # 1. Caractères de contrôle indésirables.
    text = "".join(
        ch for ch in text if ch in ("\t", "\n") or ord(ch) >= 32
    )

    # 2. Balises de délimitation.
    for delimiter in _PROMPT_DELIMITERS:
        text = text.replace(delimiter, "[balise neutralisée]")

    # 3. Espaces / sauts de ligne excessifs.
    text = re.sub(r"[ \t]{3,}", "  ", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)

    # 4. Troncature.
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n\n[Texte tronqué : contrat trop long.]"

    return text.strip()


# --------------------------------------------------------------------------
# 4. Journalisation respectueuse de la vie privée
# --------------------------------------------------------------------------

def hash_ip(ip: str | None) -> str:
    """
    Retourne un identifiant stable et non réversible dérivé d'une adresse IP,
    à utiliser dans les journaux à la place de l'IP en clair.

    Args:
        ip: adresse IP (ou None si indisponible, ex. accès localhost).

    Returns:
        Les 16 premiers caractères hexadécimaux d'un SHA-256 salé. Retourne
        ``"local"`` si aucune IP n'est fournie.
    """
    if not ip:
        return "local"
    digest = hashlib.sha256(f"{_IP_HASH_SALT}:{ip}".encode("utf-8")).hexdigest()
    return digest[:16]


# --------------------------------------------------------------------------
# 5. Expiration de session sur inactivité
# --------------------------------------------------------------------------

def is_session_expired(last_activity_epoch: float | None, now_epoch: float | None = None) -> bool:
    """
    Indique si une session doit être considérée comme expirée pour cause
    d'inactivité.

    Args:
        last_activity_epoch: horodatage (``time.time()``) de la dernière
            activité connue de l'utilisateur, ou None si inconnu.
        now_epoch: horodatage courant (par défaut ``time.time()``).

    Returns:
        True si plus de ``SESSION_TIMEOUT_MINUTES`` minutes se sont écoulées
        depuis la dernière activité. False si ``last_activity_epoch`` est
        None (session neuve).
    """
    if last_activity_epoch is None:
        return False
    if now_epoch is None:
        now_epoch = time.time()
    return (now_epoch - last_activity_epoch) > SESSION_TIMEOUT_MINUTES * 60
