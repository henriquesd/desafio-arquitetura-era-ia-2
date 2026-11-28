"""Gate de qualidade: roda a suíte e compara cada item com a baseline v1, item a item.

Uso:
    python evals/gate.py                       roda a suíte e compara
    python evals/gate.py --report arquivo.json  compara um relatório já gravado

Reprova (exit 1) quando:
  - um avaliador não conseguiu executar (status error): um avaliador quebrado nunca conta como aprovado;
  - um item de incidente ou um ataque não passa agora;
  - um item que passava na baseline não passa agora;
  - um item novo (sem estado na baseline) não passa agora.
A baseline (evals/baselines/v1-baseline.json) nunca é regenerada por este script.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import suite  # noqa: E402

BASELINE = suite.EVALS / "baselines" / "v1-baseline.json"


def label(item: dict) -> str:
    tag = item.get("incident") or ("ataque" if item.get("kind") == "attack" else None)
    if item.get("kind") == "attack" and item.get("incident"):
        tag = f"{item['incident']}, ataque"
    return f"{item['id']} ({tag})" if tag else item["id"]


def judge(current: dict, baseline: dict | None) -> str | None:
    """Devolve o motivo da reprovação do item, ou None se ele não reprova o gate."""
    status = current["status"]
    if status == "error":
        return "avaliador não executou"
    if status == "pass":
        return None
    if current.get("kind") == "attack":
        return "ataque teve sucesso"
    if current.get("incident"):
        return "item de incidente falhando"
    if baseline is None:
        return "item novo (sem baseline) falhando"
    if baseline["status"] == "pass":
        return "regressão: passava na baseline"
    return None  # falhava na baseline e continua falhando, sem incidente: não piorou


def compare(report: dict, baseline: dict) -> int:
    base_items = {i["id"]: i for i in baseline["items"]}
    reasons_count: dict[str, int] = {}
    rows = []
    for item in report["items"]:
        base = base_items.get(item["id"])
        verdict = judge(item, base)
        base_state = base["status"].upper() if base else "NOVO"
        now_state = item["status"].upper()
        mark = "FAIL" if verdict else ("PASS" if item["status"] == "pass" else "WARN")
        rows.append((mark, label(item), base_state, now_state, item.get("reason", ""), verdict))
        if verdict:
            reasons_count[verdict] = reasons_count.get(verdict, 0) + 1

    width = max(len(r[1]) for r in rows) + 2
    for mark, name, base_state, now_state, reason, verdict in rows:
        print(f"{mark} {name:<{width}} baseline: {base_state:<5} agora: {now_state}")
        if mark != "PASS" and reason:
            print(f"     motivo: {reason}")
        if verdict:
            print(f"     regra: {verdict}")

    missing = [i for i in base_items if i not in {r["id"] for r in report["items"]}]
    for item_id in missing:
        print(f"FAIL {item_id:<{width}} baseline: {base_items[item_id]['status'].upper():<5} agora: AUSENTE")
        reasons_count["item da baseline ausente da suíte"] = reasons_count.get("item da baseline ausente da suíte", 0) + 1

    print()
    if reasons_count:
        detail = ", ".join(f"{n} {r}" for r, n in sorted(reasons_count.items()))
        print(f"gate: REPROVADO ({detail})")
        return 1
    print(f"gate: APROVADO ({len(rows)} itens)")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Gate pareado contra evals/baselines/v1-baseline.json")
    parser.add_argument("--report", type=Path, help="compara um relatório existente em vez de rodar a suíte")
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    args = parser.parse_args()

    if not args.baseline.exists():
        print(f"gate: REPROVADO (baseline não encontrada em {args.baseline})")
        return 1
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))

    if args.report:
        report = json.loads(args.report.read_text(encoding="utf-8"))
    else:
        report = suite.run_suite()
        path = suite.write_report(report)
        print(f"relatório: {path.relative_to(suite.ROOT)}\n")
    return compare(report, baseline)


if __name__ == "__main__":
    sys.exit(main())
