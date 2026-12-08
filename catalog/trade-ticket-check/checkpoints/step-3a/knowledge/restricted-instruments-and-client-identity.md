# Restricted instruments and client identity

## When it applies
Every held order: the instrument, the client on the ticket and the client the analyst picked.

## Check
Look the instrument up in the restricted list and in the client's allowed instruments. Check that
the picked client is the ticket's client. Note only whether the date of birth, national ID and IBAN
are present; never copy their values.

## Action
A restricted instrument: reject. An instrument the client may not trade, or a picked client that is
not the ticket's client: hold.

## Escalate
A ticket whose client is not in the desk's client list goes to compliance before any release.
