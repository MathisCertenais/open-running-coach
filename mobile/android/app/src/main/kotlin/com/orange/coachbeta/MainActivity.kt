package com.orange.coachbeta

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.webkit.JsPromptResult
import android.webkit.JsResult
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.window.OnBackInvokedDispatcher
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import org.json.JSONObject
import java.io.IOException

/**
 * Hosts the Coach web app in a WebView, scoped to the beta features by BetaScope.css.
 * Behaviour mirrors the iOS beta (mobile/ios): same origin rules, same visual scope,
 * same file import, same native handling of JavaScript dialogs and connection errors.
 */
class MainActivity : Activity() {
    private lateinit var webView: WebView
    private lateinit var errorView: LinearLayout
    private lateinit var errorTitle: TextView
    private lateinit var errorMessage: TextView
    private lateinit var retryButton: Button
    private lateinit var progress: ProgressBar

    private lateinit var policy: NavigationPolicy
    private var scopeCss: String? = null
    private var failed = false
    private var renderProcessGone = false
    private var fileCallback: ValueCallback<Array<Uri>>? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: android.os.Bundle?) {
        super.onCreate(savedInstanceState)
        policy = NavigationPolicy(developmentUrl())
        scopeCss = try {
            assets.open(SCOPE_ASSET).bufferedReader().use { it.readText() }
        } catch (_: IOException) {
            null
        }

        webView = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            webViewClient = CoachWebViewClient()
            webChromeClient = CoachChromeClient()
        }
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)

        progress = ProgressBar(this).apply { isIndeterminate = true }
        errorTitle = TextView(this).apply {
            textSize = 20f
            gravity = Gravity.CENTER
        }
        errorMessage = TextView(this).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(12), 0, dp(24))
        }
        retryButton = Button(this).apply {
            setText(R.string.connection_retry)
            setOnClickListener { retry() }
        }
        errorView = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(32), dp(32), dp(32), dp(32))
            setBackgroundColor(resolveWindowBackground())
            visibility = View.GONE
            isClickable = true
            addView(errorTitle)
            addView(errorMessage)
            addView(retryButton)
        }

        val root = FrameLayout(this).apply {
            addView(webView, matchParent())
            addView(
                progress,
                FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                    Gravity.CENTER,
                ),
            )
            addView(errorView, matchParent())
        }
        setContentView(root)
        applyInsets(root)
        registerBackHandler()

        if (scopeCss == null) {
            // Without the scope stylesheet the full app would show: refuse to load it.
            showError(configuration = true)
        } else if (savedInstanceState == null) {
            webView.loadUrl(policy.homeUrl)
        } else {
            webView.restoreState(savedInstanceState)
        }
    }

    override fun onSaveInstanceState(outState: android.os.Bundle) {
        super.onSaveInstanceState(outState)
        webView.saveState(outState)
    }

    override fun onDestroy() {
        fileCallback?.onReceiveValue(null)
        fileCallback = null
        (webView.parent as? ViewGroup)?.removeView(webView)
        webView.destroy()
        super.onDestroy()
    }

    // Debug builds may point at a development server; Release always uses the hosted app.
    private fun developmentUrl(): String? {
        if (!BuildConfig.DEBUG) return null
        if (BuildConfig.DEV_URL.isNotEmpty()) return BuildConfig.DEV_URL
        // The emulator reaches the host's loopback through 10.0.2.2.
        return if (isEmulator()) "http://10.0.2.2:8000" else null
    }

    private fun isEmulator(): Boolean =
        Build.HARDWARE.contains("ranchu") || Build.HARDWARE.contains("goldfish") ||
            Build.FINGERPRINT.startsWith("generic") || Build.PRODUCT.contains("sdk")

    private fun retry() {
        if (scopeCss == null) return
        failed = false
        if (renderProcessGone) {
            recreate()
            return
        }
        errorView.visibility = View.GONE
        progress.visibility = View.VISIBLE
        if (webView.url == null) webView.loadUrl(policy.homeUrl) else webView.reload()
    }

    private fun showError(configuration: Boolean = false) {
        failed = true
        progress.visibility = View.GONE
        errorTitle.setText(if (configuration) R.string.configuration_title else R.string.connection_title)
        errorMessage.setText(if (configuration) R.string.configuration_message else R.string.connection_message)
        retryButton.visibility = if (configuration) View.GONE else View.VISIBLE
        errorView.visibility = View.VISIBLE
    }

    private fun registerBackHandler() {
        if (Build.VERSION.SDK_INT >= 33) {
            // Android 16 ignores the legacy onBackPressed for apps targeting API 36.
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT,
            ) { goBackOrFinish() }
        }
    }

    private fun goBackOrFinish() {
        if (!failed && webView.canGoBack()) webView.goBack() else finish()
    }

    @Deprecated("Used below Android 13; later versions use the back dispatcher.")
    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (Build.VERSION.SDK_INT < 33) goBackOrFinish() else super.onBackPressed()
    }

    // Targeting API 35+ draws edge to edge: keep the page clear of bars and keyboard.
    private fun applyInsets(view: View) {
        view.setOnApplyWindowInsetsListener { v, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            } else {
                @Suppress("DEPRECATION")
                v.setPadding(
                    insets.systemWindowInsetLeft,
                    insets.systemWindowInsetTop,
                    insets.systemWindowInsetRight,
                    insets.systemWindowInsetBottom,
                )
            }
            insets
        }
    }

    private fun resolveWindowBackground(): Int {
        val attrs = obtainStyledAttributes(intArrayOf(android.R.attr.colorBackground))
        return try {
            attrs.getColor(0, 0xFFFFFFFF.toInt())
        } finally {
            attrs.recycle()
        }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun matchParent() =
        FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)

    // Style only the app's root page, never the Access login or another origin.
    private fun injectScope(view: WebView, url: String?) {
        val css = scopeCss ?: return
        if (url == null) return
        val script = """
            (() => {
                const css = ${JSONObject.quote(css)};
                const origin = ${JSONObject.quote(policy.homeOrigin)};
                if (location.origin !== origin || location.pathname !== "/") return;
                if (!document.getElementById("coach-beta-scope")) {
                    const style = document.createElement("style");
                    style.id = "coach-beta-scope";
                    style.textContent = css;
                    document.head.appendChild(style);
                }
                // Android's picker can grey out unmapped extensions (.kmz, .fit); the page
                // and the server still validate every extension before importing.
                document.querySelectorAll("input[type=file][accept]").forEach((input) => input.removeAttribute("accept"));
            })();
        """.trimIndent()
        view.evaluateJavascript(script, null)
    }

    private fun openExternally(url: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addCategory(Intent.CATEGORY_BROWSABLE))
        } catch (_: ActivityNotFoundException) {
            // No browser installed: nothing sensible to do.
        }
    }

    private inner class CoachWebViewClient : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val url = request.url.toString()
            when (policy.destination(url, request.hasGesture())) {
                Destination.WEB_VIEW -> return false
                Destination.EXTERNAL_BROWSER -> openExternally(url)
                Destination.BLOCKED ->
                    if (request.isForMainFrame && !request.hasGesture()) showError()
            }
            return true
        }

        override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
            failed = false
            errorView.visibility = View.GONE
            progress.visibility = View.VISIBLE
        }

        override fun onPageFinished(view: WebView, url: String?) {
            if (failed) return
            progress.visibility = View.GONE
            injectScope(view, url)
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) showError()
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            renderProcessGone = true
            showError()
            return true
        }
    }

    private inner class CoachChromeClient : WebChromeClient() {
        override fun onShowFileChooser(
            webView: WebView,
            callback: ValueCallback<Array<Uri>>,
            params: FileChooserParams,
        ): Boolean {
            fileCallback?.onReceiveValue(null)
            fileCallback = callback
            val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = "*/*"
                putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
            }
            return try {
                @Suppress("DEPRECATION")
                startActivityForResult(intent, REQUEST_FILE)
                true
            } catch (_: ActivityNotFoundException) {
                fileCallback = null
                false
            }
        }

        override fun onJsAlert(view: WebView, url: String?, message: String?, result: JsResult): Boolean {
            AlertDialog.Builder(this@MainActivity)
                .setTitle(hostOf(url))
                .setMessage(message)
                .setPositiveButton(R.string.dialog_ok) { _, _ -> result.confirm() }
                .setOnCancelListener { result.cancel() }
                .show()
            return true
        }

        override fun onJsConfirm(view: WebView, url: String?, message: String?, result: JsResult): Boolean {
            AlertDialog.Builder(this@MainActivity)
                .setTitle(hostOf(url))
                .setMessage(message)
                .setPositiveButton(R.string.dialog_ok) { _, _ -> result.confirm() }
                .setNegativeButton(R.string.dialog_cancel) { _, _ -> result.cancel() }
                .setOnCancelListener { result.cancel() }
                .show()
            return true
        }

        override fun onJsPrompt(
            view: WebView,
            url: String?,
            message: String?,
            defaultValue: String?,
            result: JsPromptResult,
        ): Boolean {
            val input = EditText(this@MainActivity).apply {
                inputType = InputType.TYPE_CLASS_TEXT
                setText(defaultValue)
            }
            AlertDialog.Builder(this@MainActivity)
                .setTitle(hostOf(url))
                .setMessage(message)
                .setView(input)
                .setPositiveButton(R.string.dialog_ok) { _, _ -> result.confirm(input.text.toString()) }
                .setNegativeButton(R.string.dialog_cancel) { _, _ -> result.cancel() }
                .setOnCancelListener { result.cancel() }
                .show()
            return true
        }

        private fun hostOf(url: String?): String = url?.let { Uri.parse(it).host } ?: ""
    }

    @Deprecated("Matches startActivityForResult, which keeps this beta free of AndroidX.")
    @Suppress("DEPRECATION")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode != REQUEST_FILE) {
            super.onActivityResult(requestCode, resultCode, data)
            return
        }
        val uris = if (resultCode == RESULT_OK) pickedUris(data) else null
        fileCallback?.onReceiveValue(uris)
        fileCallback = null
    }

    // Reads every file the picker returned: a group comes back as ClipData,
    // a single file as data. Each URI gets an explicit read grant so the
    // WebView can open all of them.
    private fun pickedUris(data: Intent?): Array<Uri>? {
        if (data == null) return null
        val found = LinkedHashSet<Uri>()
        data.clipData?.let { clip ->
            for (i in 0 until clip.itemCount) clip.getItemAt(i).uri?.let { found.add(it) }
        }
        data.data?.let { found.add(it) }
        if (found.isEmpty()) return null
        for (uri in found) {
            try {
                grantUriPermission(packageName, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            } catch (_: SecurityException) {
                // The picker already granted access through the result intent.
            }
        }
        return found.toTypedArray()
    }

    private companion object {
        const val SCOPE_ASSET = "BetaScope.css"
        const val REQUEST_FILE = 1
    }
}
