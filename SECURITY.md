# Security policy — SaborOS

## Security status

SaborOS remains a local-first development prototype. The API binds to 127.0.0.1 by default, validates Host and Origin against loopback to reduce DNS-rebinding and cross-site browser requests, limits JSON request bodies to 1 MiB and sync batches to 500 operations, rejects malformed JSON structures, and emits browser security headers. Requests are serialized around the shared SQLite connection. SQLite uses WAL, a 30-second busy timeout and FULL synchronous mode; backups use SQLite's online backup API to create a consistent snapshot.

These safeguards reduce local operational risk; they do not make the API production-ready.

## Known limitations

- Read and write routes still have no server-side authentication or per-role authorization.
- The Host/Origin check is a defense-in-depth measure, not authentication; local processes can still call the API. No TLS termination, rate limiting, CORS policy, server-side identity, RBAC, or HTTP security-event audit trail is implemented.
- SQLite remains the active persistence backend; PostgreSQL migration is not implemented.
- Tenant isolation and SaaS account provisioning do not exist.
- The ServeJá demo login is not a server-verified identity.
- Idempotency and business operations still need failure-injection, transaction-boundary and crash/restart verification.
- The marketing page is static and does not implement registration, billing, or subscription management.

## Deployment requirements

1. Do not expose the API to the internet or an untrusted LAN; loopback Host/Origin validation does not replace authentication.
2. Keep loopback binding until authenticated network deployment is implemented and reviewed.
3. Add server-side identities and roles for owner, manager, cashier, waiter, and kitchen; enforce authorization on every route.
4. Migrate to PostgreSQL with versioned migrations, connection pooling, transactional idempotency, and tested backup/restore.
5. Implement tenant scoping from authenticated server context, never from an untrusted client-supplied tenant identifier.
6. Add TLS, rate limiting, strict CORS, CSRF controls where applicable, schema validation, structured audit logs, and secret management.
7. Test concurrency, crash recovery, tenant isolation, and complete restore procedures.
8. Never commit credentials, payment secrets, customer records, or production database files.

## Reporting

Do not publish secrets, tokens, customer data, or production database files in issues. Report suspected vulnerabilities privately to the repository maintainer.
