"""Conservative routing contract for a future, explicitly enrolled local speaker verifier.

No voice capture, biometric processing, embeddings, enrollment storage, network,
authentication, or automatic conversation is provided by this module. Inputs
must come from trusted server/device components, never from client claims.
"""
from dataclasses import dataclass
from enum import Enum


class Mode(Enum):
    OWNER_ONLY = "owner_only"
    ALLOWED_PEOPLE = "allowed_people"


class Verdict(Enum):
    MATCH = "match"
    UNKNOWN = "unknown"
    AMBIGUOUS = "ambiguous"
    UNAVAILABLE = "unavailable"


class Route(Enum):
    IGNORE = "ignore"
    DRAFT_ONLY = "draft_only"  # NOT login, tool action, automatic chat, or external transfer


@dataclass(frozen=True)
class Enrollment:
    profile_id: str
    consented: bool
    active: bool
    allowed: bool


@dataclass(frozen=True)
class Evidence:
    utterance_id: str
    session_epoch: int
    verdict: Verdict
    profile_id: str | None
    single_speaker: bool
    quality_ok: bool
    replay_check_passed: bool
    calibrated_local_verifier: bool


@dataclass(frozen=True)
class Context:
    authenticated_session: bool
    explicit_listening: bool
    utterance_id: str
    session_epoch: int
    owner_profile_id: str
    mode: Mode
    enrollments: tuple[Enrollment, ...]


def route(context: Context, evidence: Evidence | None) -> Route:
    """Fail closed for unknown, mixed, stale, revoked, low-quality or spoofed input.

    A future caller must consume the result once for its bound utterance and
    apply existing explicit consent before any external STT; an authenticated
    session and speaker match never authorize sensitive actions.
    """
    if not isinstance(context, Context) or not isinstance(evidence, Evidence):
        return Route.IGNORE
    if context.authenticated_session is not True or context.explicit_listening is not True:
        return Route.IGNORE
    if type(context.session_epoch) is not int or context.session_epoch < 0:
        return Route.IGNORE
    if type(evidence.session_epoch) is not int or evidence.session_epoch != context.session_epoch:
        return Route.IGNORE
    if not isinstance(context.utterance_id, str) or not 1 <= len(context.utterance_id) <= 128:
        return Route.IGNORE
    if not isinstance(evidence.utterance_id, str) or evidence.utterance_id != context.utterance_id or evidence.verdict is not Verdict.MATCH:
        return Route.IGNORE
    if not all(flag is True for flag in (
        evidence.single_speaker, evidence.quality_ok, evidence.replay_check_passed,
        evidence.calibrated_local_verifier,
    )):
        return Route.IGNORE
    if not isinstance(context.owner_profile_id, str) or not context.owner_profile_id:
        return Route.IGNORE
    if not isinstance(evidence.profile_id, str) or not evidence.profile_id:
        return Route.IGNORE
    if not isinstance(context.mode, Mode):
        return Route.IGNORE
    if context.mode is Mode.OWNER_ONLY and evidence.profile_id != context.owner_profile_id:
        return Route.IGNORE
    if not isinstance(context.enrollments, tuple) or len(context.enrollments) > 32:
        return Route.IGNORE
    matches = [item for item in context.enrollments
               if isinstance(item, Enrollment) and item.profile_id == evidence.profile_id]
    if len(matches) != 1:
        return Route.IGNORE
    enrollment = matches[0]
    if not all(flag is True for flag in (enrollment.consented, enrollment.active, enrollment.allowed)):
        return Route.IGNORE
    return Route.DRAFT_ONLY
