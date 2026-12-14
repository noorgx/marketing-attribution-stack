import pytest

from attrib.app.collect import BatchTooLarge, Collector
from attrib.app.errors import RetryableError
from attrib.domain.enrich import RequestContext, Stream
from tests.factories import NOW_US, UA, MemoryQueue, raw_event

CTX = RequestContext("203.0.113.1", UA, NOW_US)


def test_accepts_valid_rejects_invalid_with_index():
    q = MemoryQueue()
    r = Collector(q).collect([raw_event(), raw_event(event_id="evt-00000002", name="9bad")], Stream("web"), CTX)
    assert r.accepted == 1 and r.rejected[0].index == 1 and "name" in r.rejected[0].reason
    assert q.events[0].traffic.source == "facebook"


def test_duplicates_dropped_within_and_across_requests():
    q = MemoryQueue()
    c = Collector(q)
    r1 = c.collect([raw_event(), raw_event()], Stream("web"), CTX)
    r2 = c.collect([raw_event()], Stream("web"), CTX)
    assert (r1.accepted, r1.duplicates, r2.accepted, r2.duplicates) == (1, 1, 0, 1)
    assert len(q.events) == 1


def test_same_id_on_other_stream_is_not_a_duplicate():
    c = Collector(MemoryQueue())
    assert c.collect([raw_event()], Stream("web"), CTX).accepted == 1
    assert c.collect([raw_event()], Stream("app"), CTX).accepted == 1


def test_failed_publish_does_not_remember_ids():
    q = MemoryQueue(fail=True)
    c = Collector(q)
    with pytest.raises(RetryableError):
        c.collect([raw_event()], Stream("web"), CTX)
    q.fail = False
    assert c.collect([raw_event()], Stream("web"), CTX).accepted == 1


def test_batch_limit():
    with pytest.raises(BatchTooLarge):
        Collector(MemoryQueue()).collect([raw_event(event_id=f"evt-{i:08d}") for i in range(26)], Stream("web"), CTX)
