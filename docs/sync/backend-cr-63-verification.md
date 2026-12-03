# CR-63: verification

The directory's connection and user tests now say which step failed: one fixed sentence and one code per cause. Before, every failure got "The directory could not be reached, or the service account was refused.". Branch `fix/directory-test-messages`. The change request, its approval and the details settled while applying it are in `backend-change-requests.md` (CR-63).

## What changed

**Backend** (no migration, no setting)
- `services/directory/client.py`:
  - `DirectoryFault`, the fixed codes;
  - `fault_from_text`, which reads ldap3 2.9.1's error text with markers provoked locally;
  - `fault_from_exception`, which also reads the per-address history, defaults an unrecognised socket error to `unreachable` and a StartTLS error to `starttls_refused`;
  - `DirectoryUnavailable.fault`.
  - Where the fault is set: `_bind` on an open or bind error, and from `last_error` when StartTLS fails; `_service_connection` (`bind_refused`); `test_connection` (`search_base`); `find` on a search error.
- `services/directory/configuration.py`:
  - `TEST_FAULT_DETAILS`, one sentence per code;
  - `test_connection` and `test_user` answer `{ok: false, reason, detail}` and log the code only;
  - `unknown` keeps each route's old sentence.
- Sign-in, the link route and the sync route are unchanged.

**Frontend**
- `src/api/identity/directory.ts`: `DirectoryFault`, and an optional `reason` on `DirectoryConnectionResult` and `DirectoryUserResult`.
- The screen is unchanged: it already shows `detail`.
- `identity/_directory_flow.json` was captured again. Its `test_connection_down` (a fake outage with no ldap3 text) now carries `reason: "unknown"` with the old sentence. Apart from IDs and times, that is the only change.

## The behaviour (tests)

`apps/identity/tests/security/test_cr63_directory_test_messages.py`, 30 tests.
- **ldap3's texts:**
  - refused, timed out and unknown host read as `unreachable`;
  - a self-signed certificate reads as `certificate_untrusted`;
  - ldap3's "doesn't match any name" and Python's "Hostname mismatch" read as `certificate_name`, the name winning over the trust marker;
  - a handshake failure reads as `tls_failed`;
  - "startTLS failed - …" is never read as a TLS fault;
  - a certificate fault during StartTLS reads as `certificate_untrusted`;
  - an unknown text stays `unknown`;
  - an unrecognised socket error is `unreachable`;
  - a fault in the per-address history is found;
  - every code but `unknown` has a sentence.
- **Over the network, through `POST …/test-connection/`:**
  - a closed local port and an `.invalid` host give `unreachable`;
  - the real local TLS server from the CR-41 tests (TLS 1.2, AES256-GCM-SHA384 only, certificate `CN=ldap`) gives:
    - `tls_failed` with the default ciphers;
    - `certificate_untrusted` with legacy ciphers and no CA;
    - `certificate_name` with legacy ciphers, the CA, and the address `127.0.0.1`;
  - a failure clears the last pass;
  - the response holds none of the certificate's text, the address, "ssl", a PEM header or the service password.
- **StartTLS:** with ldap3's `open` and `start_tls` replaced to set `last_error` as ldap3 does:
  - "startTLS failed - protocolError" gives `starttls_refused`;
  - a wrap-socket certificate error gives `certificate_untrusted`;
  - an empty error gives `starttls_refused`.
- **Against ldap3's in-memory directory:**
  - a wrong service password gives `bind_refused`;
  - a missing search base gives `search_base`;
  - a pass is unchanged, with no `reason`;
  - the fake outage keeps the old sentence with `unknown`.
- **`test-user`:** a refused bind and a closed port are named; the fake outage keeps "The directory could not be reached.".

## Checks

- **Mutation checks**, each change made a test fail:
  - the name markers removed;
  - trust read before name;
  - a bare "TLS" marker;
  - a socket error defaulting to `unknown`;
  - the bind fault dropped;
  - the search-base fault dropped;
  - the history not read;
  - the connection test ignoring the fault;
  - the user test ignoring the fault;
  - StartTLS ignoring `last_error`.
  
  Two of these (trust before name, StartTLS) survived at first, and the Python hostname text and the StartTLS tests were added for them. Every file was restored and `git status` checked after.
- **Backend:**
  - `ruff check .` clean;
  - the changed files were formatted before and still are;
  - `manage.py check` and `makemigrations --check` clean;
  - `basedpyright`: 0 errors in the changed and new files; warnings on the three changed files 286 against 292 on `develop`;
  - tests: the identity app, **1,534 passed**;
  - the CR-41 TLS tests, now using the shared conftest, 26 passed.
- **Frontend:**
  - `pnpm typecheck` clean;
  - Biome: no errors;
  - **195 files, 2,221 tests**;
  - `pnpm build`;
  - `unreachable.mjs` shows the same three files as on `develop`.

## Not done

- **`test-user` and a missing search base:** it still says "No entry matches this username." when the search base is missing, because `find()` is shared with sign-in.
- **A trusted but expired certificate** reads as `certificate_untrusted`, whose sentence suggests pasting the CA.
- **StartTLS** is tested with ldap3's calls replaced, not against a server speaking LDAP.
- No browser run.
