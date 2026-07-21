#!/usr/bin/env bash

set -euo pipefail

mode="seed"
dataset_version=""
confirm_cleanup=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --verify-only) mode="verify"; shift ;;
        --cleanup) mode="cleanup"; shift ;;
        --dataset-version) dataset_version="$2"; shift 2 ;;
        --confirm-cleanup) confirm_cleanup=true; shift ;;
        *) printf 'Unknown seed option: %s\n' "$1" >&2; exit 2 ;;
    esac
done

azd_get() {
    local value
    value=$(azd env get-value "$1" 2>/dev/null || true)
    [[ "$value" == "null" || "$value" == ERROR* ]] && value=""
    printf '%s' "$value"
}

registered=$(azd_get MIDMARKET_CARDS_REGISTERED)
if [[ "${registered,,}" != "true" ]]; then
    printf '%s\n' "Mid-market cards is not registered; seed stage skipped."
    exit 0
fi

environment="${MIDMARKET_CARDS_DATA_ENVIRONMENT:-$(azd_get MIDMARKET_CARDS_DATA_ENVIRONMENT)}"
[[ -z "$environment" ]] && environment="poc"
mongo_uri=$(azd_get AZURE_COSMOS_CONNECTION_STRING)
database_name=$(azd_get AZURE_COSMOS_DATABASE_NAME)
search_endpoint=$(azd_get MIDMARKET_CARDS_SEARCH_ENDPOINT)
openai_endpoint=$(azd_get AZURE_OPENAI_ENDPOINT)
embedding_deployment=$(azd_get MIDMARKET_CARDS_EMBEDDING_DEPLOYMENT)

for required_value in \
    "$environment" \
    "$mongo_uri" \
    "$database_name" \
    "$search_endpoint" \
    "$openai_endpoint" \
    "$embedding_deployment"; do
    if [[ -z "$required_value" ]]; then
        printf '%s\n' "Mid-market cards seed configuration is incomplete." >&2
        exit 1
    fi
done

python_command=(
    "${PYTHON:-python3}"
    -m apps.artagent.usecases.midmarket_credit_cards.backend.seed.cli
    --environment "$environment"
    --mongo-uri "$mongo_uri"
    --database-name "$database_name"
    --search-endpoint "$search_endpoint"
    --openai-endpoint "$openai_endpoint"
    --embedding-deployment "$embedding_deployment"
    --retry-attempts 6
    --retry-delay-seconds 5
)

case "$mode" in
    verify) python_command+=(--verify-only) ;;
    cleanup)
        if [[ -z "$dataset_version" ]]; then
            printf '%s\n' 'Cleanup requires --dataset-version.' >&2
            exit 2
        fi
        python_command+=(--cleanup --dataset-version "$dataset_version")
        [[ "$confirm_cleanup" == "true" ]] && python_command+=(--confirm-cleanup)
        ;;
esac

for attempt in 1 2 3; do
    if "${python_command[@]}"; then
        printf 'Mid-market cards %s stage completed.\n' "$mode"
        exit 0
    fi
    if [[ "$attempt" -lt 3 ]]; then
        printf 'Mid-market cards seed attempt %d of 3 failed; retrying.\n' "$attempt" >&2
        sleep "$((attempt * 10))"
    fi
done

printf '%s\n' "Mid-market cards seed stage failed after 3 attempts." >&2
exit 1