"""Run the agent evaluation against a running backend, as the test user.

    # once: build the corpus and load it into an "Eval" workspace
    uv run --frozen python -m evals.run setup --corpus /tmp/corpus --processing-model <ai_model_id>
    # ask every question with one or more chat models (ai_model ids)
    uv run --frozen python -m evals.run ask --model <id> [--model <id> ...] [--only q1,q2] [--out results.json]

Reads TEST_USER_EMAIL / TEST_USER_PASSWORD and the Supabase settings from the root .env.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx

from evals.questions import QUESTIONS, Question

API = "http://127.0.0.1:8000/api"
WORKSPACE_NAME = "Eval"
ROOT = Path(__file__).resolve().parents[2]


def _env() -> dict[str, str]:
    env = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def _client() -> httpx.Client:
    env = _env()
    r = httpx.post(
        f"{env['SUPABASE__URL']}/auth/v1/token?grant_type=password",
        headers={"apikey": env["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]},
        json={"email": env["TEST_USER_EMAIL"], "password": env["TEST_USER_PASSWORD"]},
    )
    r.raise_for_status()
    return httpx.Client(base_url=API, headers={"Authorization": f"Bearer {r.json()['access_token']}"}, timeout=120)


def _workspace(c: httpx.Client, create: bool = False) -> str:
    for ws in c.get("/workspaces").json()["data"]:
        if ws["name"] == WORKSPACE_NAME:
            return ws["id"]
    if not create:
        sys.exit("No Eval workspace yet: run `setup` first.")
    return c.post("/workspaces", json={"name": WORKSPACE_NAME, "description": "Agent evaluation corpus"}).json()["data"]["id"]


def _set_settings(c: httpx.Client, ws: str, **changes: object) -> None:
    settings = c.get(f"/workspaces/{ws}").json()["data"]["settings"]
    for path, value in changes.items():
        node = settings
        *parents, last = path.split("__")
        for p in parents:
            node = node[p]
        node[last] = value
    c.patch(f"/workspaces/{ws}", json={"settings": settings}).raise_for_status()


# ---------------------------------------------------------------------------
# setup
# ---------------------------------------------------------------------------

def setup(corpus: Path, processing_model: str) -> None:
    from evals.corpus import build

    files = build(corpus)
    c = _client()
    ws = _workspace(c, create=True)
    # Organize every file (overview, category, tags, facts); no summaries, to save quota.
    _set_settings(
        c, ws,
        ingestion__summary_model_id=processing_model, ingestion__overview_model_id=processing_model,
        ingestion__generate_overview=True, ingestion__document__summary=False,
        ingestion__text__summary=False, ingestion__spreadsheet__summary=False,
    )
    folders: dict[str, str | None] = {"": None}
    for f in files:
        rel = f.relative_to(corpus)
        parent = ""
        for part in rel.parts[:-1]:
            key = f"{parent}/{part}" if parent else part
            if key not in folders:
                body = {"name": part, "parent_id": folders[parent]}
                r = c.post(f"/workspaces/{ws}/folders", json=body)
                if r.status_code == 409:  # exists from an earlier run
                    listing = c.get(f"/workspaces/{ws}/folders", params={"parent_id": folders[parent]} if folders[parent] else {}).json()
                    folders[key] = next(x["id"] for x in listing if x["name"] == part)
                else:
                    r.raise_for_status()
                    folders[key] = r.json()["data"]["id"]
            parent = key
        data = {"folder_id": folders[parent]} if folders[parent] else {}
        with f.open("rb") as fh:
            c.post(f"/workspaces/{ws}/files", files={"file": (f.name, fh)}, data=data).raise_for_status()
        print(f"uploaded {rel}")
    print("waiting for processing…")
    while True:
        active = c.get(f"/workspaces/{ws}/processing/jobs").json()["pagination"]["total"]
        if not active:
            break
        print(f"  {active} still processing")
        time.sleep(10)
    print(f"ready: workspace {ws}")


# ---------------------------------------------------------------------------
# ask
# ---------------------------------------------------------------------------

def _chat(c: httpx.Client, ws: str, question: str) -> dict:
    out = {"answer": "", "tools": [], "error": None, "usage": None}
    t0 = time.time()
    with c.stream("POST", f"/workspaces/{ws}/agent/chat", json={"message": question}, timeout=600) as r:
        event = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                d = json.loads(line[6:])
                if event == "text_delta":
                    out["answer"] += d["content"]
                elif event == "tool_call_start":
                    out["tools"].append({"name": d["name"], "args": d["arguments"]})
                elif event == "error":
                    out["error"] = d["message"]
                elif event == "done":
                    out["usage"] = d.get("usage")
    out["seconds"] = round(time.time() - t0, 1)
    return out


# Models write dates and numbers with typographic hyphens and spaces
# ("2026‑11‑20", "3 November"): compare on plain ASCII.
_PLAIN = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
                        "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2007": " "})


def _score(q: Question, res: dict) -> tuple[bool, list[str]]:
    if res["error"]:
        return False, [f"error: {res['error']}"]
    text = res["answer"].translate(_PLAIN)
    misses = [f"missing /{p}/" for p in q.expect if not re.search(p, text, re.I)]
    misses += [f"forbidden /{p}/" for p in q.forbid if re.search(p, text, re.I | re.M)]
    return not misses, misses


def ask(models: list[str], only: set[str] | None, out_path: Path | None, pause: float) -> None:
    c = _client()
    ws = _workspace(c)
    labels = {m["id"]: m["label"] for m in c.get("/ai-models").json()["data"]}
    results = []
    for model in models:
        _set_settings(c, ws, agent__model_id=model)
        label = labels.get(model, model)
        print(f"\n=== {label}")
        passed = 0
        totals = {"tool_calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}
        qs = [q for q in QUESTIONS if not only or q.id in only]
        for q in qs:
            res = _chat(c, ws, q.ask)
            ok, why = _score(q, res)
            passed += ok
            u = res["usage"] or {}
            for k in ("tool_calls", "input_tokens", "output_tokens"):
                totals[k] += u.get(k, 0)
            totals["seconds"] += res["seconds"]
            print(f"  {'✓' if ok else '✗'} {q.id:22} {u.get('tool_calls', 0):>2} tools "
                  f"{u.get('input_tokens', 0):>6} in {res['seconds']:>5}s"
                  + ("" if ok else f"   {'; '.join(why)[:110]}"), flush=True)
            results.append({"model": label, "question": q.id, "skill": q.skill, "ok": ok, "why": why, **res})
            time.sleep(pause)
        print(f"  → {passed}/{len(qs)} · {totals['tool_calls']} tool calls · "
              f"{totals['input_tokens']:,} in / {totals['output_tokens']:,} out tokens · {totals['seconds']:.0f}s")
    if out_path:
        out_path.write_text(json.dumps(results, indent=1))
        print(f"\nfull answers: {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--corpus", type=Path, required=True)
    s.add_argument("--processing-model", required=True)
    a = sub.add_parser("ask")
    a.add_argument("--model", action="append", required=True)
    a.add_argument("--only")
    a.add_argument("--out", type=Path)
    a.add_argument("--pause", type=float, default=0.0, help="seconds between questions (free-tier rate limits)")
    args = ap.parse_args()
    if args.cmd == "setup":
        setup(args.corpus, args.processing_model)
    else:
        ask(args.model, set(args.only.split(",")) if args.only else None, args.out, args.pause)


if __name__ == "__main__":
    main()
