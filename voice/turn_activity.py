"""Local, bounded turn prototype with no capture, storage, network or identity inference.

Only trusted local callers may supply a Context, frame sequence or Evidence.
Amplitude is not speech recognition, speaker count, overlap detection or liveness.
A completed activity candidate is not permission to transmit audio or reply.
"""
from dataclasses import dataclass
from enum import Enum
from struct import iter_unpack

from .speaker_gate import Context, Evidence, Route, route

FRAME_SAMPLES = 320  # 20 ms at 16 kHz, signed 16-bit mono PCM LE
FRAME_BYTES = FRAME_SAMPLES * 2
MAX_FRAMES = 1500   # at most 30 s of supplied frame data in one explicit turn
START_FRAMES = 3    # 60 ms consecutive above-threshold energy
END_FRAMES = 10     # 200 ms consecutive below-threshold energy


class Activity(Enum):
    QUIET = "quiet"
    ACTIVE = "active"
    UNCERTAIN = "uncertain"


def classify_pcm_frame(frame: bytes) -> Activity:
    """Fixed synthetic-fixture threshold, uncalibrated; not an actual VAD."""
    if type(frame) is not bytes or len(frame) != FRAME_BYTES:
        raise ValueError("Expected one 20 ms PCM frame")
    squares = clipped = 0
    for value, in iter_unpack("<h", frame):
        squares += value * value
        clipped += abs(value) >= 32760
    # Clipping and threshold transition are uncertain, never identity evidence.
    if clipped * 10 >= FRAME_SAMPLES:
        return Activity.UNCERTAIN
    if squares <= 200 ** 2 * FRAME_SAMPLES:
        return Activity.QUIET
    if squares >= 600 ** 2 * FRAME_SAMPLES:
        return Activity.ACTIVE
    return Activity.UNCERTAIN


class Phase(Enum):
    STOPPED = "stopped"
    LISTENING = "listening"
    ACTIVITY = "activity"
    AWAITING_VERIFIER = "awaiting_verifier"
    DRAFT_ONLY = "draft_only"


@dataclass(frozen=True)
class Decision:
    phase: Phase
    # Exact indices in supplied synthetic frame timeline; no PCM retained.
    start_frame: int | None = None
    end_frame: int | None = None  # inclusive, excludes closing quiet tail
    pause_playback: bool = False  # suggestion only; caller decides local playback
    draft_ready: bool = False  # one-shot local review event, not an external action


class Turn:
    """One explicit, epoch/utterance-bound turn, not continuous listening.

    Capture is caller-owned. Never holds PCM bytes, never performs I/O,
    never creates an audio artifact, never authorizes chat, login or tools.
    """
    def __init__(self, context: Context, *, playback_active: bool = False):
        self._context = context
        self._playback = playback_active is True
        self._next_frame = 0
        self._above = self._below = 0
        self._start = self._last_active = None
        self._phase = Phase.STOPPED
        if (isinstance(context, Context) and context.authenticated_session is True
                and context.explicit_listening is True
                and type(context.session_epoch) is int and context.session_epoch >= 0
                and isinstance(context.utterance_id, str)
                and 1 <= len(context.utterance_id) <= 128
                and type(playback_active) is bool):
            self._phase = Phase.LISTENING

    def _decision(self, *, pause=False, ready=False):
        if self._phase in (Phase.AWAITING_VERIFIER, Phase.DRAFT_ONLY):
            return Decision(self._phase, self._start, self._last_active, pause, ready)
        return Decision(self._phase, pause_playback=pause)

    def stop(self) -> Decision:
        """Explicit stop/revoke/logout/hidden or local playback interruption."""
        self._phase = Phase.STOPPED
        self._start = self._last_active = None
        self._above = self._below = 0
        self._playback = False
        return self._decision()

    def cancel_playback(self) -> Decision:
        """Explicit authenticated UI action only, not a detected voice match."""
        pause = self._playback and self._phase is not Phase.STOPPED
        self.stop()
        return self._decision(pause=pause)

    def _bound(self, epoch, utterance):
        return (isinstance(self._context, Context) and type(epoch) is int
                and epoch == self._context.session_epoch
                and isinstance(utterance, str) and utterance == self._context.utterance_id)

    def feed(self, frame: bytes, *, sequence: int, session_epoch: int, utterance_id: str) -> Decision:
        if self._phase not in (Phase.LISTENING, Phase.ACTIVITY):
            return self._decision()
        # Stale/late capture frames never affect a newer turn.
        if not self._bound(session_epoch, utterance_id):
            return self._decision()
        if type(sequence) is not int or sequence != self._next_frame:
            return self.stop()  # gap, duplicate or reordered metadata is not a valid candidate
        try:
            activity = classify_pcm_frame(frame)
        except ValueError:
            return self.stop()
        self._next_frame += 1
        if self._phase is Phase.LISTENING:
            self._above = self._above + 1 if activity is Activity.ACTIVE else 0
            if self._above == START_FRAMES:
                self._start = sequence - START_FRAMES + 1
                self._last_active = sequence
                self._phase = Phase.ACTIVITY
        else:
            if activity is Activity.ACTIVE:
                self._last_active = sequence
            self._below = self._below + 1 if activity is Activity.QUIET else 0
            if self._below == END_FRAMES:
                self._phase = Phase.AWAITING_VERIFIER
        if self._next_frame >= MAX_FRAMES and self._phase is not Phase.AWAITING_VERIFIER:
            return self.stop()  # truncated/no completed segment: do not infer a turn
        return self._decision()

    def finish(self, current: Context, evidence: Evidence | None) -> Decision:
        """Consume once; authoritative current context can revoke old consent.

        Even a trusted match only offers a local review draft, and optional
        local playback pause. It does not itself call STT, CORE or tools.
        """
        if self._phase is not Phase.AWAITING_VERIFIER:
            return self._decision()
        if (not isinstance(current, Context)
                or not self._bound(current.session_epoch, current.utterance_id)
                or current.owner_profile_id != self._context.owner_profile_id
                or current.mode is not self._context.mode
                or route(self._context, evidence) is not Route.DRAFT_ONLY
                or route(current, evidence) is not Route.DRAFT_ONLY):
            return self.stop()
        self._phase = Phase.DRAFT_ONLY
        pause = self._playback
        self._playback = False
        return self._decision(pause=pause, ready=True)
