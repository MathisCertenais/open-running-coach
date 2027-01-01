import Foundation

enum NavigationDestination: Equatable {
    case webView
    case externalBrowser
    case blocked
}

enum NavigationPolicy {
    /// The hosted app, behind the same Cloudflare Tunnel and Access as the web service.
    static let homeURL = URL(string: "https://coach.mathiscertenais.com/")!

    static func destination(for url: URL, userInitiated: Bool) -> NavigationDestination {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.user == nil, components.password == nil,
              let host = components.host?.lowercased() else {
            return .blocked
        }

        guard components.scheme?.lowercased() == "https",
              components.port == nil || components.port == 443 else {
            return .blocked
        }
        if host == "coach.mathiscertenais.com" || host.hasSuffix(".cloudflareaccess.com") {
            return .webView
        }
        return userInitiated ? .externalBrowser : .blocked
    }
}
