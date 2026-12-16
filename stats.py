"""
Statistiques d'usage anonymes, calculées à partir du journal d'audit.

Le journal ne contient que des métadonnées (type d'événement, niveau de
confiance, type de contrat…) et une empreinte d'IP salée : aucune question,
aucune réponse, aucun contrat. Les statistiques ci-dessous n'exposent même
pas ces empreintes, seulement leur nombre.

    python stats.py                 # résumé du journal local (audit.log*)
    python stats.py chemin/vers/log # autre fichier (ex. export des logs Render)

Sur l'offre gratuite de Render, le disque est effacé à chaque redémarrage :
pour un suivi durable, exporter les logs stdout de la plateforme.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) [\d:,]+ \| (.*)$")
_PAIR = re.compile(r"(\w+)=(\S*)")

# Champs regroupés dans le résumé (jamais l'empreinte d'IP elle-même).
_BREAKDOWNS = {
    "question_answered": ("mode", "confidence"),
    "answer_feedback": ("mode", "value"),
    "question_blocked": ("kind",),
    "triage_completed": ("level", "domain", "profile"),
    "analysis_completed": ("contract_type", "score"),
    "tool_used": ("tool",),
}


@dataclass
class Summary:
    events: Counter = field(default_factory=Counter)
    by_day: Counter = field(default_factory=Counter)
    breakdowns: dict = field(default_factory=dict)
    unique_clients: int = 0
    first_day: str = ""
    last_day: str = ""

    @property
    def satisfaction(self) -> float | None:
        fb = self.breakdowns.get("answer_feedback", {}).get("value", Counter())
        total = fb["up"] + fb["down"]
        return round(100 * fb["up"] / total, 1) if total else None


def summarize(lines) -> Summary:
    s = Summary()
    clients = set()
    for line in lines:
        m = _LINE.match(line.strip())
        if not m:
            continue
        day, rest = m.groups()
        fields = dict(_PAIR.findall(rest))
        if fields.get("user") != "public":
            continue
        action = fields.get("action", "?")
        s.events[action] += 1
        s.by_day[day] += 1
        if fields.get("ip"):
            clients.add(fields["ip"])
        for key in _BREAKDOWNS.get(action, ()):
            if key in fields:
                s.breakdowns.setdefault(action, {}).setdefault(key, Counter())[fields[key]] += 1
        s.first_day = min(s.first_day or day, day)
        s.last_day = max(s.last_day, day)
    s.unique_clients = len(clients)
    return s


def read_logs(path: Path | None = None) -> list[str]:
    paths = [path] if path else sorted(Path(__file__).parent.glob("audit.log*"))
    lines: list[str] = []
    for p in paths:
        try:
            lines.extend(p.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            continue
    return lines


def format_summary(s: Summary) -> str:
    if not s.events:
        return "Aucun événement de l'assistant public dans le journal."
    out = [f"Période : {s.first_day} → {s.last_day}",
           f"Visiteurs distincts (empreintes) : {s.unique_clients}", "", "Événements :"]
    out += [f"  {a:<24} {n}" for a, n in s.events.most_common()]
    for action, keys in s.breakdowns.items():
        for key, counter in keys.items():
            detail = ", ".join(f"{k}={n}" for k, n in counter.most_common())
            out.append(f"  {action}.{key} : {detail}")
    if s.satisfaction is not None:
        out += ["", f"Réponses jugées utiles : {s.satisfaction} %"]
    return "\n".join(out)


if __name__ == "__main__":
    arg = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    print(format_summary(summarize(read_logs(arg))))
