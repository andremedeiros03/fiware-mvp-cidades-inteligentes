#!/usr/bin/env bash
set +x
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
interactive=1
case "${1-}" in
    '') ;;
    --non-interactive) interactive=0; shift ;;
    -h|--help) printf 'Uso: %s [--non-interactive]\n' "$0"; exit 0 ;;
    *) fail "Opção desconhecida. Use --help." ;;
esac
[[ $# == 0 ]] || fail "Argumentos excedentes. Use --help."

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
project=$PWD
backend_vars=(KEYROCK_URL KEYROCK_REDIRECT_URI KEYROCK_CLIENT_ID KEYROCK_CLIENT_SECRET
    LLM_PROVIDER GEMINI_API_KEY GEMINI_MODEL GROQ_API_KEY GROQ_MODEL NST_NETWORK ORION_URL CRATE_URL)
trim() {
    local text=$1
    text=${text#"${text%%[![:space:]]*}"}
    printf '%s' "${text%"${text##*[![:space:]]}"}"
}
if [[ -f .env.backend ]]; then
    number=0
    while IFS= read -r line || [[ -n $line ]]; do
        number=$((number + 1))
        line=$(trim "$line")
        [[ -z $line || $line == \#* ]] && continue
        key=$(trim "${line%%=*}")
        [[ $line == *=* && " ${backend_vars[*]} " == *" $key "* && $key =~ ^[A-Z_]+$ ]] ||
            fail "Entrada inválida em .env.backend na linha $number."
        value=$(trim "${line#*=}")
        case $value in
            \"*\") value=${value:1:-1} ;;
            \'*\') value=${value:1:-1} ;;
        esac
        if [[ -z ${!key:-} && -n $value ]]; then export "$key=$value"; fi
    done < .env.backend
    unset line value
fi
export NST_NETWORK="${NST_NETWORK:-piloto-v1}" LLM_PROVIDER="${LLM_PROVIDER:-gemini}"
case $LLM_PROVIDER in
    gemini) provider_key=GEMINI_API_KEY ;;
    groq) provider_key=GROQ_API_KEY ;;
    *) fail "LLM_PROVIDER deve ser gemini ou groq." ;;
esac
case $NST_NETWORK in
    piloto-v1) inventory=geodata/output ;;
    zona-sul-v1) inventory=geodata/output/zona-sul-v1; [[ -r $inventory/boundaries.geojson ]] || fail "Extraia os limites da Zona Sul." ;;
    *) fail "NST_NETWORK deve ser piloto-v1 ou zona-sul-v1." ;;
esac
[[ -r $inventory/natal.graphml && -r $inventory/road_segments.json ]] || fail "Extraia o inventário em $inventory."
case ${KEYROCK_URL:-http://localhost:3005} in
    http://localhost:3005|http://127.0.0.1:3005) ;;
    *) fail "KEYROCK_URL deve apontar para o Keyrock local." ;;
esac
[[ ${KEYROCK_REDIRECT_URI:-http://localhost:8000/auth/callback} == http://localhost:8000/auth/callback ]] ||
    fail "Callback Keyrock inválido."

python="$project/.venv-sprint1/bin/python"
if [[ ! -x $python ]]; then python=$(command -v python3.13) || fail "Instale Python 3.13 e crie o ambiente virtual."; fi
for tool in docker curl ss node npm; do
    command -v "$tool" >/dev/null || fail "Executável ausente: $tool."
done
docker info --format '{{.ServerVersion}}' >/dev/null 2>&1 || fail "Docker indisponível para este usuário."
for url in "${KEYROCK_URL:-http://localhost:3005}/auth/login" "${ORION_URL:-http://localhost:1026}/version" "${CRATE_URL:-http://localhost:4200}/"; do
    curl --fail --silent --max-time 5 --output /dev/null "$url" ||
        fail "Um serviço obrigatório está indisponível: confira Keyrock, Orion-LD e CrateDB."
done
for port in 8000 5173; do
    listeners=$(ss -H -ltn "sport = :$port")
    [[ -z $listeners ]] || fail "Porta $port ocupada. Encerre o processo no terminal de origem antes de iniciar."
done
for key in KEYROCK_CLIENT_ID KEYROCK_CLIENT_SECRET "$provider_key"; do
    [[ -n ${!key:-} ]] && continue
    [[ $interactive == 1 && -t 0 ]] || fail "Configuração ausente ($key). Preencha .env.backend."
    IFS= read -rs -p "Informe $key para esta execução: " value
    printf '\n' >&2
    [[ -n $value ]] || fail "Configuração ausente ($key)."
    export "$key=$value"
    unset value
done

# O frontend e o npm não precisam das variáveis do backend.
frontend() (
    unset "${backend_vars[@]}"
    exec "$@"
)
vite="$project/frontend/node_modules/vite/bin/vite.js"
[[ -f $vite ]] || frontend npm --prefix "$project/frontend" ci
pids=()
# ShellCheck 0.9 não reconhece a chamada indireta pelo trap EXIT.
# shellcheck disable=SC2317
cleanup() {
    if (( ${#pids[@]} )); then
        kill -TERM "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

"$python" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log &
pids+=("$!")
# exec preserva o PID monitorado pelo shell.
(
    unset "${backend_vars[@]}"
    cd -- "$project/frontend"
    exec node "$vite"
) &
pids+=("$!")
for url in http://127.0.0.1:8000/health http://localhost:5173/api/health; do
    ready=0
    for ((attempt=0; attempt<30; attempt++)); do
        kill -0 "${pids[@]}" 2>/dev/null || fail "Backend ou frontend encerrou durante a inicialização."
        if curl --fail --silent --max-time 2 "$url" |
            "$python" -c 'import json, sys
try:
    body = json.load(sys.stdin)
    ok = body.get("version") == "0.4.0" and body.get("inventory_version") == sys.argv[1]
except (ValueError, AttributeError):
    ok = False
sys.exit(not ok)' "$NST_NETWORK"; then
            ready=1
            break
        fi
        sleep 1
    done
    [[ $ready == 1 ]] || fail "A revisão e o inventário esperados não responderam em $url."
done
printf 'Natal Smart Traffic disponível em http://localhost:5173. Use Ctrl+C para encerrar.\n'
if wait -n "${pids[@]}"; then
    fail "Backend ou frontend encerrou. Os demais processos desta execução serão encerrados."
else
    status=$?
    printf 'Um serviço encerrou com status %s.\n' "$status" >&2
    exit "$status"
fi
