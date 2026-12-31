#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import hb_issue_governance as gov  # noqa: E402


def test_parse_hb_meta_valid():
    body = """<!-- hb-meta
priority: P0
status: In progress
executor: OpenCode
llm: GPT / Codex
start_date: 2026-12-31
target_date: 2027-01-02
next_action: Implementar guarda ZFS y correr Bats
-->

## Contexto
Detalle del bug.
"""
    meta = gov.extract_issue_metadata(body)
    assert gov.validate_metadata(meta) == []
    assert meta["priority"] == "P0"
    assert meta["llm"] == "GPT / Codex"


def test_parse_issue_form_headings_valid():
    body = """### Priority

P1

### Status

Todo

### Executor

Nim

### LLM

Humano (N/A)

### Start date

2026-12-31

### Target date

2027-01-10

### Next action

Coordinar revisión mensual

### Objetivo y criterio de cierre

Cerrar conciliación.
"""
    meta = gov.extract_issue_metadata(body)
    assert gov.validate_metadata(meta) == []
    assert meta["executor"] == "Nim"
    assert meta["llm"] == "Humano (N/A)"


def test_missing_and_invalid_fields_detected():
    body = """### Priority

URGENTE

### Start date

2027-01-10

### Target date

2027-01-02

### Next action

_No response_
"""
    meta = gov.extract_issue_metadata(body)
    errs = gov.validate_metadata(meta)
    joined = "\n".join(errs)
    assert "Valor inválido en **`priority`**" in joined
    assert "Falta **`status`**" in joined
    assert "Falta **`executor`**" in joined
    assert "Falta **`llm`**" in joined
    assert "no puede ser anterior" in joined
    assert "Falta **`next_action`**" in joined


def test_cli_wrapper_rejects_missing_and_accepts_dry_run():
    cli = os.path.join(os.path.dirname(__file__), "..", "scripts", "hb-issue-create")
    # Missing required flags -> exit 2
    bad = subprocess.run(["bash", cli, "--repo", "HolaBangkok/stress_test", "--title", "Test"], capture_output=True, text=True)
    assert bad.returncode == 2
    assert "faltan campos obligatorios" in bad.stderr

    # Complete flags with --dry-run -> exit 0 and emits hb-meta block
    ok = subprocess.run(
        [
            "bash", cli,
            "--repo", "HolaBangkok/stress_test",
            "--type", "Bug",
            "--title", "Bug P1: prueba dry-run",
            "--priority", "P1",
            "--status", "Todo",
            "--executor", "OpenCode",
            "--llm", "GPT / Codex",
            "--start", "2026-12-31",
            "--target", "2027-01-05",
            "--next-action", "Agregar fixture real y test Bats",
            "--body", "Contenido de prueba",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, ok.stderr
    assert "<!-- hb-meta" in ok.stdout
    assert "priority: P1" in ok.stdout
    assert "executor: OpenCode" in ok.stdout
