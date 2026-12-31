import SwiftUI
import WebKit

@main
struct CoachBetaApp: App {
    @StateObject private var browser = BrowserState()

    var body: some Scene {
        WindowGroup {
            ZStack {
                CoachWebView(browser: browser)
                if browser.failed {
                    VStack(spacing: 16) {
                        Image(systemName: "wifi.exclamationmark")
                            .font(.largeTitle)
                            .accessibilityHidden(true)
                        Text(LocalizedStringKey(browser.scopeAvailable ? "connection.title" : "configuration.title"))
                            .font(.headline)
                        Text(LocalizedStringKey(browser.scopeAvailable ? "connection.message" : "configuration.message"))
                            .multilineTextAlignment(.center)
                        if browser.scopeAvailable {
                            Button("connection.retry") { browser.retry() }
                                .buttonStyle(.borderedProminent)
                        }
                    }
                    .padding(32)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Color(uiColor: .systemBackground))
                } else if browser.loading {
                    ProgressView("connection.loading")
                        .padding()
                        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12))
                }
            }
        }
    }
}

@MainActor
final class BrowserState: ObservableObject {
    @Published var loading = true
    @Published var failed = false
    @Published var scopeAvailable = true
    weak var webView: WKWebView?

    func retry() {
        guard scopeAvailable else { return }
        failed = false
        loading = true
        guard let webView else { return }
        if webView.url == nil {
            webView.load(URLRequest(url: NavigationPolicy.homeURL))
        } else {
            webView.reload()
        }
    }
}


