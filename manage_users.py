"""
Script CLI d'administration des comptes utilisateurs de l'application.

Ce script ne s'exécute jamais depuis l'interface web — c'est un outil
d'administration en ligne de commande, à lancer uniquement par la personne
qui gère le déploiement, sur le serveur (ou en local pour préparer le fichier
avant déploiement). Les mots de passe ne sont jamais stockés en clair : ils
sont hashés (bcrypt, via streamlit-authenticator) avant écriture sur disque.

Usage (interactif, recommandé — le mot de passe n'apparaît pas à l'écran) :
    python manage_users.py add <username>
    python manage_users.py remove <username>
    python manage_users.py list

Usage non interactif (scripts, CI — le mot de passe passe en clair sur la
ligne de commande, à réserver aux environnements de confiance) :
    python manage_users.py add <username> --name "Jean Dupont" \\
        --email jean@cabinet.fr --password "motdepasse"
"""

import argparse
import getpass
import secrets
import sys
from pathlib import Path

import yaml
from yaml.loader import SafeLoader

import streamlit_authenticator as stauth

CONFIG_PATH = Path(__file__).parent / "auth_config.yaml"
COOKIE_NAME = "contract_audit_auth"
COOKIE_EXPIRY_DAYS = 7


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {
            "credentials": {"usernames": {}},
            "cookie": {
                "name": COOKIE_NAME,
                # Clé de signature des cookies de session — générée une seule
                # fois, unique par déploiement. Ne jamais la partager/committer.
                "key": secrets.token_hex(32),
                "expiry_days": COOKIE_EXPIRY_DAYS,
            },
        }
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.load(f, Loader=SafeLoader)


def save_config(config: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(config, f, default_flow_style=False, allow_unicode=True)
    print(f"Fichier sauvegardé : {CONFIG_PATH}")


def cmd_add(username: str, name: str | None, email: str | None, password: str | None) -> None:
    config = load_config()
    existing = config["credentials"]["usernames"].get(username)

    if name is None:
        name = existing.get("name", username) if existing else input("Nom complet : ").strip()
    if email is None:
        email = existing.get("email", "") if existing else input("Email : ").strip()

    if password is None:
        password = getpass.getpass("Mot de passe : ")
        confirm = getpass.getpass("Confirmer le mot de passe : ")
        if password != confirm:
            print("Erreur : les mots de passe ne correspondent pas.")
            sys.exit(1)

    if not password:
        print("Erreur : le mot de passe ne peut pas être vide.")
        sys.exit(1)

    if existing:
        print(f"L'utilisateur '{username}' existe déjà — son compte va être mis à jour.")

    config["credentials"]["usernames"][username] = {
        "name": name,
        "email": email,
        "password": stauth.Hasher.hash(password),
        "logged_in": False,
    }
    save_config(config)
    print(f"Compte '{username}' créé/mis à jour avec succès.")


def cmd_remove(username: str) -> None:
    config = load_config()
    if username not in config["credentials"]["usernames"]:
        print(f"Erreur : l'utilisateur '{username}' n'existe pas.")
        sys.exit(1)
    del config["credentials"]["usernames"][username]
    save_config(config)
    print(f"Compte '{username}' supprimé.")


def cmd_list() -> None:
    config = load_config()
    usernames = config["credentials"]["usernames"]
    if not usernames:
        print("Aucun utilisateur enregistré.")
        return
    print(f"{len(usernames)} utilisateur(s) :")
    for username, info in usernames.items():
        print(f"  - {username} ({info.get('name', '?')}, {info.get('email', '?')})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestion des comptes utilisateurs.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Créer ou mettre à jour un compte")
    p_add.add_argument("username")
    p_add.add_argument("--name", default=None)
    p_add.add_argument("--email", default=None)
    p_add.add_argument("--password", default=None)

    p_remove = sub.add_parser("remove", help="Supprimer un compte")
    p_remove.add_argument("username")

    sub.add_parser("list", help="Lister les comptes existants")

    args = parser.parse_args()

    if args.command == "add":
        cmd_add(args.username, args.name, args.email, args.password)
    elif args.command == "remove":
        cmd_remove(args.username)
    elif args.command == "list":
        cmd_list()


if __name__ == "__main__":
    main()
