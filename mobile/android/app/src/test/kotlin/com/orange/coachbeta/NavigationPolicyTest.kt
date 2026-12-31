package com.orange.coachbeta

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.URI

class NavigationPolicyTest {
    private val hosted = NavigationPolicy()

    private fun check(policy: NavigationPolicy, url: String, gesture: Boolean, expected: Destination) =
        assertEquals(url, expected, policy.destination(url, gesture))

    @Test
    fun hostedAndAccessOriginsLoadInTheWebView() {
        check(hosted, "https://coach.mathiscertenais.com/", false, Destination.WEB_VIEW)
        check(hosted, "https://coach.mathiscertenais.com/cdn-cgi/access/login", false, Destination.WEB_VIEW)
        check(hosted, "https://team.cloudflareaccess.com/cdn-cgi/access/login", false, Destination.WEB_VIEW)
    }

    @Test
    fun otherHttpsLinksOpenExternallyOnlyAfterATap() {
        check(hosted, "https://support.strava.com/help", true, Destination.EXTERNAL_BROWSER)
        check(hosted, "https://support.strava.com/help", false, Destination.BLOCKED)
        check(hosted, "https://coach.mathiscertenais.com.evil.example/", true, Destination.EXTERNAL_BROWSER)
    }

    @Test
    fun unsafeUrlsAreBlocked() {
        check(hosted, "https://fakecloudflareaccess.com/", false, Destination.BLOCKED)
        for (url in listOf(
            "http://coach.mathiscertenais.com/",
            "https://coach.mathiscertenais.com:444/",
            "https://evil@coach.mathiscertenais.com/",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "intent://scan/#Intent;scheme=zxing;end",
            "not a url",
        )) {
            check(hosted, url, true, Destination.BLOCKED)
        }
    }

    @Test
    fun plainHttpIsBlockedWithoutADevelopmentServer() {
        for (url in listOf("http://localhost:8000/", "http://127.0.0.1:8000/", "http://192.168.1.23:8000/")) {
            check(hosted, url, false, Destination.BLOCKED)
        }
    }

    @Test
    fun developmentServerIsLimitedToItsOwnOrigin() {
        val dev = NavigationPolicy("http://192.168.1.23:8000")
        assertEquals("http://192.168.1.23:8000/", dev.homeUrl)
        assertEquals("http://192.168.1.23:8000", dev.homeOrigin)
        check(dev, "http://192.168.1.23:8000/api/activities", false, Destination.WEB_VIEW)
        check(dev, "http://192.168.1.23:8001/", false, Destination.BLOCKED)
        check(dev, "http://192.168.1.24:8000/", false, Destination.BLOCKED)
        check(dev, "http://evil@192.168.1.23:8000/", false, Destination.BLOCKED)
        check(dev, "https://coach.mathiscertenais.com/", false, Destination.WEB_VIEW)
    }

    @Test
    fun publicOrMalformedDevelopmentUrlsFallBackToTheHostedApp() {
        for (raw in listOf("http://8.8.8.8:8000", "http://192.168.1.23", "https://192.168.1.23:8000", "garbage", "")) {
            val policy = NavigationPolicy(raw)
            assertEquals(raw, NavigationPolicy.HOSTED_URL, policy.homeUrl)
        }
    }

    @Test
    fun developmentOriginRules() {
        assertTrue(NavigationPolicy.isDevelopmentOrigin(URI("http://10.0.2.2:8000")))
        assertTrue(NavigationPolicy.isDevelopmentOrigin(URI("http://172.16.0.5:8000")))
        assertTrue(NavigationPolicy.isDevelopmentOrigin(URI("http://mac.local:8000")))
        assertTrue(NavigationPolicy.isDevelopmentOrigin(URI("http://localhost:8000")))
        assertFalse(NavigationPolicy.isDevelopmentOrigin(URI("http://172.32.0.5:8000")))
        assertFalse(NavigationPolicy.isDevelopmentOrigin(URI("http://192.169.1.1:8000")))
        assertFalse(NavigationPolicy.isDevelopmentOrigin(URI("http://localhost.evil.example:8000")))
    }
}


