/* Biblioteca de sons do Meddle Groove, em cima do Olaf 4.1.2 (AGPL-3.0, Joren Six), no modo "robust".
 * O som entra pela entrada padrão: inteiros de 16 bits, 16 kHz, mono. Nada de áudio passa pelo disco.
 *   meddle_olaf guardar   BANCO ID           grava a impressão com esse número
 *   meddle_olaf consultar BANCO COMBINACOES  uma linha por candidata, da melhor para a pior:
 *                                            id  nota  acertos  posição no começo do som (s)  velocidade
 * COMBINACOES por ponto: 5 no PC; 2 na TV Box, bem mais rápido e quase igual (ver testes/olaf_caixa). */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "olaf_geometry.h"
#include "olaf_runner.h"
#include "olaf_gabor.h"

static int som(void *nada, float *saida, int quantas) {
    static int16_t b[4096];
    (void)nada;
    if (quantas > 4096) quantas = 4096;
    size_t n = fread(b, sizeof *b, (size_t)quantas, stdin);
    if (ferror(stdin)) return -1;
    for (size_t i = 0; i < n; i++) saida[i] = b[i] / 32768.0f;
    return (int)n;
}

static void achou(const struct Olaf_Alignment_Result *r, const char *caminho, double passo) {
    (void)caminho;
    if (r->count) printf("%u\t%.6f\t%u\t%.4f\t%.6f\n", (unsigned)r->id, r->score, (unsigned)r->count, r->offset * passo, r->time_factor);
}

int main(int n, char **v) {
    int guardar = n == 4 && !strcmp(v[1], "guardar"), consultar = n == 4 && !strcmp(v[1], "consultar");
    if (!guardar && !consultar) { fprintf(stderr, "uso: meddle_olaf guardar BANCO ID | consultar BANCO COMBINACOES\n"); return 2; }
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
#endif
    Olaf_Config *c = olaf_config_default();
    c->dbFolder = v[2];
    c->searchRange = 5; c->filterSizeTime = 32; c->halfFilterSizeTime = 16; c->filterSizeFrequency = 13; c->halfFilterSizeFrequency = 6;
    c->minEventPointMagnitude = 0.00001f; c->minFrequencyBin = 0;
    c->pcmRead = som;
    Olaf_Gabor_Config g = {.strategy = OLAF_GEOMETRY_INVARIANT, .bands = 36, .low = 100, .high = 4000, .reference = 440, .threshold = 0.01,
                           .lookup = OLAF_LOOKUP_ADAPTIVE, .index_triplets = 2, .query_triplets = consultar ? atoi(v[3]) : 5};
    Olaf_Gabor_Stats st;
    Olaf_DB *d = olaf_db_new(v[2], consultar);
    if (!d) { fprintf(stderr, "não abri o banco %s\n", v[2]); return 1; }
    /* o caminho "memoria" não é aberto; só diz ao Olaf que o som tem fim, e não é ao vivo */
    if (!olaf_gabor_run(&g, c, guardar ? OLAF_RUNNER_MODE_STORE : OLAF_RUNNER_MODE_QUERY, "memoria", guardar ? v[3] : "consulta",
                        d, NULL, NULL, consultar ? achou : NULL, &st)) { fprintf(stderr, "o Olaf falhou\n"); return 1; }
    olaf_db_destroy(d);
    if (guardar) printf("%.1f\t%u\n", st.duration, (unsigned)st.fingerprints);
    return 0;
}
