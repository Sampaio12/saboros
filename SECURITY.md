# Security policy — SaborOS

## Security status

SaborOS is a local-first restaurant management application. The current HTTP API is a minimal standard-library server and must be treated as a trusted-network prototype until authentication, authorization, transport security, and operational controls are implemented and tested.

## Known limitations to resolve before production

- The API currently exposes read and write routes without authentication or per-role authorization.
- The server currently binds to 0.0.0.0, making the API reachable on all network interfaces.
- The request body length is not bounded before reading and JSON parsing.
- There is no explicit TLS configuration, rate limiting, or security event audit trail at the HTTP boundary.
- SQLite access uses a shared connection across request threads; transaction boundaries and concurrency behavior need dedicated stress tests.
- The sync idempotency record and the business operation should be committed atomically; failure-injection tests are required to prove this invariant.

## Deployment requirements

1. Do not expose the API to the internet or an untrusted LAN in its current state.
2. Bind to loopback by default. For remote access, use a TLS reverse proxy, authentication, network restrictions, and least-privilege deployment.
3. Add server-side roles for waiter, kitchen, cashier, and administrator; enforce authorization on every write route.
4. Bound request sizes, validate content types and schemas, and return generic errors without leaking internals.
5. Use SQLite backup APIs, restrictive file permissions, tested restore procedures, and retention policies.
6. Preserve UUID idempotency under concurrency and crash/restart scenarios.
7. Never store API secrets, payment credentials, or customer data in source control.

## Reporting

Do not publish secrets, tokens, customer data, or production database files in issues. Report suspected vulnerabilities privately to the repository maintainer.
