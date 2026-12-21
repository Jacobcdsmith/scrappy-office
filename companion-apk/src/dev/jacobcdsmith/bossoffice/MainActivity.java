package dev.jacobcdsmith.bossoffice;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.os.Bundle;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.Toast;

/** Thin shell around the Boss's Office companion served from hog on the LAN.
 *  All state, keys and the PIN gate live on hog; this app stores only the
 *  companion address (default hog) and the session cookie WebView keeps. */
public class MainActivity extends Activity {
    private static final String DEFAULT_URL = "http://192.168.6.177:8772/";
    private WebView web;
    private ProgressBar bar;
    private boolean errorShown;

    private String url() {
        return getSharedPreferences("boss", MODE_PRIVATE).getString("url", DEFAULT_URL);
    }

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        FrameLayout root = new FrameLayout(this);
        web = new WebView(this);
        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setIndeterminate(true);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        root.addView(bar, new FrameLayout.LayoutParams(-1, 8));
        setContentView(root);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);

        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageStarted(WebView v, String u, Bitmap f) {
                bar.setVisibility(View.VISIBLE);
            }
            @Override public void onPageFinished(WebView v, String u) {
                bar.setVisibility(View.GONE);
                CookieManager.getInstance().flush();
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (!req.isForMainFrame() || errorShown) return;
                errorShown = true;
                bar.setVisibility(View.GONE);
                new AlertDialog.Builder(MainActivity.this)
                    .setTitle("Boss's Office unreachable")
                    .setMessage("No answer from " + url() + "\n\nHog must be awake, on this Wi-Fi, with the companion running (PIN set, python companion.py). Keys stay on hog either way.")
                    .setPositiveButton("Retry", (d, w) -> { errorShown = false; web.loadUrl(url()); })
                    .setNeutralButton("Change address", (d, w) -> { errorShown = false; changeAddress(); })
                    .setNegativeButton("Close", (d, w) -> finish())
                    .show();
            }
        });
        // Long-press anywhere: change the companion address (DHCP moves hog).
        web.setOnLongClickListener(v -> { changeAddress(); return true; });
        if (saved != null) web.restoreState(saved); else web.loadUrl(url());
    }

    private void changeAddress() {
        EditText input = new EditText(this);
        input.setText(url());
        input.setSingleLine(true);
        new AlertDialog.Builder(this)
            .setTitle("Companion address")
            .setMessage("Hog's LAN address for the Boss's Office.")
            .setView(input)
            .setPositiveButton("Save", (d, w) -> {
                String u = input.getText().toString().trim();
                if (!u.startsWith("http")) u = "http://" + u;
                if (!u.endsWith("/")) u += "/";
                getSharedPreferences("boss", MODE_PRIVATE).edit().putString("url", u).apply();
                Toast.makeText(this, "Saved " + u, Toast.LENGTH_SHORT).show();
                web.loadUrl(u);
            })
            .setNegativeButton("Cancel", null)
            .show();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
