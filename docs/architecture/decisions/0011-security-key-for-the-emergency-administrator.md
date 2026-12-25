# 0011: A security key for the emergency administrator

Date: 2026-12-25. Status: accepted.

## Context

Everybody signs in with the identity provider, and it asks for a second factor if the company wants
one. Only the emergency administrator has a password in PartStudio. This account has every privilege,
so whoever learns its password can do everything. A second factor has to work on the day this account
is made for: when the provider, or the whole connection to the internet, does not work.

## Options

| | For | Against |
|---|---|---|
| **Security keys with the standard of the browsers (WebAuthn, FIDO2)** | The browser gives the answer of a key only to the right address, so an imitated page gets nothing. No other service is asked. Keys of every maker work, such as a YubiKey. | Needs https. A key belongs to one host name. |
| The codes that a YubiKey types (Yubico OTP) | Work in every text field. | Need a server that checks them, usually the one of Yubico on the internet. An imitated page can pass a code on. |
| Codes from an app on a phone (TOTP) | Need no device of their own. | An imitated page can pass them on. The secret behind them lies in the database. |

For the code there were two ways: our own, on top of the library `fido2`, or the app `mfa` of
django-allauth, which PartStudio already uses for signing in. The second one already knows how to
hold a sign-in between its two steps, and how to limit wrong answers.

## Decision

- Security keys with WebAuthn, through `allauth.mfa` with this one kind of factor. PartStudio adds the
  rules (`platform/identity/security_keys.py`), the operations of the API and the page for the second step.
- **The key comes in addition to the password, not instead of it.** So a key that somebody finds opens
  nothing. PartStudio does not ask for the PIN of the key.
- **It is a choice**, because a new installation starts without a key. From the first key on, the
  password alone is not enough.
- An account can have several keys. There are no codes for the day when all of them are lost. A command
  on the server, `remove_security_keys`, removes them. Whoever can use it could set a new password too.
- Adding and removing a key needs the password again. An open session alone is not enough.
- Only the emergency administrator can have keys. For everybody else the provider is responsible.

## Consequences

- A key belongs to the host name in `BASE_URL`. If that changes, the keys have to be removed with the
  command and added again.
- Browsers allow keys only with https, and without it only at `localhost`.
- A session that is already open when the first key is added stays open until it ends by itself, after
  12 hours at most.
- The rules use functions of allauth that are not meant for others (`allauth.mfa.webauthn.internal`),
  because its public part consists of pages that PartStudio does not show. An update can change them.
  The tests would notice, because they sign in with a key made of software.
