# Client and vendor status and phone: verification

Branch `feature/partner-status-phone` (from `develop` 0f4312cb). Asked for on 2026-12-23: "In client and vendor page status
should be in dropdown active/inactive. Ensure that the phone number field accepts only numeric values and allows a
maximum of 10 digits." Frontend only.

## The backend, as it is

- `Client.status` and `Vendor.status` are free text (`max_length=30`), defaulting to `Active` and `Approved Partner`
  (the captured `vendors.json` `detail_admin` holds `Approved Partner`). The API keeps any text, so no backend change is
  needed to send `Active` or `Inactive`, and older values stay valid.
- `Client.phone` and the contacts' `phone` are checked by `clean_phone`: `+`, digits, spaces, `( ) . -`, 3 to 50
  characters. Ten digits or fewer always pass it. A vendor has no phone of its own; its contacts have one.

## What changed

- `directory/types.ts`: a `tel` field may set `digits` (digits only, at most that many).
- `directory/formModel.ts`: such a field is refused on save unless it is empty or 1 to `digits` digits ("Phone must be
  digits only, at most 10."); `typedDigits` and `pastedDigits` say what the box keeps.
- `directory/FieldInputs.tsx`: the box for such a field (`inputMode="numeric"`, `maxLength`) drops anything but digits
  as it is typed and stops at the limit; a paste replaces the selection and keeps the last digits, so
  "+91 98765 43210" gives 9876543210. A select offers the record's saved value as "<value> (current)" when its list
  does not, so it is shown, sent only when another is chosen, and can be chosen back.
- `directory/entities/partners.tsx`: `PARTNER_STATUS_OPTIONS` (Active, Inactive), `partnerStatusField` (required,
  Active on a new record), `partnerPhoneField` (10 digits); the client and vendor contacts use it.
- `entities/clients.tsx`, `entities/vendors.tsx`: Status is that select; the client's Phone is that field.

A saved phone that breaks the rule (an older "+44 20 7946 0000") is shown as it is and refused when the form is
saved, until it is corrected. The office and person phone fields are unchanged.

## Tests

- `formModel.test.ts`: 1 to 10 digits or nothing pass; 11 digits, `+`, spaces and dashes are refused; a `tel` field
  without `digits` takes any text as before; typing and pasting keep what is described above.
- `directoryPages.test.tsx`: a new client starts Active, offers Active and Inactive and sends the choice; the phone box
  drops letters and dashes, stops at 10, and a paste keeps the last 10; a saved "+44 …" phone is refused on save with
  nothing sent; the captured vendor ("Approved Partner") shows it as "(current)", an unrelated edit leaves it out of the
  PATCH, and choosing Inactive sends it while the old value is still offered; both contact configs use the rule.
- Mutation-checked: 6 changes (typing not filtered, paste not handled, the saved value not offered, the schema rule
  off, the contacts' plain phone, the saved value read only from the live value), every one caught.
- Gates from `frontend/`: `pnpm typecheck`, `biome check src` (0 errors; no new warning in the changed files),
  `pnpm test` (235 files, 2774 tests), `pnpm build`, `unreachable.mjs` (nothing new).
- Not run: the browser smoke.
