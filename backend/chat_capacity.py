"""Bound the process-local authenticated chat lifecycle, not its financial cost."""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from threading import BoundedSemaphore, Event


MAX_ACTIVE_CHATS = 2


class ChatCapacityUnavailable(RuntimeError):
    pass


class ChatCapacity:
    """One bounded pool for admitted body readers and synchronous chat work.

    No executor submission without a reserved slot. Waiting for capacity is
    never an option. Other API endpoint worker pools are not affected.
    """
    def __init__(self, limit: int = MAX_ACTIVE_CHATS):
        if type(limit) is not int or not 1 <= limit <= MAX_ACTIVE_CHATS:
            raise ValueError("Invalid chat capacity")
        self._slots = BoundedSemaphore(limit)
        self._broken = Event()
        self._executor = ThreadPoolExecutor(max_workers=limit, thread_name_prefix="k01-chat")

    def try_acquire(self):
        if self._broken.is_set():
            raise ChatCapacityUnavailable("Chat executor unavailable")
        if not self._slots.acquire(blocking=False):
            return None
        if self._broken.is_set():
            self._slots.release()
            raise ChatCapacityUnavailable("Chat executor unavailable")
        return _ChatLease(self)

    def shutdown(self):
        """Stop the pool after work exits (used in isolated tests)."""
        self._executor.shutdown(wait=True, cancel_futures=True)


class _ChatLease:
    """Admission belongs to the async request until worker ownership transfers."""
    def __init__(self, owner: ChatCapacity):
        self._owner = owner
        self._owned = True

    def close(self):
        """Release only an unsubmitted reservation; idempotent on request exit."""
        if self._owned:
            self._owned = False
            self._owner._slots.release()

    def submit(self, function, *args):
        if not self._owned:
            raise RuntimeError("Chat reservation is unavailable")
        if self._owner._broken.is_set():
            raise ChatCapacityUnavailable("Chat executor unavailable")
        # A thread-start failure can occur after executor.submit enqueued a work
        # item. Gate it until successful submission transfers ownership; if
        # submit throws, forget the payload and disable new admission.
        ready = Event()
        payload = [copy_context(), function, args]

        def execute():
            ready.wait()
            if payload:
                context, function, arguments = payload.pop(0), payload.pop(0), payload.pop(0)
                return context.run(function, *arguments)
            return None

        try:
            future = self._owner._executor.submit(execute)
        except RuntimeError:
            payload.clear()
            self._owner._broken.set()
            ready.set()
            raise ChatCapacityUnavailable("Chat executor unavailable") from None
        self._owned = False
        # The concurrent.futures.Future is terminal only after the actual work
        # exits (or if cancelled before execution). Cancellation of its asyncio
        # wrapper cannot free a running thread's reservation early.
        future.add_done_callback(lambda _: self._owner._slots.release())
        ready.set()
        return future


CHAT_CAPACITY = ChatCapacity()
