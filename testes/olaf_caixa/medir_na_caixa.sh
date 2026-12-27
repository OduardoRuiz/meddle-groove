# Medidas feitas na TV Box 3 em 26/12/2026. Roda na caixa, em /root/olaf-teste, com mini_arm2 (= mini_arm), L290/data.mdb, j/*.raw (janelas de 10 s) e teste2.raw.
cd /root/olaf-teste; T=/sys/class/thermal/thermal_zone0/temp; frio(){ sync; dd of=L290/data.mdb oflag=nocache conv=notrunc,fdatasync count=0 2>/dev/null; }
( while sleep 1; do t=$(cat $T); echo "$t $(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo) $(awk '/VmHWM/{print int($2/1024)}' /proc/$(pgrep mini_arm|head -1)/status 2>/dev/null)" >> medida3.txt; [ $t -ge 90000 ] && pkill mini_arm; done ) & G=$!
for i in 050 110; do frio; echo -n "SEM AJUSTE, triplas 2: "; COM_ANTECIPACAO=1 TRIPLAS=2 ./mini_arm2 consultar L290 1 j/$i.raw | cut -f2,3,7; frio; echo -n "COM AJUSTE, triplas 2: "; TRIPLAS=2 ./mini_arm2 consultar L290 1 j/$i.raw | cut -f2,3,7; done
frio; TRIPLAS=2 ./mini_arm2 consultar L290 1 j/*.raw > seq2t.txt
echo APRENDER; frio; ls -l L290/data.mdb | cut -c20-60; for i in 1 2; do timeout 150 ./mini_arm2 guardar L290 teste2.raw aprender-$i; done; ls -l L290/data.mdb | cut -c20-60
kill $G; awk '{if($1>t)t=$1; if(!m||$2<m)m=$2; if($3>s)s=$3} END{print "temp max",t/1000,"mem disponivel min",m,"MB; programa",s,"MB"}' medida3.txt
