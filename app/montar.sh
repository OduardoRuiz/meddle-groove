#!/bin/bash
# Monta o app sem Gradle: bash app/montar.sh
# Precisa, em ferramentas/android, do JDK 17 (jdk/), do Android Platform 35 (platform/) e do Build-tools 35 (build-tools/).
# A chave que assina fica em dados/app, fora do Git. Sem ela não dá para atualizar o app, só desinstalar e instalar: entra no backup.
set -e
cd "$(dirname "$0")/.."
F=ferramentas/android M=$F/montagem C=dados/app
JAVA=$(ls -d $F/jdk/*/bin) B=$(ls -d $F/build-tools/*/) API=$(ls $F/platform/*/android.jar)
rm -rf $M && mkdir -p $M/classes $M/java $C
if [ ! -f $C/chave.jks ]; then
    head -c 24 /dev/urandom | base64 | tr -d '/+=\n' > $C/senha.txt
    "$JAVA/keytool" -genkeypair -keystore $C/chave.jks -storepass:file $C/senha.txt -alias app -keyalg RSA -keysize 3072 -validity 20000 -dname "CN=Meddle Groove"
fi
N=$(git rev-list --count HEAD)
"$B/aapt2" compile --dir app/res -o $M/res.zip
"$B/aapt2" link -I $API --manifest app/AndroidManifest.xml --min-sdk-version 26 --target-sdk-version 29 --version-code $N --version-name 0.$N \
    --java $M/java -o $M/cru.apk $M/res.zip
"$JAVA/javac" -encoding UTF-8 -Xlint:all,-options,-deprecation --release 11 -cp $API -d $M/classes $(find app/src $M/java -name '*.java')
"$JAVA/java" -cp "$B/lib/d8.jar" com.android.tools.r8.D8 --release --min-api 26 --lib $API --output $M $(find $M/classes -name '*.class')
"$JAVA/jar" uf $M/cru.apk -C $M classes.dex
"$B/zipalign" -f 4 $M/cru.apk $M/alinhado.apk
"$JAVA/java" -jar "$B/lib/apksigner.jar" sign --ks $C/chave.jks --ks-pass file:$C/senha.txt --out $F/meddle-groove.apk $M/alinhado.apk
"$JAVA/java" -jar "$B/lib/apksigner.jar" verify --min-sdk-version 26 $F/meddle-groove.apk
ls -l $F/meddle-groove.apk
