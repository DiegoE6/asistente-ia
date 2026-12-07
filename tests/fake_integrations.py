"""Fakes de la fase 10: eventos, entregas, API keys y un reloj que se adelanta a mano."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.integrations.api_keys import ApiKey, generate, hash_key
from app.integrations.deliveries import Delivery, DeliveryAttempt, SendResult
from app.integrations.events import AlarmEvent, StoredEvent


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.current = start or datetime(2026, 12, 7, 16, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **delta: float) -> None:
        self.current += timedelta(**delta)


class FakeEventRepository:
    def __init__(self) -> None:
        self.items: dict[UUID, StoredEvent] = {}
        self.ai_today_extra = 0  # para simular eventos con IA de antes (tope diario)

    def insert_if_new(self, event: AlarmEvent, cuerpo_sha256, fuente_id, trace_id):
        for stored in self.items.values():
            if stored.evento_id == event.evento_id:
                return stored, False
        stored = StoredEvent(
            id=uuid4(),
            evento_id=event.evento_id,
            cuerpo_sha256=cuerpo_sha256,
            equipo_codigo=event.equipo_codigo,
            codigo_alarma=event.codigo_alarma,
            severidad=event.severidad,
            ocurrio_en=event.ocurrio_en,
            lecturas=event.lecturas.as_dict(),
            fuente_id=fuente_id,
            estado="recibido",
            motivo=None,
            usa_ia=False,
            borrador_id=None,
            conversacion_id=None,
            costo_usd=0.0,
            trace_id=trace_id,
            recibido_en=datetime.now(UTC),
            procesado_en=None,
        )
        self.items[stored.id] = stored
        return stored, True

    def get(self, event_id: UUID) -> StoredEvent | None:
        return self.items.get(event_id)

    def list(self, estado=None, limit: int = 100) -> list[StoredEvent]:
        events = [e for e in self.items.values() if estado is None or e.estado == estado]
        return sorted(events, key=lambda e: e.recibido_en, reverse=True)[:limit]

    def _update(self, event_id: UUID, **changes) -> StoredEvent:
        event = self.items[event_id].model_copy(update=changes)
        self.items[event_id] = event
        return event

    def claim_next(self) -> StoredEvent | None:
        pending = sorted(
            (e for e in self.items.values() if e.estado == "recibido"), key=lambda e: e.recibido_en
        )
        return self._update(pending[0].id, estado="procesando") if pending else None

    def set_conversation(self, event_id: UUID, conversacion_id: UUID) -> None:
        self._update(event_id, conversacion_id=conversacion_id)

    def finish(self, event_id, estado, *, motivo=None, borrador_id=None, usa_ia=False,
               costo_usd=0.0) -> StoredEvent:  # fmt: skip
        return self._update(
            event_id,
            estado=estado,
            motivo=motivo,
            borrador_id=borrador_id,
            usa_ia=usa_ia,
            costo_usd=costo_usd,
            procesado_en=datetime.now(UTC),
        )

    def mark_interrupted(self) -> int:
        stuck = [e.id for e in self.items.values() if e.estado == "procesando"]
        for event_id in stuck:
            self._update(event_id, estado="error", motivo="Interrumpido")
        return len(stuck)

    def count_ai_today(self, timezone: str) -> int:
        return self.ai_today_extra + sum(1 for e in self.items.values() if e.usa_ia)


class FakeDeliveryRepository:
    def __init__(self, clock: FakeClock | None = None) -> None:
        self.clock = clock or FakeClock()
        self.items: dict[UUID, Delivery] = {}
        self.log: dict[UUID, list[DeliveryAttempt]] = {}

    def enqueue(self, *, borrador_id, evento_id, url, formato, payload, max_intentos) -> Delivery:
        delivery = Delivery(
            id=uuid4(),
            borrador_id=borrador_id,
            evento_id=evento_id,
            url=url,
            formato=formato,
            payload=payload,
            estado="pendiente",
            intentos=0,
            max_intentos=max_intentos,
            proximo_intento_en=self.clock(),
            ultimo_codigo=None,
            ultimo_error=None,
            creado_en=self.clock(),
            entregado_en=None,
        )
        self.items[delivery.id] = delivery
        self.log[delivery.id] = []
        return delivery

    def get(self, delivery_id: UUID) -> Delivery | None:
        return self.items.get(delivery_id)

    def list(self, estado=None, limit: int = 100) -> list[Delivery]:
        items = [d for d in self.items.values() if estado is None or d.estado == estado]
        return sorted(items, key=lambda d: d.creado_en, reverse=True)[:limit]

    def attempts(self, delivery_id: UUID) -> list[DeliveryAttempt]:
        return list(self.log.get(delivery_id, []))

    def due(self, now: datetime, limit: int = 20) -> list[Delivery]:
        due = [
            d
            for d in self.items.values()
            if d.estado == "pendiente" and d.proximo_intento_en <= now
        ]
        return sorted(due, key=lambda d: d.proximo_intento_en)[:limit]

    def record_attempt(self, delivery_id, *, intento, codigo, error, latencia_ms, estado,
                       proximo_intento_en, now) -> None:  # fmt: skip
        self.log[delivery_id].append(
            DeliveryAttempt(
                intento=intento, codigo=codigo, error=error, latencia_ms=latencia_ms, creado_en=now
            )
        )
        current = self.items[delivery_id]
        self.items[delivery_id] = current.model_copy(
            update={
                "intentos": intento,
                "estado": estado,
                "ultimo_codigo": codigo,
                "ultimo_error": error,
                "proximo_intento_en": proximo_intento_en,
                "entregado_en": now if estado == "entregada" else current.entregado_en,
            }
        )

    def retry(self, delivery_id: UUID, now: datetime) -> Delivery | None:
        delivery = self.items.get(delivery_id)
        if delivery is None or delivery.estado != "fallida":
            return None
        delivery = delivery.model_copy(
            update={"estado": "pendiente", "intentos": 0, "proximo_intento_en": now}
        )
        self.items[delivery_id] = delivery
        return delivery


class ScriptedSender:
    """Sender HTTP falso: responde los códigos del guion (None = sin conexión) y guarda lo que
    se mandó."""

    def __init__(self, *codes: int | None) -> None:
        self.codes = list(codes)
        self.calls: list[tuple[str, bytes, dict]] = []

    def __call__(self, url: str, body: bytes, headers: dict, timeout_s: float) -> SendResult:
        self.calls.append((url, body, headers))
        code = self.codes.pop(0) if self.codes else 200
        if code is None:
            return SendResult(codigo=None, error="Connection refused")
        return SendResult(codigo=code, error=None if 200 <= code < 300 else f"HTTP {code}")


class FakeKeys:
    """Llaves en memoria: guarda solo el hash, igual que la tabla."""

    def __init__(self) -> None:
        self.by_hash: dict[str, ApiKey] = {}

    def add(self, *permisos: str, revocada: bool = False) -> str:
        key, prefijo = generate()
        self.by_hash[hash_key(key)] = ApiKey(
            id=uuid4(),
            nombre="prueba",
            prefijo=prefijo,
            permisos=list(permisos),
            creada_en=datetime.now(UTC),
            ultimo_uso_en=None,
            revocada_en=datetime.now(UTC) if revocada else None,
        )
        return key

    def lookup(self, key: str) -> ApiKey | None:
        return self.by_hash.get(hash_key(key))
