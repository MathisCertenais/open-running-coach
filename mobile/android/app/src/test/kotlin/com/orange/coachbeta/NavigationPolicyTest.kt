package com.orange.coachbeta

import org.junit.Assert.assertEquals
import org.junit.Test

class NavigationPolicyTest {
    private val hosted = NavigationPolicy()

    private fun check(url: String, gesture: Boolean, expected: Destination) =
        assertEquals(url, expected, hosted.destination(url, gesture))

    @Test
    fun theAppAlwaysTargetsTheHostedCloudflareOrigin() {
        assertEquals("https://coach.mathiscertenais.com/", hosted.homeUrl)
        assertEquals("https://coach.mathiscertenais.com", hosted.homeOrigin)
    }

    @Test
    fun hostedAndAccessOriginsLoadInTheWebView() {
        check("https://coach.mathiscertenais.com/", false, Destination.WEB_VIEW)
        check("https://coach.mathiscertenais.com/cdn-cgi/access/login", false, Destination.WEB_VIEW)
        check("https://team.cloudflareaccess.com/cdn-cgi/access/login", false, Destination.WEB_VIEW)
    }

    @Test
    fun otherHttpsLinksOpenExternallyOnlyAfterATap() {
        check("https://support.strava.com/help", true, Destination.EXTERNAL_BROWSER)
        check("https://support.strava.com/help", false, Destination.BLOCKED)
        check("https://coach.mathiscertenais.com.evil.example/", true, Destination.EXTERNAL_BROWSER)
    }

    @Test
    fun unsafeUrlsAreBlocked() {
        check("https://fakecloudflareaccess.com/", false, Destination.BLOCKED)
        for (url in listOf(
            "http://coach.mathiscertenais.com/",
            "https://coach.mathiscertenais.com:444/",
            "https://evil@coach.mathiscertenais.com/",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "intent://scan/#Intent;scheme=zxing;end",
            "not a url",
        )) {
            check(url, true, Destination.BLOCKED)
        }
    }

    @Test
    fun plainHttpIsAlwaysBlocked() {
        for (url in listOf(
            "http://localhost:8000/",
            "http://127.0.0.1:8000/",
            "http://10.0.2.2:8000/",
            "http://192.168.1.23:8000/",
        )) {
            check(url, false, Destination.BLOCKED)
        }
    }
}
