# Price checks

## When it applies
Every held limit order. Market orders skip this check.

## Check
Compare the limit price with the saved market price for the instrument.

## Action
Over 10 percent from the saved price: reject as a likely fat-finger entry. From 2 to 10 percent:
hold for the trader to confirm the price. Under 2 percent: no action from this policy.

## Escalate
If the instrument has no saved price, hold the order and ask the desk lead to refresh the prices.
