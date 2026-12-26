"""Synthetic fixture-only consent lifecycle tests; no voices or biometric data."""
from dataclasses import replace
import unittest

from voice.speaker_gate import Context, Enrollment, Evidence, Mode, Route, Verdict
from voice.speaker_enrollment import (
    Calibration, Consent, Record, State, VersionedEvidence, EnrollmentError,
    CONSENT_VERSION, CALIBRATION_POLICY_VERSION, MAX_RETENTION_SECONDS, MAX_REVISION,
    activate, calibration_passes, delete, grant, revoke, route_versioned,
)


class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.consent=Consent("fixture-owner","fixture-enrollment-one",CONSENT_VERSION,100,200,
                             True,True,True,True,True)
        self.calibration=Calibration("fixture-verifier-one",True,CALIBRATION_POLICY_VERSION,
                                     20,1,20,0,20,0,20,0,20,0)
        self.pending=grant(self.consent,now=100)
        self.active=activate(self.pending,expected_revision=1,now=101,
                             calibration=self.calibration,confirmed=True)
        self.context=Context(True,True,"fixture-utterance",3,"fixture-owner",Mode.OWNER_ONLY,
                             (Enrollment("fixture-owner",True,True,True),))
        self.base=Evidence("fixture-utterance",3,Verdict.MATCH,"fixture-owner",True,True,True,True)
        self.versioned=VersionedEvidence(self.base,"fixture-enrollment-one",self.active.revision,
                                         CONSENT_VERSION,"fixture-verifier-one")

    def decide(self,original=None,current=None,versioned=None,now=102,**kwargs):
        return route_versioned(kwargs.pop("original_context",self.context),
                               kwargs.pop("current_context",self.context),
                               (self.active,) if original is None else original,
                               (self.active,) if current is None else current,
                               self.versioned if versioned is None else versioned,
                               now=now,fixture_enabled=kwargs.pop("fixture_enabled",True),**kwargs)

    def test_default_off_and_active_exact_draft_only(self):
        self.assertEqual(self.pending.state,State.PENDING)
        self.assertEqual((self.active.state,self.active.revision),(State.ACTIVE,2))
        self.assertIs(route_versioned(self.context,self.context,(self.active,),(self.active,),
                                      self.versioned,now=102),Route.IGNORE)
        self.assertIs(self.decide(),Route.DRAFT_ONLY)
        self.assertIs(self.decide(original=(self.pending,),current=(self.active,)),Route.IGNORE)
        self.assertIs(self.decide(fixture_enabled=1),Route.IGNORE)
        self.assertEqual({value.value for value in Route},{"ignore","draft_only"})

    def test_consent_exact_subject_owner_retention_deletion_and_purpose(self):
        for field in ("subject_explicit","owner_explicit","local_draft_only","retention_ack","deletion_ack"):
            for value in (False,None,1,"yes"):
                with self.subTest(field=field,value=value),self.assertRaises(EnrollmentError):
                    grant(replace(self.consent,**{field:value}),now=100)
        for kwargs in ({"external_transfer":True},{"auth_use":True},
                       {"policy_version":True},{"policy_version":2},
                       {"profile_id":"real-name"},{"enrollment_id":"fixture-owner"},
                       {"expires_at":100},{"expires_at":100+MAX_RETENTION_SECONDS+1},
                       {"granted_at":101},{"expires_at":True}):
            with self.subTest(kwargs=kwargs),self.assertRaises(EnrollmentError):
                grant(replace(self.consent,**kwargs),now=100)

    def test_calibration_false_accept_reject_unknown_overlap_replay_and_bounds(self):
        self.assertTrue(calibration_passes(self.calibration))
        for kwargs in ({"false_rejects":2},{"false_accepts":1},{"unknown_allowed":1},
                       {"overlap_allowed":1},{"replay_allowed":1},{"genuine_trials":19},
                       {"impostor_trials":19},{"unknown_trials":19},{"overlap_trials":19},
                       {"replay_trials":19},{"genuine_trials":10001},{"genuine_trials":True},
                       {"false_accepts":False},{"synthetic_only":False},{"policy_version":True},
                       {"verifier_version":"real-model"},{"false_rejects":-1}):
            with self.subTest(kwargs=kwargs):
                bad=replace(self.calibration,**kwargs)
                self.assertFalse(calibration_passes(bad))
                with self.assertRaises(EnrollmentError):
                    activate(self.pending,expected_revision=1,now=101,calibration=bad,confirmed=True)
        for confirm in (False,1,"yes"):
            with self.assertRaises(EnrollmentError):
                activate(self.pending,expected_revision=1,now=101,calibration=self.calibration,confirmed=confirm)

    def test_revision_and_time_bounds_fail_closed(self):
        for kwargs in ({"expected_revision":0},{"expected_revision":2},
                       {"expected_revision":True},{"now":99},{"now":200},{"now":True}):
            args=dict(expected_revision=1,now=101,calibration=self.calibration,confirmed=True)
            args.update(kwargs)
            with self.subTest(kwargs=kwargs),self.assertRaises(EnrollmentError):
                activate(self.pending,**args)
        with self.assertRaises(EnrollmentError):
            revoke(replace(self.active,revision=MAX_REVISION),expected_revision=MAX_REVISION,
                   now=102,explicit_withdrawal=True)
        self.assertIs(self.decide(now=100),Route.IGNORE)
        self.assertIs(self.decide(now=200),Route.IGNORE)
        expired=revoke(self.active,expected_revision=2,now=201,explicit_withdrawal=True)
        self.assertEqual(expired.state,State.REVOKED)

    def test_revoke_delete_and_reenroll_require_new_consent_generation(self):
        revoked=revoke(self.active,expected_revision=2,now=103,explicit_withdrawal=True)
        self.assertEqual((revoked.state,revoked.revision,revoked.calibration),(State.REVOKED,3,None))
        self.assertIs(self.decide(current=(revoked,),now=103),Route.IGNORE)
        for kwargs in ({"expected_revision":2},{"explicit_delete":False},{"fixture_deletion_attested":1}):
            args=dict(expected_revision=3,now=104,explicit_delete=True,fixture_deletion_attested=True)
            args.update(kwargs)
            with self.assertRaises(EnrollmentError):
                delete(revoked,**args)
        deleted=delete(revoked,expected_revision=3,now=104,explicit_delete=True,fixture_deletion_attested=True)
        self.assertEqual((deleted.state,deleted.revision,deleted.calibration),(State.DELETED,4,None))
        self.assertIs(self.decide(current=(deleted,),now=104),Route.IGNORE)
        fresh=replace(self.consent,granted_at=105,expires_at=205,enrollment_id="fixture-enrollment-two")
        with self.assertRaises(EnrollmentError):
            grant(fresh,now=105,previous=revoked,expected_revision=3)
        with self.assertRaises(EnrollmentError):
            grant(replace(fresh,enrollment_id=self.consent.enrollment_id),now=105,
                  previous=deleted,expected_revision=4)
        pending=grant(fresh,now=105,previous=deleted,expected_revision=4)
        active=activate(pending,expected_revision=5,now=106,calibration=self.calibration,confirmed=True)
        self.assertEqual(active.revision,6)
        self.assertIs(self.decide(original=(active,),current=(active,),now=107),Route.IGNORE)
        updated=replace(self.versioned,enrollment_id=fresh.enrollment_id,enrollment_revision=6)
        self.assertIs(self.decide(original=(self.active,),current=(active,),versioned=updated,now=107),Route.IGNORE)
        self.assertIs(self.decide(original=(active,),current=(active,),versioned=updated,now=107),Route.DRAFT_ONLY)
        # Deletion can occur directly from active; no need to wait for expiry.
        immediate=delete(self.active,expected_revision=2,now=102,
                         explicit_delete=True,fixture_deletion_attested=True)
        self.assertEqual(immediate.state,State.DELETED)

    def test_versioned_and_legacy_evidence_remain_strict(self):
        for kwargs in ({"enrollment_id":"fixture-other"},{"enrollment_revision":1},
                       {"enrollment_revision":True},{"consent_version":True},{"consent_version":2},
                       {"verifier_version":"fixture-other"}):
            self.assertIs(self.decide(versioned=replace(self.versioned,**kwargs)),Route.IGNORE)
        for kwargs in ({"verdict":Verdict.UNKNOWN},{"verdict":Verdict.AMBIGUOUS},
                       {"verdict":Verdict.UNAVAILABLE},{"single_speaker":False},
                       {"quality_ok":False},{"replay_check_passed":False},
                       {"calibrated_local_verifier":False},{"utterance_id":"other"},
                       {"session_epoch":4}):
            evidence=replace(self.base,**kwargs)
            self.assertIs(self.decide(versioned=replace(self.versioned,evidence=evidence)),Route.IGNORE)
        for kwargs in ({"authenticated_session":False},{"explicit_listening":False},
                       {"mode":Mode.ALLOWED_PEOPLE},{"session_epoch":4},
                       {"utterance_id":"other"},{"owner_profile_id":"fixture-other"}):
            self.assertIs(self.decide(current_context=replace(self.context,**kwargs)),Route.IGNORE)
        self.assertIs(self.decide(current=(self.active,self.active)),Route.IGNORE)
        self.assertIs(self.decide(current=(replace(self.active,calibration=None),)),Route.IGNORE)

    def test_guest_requires_own_consent_and_explicit_allowed_mode(self):
        guest_consent=replace(self.consent,profile_id="fixture-guest",enrollment_id="fixture-guest-enrollment")
        guest_pending=grant(guest_consent,now=100)
        guest=activate(guest_pending,expected_revision=1,now=101,calibration=self.calibration,confirmed=True)
        evidence=replace(self.versioned,evidence=replace(self.base,profile_id="fixture-guest"),
                         enrollment_id=guest_consent.enrollment_id,enrollment_revision=guest.revision)
        records=(self.active,guest)
        self.assertIs(self.decide(original=records,current=records,versioned=evidence),Route.IGNORE)
        allow=replace(self.context,mode=Mode.ALLOWED_PEOPLE)
        self.assertIs(self.decide(original=records,current=records,versioned=evidence,
                                  original_context=allow,current_context=allow),Route.DRAFT_ONLY)
        duplicate_id=replace(guest,consent=replace(guest.consent,enrollment_id=self.consent.enrollment_id))
        self.assertIs(self.decide(original=records,current=(self.active,duplicate_id),versioned=evidence,
                                  original_context=allow,current_context=allow),Route.IGNORE)
        revoked=revoke(guest,expected_revision=2,now=102,explicit_withdrawal=True)
        self.assertIs(self.decide(original=records,current=(self.active,revoked),versioned=evidence,
                                  original_context=allow,current_context=allow),Route.IGNORE)
