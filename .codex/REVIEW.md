# DBLens — Review and acceptance checklist

Review the diff against [AGENTS.md](AGENTS.md) and [CONTEXT.md](CONTEXT.md). Treat silent data loss, unauthorized access, mutable published data and secret exposure as release blockers. Record evidence for each applicable check. Mark missing evidence as unverified.

## Conversion proof

- [ ] Generate a standalone SQLite fixture with empty tables, duplicate rows, no primary key, a composite key, WITHOUT ROWID, foreign keys, generated columns and quoted, Unicode, reserved and long identifiers.
- [ ] Include signed 64-bit limits, values beyond JavaScript's safe integer range, floats, emoji, trailing spaces, embedded NULs, NULL, empty text, empty blobs and a large binary payload. Put an unexpected storage class after the first batch.
- [ ] Run the same fixture against development SQLite and real MySQL. Independently compare every source value and storage class with decoded destination data, including duplicate multiplicity. Confirm original names, column order and key metadata.
- [ ] Change one staged value without changing the row count. Verification must prevent publication. Check that empty tables remain visible after a successful import.
- [ ] Import two databases with identical filenames and table names. Verify both remain independent after deleting temporary uploads and restarting containers.
- [ ] Test malformed, encrypted, oversized and unsupported inputs. Verify actionable errors, no partial browsing and no residual temporary files.
- [ ] Interrupt copying and verification, simulate a full disk or lost database connection, restart and retry. Confirm cleanup affects only the failed job. Check that concurrent imports cannot publish each other's tables.
- [ ] Import a fixture larger than the batch budget. Record peak memory and confirm the API remains responsive during conversion.

## Access and read-only behavior

- [ ] Check anonymous, expired and revoked sessions. Try another user's job, database, table and cursor, including mismatched nested IDs. No private metadata or values may leak.
- [ ] Verify password hashes, cookie attributes, CSRF defenses, login throttling and session rotation. Check that provisioning never prints a password.
- [ ] Inspect routes and exercise direct mutation requests against preview endpoints. Expect rejection and unchanged content digests. Verify that imports cannot target an existing snapshot.
- [ ] Exercise unusual identifiers, malformed filters and HTML-like cell values. Confirm bound parameters, safe identifier mapping, escaped rendering and inert source definitions.
- [ ] Inspect logs, error responses, image layers, frontend assets and CI output for secrets, uploaded content and credentials.

## End-to-end walkthrough

1. Create a local user, sign in, upload the fixture and reload while conversion runs. Confirm progress resumes and only verified snapshots appear in the browser.
2. Open a table with repeated sort values. Page through all results in both directions. Check for skipped or repeated rows, reset the cursor on filter changes and verify NULL differs from empty text.
3. Test at 360, 768 and 1440 CSS pixels with keyboard and touch. Check dark-only rendering, drawer focus, wide tables, long values and read-only row details.
4. Install the PWA, disconnect, reconnect, sign out and use browser Back. Inspect Cache Storage and browser storage. Private rows and session responses must never be recoverable from the offline shell.

## Operations

- [ ] Verify HTTPS at https://dblens.xho.st, host-only cookies, same-origin API routing and the DBLens install name.

- [ ] Run the commands in AGENTS.md. Confirm clean installs use both lockfiles and CI runs the real MySQL suite.
- [ ] Verify production refuses SQLite or absent DB_URL. Confirm Infisical injection, private MySQL networking, persistent volumes, proxy routing and SPA deep links.
- [ ] Rehearse a tagged release in staging. Verify migration from an earlier schema, health checks, backup restoration and rollback without losing ready snapshots.

## Review output

List findings by severity with file and line, reproduction steps, expected behavior, observed impact and a proposed fix. End with commands run, database engines tested and remaining gaps. If no defects are found, say so and identify any checks that were skipped.
