#!/bin/bash
# Compila o reconhecedor da biblioteca para este PC (Windows) e para a TV Box (Linux ARM de 32 bits).
# Antes, ponha em ferramentas/: o Zig 0.17.1 (pasta zig) e o código do Olaf 4.1.2 (pasta olaf-4.1.2).
set -e
AQUI=$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd)); F="$AQUI/../../ferramentas"; Z=$(ls "$F"/zig/zig* | head -1); cd "$F/olaf-4.1.2"
export ZIG_LOCAL_CACHE_DIR="$F/.cache" ZIG_GLOBAL_CACHE_DIR="$F/.cache"
# Consertos no Olaf, explicados em testes/olaf_caixa/compilar.sh
sed -i 's/size_t mapsize = (size_t)(1024\*1024) \* (size_t)(1024\*1024);/mdb_size_t mapsize = (mdb_size_t)1 << 40;/' src/olaf_db.c
grep -q 'MEDDLE' src/olaf_db.c || sed -i 's|^\tCloseHandle(dir);|\tif(!status \&\& !strncmp(*path,"\\\\\\\\?\\\\",4)) memmove(*path,*path+4,strlen(*path+4)+1); /* MEDDLE */\n\tCloseHandle(dir);|' src/olaf_db.c
grep -q 'MEDDLE' src/vendored/lmdb/mdb.c || sed -i 's/^\taddr = mmap(NULL, len, PROT_READ, MAP_SHARED, env->me_fd, off); \\$/&\n\tif (addr != MAP_FAILED \&\& !getenv("COM_ANTECIPACAO")) madvise(addr, len, MADV_RANDOM); \/* MEDDLE *\/ \\/' src/vendored/lmdb/mdb.c
[ "$(cat src/olaf_db.c src/vendored/lmdb/mdb.c | grep -c 'mdb_size_t)1 << 40\|MEDDLE')" = 3 ] || { echo "os consertos não entraram: confira a versão do Olaf"; exit 1; }
FONTES="src/vendored/pffft/pffft.c src/vendored/lmdb/midl.c src/vendored/lmdb/mdb.c src/vendored/c-algorithms/hash-table.c
src/olaf_max_filter_perceptual_van_herk.c src/olaf_fp_file_writer.c src/olaf_db.c src/olaf_db_id.c src/olaf_fp_db_writer.c src/olaf_fp_db_writer_cache.c
src/olaf_features.c src/olaf_ep_extractor.c src/olaf_fp_extractor.c src/olaf_reader_stream.c src/olaf_fp_matcher.c src/olaf_config.c src/olaf_runner.c
src/olaf_stream_processor.c src/olaf_spectral_frontend.c src/olaf_log_peaks.c src/olaf_geometry.c src/olaf_diagnostics.c src/olaf_gabor.c $(ls src/vendored/gbr/src/*.c)"
C="-O2 -std=gnu11 -w -DOLAF_GABOR -Isrc -Isrc/vendored/lmdb -Isrc/vendored/pffft -Isrc/vendored/c-algorithms -Isrc/vendored/gbr/src"
"$Z" cc -target x86_64-windows-gnu $C $FONTES "$AQUI/meddle_olaf.c" -lntdll -o "$F/meddle_olaf.exe"
"$Z" cc -target arm-linux-gnueabihf.2.41 -mcpu=cortex_a7 -DMDB_VL32 -D_FILE_OFFSET_BITS=64 $C $FONTES "$AQUI/meddle_olaf.c" -lm -lpthread -o "$F/meddle_olaf_arm"
ls -l "$F"/meddle_olaf*
