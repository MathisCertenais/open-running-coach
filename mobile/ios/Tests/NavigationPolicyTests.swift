import Foundation

@main
struct NavigationPolicyTests {
    static func main() {
        var cases: [(String, Bool, NavigationDestination)] = [
            ("https://coach.mathiscertenais.com/", false, .webView),
            ("https://coach.mathiscertenais.com/cdn-cgi/access/login", false, .webView),
            ("https://team.cloudflareaccess.com/cdn-cgi/access/login", false, .webView),
            ("https://support.strava.com/help", true, .externalBrowser),
            ("https://support.strava.com/help", false, .blocked),
            ("https://coach.mathiscertenais.com.evil.example/", true, .externalBrowser),
            ("https://fakecloudflareaccess.com/", false, .blocked),
            ("http://coach.mathiscertenais.com/", true, .blocked),
            ("https://coach.mathiscertenais.com:444/", true, .blocked),
            ("https://evil@coach.mathiscertenais.com/", true, .blocked),
            ("file:///etc/passwd", true, .blocked),
            ("javascript:alert(1)", true, .blocked),
            ("http://localhost:8001/", false, .blocked),
            ("http://127.0.0.1:8000/", false, .blocked),
            ("http://localhost.evil.example:8000/", false, .blocked),
            ("http://evil@localhost:8000/", false, .blocked),
        ]
        #if DEBUG && targetEnvironment(simulator)
        cases.append(("http://localhost:8000/", false, .webView))
        precondition(NavigationPolicy.homeURL.host == "localhost" && NavigationPolicy.homeURL.port == 8000)
        precondition(NavigationPolicy.isDevelopmentOrigin(URL(string: "http://192.168.1.23:8000")!))
        precondition(NavigationPolicy.isDevelopmentOrigin(URL(string: "http://mac.local:8000")!))
        precondition(!NavigationPolicy.isDevelopmentOrigin(URL(string: "http://8.8.8.8:8000")!))
        precondition(!NavigationPolicy.isDevelopmentOrigin(URL(string: "http://192.168.1.23")!))
        precondition(!NavigationPolicy.isDevelopmentOrigin(URL(string: "https://192.168.1.23:8000")!))
        #else
        cases.append(("http://localhost:8000/", false, .blocked))
        precondition(NavigationPolicy.homeURL.absoluteString == "https://coach.mathiscertenais.com/")
        #endif
        for (string, gesture, expected) in cases {
            let actual = NavigationPolicy.destination(for: URL(string: string)!, userInitiated: gesture)
            guard actual == expected else {
                fatalError("Unexpected policy for \(string): \(actual), expected \(expected)")
            }
        }
        print("Navigation policy: \(cases.count) cases passed")
    }
}


