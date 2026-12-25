"""Synthetic PCM and synthetic policy verdicts only, no speech or voiceprints."""
from dataclasses import replace
from struct import pack
import unittest

from voice.speaker_gate import Context, Enrollment, Evidence, Mode, Verdict
from voice.turn_activity import (Activity, Decision, Turn, Phase,
    FRAME_SAMPLES, MAX_FRAMES, END_FRAMES, START_FRAMES, classify_pcm_frame)


def frame(amplitude):
    # Artificial alternating samples; does not encode speech.
    return pack("<" + "h"*FRAME_SAMPLES, *([amplitude,-amplitude] * (FRAME_SAMPLES//2)))


QUIET = frame(0)
ACTIVE = frame(1500)
UNCERTAIN = frame(400)


class VoiceTurnTests(unittest.TestCase):
    def setUp(self):
        self.context = Context(True, True, "fixture-utterance", 4, "fixture-owner",
            Mode.OWNER_ONLY, (Enrollment("fixture-owner", True, True, True),))
        self.evidence = Evidence("fixture-utterance",4,Verdict.MATCH,"fixture-owner",
                                 True,True,True,True)

    def send(self, turn, data, sequence, **overrides):
        kwargs=dict(sequence=sequence,session_epoch=4,utterance_id="fixture-utterance")
        kwargs.update(overrides)
        return turn.feed(data, **kwargs)

    def candidate(self, turn=None):
        turn = turn or Turn(self.context, playback_active=True)
        for i in range(START_FRAMES):
            result=self.send(turn,ACTIVE,i)
        self.assertEqual(result.phase, Phase.ACTIVITY)
        for i in range(START_FRAMES,START_FRAMES+END_FRAMES):
            result=self.send(turn,QUIET,i)
        self.assertEqual(result, Decision(Phase.AWAITING_VERIFIER,0,START_FRAMES-1))
        return turn

    def test_strict_pcm_activity_only(self):
        self.assertIs(classify_pcm_frame(QUIET),Activity.QUIET)
        self.assertIs(classify_pcm_frame(frame(200)),Activity.QUIET)
        self.assertIs(classify_pcm_frame(ACTIVE),Activity.ACTIVE)
        self.assertIs(classify_pcm_frame(frame(600)),Activity.ACTIVE)
        for data in (UNCERTAIN,frame(32767),pack("<h",-32768)*FRAME_SAMPLES):
            self.assertIs(classify_pcm_frame(data),Activity.UNCERTAIN)
        for data in (b"",ACTIVE[:-1],ACTIVE+b"\x00",bytearray(ACTIVE),None, "fixture"):
            with self.subTest(data_type=type(data)),self.assertRaises(ValueError):
                classify_pcm_frame(data)

    def test_activity_hysteresis_and_bounds_no_reply_or_playback_pause(self):
        turn=Turn(self.context,playback_active=True)
        sequence=[QUIET,ACTIVE,ACTIVE,UNCERTAIN,ACTIVE,ACTIVE,ACTIVE,QUIET,UNCERTAIN,
                  ACTIVE]+[QUIET]*END_FRAMES
        for i,data in enumerate(sequence):
            result=self.send(turn,data,i)
            self.assertFalse(result.pause_playback)
            self.assertFalse(result.draft_ready)
            if i<6:
                self.assertEqual(result.phase,Phase.LISTENING)
        self.assertEqual(result, Decision(Phase.AWAITING_VERIFIER,4,9))
        # Already completed: late PCM is ignored.
        self.assertEqual(self.send(turn,ACTIVE,len(sequence)),result)

    def test_verified_match_has_single_local_draft_event(self):
        turn=self.candidate()
        result=turn.finish(self.context,self.evidence)
        self.assertEqual(result,Decision(Phase.DRAFT_ONLY,0,START_FRAMES-1,True,True))
        self.assertEqual(turn.finish(self.context,self.evidence),Decision(Phase.DRAFT_ONLY,0,START_FRAMES-1))
        self.assertFalse(self.send(turn,ACTIVE,0).draft_ready)
        without_playback=self.candidate(Turn(self.context))
        self.assertEqual(without_playback.finish(self.context,self.evidence),
                         Decision(Phase.DRAFT_ONLY,0,START_FRAMES-1,False,True))

    def test_unknown_overlap_unverified_revoked_and_stale_fail_closed(self):
        cases=[
            (self.context,None),
            (self.context,replace(self.evidence,verdict=Verdict.UNKNOWN)),
            (self.context,replace(self.evidence,verdict=Verdict.AMBIGUOUS)),
            (self.context,replace(self.evidence,single_speaker=False)),
            (self.context,replace(self.evidence,quality_ok=False)),
            (self.context,replace(self.evidence,replay_check_passed=False)),
            (self.context,replace(self.evidence,calibrated_local_verifier=False)),
            (self.context,replace(self.evidence,session_epoch=5)),
            (self.context,replace(self.evidence,utterance_id="other")),
            (replace(self.context,explicit_listening=False),self.evidence),
            (replace(self.context,authenticated_session=False),self.evidence),
            (replace(self.context,session_epoch=5),self.evidence),
            (replace(self.context,mode=Mode.ALLOWED_PEOPLE),self.evidence),
            (replace(self.context,enrollments=(Enrollment("fixture-owner",False,True,True),)),self.evidence),
        ]
        for context,evidence in cases:
            with self.subTest(context=context,evidence=evidence):
                turn=self.candidate()
                self.assertEqual(turn.finish(context,evidence),Decision(Phase.STOPPED))
                self.assertEqual(turn.finish(self.context,self.evidence),Decision(Phase.STOPPED))

    def test_non_owner_and_explicit_allowed_guest(self):
        guest=Enrollment("guest-fixture",True,True,True)
        logged=replace(self.context,enrollments=self.context.enrollments+(guest,))
        evidence=replace(self.evidence,profile_id=guest.profile_id)
        turn=self.candidate(Turn(logged,playback_active=True))
        self.assertEqual(turn.finish(logged,evidence),Decision(Phase.STOPPED))
        logged=replace(logged,mode=Mode.ALLOWED_PEOPLE)
        turn=self.candidate(Turn(logged))
        self.assertTrue(turn.finish(logged,evidence).draft_ready)

    def test_capture_gates_bad_order_and_stale_pcm(self):
        for context in (replace(self.context,authenticated_session=False),
                        replace(self.context,explicit_listening=1),
                        replace(self.context,session_epoch=True),
                        replace(self.context,utterance_id=""),None):
            turn=Turn(context)
            self.assertEqual(self.send(turn,ACTIVE,0),Decision(Phase.STOPPED))
        turn=Turn(self.context)
        self.assertEqual(self.send(turn,ACTIVE,99,session_epoch=3),Decision(Phase.LISTENING))
        self.assertEqual(self.send(turn,ACTIVE,99,utterance_id="prior"),Decision(Phase.LISTENING))
        self.assertEqual(self.send(turn,ACTIVE,0),Decision(Phase.LISTENING))
        self.assertEqual(self.send(turn,ACTIVE,0),Decision(Phase.STOPPED))
        self.assertEqual(self.send(Turn(self.context),ACTIVE,1),Decision(Phase.STOPPED))
        self.assertEqual(self.send(Turn(self.context),b"invalid",0),Decision(Phase.STOPPED))

    def test_max_frames_requires_complete_candidate(self):
        for data in (QUIET,ACTIVE):
            turn=Turn(self.context,playback_active=True)
            for i in range(MAX_FRAMES):
                result=self.send(turn,data,i)
            self.assertEqual(result,Decision(Phase.STOPPED))
            self.assertEqual(turn.finish(self.context,self.evidence),Decision(Phase.STOPPED))

    def test_cancel_or_revoke_discards_pending_turn_and_late_results(self):
        turn=self.candidate()
        self.assertEqual(turn.cancel_playback(),Decision(Phase.STOPPED,pause_playback=True))
        self.assertEqual(turn.cancel_playback(),Decision(Phase.STOPPED))
        self.assertEqual(turn.finish(self.context,self.evidence),Decision(Phase.STOPPED))
        turn=self.candidate()
        self.assertEqual(turn.stop(),Decision(Phase.STOPPED))
        self.assertEqual(turn.finish(self.context,self.evidence),Decision(Phase.STOPPED))
