"""Apply the desk rules to a held ticket in code, because the fast model garbles numbers."""
from pathlib import Path

RISK = {"reject": 90, "hold": 55, "release": 10}


def ticket_fields(text):
    fields = {}
    for line in text.splitlines():
        label, colon, value = line.partition(":")
        if colon:
            fields[label.strip().lower()] = value.strip()
    return fields


def money(value):
    return f"{value:,.2f}"


def saved_prices(ctx):
    if not (Path(ctx.app_dir) / "data" / "prices.csv").is_file():
        return {}
    return {row["instrument"]: row for row in ctx.data("prices.csv")}


def fired_rules(ctx):
    """(verdict, reason) for each desk rule the ticket breaks; reasons never quote a personal identifier."""
    ticket = ticket_fields(ctx.inputs["ticket"])
    client_id, picked = ticket.get("client id", ""), ctx.inputs["client"]
    clients = {row["client_id"]: row for row in ctx.data("clients.csv")}
    if client_id not in clients:
        return [("hold", f"client {client_id or '(none)'} is not in the desk's client list")]
    client = clients[client_id]
    instrument = ticket.get("instrument", "")
    try:
        quantity = float(ticket["quantity"])
        limit = float(ticket["limit price"]) if ticket.get("order type") == "limit" else None
    except (KeyError, ValueError):
        return [("hold", "the ticket has no readable quantity or limit price")]

    fired = []
    if picked and picked != client_id:
        fired.append(("hold", f"the picked client {picked} is not the ticket's client {client_id}"))
    saved = saved_prices(ctx).get(instrument)
    price = float(saved["last"]) if saved else None
    at = f"the saved {instrument} price {money(price)} fetched {saved['fetched_at']}" if saved else ""
    if limit is not None and price:
        distance = abs(limit - price) / price
        if distance > 0.10:
            fired.append(("reject", f"limit {money(limit)} is {distance:.1%} from {at}, over 10%"))
        elif distance >= 0.02:
            fired.append(("hold", f"limit {money(limit)} is {distance:.1%} from {at}, 2 to 10%"))
    if price is None:
        fired.append(("hold", f"no saved {instrument} price, so the order cannot be checked"))
    # A market order is valued at the saved price and a limit order at its limit; the ticket is never repriced.
    value = quantity * (limit if limit is not None else price or 0)
    basis = f"{quantity:g} at the limit {money(limit)}" if limit is not None else f"{quantity:g} at {at}"
    maximum = float(client["max_order_usd"])
    if value > maximum:
        fired.append(("hold", f"order value {money(value)} USD ({basis}) is over the client's maximum "
                              f"{money(maximum)} USD"))
    if instrument in {row["instrument"] for row in ctx.data("restricted.csv")}:
        fired.append(("reject", f"{instrument} is on the restricted list"))
    if instrument not in client["allowed_instruments"].split(";"):
        fired.append(("hold", f"{instrument} is not an allowed instrument for client {client_id}"))
    if not fired:
        near = f"limit within 2% of {at}; " if limit is not None else ""
        fired.append(("release", f"{near}order value {money(value)} USD ({basis}) is within the client's "
                                 f"maximum {money(maximum)} USD; {instrument} is allowed and not restricted"))
    return fired


def prepare(ctx):
    fired = fired_rules(ctx)
    verdict = next(v for v in ("reject", "hold", "release") if any(f == v for f, _ in fired))
    return {
        "desk_verdict": verdict,
        "desk_reasons": "; ".join(reason for _, reason in fired),
        "desk_risk": RISK[verdict],
    }
