package groove.meddle;

import android.content.Context;

/** Onde está o servidor, no formato máquina:porta. Fica guardado no app, para trocar sem reinstalar. */
final class Endereco {
    private static final String PADRAO = "127.0.0.1:8770";   // pelo cabo USB, com adb reverse

    private Endereco() { }

    static String ler(Context c) { return c.getSharedPreferences("app", Context.MODE_PRIVATE).getString("servidor", PADRAO); }

    /** Devolve false se não parece um endereço. */
    static boolean gravar(Context c, String texto) {
        String limpo = texto.trim().replaceFirst("^http://", "").replaceFirst("/.*$", "");
        if (limpo.matches("[A-Za-z0-9.-]+")) limpo += ":8770";
        if (!limpo.matches("[A-Za-z0-9.-]+:[0-9]{1,5}") || porta(limpo) < 1 || porta(limpo) > 65535) return false;
        c.getSharedPreferences("app", Context.MODE_PRIVATE).edit().putString("servidor", limpo).apply();
        return true;
    }

    static String maquina(String endereco) { return endereco.substring(0, endereco.indexOf(':')); }

    static int porta(String endereco) { return Integer.parseInt(endereco.substring(endereco.indexOf(':') + 1)); }
}
