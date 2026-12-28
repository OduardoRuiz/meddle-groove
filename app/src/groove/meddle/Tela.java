package groove.meddle;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.TextView;

/** Mostra a página do servidor. Quem ouve é o Escutador. */
public final class Tela extends Activity {
    private static Tela aberta;
    private final Handler relogio = new Handler(Looper.getMainLooper());
    private final Runnable carregar = this::carregar;
    private FrameLayout tudo;
    private WebView pagina;
    private TextView recado;       // só aparece sem servidor ou sem permissão
    private boolean falhou, visivel;

    static void fechar() { if (aberta != null) aberta.finishAndRemoveTask(); }

    @Override protected void onCreate(Bundle guardado) {
        super.onCreate(guardado);
        aberta = this;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        tudo = new FrameLayout(this);
        recado = new TextView(this);
        recado.setGravity(Gravity.CENTER);
        recado.setTextSize(18);
        recado.setTextColor(0xFFF0E8D5);
        recado.setBackgroundColor(getColor(R.color.fundo));
        recado.setPadding(48, 48, 48, 48);
        setContentView(tudo);
        tudo.setOnSystemUiVisibilityChangeListener(v -> {       // às vezes o Android devolve a barra logo ao abrir
            if ((v & View.SYSTEM_UI_FLAG_FULLSCREEN) == 0) relogio.postDelayed(this::telaCheia, 2000);
        });
        criarPagina();
        carregar();
        if (podeOuvir()) Escutador.ligar(this);
        else requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, 1);
        seForTrocar(getIntent());
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void criarPagina() {
        pagina = new WebView(this);
        pagina.setBackgroundColor(getColor(R.color.fundo));
        pagina.getSettings().setJavaScriptEnabled(true);
        pagina.getSettings().setDomStorageEnabled(true);        // a tela lembra o formato da tradução
        if (Build.VERSION.SDK_INT >= 29) {                      // a página já é escura: o modo escuro do sistema estragaria as cores
            pagina.setForceDarkAllowed(false);
            pagina.getSettings().setForceDark(WebSettings.FORCE_DARK_OFF);
        }
        pagina.setWebViewClient(new WebViewClient() {
            @Override public void onReceivedError(WebView v, WebResourceRequest p, WebResourceError e) { if (p.isForMainFrame()) semServidor(); }

            @Override public void onReceivedHttpError(WebView v, WebResourceRequest p, WebResourceResponse r) { if (p.isForMainFrame()) semServidor(); }

            @Override public void onPageFinished(WebView v, String url) { if (!falhou) mostrarRecado(null, null); }

            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest p) {
                Uri u = p.getUrl();
                if (Endereco.ler(Tela.this).equals(u.getAuthority())) return false;
                if ("https".equals(u.getScheme())) startActivity(new Intent(Intent.ACTION_VIEW, u));   // link de fora abre no navegador
                return true;
            }

            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
                tudo.removeView(v);          // faltou memória e o Android fechou a página: faz outra, e o som não para
                v.destroy();
                if (isFinishing() || isDestroyed()) return true;
                criarPagina();
                falhou = true;
                if (visivel) relogio.postDelayed(carregar, 2000);      // sem pressa: a memória ainda está curta
                else pagina.onPause();                                 // tela apagada: carrega quando ela voltar
                return true;
            }
        });
        tudo.removeAllViews();
        tudo.addView(pagina);
        tudo.addView(recado);
    }

    private void carregar() {
        relogio.removeCallbacks(carregar);
        falhou = false;
        pagina.loadUrl("http://" + Endereco.ler(this) + "/");
    }

    private void semServidor() {
        falhou = true;
        mostrarRecado("NO SIGNAL\n\nNão achei o servidor em " + Endereco.ler(this) + ".\nTentando de novo.\n\nToque para mudar o endereço.", v -> trocarServidor());
        relogio.removeCallbacks(carregar);
        if (visivel) relogio.postDelayed(carregar, 5000);
    }

    private void mostrarRecado(String texto, View.OnClickListener aoTocar) {
        if (texto == null && !podeOuvir()) {
            texto = "O app precisa do microfone para reconhecer a música.\n\nToque para permitir.";
            aoTocar = v -> pedirMicrofone();
        }
        recado.setVisibility(texto == null ? View.GONE : View.VISIBLE);
        recado.setText(texto);
        recado.setOnClickListener(aoTocar);
    }

    // --- microfone ---
    private boolean podeOuvir() { return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED; }

    private void pedirMicrofone() {
        if (shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO)) requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, 1);
        else startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
    }

    @Override public void onRequestPermissionsResult(int pedido, String[] quais, int[] respostas) {
        if (podeOuvir()) Escutador.ligar(this);
        if (!falhou) mostrarRecado(null, null);
    }

    // --- servidor ---
    @Override protected void onNewIntent(Intent i) { seForTrocar(i); }

    private void seForTrocar(Intent i) { if (Escutador.SERVIDOR.equals(i.getAction())) trocarServidor(); }

    private void trocarServidor() {
        EditText campo = new EditText(this);
        campo.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        campo.setText(Endereco.ler(this));
        new AlertDialog.Builder(this).setTitle("Endereço do servidor").setView(campo).setNegativeButton("Cancelar", null)
                .setPositiveButton("Salvar", (d, b) -> {
                    if (!Endereco.gravar(this, campo.getText().toString())) {
                        trocarServidor();
                        return;
                    }
                    if (podeOuvir()) Escutador.ligar(this);
                    carregar();
                }).show();
    }

    // --- vida da tela ---
    @Override protected void onResume() {
        super.onResume();
        visivel = true;
        pagina.onResume();
        if (podeOuvir()) Escutador.ligar(this);      // a permissão pode ter vindo dos ajustes
        if (falhou) carregar();
        else mostrarRecado(null, null);
    }

    @Override protected void onPause() {
        visivel = false;
        relogio.removeCallbacks(carregar);           // tela apagada não precisa procurar o servidor. Quem ouve é o Escutador
        pagina.onPause();                            // fora da tela, a página descansa. O som continua
        super.onPause();
    }

    @Override public void onWindowFocusChanged(boolean foco) { if (foco) telaCheia(); }

    private void telaCheia() {
        if (hasWindowFocus()) tudo.setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    /** Voltar só esconde o app: ele continua ouvindo. Para fechar, tire dos recentes ou use o aviso. */
    @Override public void onBackPressed() { moveTaskToBack(true); }

    @Override protected void onDestroy() {
        relogio.removeCallbacksAndMessages(null);
        pagina.destroy();
        if (aberta == this) aberta = null;
        super.onDestroy();
    }
}
