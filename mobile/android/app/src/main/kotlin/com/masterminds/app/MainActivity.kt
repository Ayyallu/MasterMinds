package com.masterminds.app

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "masterminds/browser")
            .setMethodCallHandler { call, result ->
                val url = call.arguments as? String
                if (call.method == "open" && url != null) result.success(openInBrowser(url))
                else result.notImplemented()
            }
    }

    /** Opens a page in the browser, also when it is one of the app's own links (US-69). */
    private fun openInBrowser(url: String): Boolean {
        val page = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        // Only a browser opens an address without a site.
        page.selector = Intent(Intent.ACTION_VIEW, Uri.fromParts("http", "", null))
            .addCategory(Intent.CATEGORY_BROWSABLE)
        return try {
            startActivity(page)
            true
        } catch (e: ActivityNotFoundException) {
            false
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // The app switcher shows no picture of the app (US-102).
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            setRecentsScreenshotEnabled(false)
        } else {
            // Older phones have only this, which also blocks screenshots.
            window.setFlags(
                WindowManager.LayoutParams.FLAG_SECURE,
                WindowManager.LayoutParams.FLAG_SECURE,
            )
        }
    }
}
