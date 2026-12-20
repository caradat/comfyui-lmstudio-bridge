"""Input validation utilities for LM Studio Bridge nodes."""

import re

# Compile regex once at module level for efficiency
_PRIVATE_IP_PATTERN = re.compile(
    r"^(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"192\.168\.\d{1,3}\.\d{1,3}|"
    r"172\.(1[6-9]|2[0-9]|3[0-1])\.\d{1,3}\.\d{1,3})$"
)

_MODEL_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9_\-\.@/]+$")

ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}


def is_valid_host(host: str) -> bool:
    """Check if the host is a valid and safe address.

    Only localhost and canonical private IPv4 addresses are permitted.
    IPv4 octets with leading zeros are rejected to avoid resolver ambiguity.

    Args:
        host: The host string to validate.

    Returns:
        True if the host is allowed, False otherwise.
    """
    if host in ALLOWED_HOSTS:
        return True
    if not _PRIVATE_IP_PATTERN.match(host):
        return False
    return all(
        (octet == "0" or not octet.startswith("0")) and int(octet) <= 255
        for octet in host.split(".")
    )


def validate_common_inputs(
    port: int,
    timeout_seconds: int,
    host: str,
    model_key: str,
) -> bool | str:
    """Validate common inputs shared across LM Studio Bridge nodes.

    Args:
        port: The server port.
        timeout_seconds: The request timeout.
        host: The server host.
        model_key: The model key string.

    Returns:
        True if all validations pass, or an error message string on failure.
    """
    if not (1 <= port <= 65535):
        return "Port must be between 1 and 65535"

    if not (10 <= timeout_seconds <= 3600):
        return "Timeout must be between 10 and 3600 seconds"

    if not is_valid_host(host):
        return "Host is not valid or not allowed. Only localhost and private IP addresses are permitted."

    if model_key and not _MODEL_KEY_PATTERN.match(model_key):
        return "model_key contains invalid characters. Only letters, numbers, hyphens, underscores, dots, @, and / are allowed."

    return True
