"""The keychain of the system, through `keyring`. It is optional: without it, it holds nothing."""

# The entry of a credential: service `mcc`, account its reference.
SERVICE = "mcc"


def read_keychain(ref: str) -> str | None:
    try:
        import keyring

        return keyring.get_password(SERVICE, ref)
    # No library, no backend, locked or broken: whatever it says is not repeated.
    except Exception:
        return None
