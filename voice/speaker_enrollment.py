"""Offline synthetic enrollment lifecycle; no biometric capture or identity inference.

Fixture IDs and measured counts are trusted test inputs only. No persistence,
clock I/O, network, templates, embeddings, authentication or external actions.
A passing fixture contract cannot activate a real verifier.
"""
from dataclasses import dataclass, replace
from enum import Enum
import re

from .speaker_gate import Context, Enrollment, Evidence, Mode, Route, route

CONSENT_VERSION = 1
CALIBRATION_POLICY_VERSION = 1
MAX_RETENTION_SECONDS = 30 * 86400
MAX_EPOCH = 253402300799
MAX_REVISION = 2 ** 53 - 1
MIN_TRIALS = 20
MAX_TRIALS = 10000
MAX_PROFILES = 32


class EnrollmentError(ValueError):
    """Fixed diagnostic; no identifiers or biometric material."""


def _invalid():
    return EnrollmentError("Invalid synthetic speaker enrollment transition")


def _fixture_id(value):
    return type(value) is str and re.fullmatch(r"fixture-[a-z0-9][a-z0-9-]{0,47}", value) is not None


def _time(value):
    return type(value) is int and 0 <= value <= MAX_EPOCH


def _revision(value):
    return type(value) is int and 1 <= value <= MAX_REVISION


class State(Enum):
    PENDING = "pending"
    ACTIVE = "active"
    REVOKED = "revoked"
    DELETED = "deleted"


@dataclass(frozen=True)
class Calibration:
    verifier_version: str
    synthetic_only: bool
    policy_version: int
    genuine_trials: int
    false_rejects: int
    impostor_trials: int
    false_accepts: int
    unknown_trials: int
    unknown_allowed: int
    overlap_trials: int
    overlap_allowed: int
    replay_trials: int
    replay_allowed: int


def calibration_passes(report):
    """Conservative synthetic fixture acceptance; not real FAR/FRR evidence."""
    if (type(report) is not Calibration or not _fixture_id(report.verifier_version)
            or report.synthetic_only is not True
            or type(report.policy_version) is not int
            or report.policy_version != CALIBRATION_POLICY_VERSION):
        return False
    pairs = ((report.genuine_trials, report.false_rejects),
             (report.impostor_trials, report.false_accepts),
             (report.unknown_trials, report.unknown_allowed),
             (report.overlap_trials, report.overlap_allowed),
             (report.replay_trials, report.replay_allowed))
    if any(type(total) is not int or type(failures) is not int
           or not MIN_TRIALS <= total <= MAX_TRIALS or not 0 <= failures <= total
           for total, failures in pairs):
        return False
    # Zero false accepts of any unwanted category, and <=5% genuine rejects
    # in the synthetic suite. Real thresholds require separately approved data.
    return (report.false_rejects * 20 <= report.genuine_trials
            and report.false_accepts == report.unknown_allowed == report.overlap_allowed
            == report.replay_allowed == 0)


@dataclass(frozen=True)
class Consent:
    profile_id: str
    enrollment_id: str
    policy_version: int
    granted_at: int
    expires_at: int
    subject_explicit: bool
    owner_explicit: bool
    local_draft_only: bool
    retention_ack: bool
    deletion_ack: bool
    external_transfer: bool = False
    auth_use: bool = False


@dataclass(frozen=True)
class Record:
    consent: Consent
    revision: int
    state: State
    updated_at: int
    calibration: Calibration | None = None


def _valid_consent(consent):
    return (type(consent) is Consent
            and _fixture_id(consent.profile_id) and _fixture_id(consent.enrollment_id)
            and consent.profile_id != consent.enrollment_id
            and type(consent.policy_version) is int and consent.policy_version == CONSENT_VERSION
            and _time(consent.granted_at) and _time(consent.expires_at)
            and 0 < consent.expires_at - consent.granted_at <= MAX_RETENTION_SECONDS
            and all(flag is True for flag in (consent.subject_explicit, consent.owner_explicit,
                                              consent.local_draft_only, consent.retention_ack,
                                              consent.deletion_ack))
            and consent.external_transfer is False and consent.auth_use is False)


def _valid_record(record):
    if (type(record) is not Record or not _valid_consent(record.consent)
            or not _revision(record.revision) or not isinstance(record.state, State)
            or not _time(record.updated_at) or record.updated_at < record.consent.granted_at):
        return False
    if record.state is State.ACTIVE:
        return (record.updated_at < record.consent.expires_at
                and calibration_passes(record.calibration))
    return record.calibration is None


def _check_transition(record, expected_revision, now):
    if (not _valid_record(record) or not _revision(expected_revision)
            or expected_revision != record.revision or record.revision >= MAX_REVISION
            or not _time(now) or now < record.updated_at):
        raise _invalid()


def grant(consent, *, now, previous=None, expected_revision=None):
    """Fresh consent only; re-enrollment requires a deleted previous generation."""
    if not _valid_consent(consent) or not _time(now) or consent.granted_at != now:
        raise _invalid()
    if previous is None:
        if expected_revision is not None:
            raise _invalid()
        revision = 1
    else:
        _check_transition(previous, expected_revision, now)
        if (previous.state is not State.DELETED
                or consent.profile_id != previous.consent.profile_id
                or consent.enrollment_id == previous.consent.enrollment_id):
            raise _invalid()
        revision = previous.revision + 1
    return Record(consent, revision, State.PENDING, now)


def activate(record, *, expected_revision, now, calibration, confirmed):
    _check_transition(record, expected_revision, now)
    if (record.state is not State.PENDING or confirmed is not True
            or now >= record.consent.expires_at or not calibration_passes(calibration)):
        raise _invalid()
    return replace(record, revision=record.revision + 1, state=State.ACTIVE,
                   updated_at=now, calibration=calibration)


def revoke(record, *, expected_revision, now, explicit_withdrawal):
    """Subject withdrawal or owner disable blocks use immediately, even after expiry."""
    _check_transition(record, expected_revision, now)
    if record.state not in (State.PENDING, State.ACTIVE) or explicit_withdrawal is not True:
        raise _invalid()
    return replace(record, revision=record.revision + 1, state=State.REVOKED,
                   updated_at=now, calibration=None)


def delete(record, *, expected_revision, now, explicit_delete, fixture_deletion_attested):
    """Synthetic tombstone; does not delete or claim deletion of real voice material."""
    _check_transition(record, expected_revision, now)
    if (record.state is State.DELETED or explicit_delete is not True
            or fixture_deletion_attested is not True):
        raise _invalid()
    # Permit the subject to delete immediately; no forced active/expiry wait.
    return replace(record, revision=record.revision + 1, state=State.DELETED,
                   updated_at=now, calibration=None)


@dataclass(frozen=True)
class VersionedEvidence:
    evidence: Evidence
    enrollment_id: str
    enrollment_revision: int
    consent_version: int
    verifier_version: str


def _matching(records, profile_id, now):
    if (type(records) is not tuple or not 1 <= len(records) <= MAX_PROFILES
            or any(not _valid_record(record) for record in records)):
        return None
    profiles = [record.consent.profile_id for record in records]
    ids = [record.consent.enrollment_id for record in records]
    if len(set(profiles)) != len(profiles) or len(set(ids)) != len(ids):
        return None
    found = [record for record in records if record.consent.profile_id == profile_id]
    if len(found) != 1:
        return None
    record = found[0]
    if (record.state is not State.ACTIVE or not record.updated_at <= now < record.consent.expires_at):
        return None
    return record


def route_versioned(original: Context, current: Context, original_records, current_records,
                    versioned: VersionedEvidence | None, *, now, fixture_enabled=False):
    """Future local lifecycle gate; current feature is disabled, only fixtures can opt in.

    Compare captured and authoritative current record to reject mid-turn
    revoke/delete/re-enrollment/version changes. Return only IGNORE/DRAFT_ONLY.
    The legacy route is called only after these independent metadata checks.
    """
    if (fixture_enabled is not True or not _time(now)
            or type(original) is not Context or type(current) is not Context
            or type(versioned) is not VersionedEvidence
            or type(versioned.evidence) is not Evidence
            or not _fixture_id(original.owner_profile_id)
            or not _fixture_id(current.owner_profile_id)
            or original.owner_profile_id != current.owner_profile_id
            or not isinstance(original.mode, Mode) or original.mode is not current.mode
            or not _fixture_id(versioned.evidence.profile_id)
            or not _fixture_id(versioned.enrollment_id)
            or not _fixture_id(versioned.verifier_version)
            or not _revision(versioned.enrollment_revision)
            or type(versioned.consent_version) is not int):
        return Route.IGNORE
    evidence = versioned.evidence
    before = _matching(original_records, evidence.profile_id, now)
    after = _matching(current_records, evidence.profile_id, now)
    if (before is None or after is None or before != after
            or versioned.enrollment_id != after.consent.enrollment_id
            or versioned.enrollment_revision != after.revision
            or versioned.consent_version != after.consent.policy_version
            or versioned.verifier_version != after.calibration.verifier_version):
        return Route.IGNORE
    # Replace legacy booleans; never trust a caller's old unversioned enrollments.
    enrollment = Enrollment(after.consent.profile_id, True, True, True)
    if (route(replace(original,enrollments=(enrollment,)),evidence) is Route.DRAFT_ONLY
            and route(replace(current,enrollments=(enrollment,)),evidence) is Route.DRAFT_ONLY):
        return Route.DRAFT_ONLY
    return Route.IGNORE
