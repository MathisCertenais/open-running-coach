# ADR 0017 — Experimental Android WebView beta

## Status

Accepted for beta 1. Companion to ADR 0016 (iOS); the web application remains a PWA and is unchanged.

Amended 2027-01-01: the Debug-only local development server is removed. Every build loads the hosted HTTPS app through the Cloudflare proxy and Access, like the web service.

## Context

The iOS beta wraps the hosted app in a WebView scoped to a few features. Android testers need the same feature set while the web code and designs are still moving, without a native rewrite.

## Decision

- Add a dependency-free Kotlin `WebView` app in `mobile/android/` with the same behaviour as iOS: hosted HTTPS origin only (plus Cloudflare Access), user-tapped external links open in the browser, the same visual scope stylesheet, an unfiltered file picker for imports, native JavaScript dialogs, and a connection-error screen with retry.
- Keep `BetaScope.css` as a copy of the iOS file, guarded by a parity test, rather than moving the iOS resource.
- Every build (Debug and Release) loads the hosted HTTPS app at `https://coach.mathiscertenais.com/`; no development URL, cleartext traffic or private-network origin is accepted.
- Disable Android backup so the persistent Cloudflare Access session is never copied off the device.
- Do not sign or distribute the Release build yet; distribution is a separate decision.

## Consequences

- The beta depends on connectivity, the hosted version and its DOM, exactly like iOS. The stylesheet is presentation only, not authorization.
- Android's WebView file chooser and Cloudflare login need real-device verification.
- Using no AndroidX keeps the build small but relies on deprecated platform APIs (`startActivityForResult`, `onBackPressed` below API 33); revisit when adding features.

