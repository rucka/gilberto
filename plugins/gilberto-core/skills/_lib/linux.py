"""Linux dispatch: a job is run by systemd (prepared user unit) or cron (prepared fragment); the prepared artifact decides."""
from . import cron, systemd


def backend(env, label):
    return next((m for m in (systemd, cron) if m.prepared(env, label)), None)


def activate(env, label, res=None):
    b = backend(env, label)
    return {"status": "skipped", "reason": "unit-missing"} if b is None else b.activate(env, label, res)


def reschedule(env, label, hour, minute):
    b = backend(env, label)
    return None if b is None else b.reschedule(env, label, hour, minute)
