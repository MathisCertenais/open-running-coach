# ADR 0016 — Experimental iOS WebView beta

## Status

Accepted for beta 1. This supplements ADR 0013: the existing web application remains a PWA and is unchanged for browser users.

Amended 2027-01-01: the Debug-simulator local-server exception is removed. Every configuration (simulator, device, Debug and Release) loads the hosted HTTPS app through the Cloudflare proxy and Access, like the web service.

## Context

The hosted application and mobile designs are evolving. A small group needs to test an iPhone app before committing to a native rewrite, paid distribution, or Android implementation. The hosted app is protected by Cloudflare Access; training data must remain in the existing authenticated workspace.

## Decision

- Add a small SwiftUI / WKWebView wrapper in `mobile/ios/`, loading the hosted HTTPS app rather than bundling a web copy. Leave `mobile/android/` as a placeholder.
- Every build (simulator and device, Debug and Release) loads the hosted HTTPS app at `https://coach.mathiscertenais.com/`. There is no local-mode server and no plain-HTTP development origin in the app.
- Keep the existing Access login and persistent WebKit session; never forge the identity header. Allow the application and Cloudflare Access hosts in the WebView, and open user-initiated external HTTPS links in the browser.
- Scope the beta visually to Today, activities and analysis, records, coaching/plan and running imports using a stylesheet injected only on the app's origin and root page. No web server or PWA changes are required.
- Use a free personal Apple account for development-device testing. Other testers can install the existing PWA from Safari; this is not distribution of the iOS binary. Do not deploy the hosted app as part of this experiment.

## Consequences

- The beta depends on connectivity, the hosted version, its DOM, and Cloudflare's login flow. WebKit login and file selection require real-device verification. External identity-provider redirects may need a reviewed policy update.
- Simulator testing needs the hosted service (Mac mini + tunnel) and an authorized Cloudflare Access identity, exactly like a device; there is no local files or `coach.db` copy.
- The stylesheet is presentation only, not authorization or API isolation. Users can affect real data, and the PWA remains unrestricted by this filter.
- Free Apple provisioning expires after seven days and has device limits. TestFlight or another official distribution option requires appropriate enrollment and permissions.
- The native project does not add HealthKit, background synchronization, offline data or iOS share-sheet import. Future native capabilities should be justified individually rather than duplicating web business logic.

