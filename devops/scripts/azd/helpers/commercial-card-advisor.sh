#!/usr/bin/env bash

set -euo pipefail

readonly SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly REPOSITORY_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
readonly PROJECT_ROOT="$REPOSITORY_ROOT"
readonly SEED_HELPER="${COMMERCIAL_CARD_ADVISOR_SEED_HELPER:-$SCRIPT_DIR/seed-midmarket-cards.sh}"
readonly CURL_COMMAND="${CURL:-curl}"
readonly EVENT_SUBSCRIPTION_NAME="backend-incoming-call-handler"

azd_get() {
    local value
    if ! value=$(azd env get-value "$1" --cwd "$PROJECT_ROOT" 2>/dev/null); then
        value=""
    fi
    [[ "$value" == "null" ]] && value=""
    printf '%s' "$value"
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || {
        printf 'Required command is unavailable: %s\n' "$1" >&2
        exit 1
    }
}

require_value() {
    local name="$1" value="$2"
    if [[ -z "$value" ]]; then
        printf 'Required deployment value is unavailable: %s\n' "$name" >&2
        exit 1
    fi
}

wait_for_health() {
    local backend_url="$1" attempt status
    for attempt in $(seq 1 24); do
        status=$("$CURL_COMMAND" \
            --silent \
            --show-error \
            --output /dev/null \
            --connect-timeout 10 \
            --max-time 20 \
            --write-out '%{http_code}' \
            "${backend_url%/}/api/v1/health" || true)
        if [[ "$status" == "200" ]]; then
            return 0
        fi
        sleep 5
    done

    printf 'Backend health check did not become ready at %s.\n' "$backend_url" >&2
    return 1
}

stage_preprovision() {
    require_command azd

    local environment location acs_data_location phone
    environment=$(azd_get AZURE_ENV_NAME)
    location=$(azd_get AZURE_LOCATION)
    acs_data_location=$(azd_get ACS_DATA_LOCATION)
    phone=$(azd_get ACS_SOURCE_PHONE_NUMBER)
    acs_data_location="${acs_data_location:-United States}"

    require_value AZURE_ENV_NAME "$environment"
    require_value AZURE_LOCATION "$location"

    azd env set TF_VAR_environment_name "$environment" --cwd "$PROJECT_ROOT" >/dev/null
    azd env set TF_VAR_location "$location" --cwd "$PROJECT_ROOT" >/dev/null
    azd env set TF_VAR_acs_data_location "$acs_data_location" --cwd "$PROJECT_ROOT" >/dev/null
    azd env set TF_VAR_acs_source_phone_number "$phone" --cwd "$PROJECT_ROOT" >/dev/null
    azd env set MIDMARKET_CARDS_DATA_ENVIRONMENT poc --cwd "$PROJECT_ROOT" >/dev/null

    printf 'Commercial Card Advisor Terraform inputs configured for %s in %s.\n' "$environment" "$location"
}

stage_postdeploy() {
    require_command az
    require_command azd
    require_command "$CURL_COMMAND"

    local resource_group backend_app backend_url acs_resource_id event_topic phone
    resource_group=$(azd_get AZURE_RESOURCE_GROUP)
    backend_app=$(azd_get BACKEND_CONTAINER_APP_NAME)
    backend_url=$(azd_get BACKEND_CONTAINER_APP_URL)
    acs_resource_id=$(azd_get ACS_RESOURCE_ID)
    event_topic=$(azd_get ACS_EVENTGRID_SYSTEM_TOPIC)
    phone=$(azd_get ACS_SOURCE_PHONE_NUMBER)

    require_value AZURE_RESOURCE_GROUP "$resource_group"
    require_value BACKEND_CONTAINER_APP_NAME "$backend_app"
    require_value BACKEND_CONTAINER_APP_URL "$backend_url"
    require_value ACS_RESOURCE_ID "$acs_resource_id"
    require_value ACS_EVENTGRID_SYSTEM_TOPIC "$event_topic"

    if [[ ! "$phone" =~ ^\+[1-9][0-9]{9,14}$ ]]; then
        cat >&2 <<EOF
An acquired Azure Communication Services phone number is required for Commercial Card Advisor.
Set it in E.164 format, reprovision the Container App configuration, and redeploy:
  azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"
  azd provision
  azd deploy rtaudio-server
EOF
        exit 1
    fi

    az containerapp update \
        --name "$backend_app" \
        --resource-group "$resource_group" \
        --set-env-vars "ACS_SOURCE_PHONE_NUMBER=$phone" \
        --output none

    wait_for_health "$backend_url"

    (
        cd "$PROJECT_ROOT"
        export PYTHONPATH="$REPOSITORY_ROOT${PYTHONPATH:+:$PYTHONPATH}"
        bash "$SEED_HELPER"
        bash "$SEED_HELPER" --verify-only
    )

    if az eventgrid system-topic event-subscription show \
        --name "$EVENT_SUBSCRIPTION_NAME" \
        --resource-group "$resource_group" \
        --system-topic-name "$event_topic" \
        --output none 2>/dev/null; then
        az eventgrid system-topic event-subscription update \
            --name "$EVENT_SUBSCRIPTION_NAME" \
            --resource-group "$resource_group" \
            --system-topic-name "$event_topic" \
            --endpoint-type webhook \
            --endpoint "${backend_url%/}/api/v1/calls/answer" \
            --included-event-types Microsoft.Communication.IncomingCall \
            --output none
    else
        az eventgrid system-topic event-subscription create \
            --name "$EVENT_SUBSCRIPTION_NAME" \
            --resource-group "$resource_group" \
            --system-topic-name "$event_topic" \
            --endpoint-type webhook \
            --endpoint "${backend_url%/}/api/v1/calls/answer" \
            --included-event-types Microsoft.Communication.IncomingCall \
            --max-delivery-attempts 5 \
            --event-ttl 1440 \
            --output none
    fi

    printf 'Commercial Card Advisor ready: call %s.\n' "$phone"
}

case "${1:-}" in
    preprovision) stage_preprovision ;;
    postdeploy) stage_postdeploy ;;
    *)
        printf 'Usage: %s {preprovision|postdeploy}\n' "$0" >&2
        exit 2
        ;;
esac