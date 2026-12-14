from attrib.app.deliver import Outcome, destination_handler, warehouse_batch_handler, warehouse_handler
from attrib.app.errors import PermanentError, RetryableError
from tests.factories import MemoryDeliveries, MemoryDlq, MemorySink, enriched


class FakeDest:
    name = "ga4"

    def __init__(self, error: Exception | None = None, wants: bool = True) -> None:
        self.sent: list[str] = []
        self.error = error
        self._wants = wants

    def wants(self, event):
        return self._wants

    def send(self, event):
        if self.error:
            raise self.error
        self.sent.append(event.event_id)


def body(**over):
    return enriched(**over).model_dump_json().encode()


def test_sends_once_per_event_id():
    dest, log, dlq = FakeDest(), MemoryDeliveries(), MemoryDlq()
    h = destination_handler(dest, log, dlq)
    assert h(body()).outcome is Outcome.DONE
    assert h(body()).outcome is Outcome.SKIPPED
    assert dest.sent == ["evt-00000001"]


def test_not_wanted_is_skipped_without_claim():
    log = MemoryDeliveries()
    assert destination_handler(FakeDest(wants=False), log, MemoryDlq())(body()).outcome is Outcome.SKIPPED
    assert log.state == {}


def test_retryable_releases_claim():
    log = MemoryDeliveries()
    h = destination_handler(FakeDest(RetryableError("503")), log, MemoryDlq())
    assert h(body()).outcome is Outcome.RETRY
    assert log.state == {}


def test_permanent_goes_to_dlq():
    dlq = MemoryDlq()
    r = destination_handler(FakeDest(PermanentError("400")), MemoryDeliveries(), dlq)(body())
    assert r.outcome is Outcome.DEAD and dlq.items[0][0] == "ga4"


def test_garbage_message_goes_to_dlq():
    dlq = MemoryDlq()
    assert destination_handler(FakeDest(), MemoryDeliveries(), dlq)(b"{not json").outcome is Outcome.DEAD
    assert warehouse_handler(MemorySink(), dlq)(b"").outcome is Outcome.DEAD
    assert len(dlq.items) == 2


def test_warehouse_writes_ga4_row():
    sink = MemorySink()
    assert warehouse_handler(sink, MemoryDlq())(body()).outcome is Outcome.DONE
    assert sink.rows[0]["event_name"] == "page_view"


def test_warehouse_retry_on_sink_outage():
    assert warehouse_handler(MemorySink(RetryableError("x")), MemoryDlq())(body()).outcome is Outcome.RETRY


def test_batch_handler_mixes_good_and_bad():
    sink, dlq = MemorySink(), MemoryDlq()
    results = warehouse_batch_handler(sink, dlq)([body(), b"bad", body(event_id="evt-00000002")])
    assert [r.outcome for r in results] == [Outcome.DONE, Outcome.DEAD, Outcome.DONE]
    assert len(sink.rows) == 2


def test_warehouse_skips_events_without_analytics_consent():
    sink = MemorySink()
    denied = body(consent={"analytics_storage": "denied"})
    assert warehouse_handler(sink, MemoryDlq())(denied).outcome is Outcome.SKIPPED
    assert [r.outcome for r in warehouse_batch_handler(sink, MemoryDlq())([denied, body()])] == [
        Outcome.SKIPPED,
        Outcome.DONE,
    ]
    assert len(sink.rows) == 1
