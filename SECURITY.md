# Rapport d'audit de sécurité

Audit en deux passes sur le PoC "Audit Automatique de Contrats B2B", avant un
déploiement en ligne destiné à traiter des contrats confidentiels
d'entreprises.

## Résumé

| # | Point contrôlé | État |
|---|---|---|
| 0 | Confidentialité des données envoyées à l'IA | ⚠️ **Action requise avant tout usage réel** |
| 1 | Clé API jamais loggée en clair | ✅ Corrigé |
| 2 | Upload PDF : type, taille, contenu malveillant | ✅ Corrigé (avec limites documentées) |
| 3 | Anti-injection de prompt | ✅ Corrigé (mitigation, pas garantie absolue) |
| 4 | Rate limiting 10 req/min | ✅ Corrigé (par utilisateur authentifié) |
| 5 | Aucun PDF stocké sur disque | ✅ Déjà conforme |
| 6 | HTTPS forcé en production | ✅ Config + reverse proxy documentés |
| 7 | Authentification | ✅ Comptes individuels (streamlit-authenticator) |
| 8 | Secrets (clé API) | ✅ Corrigé — côté serveur uniquement |
| 9 | Journalisation / audit | ✅ Ajouté (métadonnées uniquement) |
| 10 | Vulnérabilités des dépendances | ✅ Scanné (pip-audit) — 2 CVE corrigées |
| 11 | Gros volume : fichiers volumineux, multi-fichiers | ✅ Corrigé (limites revues, parallélisation) |
| 12 | Gros volume : beaucoup d'utilisateurs simultanés | ⚠️ Limité à un déploiement mono-instance — voir §12 |

---

## 0. Confidentialité des données envoyées à l'IA — **le point le plus important**

**Constat** : le tier **gratuit** de l'API Gemini autorise contractuellement
Google à utiliser le contenu soumis (donc le texte des contrats) pour
entraîner ses modèles, avec relecture humaine possible (CGU Gemini API,
section usage gratuit). Le tier **payant** garantit l'inverse : aucune
utilisation pour l'entraînement, rétention limitée à la détection d'abus.

**Aucune mesure technique de ce rapport ne compense ce point** — c'est une
question contractuelle avec le fournisseur d'IA, pas un bug applicatif.

**Action requise avant tout déploiement avec de vraies données clients** :
activer la facturation sur le compte Google AI Studio (bascule tier payant),
ou migrer vers un autre fournisseur offrant les mêmes garanties contractuelles
(Mistral en payant + option "zero data retention" explicitement activée, par
exemple). Tant que ce n'est pas fait, **n'utiliser l'application qu'avec des
contrats de test fictifs**, jamais avec de vraies données confidentielles.

---

## 1. Clé API — jamais affichée/loggée en clair

- `ContractAnalyzer.__init__` encapsule la construction du client Gemini dans
  un `try/except` qui ne propage jamais l'exception brute (`analyzer.py`).
- `.streamlit/config.toml` : `showErrorDetails = "none"` (sous `[client]`)
  empêche l'affichage de tout traceback Python non intercepté dans le
  navigateur.
- **Mise à jour majeure (passe 2)** : la clé API n'est plus jamais saisie ni
  visible côté utilisateur — elle est chargée uniquement depuis la variable
  d'environnement serveur `GEMINI_API_KEY` (`app.py`, `run_app()`). Les
  utilisateurs de l'application n'ont plus du tout à la manipuler, ce qui
  élimine le risque qu'un utilisateur la colle par erreur quelque part (vécu
  concrètement pendant le développement de ce PoC).
- Le fichier `.env` qui contient cette clé est exclu de Git (`.gitignore`),
  et ne doit jamais être committé ni partagé.

---

## 2. Upload PDF — type, taille, contenu malveillant

Inchangé depuis la première passe (`pdf_processor.py`, `validate_pdf_upload`) :
- Taille max 10 Mo (vérifiée applicativement + `maxUploadSize = 10` en
  filet de sécurité serveur dans `.streamlit/config.toml`).
- Type réel vérifié par signature binaire (`%PDF-`), pas par extension/MIME
  déclaré (falsifiables côté client).
- Blocage si marqueurs `/JavaScript`, `/JS`, `/Launch` détectés dans les
  octets bruts.

**Limite assumée** : détection heuristique par mots-clés, pas un antivirus
complet. `/EmbeddedFile` et `/OpenAction` sont volontairement exclus de la
liste de blocage (trop de faux positifs sur des contrats réels avec annexes).

---

## 3. Anti-injection de prompt

Inchangé depuis la première passe (`analyzer.py`) :
- Neutralisation des délimiteurs `<<<DEBUT_CONTRAT>>>` / `<<<FIN_CONTRAT>>>`
  si présents dans le texte extrait du PDF (`_neutralize_delimiter_injection`).
- Règle 7 du prompt système : le texte entre balises est explicitement
  qualifié de donnée à analyser, jamais une instruction.
- Sortie strictement structurée (`response_json_schema`) : même en cas
  d'injection partielle réussie, le modèle ne peut pas sortir du format JSON
  attendu.

**Limite assumée** : mitigation forte, pas une garantie absolue — le prompt
injection reste un problème de recherche ouvert pour tout LLM.

---

## 4. Rate limiting — 10 requêtes/minute

**Mise à jour majeure (passe 2)** : le rate limiting de la première passe
était basé sur `st.session_state`, contournable en ouvrant un nouvel onglet.
Depuis l'ajout de l'authentification, `rate_limiter.py` implémente un
compteur **côté serveur, en mémoire de processus, indexé sur le nom
d'utilisateur authentifié** — un même utilisateur ne peut plus contourner la
limite en ouvrant plusieurs onglets ou sessions.

**Limite résiduelle documentée** : le compteur vit en mémoire locale au
processus Python. Sur un déploiement multi-instances (plusieurs
conteneurs/processus derrière un load balancer), chaque instance a son
propre compteur — la limite globale par utilisateur n'est alors garantie
qu'approximativement (ex. 2 instances = jusqu'à 20 req/min en pratique dans
le pire cas). Un backend partagé (Redis) serait nécessaire pour une garantie
stricte à cette échelle — non implémenté, l'application actuelle est prévue
pour tourner en instance unique.

---

## 5. Aucun PDF stocké sur disque

Inchangé, déjà conforme — voir la première passe. `extract_text_from_pdf()`
opère directement sur l'objet file-like en mémoire, aucun `open(..., "wb")`
nulle part dans le code applicatif.

---

## 6. HTTPS forcé en production

**Mise à jour (passe 2)** — passé de "documenté" à "config + outil fournis" :
- `.streamlit/config.toml` : `server.address = "127.0.0.1"` — Streamlit
  n'écoute plus que sur la machine locale ; impossible d'atteindre
  l'application directement en HTTP en contournant le reverse proxy.
- `Caddyfile.example` fourni : configuration prête à l'emploi pour un
  reverse proxy Caddy avec certificat Let's Encrypt automatique (aucune
  gestion manuelle de certificat).
- Rappel : les options natives `server.sslCertFile`/`sslKeyFile` de
  Streamlit restent déconseillées par l'éditeur lui-même en production.

**Ce qui reste à faire, hors code applicatif** : pointer un vrai nom de
domaine vers le serveur, éditer `Caddyfile` avec ce domaine, lancer Caddy.
Étapes documentées dans le README.

---

## 7. Authentification — comptes individuels

**Nouveau (passe 2).** L'application n'a plus aucun accès anonyme :
- `streamlit-authenticator==0.4.2` gère le formulaire de connexion, les
  cookies de session signés, et la vérification des mots de passe (bcrypt).
- `manage_users.py` : script CLI d'administration (`add`/`remove`/`list`).
  Les mots de passe sont saisis via `getpass` (jamais affichés à l'écran, ni
  transmis dans une conversation) et hashés avant toute écriture disque —
  jamais stockés en clair.
- `auth_config.yaml` (comptes + hash + clé de signature des cookies) est
  exclu de Git. `auth_config.yaml.example` documente sa structure sans
  contenir de vraies données.
- Tant qu'aucun compte n'existe, l'application affiche un message clair
  demandant à l'administrateur d'en créer un — pas de plantage, pas de
  bypass silencieux.

**Limite assumée** : pas de fonctionnalité de récupération de mot de passe
en libre-service ni de rôles/permissions différenciés (tous les comptes ont
les mêmes droits) — hors périmètre pour ce PoC. `streamlit-authenticator`
supporte ces fonctionnalités si besoin d'évoluer plus tard.

---

## 8. Journalisation / audit

**Nouveau (passe 2).** `audit_log.py` trace, dans `audit.log` (exclu de
Git) et sur stdout : connexions réussies, demandes d'analyse, PDF rejetés
(avec le type d'erreur, pas le contenu), analyses réussies (avec le score de
risque global) ou échouées, et déclenchements du rate limiting — toujours
associés au nom d'utilisateur authentifié.

**Garde-fou explicite** : la fonction `log_event()` n'accepte que des
métadonnées courtes passées explicitement (taille de fichier, score, type
d'erreur...). Le texte extrait d'un contrat, une clause, ou la clé API ne
sont jamais passés à cette fonction nulle part dans le code — un futur appel
qui tenterait de logger `contract_text` serait un écart visible en revue de
code, pas un risque silencieux.

---

## 9. Dépendances — scan de vulnérabilités

**Nouveau (passe 2).** `pip-audit` (outil officiel PyPA) exécuté sur
`requirements.txt` :

- **Trouvé et corrigé** : `pypdf==6.14.2` contenait 2 CVE (PYSEC-2026-3655,
  PYSEC-2026-3656) — un PDF conçu spécifiquement pouvait déclencher une
  consommation mémoire/temps CPU excessive **pendant l'extraction de
  texte**, exactement le point d'entrée de cette application sur des
  fichiers non fiables. Mis à jour vers `pypdf==6.15.0`, qui corrige les
  deux. Re-scan après mise à jour : **0 vulnérabilité connue**.
- `requirements-dev.txt` ajouté avec `pip-audit` épinglé, et la commande à
  relancer avant chaque déploiement documentée dans le README — les CVE sont
  découvertes en continu, y compris dans des versions déjà installées.

---

## 11. Gros volume — fichiers volumineux et multi-fichiers

**Nouveau (passe 3).** Suite à un usage réel attendu avec de gros volumes de
documents côté clients, plusieurs limites ont été revues :

- **Taille max relevée de 10 à 50 Mo** (`pdf_processor.py`,
  `MAX_PDF_SIZE_BYTES`, synchronisé avec `maxUploadSize` dans
  `.streamlit/config.toml`) — 10 Mo était pensé sécurité, pas usage réel :
  un contrat avec annexes/pièces scannées dépasse facilement ce seuil.
- **Upload multi-fichiers** (`app.py`, `accept_multiple_files=True`) — un
  client peut déposer plusieurs contrats en une seule fois ; chacun est
  traité, journalisé et rate-limité indépendamment, avec un sélecteur pour
  consulter le résultat de chaque fichier.
- **Plafond anti-abus par document** (`analyzer.py`,
  `MAX_CHUNKS_PER_DOCUMENT = 50`) : un document qui se découperait en plus
  de 50 sections est rejeté avec un message clair plutôt que de déclencher
  des dizaines/centaines d'appels API. À 3000 tokens/section, 50 sections
  représente déjà un contrat très largement au-dessus de la taille d'un B2B
  réel, annexes comprises.
- **Analyse parallélisée** (`analyzer.py`, `ThreadPoolExecutor`,
  `CHUNK_ANALYSIS_MAX_WORKERS = 3`) : les sections d'un document long sont
  analysées 3 par 3 au lieu d'une par une, réduisant nettement le temps de
  traitement des gros contrats.
- **Barre de progression** par fichier (`st.status` + `st.progress`) :
  l'utilisateur voit "X/N sections analysées" au lieu d'un spinner figé
  pendant potentiellement plusieurs minutes.
- **Rate limiting corrigé** : il comptait auparavant les *clics*, pas les
  vrais appels API — un document à 20 sections passait inaperçu du
  plafond "10/min" alors qu'il déclenchait 20 appels réels. Il est
  désormais appliqué **par fichier traité** dans un batch multi-fichiers
  (`rate_limiter.is_allowed()` appelé une fois par fichier de la liste), ce
  qui borne correctement le nombre de documents traités par minute quel
  que soit leur découpage interne. Le plafond dur sur le nombre de sections
  (ci-dessus) borne indépendamment le pire cas d'un unique document
  pathologique.

**Limite assumée** : `CHUNK_ANALYSIS_MAX_WORKERS = 3` est calibré pour rester
sous les limites de requêtes/minute propres à une clé API Gemini en tier
**gratuit**, historiquement restrictives. Sur un très gros document
multi-sections, même avec ce plafond, le tier gratuit peut renvoyer des
erreurs 429 (déjà gérées proprement, message clair à l'utilisateur) — un
argument de plus, indépendant de la confidentialité (§0), pour passer en
tier payant avant un usage réel à volume.

---

## 12. Gros volume — beaucoup d'utilisateurs simultanés

**État : fonctionne pour un déploiement mono-instance raisonnable, pas conçu
pour une montée en charge horizontale.**

Ce qui est déjà robuste pour de la concurrence modérée sur une seule
instance :
- `rate_limiter.py` utilise un verrou (`threading.Lock`) — sûr pour
  plusieurs sessions/utilisateurs simultanés sur le même processus.
- Chaque analyse crée son propre client Gemini (`ContractAnalyzer`), sans
  état partagé entre utilisateurs — pas de risque qu'une donnée d'un client
  fuite vers un autre en mémoire.
- Streamlit gère nativement plusieurs sessions utilisateur en parallèle
  (un thread par session) — une charge de quelques dizaines d'utilisateurs
  simultanés sur une seule instance reste raisonnable.

**Ce qui ne l'est pas, et attend explicitement le passage à AWS (annoncé
par le porteur du projet)** :
- **Rate limiting non partagé entre instances.** `rate_limiter.py` stocke
  ses compteurs en mémoire locale au processus Python. Avec plusieurs
  instances derrière un load balancer (scaling horizontal), chaque instance
  a son propre compteur — un utilisateur pourrait dépasser la limite
  globale prévue en étant routé vers des instances différentes. Nécessite
  un backend partagé (Redis, ElastiCache sur AWS) pour une garantie stricte
  à cette échelle.
- **Logs d'audit non centralisés.** `audit_log.py` écrit sur disque local
  (`audit.log`) — avec plusieurs instances, les logs seraient éclatés entre
  machines. Sur AWS, rediriger vers CloudWatch Logs (ou équivalent
  centralisé) au lieu d'un fichier local.
- **Comptes utilisateurs en fichier plat.** `auth_config.yaml` sur disque
  local ne se synchronise pas entre plusieurs instances. Nécessiterait une
  base de données partagée (RDS, DynamoDB) pour la gestion des comptes en
  environnement multi-instances.
- **Pas de test de charge réalisé.** Aucune mesure empirique de la capacité
  réelle (nombre d'utilisateurs/analyses simultanées avant dégradation) —
  à faire avant un déploiement à volume réel, une fois l'infrastructure
  cible (AWS) définie.

**Recommandation pour la suite** : traiter ce point au moment de la mise en
place AWS plutôt que d'ajouter dès maintenant une dépendance Redis/RDS à un
déploiement mono-instance — la complexité doit suivre le besoin réel de
scaling, pas l'anticiper à vide.

---

## Fichiers créés/modifiés — passe 3 (gros volume)

| Fichier | Changement |
|---|---|
| `pdf_processor.py` | `MAX_PDF_SIZE_BYTES` 10 Mo → 50 Mo |
| `.streamlit/config.toml` | `maxUploadSize` 10 → 50 |
| `analyzer.py` | + `MAX_CHUNKS_PER_DOCUMENT`, analyse parallélisée (`ThreadPoolExecutor`), + `progress_callback` |
| `app.py` | Upload multi-fichiers, barre de progression par fichier, rate limiting par fichier traité, sélecteur de résultat |
| `SECURITY.md` | Ce rapport, sections §11 et §12 ajoutées |

---

## Fichiers créés/modifiés — passe 2

| Fichier | Changement |
|---|---|
| `.streamlit/config.toml` | Fix bug (`showErrorDetails` était sous la mauvaise section, donc ignoré) + `server.address = "127.0.0.1"` |
| `app.py` | Authentification obligatoire, clé API serveur-only, logs d'audit, rate limiting par utilisateur |
| `manage_users.py` | *(nouveau)* CLI admin de gestion des comptes |
| `audit_log.py` | *(nouveau)* journal d'audit (métadonnées uniquement) |
| `rate_limiter.py` | *(nouveau)* rate limiting par utilisateur, en mémoire serveur |
| `auth_config.yaml.example` | *(nouveau)* structure documentée du fichier de comptes |
| `Caddyfile.example` | *(nouveau)* reverse proxy HTTPS prêt à l'emploi |
| `requirements.txt` | + `streamlit-authenticator`, `PyYAML` ; `pypdf` mis à jour (CVE) |
| `requirements-dev.txt` | *(nouveau)* `pip-audit` pour le scan de dépendances |
| `.gitignore` | + `auth_config.yaml`, `audit.log` |
| `README.md` | Sections comptes utilisateurs, confidentialité Gemini, déploiement HTTPS concret |
| `SECURITY.md` | Ce rapport, mis à jour |
