package com.orange.coachbeta

import java.net.URI
import java.net.URISyntaxException

enum class Destination { WEB_VIEW, EXTERNAL_BROWSER, BLOCKED }

/**
 * Decides where a navigation goes. Mirrors the iOS NavigationPolicy: only the hosted
 * app and Cloudflare Access may load in the WebView; links a user taps elsewhere open
 * in the browser; everything else is blocked.
 *
 * [developmentUrl] is only passed by Debug builds and must be a plain-HTTP private
 * network origin; anything else is ignored and the hosted app is used.
 */
class NavigationPolicy(developmentUrl: String? = null) {
    private val development: URI? =
        developmentUrl?.let(::parse)?.takeIf(::isDevelopmentOrigin)

    val homeUrl: String = development?.let { "${origin(it)}/" } ?: HOSTED_URL

    /** Scheme, host and port of [homeUrl], as `location.origin` reports it. */
    val homeOrigin: String = origin(parse(homeUrl)!!)

    fun destination(url: String, userInitiated: Boolean): Destination {
        val uri = parse(url) ?: return Destination.BLOCKED
        val host = uri.host?.lowercase() ?: return Destination.BLOCKED
        if (uri.userInfo != null) return Destination.BLOCKED

        if (development != null && isDevelopmentOrigin(uri) &&
            host == development.host.lowercase() && uri.port == development.port
        ) {
            return Destination.WEB_VIEW
        }

        if (uri.scheme?.lowercase() != "https" || (uri.port != -1 && uri.port != 443)) {
            return Destination.BLOCKED
        }
        if (host == HOSTED_HOST || host.endsWith(".cloudflareaccess.com")) {
            return Destination.WEB_VIEW
        }
        return if (userInitiated) Destination.EXTERNAL_BROWSER else Destination.BLOCKED
    }

    companion object {
        const val HOSTED_HOST = "coach.mathiscertenais.com"
        const val HOSTED_URL = "https://$HOSTED_HOST/"

        private fun parse(raw: String): URI? =
            try {
                URI(raw)
            } catch (_: URISyntaxException) {
                null
            }

        private fun origin(uri: URI): String {
            val port = if (uri.port == -1) "" else ":${uri.port}"
            return "${uri.scheme.lowercase()}://${uri.host.lowercase()}$port"
        }

        /** Plain HTTP, explicit port, and localhost, `.local` or a private IPv4 address. */
        fun isDevelopmentOrigin(uri: URI): Boolean {
            if (uri.scheme?.lowercase() != "http" || uri.userInfo != null || uri.port == -1) {
                return false
            }
            val host = uri.host?.lowercase() ?: return false
            if (host == "localhost" || host.endsWith(".local")) return true
            val parts = host.split(".").map { it.toIntOrNull() }
            if (parts.size != 4 || parts.any { it == null || it !in 0..255 }) return false
            val (a, b) = parts[0]!! to parts[1]!!
            return a == 10 || (a == 192 && b == 168) || (a == 172 && b in 16..31)
        }
    }
}

