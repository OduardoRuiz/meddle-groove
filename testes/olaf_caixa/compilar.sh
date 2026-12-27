#!/bin/bash
# Uso: compilar.sh PASTA_DO_OLAF_4.1.2 caminho/zig.exe PASTA_DE_SAIDA   (Zig 0.17.1)
set -e
AQUI=$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd)); Z="$2"; mkdir -p "$3"; O=$(cd "$3" && (pwd -W 2>/dev/null || pwd)); cd "$1"
# Consertos: (1) o tamanho máximo do banco estourava para 0 em 32 bits; (2) no Windows o caminho "\\?\" não aceita "/data.mdb".
sed -i 's/size_t mapsize = (size_t)(1024\*1024) \* (size_t)(1024\*1024);/mdb_size_t mapsize = (mdb_size_t)1 << 40;/' src/olaf_db.c
grep -q 'MEDDLE' src/olaf_db.c || sed -i 's|^\tCloseHandle(dir);|\tif(!status \&\& !strncmp(*path,"\\\\\\\\?\\\\",4)) memmove(*path,*path+4,strlen(*path+4)+1); /* MEDDLE */\n\tCloseHandle(dir);|' src/olaf_db.c
# (3) no cartão de memória, a leitura antecipada do Linux puxa 128 KB para cada 4 KB usados. COM_ANTECIPACAO=1 volta ao normal.
grep -q 'MEDDLE' src/vendored/lmdb/mdb.c || sed -i 's/^\taddr = mmap(NULL, len, PROT_READ, MAP_SHARED, env->me_fd, off); \\$/&\n\tif (addr != MAP_FAILED \&\& !getenv("COM_ANTECIPACAO")) madvise(addr, len, MADV_RANDOM); \/* MEDDLE *\/ \\/' src/vendored/lmdb/mdb.c
grep -c 'mdb_size_t)1 << 40\|MEDDLE' src/olaf_db.c
F="src/vendored/pffft/pffft.c src/vendored/lmdb/midl.c src/vendored/lmdb/mdb.c src/vendored/c-algorithms/hash-table.c
src/olaf_max_filter_perceptual_van_herk.c src/olaf_fp_file_writer.c src/olaf_db.c src/olaf_db_id.c src/olaf_fp_db_writer.c src/olaf_fp_db_writer_cache.c
src/olaf_features.c src/olaf_ep_extractor.c src/olaf_fp_extractor.c src/olaf_reader_stream.c src/olaf_fp_matcher.c src/olaf_config.c src/olaf_runner.c
src/olaf_stream_processor.c src/olaf_spectral_frontend.c src/olaf_log_peaks.c src/olaf_geometry.c src/olaf_diagnostics.c $(ls src/vendored/gbr/src/*.c)"
C="-O2 -std=gnu11 -w -DOLAF_GABOR -Isrc -Isrc/vendored/lmdb -Isrc/vendored/pffft -Isrc/vendored/c-algorithms -Isrc/vendored/gbr/src"
# MDB_VL32 em tudo nas versões de 32 bits: sem ele o LMDB compara só metade de cada valor.
"$Z" cc -target x86_64-windows-gnu $C $F "$AQUI/olaf_mini.c" -lntdll -o "$O/mini64.exe" & p1=$!
"$Z" cc -target x86-windows-gnu -DMDB_VL32 $C $F "$AQUI/olaf_mini.c" -lntdll -o "$O/mini32.exe" & p2=$!
wait $p1; wait $p2
# _FILE_OFFSET_BITS: sem ele o Linux de 32 bits não abre arquivo acima de 2 GB.
"$Z" cc -target arm-linux-gnueabihf.2.41 -mcpu=cortex_a7 -DMDB_VL32 -D_FILE_OFFSET_BITS=64 $C $F "$AQUI/olaf_mini.c" -lm -lpthread -o "$O/mini_arm"
ls -l "$O"
