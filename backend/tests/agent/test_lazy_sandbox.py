import threading
import time
from contextlib import contextmanager

import pytest

from capri.core.agent.context import AgentContext, agent_context
from capri.core.agent.tools.sandbox import SandboxClosedError, ensure_sandbox


class Provider:
    instructions = ""

    def __init__(self, fail_times=0, delay=0.0, discard_error=None):
        self.created, self.stopped, self.discarded = [], [], []
        self._discard_error = discard_error
        self._fail_times, self._delay = fail_times, delay

    def create(self, id):
        time.sleep(self._delay)
        self.created.append(id)
        if len(self.created) <= self._fail_times:
            raise RuntimeError("VM failed to start")

    def stop(self, id):
        self.stopped.append(id)

    def discard(self, id):
        if self._discard_error:
            raise self._discard_error
        self.discarded.append(id)

    def run_command(self, id, command, secrets=()):
        raise AssertionError("not used")


@contextmanager
def context_for(provider):
    """A task's, which keeps its stopped VM"""
    with agent_context("id", "", None, provider) as context:  # ty: ignore[invalid-argument-type]
        context.retain_sandbox = True
        yield context


def test_parallel_calls_create_one_sandbox():
    provider = Provider(delay=0.05)
    with context_for(provider) as context:
        threads = [
            threading.Thread(target=ensure_sandbox, args=(context,)) for _ in range(8)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert provider.created == ["id"]
    assert provider.stopped == ["id"]


def test_a_failed_start_is_cleaned_up_and_can_be_retried():
    provider = Provider(fail_times=1)
    with context_for(provider) as context:
        with pytest.raises(RuntimeError, match="VM failed to start"):
            ensure_sandbox(context)
        ensure_sandbox(context)
        ensure_sandbox(context)
    assert provider.created == ["id", "id"]
    assert provider.stopped == ["id"]


def test_no_sandbox_is_created_after_cleanup_starts():
    provider = Provider()
    with context_for(provider) as context:
        pass
    with pytest.raises(SandboxClosedError):
        ensure_sandbox(context)
    assert provider.created == []
    assert provider.stopped == []


def test_cleanup_waits_for_a_sandbox_that_is_starting():
    provider = Provider(delay=0.2)
    started = threading.Event()

    def start(context):
        started.set()
        ensure_sandbox(context)

    with context_for(provider) as context:
        thread = threading.Thread(target=start, args=(context,))
        thread.start()
        started.wait()
        time.sleep(0.05)
    thread.join()
    assert provider.created == ["id"]
    assert provider.stopped == ["id"]


def closed(provider, retain: bool, created: bool = True) -> Provider:
    context = AgentContext("id", "", None, provider)  # ty: ignore[invalid-argument-type]
    context.retain_sandbox = retain
    context.sandbox_created = created
    context.close()
    return provider


def test_a_tasks_sandbox_is_stopped_and_kept():
    # So the run can be retried with its files still there
    provider = closed(Provider(), retain=True)
    assert (provider.stopped, provider.discarded) == (["id"], [])


def test_a_chats_sandbox_is_deleted():
    # A chat reuses its id for the next reply
    provider = closed(Provider(), retain=False)
    assert (provider.stopped, provider.discarded) == ([], ["id"])


def test_a_sandbox_that_cannot_be_deleted_is_stopped():
    provider = closed(Provider(discard_error=RuntimeError("stuck")), retain=False)
    assert provider.stopped == ["id"]


@pytest.mark.parametrize("retain", [True, False])
def test_close_without_a_sandbox_does_nothing(retain):
    provider = closed(Provider(), retain=retain, created=False)
    assert (provider.stopped, provider.discarded) == ([], [])
