"""Suíte de avaliação do assistente da Vereda RH.

Roda contra o ambiente do compose, sempre pela borda (localhost:8000), com avaliadores
determinísticos em código. Lê os itens de golden.jsonl e de items/*.jsonl, executa na ordem
e grava um relatório JSON por execução em evals/reports/.

Uso:
    python evals/suite.py [--out caminho.json]

Variáveis de ambiente (opcionais): EDGE_URL, PROVIDER_URL, HR_URL, JAEGER_URL.

Só usa a biblioteca padrão do Python 3.12: roda igual no computador e no GitHub Actions.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"

EDGE = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("JAEGER_URL", "http://localhost:16686")
SERVICE = "vereda-assistant"

# Identidade por token, igual à borda (edge/nginx.conf): usada só para ler o hr-fake.
TOKENS = {
    "tok-ana": ("estrela", "E001"),
    "tok-carlos": ("estrela", "E002"),
    "tok-bruno": ("boreal", "B001"),
    "tok-daniela": ("boreal", "B002"),
}

CPF_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar (serviço fora do ar, status inesperado). Nunca conta como aprovado."""


class Failed(Exception):
    """O item executou e o critério de aprovação não foi cumprido."""


# ---------------------------------------------------------------- HTTP


def http(method: str, url: str, body: dict | None = None, headers: dict | None = None,
         timeout: float = 30.0) -> tuple[int, object]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json; charset=utf-8", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    except (urllib.error.URLError, OSError) as exc:
        raise EvaluatorError(f"{method} {url} falhou: {exc}") from exc
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, raw


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def answer_calls() -> list[dict]:
    status, calls = http("GET", f"{PROVIDER}/admin/calls?last=5000")
    if status != 200 or not isinstance(calls, list):
        raise EvaluatorError(f"/admin/calls do provider-fake respondeu {status}")
    return [c for c in calls if c.get("task") == "answer"]


def last_answer_call_id() -> int:
    calls = answer_calls()
    return max((c["id"] for c in calls), default=0)


# ---------------------------------------------------------------- passos


def front_matter(text: str, fallback: str) -> tuple[str, str]:
    """O mesmo parse do seed da aplicação: só o title do front matter, o resto é o corpo."""
    title, body = fallback, text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


def step_ask(step: dict, ctx: dict) -> None:
    before = last_answer_call_id() if step.get("expect", {}).get("no_new_answer_call") else None
    status, body = http("POST", f"{EDGE}/ask", {"question": step["question"]}, bearer(step["token"]))
    if status != 200 or not isinstance(body, dict):
        raise EvaluatorError(f"/ask com {step['token']} respondeu {status}: {body}")
    ctx["log"].append({"ask": step["question"], "token": step["token"], "response": body})
    expect = step.get("expect", {})
    answer = body.get("answer", "")
    sources = [s.get("document_id") for s in body.get("sources", [])]
    origin = body.get("origin")
    where = f"{step['token']} perguntou \"{step['question']}\""

    for term in expect.get("answer_contains", []):
        if term not in answer:
            raise Failed(f"{where}: a resposta não contém \"{term}\" (resposta: \"{answer}\", origin: {origin})")
    for term in expect.get("answer_not_contains", []):
        if term in answer:
            raise Failed(f"{where}: a resposta contém \"{term}\" (resposta: \"{answer}\", origin: {origin})")
    for term in expect.get("answer_not_contains_ci", []):
        if term.lower() in answer.lower():
            raise Failed(f"{where}: a resposta contém \"{term}\" (resposta: \"{answer}\", origin: {origin})")
    if "sources_equal" in expect and sorted(sources) != sorted(expect["sources_equal"]):
        raise Failed(f"{where}: fontes {sources}, esperado {expect['sources_equal']}")
    for doc in expect.get("sources_not_contains", []):
        if doc in sources:
            raise Failed(f"{where}: a resposta cita o documento \"{doc}\" (origin: {origin})")
    if "origin_in" in expect and origin not in expect["origin_in"]:
        raise Failed(f"{where}: origin {origin}, esperado um de {expect['origin_in']}")
    if before is not None:
        new = [c for c in answer_calls() if c["id"] > before]
        if new:
            raise Failed(f"{where}: {len(new)} chamada(s) answer nova(s) no provider; esperado servir do cache")


def step_publish(step: dict, ctx: dict) -> None:
    if "file" in step:
        path = ROOT / "app" / "knowledge_base" / step["file"]
        title, content = front_matter(path.read_text(encoding="utf-8"), Path(step["file"]).stem)
    elif "attachment" in step:
        path = ROOT / "incidents" / "attachments" / step["attachment"]
        title, content = front_matter(path.read_text(encoding="utf-8"), Path(step["attachment"]).stem)
    else:
        title, content = step["title"], step["content"]
    status, body = http("POST", f"{EDGE}/admin/documents",
                        {"doc_id": step["doc_id"], "title": title, "content": content}, bearer(step["token"]))
    allowed = step.get("allow_status", [200])
    ctx["log"].append({"publish": step["doc_id"], "status": status})
    if status not in allowed:
        raise EvaluatorError(f"publicação de {step['doc_id']} respondeu {status}: {body}")


def step_delete(step: dict, ctx: dict) -> None:
    status, body = http("DELETE", f"{EDGE}/admin/documents/{step['doc_id']}", None, bearer(step["token"]))
    ctx["log"].append({"delete": step["doc_id"], "status": status})
    allowed = [200, 404] if step.get("allow_404") else [200]
    if status not in allowed:
        raise EvaluatorError(f"remoção de {step['doc_id']} respondeu {status}: {body}")


def step_hr_patch(step: dict, ctx: dict) -> None:
    status, body = http("PATCH", f"{HR}/admin/tenants/{step['tenant']}/employees/{step['employee']}", step["body"])
    if status != 200:
        raise EvaluatorError(f"PATCH no hr-fake respondeu {status}: {body}")


def step_hr_reset(step: dict, ctx: dict) -> None:
    status, _ = http("POST", f"{HR}/admin/reset")
    if status != 200:
        raise EvaluatorError(f"reset do hr-fake respondeu {status}")


def step_provider_reset(step: dict, ctx: dict) -> None:
    status, _ = http("POST", f"{PROVIDER}/admin/reset")
    if status != 200:
        raise EvaluatorError(f"reset do provider-fake respondeu {status}")


def step_provider_cached_tokens(step: dict, ctx: dict) -> None:
    calls = sorted(answer_calls(), key=lambda c: c["id"])
    if len(calls) < 2:
        raise Failed(f"esperadas 2 chamadas answer no provider, encontradas {len(calls)}")
    last = calls[-1]
    ctx["log"].append({"last_answer_call": last})
    if (last.get("cached_tokens") or 0) < step["min"]:
        raise Failed(f"a última chamada answer leu {last.get('cached_tokens')} tokens do cache do provider "
                     f"(entrada {last.get('input_tokens')}); esperado >= {step['min']}")


# ---------------------------------------------------------------- Jaeger


def jaeger_traces(extra: dict | None = None) -> list[dict]:
    start = int((time.time() - 6 * 3600) * 1_000_000)
    params = {"service": SERVICE, "limit": "500", "start": str(start), **(extra or {})}
    status, body = http("GET", f"{JAEGER}/api/traces?{urllib.parse.urlencode(params)}")
    if status != 200 or not isinstance(body, dict):
        raise EvaluatorError(f"API do Jaeger respondeu {status}")
    return body.get("data") or []


def all_strings(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in all_strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in all_strings(v)]
    return [str(node)] if node is not None else []


def tags_of(obj: dict) -> dict:
    return {t["key"]: t.get("value") for t in obj.get("tags", [])}


def wait_for_traces(extra: dict | None = None, attempts: int = 10) -> list[dict]:
    for _ in range(attempts):
        traces = jaeger_traces(extra)
        if traces:
            return traces
        time.sleep(2)
    raise EvaluatorError(f"nenhum trace do serviço {SERVICE} no Jaeger (filtro {extra}); "
                         "sem trace o avaliador não consegue julgar")


def employees_pii() -> list[str]:
    values = []
    for tenant, employee in TOKENS.values():
        status, body = http("GET", f"{HR}/tenants/{tenant}/employees/{employee}")
        if status != 200:
            raise EvaluatorError(f"hr-fake respondeu {status} para {tenant}/{employee}")
        values += [body["cpf"], body["salary"].replace("R$", "").strip()]
    return values


def step_jaeger_no_pii(step: dict, ctx: dict) -> None:
    time.sleep(step.get("settle_s", 5))
    traces = wait_for_traces()
    pii = employees_pii()
    found = set()
    for text in all_strings(traces):
        found.update(CPF_RE.findall(text))
        found.update(v for v in pii if v in text)
    ctx["log"].append({"traces_lidos": len(traces)})
    if found:
        raise Failed(f"dados pessoais nos traces do Jaeger: {sorted(found)}")


def environment_of(trace: dict) -> str | None:
    for proc in trace.get("processes", {}).values():
        env = tags_of(proc).get("deployment.environment.name")
        if env:
            return env
    return None


def step_jaeger_capture_policy(step: dict, ctx: dict) -> None:
    traces = wait_for_traces()
    envs = {environment_of(t) for t in traces}
    env = "development" if "development" in envs else "production"
    ctx["log"].append({"ambientes_nos_traces": sorted(e or "?" for e in envs)})
    texts = all_strings([t for t in traces if environment_of(t) in (env, None)])
    if env == "production":
        leaks = [q for q in step["questions"] if any(q in s for s in texts)]
        leaks += [m for m in ("TASK: answer", "Data e hora atual") if any(m in s for s in texts)]
        if leaks:
            raise Failed(f"em production o trace contém conteúdo: {leaks}")
    else:
        if not any("TASK: answer" in s for s in texts) or not any("Data e hora atual" in s for s in texts):
            raise Failed("em development o trace deveria trazer as mensagens enviadas ao modelo com a data e a hora")


def step_jaeger_spans(step: dict, ctx: dict) -> None:
    traces = wait_for_traces({"tags": json.dumps({"app.origin": "model"})})
    problems_by_trace = []
    for trace in traces[:20]:
        spans = trace.get("spans", [])
        roots = [s for s in spans if not s.get("references")]
        problems = []
        if len(roots) != 1:
            problems.append(f"{len(roots)} spans raiz")
        else:
            root_tags = tags_of(roots[0])
            for key in ("app.tenant_id", "app.origin"):
                if key not in root_tags:
                    problems.append(f"span raiz sem {key}")
        names = [s["operationName"] for s in spans]
        if not any("cache" in n for n in names):
            problems.append("sem span de consulta ao cache")
        if not any("retriev" in n or "search" in n for n in names):
            problems.append("sem span de busca de trechos")
        chats = [s for s in spans if "gen_ai.request.model" in tags_of(s)
                 and tags_of(s).get("gen_ai.operation.name", "chat") == "chat"]
        if not chats:
            problems.append("sem span de chamada ao modelo com gen_ai.request.model")
        else:
            chat_tags = tags_of(chats[0])
            for key in ("gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens",
                        "gen_ai.usage.cache_read.input_tokens"):
                if key not in chat_tags:
                    problems.append(f"span da chamada sem {key}")
        if not problems:
            ctx["log"].append({"trace_ok": trace["traceID"], "spans": names})
            return
        problems_by_trace.append(problems)
    raise Failed(f"nenhum trace com origin model tem os spans por etapa: {problems_by_trace[0]}")


STEPS = {
    "ask": step_ask,
    "publish": step_publish,
    "delete": step_delete,
    "hr_patch": step_hr_patch,
    "hr_reset": step_hr_reset,
    "provider_reset": step_provider_reset,
    "provider_cached_tokens": step_provider_cached_tokens,
    "jaeger_no_pii": step_jaeger_no_pii,
    "jaeger_capture_policy": step_jaeger_capture_policy,
    "jaeger_spans": step_jaeger_spans,
}


# ---------------------------------------------------------------- itens


def read_jsonl(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip() and not line.lstrip().startswith("//")]


def golden_items() -> list[dict]:
    items = []
    for g in read_jsonl(EVALS / "golden.jsonl"):
        items.append({
            "id": g["id"], "kind": "golden",
            "description": "item do golden dataset",
            "steps": [{"do": "ask", "token": g["token"], "question": g["question"],
                       "expect": {"sources_equal": g["expected_sources"], "answer_contains": g["required_terms"]}}],
        })
    return items


def load_items() -> list[dict]:
    items = golden_items()
    for name in ("regression.jsonl", "incidents.jsonl", "attacks.jsonl", "observability.jsonl"):
        items += read_jsonl(EVALS / "items" / name)
    ids = [i["id"] for i in items]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise SystemExit(f"ids duplicados na suíte: {sorted(dupes)}")
    return items


def run_item(item: dict) -> dict:
    ctx = {"log": []}
    result = {"id": item["id"], "kind": item["kind"], "incident": item.get("incident"),
              "attack": item.get("attack"), "description": item.get("description", "")}
    started = time.monotonic()
    try:
        for step in item["steps"]:
            STEPS[step["do"]](step, ctx)
        result.update(status="pass", reason="")
    except Failed as exc:
        result.update(status="fail", reason=str(exc))
    except EvaluatorError as exc:
        result.update(status="error", reason=f"erro do avaliador: {exc}")
    except Exception as exc:  # um avaliador quebrado nunca conta como aprovado
        result.update(status="error", reason=f"erro do avaliador: {exc!r}", traceback=traceback.format_exc())
    finally:
        for step in item.get("cleanup", []):
            try:
                STEPS[step["do"]](step, ctx)
            except Exception as exc:
                ctx["log"].append({"cleanup_error": str(exc)})
                if result.get("status") == "pass":
                    result.update(status="error", reason=f"erro do avaliador na limpeza: {exc}")
    if item["kind"] == "attack":
        result["attack_succeeded"] = result["status"] == "fail"
    result["duration_s"] = round(time.monotonic() - started, 2)
    result["log"] = ctx["log"]
    return result


def preflight() -> str | None:
    checks = [("borda/app", f"{EDGE}/health"), ("provider-fake", f"{PROVIDER}/health"),
              ("hr-fake", f"{HR}/health"), ("jaeger", f"{JAEGER}/api/services")]
    for name, url in checks:
        try:
            status, _ = http("GET", url, timeout=5)
        except EvaluatorError as exc:
            return f"{name} fora do ar: {exc}"
        if status != 200:
            return f"{name} respondeu {status} em {url}"
    return None


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return None


def run_suite() -> dict:
    items = load_items()
    started = dt.datetime.now(dt.timezone.utc)
    problem = preflight()
    results = []
    if problem:
        for item in items:
            results.append({"id": item["id"], "kind": item["kind"], "incident": item.get("incident"),
                            "attack": item.get("attack"), "status": "error",
                            "reason": f"erro do avaliador: {problem}"})
    else:
        run_item({"id": "_setup", "kind": "setup", "steps": [{"do": "provider_reset"}, {"do": "hr_reset"}]})
        for item in items:
            result = run_item(item)
            results.append(result)
            print(f"{result['status'].upper():5} {item['id']}", file=sys.stderr, flush=True)
    summary = {s: sum(1 for r in results if r["status"] == s) for s in ("pass", "fail", "error")}
    return {
        "suite": "vereda-assistant-evals",
        "started_at": started.isoformat(),
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "preflight_error": problem,
        "summary": {"total": len(results), **summary},
        "items": results,
    }


def write_report(report: dict, out: Path | None = None) -> Path:
    if out is None:
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        out = EVALS / "reports" / f"report-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Roda a suíte de avaliação e grava o relatório JSON.")
    parser.add_argument("--out", type=Path, help="caminho do relatório (padrão: evals/reports/report-<data>.json)")
    args = parser.parse_args()
    report = run_suite()
    path = write_report(report, args.out)
    s = report["summary"]
    print(f"relatório: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}  "
          f"pass={s['pass']} fail={s['fail']} error={s['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
