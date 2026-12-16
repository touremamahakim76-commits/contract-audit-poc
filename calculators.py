"""
Calculateurs juridiques déterministes — aucune IA, aucun appel réseau.

Chaque fonction renvoie un résultat daté et explicable : la règle appliquée
est rendue avec le résultat pour que l'utilisateur puisse la vérifier.

Règles (vérifiées en décembre 2026, à faire relire par un juriste) :
- Rétractation (C. consom. L221-18) : 14 jours à compter du lendemain de la
  conclusion du contrat (services) ou de la réception du bien ; si le dernier
  jour est un samedi, un dimanche ou un jour férié, le délai est prolongé
  jusqu'au premier jour ouvrable suivant (règlement CEE n° 1182/71).
- Préavis du locataire (loi n° 89-462, art. 15 et 25-8) : 3 mois en logement
  vide, 1 mois en meublé ; 1 mois en logement vide en zone tendue et dans
  certains cas (mutation, perte ou nouvel emploi, santé, RSA/AAH, logement
  social). Le délai court à compter de la réception de la lettre.
- Révision du loyer (art. 17-1) : loyer × nouvel IRL / IRL de référence ;
  interdite pour un logement classé F ou G au DPE.
- Dépôt de garantie (art. 22) : restitution sous 1 mois si l'état des lieux de
  sortie est conforme, 2 mois sinon ; pénalité de 10 % du loyer mensuel hors
  charges par mois de retard commencé.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def fr_date(d: date) -> str:
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"


@dataclass
class CalcResult:
    value: str                                  # résultat principal, lisible
    details: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    date: date | None = None
    amount: float | None = None


# --------------------------------------------------------------------------
# Jours fériés
# --------------------------------------------------------------------------

def easter(year: int) -> date:
    """Dimanche de Pâques (algorithme grégorien anonyme, Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def public_holidays(year: int, alsace_moselle: bool = False) -> dict[date, str]:
    p = easter(year)
    days = {
        date(year, 1, 1): "Jour de l'an",
        p + timedelta(days=1): "Lundi de Pâques",
        date(year, 5, 1): "Fête du travail",
        date(year, 5, 8): "Victoire 1945",
        p + timedelta(days=39): "Ascension",
        p + timedelta(days=50): "Lundi de Pentecôte",
        date(year, 7, 14): "Fête nationale",
        date(year, 8, 15): "Assomption",
        date(year, 11, 1): "Toussaint",
        date(year, 11, 11): "Armistice 1918",
        date(year, 12, 25): "Noël",
    }
    if alsace_moselle:
        days[p - timedelta(days=2)] = "Vendredi saint (Alsace-Moselle)"
        days[date(year, 12, 26)] = "Saint-Étienne (Alsace-Moselle)"
    return days


def is_non_working(d: date, alsace_moselle: bool = False) -> str | None:
    """Raison pour laquelle le jour n'est pas ouvrable, ou None."""
    if d.weekday() == 5:
        return "samedi"
    if d.weekday() == 6:
        return "dimanche"
    return public_holidays(d.year, alsace_moselle).get(d)


def add_months(d: date, months: int) -> date:
    """Même quantième N mois plus tard (ramené au dernier jour du mois si besoin)."""
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


# --------------------------------------------------------------------------
# Délai de rétractation
# --------------------------------------------------------------------------

def withdrawal_deadline(start: date, alsace_moselle: bool = False) -> CalcResult:
    """Dernier jour pour se rétracter (vente à distance ou hors établissement)."""
    deadline = start + timedelta(days=14)
    details = [
        f"Point de départ : {fr_date(start)} (ce jour ne compte pas).",
        f"14e jour : {fr_date(deadline)}.",
    ]
    while (reason := is_non_working(deadline, alsace_moselle)):
        details.append(f"{fr_date(deadline)} est un jour non ouvrable ({reason}) : report au lendemain.")
        deadline += timedelta(days=1)
    return CalcResult(
        value=f"Vous pouvez vous rétracter jusqu'au {fr_date(deadline)} inclus.",
        details=details,
        warnings=[
            "Point de départ : lendemain de la signature pour un service, lendemain de la "
            "réception pour un bien.",
            "Si le professionnel ne vous a pas informé de ce droit, le délai est prolongé de "
            "12 mois.",
            "Certains contrats n'ouvrent pas droit à rétractation (biens sur mesure, "
            "réparations urgentes demandées à domicile, hébergement ou loisirs à date fixe…).",
            "Envoyez votre rétractation par lettre recommandée avec accusé de réception ou par "
            "un moyen qui laisse une trace : c'est la date d'envoi qui compte.",
        ],
        date=deadline,
    )


# --------------------------------------------------------------------------
# Préavis du locataire
# --------------------------------------------------------------------------

REDUCED_NOTICE_REASONS = {
    "zone_tendue": "Logement situé en zone tendue",
    "mutation": "Mutation professionnelle",
    "perte_emploi": "Perte d'emploi",
    "nouvel_emploi": "Nouvel emploi après une perte d'emploi",
    "premier_emploi": "Premier emploi",
    "sante": "État de santé justifiant un changement de domicile (certificat médical)",
    "minima": "Bénéficiaire du RSA ou de l'AAH",
    "logement_social": "Attribution d'un logement social",
}


def tenant_notice(receipt: date, furnished: bool, reason: str | None = None) -> CalcResult:
    """Date de fin du préavis donné par le locataire."""
    if furnished:
        months, basis = 1, "logement meublé : préavis de 1 mois"
    elif reason in REDUCED_NOTICE_REASONS:
        months, basis = 1, f"logement vide, préavis réduit à 1 mois ({REDUCED_NOTICE_REASONS[reason]})"
    else:
        months, basis = 3, "logement vide : préavis de 3 mois"
    end = add_months(receipt, months)
    warnings = [
        "Le préavis court à partir du jour où le propriétaire reçoit votre lettre "
        "(recommandé avec AR, acte de commissaire de justice ou remise en main propre "
        "contre signature).",
        "Vous payez le loyer et les charges jusqu'à la fin du préavis, sauf si un nouveau "
        "locataire entre plus tôt avec l'accord du propriétaire.",
    ]
    if months == 1 and not furnished:
        warnings.append("Indiquez le motif dans votre lettre et joignez le justificatif, sinon "
                        "le préavis de 3 mois s'applique.")
    return CalcResult(
        value=f"Votre préavis prend fin le {fr_date(end)}.",
        details=[f"Réception de la lettre : {fr_date(receipt)}.", f"Règle : {basis}."],
        warnings=warnings,
        date=end,
    )


# --------------------------------------------------------------------------
# Révision du loyer (IRL)
# --------------------------------------------------------------------------

def rent_revision(rent: float, old_irl: float, new_irl: float, dpe_class: str = "") -> CalcResult:
    """Nouveau loyer hors charges après révision annuelle sur l'IRL."""
    if rent <= 0 or old_irl <= 0 or new_irl <= 0:
        raise ValueError("Le loyer et les deux indices doivent être positifs.")
    if dpe_class.upper() in ("F", "G"):
        return CalcResult(
            value=f"Aucune hausse possible : le loyer reste à {rent:,.2f} €.".replace(",", " "),
            details=["Logement classé F ou G au DPE : la révision à la hausse est interdite "
                     "depuis le 24 août 2022."],
            amount=round(rent, 2),
        )
    new_rent = round(rent * new_irl / old_irl, 2)
    diff = round(new_rent - rent, 2)
    return CalcResult(
        value=f"Loyer révisé au maximum : {new_rent:,.2f} € hors charges "
              f"({'+' if diff >= 0 else ''}{diff:,.2f} € par mois).".replace(",", " "),
        details=[
            f"Calcul : {rent:.2f} × {new_irl} / {old_irl} = {new_rent:.2f} €.",
            "Utilisez l'IRL du trimestre indiqué dans le bail (indice publié par l'Insee), "
            "comparé à celui du même trimestre de l'année précédente.",
        ],
        warnings=[
            "La révision n'est possible que si le bail contient une clause de révision.",
            "Le propriétaire dispose d'un an après la date de révision pour la demander ; "
            "elle ne s'applique pas rétroactivement.",
        ],
        amount=new_rent,
    )


# --------------------------------------------------------------------------
# Restitution du dépôt de garantie
# --------------------------------------------------------------------------

def deposit_return(keys_returned: date, conforming: bool, monthly_rent: float = 0.0,
                   today: date | None = None) -> CalcResult:
    """Date limite de restitution du dépôt et pénalité de retard éventuelle."""
    months = 1 if conforming else 2
    deadline = add_months(keys_returned, months)
    details = [
        f"Remise des clés : {fr_date(keys_returned)}.",
        "État des lieux de sortie conforme : 1 mois." if conforming
        else "État des lieux de sortie avec différences : 2 mois.",
    ]
    result = CalcResult(
        value=f"Le dépôt doit vous être rendu au plus tard le {fr_date(deadline)}.",
        details=details,
        warnings=["Le propriétaire peut retenir les sommes justifiées (réparations "
                  "locatives, loyers impayés), avec des justificatifs."],
        date=deadline,
    )
    today = today or date.today()
    if today > deadline and monthly_rent > 0:
        late_months = 0
        d = deadline
        while d < today:
            late_months += 1
            d = add_months(deadline, late_months)
        penalty = round(late_months * 0.10 * monthly_rent, 2)
        result.amount = penalty
        result.details.append(
            f"Retard : {late_months} mois commencé(s) × 10 % × {monthly_rent:.2f} € "
            f"= {penalty:.2f} € de pénalité, en plus du dépôt."
        )
    return result
