#!/usr/bin/env python3
"""HolaBangkok Corporate Issue Governance & Project #5 Auto-Sync Engine.

Validates that every newly opened/edited Issue across HolaBangkok repositories
contains all 7 required HB Engineering fields (via `<!-- hb-meta ... -->` block
or GitHub Issue Forms headings), manages priority & `incomplete-metadata` labels,
posts/updates an idempotent audit comment when metadata is missing, and syncs
items + fields to GitHub Project #5 (`HB Engineering`) when `HB_PROJECT_TOKEN`
is available.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

ORG_LOGIN = "HolaBangkok"
PROJECT_NUMBER = 5

ALLOWED_PRIORITIES = ("P0", "P1", "P2", "P3")
ALLOWED_STATUSES = (
    "Draft",
    "Backlog",
    "Todo",
    "In progress",
    "Blocked",
    "Waiting Peter",
    "In review",
    "Done",
)
ALLOWED_EXECUTORS = (
    "Peter",
    "Nim",
    "OpenCode",
    "Gemini",
    "Mini",
    "Hermes",
    "Pi / Qoder",
)
ALLOWED_LLMS = (
    "Humano (N/A)",
    "Gemini",
    "GPT / Codex",
    "DeepSeek",
    "Claude",
    "Qwen / Local",
    "Por asignar",
)

REQUIRED_KEYS = (
    "priority",
    "status",
    "executor",
    "llm",
    "start_date",
    "target_date",
    "next_action",
)

PROJECT_FIELD_MAP = {
    "priority": "Priority",
    "status": "Status",
    "executor": "Executor",
    "llm": "LLM",
    "start_date": "Start date",
    "target_date": "Target date",
    "next_action": "Next action",
}

FORM_HEADING_MAP = {
    "priority": "priority",
    "prioridad": "priority",
    "status": "status",
    "status inicial": "status",
    "estado": "status",
    "executor": "executor",
    "ejecutor": "executor",
    "llm": "llm",
    "start date": "start_date",
    "fecha de inicio": "start_date",
    "target date": "target_date",
    "fecha objetivo": "target_date",
    "next action": "next_action",
    "próxima acción": "next_action",
    "proxima accion": "next_action",
}

STANDARD_LABELS = {
    "P0": ("D93F0B", "Emergencia / bloqueante inmediato"),
    "P1": ("E99695", "Prioridad alta / foco inmediato"),
    "P2": ("1D76DB", "Prioridad media / próximas olas"),
    "P3": ("0E8A16", "Prioridad baja / sin urgencia"),
    "incomplete-metadata": (
        "B60205",
        "Faltan campos obligatorios de gobernanza HB Engineering",
    ),
}

BOT_MARKER = "<!-- hb-governance-audit -->"
HB_META_RE = re.compile(r"<!--\s*hb-meta\b(.*?)-->", re.DOTALL | re.IGNORECASE)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_hb_meta_block(body: str) -> Dict[str, str]:
    """Extract key: value lines from an `<!-- hb-meta ... -->` HTML comment."""
    result: Dict[str, str] = {}
    if not body:
        return result
    match = HB_META_RE.search(body)
    if not match:
        return result
    for raw_line in match.group(1).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        norm_key = key.strip().lower().replace("-", "_").replace(" ", "_")
        if norm_key == "start":
            norm_key = "start_date"
        elif norm_key == "target":
            norm_key = "target_date"
        clean_val = val.strip()
        if clean_val:
            result[norm_key] = clean_val
    return result


def parse_issue_form_headings(body: str) -> Dict[str, str]:
    """Extract values rendered by GitHub YAML Issue Forms (`### Label\\n\\nValue`)."""
    result: Dict[str, str] = {}
    if not body:
        return result
    # Remove HTML comments first so comments don't pollute form sections
    cleaned = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    sections = re.split(r"^###\s+(.+?)\s*$", cleaned, flags=re.MULTILINE)
    # sections = [preamble, heading1, content1, heading2, content2, ...]
    for idx in range(1, len(sections) - 1, 2):
        heading = sections[idx].strip().lower()
        content = sections[idx + 1].strip()
        mapped = FORM_HEADING_MAP.get(heading)
        if not mapped:
            continue
        first_non_empty = ""
        for line in content.splitlines():
            s = line.strip()
            if s:
                first_non_empty = s
                break
        if first_non_empty and first_non_empty.lower() not in (
            "_no response_",
            "no response",
            "none",
            "n/a",
        ):
            result[mapped] = first_non_empty
    return result


def extract_issue_metadata(body: str, labels: Optional[List[str]] = None) -> Dict[str, str]:
    """Merge Issue Form fields and `<!-- hb-meta -->` (explicit hb-meta overrides)."""
    meta = parse_issue_form_headings(body or "")
    meta.update(parse_hb_meta_block(body or ""))
    # Fallback for priority ONLY if not in body? No — we require explicit body metadata
    # so all 7 fields are auditable, though we record label presence separately.
    return meta


def _parse_iso_date(val: str) -> Optional[dt.date]:
    if not ISO_DATE_RE.match(val):
        return None
    try:
        return dt.date.fromisoformat(val)
    except ValueError:
        return None


def validate_metadata(meta: Dict[str, str]) -> List[str]:
    """Validate all 7 required fields against HB Engineering schema. Returns errors in Spanish."""
    errors: List[str] = []

    p = meta.get("priority", "")
    if not p:
        errors.append("Falta **`priority`** (`P0`, `P1`, `P2` o `P3`).")
    elif p not in ALLOWED_PRIORITIES:
        errors.append(
            f"Valor inválido en **`priority`**: `{p}` (permitidos: {', '.join(f'`{x}`' for x in ALLOWED_PRIORITIES)})."
        )

    s = meta.get("status", "")
    if not s:
        errors.append(
            "Falta **`status`** (" + ", ".join(f"`{x}`" for x in ALLOWED_STATUSES) + ")."
        )
    elif s not in ALLOWED_STATUSES:
        errors.append(
            f"Valor inválido en **`status`**: `{s}` (permitidos: {', '.join(f'`{x}`' for x in ALLOWED_STATUSES)})."
        )

    ex = meta.get("executor", "")
    if not ex:
        errors.append(
            "Falta **`executor`** (" + ", ".join(f"`{x}`" for x in ALLOWED_EXECUTORS) + ")."
        )
    elif ex not in ALLOWED_EXECUTORS:
        errors.append(
            f"Valor inválido en **`executor`**: `{ex}` (permitidos: {', '.join(f'`{x}`' for x in ALLOWED_EXECUTORS)})."
        )

    llm = meta.get("llm", "")
    if not llm:
        errors.append(
            "Falta **`llm`** (" + ", ".join(f"`{x}`" for x in ALLOWED_LLMS) + ")."
        )
    elif llm not in ALLOWED_LLMS:
        errors.append(
            f"Valor inválido en **`llm`**: `{llm}` (permitidos: {', '.join(f'`{x}`' for x in ALLOWED_LLMS)})."
        )

    sd_raw = meta.get("start_date", "")
    sd_obj: Optional[dt.date] = None
    if not sd_raw:
        errors.append("Falta **`start_date`** en formato `YYYY-MM-DD`.")
    else:
        sd_obj = _parse_iso_date(sd_raw)
        if sd_obj is None:
            errors.append(f"Formato inválido en **`start_date`**: `{sd_raw}` (debe ser fecha válida `YYYY-MM-DD`).")

    td_raw = meta.get("target_date", "")
    td_obj: Optional[dt.date] = None
    if not td_raw:
        errors.append("Falta **`target_date`** en formato `YYYY-MM-DD`.")
    else:
        td_obj = _parse_iso_date(td_raw)
        if td_obj is None:
            errors.append(f"Formato inválido en **`target_date`**: `{td_raw}` (debe ser fecha válida `YYYY-MM-DD`).")

    if sd_obj and td_obj and td_obj < sd_obj:
        errors.append(
            f"**`target_date`** (`{td_raw}`) no puede ser anterior a **`start_date`** (`{sd_raw}`)."
        )

    na = meta.get("next_action", "").strip()
    if not na or na.lower() in ("_no response_", "tbd", "pendiente", "-", "n/a"):
        errors.append(
            "Falta **`next_action`** concreto (escribe el próximo paso accionable y verificable)."
        )

    return errors


def build_failure_comment(author: str, errors: List[str], current_meta: Dict[str, str]) -> str:
    today = dt.date.today().isoformat()
    target = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    err_lines = "\n".join(f"- {e}" for e in errors)
    mention = f"@{author}" if author else "equipo"
    sample_block = (
        "<!-- hb-meta\n"
        f"priority: {current_meta.get('priority') or 'P2'}\n"
        f"status: {current_meta.get('status') or 'Todo'}\n"
        f"executor: {current_meta.get('executor') or 'OpenCode'}\n"
        f"llm: {current_meta.get('llm') or 'GPT / Codex'}\n"
        f"start_date: {current_meta.get('start_date') or today}\n"
        f"target_date: {current_meta.get('target_date') or target}\n"
        f"next_action: {current_meta.get('next_action') or 'Definir próximo paso concreto y verificable'}\n"
        "-->"
    )
    return (
        f"{BOT_MARKER}\n"
        f"### ⚠️ Gobernanza HB Engineering — Faltan campos obligatorios\n\n"
        f"Hola {mention}: todo Issue creado por un agente o usuario en **{ORG_LOGIN}** debe declarar "
        f"los **7 campos obligatorios** de **HB Engineering**.\n\n"
        f"**Problemas detectados:**\n{err_lines}\n\n"
        f"**Cómo corregirlo ahora mismo:** edita el cuerpo de este Issue y pega al inicio el siguiente bloque "
        f"con los valores reales (o usa `hb-issue-create` al crear futuros issues):\n\n"
        f"```markdown\n{sample_block}\n```\n"
    )


def build_resolved_comment(synced_project: bool) -> str:
    sync_note = (
        "y sincronizados automáticamente con **HB Engineering (Project #5)**."
        if synced_project
        else "(pendiente configurar `HB_PROJECT_TOKEN` para sincronización automática con **Project #5**)."
    )
    return (
        f"{BOT_MARKER}\n"
        f"✅ **Metadatos HB Engineering completos y validados** {sync_note}\n"
    )


class GitHubClient:
    def __init__(self, token: str, api_url: str = "https://api.github.com") -> None:
        self.token = token
        self.api_url = api_url.rstrip("/")

    def rest(
        self,
        method: str,
        path: str,
        payload: Optional[Any] = None,
        allow_404: bool = False,
    ) -> Any:
        url = f"{self.api_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
                "User-Agent": "HolaBangkok-Issue-Governance/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            if allow_404 and exc.code == 404:
                return None
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GitHub REST {method} {path} -> HTTP {exc.code}: {detail}") from exc

    def graphql(self, query: str, variables: Dict[str, Any]) -> Dict[str, Any]:
        gql_url = (
            "https://api.github.com/graphql"
            if self.api_url == "https://api.github.com"
            else f"{self.api_url}/graphql"
        )
        req = urllib.request.Request(
            gql_url,
            data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "HolaBangkok-Issue-Governance/1.0",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        if out.get("errors"):
            raise RuntimeError(f"GraphQL error: {json.dumps(out['errors'])}")
        return out["data"]


def ensure_repo_label(gh: GitHubClient, owner: str, repo: str, name: str) -> None:
    encoded = urllib.parse.quote(name, safe="")
    existing = gh.rest("GET", f"/repos/{owner}/{repo}/labels/{encoded}", allow_404=True)
    if existing is not None:
        return
    color, desc = STANDARD_LABELS[name]
    gh.rest(
        "POST",
        f"/repos/{owner}/{repo}/labels",
        {"name": name, "color": color, "description": desc},
    )


def upsert_audit_comment(
    gh: GitHubClient,
    owner: str,
    repo: str,
    issue_number: int,
    new_body: str,
    only_if_existing: bool = False,
) -> None:
    comments = gh.rest(
        "GET", f"/repos/{owner}/{repo}/issues/{issue_number}/comments?per_page=100"
    ) or []
    existing_id: Optional[int] = None
    for c in comments:
        if BOT_MARKER in (c.get("body") or ""):
            existing_id = c["id"]
            break
    if existing_id is not None:
        gh.rest(
            "PATCH",
            f"/repos/{owner}/{repo}/issues/comments/{existing_id}",
            {"body": new_body},
        )
    elif not only_if_existing:
        gh.rest(
            "POST",
            f"/repos/{owner}/{repo}/issues/{issue_number}/comments",
            {"body": new_body},
        )


def sync_to_project_v2(
    proj_gh: GitHubClient,
    issue_node_id: str,
    meta: Dict[str, str],
    event_action: str,
    is_closed: bool,
    fallback_draft: bool = False,
) -> None:
    """Add issue to HolaBangkok Project #5 and set fields via GraphQL."""
    q_proj = """
    query($org: String!, $num: Int!) {
      organization(login: $org) {
        projectV2(number: $num) {
          id
          fields(first: 40) {
            nodes {
              ... on ProjectV2Field {
                id
                name
                dataType
              }
              ... on ProjectV2SingleSelectField {
                id
                name
                options { id name }
              }
            }
          }
        }
      }
    }
    """
    pdata = proj_gh.graphql(q_proj, {"org": ORG_LOGIN, "num": PROJECT_NUMBER})
    proj = pdata["organization"]["projectV2"]
    project_id = proj["id"]
    fields_by_name: Dict[str, Dict[str, Any]] = {}
    for node in proj["fields"]["nodes"]:
        if node and "name" in node:
            fields_by_name[node["name"]] = node

    # Add item to project (idempotent in GraphQL — returns existing item ID if already added!)
    m_add = """
    mutation($projectId: ID!, $contentId: ID!) {
      addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) {
        item {
          id
          fieldValueByName(name: "Status") {
            ... on ProjectV2ItemFieldSingleSelectValue {
              name
            }
          }
        }
      }
    }
    """
    added = proj_gh.graphql(m_add, {"projectId": project_id, "contentId": issue_node_id})
    item = added["addProjectV2ItemById"]["item"]
    item_id = item["id"]
    current_status = (item.get("fieldValueByName") or {}).get("name")

    m_upd = """
    mutation($projectId: ID!, $itemId: ID!, $fieldId: ID!, $value: ProjectV2FieldValue!) {
      updateProjectV2ItemFieldValue(
        input: {projectId: $projectId, itemId: $itemId, fieldId: $fieldId, value: $value}
      ) {
        projectV2Item { id }
      }
    }
    """

    def set_single_select(field_name: str, option_name: str) -> None:
        fnode = fields_by_name.get(field_name)
        if not fnode:
            return
        opt_id = next(
            (o["id"] for o in fnode.get("options", []) if o["name"] == option_name),
            None,
        )
        if not opt_id:
            return
        proj_gh.graphql(
            m_upd,
            {
                "projectId": project_id,
                "itemId": item_id,
                "fieldId": fnode["id"],
                "value": {"singleSelectOptionId": opt_id},
            },
        )

    def set_date(field_name: str, iso_date: str) -> None:
        fnode = fields_by_name.get(field_name)
        if not fnode or not _parse_iso_date(iso_date):
            return
        proj_gh.graphql(
            m_upd,
            {
                "projectId": project_id,
                "itemId": item_id,
                "fieldId": fnode["id"],
                "value": {"date": iso_date},
            },
        )

    def set_text(field_name: str, text_val: str) -> None:
        fnode = fields_by_name.get(field_name)
        if not fnode or not text_val:
            return
        proj_gh.graphql(
            m_upd,
            {
                "projectId": project_id,
                "itemId": item_id,
                "fieldId": fnode["id"],
                "value": {"text": text_val},
            },
        )

    if is_closed:
        set_single_select("Status", "Done")
        return

    if fallback_draft:
        if not current_status:
            set_single_select("Status", "Draft")
        if meta.get("priority") in ALLOWED_PRIORITIES:
            set_single_select("Priority", meta["priority"])
        if meta.get("executor") in ALLOWED_EXECUTORS:
            set_single_select("Executor", meta["executor"])
        if meta.get("llm") in ALLOWED_LLMS:
            set_single_select("LLM", meta["llm"])
        if meta.get("start_date"):
            set_date("Start date", meta["start_date"])
        if meta.get("target_date"):
            set_date("Target date", meta["target_date"])
        if meta.get("next_action"):
            set_text("Next action", meta["next_action"])
        return

    # Valid open issue: preserve existing Kanban column on body edits unless item had no Status yet or just opened
    if event_action in ("opened", "reopened") or not current_status:
        target_status = meta["status"]
        if event_action == "reopened" and target_status == "Done":
            target_status = "Todo"
        set_single_select("Status", target_status)

    set_single_select("Priority", meta["priority"])
    set_single_select("Executor", meta["executor"])
    set_single_select("LLM", meta["llm"])
    set_date("Start date", meta["start_date"])
    set_date("Target date", meta["target_date"])
    set_text("Next action", meta["next_action"])


def process_issue_event(event_path: str) -> int:
    with open(event_path, "r", encoding="utf-8") as rf:
        event = json.load(rf)

    issue = event.get("issue")
    if not issue or "pull_request" in issue:
        print("Evento no corresponde a un Issue estándar; omitiendo.")
        return 0

    action = event.get("action", "opened")
    repo_info = event.get("repository", {})
    owner = (repo_info.get("owner") or {}).get("login") or ORG_LOGIN
    repo = repo_info.get("name", "")
    issue_number = int(issue["number"])
    issue_node_id = issue["node_id"]
    is_closed = issue.get("state") == "closed" or action == "closed"
    author = (issue.get("user") or {}).get("login", "")
    body = issue.get("body") or ""
    current_labels = [lbl["name"] for lbl in (issue.get("labels") or []) if "name" in lbl]

    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    proj_token = os.environ.get("HB_PROJECT_TOKEN", "").strip()
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")

    if not gh_token:
        print("ERROR: GITHUB_TOKEN no disponible.", file=sys.stderr)
        return 1

    gh = GitHubClient(gh_token, api_url=api_url)
    proj_gh = GitHubClient(proj_token, api_url=api_url) if proj_token else None

    # Closed issue path: remove incomplete-metadata if present and auto-sync Status -> Done
    if is_closed:
        if "incomplete-metadata" in current_labels:
            gh.rest(
                "DELETE",
                f"/repos/{owner}/{repo}/issues/{issue_number}/labels/incomplete-metadata",
                allow_404=True,
            )
        if proj_gh:
            sync_to_project_v2(
                proj_gh,
                issue_node_id=issue_node_id,
                meta={},
                event_action=action,
                is_closed=True,
            )
            print(f"Issue #{issue_number} cerrado -> sincronizado a Done en Project #{PROJECT_NUMBER}.")
        else:
            print(f"Issue #{issue_number} cerrado (HB_PROJECT_TOKEN no configurado; omitiendo GraphQL).")
        return 0

    meta = extract_issue_metadata(body, current_labels)
    errors = validate_metadata(meta)

    if errors:
        ensure_repo_label(gh, owner, repo, "incomplete-metadata")
        if "incomplete-metadata" not in current_labels:
            gh.rest(
                "POST",
                f"/repos/{owner}/{repo}/issues/{issue_number}/labels",
                {"labels": ["incomplete-metadata"]},
            )
        comment_md = build_failure_comment(author, errors, meta)
        upsert_audit_comment(gh, owner, repo, issue_number, comment_md, only_if_existing=False)
        if proj_gh:
            try:
                sync_to_project_v2(
                    proj_gh,
                    issue_node_id=issue_node_id,
                    meta=meta,
                    event_action=action,
                    is_closed=False,
                    fallback_draft=True,
                )
            except Exception as exc:  # noqa: BLE001
                print(f"WARN: no se pudo pre-registrar en Project #{PROJECT_NUMBER}: {exc}", file=sys.stderr)
        print(f"FAIL: Issue #{issue_number} incumple campos obligatorios ({len(errors)} errores).", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    # All 7 fields valid!
    prio = meta["priority"]
    ensure_repo_label(gh, owner, repo, prio)
    stale_prios = [p for p in ALLOWED_PRIORITIES if p != prio and p in current_labels]
    for sp in stale_prios:
        gh.rest(
            "DELETE",
            f"/repos/{owner}/{repo}/issues/{issue_number}/labels/{sp}",
            allow_404=True,
        )
    if prio not in current_labels:
        gh.rest(
            "POST",
            f"/repos/{owner}/{repo}/issues/{issue_number}/labels",
            {"labels": [prio]},
        )
    if "incomplete-metadata" in current_labels:
        gh.rest(
            "DELETE",
            f"/repos/{owner}/{repo}/issues/{issue_number}/labels/incomplete-metadata",
            allow_404=True,
        )

    synced = False
    if proj_gh:
        sync_to_project_v2(
            proj_gh,
            issue_node_id=issue_node_id,
            meta=meta,
            event_action=action,
            is_closed=False,
        )
        synced = True

    upsert_audit_comment(
        gh,
        owner,
        repo,
        issue_number,
        build_resolved_comment(synced_project=synced),
        only_if_existing=True,
    )
    print(
        f"OK: Issue #{issue_number} validado ({prio} | {meta['status']} | {meta['executor']} | {meta['llm']})"
        + (f" y sincronizado en Project #{PROJECT_NUMBER}." if synced else ".")
    )
    return 0


def main() -> int:
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    if not event_path or not os.path.isfile(event_path):
        print("ERROR: GITHUB_EVENT_PATH no encontrado.", file=sys.stderr)
        return 2
    return process_issue_event(event_path)


if __name__ == "__main__":
    sys.exit(main())
