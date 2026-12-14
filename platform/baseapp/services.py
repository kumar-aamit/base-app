"""Cisco AI Defense and Splunk: platform services every app gets once they are set up on-site.

AI Defense inspects each prompt before it reaches the model and each answer before it reaches the
user. Splunk receives one event per run with timings, counts and verdicts, never inputs or answers.
locate() checks that every endpoint the app calls is on-site, for the air-gap and residency tiles.
"""
import asyncio
import ipaddress
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from .config import AIDefense, Settings, Splunk

CLUSTER_SUFFIXES = (".svc", ".cluster.local", ".local", ".internal")


class ServiceError(Exception):
    pass


@dataclass(frozen=True)
class Verdict:
    safe: bool
    rules: tuple[str, ...]
    event_id: str
    ms: int


async def inspect(client: httpx.AsyncClient, svc: AIDefense, messages: list[dict],
                  timeout: float = 10.0) -> Verdict:
    """One AI Defense chat inspection. Raises ServiceError when it cannot give a verdict."""
    start = time.perf_counter()
    try:
        response = await client.post(svc.inspect_url, json={"messages": messages}, timeout=timeout,
                                     headers={"X-Cisco-AI-Defense-API-Key": svc.api_key})
    except httpx.TimeoutException:
        raise ServiceError(f"AI Defense did not answer within {timeout:g} s") from None
    except httpx.HTTPError as exc:
        raise ServiceError(f"AI Defense is unreachable ({type(exc).__name__})") from None
    ms = round((time.perf_counter() - start) * 1000)
    if response.status_code != 200:
        raise ServiceError(f"AI Defense returned HTTP {response.status_code}")
    try:
        body = response.json()
        safe = body["is_safe"]
    except (ValueError, KeyError, TypeError):
        raise ServiceError("AI Defense sent a reply without is_safe") from None
    if not isinstance(safe, bool):
        raise ServiceError("AI Defense sent a reply without is_safe")
    rules = tuple(str(r["rule_name"]) for r in body.get("rules") or []
                  if isinstance(r, dict) and r.get("rule_name"))
    if not rules:
        rules = tuple(str(c) for c in body.get("classifications") or [] if c)
    blocked = not safe or str(body.get("action", "")).lower() == "block"
    return Verdict(not blocked, rules, str(body.get("event_id") or ""), ms)


async def send_event(client: httpx.AsyncClient, svc: Splunk, event: dict, timeout: float = 5.0) -> None:
    """One event to the HTTP Event Collector. Raises ServiceError when Splunk does not accept it."""
    payload = {"time": round(time.time(), 3), "host": socket.gethostname(), "source": "base-app",
               "sourcetype": "base-app:run", "event": event}
    if svc.index:
        payload["index"] = svc.index
    try:
        response = await client.post(f"{svc.url}/services/collector/event", json=payload, timeout=timeout,
                                     headers={"Authorization": f"Splunk {svc.token}"})
    except httpx.TimeoutException:
        raise ServiceError(f"Splunk did not answer within {timeout:g} s") from None
    except httpx.HTTPError as exc:
        raise ServiceError(f"Splunk is unreachable ({type(exc).__name__})") from None
    if response.status_code != 200:
        raise ServiceError(f"Splunk returned HTTP {response.status_code}")


@dataclass(frozen=True)
class Endpoint:
    name: str
    host: str
    onsite: bool
    why: str
    gets_input: bool  # receives what users type, not only counts


Resolver = Callable[[str], Awaitable[list[str]]]


async def resolve(host: str, timeout: float = 2.0) -> list[str]:
    infos = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, None), timeout)
    return [info[4][0] for info in infos]


def _private(address: str) -> bool:
    """Not routable on the internet. is_private alone misses shared address space, 100.64.0.0/10."""
    return not ipaddress.ip_address(address.split("%", 1)[0]).is_global


async def _where(host: str, domains: tuple[str, ...], resolver: Resolver) -> tuple[bool, str]:
    if not host:
        return False, "no host in the URL"
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return (True, "private address") if _private(host) else (False, "public address")
    if any(host == d or host.endswith(f".{d}") for d in domains):
        return True, "listed in ONSITE_DOMAINS"
    if "." not in host or host.endswith(CLUSTER_SUFFIXES):
        return True, "cluster-internal name"
    try:
        addresses = await resolver(host)
    except (OSError, asyncio.TimeoutError):
        return False, "does not resolve"
    if addresses and all(_private(a) for a in addresses):
        return True, "resolves to a private address"
    return False, "resolves to a public address"


async def locate(settings: Settings, resolver: Resolver = resolve) -> list[Endpoint]:
    """Every endpoint the app calls, and whether it is on-site. Mock mode calls none."""
    if settings.mock:
        return []
    wanted = [(name, ep.url, True) for name, ep in (("Fast model", settings.fast), ("Smart model", settings.smart))
              if ep.configured]
    if settings.aidefense.configured:
        wanted.append(("AI Defense", settings.aidefense.url, True))
    if settings.splunk.configured:
        wanted.append(("Splunk", settings.splunk.url, False))
    seen: dict[str, tuple[bool, str]] = {}
    out = []
    for name, url, gets_input in wanted:
        host = (urlsplit(url).hostname or "").lower()
        if host not in seen:
            seen[host] = await _where(host, settings.onsite_domains, resolver)
        out.append(Endpoint(name, host, *seen[host], gets_input))
    return out


def run_event(*, app: str, version: str, commit: str, lab_user: str, site: str, screen: str, tier: str,
              model: str, outcome: str, total_ms: int | None = None, model_ms: int | None = None,
              tokens: int | None = None, sources: int = 0, inspections: int = 0,
              blocked_at: str = "", rules: tuple[str, ...] = (), event_id: str = "", unchecked: str = "") -> dict:
    """What Splunk learns about one run. Inputs, prompts, answers and error text are left out on purpose."""
    event = {"app": app, "version": version, "commit": commit[:7], "site": site, "screen": screen,
             "tier": tier, "model": model, "outcome": outcome, "total_ms": total_ms, "model_ms": model_ms,
             "tokens": tokens, "sources": sources, "aidefense_checks": inspections}
    if lab_user:
        event["lab_user"] = lab_user
    if blocked_at:
        event["aidefense"] = {"blocked_at": blocked_at, "rules": list(rules), "event_id": event_id}
    elif unchecked:
        event["aidefense"] = {"skipped": unchecked}
    return event
