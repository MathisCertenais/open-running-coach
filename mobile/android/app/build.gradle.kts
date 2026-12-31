plugins {
    id("com.android.application")
}

// Debug builds only: address of a development server, for example
// -PcoachLocalDevUrl=http://192.168.1.23:8000. Release builds never read it.
val devUrl = providers.gradleProperty("coachLocalDevUrl").getOrElse("").replace("\"", "")

android {
    namespace = "com.orange.coachbeta"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.orange.coachbeta"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "DEV_URL", "\"\"")
    }

    buildTypes {
        debug {
            buildConfigField("String", "DEV_URL", "\"$devUrl\"")
        }
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        buildConfig = true
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}

