"""Delivery log on Firestore for production. Docs expire through a TTL policy on expire_at."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from google.api_core import exceptions as gexc
from google.cloud import firestore

from attrib.app.errors import RetryableError


class FirestoreDeliveryLog:
    def __init__(
        self,
        client: firestore.Client,
        collection: str = "deliveries",
        claim_ttl: timedelta = timedelta(minutes=5),
        keep_for: timedelta = timedelta(days=3),
    ) -> None:
        self._db = client
        self._col = client.collection(collection)
        self._claim_ttl = claim_ttl
        self._keep = keep_for

    def _ref(self, destination: str, event_id: str) -> firestore.DocumentReference:
        return self._col.document(f"{destination}__{event_id}")

    def claim(self, destination: str, event_id: str) -> bool:
        ref = self._ref(destination, event_id)
        now = datetime.now(UTC)
        doc = {"state": "claimed", "updated_at": now, "expire_at": now + self._keep}
        try:
            ref.create(doc)
            return True
        except gexc.Conflict:
            pass
        except gexc.GoogleAPICallError as exc:
            raise RetryableError(f"firestore: {type(exc).__name__}") from exc

        @firestore.transactional
        def take_over(tx: firestore.Transaction) -> bool:
            snap = ref.get(transaction=tx)
            data = snap.to_dict() or {}
            if data.get("state") == "sent":
                return False
            updated = data.get("updated_at")
            if updated is not None and now - updated < self._claim_ttl:
                return False
            tx.set(ref, doc)
            return True

        try:
            return bool(take_over(self._db.transaction()))
        except gexc.GoogleAPICallError as exc:
            raise RetryableError(f"firestore: {type(exc).__name__}") from exc

    def mark_sent(self, destination: str, event_id: str) -> None:
        now = datetime.now(UTC)
        self._ref(destination, event_id).set({"state": "sent", "updated_at": now, "expire_at": now + self._keep})

    def release(self, destination: str, event_id: str) -> None:
        self._ref(destination, event_id).delete()
