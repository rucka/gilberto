#!/usr/bin/env python3
"""gilberto-process-vault-backup: configure, run, status, list, restore, schedule, unschedule. Deterministic; no model call at run time."""
import datetime
import glob
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from _lib import atomic_write, backup, backup_config, backup_repair_plan, backup_schedule, integrations, result, vault_io  # noqa: E402
from _lib.connector import ConnectorError  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

DIR = "gilberto-backup"
PROBE = ".probe"


def _version_key(path):
    """Newest first by numeric version parts (1.10 > 1.9), ties by path."""
    return [int(n) for n in re.findall(r"\d+", path)], path


def _connector_file(kind, env):
    """transport.py of connector-<kind>: explicit dir, the monorepo sibling, then installed plugins."""
    rel = os.path.join("skills", f"utility-{kind}-backup", "transport.py")
    home = env.get("HOME", os.path.expanduser("~"))
    for base, pattern in (
        (env.get("GILBERTO_CONNECTORS_DIR"), os.path.join("*", rel)),
        (os.path.join(HERE, "..", "..", ".."), os.path.join(f"connector-{kind}", rel)),
        (os.path.join(home, ".claude", "plugins"), os.path.join("**", f"connector-{kind}", "**", rel)),
    ):
        hit = base and glob.glob(os.path.join(base, pattern), recursive=True)
        if hit:
            return max(hit, key=_version_key)
    raise ConnectorError("provider", reason=f"install the connector-{kind} plugin to back up to {kind}")


def transport_for(dest, env):
    if dest["kind"] == "local":
        return backup.LocalTransport(os.path.join(os.path.realpath(dest["target"]), DIR))  # the owner's folder may be a link (~/Dropbox); the dir inside may not
    spec = importlib.util.spec_from_file_location(f"backup_transport_{dest['kind']}", _connector_file(dest["kind"], env))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    profile, _, folder = dest["target"].partition("/")
    transport = mod.make(profile, env, folder) if folder else mod.make(profile, env)
    # A filesystem sync-folder acknowledgement is not a provider acknowledgement.
    # Custom adapters must expressly implement remote verification, not merely
    # reuse the local transport under a cloud destination label.
    if isinstance(transport, backup.LocalTransport) or getattr(transport, "verification_scope", None) != "remote":
        raise MechanicError("BACKUP_SCOPE_UNVERIFIED", destination=dest.get("name", dest["kind"]),
                            reason="cloud backup requires a remote-verifying provider adapter; use kind local for a sync folder")
    return transport


def probe(transport):
    """Write probe: put then read back; leaves one tiny fixed object, never deletes."""
    payload = b"gilberto-backup-probe"
    transport.put(PROBE, payload)
    if transport.get(PROBE) != payload:
        raise ConnectorError("provider", reason="write probe read back different bytes")


def _state_path(root):
    return os.path.join(root, backup.STATE_NAME)


def _state(root):
    try:
        with open(_state_path(root), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _record(root, name, entry, verified=None):
    state = _state(root)
    if verified is not None:
        state.setdefault("_verified", {})[name] = verified
    state[name] = {**entry, "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    atomic_write.atomic_write(_state_path(root), json.dumps(state, indent=1, sort_keys=True) + "\n")


def _root(args, env):
    return vault_io.vault_root({"GILBERTO_ROOT": args.root or env.get("GILBERTO_ROOT")})


def _parser():
    p = result.ArgParser(prog="gilberto-process-vault-backup")
    common = result.ArgParser(add_help=False)
    common.add_argument("--root")
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=result.ArgParser)
    sub.add_parser = lambda name, _add=sub.add_parser: _add(name, parents=[common])
    c = sub.add_parser("configure")
    c.add_argument("--kind", required=True)
    c.add_argument("--target", required=True, help="folder for local, profile name for providers")
    c.add_argument("--folder", help="provider folder for this destination (default gilberto-backup)")
    c.add_argument("--name")
    r = sub.add_parser("run")
    r.add_argument("--destination", action="append")
    r.add_argument("--baseline", help="write a new private inventory outside the vault")
    storage = r.add_mutually_exclusive_group()
    storage.add_argument("--packed", dest="packed", action="store_true", default=None,
                         help="use version 2 packed snapshots (default for Internxt)")
    storage.add_argument("--legacy-objects", dest="packed", action="store_false",
                         help="write version 1 snapshots for compatibility with older clients")
    r.add_argument("--include-sensitive", action="store_true")
    r.add_argument("--unattended", action="store_true")
    sub.add_parser("status")
    v = sub.add_parser("verify")
    v.add_argument("--destination")
    v.add_argument("--snapshot", required=True)
    v.add_argument("--baseline", help="require exact remote agreement with this private inventory")
    v.add_argument("--full", action="store_true", help="download and hash every referenced object")
    repair = sub.add_parser("repair")
    repair.add_argument("--destination", required=True)
    repair.add_argument("--snapshot", required=True)
    repair.add_argument("--from-local", required=True, help="local store containing the exact same manifest")
    repair.add_argument("--max-objects", type=int, default=10)
    repair.add_argument("--confirm", action="store_true")
    repair.add_argument("--single-writer", action="store_true", help="confirm no concurrent provider writes or sync")
    repair.add_argument("--include-sensitive", action="store_true")
    repair.add_argument("--resume-plan", action="store_true", help="reuse private local inventory hints")
    repair.add_argument("--refresh-plan", action="store_true", help="rebuild existing hints from a fresh inventory")
    repair.add_argument("--seed-hints", help="absolute local file with one independently obtained digest per line")
    ls = sub.add_parser("list")
    ls.add_argument("--destination", action="append")
    rs = sub.add_parser("restore")
    rs.add_argument("--destination")
    rs.add_argument("--kind")
    rs.add_argument("--target")
    rs.add_argument("--snapshot")
    rs.add_argument("--baseline", help="compare an isolated restore with this private inventory and the source")
    rs.add_argument("--plan-token")
    rs.add_argument("--into")
    rs.add_argument("--vault-id")
    rs.add_argument("--confirm", action="store_true")
    rec = sub.add_parser("recover")
    rec.add_argument("--into")
    rec.add_argument("--confirm", action="store_true")
    s = sub.add_parser("schedule")
    s.add_argument("--time", required=True)
    s.add_argument("--opt-in", action="append", default=[], help="enable scheduled writes for this cloud destination")
    sub.add_parser("unschedule")
    return p


def _configure(args, env):
    root = _root(args, env)
    kind = args.kind
    backup_config.reject_secret(args.name, kind=kind)
    name = args.name or (kind if kind != "local" else "local-" + (os.path.basename(args.target.rstrip("/\\")).lower() or "folder"))
    name = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
    target = f"{args.target}/{args.folder}" if args.folder and kind != "local" else args.target
    dest = backup_config.check_destination({"name": name, "kind": kind, "target": target})
    transport = transport_for(dest, env)
    probe(transport)
    cfg = backup_config.add(root, dest)
    return [backup_config.REL], [], {"destination": dest["name"], "vault_id": cfg["vault_id"], "verification_scope": transport.verification_scope}


def _run_one(root, cfg, dest, env, args):
    name = dest["name"]
    if args.unattended and dest["kind"] in backup_config.CLOUD and not dest["auto_write"]:
        g = integrations.guard_write(root, dest["kind"], dest["target"], "write", "backup", True, summary=f"scheduled backup to {name} needs auto_write: [backup]")
        return {"destination": name, "status": "skipped", "reason": "scheduled writes not enabled", "decision": g["decision"]}
    verified = (_state(root).get("_verified") or {}).get(name)
    verified = dict(verified) if isinstance(verified, dict) else {}
    try:
        transport = transport_for(dest, env)
        packed = dest["kind"] == "internxt" if args.packed is None else args.packed
        out = backup.run(root, transport, cfg["vault_id"], include_sensitive=args.include_sensitive,
                         verified=verified, baseline=args.baseline, packed=packed)
    except MechanicError as e:
        if e.code == "BACKUP_LOCKED":  # another run is in progress: nothing failed, nothing to record
            return {"destination": name, "status": "skipped", "reason": "another backup is running"}
        _record(root, name, {"status": "error", "error": e.code}, verified)
        if args.baseline is not None:
            raise MechanicError("BACKUP_FAILED", cause=e.code) from None
        return {"destination": name, "status": "error", **e.as_dict()}
    scope = transport.verification_scope
    _record(root, name, {"status": "ok", "snapshot": out["snapshot"], "verification_scope": scope}, verified)
    return {"destination": name, "status": "ok", "verification_scope": scope, **out}


def _destinations(cfg, names, baseline):
    dests = backup_config.pick(cfg, names)
    if baseline is not None and len(dests) != 1:
        raise MechanicError("INVALID_ARGS", detail="--baseline requires one destination")
    return dests


def _run(args, env):
    root = _root(args, env)
    if args.unattended:
        env = {**env, "GILBERTO_UNATTENDED": "1"}
    cfg = backup_config.load(root)
    results = [_run_one(root, cfg, d, env, args) for d in _destinations(cfg, args.destination, args.baseline)]
    failed = [r for r in results if r["status"] == "error"]
    if failed:
        raise MechanicError("BACKUP_FAILED", results=results)
    ok = [r["snapshot"] for r in results if r["status"] == "ok"]
    return ok, [r["destination"] for r in results if r["status"] == "skipped"], {"results": results}


def _snapshots(dest, cfg, env):
    try:
        transport = transport_for(dest, env)
        names = sorted(s["name"] for s in backup.list_snapshots(transport, cfg["vault_id"]))
        return {"count": len(names), "latest": names[-1] if names else None, "names": names, "verification_scope": transport.verification_scope}
    except MechanicError as e:
        return {"error": e.as_dict()}


def _status(args, env):
    root = _root(args, env)
    cfg = backup_config.load(root)
    state = _state(root)
    def last(d):
        entry = state.get(d["name"])
        if isinstance(entry, dict) and entry.get("status") == "ok" and "verification_scope" not in entry:
            # Old success records do not prove whether a cloud adapter was local.
            return {**entry, "status": "unverified", "verification_scope": "unknown"}
        return entry

    dests = [{**d, "last": last(d), "snapshots": {k: v for k, v in _snapshots(d, cfg, env).items() if k != "names"}} for d in cfg["destinations"]]
    return [], [], {"vault_id": cfg["vault_id"], "cadence": cfg["cadence"], "destinations": dests}


def _list(args, env):
    root = _root(args, env)
    cfg = backup_config.load(root)
    return [], [], {"destinations": [{"name": d["name"], **_snapshots(d, cfg, env)} for d in backup_config.pick(cfg, args.destination)]}


def _verify(args, env):
    root = _root(args, env)
    cfg = backup_config.load(root)
    results = []
    for dest in _destinations(cfg, [args.destination] if args.destination else None, args.baseline):
        transport = None
        try:
            transport = transport_for(dest, env)
            coverage = backup.verify_snapshot(transport, cfg["vault_id"], args.snapshot, full=args.full,
                                              baseline=args.baseline)
        except MechanicError as e:
            if args.baseline is not None:
                raise MechanicError(e.code) from None
            if transport is None:
                raise
            raise MechanicError(e.code, **e.extra, destination=dest["name"],
                                verification_scope=transport.verification_scope) from None
        results.append({"destination": dest["name"], "verification_scope": transport.verification_scope, **coverage})
    return [], [], {"results": results}


def _repair(args, env):
    if (args.refresh_plan or args.seed_hints is not None) and not args.resume_plan:
        raise MechanicError("INVALID_ARGS", detail="--refresh-plan or --seed-hints requires --resume-plan")
    if not args.confirm or not args.single_writer:
        raise MechanicError("INVALID_ARGS", detail="repair requires --confirm and --single-writer (no concurrent sync or provider writes)")
    if not os.path.isabs(args.from_local) or not 1 <= args.max_objects <= 100:
        raise MechanicError("INVALID_ARGS", detail="repair requires an absolute --from-local and --max-objects 1–100")
    root = _root(args, env)
    cfg = backup_config.load(root)
    dest = backup_config.pick(cfg, [args.destination])[0]
    if dest["kind"] not in backup_config.CLOUD:
        raise MechanicError("BACKUP_SCOPE_UNVERIFIED", reason="repair destination must be a remote provider")
    with backup.lock(root):
        transport = transport_for(dest, env)
        source = backup.LocalTransport(args.from_local)
        plan = None
        if args.resume_plan:
            home = env.get("HOME") or env.get("USERPROFILE") or os.path.expanduser("~")
            plan = backup_repair_plan.RepairPlan(home=home, root=root, source=source.base,
                                                 destination=dest, vault_id=cfg["vault_id"],
                                                 snapshot=args.snapshot, refresh=args.refresh_plan, seed_hints=args.seed_hints)
        result = backup.repair_missing(transport, source, cfg["vault_id"], args.snapshot,
                                       limit=args.max_objects, include_sensitive=args.include_sensitive, plan=plan)
    return [], [], {"status": "repair-batch", "destination": dest["name"], "verification_scope": "remote", **result}


def _restore(args, env):
    root = args.root or env.get("GILBERTO_ROOT")
    if args.baseline is not None and not (args.snapshot and args.into):
        raise MechanicError("INVALID_ARGS", detail="--baseline requires --snapshot and --into")
    source = _root(args, env) if args.baseline is not None else None
    target = os.path.abspath(args.into or root or "")
    if not (args.into or root):
        raise MechanicError("INVALID_ARGS", detail="set GILBERTO_ROOT, --root or --into")
    if args.confirm and (not args.snapshot or not args.plan_token):
        raise MechanicError("INVALID_ARGS", detail="--confirm needs --snapshot and --plan-token from the preview")
    vault_id = args.vault_id
    if args.kind:
        dest = backup_config.check_destination({"name": "adhoc", "kind": args.kind, "target": args.target or ""})
    else:
        cfg = backup_config.load(vault_io.vault_root({"GILBERTO_ROOT": root}))
        dest = _destinations(cfg, [args.destination] if args.destination else None, args.baseline)[0]
        vault_id = vault_id or cfg["vault_id"]
    transport = transport_for(dest, env)
    if not vault_id:
        ids = backup.vault_ids(transport)
        if len(ids) != 1:
            raise MechanicError("VAULT_ID_REQUIRED", found=ids, reason="pass --vault-id")
        vault_id = ids[0]
    name = args.snapshot or backup.latest(transport, vault_id)
    if not name:
        raise MechanicError("NO_SNAPSHOT", vault_id=vault_id)
    paths = lambda items: [f["path"] for f in items]
    if not args.confirm:
        p = backup.plan_restore(transport, vault_id, name, target, baseline=args.baseline, source=source)
        token = backup.restore_plan_token(transport, vault_id, name, target, p)
        if args.baseline is not None:
            return [], [], {"status": "preview", "snapshot": name, "plan_token": token, "files": len(p["new"]),
                            "logical_bytes": sum(f["size"] for f in p["new"]), "verification_scope": "remote"}
        return [], [], {
            "status": "preview", "snapshot": name, "plan_token": token, "target": target, "vault_id": vault_id, "created": p["created"],
            "new": paths(p["new"]), "overwrite": paths(p["overwrite"]), "unchanged": paths(p["unchanged"]),
            "local_only": p["local_only"], "excluded": p["excluded"], "note": f"nothing written; rerun with --snapshot {name} --plan-token {token} --confirm to apply",
        }
    r = backup.apply_restore(transport, vault_id, name, target, expected_plan=args.plan_token,
                             baseline=args.baseline, source=source)
    if args.baseline is not None:
        return [], [], {"status": "restored", "verification_scope": "remote", **r}
    return r["restored"] + r["overwritten"], [], {"status": "restored", **{k: v for k, v in r.items() if k not in ("restored",)}, "target": target}


def _recover(args, env):
    root = args.into or args.root or env.get("GILBERTO_ROOT")
    if not root or not args.confirm:
        raise MechanicError("INVALID_ARGS", detail="recover requires --into or --root and --confirm")
    target = os.path.abspath(root)
    if not os.path.lexists(backup._journal_path(target)):
        raise MechanicError("RESTORE_RECOVERY_NOT_FOUND", target=target)
    backup.recover_restore(target)
    return [], [], {"status": "recovered", "target": target}


def _schedule(args, env):
    root = _root(args, env)
    hour, minute = backup_schedule.parse_time(args.time)
    cfg = backup_config.load(root)
    dests = backup_config.pick(cfg)
    unknown = [n for n in args.opt_in if n not in {d["name"] for d in dests}]
    if unknown:
        raise MechanicError("INVALID_DESTINATION", reason="unknown destination", name=unknown)
    for d in dests:
        d["auto_write"] = d["auto_write"] or (d["name"] in args.opt_in and d["kind"] in backup_config.CLOUD)
    missing = [d["name"] for d in dests if d["kind"] in backup_config.CLOUD and not d["auto_write"]]
    if missing:
        raise MechanicError("AUTO_WRITE_REQUIRED", destinations=missing, reason="scheduled cloud writes need the owner's opt-in: auto_write: [backup]; rerun with --opt-in <name>")
    job = backup_schedule.install(env, backup_schedule.command(__file__, root, env), hour, minute)
    cfg["cadence"] = f"daily {hour:02d}:{minute:02d}"
    backup_config.save(root, cfg)
    return [backup_config.REL], [], {"job": job}


def _unschedule(args, env):
    root = _root(args, env)
    job = backup_schedule.remove(env)
    cfg = backup_config.load(root)
    if cfg["destinations"]:
        cfg["cadence"] = None
        for destination in cfg["destinations"]:
            destination["auto_write"] = False
        backup_config.save(root, cfg)
    return [], [], {"job": job}


COMMANDS = {"configure": _configure, "run": _run, "status": _status, "verify": _verify, "repair": _repair, "list": _list, "restore": _restore, "recover": _recover, "schedule": _schedule, "unschedule": _unschedule}


def _dispatch(argv, env):
    args = _parser().parse_args(argv)
    if args.cmd == "restore" and args.baseline is not None:
        try:
            return _restore(args, env)
        except MechanicError as e:
            raise MechanicError(e.code) from None
        except (OSError, ValueError):
            raise MechanicError("RESTORE_FAILED") from None
    return COMMANDS[args.cmd](args, env)


def main(argv=None, env=None):
    return result.run(_dispatch, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
