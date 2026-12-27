"""Cisco AI Defense: the platform service every app gets once it is set up.

AI Defense inspects each prompt before it reaches the model and each answer before it reaches the
user. locate() checks that every endpoint the app calls is on-site, for the air-gap and residency tiles.
"""
import asyncio
import ipaddress
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from .config import AIDefense, Settings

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
    # A rule set to Monitor matches with is_safe false and action Allow: it is logged, not blocked.
    action = str(body.get("action") or "").lower()
    blocked = action == "block" or (not safe and action != "allow")
    return Verdict(not blocked, rules, str(body.get("event_id") or ""), ms)


@dataclass(frozen=True)
class Endpoint:
    name: str
    host: str
    onsite: bool
    why: str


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
    wanted = [(name, ep.url) for name, ep in (("Fast model", settings.fast), ("Smart model", settings.smart))
              if ep.configured]
    if settings.aidefense.configured:
        wanted.append(("AI Defense", settings.aidefense.url))
    seen: dict[str, tuple[bool, str]] = {}
    out = []
    for name, url in wanted:
        host = (urlsplit(url).hostname or "").lower()
        if host not in seen:
            seen[host] = await _where(host, settings.onsite_domains, resolver)
        out.append(Endpoint(name, host, *seen[host]))
    return out
