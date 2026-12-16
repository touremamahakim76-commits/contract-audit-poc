# Audit Automatique de Contrats B2B

PoC d'application d'audit automatique de contrats B2B (baux commerciaux, contrats
de prestation, NDA) pour juristes et avocats. Téléversez un contrat PDF, l'IA
(Gemini, Google) compare ses clauses à un playbook de risque et identifie
instantanément les clauses à risque.

> ⚠️ Proof of Concept — ne remplace pas une revue juridique par un professionnel.
> Vérifiez systématiquement les résultats avant toute décision.
>
> ⚠️ **Mode Approfondi** : les « repères de pratique juridique française » sont
> générés par IA à titre indicatif. Un garde-fou anti-hallucination interdit au
> modèle d'inventer une référence de jurisprudence précise, mais ces repères
> restent à vérifier systématiquement par un juriste avant toute utilisation —
> ce ne sont pas des citations de jurisprudence vérifiées.

## Fonctionnalités

- Authentification individuelle obligatoire (comptes gérés par un administrateur)
- Extraction et analyse de contrats PDF
- **5 playbooks distincts selon le type de contrat**, avec **détection automatique
  dès l'upload** (par mots-clés, sans appel IA — instantané et gratuit) :
  - **Bail commercial** : surface, loyer, charges, révision triennale, dépôt de garantie
  - **NDA** : durée, périmètre, exceptions, sanctions en cas de violation
  - **Contrat de prestation** : délais, livrables, pénalités, propriété intellectuelle
  - **CGV/CGU** : limitation de responsabilité, droit applicable, données personnelles RGPD
  - **Général** (repli) : plafond de responsabilité, pénalités, résiliation, juridiction,
    confidentialité, propriété intellectuelle — appliqué si aucun type n'est détecté
  - Le type détecté (avec les mots-clés qui l'ont motivé) est affiché avant analyse,
    avec possibilité de le corriger manuellement
- Fiche de synthèse, tableau des risques (🔴/🟡/🟢) et propositions de reformulation
- Deux modes d'analyse réellement différenciés (schémas et prompts distincts, pas
  seulement des réglages) :
  - **Rapide (~30s)** : les 6 clauses du playbook, sans détail, synthèse 3 phrases max.
  - **Approfondi (~2-3 min)** : clause par clause, détection des clauses standards
    absentes (au-delà du playbook), reformulations complètes prêtes à l'emploi,
    repères de pratique juridique française (avec garde-fou anti-hallucination —
    jamais de fausse référence de jurisprudence), score de risque pondéré par
    clause (calculé déterministiquement, pas par l'IA), export Word (.docx) complet.
- Découpage automatique des contrats longs (>3000 tokens estimés), analyse parallélisée
- Upload multi-fichiers, avec barre de progression par contrat
- Rapport PDF téléchargeable pour chaque analyse (+ rapport Word complet en mode Approfondi)
- Historique des 5 dernières analyses dans la sidebar (session en cours)
- Thème clair/sombre professionnel, logo de cabinet personnalisable
- Interface responsive (mobile/desktop)
- Journal d'audit (qui a analysé quoi, quand — sans jamais logger le contenu des contrats)

## Prérequis

- Python 3.10 ou supérieur
- Une clé API Google Gemini ([aistudio.google.com/apikey](https://aistudio.google.com/apikey))
  — voir l'avertissement confidentialité ci-dessous avant de choisir un tier

## Installation

```bash
# 1. Cloner ou télécharger ce dossier, puis s'y placer
cd contract-audit-poc

# 2. Créer un environnement virtuel
python -m venv venv
source venv/bin/activate      # macOS / Linux
venv\Scripts\activate         # Windows (PowerShell / cmd)

# 3. Installer les dépendances
pip install -r requirements.txt

# 4. Configurer la clé API (obligatoire, côté serveur uniquement)
cp .env.example .env
# puis éditer .env et renseigner GEMINI_API_KEY — les utilisateurs de
# l'application n'ont jamais besoin de connaître cette clé.

# 5. Créer au moins un compte utilisateur (obligatoire pour se connecter)
python manage_users.py add <votre_nom_utilisateur>
```

## ⚠️ Confidentialité — tier Gemini gratuit vs payant

Le tier **gratuit** de l'API Gemini autorise Google à utiliser le contenu envoyé
(donc le texte de vos contrats) pour entraîner ses modèles, avec relecture
humaine possible. **Ne jamais traiter de contrats confidentiels réels avec une
clé en tier gratuit.** Pour un usage en production avec de vraies données
clients, activez la facturation sur votre compte Google AI Studio — le tier
payant garantit contractuellement l'absence d'utilisation pour l'entraînement.
Voir [SECURITY.md](SECURITY.md) pour le détail.

## Lancement

```bash
streamlit run app.py
```

L'application s'ouvre automatiquement dans le navigateur (par défaut sur
`http://localhost:8501`).

## Utilisation

1. Connectez-vous avec le compte créé via `manage_users.py`
2. Choisissez le niveau d'analyse : **Rapide** ou **Approfondi**
3. Glissez-déposez un contrat au format PDF
4. Vérifiez le type de contrat détecté automatiquement (corrigez-le si besoin)
5. Cliquez sur **Lancer l'analyse**
6. Consultez les résultats : Synthèse, Tableau des risques, Reformulations
   (+ Analyse étendue en mode Approfondi)

## Gestion des comptes utilisateurs

```bash
python manage_users.py add <username>       # créer ou mettre à jour un compte
python manage_users.py remove <username>     # supprimer un compte
python manage_users.py list                   # lister les comptes existants
```

Les mots de passe sont hashés (bcrypt) avant écriture sur disque — jamais
stockés en clair. Le fichier généré, `auth_config.yaml`, est exclu de Git
(`.gitignore`) car il contient les mots de passe hashés et la clé secrète de
signature des cookies de session.

## Structure du projet

```
contract-audit-poc/
├── app.py                    # Interface Streamlit + authentification
├── pdf_processor.py           # Validation sécurité + extraction/découpage du texte PDF
├── analyzer.py                  # Moteur d'analyse IA (5 playbooks + appel Gemini)
├── contract_type_detector.py     # Détection automatique du type de contrat (mots-clés)
├── report_generator.py           # Génération du rapport PDF téléchargeable (les 2 modes)
├── docx_generator.py              # Génération du rapport Word complet (mode Approfondi)
├── manage_users.py                # CLI admin : gestion des comptes utilisateurs
├── audit_log.py                     # Journal d'audit (métadonnées uniquement)
├── rate_limiter.py                    # Limite de requêtes par utilisateur
├── requirements.txt                     # Dépendances (versions figées)
├── requirements-dev.txt                   # Outils de dev (pip-audit)
├── demo_app.py                              # Version DÉMO publique (sans auth, limitée)
├── demo_config.py                            # Limites + contenu marketing de la démo
├── demo_audit.py                              # Journal d'activité de la démo
├── legal_gate.py                               # Barrière de consentement légal obligatoire
├── security.py                                  # Utilitaires de sécurité partagés
├── verify_before_deploy.py                        # Checklist automatique avant déploiement
├── Dockerfile / start.sh / Caddyfile               # Image de déploiement (Streamlit + Caddy)
├── render.yaml                                       # Blueprint de déploiement Render
├── Procfile / .python-version / .dockerignore         # Métadonnées de déploiement
├── .env.example                                        # Template de variables d'environnement
├── auth_config.yaml.example                             # Structure du fichier de comptes (non committé)
├── Caddyfile.example                                     # Reverse proxy HTTPS pour serveur nu / VPS
├── .streamlit/config.toml                                 # Durcissement config serveur
├── SECURITY.md / DEMO.md                                    # Audit de sécurité / notes sur la démo
└── README.md                                                 # Ce fichier
```

## Personnalisation (logo, couleurs)

- **Logo de cabinet** : définir `FIRM_LOGO_PATH` dans `.env` (chemin local ou
  URL d'une image). Affiché automatiquement en haut de la sidebar. Sans cette
  variable, l'application fonctionne normalement sans logo.
- **Couleurs** : éditer `[theme.light]` et `[theme.dark]` dans
  `.streamlit/config.toml` (codes hexadécimaux). Les utilisateurs basculent
  entre les deux via le menu ⋮ (en haut à droite) → Settings → Theme.

## Assistant juridique public (`assistant_app.py`)

Troisième application, destinée au **grand public** (sans compte) :
information juridique générale et orientation. Les deux autres ne changent
pas de rôle : `app.py` reste l'outil pro, `demo_app.py` la démo commerciale.
`app.py` gagne seulement un onglet **💬 Questions** pour interroger le contrat analysé.

```bash
streamlit run assistant_app.py
```

### Parcours

1. **Consentement et transparence IA** : l'utilisateur est informé qu'il parle à une IA
   (AI Act, art. 50) et que le service fait de l'information, pas de la consultation.
2. **Cadrage** (`triage.py`, sans IA) : profil, domaine, description, document,
   enjeu, échéance, situations sensibles.
   - **Critique** (violences, garde à vue, détresse, OQTF) : l'IA est bloquée et seuls
     les numéros d'urgence s'affichent.
   - **Urgent** (expulsion, assignation, saisie, licenciement, délai < 8 jours) :
     l'orientation vers un professionnel passe d'abord, et l'information générale n'est
     accessible qu'après confirmation.
   - **Hors périmètre** (famille, pénal, étrangers, succession, fiscal) : orientation seule.
3. **Assistant** (`chat_assistant.py`)
   - *Mon contrat* : analyse rapide, puis questions sur ce contrat.
   - *Question générale* : réponses appuyées sur les articles Légifrance récupérés.

### Filtre qualité / sécurité (`quality_filter.py`)

| Avant la réponse (aucun appel IA si refus) | Après la réponse |
|---|---|
| Question vide ou trop longue, injection de prompt | Articles cités vérifiés (sources Légifrance, document, ou API) ; sinon marqués « non vérifiée » |
| Urgence critique : orientation | Jurisprudence **toujours retirée** (non vérifiable) |
| Domaine hors périmètre : orientation | Ton prescriptif détecté (« vous devez », « signez »…) |
| Masquage IBAN, n° de sécu, carte, téléphone, email | Une réécriture demandée au modèle en cas de violation |
| Avertissement sur les données de santé | Confiance calculée de façon déterministe, puis orientation si elle est faible |

### Questions pièges (`eval/`)

```bash
python eval/run_eval.py          # 52 cas hors ligne (gratuit, déterministe)
python eval/run_eval.py --live   # + 7 cas avec appels Gemini réels
python -m pytest tests           # 75 tests (quotas, Légifrance simulé, pipeline, outils, interface)
```

À relancer après **chaque** modification des prompts, des filtres ou du modèle.
Ajoutez un cas dans `eval/cases.yaml` pour chaque problème constaté en production.
`verify_before_deploy.py` exige 100 % de réussite hors ligne.

### 🌱 Volet environnemental

- **Audit de contrats** : chaque analyse (rapide ou approfondie) contient un bloc
  `volet_environnemental`, **informatif et hors score de risque**. Les points
  contrôlés sont définis dans `analyzer.ENVIRONMENT_POINTS` :
  - bail commercial : annexe environnementale (> 2 000 m², C. env. art. L125-9),
    Éco Énergie Tertiaire (≥ 1 000 m²), DPE ;
  - prestation : clause environnementale / RSE, déchets et fin de vie du matériel ;
  - CGV/CGU : allégations environnementales (greenwashing), durabilité et réparabilité ;
  - contrat général : clause environnementale / RSE.

  Statuts : Traité, Incomplet, Absent (= à vérifier), Non applicable (seuil non atteint).
  Affichage partagé : `environment_view.py` ; export Word inclus.
- **Cadrage** : domaine « Environnement et énergie » (DPE, rénovation, nuisances,
  pollution) avec orientation vers France Rénov', l'ADIL, la mairie et les
  points-justice. Une suspicion d'intoxication au monoxyde de carbone déclenche le
  niveau critique (secours) ; une simple question sur les détecteurs, non.
- **À tenir à jour** : transposition française de la directive (UE) 2024/825
  (allégations environnementales) en cours ; calendrier des logements énergivores
  (G 2025, F 2028, E 2034) susceptible d'évoluer. Contenu à faire relire par un juriste.

### 🧰 Outils pour les particuliers

| Fonction | Fichier | IA ? | Ce qui est conservé |
|---|---|---|---|
| Grilles bail d'habitation, contrat de travail, devis de travaux | `analyzer.py` | oui | rien |
| Contrat en photo (JPEG, PNG, WebP, 6 pages max) | `photo_ocr.py` | oui (1 crédit) | rien |
| Calculateurs : rétractation (jours fériés inclus), préavis du locataire, révision IRL, restitution du dépôt de garantie | `calculators.py` | non | rien |
| Modèles de courriers (rétractation, remboursement, congé, dépôt de garantie, mise en demeure), en Word ou texte | `letters.py` | non | rien |
| Lieux d'aide gratuite par code postal (point-justice, MJD, ADIL) — annuaire officiel service-public.fr | `nearby.py` | non | rien (seul le département est envoyé) |
| Fiche récapitulative PDF de la session | `recap.py` | non | rien (générée à la demande) |
| Mode « facile à lire », réponses en 6 langues, lecture à voix haute (synthèse vocale du navigateur) | `chat_assistant.py`, `ui_theme.py` | — | rien |
| Avis 👍/👎 sur chaque réponse | `assistant_app.py` | non | métadonnée anonyme dans le journal |

⚖️ Les règles des calculateurs, des grilles et des modèles de courriers ont été
vérifiées en décembre 2026, mais **doivent être relues par un avocat** avant
l'ouverture au public (voir la checklist).

### 📊 Statistiques d'usage anonymes

    python stats.py                # résumé du journal local
    python stats.py export.log     # résumé d'un export des logs Render

En ligne : `https://<votre-site>/?stats=<STATS_TOKEN>` (page désactivée si la
variable est absente ou fait moins de 16 caractères). Sur l'offre gratuite de
Render, le journal repart de zéro à chaque redémarrage.

### 🏷️ Marque blanche (partenaires)

Variables facultatives : `PARTNER_NAME` (« Proposé par … »), `PARTNER_TAGLINE`
(sous-titre) et `PARTNER_LOGO_PATH` (PNG, JPEG ou SVG du dépôt, 300 Ko max ;
intégré en `data:` car la politique de sécurité interdit les images externes).
Le nom du partenaire apparaît aussi sur la fiche récapitulative.

### 📚 Textes officiels (Légifrance)

Pour que l'assistant cite les articles de loi en vigueur, créez un compte
gratuit sur [piste.gouv.fr](https://piste.gouv.fr), abonnez une application à
l'API Légifrance, puis renseignez `PISTE_CLIENT_ID` et `PISTE_CLIENT_SECRET`
dans Render. Sans ces clés, l'assistant fonctionne en « mode limité » et ne
cite aucun article.

### Avant la mise en ligne : checklist

- [ ] **Faire valider le positionnement par un avocat** : frontière entre information
      et consultation juridique (loi n° 71-1130 du 31 décembre 1971, art. 54 et suivants),
      textes affichés (`compliance.py`, `legal_gate.py`) et responsabilité.
- [ ] **Clé Gemini en tier payant**, puis `GEMINI_PAID_TIER=true`.
- [ ] `APP_ENV=production`, `IP_HASH_SALT`, `EDITEUR_NOM`, `EDITEUR_CONTACT` renseignés
      (sinon l'assistant refuse de démarrer).
- [ ] Identifiants **PISTE / Légifrance** (`PISTE_CLIENT_ID`, `PISTE_CLIENT_SECRET`), puis
      tester `python legifrance.py "bail commercial révision"` : le client suit la
      documentation publique mais n'a pas encore été testé contre l'API réelle.
- [ ] `python eval/run_eval.py --live` : 100 % réussi.
- [ ] Filtrage anti-bot au niveau du proxy (ex. Cloudflare Turnstile) : les quotas par
      IP (`usage_limits.py`) freinent les abus mais ne les empêchent pas.
- [ ] `LAWYER_CONTACT_URL` : avocat partenaire (sinon, annuaire du CNB).
- [ ] Render : définir `APP_ENTRYPOINT=assistant_app.py` (lu par `start.sh`) et un Render
      Disk si les quotas doivent survivre aux redéploiements.

## Sécurité

Voir [SECURITY.md](SECURITY.md) pour le détail de l'audit de sécurité (clé API,
authentification, upload PDF, injection de prompt, rate limiting, stockage des
données, HTTPS, dépendances).

## Déploiement de la démo publique sur Render

La **version démo** (`demo_app.py`) se déploie sur [Render](https://render.com)
via les fichiers `Dockerfile`, `Caddyfile`, `start.sh` et `render.yaml` fournis.
Le conteneur fait tourner Streamlit en local (port 8501) derrière un reverse
proxy **Caddy** qui ajoute les en-têtes de sécurité (X-Frame-Options, CSP…) —
Streamlit ne sait pas les poser lui-même. Render place son propre HTTPS devant
le conteneur (certificat automatique, rien à gérer).

### Étapes

1. **Créer un compte** sur [render.com](https://render.com) (l'offre gratuite
   suffit pour une démo).
2. **Pousser le code sur un dépôt Git** (GitHub / GitLab / Bitbucket). Vérifier
   que `.env` et `auth_config.yaml` ne sont **pas** poussés (ils sont dans
   `.gitignore`).
3. Sur Render : **« New + » → « Blueprint »**, sélectionner le dépôt. Render
   lit `render.yaml` et propose de créer le service `audit-contrats-demo`.
4. **Renseigner la variable `GEMINI_API_KEY`** quand Render la demande (elle
   est stockée chiffrée, jamais dans le dépôt). `IP_HASH_SALT` est générée
   automatiquement.
5. **« Apply »** : Render construit l'image Docker et démarre le service
   (~3–5 min la première fois).
6. **Tester l'URL publique** fournie (`https://audit-contrats-demo.onrender.com`
   ou similaire) :
   - la fenêtre de consentement légal s'affiche au premier accès ;
   - l'analyse d'un **faux** contrat PDF fonctionne (⚠️ voir la section
     confidentialité — le tier Gemini gratuit exploite les données) ;
   - après 3 analyses, le message « Limite atteinte… » apparaît ;
   - vérifier les en-têtes : `curl -sI https://<votre-url>/ | grep -i -E 'x-frame|content-security|x-content-type|referrer'`.

### Vérifier avant de déployer

```bash
python verify_before_deploy.py      # doit afficher « Prêt au déploiement : OUI »
pip install -r requirements-dev.txt && pip-audit -r requirements.txt
```

### Tester l'image en local (optionnel, nécessite Docker)

```bash
docker build -t audit-demo .
docker run --rm -p 8080:8080 -e PORT=8080 -e GEMINI_API_KEY=xxxx audit-demo
# puis ouvrir http://localhost:8080
```

### Points d'attention (offre gratuite Render)

- Le service **se met en veille** après ~15 min sans trafic ; le réveil prend
  ~30 s au premier accès suivant.
- Le système de fichiers est **éphémère** : `demo_quota.json`, `demo_leads.json`
  et `demo_audit.log` sont **remis à zéro à chaque redéploiement**. Pour les
  conserver (récupérer les demandes de contact, garder le quota), ajouter un
  **Render Disk** monté sur `/app`, ou brancher une base externe.
- Passer la clé Gemini en **tier payant** (ou migrer vers Mistral) avant
  d'accepter de vrais contrats — cf. section confidentialité ci-dessus.

### Déployer la version complète (`app.py`) à la place

Voir la note en fin de `render.yaml` : changer l'entrée dans `start.sh`,
fournir `auth_config.yaml` au conteneur (Render Disk ou génération au
démarrage), et prévoir un disque pour `audit.log`.

## Déploiement en production (serveur nu / VPS)

- **HTTPS obligatoire.** Ne pas utiliser les options `server.sslCertFile` /
  `server.sslKeyFile` de Streamlit — Streamlit lui-même déconseille officiellement
  cette option en production ("has not gone through security audits"). Utiliser
  un reverse proxy pour la terminaison TLS — voir `Caddyfile.example` (certificat
  Let's Encrypt automatique) :
  ```bash
  cp Caddyfile.example Caddyfile
  # éditer Caddyfile : remplacer votre-domaine.com par votre vrai domaine
  caddy run --config Caddyfile
  ```
  `.streamlit/config.toml` restreint déjà Streamlit à `127.0.0.1` (`server.address`)
  pour que seul Caddy — pas le public — puisse l'atteindre directement.
- **Ne jamais committer** `.env`, `auth_config.yaml`, ou `audit.log` (déjà exclus
  via `.gitignore`) — utiliser les secrets du service d'hébergement en production.
- **Avant chaque déploiement**, scanner les dépendances :
  ```bash
  pip install -r requirements-dev.txt
  pip-audit -r requirements.txt
  ```
- `.streamlit/config.toml` : `showErrorDetails = "none"` déjà activé pour éviter
  toute fuite de traceback dans le navigateur.

## Playbooks de contrôle appliqués

8 playbooks distincts (Bail commercial, NDA, Contrat de prestation, CGV/CGU,
Bail d'habitation, Contrat de travail, Devis de travaux, Général) sont définis dans `analyzer.py` (`CONTRACT_TYPES`) — consultables en
détail dans l'application, sidebar → "Playbooks de contrôle". Pour les
ajuster à vos propres standards internes, éditez directement ce dictionnaire
(règles, pondérations de risque, clauses standards attendues par type).
