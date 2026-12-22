package dev.jacobcdsmith.bossoffice;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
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

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.util.Collections;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** Thin shell around the Boss's Office companion served from hog on the LAN.
 *  All state, keys and the PIN gate live on hog; this app stores only the
 *  companion address and the session cookie WebView keeps.
 *
 *  Address handling (reproducible for every install, no baked-in LAN IP):
 *  first launch auto-discovers the companion by scanning the phone's /24
 *  for port 8772 and verifying it answers like the Boss's Office, then
 *  saves that address. A load watchdog turns a wrong/stale address into
 *  a Retry / Find on Wi-Fi / Change address dialog in seconds instead
 *  of an endless loading bar (the old default-IP hang). */
public class MainActivity extends Activity {
    private static final int PORT = 8772;
    private static final long LOAD_TIMEOUT_MS = 15000;
    private WebView web;
    private ProgressBar bar;
    private boolean errorShown;
    private boolean discovering;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Runnable watchdog;

    private SharedPreferences prefs() {
        return getSharedPreferences("boss", MODE_PRIVATE);
    }

    private String savedUrl() {
        return prefs().getString("url", null);
    }

    private void saveUrl(String u) {
        prefs().edit().putString("url", u).apply();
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
                armWatchdog();
            }
            @Override public void onPageFinished(WebView v, String u) {
                bar.setVisibility(View.GONE);
                disarmWatchdog();
                CookieManager.getInstance().flush();
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (!req.isForMainFrame()) return;
                disarmWatchdog();
                showUnreachable();
            }
        });
        // Long-press anywhere: change the companion address (DHCP moves hog).
        web.setOnLongClickListener(v -> { changeAddress(); return true; });

        String url = savedUrl();
        if (saved != null && url != null) {
            web.restoreState(saved);
        } else if (url != null) {
            Log.i("BossOffice", "loading saved " + url);
            web.loadUrl(url);
        } else {
            discover();
        }
    }

    private void armWatchdog() {
        disarmWatchdog();
        watchdog = () -> {
            web.stopLoading();
            showUnreachable();
        };
        handler.postDelayed(watchdog, LOAD_TIMEOUT_MS);
    }

    private void disarmWatchdog() {
        if (watchdog != null) handler.removeCallbacks(watchdog);
        watchdog = null;
    }

    private void showUnreachable() {
        if (errorShown || isFinishing()) return;
        errorShown = true;
        bar.setVisibility(View.GONE);
        String url = savedUrl();
        new AlertDialog.Builder(this)
            .setTitle("Boss's Office unreachable")
            .setMessage("No answer from " + (url == null ? "any saved address" : url)
                + "\n\nHog must be awake, on this Wi-Fi, with the companion running."
                + " Find on Wi-Fi scans this network for it (DHCP may have moved hog)."
                + " Keys stay on hog either way.")
            .setPositiveButton("Find on Wi-Fi", (d, w) -> { errorShown = false; discover(); })
            .setNeutralButton("Change address", (d, w) -> { errorShown = false; changeAddress(); })
            .setNegativeButton("Retry", (d, w) -> {
                errorShown = false;
                String u = savedUrl();
                if (u != null) web.loadUrl(u); else discover();
            })
            .show();
    }

    /** Scan the phone's /24 for a Boss's Office companion on PORT. */
    private void discover() {
        if (discovering) return;
        discovering = true;
        bar.setVisibility(View.VISIBLE);
        Toast.makeText(this, "Searching Wi-Fi for Boss's Office…", Toast.LENGTH_LONG).show();
        new Thread(() -> {
            String found = scanLan();
            Log.i("BossOffice", "discovery found=" + found);
            runOnUiThread(() -> {
                discovering = false;
                if (found != null) {
                    String u = "http://" + found + ":" + PORT + "/";
                    saveUrl(u);
                    Toast.makeText(this, "Found Boss's Office at " + u, Toast.LENGTH_SHORT).show();
                    web.loadUrl(u);
                } else {
                    bar.setVisibility(View.GONE);
                    showUnreachable();
                }
            });
        }).start();
    }

    private String scanLan() {
        String base = localBase();
        Log.i("BossOffice", "discovery base=" + base);
        if (base == null) return null;
        AtomicReference<String> found = new AtomicReference<>();
        CountDownLatch done = new CountDownLatch(254);
        ExecutorService pool = Executors.newFixedThreadPool(64);
        for (int i = 1; i <= 254; i++) {
            final String host = base + i;
            pool.execute(() -> {
                try {
                    if (found.get() == null && isCompanion(host)) {
                        found.compareAndSet(null, host);
                    }
                } finally {
                    done.countDown();
                }
            });
        }
        try {
            done.await(30, TimeUnit.SECONDS);
        } catch (InterruptedException ignored) {
        }
        pool.shutdownNow();
        return found.get();
    }

    private String localBase() {
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                    if (a instanceof Inet4Address && a.isSiteLocalAddress()) {
                        String ip = a.getHostAddress();
                        return ip.substring(0, ip.lastIndexOf('.') + 1);
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    /** True only if host:PORT answers HTTP like the companion (303 to
     *  /login when unauthenticated, or 200), never just an open port. */
    private boolean isCompanion(String host) {
        try (Socket sock = new Socket()) {
            sock.connect(new InetSocketAddress(host, PORT), 1500);
            sock.setSoTimeout(1500);
            OutputStream out = sock.getOutputStream();
            out.write(("GET / HTTP/1.0\r\nHost: " + host + "\r\n\r\n").getBytes("UTF-8"));
            out.flush();
            BufferedReader in = new BufferedReader(new InputStreamReader(sock.getInputStream(), "UTF-8"));
            String line;
            boolean okStatus = false;
            boolean boss = false;
            int lines = 0;
            while ((line = in.readLine()) != null && lines++ < 40) {
                if (line.startsWith("HTTP/") && (line.contains(" 303") || line.contains(" 200"))) okStatus = true;
                String low = line.toLowerCase();
                if (low.contains("/login") || low.contains("boss")) boss = true;
                if (line.isEmpty() && okStatus) break;
            }
            return okStatus && boss;
        } catch (Exception e) {
            return false;
        }
    }

    private void changeAddress() {
        EditText input = new EditText(this);
        String url = savedUrl();
        input.setText(url == null ? "http://192.168." : url);
        input.setSingleLine(true);
        new AlertDialog.Builder(this)
            .setTitle("Companion address")
            .setMessage("Hog's LAN address for the Boss's Office.")
            .setView(input)
            .setPositiveButton("Save", (d, w) -> {
                String u = input.getText().toString().trim();
                if (!u.startsWith("http")) u = "http://" + u;
                if (!u.endsWith("/")) u += "/";
                saveUrl(u);
                Toast.makeText(this, "Saved " + u, Toast.LENGTH_SHORT).show();
                web.loadUrl(u);
            })
            .setNeutralButton("Find on Wi-Fi", (d, w) -> discover())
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
