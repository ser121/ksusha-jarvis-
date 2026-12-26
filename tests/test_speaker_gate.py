from dataclasses import replace
import unittest

from voice.speaker_gate import Context, Enrollment, Evidence, Mode, Route, Verdict, route


class SpeakerGateTests(unittest.TestCase):
    def setUp(self):
        self.owner = Enrollment("fixture-owner", True, True, True)
        self.guest = Enrollment("fixture-guest", True, True, True)
        self.context = Context(True, True, "fixture-utterance", 3, "fixture-owner",
                               Mode.OWNER_ONLY, (self.owner, self.guest))
        self.evidence = Evidence("fixture-utterance", 3, Verdict.MATCH, "fixture-owner",
                                 True, True, True, True)

    def test_owner_match_only_routes_to_draft(self):
        self.assertIs(route(self.context, self.evidence), Route.DRAFT_ONLY)
        self.assertEqual({value.value for value in Route}, {"ignore", "draft_only"})

    def test_unknown_ambiguous_unavailable_and_bad_evidence_ignored(self):
        for evidence in (None, {}, replace(self.evidence, verdict=Verdict.UNKNOWN),
                         replace(self.evidence, verdict=Verdict.AMBIGUOUS),
                         replace(self.evidence, verdict=Verdict.UNAVAILABLE),
                         replace(self.evidence, verdict="match"),
                         replace(self.evidence, profile_id="unknown"),
                         replace(self.evidence, profile_id=None)):
            self.assertIs(route(self.context,evidence),Route.IGNORE)

    def test_overlap_noise_replay_and_uncalibrated_model_ignore(self):
        for field in ("single_speaker","quality_ok","replay_check_passed","calibrated_local_verifier"):
            for value in (False,None,1,"yes"):
                with self.subTest(field=field,value=value):
                    self.assertIs(route(self.context,replace(self.evidence,**{field:value})),Route.IGNORE)

    def test_other_consented_people_are_not_owner_and_guest_mode_is_explicit(self):
        guest = replace(self.evidence,profile_id=self.guest.profile_id)
        self.assertIs(route(self.context,guest),Route.IGNORE)
        self.assertIs(route(replace(self.context,mode=Mode.ALLOWED_PEOPLE),guest),Route.DRAFT_ONLY)
        for field in ("consented","active","allowed"):
            revoked = replace(self.guest,**{field:False})
            self.assertIs(route(replace(self.context,mode=Mode.ALLOWED_PEOPLE,
                                        enrollments=(self.owner,revoked)),guest),Route.IGNORE)

    def test_auth_listening_epoch_and_utterance_are_bound(self):
        for context in (replace(self.context,authenticated_session=False),
                        replace(self.context,explicit_listening=False),
                        replace(self.context,session_epoch=4),
                        replace(self.context,utterance_id="new-turn"),
                        replace(self.context,session_epoch=True),
                        replace(self.context,mode="owner_only")):
            self.assertIs(route(context,self.evidence),Route.IGNORE)

    def test_unenrolled_revoked_or_duplicate_template_not_accepted(self):
        for records in ((), (self.guest,), (self.owner,self.owner),
                        (replace(self.owner,active=False),),
                        (replace(self.owner,consented=False),),
                        (replace(self.owner,allowed=False),)):
            self.assertIs(route(replace(self.context,enrollments=records),self.evidence),Route.IGNORE)
