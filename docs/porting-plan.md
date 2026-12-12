# Port status

The application port is implemented, using the pinned source and original
regression suite. See [the parity matrix](feature-parity-he.md),
[the source manifest](../research/port-manifest.json), and
[the structural check](../scripts/check_port.py).

The old independently implemented prototype is retired. Its runtime state is
not migrated into the full application. Both used synthetic data only.

The provider boundary currently serves deterministic, persistent demo data.
Native occurrence identity is `(account, club, classId, dateRequest)`;
membership identity is `(account, club, contractId, purchaseId)`. A collision
in the local JS-safe identifier registry fails closed.

Live work remains gated on supported authentication and response evidence.
Arbox windows, errors, quota policies and DTO field names are not a Fizikal
protocol specification. Unknown native semantics must pause the operation.
Recovered seat and multi-ticket contracts remain available for future verified
forms; they are not enabled as unverified native actions.
