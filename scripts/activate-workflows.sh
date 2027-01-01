#!/usr/bin/env bash
# activate-workflows.sh — Instala hb-issue-create localmente y publica los workflows
# en .github/workflows/ usando las credenciales locales de `gh` (con scope `workflow`).
set -Eeuo pipefail

ORG="HolaBangkok"
REPOS=(
	"HB-Operating-Model"
	"stress_test"
	"sec-lab"
	"agent-lab"
	"software-atlas"
	"hb-clientes-b2b"
	"HB-HW-Inventario"
	"hb-systems"
)
if [ "$#" -gt 0 ]; then
	REPOS=("$@")
fi

echo "==> 1/3 Instalando /usr/local/bin/hb-issue-create ..."
gh api "repos/${ORG}/.github/contents/scripts/hb-issue-create" \
	-H "Accept: application/vnd.github.raw" > /usr/local/bin/hb-issue-create
chmod 0755 /usr/local/bin/hb-issue-create
echo "    OK: $(command -v hb-issue-create)"

put_workflow_file() {
	local repo="$1"
	local dst_path="$2"
	local content_b64="$3"
	local msg="$4"
	local existing_sha=""
	existing_sha="$(gh api "repos/${ORG}/${repo}/contents/${dst_path}" --jq '.sha' 2>/dev/null || true)"
	if [ -n "$existing_sha" ]; then
		gh api -X PUT "repos/${ORG}/${repo}/contents/${dst_path}" \
			-f message="$msg" \
			-f content="$content_b64" \
			-f sha="$existing_sha" >/dev/null
	else
		gh api -X PUT "repos/${ORG}/${repo}/contents/${dst_path}" \
			-f message="$msg" \
			-f content="$content_b64" >/dev/null
	fi
	echo "    OK: ${ORG}/${repo} -> ${dst_path}"
}

echo "==> 2/3 Activando workflow central reusable en ${ORG}/.github ..."
REUSABLE_B64="$(gh api "repos/${ORG}/.github/contents/workflow-templates/issue-governance.yml" --jq '.content' | tr -d '\n')"
put_workflow_file ".github" ".github/workflows/issue-governance.yml" "$REUSABLE_B64" \
	"ci(governance): activar workflow reusable issue-governance.yml"

echo "==> 3/3 Conectando caller workflow en repositorios: ${REPOS[*]} ..."
CALLER_B64="$(gh api "repos/${ORG}/.github/contents/workflow-templates/hb-issue-governance-caller.yml" --jq '.content' | tr -d '\n')"
for r in "${REPOS[@]}"; do
	put_workflow_file "$r" ".github/workflows/hb-issue-governance.yml" "$CALLER_B64" \
		"ci(governance): activar enforcement corporativo de campos de Issues (Project #5)"
done

echo "Listo: workflows activos en los 8 repositorios activos y hb-issue-create instalado."
