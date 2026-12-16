"""
Lieux d'aide juridique gratuite proches de l'utilisateur, à partir d'un code
postal, via l'API publique de l'Annuaire de l'administration
(api-lannuaire.service-public.gouv.fr, licence ouverte, sans clé).

Types recherchés :
    mjd  — maisons de justice et du droit
    cdad — conseils départementaux de l'accès au droit (points-justice)
    adil — agences départementales d'information sur le logement

L'appel est fait par le serveur (la politique CSP du navigateur n'est pas
concernée), avec un délai court et un repli sur des liens génériques : la
fonctionnalité ne bloque jamais l'application. Seul le code du département
quitte le serveur ; le code postal complet n'est pas transmis.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

_log = logging.getLogger(__name__)

API_URL = ("https://api-lannuaire.service-public.gouv.fr/api/explore/v2.1/catalog/"
           "datasets/api-lannuaire-administration/records")
TIMEOUT_SECONDS = 6
MAX_PER_TYPE = 4

TYPES = {
    "cdad": "Point-justice (conseil départemental de l'accès au droit)",
    "mjd": "Maison de justice et du droit",
    "adil": "ADIL — information gratuite sur le logement",
}

FALLBACK_LINKS = [
    ("Trouver un point-justice", "https://www.justice.fr/recherche/annuaires"),
    ("Trouver une ADIL", "https://www.anil.org/lanil-et-les-adil/votre-adil/"),
    ("Annuaire de l'administration", "https://lannuaire.service-public.fr/"),
]


@dataclass
class Place:
    kind: str
    kind_label: str
    name: str
    address: str = ""
    phone: str = ""
    website: str = ""
    page: str = ""          # fiche service-public.fr


def department_from_postcode(postcode: str) -> str:
    """Code département (2A/2B pour la Corse, 3 chiffres outre-mer). ValueError si invalide."""
    pc = (postcode or "").strip().replace(" ", "")
    if not re.fullmatch(r"\d{5}", pc):
        raise ValueError("Saisissez un code postal à 5 chiffres.")
    if pc.startswith("97") or pc.startswith("98"):
        return pc[:3]
    if pc.startswith("20"):
        return "2A" if int(pc) < 20200 else "2B"
    if pc.startswith("00"):
        raise ValueError("Code postal inconnu.")
    return pc[:2]


def _json_field(raw, default):
    if raw in (None, ""):
        return default
    if isinstance(raw, (list, dict)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _parse_record(rec: dict, kind: str) -> Place:
    address = ""
    addresses = _json_field(rec.get("adresse"), [])
    if addresses:
        a = addresses[0]
        street = " ".join(x for x in (a.get("numero_voie"), a.get("complement1")) if x)
        city = " ".join(x for x in (a.get("code_postal"), a.get("nom_commune")) if x)
        address = ", ".join(x for x in (street, city) if x)
    phones = _json_field(rec.get("telephone"), [])
    sites = _json_field(rec.get("site_internet"), [])
    website = sites[0].get("valeur", "") if sites and isinstance(sites[0], dict) else ""
    if website and not website.startswith(("http://", "https://")):
        website = "https://" + website
    return Place(
        kind=kind,
        kind_label=TYPES[kind],
        name=" ".join((rec.get("nom") or "").split()),
        address=address,
        phone=phones[0].get("valeur", "") if phones and isinstance(phones[0], dict) else "",
        website=website,
        page=rec.get("url_service_public") or "",
    )


def _fetch(kind: str, department: str, opener=urllib.request.urlopen) -> list[Place]:
    where = f'search(pivot,"\\"{kind}\\"") and startswith(code_insee_commune,"{department}")'
    query = urllib.parse.urlencode({
        "where": where,
        "select": "nom,adresse,telephone,site_internet,url_service_public",
        "limit": MAX_PER_TYPE,
    })
    req = urllib.request.Request(f"{API_URL}?{query}", headers={"User-Agent": "assistant-juridique/1.0"})
    with opener(req, timeout=TIMEOUT_SECONDS) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [_parse_record(r, kind) for r in data.get("results", []) if r.get("nom")]


def find_help(postcode: str, opener=urllib.request.urlopen) -> tuple[list[Place], bool]:
    """
    Lieux d'aide du département. Retourne (lieux, ok) ; ok=False si l'annuaire
    n'a pas répondu (afficher alors FALLBACK_LINKS). ValueError si code invalide.
    """
    department = department_from_postcode(postcode)
    places: list[Place] = []
    ok = True
    for kind in TYPES:
        try:
            places.extend(_fetch(kind, department, opener))
        except Exception as e:  # réseau, JSON, délai : jamais bloquant
            _log.warning("Annuaire indisponible (%s) : %s", kind, type(e).__name__)
            ok = False
    return places, ok
