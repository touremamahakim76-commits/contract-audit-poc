"""
compliance.py — Positionnement légal et conformité de l'assistant public
(assistant_app.py). Réutilisé en partie par legal_gate.py.

Trois sujets, un seul endroit :

1. Positionnement « information juridique », pas « consultation juridique ».
   En France, donner à titre habituel une consultation juridique personnalisée
   est réservé aux professions réglementées (loi n° 71-1130 du 31 décembre
   1971, art. 54 et suivants). L'assistant se limite donc à de l'INFORMATION
   GÉNÉRALE et à de l'ORIENTATION. Ce cadrage doit être validé par un avocat
   avant toute mise en ligne — ce module n'en tient pas lieu.

2. Transparence IA (règlement européen sur l'IA, « AI Act », art. 50) :
   l'utilisateur doit être clairement informé qu'il échange avec un système
   d'IA. Le bandeau AI_DISCLOSURE est affiché à l'entrée ET en permanence.

3. RGPD : aucune conversation ni aucun contrat n'est stocké côté serveur ;
   seules des métadonnées (IP hachée, type d'action) sont journalisées. Les
   contenus transitent par l'API Gemini : le tier PAYANT est obligatoire en
   production (le tier gratuit autorise Google à réutiliser les contenus).

Variables d'environnement lues ici (voir .env.example) :
    APP_ENV              "production" active les contrôles bloquants.
    GEMINI_PAID_TIER     "true" confirme que la clé Gemini est en tier payant.
    EDITEUR_NOM          Nom de l'éditeur du service (mentions légales).
    EDITEUR_CONTACT      Email de contact / exercice des droits RGPD.
    HEBERGEUR            Hébergeur (défaut : Render, région Francfort).
    LAWYER_CONTACT_URL   Lien « Parler à un avocat » (partenaire, annuaire…).
"""

import logging
import os

import streamlit as st

_log = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Textes affichés
# --------------------------------------------------------------------------

AI_DISCLOSURE = (
    "🤖 **Vous échangez avec un système d'intelligence artificielle**, et non "
    "avec un avocat ou un juriste. Ses réponses sont générées automatiquement "
    "et peuvent contenir des erreurs."
)

POSITIONING = (
    "Cet assistant fournit de l'**information juridique générale** et vous "
    "**oriente** vers les bons interlocuteurs. Il ne donne **pas de "
    "consultation juridique** sur votre cas particulier et ne remplace pas un "
    "avocat ou un juriste."
)

ANSWER_FOOTER = (
    "Information générale générée par IA — ne constitue pas un avis juridique "
    "sur votre situation. Vérifiez auprès d'un professionnel avant toute décision."
)

# Durée de conservation affichée dans la politique de confidentialité. Doit
# rester cohérente avec security.SESSION_TIMEOUT_MINUTES et la rotation
# d'audit_log (5 Mo × 3 fichiers).
RETENTION_SESSION = "la durée de votre session (effacement après 30 minutes d'inactivité)"
RETENTION_LOGS = "12 mois maximum (journal technique, sans contenu)"

_DEFAULT_IP_SALT = "audit-contrats-demo-sel-par-defaut"


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def is_production() -> bool:
    return _env("APP_ENV").lower() == "production"


def lawyer_contact_url() -> str:
    return _env("LAWYER_CONTACT_URL")


# --------------------------------------------------------------------------
# Contrôles de déploiement
# --------------------------------------------------------------------------

def deployment_issues() -> list[str]:
    """
    Liste les problèmes de conformité de la configuration courante.

    En production (APP_ENV=production), chacun de ces points est BLOQUANT :
    l'assistant refuse de démarrer tant qu'ils ne sont pas réglés.
    """
    issues = []
    if _env("GEMINI_PAID_TIER").lower() != "true":
        issues.append(
            "La clé Gemini n'est pas déclarée en tier payant (GEMINI_PAID_TIER=true). "
            "Le tier gratuit autorise Google à réutiliser les contenus soumis : "
            "incompatible avec des situations juridiques de particuliers (RGPD)."
        )
    if _env("IP_HASH_SALT", _DEFAULT_IP_SALT) == _DEFAULT_IP_SALT:
        issues.append(
            "IP_HASH_SALT n'est pas défini : le hachage des IP utilise le sel par "
            "défaut, public dans le code source."
        )
    if not _env("EDITEUR_NOM") or not _env("EDITEUR_CONTACT"):
        issues.append(
            "Mentions légales incomplètes : EDITEUR_NOM et EDITEUR_CONTACT sont "
            "obligatoires (identification de l'éditeur, exercice des droits RGPD)."
        )
    return issues


def enforce_deployment_compliance() -> bool:
    """
    À appeler en début de page. Retourne False (et affiche l'erreur) si la
    configuration n'est pas conforme en production — l'appelant doit alors
    arrêter le rendu. Hors production, affiche seulement un avertissement.
    """
    issues = deployment_issues()
    if not issues:
        return True
    if is_production():
        st.error(
            "Service indisponible : la configuration du serveur n'est pas "
            "conforme. Contactez l'éditeur du service."
        )
        return False
    # Hors production : avertissement dans les journaux du serveur uniquement.
    # Les visiteurs n'ont pas à voir un message technique qui ne les concerne pas.
    for issue in issues:
        _log.warning("Configuration non conforme (bloquant si APP_ENV=production) : %s", issue)
    return True


# --------------------------------------------------------------------------
# Composants d'interface
# --------------------------------------------------------------------------

def render_ai_badge() -> None:
    """Rappel permanent de transparence IA (AI Act, art. 50)."""
    st.caption(
        "🤖 Assistant IA — information générale, pas un avis juridique. "
        "Ne saisissez pas de données inutiles (noms, numéros, santé)."
    )


def render_lawyer_button(label: str = "👩‍⚖️ Parler à un avocat") -> None:
    url = lawyer_contact_url()
    if url:
        st.link_button(label, url, use_container_width=True)
    else:
        st.link_button(
            label + " (annuaire national)",
            "https://www.cnb.avocat.fr",
            use_container_width=True,
        )


def render_privacy_page() -> None:
    """Politique de confidentialité et mentions légales (RGPD art. 13)."""
    editeur = _env("EDITEUR_NOM", "[ÉDITEUR À RENSEIGNER]")
    contact = _env("EDITEUR_CONTACT", "[CONTACT À RENSEIGNER]")
    hebergeur = _env("HEBERGEUR", "Render Services, Inc. — région Francfort (Union européenne)")

    st.header("Confidentialité et mentions légales")
    st.markdown(
        f"""
**Éditeur du service** : {editeur} — contact : {contact}
**Hébergement** : {hebergeur}

### Nature du service
{POSITIONING}

{AI_DISCLOSURE}

### Données traitées
| Donnée | Finalité | Conservation |
|---|---|---|
| Vos réponses au questionnaire, vos questions, le contrat téléversé | Produire la réponse demandée | En mémoire uniquement, {RETENTION_SESSION}. Jamais écrites sur disque. |
| Adresse IP **hachée** (non réversible), type d'action, horodatage | Sécurité, prévention des abus, quotas | {RETENTION_LOGS} |

Le **contenu** de vos questions et contrats n'est **jamais** enregistré dans
nos journaux.

### Sous-traitant
Vos questions et contrats sont transmis pour traitement à l'API **Google
Gemini** (Google), en offre payante, sans réutilisation des contenus pour
l'entraînement des modèles. Selon la configuration de Google, ce traitement
peut impliquer un transfert hors de l'Union européenne, encadré par les
clauses contractuelles types de la Commission européenne.

### Données sensibles
Évitez de saisir des données d'identification (nom, numéro de sécurité
sociale, IBAN…) ou des informations sur votre santé ou d'éventuelles
condamnations. L'assistant masque automatiquement certains numéros, mais ce
filtrage n'est pas exhaustif.

### Vos droits
Base légale : votre demande (exécution du service). Vous disposez des droits
d'accès, de rectification, d'effacement, d'opposition et de limitation.
Comme aucun contenu n'est conservé après votre session, il n'y a en pratique
rien à effacer. Pour toute demande : {contact}. Vous pouvez saisir la CNIL
(www.cnil.fr).
"""
    )
