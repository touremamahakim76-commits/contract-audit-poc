"""
legifrance.py — Accès aux textes officiels via l'API Légifrance (DILA),
publiée sur la plateforme PISTE (https://piste.gouv.fr).

Deux usages :
1. Récupérer des articles de loi pertinents pour une question (le chatbot
   répond À PARTIR de ces textes, au lieu de citer de mémoire).
2. Vérifier qu'un article cité par l'IA existe réellement (filtre qualité).

Optionnel : sans identifiants PISTE, `LegifranceClient.from_env()` renvoie
None et l'assistant fonctionne en mode dégradé (aucune citation d'article
autorisée, sauf celles présentes dans le contrat analysé).

Variables d'environnement :
    PISTE_CLIENT_ID / PISTE_CLIENT_SECRET   identifiants OAuth de l'application
                                            PISTE (API « Légifrance » souscrite)
    PISTE_ENV  "production" (défaut) ou "sandbox"

⚠️ Les formats de requête/réponse suivent la documentation publique de
l'API Légifrance. Ce module n'a pas pu être testé contre l'API réelle sans
identifiants : valider avec `python legifrance.py "bail commercial révision"`
une fois les identifiants configurés. Le parsing est volontairement
défensif : toute réponse inattendue donne « aucune source » (jamais une
source inventée).

Dépendances : bibliothèque standard uniquement (urllib).
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

_ENDPOINTS = {
    "production": (
        "https://oauth.piste.gouv.fr/api/oauth/token",
        "https://api.piste.gouv.fr/dila/legifrance/lf-engine-app",
    ),
    "sandbox": (
        "https://sandbox-oauth.piste.gouv.fr/api/oauth/token",
        "https://sandbox-api.piste.gouv.fr/dila/legifrance/lf-engine-app",
    ),
}

TIMEOUT_SECONDS = 8
ARTICLE_TEXT_MAX_CHARS = 2500

_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Source:
    ref: str            # ex. "Code civil, art. 1240"
    code: str           # ex. "Code civil"
    num: str            # ex. "1240"
    text: str           # texte de l'article (tronqué)
    url: str            # lien Légifrance


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", text or "")).strip()


class LegifranceError(Exception):
    pass


class LegifranceClient:
    def __init__(self, client_id: str, client_secret: str, env: str = "production"):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token_url, self.api_base = _ENDPOINTS.get(env, _ENDPOINTS["production"])
        self._token: str | None = None
        self._token_expiry = 0.0
        self._lock = threading.Lock()
        self._verify_cache: dict[tuple[str, str], Source | None] = {}

    @classmethod
    def from_env(cls) -> "LegifranceClient | None":
        cid = os.getenv("PISTE_CLIENT_ID", "").strip()
        secret = os.getenv("PISTE_CLIENT_SECRET", "").strip()
        if not cid or not secret:
            return None
        return cls(cid, secret, os.getenv("PISTE_ENV", "production").strip())

    # ------------------------------------------------------------------ HTTP

    def _get_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_expiry - 60:
                return self._token
            body = urllib.parse.urlencode({
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "scope": "openid",
            }).encode()
            req = urllib.request.Request(
                self.token_url, data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            data = self._send(req)
            token = data.get("access_token")
            if not token:
                raise LegifranceError("Jeton PISTE absent de la réponse.")
            self._token = token
            self._token_expiry = time.time() + float(data.get("expires_in", 3600))
            return token

    def _send(self, req: urllib.request.Request) -> dict:
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as e:
            # Jamais le message brut : il peut contenir l'URL ou des en-têtes.
            raise LegifranceError(f"Appel Légifrance impossible ({type(e).__name__}).") from e

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            self.api_base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._get_token()}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        return self._send(req)

    # ----------------------------------------------------------- Recherche

    @staticmethod
    def _search_payload(champs: list[dict], filtres: list[dict], page_size: int) -> dict:
        return {
            "fond": "CODE_DATE",
            "recherche": {
                "champs": champs,
                "filtres": filtres + [
                    {"facette": "DATE_VERSION", "singleDate": int(time.time() * 1000)},
                    {"facette": "TEXT_LEGAL_STATUS", "valeur": "VIGUEUR"},
                ],
                "pageNumber": 1,
                "pageSize": page_size,
                "operateur": "ET",
                "sort": "PERTINENCE",
                "typePagination": "ARTICLE",
            },
        }

    @staticmethod
    def _extract_hits(data: dict) -> list[tuple[str, str, str, str]]:
        """(id_article, numero, nom_du_code, extrait) depuis une réponse /search."""
        hits = []
        for result in data.get("results") or []:
            titles = result.get("titles") or [{}]
            code = _clean(titles[0].get("title", ""))
            for section in result.get("sections") or []:
                for extract in section.get("extracts") or []:
                    art_id = extract.get("id", "")
                    num = _clean(str(extract.get("num", "")))
                    values = extract.get("values") or []
                    if art_id.startswith("LEGIARTI") and num:
                        hits.append((art_id, num, code, _clean(" ".join(values))))
        return hits

    def _article_source(self, art_id: str, num: str, code: str, fallback: str) -> Source:
        text = fallback
        try:
            article = self._post("/consult/getArticle", {"id": art_id}).get("article") or {}
            text = _clean(article.get("texte") or article.get("texteHtml") or fallback)
            num = _clean(str(article.get("num") or num))
        except LegifranceError:
            pass
        return Source(
            ref=f"{code}, art. {num}",
            code=code,
            num=num,
            text=text[:ARTICLE_TEXT_MAX_CHARS],
            url=f"https://www.legifrance.gouv.fr/codes/article_lc/{art_id}",
        )

    def search_articles(self, query: str, max_results: int = 4) -> list[Source]:
        """Articles de codes en vigueur pertinents pour `query`. [] si échec."""
        champs = [{
            "typeChamp": "ALL",
            "criteres": [{"typeRecherche": "UN_DES_MOTS", "valeur": query[:300], "operateur": "ET"}],
            "operateur": "ET",
        }]
        try:
            hits = self._extract_hits(self._post("/search", self._search_payload(champs, [], max_results)))
        except LegifranceError:
            return []
        return [self._article_source(*hit) for hit in hits[:max_results]]

    def verify_article(self, code: str, num: str) -> Source | None:
        """L'article `num` du code `code` existe-t-il (en vigueur) ? None sinon."""
        key = (code.lower(), num.upper())
        if key in self._verify_cache:
            return self._verify_cache[key]
        champs = [{
            "typeChamp": "NUM_ARTICLE",
            "criteres": [{"typeRecherche": "EXACTE", "valeur": num, "operateur": "ET"}],
            "operateur": "ET",
        }]
        filtres = [{"facette": "NOM_CODE", "valeurs": [code]}]
        found = None
        try:
            for hit in self._extract_hits(self._post("/search", self._search_payload(champs, filtres, 5))):
                if hit[1].upper() == num.upper() and hit[2].lower() == code.lower():
                    found = self._article_source(*hit)
                    break
        except LegifranceError:
            return None  # échec réseau : non vérifié, mais on ne met pas en cache
        self._verify_cache[key] = found
        return found


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv

    load_dotenv()
    client = LegifranceClient.from_env()
    if client is None:
        sys.exit("PISTE_CLIENT_ID / PISTE_CLIENT_SECRET manquants dans .env")
    q = " ".join(sys.argv[1:]) or "révision triennale bail commercial"
    for s in client.search_articles(q):
        print(f"- {s.ref}\n  {s.url}\n  {s.text[:200]}…")
    print("Vérif. Code civil art. 1240 :", bool(client.verify_article("Code civil", "1240")))
