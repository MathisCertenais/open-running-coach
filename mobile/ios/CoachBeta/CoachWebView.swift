import SwiftUI
import UIKit
import WebKit

struct CoachWebView: UIViewRepresentable {
    @ObservedObject var browser: BrowserState

    func makeCoordinator() -> Coordinator { Coordinator(browser: browser) }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        guard let scopeURL = Bundle.main.url(forResource: "BetaScope", withExtension: "css"),
              let css = try? String(contentsOf: scopeURL, encoding: .utf8),
              let json = try? JSONSerialization.data(withJSONObject: [
                css, NavigationPolicy.homeURL.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
              ]),
              let cssArray = String(data: json, encoding: .utf8) else {
            let webView = WKWebView(frame: .zero, configuration: configuration)
            browser.webView = webView
            DispatchQueue.main.async {
                browser.scopeAvailable = false
                browser.loading = false
                browser.failed = true
            }
            return webView
        }
        // Only style the app's root page, never the Access login or another origin.
        let script = """
        (() => {
            const [css, origin] = \(cssArray);
            if (location.origin !== origin || location.pathname !== "/") return;
            const style = document.createElement("style");
            style.textContent = css;
            document.head.appendChild(style);
            // iOS greys out files whose extension it cannot map to a known type
            // (.kmz, .fit), so the picker must not filter. The page and the server
            // still validate every extension before importing.
            document.querySelectorAll("input[type=file][accept]").forEach((input) => input.removeAttribute("accept"));
        })();
        """
        configuration.userContentController.addUserScript(
            WKUserScript(source: script, injectionTime: .atDocumentEnd, forMainFrameOnly: true)
        )

        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.allowsBackForwardNavigationGestures = true
        webView.scrollView.contentInsetAdjustmentBehavior = .automatic
        browser.webView = webView
        webView.load(URLRequest(url: NavigationPolicy.homeURL))
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate {
        private let browser: BrowserState

        init(browser: BrowserState) { self.browser = browser }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url else {
                decisionHandler(.cancel)
                return
            }
            switch NavigationPolicy.destination(for: url, userInitiated: action.navigationType == .linkActivated) {
            case .webView:
                decisionHandler(.allow)
            case .externalBrowser:
                decisionHandler(.cancel)
                UIApplication.shared.open(url)
            case .blocked:
                decisionHandler(.cancel)
                if action.targetFrame?.isMainFrame == true && action.navigationType != .linkActivated {
                    browser.loading = false
                    browser.failed = true
                }
            }
        }

        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            guard action.targetFrame == nil, let url = action.request.url else { return nil }
            switch NavigationPolicy.destination(for: url, userInitiated: action.navigationType == .linkActivated) {
            case .webView: webView.load(action.request)
            case .externalBrowser: UIApplication.shared.open(url)
            case .blocked: break
            }
            return nil
        }

        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            browser.failed = false
            browser.loading = true
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            browser.loading = false
            browser.failed = false
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) { handle(error) }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!,
                     withError error: Error) { handle(error) }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            browser.loading = false
            browser.failed = true
        }

        private func handle(_ error: Error) {
            let nsError = error as NSError
            guard !(nsError.domain == NSURLErrorDomain && nsError.code == NSURLErrorCancelled) else { return }
            browser.loading = false
            browser.failed = true
        }

        private func present(_ alert: UIAlertController, in webView: WKWebView) -> Bool {
            guard var presenter = webView.window?.rootViewController else { return false }
            while let next = presenter.presentedViewController { presenter = next }
            presenter.present(alert, animated: true)
            return true
        }

        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            let alert = UIAlertController(title: frame.securityOrigin.host, message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: NSLocalizedString("dialog.ok", comment: ""), style: .default) { _ in completionHandler() })
            if !present(alert, in: webView) { completionHandler() }
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            let alert = UIAlertController(title: frame.securityOrigin.host, message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: NSLocalizedString("dialog.cancel", comment: ""), style: .cancel) { _ in completionHandler(false) })
            alert.addAction(UIAlertAction(title: NSLocalizedString("dialog.ok", comment: ""), style: .default) { _ in completionHandler(true) })
            if !present(alert, in: webView) { completionHandler(false) }
        }

        func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                     defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                     completionHandler: @escaping (String?) -> Void) {
            let alert = UIAlertController(title: frame.securityOrigin.host, message: prompt, preferredStyle: .alert)
            alert.addTextField { $0.text = defaultText }
            alert.addAction(UIAlertAction(title: NSLocalizedString("dialog.cancel", comment: ""), style: .cancel) { _ in completionHandler(nil) })
            alert.addAction(UIAlertAction(title: NSLocalizedString("dialog.ok", comment: ""), style: .default) { _ in completionHandler(alert.textFields?.first?.text) })
            if !present(alert, in: webView) { completionHandler(nil) }
        }
    }
}





