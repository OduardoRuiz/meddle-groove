package groove.meddle;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.net.wifi.WifiManager;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.Process;
import android.util.Log;

/** Ouve o microfone e manda ao servidor, com a tela do app aberta ou não. Só para quando o dono fecha o app. */
public final class Escutador extends Service {
    static final String FECHAR = "fechar", SERVIDOR = "servidor";
    private static final int PEDACO = Envio.TAXA / 10 * 2;
    private PowerManager.WakeLock acordado;
    private WifiManager.WifiLock wifi;
    private volatile Ouvinte ouvinte;

    static void ligar(Context c) { c.startForegroundService(new Intent(c, Escutador.class)); }

    @Override public void onCreate() {
        NotificationChannel canal = new NotificationChannel("ouvindo", "Ouvindo", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(canal);
        acordado = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "meddle:ouvindo");
        acordado.acquire();
        wifi = getApplicationContext().getSystemService(WifiManager.class).createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "meddle:ouvindo");
        wifi.acquire();
    }

    @Override public int onStartCommand(Intent pedido, int opcoes, int id) {
        startForeground(1, aviso());
        if (pedido != null && FECHAR.equals(pedido.getAction())) {
            Tela.fechar();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            stopSelf();               // a permissão foi tirada nos ajustes: não gastar bateria sem ouvir nada
            return START_NOT_STICKY;
        }
        String endereco = Endereco.ler(this);
        if (ouvinte == null || !ouvinte.endereco.equals(endereco)) {
            if (ouvinte != null) ouvinte.parar();
            ouvinte = new Ouvinte(endereco, ouvinte);
            ouvinte.start();
        }
        return START_STICKY;      // se o Android fechar por falta de memória, volta sozinho
    }

    private Notification aviso() {
        PendingIntent abrir = PendingIntent.getActivity(this, 0, new Intent(this, Tela.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent trocar = PendingIntent.getActivity(this, 1, new Intent(this, Tela.class).setAction(SERVIDOR), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent fechar = PendingIntent.getService(this, 2, new Intent(this, Escutador.class).setAction(FECHAR), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "ouvindo").setSmallIcon(R.drawable.aviso).setColor(0xFF43B8AC)
                .setContentTitle("Ouvindo a música do ambiente").setContentIntent(abrir).setOngoing(true).setShowWhen(false)
                .addAction(new Notification.Action.Builder(null, "Fechar", fechar).build())
                .addAction(new Notification.Action.Builder(null, "Servidor", trocar).build()).build();
    }

    /** O dono tirou o app da lista de recentes. */
    @Override public void onTaskRemoved(Intent i) { stopSelf(); }

    @Override public void onDestroy() {
        if (ouvinte != null) ouvinte.parar();
        wifi.release();
        acordado.release();
    }

    @Override public IBinder onBind(Intent i) { return null; }

    private static final class Ouvinte extends Thread {
        final String endereco;
        private Thread anterior;
        private volatile boolean parado;

        Ouvinte(String endereco, Thread anterior) {
            super("ouvinte");
            this.endereco = endereco;
            this.anterior = anterior;
        }

        void parar() {
            parado = true;
            interrupt();
        }

        @Override public void run() {
            Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
            try {
                if (anterior != null) anterior.join(2000);     // espera o outro soltar o microfone
            } catch (InterruptedException e) {
                // parar() chamou
            }
            anterior = null;
            while (!parado) {
                Envio envio = new Envio(Endereco.maquina(endereco), Endereco.porta(endereco));   // um por abertura: som parado e retomado não é contínuo
                try {
                    new Thread(envio, "envio").start();
                    ouvir(envio);
                } catch (RuntimeException e) {
                    Log.w("Meddle", "microfone", e);
                } finally {
                    envio.parar();
                }
                try {
                    if (!parado) sleep(3000);
                } catch (InterruptedException e) {
                    // parar() chamou
                }
            }
        }

        private void ouvir(Envio envio) {
            int minimo = AudioRecord.getMinBufferSize(Envio.TAXA, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            // VOICE_RECOGNITION: o Android manda não mexer no volume nem cortar ruído, o que estragaria a música
            AudioRecord microfone = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, Envio.TAXA, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(minimo, PEDACO * 20));
            try {
                microfone.startRecording();
                byte[] som = new byte[PEDACO];
                while (!parado) {
                    int n = microfone.read(som, 0, som.length);
                    if (n <= 0) {
                        Log.w("Meddle", "microfone parou: " + n);
                        return;
                    }
                    envio.juntar(som, n);
                }
            } finally {
                microfone.release();
            }
        }
    }
}
