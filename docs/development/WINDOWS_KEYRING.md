# Windows Keyring Documentation (WinError 8 Fallback)

## Overview

ModelBridge uses the `keyring` Python library for OS-native credential storage. On Windows, this uses the **Windows Credential Locker (WinVault)** backend by default.

## WinError 8: "Not enough storage is available to process this command"

### What is WinError 8?

`WinError 8` (ERROR_NOT_ENOUGH_MEMORY) occurs when the Windows Credential Locker backend is present but **cannot actually persist credentials**. This commonly happens in:

- **Headless environments** (CI/CD runners, containers, SSH sessions without interactive logon)
- **Virtual machines** without proper credential manager configuration
- **Restricted user profiles** with limited Credential Locker access
- **Windows Server Core** installations

The `keyring` library reports the backend as "available" (not a `FailKeyring`), but operations fail at runtime with `OSError: [WinError 8]`.

### How ModelBridge Handles This

ModelBridge implements a **two-layer fallback strategy**:

1. **Layer 1: Backend Detection** — checks if `keyring.get_keyring()` returns a `FailKeyring`
   - If yes → immediately uses in-memory fallback

2. **Layer 2: Functional Probe** — performs a live `set_password` → `get_password` → `delete_password` round-trip
   - If **any step fails** (including WinError 8) → falls back to in-memory store
   - This catches "phantom" backends that exist but don't work

```python
# src/modelbridge/security/securecore.py

def _keyring_backend_functional(store: CredentialStore) -> bool:
    """Probe the keyring backend with a throwaway set/get/delete round-trip.

    Some platforms (notably Windows Credential Locker in headless/VM
    environments) expose a keyring backend object that cannot actually
    persist credentials. Return True only when a full round-trip succeeds,
    so get_securecore() can fall back to the in-memory store instead of
    crashing on every credential operation.
    """
    reference = "modelbridge:keyring-probe"
    try:
        store.store_credential("probe-value", reference=reference)
        got = store.get_credential(reference)
    except Exception:  # backend present but non-functional
        return False
    finally:
        with contextlib.suppress(Exception):  # cleanup is best-effort
            store.delete_credential(reference)
    return got == "probe-value"
```

### Logging Output

When the fallback activates:

```
WARNING  keyring backend present but non-functional; falling back to in-memory store
INFO     SecureCore vault initialised: FallbackCredentialStore
```

### Security Implications of Fallback

| Aspect | Behavior |
|--------|----------|
| **Credential Persistence** | Lost on process exit (in-memory only) |
| **Encryption** | No OS-level encryption; secrets held in process memory |
| **Production Use** | **Not recommended** — ensure OS vault works |
| **Testing/CI** | Acceptable for ephemeral test runs |

The fallback does **not** silently expose credentials in plaintext to disk or network. Credentials remain confined to the process memory space and are cleared when the store is dropped.

### Troubleshooting

#### Verify Keyring Backend
```bash
python -c "import keyring; print(keyring.get_keyring())"
```
Expected on Windows: `<keyring.backends.Windows.WinVaultKeyring object>`

#### Test Credential Locker Manually
```bash
python -c "
import keyring
keyring.set_password('test', 'probe', 'value')
print(keyring.get_password('test', 'probe'))
keyring.delete_password('test', 'probe')
"
```

If this fails with `WinError 8`, the Credential Locker is non-functional.

#### Common Fixes

1. **Interactive Logon Required**: Run in an interactive user session, not as a service/background task.
2. **Credential Manager Service**: Ensure "Credential Manager" Windows service is running (`Get-Service VaultSvc`).
3. **Group Policy**: Check if "Network access: Do not allow storage of passwords and credentials for network authentication" is enabled (should be Disabled).
4. **Windows Hello / PIN**: Some configurations require Windows Hello setup for Credential Locker to work.

### Related Files

- `src/modelbridge/security/securecore.py` — KeyringVault, FallbackCredentialStore, probe logic
- `tests/unit/test_securecore.py` — Unit tests for fallback behavior
- `tests/unit/test_encrypted_credential_store.py` — Encrypted store tests

### See Also

- [keyring library documentation](https://pypi.org/project/keyring/)
- [Windows Credential Locker architecture](https://learn.microsoft.com/en-us/windows/win32/secauthn/credentials-management)