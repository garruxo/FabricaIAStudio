package com.fabrica.masterstudio;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.Context;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;

public class MainActivity extends Activity {
    private static final String PREFS = "master_studio";
    private static final String SERVER_KEY = "server_url";
    private WebView webView;
    private TextView connectionLabel;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildScreen();
        String saved = getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_KEY, "");
        if (saved.isEmpty()) showServerDialog(""); else loadServer(saved);
    }

    private void buildScreen() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(11, 18, 32));

        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(16), dp(10), dp(12), dp(10));
        bar.setBackgroundColor(Color.rgb(16, 24, 39));

        TextView title = new TextView(this);
        title.setText("MASTER STUDIO AI");
        title.setTextColor(Color.WHITE);
        title.setTextSize(15);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        bar.addView(title, new LinearLayout.LayoutParams(0, -2, 1));

        connectionLabel = new TextView(this);
        connectionLabel.setText("SIN CONECTAR");
        connectionLabel.setTextColor(Color.rgb(145, 162, 185));
        connectionLabel.setTextSize(10);
        connectionLabel.setPadding(dp(8), dp(6), dp(8), dp(6));
        bar.addView(connectionLabel);

        Button serverButton = new Button(this);
        serverButton.setText("Servidor");
        serverButton.setTextSize(11);
        serverButton.setOnClickListener(v -> showServerDialog(
            getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_KEY, "")
        ));
        bar.addView(serverButton);

        Button centralButton = new Button(this);
        centralButton.setText("Central");
        centralButton.setTextSize(10);
        centralButton.setOnClickListener(v -> {
            String server = getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_KEY, "");
            if (!server.isEmpty()) webView.loadUrl(server + "/");
            else showServerDialog("");
        });
        bar.addView(centralButton);

        Button nodeButton = new Button(this);
        nodeButton.setText("Nodo");
        nodeButton.setTextSize(10);
        nodeButton.setOnClickListener(v -> {
            String server = getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_KEY, "");
            if (!server.isEmpty()) webView.loadUrl(server + "/node");
            else showServerDialog("");
        });
        bar.addView(nodeButton);
        root.addView(bar);

        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(11, 18, 32));
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(true);
        webView.getSettings().setAllowFileAccess(false);
        webView.getSettings().setAllowContentAccess(true);
        CookieManager.getInstance().setAcceptCookie(true);
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                connectionLabel.setText("PANEL ABIERTO");
                connectionLabel.setTextColor(Color.rgb(87, 214, 160));
            }
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request,
                                        android.webkit.WebResourceError error) {
                if (request.isForMainFrame()) {
                    connectionLabel.setText("SIN CONEXIÓN");
                    connectionLabel.setTextColor(Color.rgb(255, 129, 129));
                }
            }
        });
        webView.setDownloadListener((url, userAgent, contentDisposition, mimeType, length) -> {
            try {
                DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
                request.setTitle("Vídeo de MASTER STUDIO AI");
                request.setDescription("Descargando vídeo terminado");
                request.setMimeType(mimeType == null ? "video/mp4" : mimeType);
                request.setNotificationVisibility(
                    DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
                );
                request.setDestinationInExternalPublicDir(
                    Environment.DIRECTORY_DOWNLOADS, "master-studio-video.mp4"
                );
                DownloadManager manager = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                manager.enqueue(request);
            } catch (Exception ignored) {
                connectionLabel.setText("ERROR DE DESCARGA");
            }
        });
        root.addView(webView, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
    }

    private void showServerDialog(String current) {
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setText(current);
        input.setHint("http://192.168.1.20:8080");
        input.setTextColor(Color.WHITE);
        input.setHintTextColor(Color.GRAY);
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT
            | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        new AlertDialog.Builder(this)
            .setTitle("Conectar con el PC central")
            .setMessage("Escribe la dirección IP local del PC y el puerto 8080. El móvil y el PC deben estar en la misma Wi-Fi.")
            .setView(input)
            .setCancelable(false)
            .setPositiveButton("Conectar", (dialog, which) -> {
                String url = input.getText().toString().trim().replaceAll("/+$", "");
                if (!(url.startsWith("http://") || url.startsWith("https://"))) {
                    showMessage("La dirección debe comenzar por http:// o https://");
                    showServerDialog(current);
                    return;
                }
                getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(SERVER_KEY, url).apply();
                loadServer(url);
                ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE))
                    .hideSoftInputFromWindow(input.getWindowToken(), 0);
            })
            .setNegativeButton("Cancelar", (dialog, which) -> {
                if (current.isEmpty()) showServerDialog("");
            })
            .show();
    }

    private void loadServer(String baseUrl) {
        connectionLabel.setText("CONECTANDO…");
        webView.loadUrl(baseUrl + "/");
    }

    private void showMessage(String message) {
        new AlertDialog.Builder(this).setMessage(message).setPositiveButton("Aceptar", null).show();
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }
}
