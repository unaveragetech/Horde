import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val keys = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}

android {
    namespace = "io.github.unaveragetech.horde"
    compileSdk = 35
    defaultConfig {
        applicationId = "io.github.unaveragetech.horde"
        minSdk = 29
        targetSdk = 35
        versionCode = 3
        versionName = "0.1.2"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    signingConfigs {
        if (keys.containsKey("storeFile")) create("release") {
            storeFile = rootProject.file(keys.getProperty("storeFile"))
            storePassword = keys.getProperty("storePassword")
            keyAlias = keys.getProperty("keyAlias")
            keyPassword = keys.getProperty("keyPassword")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false   // XMage finds cards by reflection
            signingConfig = signingConfigs.findByName("release")
        }
    }
    buildFeatures { buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
    packaging { resources { excludes += listOf("META-INF/LICENSE*", "META-INF/NOTICE*", "META-INF/DEPENDENCIES", "META-INF/INDEX.LIST", "META-INF/*.SF", "META-INF/*.RSA", "META-INF/*.DSA") } }
    lint { checkReleaseBuilds = false }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython("python")
        // data files and the web UI are read (and the caches written) as ordinary files
        extractPackages("mtgengine")
    }
}

dependencies {
    implementation(fileTree("libs") { include("*.jar") })
    implementation("androidx.core:core-ktx:1.13.1")
}

// guava (an XMage dependency) already contains it
configurations.all { exclude(group = "com.google.guava", module = "listenablefuture") }
