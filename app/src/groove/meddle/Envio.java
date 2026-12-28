package groove.meddle;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/**
 * Manda o som ao servidor sem parar e se reconecta sozinho. Não usa nada do Android, para poder ser testado no computador.
 *
 * O microfone chama juntar(); outra linha de execução envia. Assim, rede lenta não faz o microfone perder som.
 * Os últimos 30 s ficam na memória. Ao reconectar, 20 s são mandados de novo, porque parte do que saiu daqui pode não ter
 * chegado. O servidor ignora o que já tem (ver servidor/celular.py).
 */
public final class Envio implements Runnable {
    public static final int TAXA = 16000;
    private static final int GUARDA = TAXA * 2 * 30, REPETE = TAXA * 2 * 20, PEDACO = TAXA / 10 * 2, FOLGA = TAXA * 2 * 2;     // folga: 2 s para a ligação se abrir sem o som mais velho sumir
    private static final long PRESO = 5000;

    private final String servidor, sessao = UUID.randomUUID().toString();
    private final int porta;
    private final byte[] anel = new byte[GUARDA];
    private long juntados, enviados;             // em bytes, desde que o app abriu
    private long escrevendoDesde;                // 0 quando não está esperando a rede
    private Socket ligacao;
    private boolean parado, ligado;

    public Envio(String servidor, int porta) {
        this.servidor = servidor;
        this.porta = porta;
    }

    /** Som em 16 bits, 1 canal, 16 kHz. */
    public synchronized void juntar(byte[] som, int quantos) {
        for (int i = 0; i < quantos; ) {
            int onde = (int) (juntados % GUARDA), n = Math.min(quantos - i, GUARDA - onde);
            System.arraycopy(som, i, anel, onde, n);
            juntados += n;
            i += n;
        }
        if (escrevendoDesde != 0 && agora() - escrevendoDesde > PRESO) fecharLigacao();   // a rede sumiu sem avisar
        notifyAll();
    }

    public synchronized boolean ligado() { return ligado; }

    public synchronized void parar() {
        parado = true;
        fecharLigacao();
        notifyAll();
    }

    @Override public void run() {
        long ultimaVez = agora();
        while (true) {
            long antes;
            synchronized (this) {
                if (parado) return;
                antes = enviados;
            }
            try {
                enviar();
            } catch (IOException | InterruptedException e) {
                // cai aqui quando o servidor desliga ou o Wi-Fi some
            }
            synchronized (this) {
                ligado = false;
                escrevendoDesde = 0;
                fecharLigacao();
                if (enviados > antes) ultimaVez = agora();
                // queda curta: insiste logo, para a música não sair da tela. Servidor desligado: poupa a bateria
                long ate = agora() + (agora() - ultimaVez < 60000 ? 1000 : 15000);
                try {
                    while (!parado && agora() < ate) wait(Math.max(1, ate - agora()));
                } catch (InterruptedException e) {
                    return;
                }
            }
        }
    }

    private void enviar() throws IOException, InterruptedException {
        Socket s = new Socket();
        synchronized (this) {
            while (!parado && juntados < PEDACO) wait();     // microfone ocupado: sem som, não troca a sessão no servidor
            if (parado) return;
            ligacao = s;
        }
        s.setSendBufferSize(32000);              // 1 s de som: se a rede some, a escrita trava logo e dá para perceber
        s.connect(new InetSocketAddress(servidor, porta), 3000);
        s.setTcpNoDelay(true);
        OutputStream saida = s.getOutputStream();
        long posicao;
        synchronized (this) {
            posicao = Math.max(0, Math.max(enviados - REPETE, juntados - GUARDA + FOLGA));
        }
        escrever(saida, ("POST /som?sessao=" + sessao + "&inicio=" + posicao / 2 + " HTTP/1.1\r\nHost: " + servidor + ":" + porta
                + "\r\nX-Meddle-Groove: 1\r\nContent-Type: application/octet-stream\r\nTransfer-Encoding: chunked\r\n\r\n")
                .getBytes(StandardCharsets.US_ASCII));
        byte[] tamanho = (Integer.toHexString(PEDACO) + "\r\n").getBytes(StandardCharsets.US_ASCII);
        byte[] pedaco = new byte[tamanho.length + PEDACO + 2];
        System.arraycopy(tamanho, 0, pedaco, 0, tamanho.length);
        pedaco[pedaco.length - 2] = '\r';
        pedaco[pedaco.length - 1] = '\n';
        while (true) {
            synchronized (this) {
                while (!parado && juntados - posicao < PEDACO) wait();
                if (parado) return;
                if (juntados - posicao > GUARDA) throw new IOException("a rede não acompanhou");
                for (int i = 0; i < PEDACO; ) {
                    int onde = (int) ((posicao + i) % GUARDA), n = Math.min(PEDACO - i, GUARDA - onde);
                    System.arraycopy(anel, onde, pedaco, tamanho.length + i, n);
                    i += n;
                }
            }
            if (s.getInputStream().available() > 0) throw new IOException("o servidor encerrou");
            escrever(saida, pedaco);
            posicao += PEDACO;
            synchronized (this) {
                enviados = Math.max(enviados, posicao);
                ligado = true;
            }
        }
    }

    private void escrever(OutputStream saida, byte[] dados) throws IOException {
        synchronized (this) { escrevendoDesde = agora(); }
        saida.write(dados);
        synchronized (this) { escrevendoDesde = 0; }
    }

    private void fecharLigacao() {
        if (ligacao == null) return;
        try {
            ligacao.close();
        } catch (IOException e) {
            // já estava fechada
        }
        ligacao = null;
    }

    private static long agora() { return System.nanoTime() / 1000000 + 1; }
}
