import Foundation

enum NavigationDestination: Equatable {
    case webView
    case externalBrowser
    case blocked
}

enum NavigationPolicy {
    static let hostedURL = URL(string: "https://coach.mathiscertenais.com/")!

    #if DEBUG
    /// Development server from the Debug-only `CoachLocalDevURL` Info.plist key. Only a
    /// plain-HTTP address on a private network (or localhost) is accepted; Release
    /// builds have neither the key nor this code.
    static let developmentURL: URL? = {
        var raw = Bundle.main.object(forInfoDictionaryKey: "CoachLocalDevURL") as? String ?? ""
        #if targetEnvironment(simulator)
        if raw.isEmpty { raw = "http://localhost:8000" }
        #endif
        guard let url = URL(string: raw), isDevelopmentOrigin(url) else { return nil }
        return url
    }()

    static func isDevelopmentOrigin(_ url: URL) -> Bool {
        guard let c = URLComponents(url: url, resolvingAgainstBaseURL: false),
              c.scheme?.lowercased() == "http", c.user == nil, c.password == nil,
              c.port != nil, let host = c.host?.lowercased() else { return false }
        if host == "localhost" || host.hasSuffix(".local") { return true }
        let parts = host.split(separator: ".").compactMap { Int($0) }
        guard parts.count == 4, parts.allSatisfy({ (0...255).contains($0) }) else { return false }
        return parts[0] == 10 || (parts[0] == 192 && parts[1] == 168)
            || (parts[0] == 172 && (16...31).contains(parts[1]))
    }
    #endif

    static var homeURL: URL {
        #if DEBUG
        return developmentURL ?? hostedURL
        #else
        return hostedURL
        #endif
    }

    static func destination(for url: URL, userInitiated: Bool) -> NavigationDestination {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.user == nil, components.password == nil,
              let host = components.host?.lowercased() else {
            return .blocked
        }

        #if DEBUG
        if let dev = developmentURL, isDevelopmentOrigin(url),
           host == dev.host?.lowercased(), components.port == dev.port {
            return .webView
        }
        #endif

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



