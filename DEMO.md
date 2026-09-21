# Version démo publique

La version démo (`demo_app.py`) est **séparée** de la version complète
(`app.py`, inchangée). Elle réutilise les mêmes modules d'analyse.

## Lancer la démo

```bash
venv\Scripts\activate
streamlit run demo_app.py
```

(La version complète reste accessible avec `streamlit run app.py`.)

## Ce que la démo limite

| Limitation | Valeur | Où la régler |
|---|---|---|
| Analyses gratuites / jour / IP | 3 | `demo_config.py` → `MAX_ANALYSES_PER_DAY` |
| Pages maximum par contrat | 5 | `demo_config.py` → `MAX_PAGES` |
| Clauses affichées | 2 (les autres floutées) | `demo_config.py` → `VISIBLE_CLAUSES` |
| Mode Approfondi | désactivé | démo en mode Rapide uniquement |
| Export PDF / Word | désactivé | remplacé par un appel à l'abonnement |

Un filigrane « DÉMO GRATUITE » et des boutons « Passer à la version
complète » sont présents sur toutes les pages.

## À personnaliser avant mise en ligne

Dans `demo_config.py` :
- `CABINET_COUNT` — remplacer le placeholder par le chiffre réel
- `UPGRADE_URL` — pointer vers votre page d'abonnement ou email commercial
- `TESTIMONIAL` — le témoignage est actuellement **fictif** et affiché comme
  tel ; le remplacer par un vrai témoignage (avec accord de l'auteur) ou le
  retirer

## Données collectées

- `demo_quota.json` — compteur d'analyses par IP et par jour
- `demo_leads.json` — demandes du formulaire de contact (nom, email, cabinet,
  message). **Aucun email n'est envoyé** : à consulter directement sur le
  serveur. Les deux fichiers sont exclus de Git (`.gitignore`).

## Rappel confidentialité

Le quota par IP est une **friction anti-abus**, pas une barrière de sécurité
(contournable par VPN / IP partagée). Et surtout : une démo publique
**doit** utiliser une clé Gemini en **tier payant** — le tier gratuit
autorise Google à exploiter les contenus soumis (cf. `README.md`).
