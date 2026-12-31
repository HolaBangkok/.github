# Estándar Corporativo de Creación de Issues para Agentes y Equipos (`HolaBangkok`)

Todo Issue creado en cualquier repositorio de **HolaBangkok** —ya sea desde navegador, CLI (`gh`), API REST o MCP— debe incluir obligatoriamente los **7 campos de gobernanza de HB Engineering (Project #5)**.

## 1. Los 7 campos obligatorios

| Clave (`hb-meta`) | Campo en Project #5 | Valores permitidos / Formato |
| :--- | :--- | :--- |
| `priority` | **Priority** | `P0`, `P1`, `P2`, `P3` |
| `status` | **Status** | `Draft`, `Backlog`, `Todo`, `In progress`, `Blocked`, `Waiting Peter`, `In review`, `Done` |
| `executor` | **Executor** | `Peter`, `Nim`, `OpenCode`, `Gemini`, `Mini`, `Hermes`, `Pi / Qoder` |
| `llm` | **LLM** | `Humano (N/A)`, `Gemini`, `GPT / Codex`, `DeepSeek`, `Claude`, `Qwen / Local`, `Por asignar` |
| `start_date` | **Start date** | Fecha ISO `YYYY-MM-DD` |
| `target_date` | **Target date** | Fecha ISO `YYYY-MM-DD` (`>= start_date`) |
| `next_action` | **Next action** | Texto breve con el próximo paso concreto y verificable |

---

## 2. Regla obligatoria para Agentes CLI (`OpenCode`, `Hermes`, `Mini`, `Gemini`)

### Opción A — Usar el wrapper `hb-issue-create` (recomendada)

Instalación rápida en cualquier estación de trabajo:

```bash
gh api repos/HolaBangkok/.github/contents/scripts/hb-issue-create -H "Accept: application/vnd.github.raw" > /usr/local/bin/hb-issue-create
chmod 0755 /usr/local/bin/hb-issue-create
```

Ejemplo de creación validada:

```bash
hb-issue-create   --repo HolaBangkok/stress_test   --type Bug   --title "Bug P1: ejemplo de título claro"   --priority P1   --status Todo   --executor OpenCode   --llm "GPT / Codex"   --start 2026-12-31   --target 2027-01-07   --next-action "Reproducir fallo con fixture real y abrir PR con test anti-regresión"   --label disks   --body "## Síntomas
Detalle verificable..."
```

Si falta cualquier campo o un valor no coincide con el catálogo oficial, `hb-issue-create` aborta localmente con `exit 2` antes de crear el Issue.

### Opción B — Vía MCP (`issue_write`) o API REST

Cuando un agente cree un Issue directamente por MCP o API sin pasar por `hb-issue-create`, **debe incluir al comienzo del `body`** el bloque estructurado `<!-- hb-meta ... -->` y aplicar la etiqueta de prioridad (`P0..P3`):

```markdown
<!-- hb-meta
priority: P1
status: Todo
executor: Gemini
llm: Gemini
start_date: 2026-12-31
target_date: 2027-01-07
next_action: Validar PR en CI y fusionar en main
-->
```

---

## 3. Enforcement automático en GitHub Actions

Cada repositorio conectado ejecuta `.github/workflows/hb-issue-governance.yml` (que reutiliza `HolaBangkok/.github/.github/workflows/issue-governance.yml@main`) en los eventos `issues: [opened, edited, closed, reopened]`:

1. **Si falta alguno de los 7 campos o un valor es inválido**:
   - Aplica automáticamente la etiqueta roja `incomplete-metadata`.
   - Publica (o actualiza sin duplicar) un comentario indicando qué campos faltan y un bloque listo para pegar.
   - Si `HB_PROJECT_TOKEN` está configurado, pre-registra la tarjeta en `Draft` dentro de **Project #5** para que no quede invisible.
   - Termina el check en **FAIL (`exit 1`)**.
2. **Cuando los 7 campos son válidos**:
   - Quita `incomplete-metadata` (si estaba), sincroniza la etiqueta `P0..P3` y carga los **7 campos** en **Project #5**.
3. **Cuando el Issue se cierra (`closed`)**:
   - Mueve automáticamente la tarjeta a `Done` en **Project #5**.

---

## 4. Cómo activar el caller en cualquier repositorio nuevo de `HolaBangkok`

Crear `.github/workflows/hb-issue-governance.yml` con estas líneas:

```yaml
name: HB Issue Governance

on:
  issues:
    types: [opened, edited, closed, reopened]

permissions:
  issues: write
  contents: read

jobs:
  governance:
    uses: HolaBangkok/.github/.github/workflows/issue-governance.yml@main
    secrets: inherit
```

### Activación automática en 1 comando (`gh`)

Desde cualquier máquina autenticada con `gh` y scope `workflow`:

```bash
gh api repos/HolaBangkok/.github/contents/scripts/activate-workflows.sh -H "Accept: application/vnd.github.raw" | bash
```
