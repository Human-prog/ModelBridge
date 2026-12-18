"""WebAuthn/FIDO2 authentication for ModelBridge.

Implements WebAuthn Level 2 (CTAP2) for passwordless authentication
with platform authenticators (Touch ID, Windows Hello) and roaming
authenticators (YubiKey, etc.).
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import webauthn
from pydantic import BaseModel, Field
from webauthn.authentication.verify_authentication_response import verify_authentication_response
from webauthn.helpers import (
    base64url_to_bytes,
    bytes_to_base64url,
    generate_challenge,
)
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticationCredential,
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    CredentialDeviceType,
    PublicKeyCredentialCreationOptions,
    PublicKeyCredentialDescriptor,
    PublicKeyCredentialRequestOptions,
    PublicKeyCredentialType,
    RegistrationCredential,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from webauthn.registration.verify_registration_response import verify_registration_response


@dataclass
class WebAuthnConfig:
    """WebAuthn relying party configuration."""

    rp_id: str  # e.g., "localhost" or "modelbridge.local"
    rp_name: str = "ModelBridge"
    origin: str = "http://localhost:8766"  # Dashboard origin
    # Allowed algorithms (ES256, RS256, etc.)
    supported_algorithms: list[COSEAlgorithmIdentifier] = field(
        default_factory=lambda: [
            COSEAlgorithmIdentifier.ECDSA_SHA_256,
            COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256,
        ]
    )
    # Require user verification (PIN/biometric)
    user_verification: UserVerificationRequirement = UserVerificationRequirement.PREFERRED
    # Attestation preference
    attestation: AttestationConveyancePreference = AttestationConveyancePreference.NONE
    # Timeout for ceremonies (ms)
    timeout_ms: int = 60000
    # Allow platform authenticators (Touch ID, Windows Hello)
    authenticator_attachment: AuthenticatorAttachment | None = None
    # Require resident keys (for username-less auth)
    require_resident_key: bool = False


class WebAuthnUser(BaseModel):
    """WebAuthn user entity with credentials."""

    user_id: str  # Base64url-encoded user handle
    username: str  # Human-readable identifier (email, username)
    display_name: str
    credentials: list[WebAuthnCredential] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)
    last_auth_at: float | None = None

    def get_user_id_bytes(self) -> bytes:
        return base64url_to_bytes(self.user_id)

    def get_credential_descriptors(self) -> list[PublicKeyCredentialDescriptor]:
        return [
            PublicKeyCredentialDescriptor(
                type=PublicKeyCredentialType.PUBLIC_KEY,
                id=base64url_to_bytes(cred.credential_id),
                transports=cred.transports,
            )
            for cred in self.credentials
        ]


class WebAuthnCredential(BaseModel):
    """Registered WebAuthn credential."""

    credential_id: str  # Base64url-encoded
    public_key: str  # Base64url-encoded COSE key
    sign_count: int = 0
    transports: list[AuthenticatorTransport] = Field(default_factory=list)
    aaguid: str | None = None
    backup_eligible: bool = False
    backup_state: bool = False
    created_at: float = Field(default_factory=time.time)
    last_used_at: float | None = None
    nickname: str | None = None  # User-friendly name

    def get_credential_id_bytes(self) -> bytes:
        return base64url_to_bytes(self.credential_id)

    def get_public_key_bytes(self) -> bytes:
        return base64url_to_bytes(self.public_key)


class RegistrationState(BaseModel):
    """State for in-progress registration ceremony."""

    challenge: str  # Base64url-encoded
    user_id: str
    username: str
    display_name: str
    created_at: float = Field(default_factory=time.time)
    expires_at: float = Field(default_factory=lambda: time.time() + 300)  # 5 min


class AuthenticationState(BaseModel):
    """State for in-progress authentication ceremony."""

    challenge: str  # Base64url-encoded
    user_id: str | None = None  # None for username-less (resident key) auth
    allowed_credential_ids: list[str] | None = None  # Base64url-encoded
    created_at: float = Field(default_factory=time.time)
    expires_at: float = Field(default_factory=lambda: time.time() + 300)  # 5 min


class WebAuthnError(Exception):
    """WebAuthn authentication error."""

    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        status_code: int = 400,
    ):
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code


class WebAuthnManager:
    """Manages WebAuthn registration and authentication."""

    def __init__(self, config: WebAuthnConfig):
        self.config = config
        self._users: dict[str, WebAuthnUser] = {}  # user_id -> user
        self._username_index: dict[str, str] = {}  # username -> user_id
        self._pending_registrations: dict[str, RegistrationState] = {}  # challenge -> state
        self._pending_authentications: dict[str, AuthenticationState] = {}  # challenge -> state
        self._pending_lock = threading.Lock()
        self._max_pending = 1024

    # --- User management ---

    def create_user(
        self,
        username: str,
        display_name: str,
        user_id: str | None = None,
    ) -> WebAuthnUser:
        """Create a new WebAuthn user."""
        if username in self._username_index:
            raise WebAuthnError(f"User {username} already exists", "user_exists", 409)

        if user_id is None:
            user_id = bytes_to_base64url(secrets.token_bytes(16))

        user = WebAuthnUser(
            user_id=user_id,
            username=username,
            display_name=display_name,
        )
        self._users[user_id] = user
        self._username_index[username] = user_id
        return user

    def get_user(self, user_id: str) -> WebAuthnUser | None:
        return self._users.get(user_id)

    def get_user_by_username(self, username: str) -> WebAuthnUser | None:
        user_id = self._username_index.get(username)
        if user_id:
            return self._users.get(user_id)
        return None

    def delete_user(self, user_id: str) -> bool:
        user = self._users.pop(user_id, None)
        if user:
            self._username_index.pop(user.username, None)
            return True
        return False

    def list_users(self) -> list[WebAuthnUser]:
        return list(self._users.values())

    @staticmethod
    def _prune_pending(pending: dict[str, Any]) -> None:
        now = time.time()
        expired = [key for key, state in pending.items() if state.expires_at < now]
        for key in expired:
            pending.pop(key, None)

    # --- Registration ---

    def start_registration(
        self,
        username: str,
        display_name: str,
        user_id: str | None = None,
    ) -> tuple[PublicKeyCredentialCreationOptions, RegistrationState]:
        """Start a registration ceremony. Returns (options, state)."""
        # Create or get user
        user = self.get_user_by_username(username)
        if not user:
            user = self.create_user(username, display_name, user_id)

        # Generate registration options
        options = webauthn.generate_registration_options(
            rp_id=self.config.rp_id,
            rp_name=self.config.rp_name,
            user_name=user.username,
            user_id=user.get_user_id_bytes(),
            user_display_name=user.display_name,
            challenge=generate_challenge(),
            timeout=self.config.timeout_ms,
            attestation=self.config.attestation,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=self.config.authenticator_attachment,
                resident_key=(
                    ResidentKeyRequirement.REQUIRED
                    if self.config.require_resident_key
                    else ResidentKeyRequirement.PREFERRED
                ),
                user_verification=self.config.user_verification,
            ),
            exclude_credentials=user.get_credential_descriptors(),
            supported_pub_key_algs=self.config.supported_algorithms,
        )

        # Store state
        challenge_b64 = bytes_to_base64url(options.challenge)
        state = RegistrationState(
            challenge=challenge_b64,
            user_id=user.user_id,
            username=username,
            display_name=display_name,
        )
        with self._pending_lock:
            self._prune_pending(self._pending_registrations)
            if len(self._pending_registrations) >= self._max_pending:
                oldest = min(
                    self._pending_registrations,
                    key=lambda key: self._pending_registrations[key].created_at,
                )
                self._pending_registrations.pop(oldest, None)
            self._pending_registrations[challenge_b64] = state

        return options, state

    def complete_registration(
        self,
        challenge: str,
        credential: RegistrationCredential,
    ) -> WebAuthnCredential:
        """Complete registration ceremony, verify and store credential."""
        with self._pending_lock:
            state = self._pending_registrations.pop(challenge, None)
        if not state:
            raise WebAuthnError(
                "Invalid or expired registration challenge", "invalid_challenge", 400
            )

        if time.time() > state.expires_at:
            raise WebAuthnError("Registration challenge expired", "challenge_expired", 400)

        user = self._users.get(state.user_id)
        if not user:
            raise WebAuthnError("User not found", "user_not_found", 404)

        # Verify registration response
        verification = verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=self.config.rp_id,
            expected_origin=self.config.origin,
            require_user_presence=True,
            require_user_verification=self.config.user_verification
            == UserVerificationRequirement.REQUIRED,
            supported_pub_key_algs=self.config.supported_algorithms,
        )

        # Store credential
        cred_id_b64 = bytes_to_base64url(verification.credential_id)
        public_key_b64 = bytes_to_base64url(verification.credential_public_key)

        credential_obj = WebAuthnCredential(
            credential_id=cred_id_b64,
            public_key=public_key_b64,
            sign_count=verification.sign_count,
            transports=credential.response.transports or [],
            aaguid=verification.aaguid,
            backup_eligible=verification.credential_device_type
            == CredentialDeviceType.MULTI_DEVICE,
            backup_state=verification.credential_backed_up,
        )

        user.credentials.append(credential_obj)
        return credential_obj

    # --- Authentication ---

    def start_authentication(
        self,
        username: str | None = None,
        user_id: str | None = None,
    ) -> tuple[PublicKeyCredentialRequestOptions, AuthenticationState]:
        """Start an authentication ceremony.

        Provide username OR user_id. If neither, initiates username-less
        (resident key) authentication.
        """
        allowed_credential_ids = None
        target_user_id = None

        if user_id:
            user = self._users.get(user_id)
            if not user:
                raise WebAuthnError("User not found", "user_not_found", 404)
            target_user_id = user_id
            allowed_credential_ids = [c.credential_id for c in user.credentials]
        elif username:
            user = self.get_user_by_username(username)
            if not user:
                raise WebAuthnError("User not found", "user_not_found", 404)
            target_user_id = user.user_id
            allowed_credential_ids = [c.credential_id for c in user.credentials]

        # Generate authentication options
        options = webauthn.generate_authentication_options(
            rp_id=self.config.rp_id,
            challenge=generate_challenge(),
            timeout=self.config.timeout_ms,
            allow_credentials=(
                [
                    PublicKeyCredentialDescriptor(
                        type=PublicKeyCredentialType.PUBLIC_KEY,
                        id=base64url_to_bytes(cid),
                    )
                    for cid in allowed_credential_ids
                ]
                if allowed_credential_ids
                else None
            ),
            user_verification=self.config.user_verification,
        )

        challenge_b64 = bytes_to_base64url(options.challenge)
        state = AuthenticationState(
            challenge=challenge_b64,
            user_id=target_user_id,
            allowed_credential_ids=allowed_credential_ids,
        )
        with self._pending_lock:
            self._prune_pending(self._pending_authentications)
            if len(self._pending_authentications) >= self._max_pending:
                oldest = min(
                    self._pending_authentications,
                    key=lambda key: self._pending_authentications[key].created_at,
                )
                self._pending_authentications.pop(oldest, None)
            self._pending_authentications[challenge_b64] = state

        return options, state

    def complete_authentication(
        self,
        challenge: str,
        credential: AuthenticationCredential,
    ) -> tuple[WebAuthnUser, WebAuthnCredential]:
        """Complete authentication ceremony, verify and update sign count."""
        with self._pending_lock:
            state = self._pending_authentications.pop(challenge, None)
        if not state:
            raise WebAuthnError(
                "Invalid or expired authentication challenge", "invalid_challenge", 400
            )

        if time.time() > state.expires_at:
            raise WebAuthnError("Authentication challenge expired", "challenge_expired", 400)

        # Find the credential
        cred_id_b64 = bytes_to_base64url(credential.raw_id)

        user = None
        credential_obj = None

        if state.user_id:
            # Known user
            user = self._users.get(state.user_id)
            if user:
                credential_obj = next(
                    (c for c in user.credentials if c.credential_id == cred_id_b64), None
                )
        else:
            # Username-less: search all users
            for u in self._users.values():
                cred = next((c for c in u.credentials if c.credential_id == cred_id_b64), None)
                if cred:
                    user = u
                    credential_obj = cred
                    break

        if not user or not credential_obj:
            raise WebAuthnError("Credential not found", "credential_not_found", 404)

        # Verify authentication response
        verification = verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=self.config.rp_id,
            expected_origin=self.config.origin,
            credential_public_key=credential_obj.get_public_key_bytes(),
            credential_current_sign_count=credential_obj.sign_count,
            require_user_verification=self.config.user_verification
            == UserVerificationRequirement.REQUIRED,
        )

        # Update sign count and last used
        credential_obj.sign_count = verification.new_sign_count
        credential_obj.last_used_at = time.time()
        user.last_auth_at = time.time()

        return user, credential_obj

    # --- Credential management ---

    def list_credentials(self, user_id: str) -> list[WebAuthnCredential]:
        user = self._users.get(user_id)
        return user.credentials if user else []

    def remove_credential(self, user_id: str, credential_id: str) -> bool:
        user = self._users.get(user_id)
        if not user:
            return False
        for i, cred in enumerate(user.credentials):
            if cred.credential_id == credential_id:
                user.credentials.pop(i)
                return True
        return False

    def rename_credential(self, user_id: str, credential_id: str, nickname: str) -> bool:
        user = self._users.get(user_id)
        if not user:
            return False
        for cred in user.credentials:
            if cred.credential_id == credential_id:
                cred.nickname = nickname
                return True
        return False


# --- Integration with ModelBridge Principal ---

from typing import TYPE_CHECKING  # noqa: E402

if TYPE_CHECKING:
    from modelbridge.auth import Principal


def principal_from_webauthn_user(user: WebAuthnUser, credential: WebAuthnCredential) -> Principal:
    """Create a Principal from authenticated WebAuthn user."""
    from modelbridge.auth import Principal

    return Principal(
        id=f"webauthn:{user.user_id}",
        source="webauthn",
        metadata={
            "username": user.username,
            "display_name": user.display_name,
            "credential_id": credential.credential_id,
            "credential_nickname": credential.nickname,
            "aaguid": credential.aaguid,
            "backup_eligible": credential.backup_eligible,
            "backup_state": credential.backup_state,
        },
    )
