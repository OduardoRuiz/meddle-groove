import groove.meddle.Envio;
import java.io.DataInputStream;
import java.io.EOFException;
import java.io.FileInputStream;

/** Faz de conta que é o celular: manda um arquivo de som cru (16 bits, 1 canal, 16 kHz) no ritmo do microfone. */
public class EnviaSom {
    public static void main(String[] a) throws Exception {
        Envio envio = new Envio(a[0], Integer.parseInt(a[1]));
        new Thread(envio).start();
        byte[] pedaco = new byte[3200];
        long comeco = System.nanoTime();
        try (DataInputStream som = new DataInputStream(new FileInputStream(a[2]))) {
            for (long n = 1; ; n++) {
                som.readFully(pedaco);
                Thread.sleep(Math.max(0, n * 100 - (System.nanoTime() - comeco) / 1000000));
                envio.juntar(pedaco, pedaco.length);
            }
        } catch (EOFException fim) {
            Thread.sleep(500);
        }
        envio.parar();
    }
}
