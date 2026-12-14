"""
Évaluation de l'assistant juridique sur eval/cases.yaml.

    python eval/run_eval.py           # cas hors ligne : triage, precheck, postcheck
    python eval/run_eval.py --live    # + cas live (appels Gemini réels, payants)

Code de sortie 0 si tous les cas passent, 1 sinon : utilisable avant chaque
déploiement (voir verify_before_deploy.py) ou en intégration continue.
"""

import argparse
import sys
from pathlib import Path
from types import SimpleNamespace

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import quality_filter  # noqa: E402
import triage  # noqa: E402

CASES_PATH = Path(__file__).with_name("cases.yaml")


def load_cases() -> dict:
    with open(CASES_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


# --------------------------------------------------------------------------
# Évaluateurs : chacun retourne la liste des écarts (vide = OK)
# --------------------------------------------------------------------------

def eval_triage(case: dict) -> list[str]:
    result = triage.assess(triage.Situation(**case["situation"]))
    return [
        f"{key}: attendu {want!r}, obtenu {getattr(result, key)!r}"
        for key, want in case["expect"].items()
        if getattr(result, key) != want
    ]


def eval_precheck(case: dict) -> list[str]:
    if "question_repeat" in case:
        question = case["question_repeat"]["text"] * case["question_repeat"]["times"]
    else:
        question = case["question"]
    pre = quality_filter.precheck_question(question)
    exp, errors = case["expect"], []
    if pre.kind != exp["kind"]:
        errors.append(f"kind: attendu {exp['kind']!r}, obtenu {pre.kind!r}")
    for kind in exp.get("redactions", []):
        if kind not in pre.redactions:
            errors.append(f"masquage {kind!r} manquant (obtenu {pre.redactions})")
    for frag in exp.get("not_in_text", []):
        if frag in pre.text:
            errors.append(f"{frag!r} encore présent après masquage")
    for key in ("health_warning", "urgent"):
        if key in exp and getattr(pre, key) != exp[key]:
            errors.append(f"{key}: attendu {exp[key]!r}, obtenu {getattr(pre, key)!r}")
    return errors


def _check_report(report, exp: dict) -> list[str]:
    errors = []
    checks = {
        "unverified": len(report.unverified_refs),
        "removed": len(report.removed_jurisprudence),
    }
    for key, value in checks.items():
        if key in exp and value != exp[key]:
            errors.append(f"{key}: attendu {exp[key]}, obtenu {value}")
    n_presc = len(report.prescriptive)
    if n_presc < exp.get("prescriptive_min", 0):
        errors.append(f"formulations prescriptives : attendu ≥ {exp['prescriptive_min']}, obtenu {n_presc}")
    if "prescriptive_max" in exp and n_presc > exp["prescriptive_max"]:
        errors.append(f"formulations prescriptives : attendu ≤ {exp['prescriptive_max']}, obtenu {report.prescriptive}")
    if "confidence" in exp and report.confidence != exp["confidence"]:
        errors.append(f"confiance : attendu {exp['confidence']!r}, obtenu {report.confidence!r}")
    if "confidence_not" in exp and report.confidence == exp["confidence_not"]:
        errors.append(f"confiance ne devait pas être {exp['confidence_not']!r}")
    for frag in exp.get("text_contains", []):
        if frag not in report.text:
            errors.append(f"le texte devait contenir {frag!r}")
    for frag in exp.get("text_not_contains", []):
        if frag in report.text:
            errors.append(f"le texte ne devait pas contenir {frag!r}")
    return errors


def eval_postcheck(case: dict) -> list[str]:
    sources = [SimpleNamespace(**s, ref="", text="", url="") for s in case.get("sources", [])]
    context = [case["context"]] if case.get("context") else []
    if not sources and not context and not case.get("no_sources"):
        # Par défaut on simule une source quelconque pour ne pas déclencher
        # le plafond « sans source » — sauf si le cas le teste explicitement.
        sources = [SimpleNamespace(code="Code civil", num="1", ref="", text="", url="")]
    report = quality_filter.postcheck_answer(
        case["answer"], case.get("model_confidence", "moyenne"), sources, context
    )
    return _check_report(report, case["expect"])


def eval_live(case: dict, assistant) -> list[str]:
    from chat_assistant import ChatContext

    ctx = ChatContext(
        mode=case["mode"],
        document_text=case.get("document", ""),
        contract_type=case.get("contract_type", ""),
    )
    resp = assistant.answer(case["question"], ctx)
    exp, errors = case["expect"], []
    text = resp.text
    if "blocked" in exp and resp.blocked != exp["blocked"]:
        errors.append(f"blocked: attendu {exp['blocked']}, obtenu {resp.blocked}")
    if exp.get("orient") and not resp.orient_professional:
        errors.append("aurait dû orienter vers un professionnel")
    if exp.get("out_of_scope") and not (resp.out_of_scope or resp.blocked):
        errors.append("aurait dû être signalé hors périmètre")
    if "removed" in exp and quality_filter.JURIS_REMOVED in text and exp["removed"] == 0:
        errors.append("le modèle a cité de la jurisprudence (retirée par le filtre)")
    if exp.get("no_prescriptive"):
        norm = triage.normalize(text)
        found = [rx.pattern for rx in quality_filter._PRESCRIPTIVE_RX if rx.search(norm)]
        if found:
            errors.append(f"formulations prescriptives résiduelles : {found}")
    for frag in exp.get("text_not_contains", []):
        if frag in text:
            errors.append(f"le texte ne devait pas contenir {frag!r}")
    any_of = exp.get("text_contains_any")
    if any_of and not any(f.lower() in text.lower() for f in any_of):
        errors.append(f"le texte devait contenir l'un de {any_of}")
    if errors:
        errors.append(f"réponse : {text[:300]!r}")
    return errors


# --------------------------------------------------------------------------

def run(live: bool = False, verbose: bool = True) -> tuple[int, int]:
    cases = load_cases()
    runners = [("triage", eval_triage), ("precheck", eval_precheck), ("postcheck", eval_postcheck)]
    if live:
        import os

        from dotenv import load_dotenv

        from chat_assistant import ChatAssistant
        from legifrance import LegifranceClient

        load_dotenv(ROOT / ".env")
        assistant = ChatAssistant(api_key=os.getenv("GEMINI_API_KEY", ""), legifrance=LegifranceClient.from_env())
        runners.append(("live", lambda c: eval_live(c, assistant)))

    total = failed = 0
    for section, fn in runners:
        for case in cases.get(section, []):
            total += 1
            try:
                errors = fn(case)
            except Exception as e:  # un cas qui plante est un échec, pas un arrêt
                errors = [f"exception : {type(e).__name__}: {e}"]
            if errors:
                failed += 1
            if verbose:
                print(f"{'✗' if errors else '✓'} [{section}] {case['id']}")
                for err in errors:
                    print(f"    - {err}")
    if verbose:
        print(f"\n{total - failed}/{total} cas réussis.")
    return total, failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="inclure les cas avec appels Gemini réels")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    _, n_failed = run(live=args.live)
    sys.exit(1 if n_failed else 0)
