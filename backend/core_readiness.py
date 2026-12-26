"""Owner-only local cost/consent readiness metadata; never provider billing."""
from threading import BoundedSemaphore
from . import config, core_budget, core_limits
from .providers import is_literal_loopback, YANDEX_PROVIDER_MODES

_slots = BoundedSemaphore(1)


class ReadinessUnavailable(Exception):
    pass


def describe_readiness():
    """Read-only; no provider requests, reservation, account/secret/path output."""
    if not _slots.acquire(blocking=False):
        raise ReadinessUnavailable("CORE readiness unavailable")
    try:
        mode = config.AI_PROVIDER
        if mode not in ("openai_compatible", *YANDEX_PROVIDER_MODES):
            mode = "unknown"
        # This is a local config check only (same method as existing /health).
        # A selected ledger is independently observed even before model
        # activation, but disabled/default ledger selection performs no I/O.
        durable = core_budget.observe_selected_budget()
        configured = config.ai_is_configured()
        transport = ("literal_loopback" if configured is True and mode == "openai_compatible"
                     and is_literal_loopback(config.AI_BASE_URL) else
                     "remote" if configured is True else "unverified")
        limiter = core_limits.REMOTE_LIMITER
        process = (limiter.observation() if limiter is not None else
                   {"available":False,"max_attempts":None,"attempts_remaining":None,
                    "window_seconds":None,"max_concurrency":None,"in_flight":None})
        return {
            "provider_configured":configured is True,
            "provider_mode":mode,
            "transport":transport,
            "consent_flags":{
                "generic_remote_data":config.AI_OPENAI_ALLOW_REMOTE is True,
                "generic_possible_charges":config.AI_OPENAI_ALLOW_PAYG is True,
                "generic_saved_memory":config.AI_OPENAI_FORWARD_MEMORY is True,
                "yandex_payg":config.AI_YANDEX_ALLOW_PAYG is True,
                "yandex_saved_memory":config.AI_YANDEX_FORWARD_MEMORY is True,
            },
            "process_attempt_limit":process,
            "durable_attempt_limit":durable,
            "provider_billing_verified":False,
            "currency_cap_verified":False,
            "provider_connectivity_verified":False,
        }
    except (core_budget.BudgetUnavailable, OSError, ValueError, RuntimeError):
        raise ReadinessUnavailable("CORE readiness unavailable") from None
    finally:
        _slots.release()
