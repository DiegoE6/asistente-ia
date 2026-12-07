"""Apagado ordenado del hilo de integraciones (fase 11), sin Postgres."""

import threading
from contextlib import contextmanager

import app.integrations.worker as worker_module
from app.config import Settings
from app.integrations.worker import IntegrationWorker, run_once


class CountingEvents:
    def __init__(self, conn: object) -> None:
        self.claims = 0

    def claim_next(self):
        self.claims += 1
        return None


def fake_run_once_env(monkeypatch):
    created: list[CountingEvents] = []
    delivered: list[bool] = []

    @contextmanager
    def fake_connect(*args, **kwargs):
        yield object()

    def events(conn):
        created.append(CountingEvents(conn))
        return created[-1]

    monkeypatch.setattr(worker_module, "connect", fake_connect)
    monkeypatch.setattr(worker_module, "EventRepository", events)
    for name in ("DraftRepository", "DeliveryRepository", "SourceRepository"):
        monkeypatch.setattr(worker_module, name, lambda conn: object())
    monkeypatch.setattr(worker_module, "process_due", lambda *a: delivered.append(True) or 1)
    return created, delivered


def test_run_once_skips_events_and_deliveries_when_stopping(monkeypatch):
    created, delivered = fake_run_once_env(monkeypatch)
    stop = threading.Event()
    stop.set()
    assert run_once(Settings(), None, stop=stop) == (0, 0)
    assert created[0].claims == 0
    assert delivered == []


def test_run_once_works_normally_without_stop(monkeypatch):
    created, delivered = fake_run_once_env(monkeypatch)
    assert run_once(Settings(), None) == (0, 1)
    assert created[0].claims == 1
    assert delivered == [True]


def test_stop_waits_for_the_event_in_progress(monkeypatch):
    started = threading.Event()
    finished: list[bool] = []

    def slow_run_once(settings, diagnose, stop=None):
        started.set()
        stop.wait(5)  # el "diagnóstico" en curso termina poco después de pedir el apagado
        finished.append(True)
        return 0, 0

    monkeypatch.setattr(worker_module, "run_once", slow_run_once)
    monkeypatch.setattr(worker_module, "default_diagnoser", lambda settings: None)
    worker = IntegrationWorker()
    worker.start(Settings(integraciones_apagado_s=5))
    assert started.wait(5)
    worker.stop()
    assert finished == [True]
