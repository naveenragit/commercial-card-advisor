"""
Azure Communication Services Phone Number Management Script
This script provides functionality to purchase and release phone numbers using Azure Communication Services.
It supports both toll-free and geographic phone numbers with configurable capabilities.
The script uses Azure Identity for authentication and can retrieve connection information from:
1. Command line arguments
2. Azure Developer CLI (azd) environment variables
Usage Examples:
Search for a toll-free phone number without purchasing it:
    python acs_phone_number_manager.py --endpoint https://example.communication.azure.com search --country-code US --area-code 833 --phone-number-type TOLL_FREE
Purchase a reserved search after reviewing it:
    python acs_phone_number_manager.py --endpoint https://example.communication.azure.com purchase <search-id> --agree-to-not-resell
Release an existing phone number:
    python acs_phone_number_manager.py --endpoint https://example.communication.azure.com release +18335551234
Using custom endpoint:
    python acs_purchase_phone_number.py --endpoint https://your-acs-resource.communication.azure.com purchase
Using connection string:
    python acs_purchase_phone_number.py --connection-string "endpoint=https://your-acs-resource.communication.azure.com/;accesskey=..." purchase
Requirements:
    - Azure Communication Services resource
    - Appropriate Azure permissions for phone number management
    - Azure CLI or azd CLI configured (if using environment variables)
    - azure-communication-phonenumbers and azure-identity Python packages
Environment Variables (when using azd):
    - ACS_ENDPOINT: Azure Communication Services endpoint for Microsoft Entra authentication
"""
import argparse
import subprocess

SDK_IMPORT_ERROR: ModuleNotFoundError | None = None
try:
    from azure.communication.phonenumbers import (
        PhoneNumberAssignmentType,
        PhoneNumberCapabilities,
        PhoneNumberCapabilityType,
        PhoneNumbersClient,
        PhoneNumberType,
    )
    from azure.identity import DefaultAzureCredential
except ModuleNotFoundError as exc:
    SDK_IMPORT_ERROR = exc


# You can find your endpoint from your resource in the Azure portal
# Get ACS connection string from azd environment
def get_azd_env_value(key: str) -> str:
    """Retrieve environment value using azd env get-value command."""
    try:
        result = subprocess.run(
            ["azd", "env", "get-value", key], capture_output=True, text=True, check=True
        )
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        raise Exception(f"Failed to get {key} from azd env: {e}")


def search_phone_numbers(phone_numbers_client, args):
    """Reserve matching phone numbers without purchasing them."""
    print("Azure Communication Services - Phone Numbers Search")
    capabilities = PhoneNumberCapabilities(
        calling=PhoneNumberCapabilityType.INBOUND_OUTBOUND,
        sms=PhoneNumberCapabilityType.NONE,
    )

    phone_type = (
        PhoneNumberType.TOLL_FREE
        if args.phone_number_type == "TOLL_FREE"
        else PhoneNumberType.GEOGRAPHIC
    )

    search_poller = phone_numbers_client.begin_search_available_phone_numbers(
        args.country_code,
        phone_type,
        PhoneNumberAssignmentType.APPLICATION,
        capabilities,
        area_code=args.area_code,
        polling=True,
    )
    search_result = search_poller.result()
    print("Search id: " + search_result.search_id)
    phone_number_list = search_result.phone_numbers
    print("Reserved phone numbers:")
    for phone_number in phone_number_list:
        print(phone_number)


def purchase_phone_numbers(phone_numbers_client, search_id: str):
    """Purchase the phone numbers reserved by a reviewed search."""
    purchase_poller = phone_numbers_client.begin_purchase_phone_numbers(
        search_id,
        agree_to_not_resell=True,
        polling=True,
    )
    purchase_poller.result()
    print("The status of the purchase operation was: " + purchase_poller.status())


def release_phone_number(phone_numbers_client, phone_number):
    """Release an existing phone number."""
    print(f"Azure Communication Services - Releasing Phone Number: {phone_number}")
    release_poller = phone_numbers_client.begin_release_phone_number(phone_number)
    release_poller.result()
    print("Status of the operation: " + release_poller.status())


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Manage Azure Communication Services phone numbers"
    )
    parser.add_argument("--endpoint", help="ACS endpoint URL")
    parser.add_argument("--connection-string", help="ACS connection string")

    # Add subcommands for purchase and release
    subparsers = parser.add_subparsers(dest="action", help="Action to perform")

    search_parser = subparsers.add_parser(
        "search",
        help="Reserve an available phone number without purchasing it",
    )
    search_parser.add_argument("--country-code", default="US", help="Country code (default: US)")
    search_parser.add_argument("--area-code", default="833", help="Area code (default: 833)")
    search_parser.add_argument(
        "--phone-number-type",
        choices=["TOLL_FREE", "GEOGRAPHIC"],
        default="TOLL_FREE",
        help="Phone number type (default: TOLL_FREE)",
    )

    purchase_parser = subparsers.add_parser(
        "purchase",
        help="Purchase the phone numbers reserved by a reviewed search",
    )
    purchase_parser.add_argument("search_id", help="Search ID returned by the search command")
    purchase_parser.add_argument(
        "--agree-to-not-resell",
        action="store_true",
        required=True,
        help="Acknowledge that the leased phone number will not be resold",
    )

    release_parser = subparsers.add_parser("release", help="Release an existing phone number")
    release_parser.add_argument("phone_number", help="Phone number to release (e.g., +18001234567)")

    args = parser.parse_args()

    if not args.action:
        parser.print_help()
        return 0

    if SDK_IMPORT_ERROR is not None:
        parser.error(
            "phone-number operations require azure-communication-phonenumbers "
            "and azure-identity; install them in an isolated environment"
        )

    try:
        if args.connection_string:
            phone_numbers_client = PhoneNumbersClient.from_connection_string(
                args.connection_string
            )
        else:
            endpoint = args.endpoint or get_azd_env_value("ACS_ENDPOINT")
            phone_numbers_client = PhoneNumbersClient(endpoint, DefaultAzureCredential())

        if args.action == "search":
            search_phone_numbers(phone_numbers_client, args)
        elif args.action == "purchase":
            purchase_phone_numbers(phone_numbers_client, args.search_id)
        elif args.action == "release":
            release_phone_number(phone_numbers_client, args.phone_number)

    except Exception as ex:
        print("Exception:")
        print(ex)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
