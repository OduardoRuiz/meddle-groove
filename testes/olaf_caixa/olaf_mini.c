/* Olaf mínimo do Meddle Groove: só o modo "robust", com os mesmos ajustes do programa oficial 4.1.2.
 * Olaf é AGPL-3.0 (Joren Six). Áudio de entrada: float 32 bits, 16 kHz, mono, sem cabeçalho.
 *   guardar  BANCO  audio.raw id [audio.raw id ...]
 *   consultar BANCO REPETICOES audio.raw [...]     uma linha por consulta, com tempo e leituras do banco
 *   chaves   BANCO  saida.bin                      copia todas as impressões (chave, valor)
 *   encher   BANCO  chaves.bin COPIAS ordenado|musica   biblioteca sintética grande (musica = grava uma por vez, como no uso real)
 *   cru      BANCO  chaves.bin                     grava as impressões como estão
 *   ouvir    BANCO  consultas.bin JANELA_S         consulta com impressões já prontas (id = música certa)
 * A variável MIN_SCORE troca a nota de corte (padrão 0.01) e TRIPLAS, as combinações por ponto na consulta (padrão 5). */
#include "olaf_geometry.h"
#include "olaf_runner.h"
static struct Olaf_Alignment_Stats ult;
static void fim_alinhamento(Olaf_Alignment *a){ if(a) ult=olaf_alignment_stats(a); olaf_alignment_destroy(a); }
#define olaf_alignment_destroy fim_alinhamento
#include "olaf_gabor.c"
#undef olaf_alignment_destroy
#ifdef _WIN32
#include <windows.h>
static double agora(void){ LARGE_INTEGER c,f; QueryPerformanceCounter(&c); QueryPerformanceFrequency(&f); return 1000.0*c.QuadPart/f.QuadPart; }
#else
static double agora(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return 1000.0*t.tv_sec+t.tv_nsec/1e6; }
#endif
typedef struct { uint64_t k,v; } Par;

static struct Olaf_Alignment_Result melhor_r; static char melhor_p[512]; static double passo;
static void recebe(const struct Olaf_Alignment_Result *r,const char *p,double s){
    if(r->count && (!melhor_r.count || r->score>melhor_r.score)){ melhor_r=*r; snprintf(melhor_p,sizeof melhor_p,"%s",p?p:""); passo=s; }
}
static Olaf_Config *ajustes(const char *db){
    Olaf_Config *c=olaf_config_default(); c->dbFolder=(char*)db;
    c->searchRange=5; c->filterSizeTime=32; c->halfFilterSizeTime=16; c->filterSizeFrequency=13; c->halfFilterSizeFrequency=6;
    c->minEventPointMagnitude=0.00001f; c->minFrequencyBin=0; return c;
}
static Olaf_Gabor_Config robust(void){
    const char *m=getenv("MIN_SCORE");
    Olaf_Gabor_Config g={.strategy=OLAF_GEOMETRY_INVARIANT,.bands=36,.low=100,.high=4000,.reference=440,
        .threshold=m?atof(m):0.01,.lookup=OLAF_LOOKUP_ADAPTIVE,.index_triplets=2,.query_triplets=getenv("TRIPLAS")?atoi(getenv("TRIPLAS")):5}; return g;
}
static Par *ler(const char *p,size_t *n){
    FILE *f=fopen(p,"rb"); if(!f){perror(p);exit(1);} fseek(f,0,SEEK_END); *n=(size_t)ftell(f)/sizeof(Par); rewind(f);
    Par *x=malloc(*n*sizeof(Par)+1); if(!x||fread(x,sizeof(Par),*n,f)!=*n){perror("ler");exit(1);} fclose(f); return x;
}
static int cmp(const void *a,const void *b){ const Par *x=a,*y=b; if(x->k!=y->k) return x->k<y->k?-1:1; return (x->v>y->v)-(x->v<y->v); }
static int cmpq(const void *a,const void *b){ const Par *x=a,*y=b; uint32_t i=(uint32_t)x->v,j=(uint32_t)y->v; if(i!=j) return i<j?-1:1;
    if(x->v!=y->v) return x->v<y->v?-1:1; return (x->k>y->k)-(x->k<y->k); }
static uint64_t sem=88172645463325252ull;
static uint64_t rnd(void){ sem^=sem<<13; sem^=sem>>7; sem^=sem<<17; return sem; }
static int entre(int a,int b){ return a+(int)(rnd()%(uint64_t)(b-a+1)); }
/* Mesma forma (d,e) de uma impressão real, com faixa, proporção e duração mexidas: conserva a quantidade por região da busca. */
static uint64_t mexe(uint64_t k){
    struct Olaf_Triplet t; uint64_t n;
    if(!olaf_triplet_decode(k,&t)) return k;
    for(int i=0;i<8;i++){ struct Olaf_Triplet u=t; int s=entre(-6,6); u.a+=s;u.b+=s;u.c+=s; u.span+=entre(-4,4); u.middle+=entre(-2,2);
        if(olaf_triplet_encode(&u,&n)) return n; }
    return k;
}
/* Cada música sintética junta 8 trechos de 30 s (4 min). */
static Par copia(Par p,int c,uint32_t mus){ Par r; r.k=mexe(p.k); uint32_t q=(uint32_t)(p.v>>32)%3750+3750u*(c%8);
    r.v=((uint64_t)q<<32)|(3000000000u+(uint32_t)(c/8)*1000u+mus); return r; }

int main(int n,char **v){
    if(n<4){ fprintf(stderr,"veja o uso no começo do olaf_mini.c\n"); return 2; }
    const char *cmd=v[1]; Olaf_Config *c=ajustes(v[2]); Olaf_Gabor_Config g=robust(); Olaf_Gabor_Stats st;
    if(!strcmp(cmd,"guardar")){
        for(int i=3;i+1<n;i+=2){ double t=agora(); Olaf_DB *d=olaf_db_new(v[2],false);
            if(!olaf_gabor_run(&g,c,OLAF_RUNNER_MODE_STORE,v[i],v[i+1],d,NULL,NULL,NULL,&st)){fprintf(stderr,"falhou %s\n",v[i]);return 1;}
            olaf_db_destroy(d); printf("guardou %s %.1fs %u impressoes %.0f ms\n",v[i+1],st.duration,(unsigned)st.fingerprints,agora()-t); }
        return 0;
    }
    if(!strcmp(cmd,"consultar")){
        int rep=atoi(v[3]); Olaf_DB *aberto=olaf_db_new(v[2],true);
        for(int r=0;r<rep;r++) for(int i=4;i<n;i++){
            double t=agora(); Olaf_DB *d=olaf_db_new(v[2],true); memset(&melhor_r,0,sizeof melhor_r); melhor_p[0]=0;
            if(!olaf_gabor_run(&g,c,OLAF_RUNNER_MODE_QUERY,v[i],"q",d,NULL,NULL,recebe,&st)){fprintf(stderr,"falhou %s\n",v[i]);return 1;}
            olaf_db_destroy(d); t=agora()-t; double q0=passo*melhor_r.query_start;
            printf("%s\t%s\t%.6f\t%u\t%.4f\t%.6f\t%.0f\t%.0f\t%.0f\t%.0f\t%.0f\n",v[i],melhor_r.count?melhor_p:"-",melhor_r.score,(unsigned)melhor_r.count,
                melhor_r.count?melhor_r.offset*passo+melhor_r.time_factor*q0-q0:0,melhor_r.time_factor,t,(double)ult.scans,(double)ult.hits,(double)ult.suppressed_ranges,(double)ult.dropped_hits);
            fflush(stdout); }
        olaf_db_destroy(aberto); return 0;
    }
    if(!strcmp(cmd,"chaves")){
        size_t cap=6000000,q; Olaf_DB *d=olaf_db_new(v[2],true); struct Olaf_DB_Hit *h=malloc(cap*sizeof *h);
        q=olaf_db_range(d,0,UINT64_MAX,h,cap); if(q>cap){fprintf(stderr,"nao coube\n");return 1;}
        FILE *f=fopen(v[3],"wb"); for(size_t i=0;i<q;i++){Par p={h[i].key,h[i].value}; fwrite(&p,sizeof p,1,f);} fclose(f); olaf_db_destroy(d);
        printf("%u impressoes\n",(unsigned)q); return 0;
    }
    if(!strcmp(cmd,"cru")){ size_t q; Par *x=ler(v[3],&q); Olaf_DB *d=olaf_db_new(v[2],false);
        for(size_t i=0;i<q;i++) olaf_db_store(d,&x[i].k,&x[i].v,1); olaf_db_destroy(d); printf("%u impressoes\n",(unsigned)q); return 0; }
    if(!strcmp(cmd,"encher")){
        size_t q; Par *x=ler(v[3],&q); int cop=atoi(v[4]); double t=agora(),total=0; Olaf_DB *d=olaf_db_new(v[2],false);
        /* numera as músicas da amostra */
        uint32_t ids[1000]; int ni=0; uint32_t *mus=malloc(q*4);
        for(size_t i=0;i<q;i++){ uint32_t id=(uint32_t)x[i].v; int j=0; while(j<ni&&ids[j]!=id) j++; if(j==ni) ids[ni++]=id; mus[i]=(uint32_t)j; }
        if(!strcmp(v[5],"ordenado")){
            for(size_t a=0;a<q;){ size_t b=a; while(b<q && x[b].k>>26==x[a].k>>26) b++;
                size_t m=(b-a)*cop,w=0; Par *o=malloc(m*sizeof *o); if(!o){fprintf(stderr,"memoria\n");return 1;}
                for(size_t i=a;i<b;i++) for(int e=0;e<cop;e++) o[w++]=copia(x[i],e,mus[i]);
                qsort(o,m,sizeof *o,cmp); for(size_t i=0;i<m;i++) olaf_db_store(d,&o[i].k,&o[i].v,1);
                free(o); total+=m; a=b;
                if((uint64_t)(total/2e7)!=(uint64_t)((total-m)/2e7)){ olaf_db_destroy(d); d=olaf_db_new(v[2],false); fprintf(stderr,"%.0f M, %.0f s\n",total/1e6,(agora()-t)/1000); }
            }
        } else {
            for(int base=0;base<cop;base+=8) for(int j=0;j<ni;j++){
                for(size_t i=0;i<q;i++) if(mus[i]==(uint32_t)j) for(int e=base;e<base+8&&e<cop;e++){ Par p=copia(x[i],e,mus[i]); olaf_db_store(d,&p.k,&p.v,1); total++; }
                olaf_db_destroy(d); d=olaf_db_new(v[2],false); }
        }
        olaf_db_destroy(d); printf("%.0f impressoes em %.0f s\n",total,(agora()-t)/1000); return 0;
    }
    if(!strcmp(cmd,"ouvir")){
        size_t q; Par *x=ler(v[3],&q); qsort(x,q,sizeof *x,cmpq); uint32_t jan=(uint32_t)(atof(v[4])*125);
        int tot=0,ok=0,err=0,falsa[4]={0}; double pior=0,tt=0,sc=0,su=0,hi=0; Olaf_DB *d=olaf_db_new(v[2],true);
        for(size_t a=0;a<q;){ uint32_t id=(uint32_t)x[a].v; size_t b=a; while(b<q&&(uint32_t)x[b].v==id) b++;
            for(uint32_t ini=0;ini+jan<=3750;ini+=jan){ double t=agora(); Olaf_Alignment *al=olaf_alignment_new(d,OLAF_GEOMETRY_INVARIANT,36,5);
                olaf_alignment_set_lookup(al,OLAF_LOOKUP_ADAPTIVE);
                for(size_t i=a;i<b;i++){ uint32_t f=(uint32_t)(x[i].v>>32); if(f>=ini&&f<ini+jan) if(!olaf_alignment_add(al,x[i].k,f-ini)){fprintf(stderr,"erro na busca\n");return 1;} }
                struct Olaf_Alignment_Result r[50]; size_t nr=olaf_alignment_results_timed(al,r,50,0.008,6); struct Olaf_Alignment_Stats s=olaf_alignment_stats(al);
                double lim=g.threshold; size_t w=0; for(size_t i=0;i<nr;i++) if(r[i].count>=6) r[w++]=r[i]; /* mesmo mínimo do oficial */
                nr=w; size_t m=0; double outra=0; for(size_t i=0;i<nr;i++){ if(r[i].score>r[m].score) m=i; if(r[i].id!=id && r[i].score>outra) outra=r[i].score; }
                if(outra>pior) pior=outra; falsa[0]+=outra>=.003; falsa[1]+=outra>=.01; falsa[2]+=outra>=.02; falsa[3]+=outra>=.05;
                tot++; if(nr&&r[m].score>=lim){ if(r[m].id==id) ok++; else err++; }
                tt+=agora()-t; sc+=s.scans; su+=s.suppressed_ranges; hi+=s.hits; olaf_alignment_destroy(al); }
            a=b; }
        printf("janelas %d  certas %d (%.1f%%)  erradas %d  %.0f ms, %.0f faixas lidas, %.0f achados, %.1f%% faixas puladas\n",tot,ok,100.0*ok/tot,err,tt/tot,sc/tot,hi/tot,100*su/sc);
        /* como se a música certa não estivesse na biblioteca */
        printf("  sem a musica certa: maior nota de outra %.4f; aceitaria errada com corte 0,003: %d  0,01: %d  0,02: %d  0,05: %d de %d\n",pior,falsa[0],falsa[1],falsa[2],falsa[3],tot);
        return 0;
    }
    fprintf(stderr,"comando desconhecido\n"); return 2;
}
