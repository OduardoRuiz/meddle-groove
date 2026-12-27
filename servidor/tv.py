"""O botão "TV": acha a TV LG na rede de casa e manda o navegador dela abrir a nossa tela.

A LG aceita pedidos por WebSocket (SSAP). Na primeira vez ela pergunta na tela se pode, e devolve uma chave, que fica em dados/tv.json.
Só pedimos para abrir página: nada de volume, canal ou desligar. O endereço aberto é sempre o deste servidor, nunca vem de quem apertou."""
import asyncio
import json
import logging
import os
import socket
import time
from pathlib import Path

import aiohttp

log = logging.getLogger(__name__)
TIPO = "urn:lge-com:service:webos-second-screen:1"
PORTAS = (("wss", 3001), ("ws", 3000))       # as mais novas só aceitam a primeira, com um certificado feito por elas mesmas
RESPOSTA, ACEITE = 6, 60                     # segundos: para cada resposta da TV, e para alguém aceitar nela
ABERTA, PERGUNTA, SEM_TV, RECUSOU, FALHOU = "aberta", "pergunta", "sem_tv", "recusou", "falhou"


def procurar(espera=2.5):
    """Os endereços das TVs LG ligadas, na ordem em que responderam."""
    achadas = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        pergunta = f'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: {TIPO}\r\n\r\n'.encode()
        fim = time.monotonic() + espera
        try:
            for _ in range(2):               # é UDP: um pedido pode se perder
                s.sendto(pergunta, ("239.255.255.250", 1900))
            while (falta := fim - time.monotonic()) > 0:
                s.settimeout(falta)
                dados, (ip, _) = s.recvfrom(4096)
                if TIPO.encode() in dados and ip not in achadas:
                    achadas.append(ip)
                    fim = min(fim, time.monotonic() + 0.3)
        except OSError:                      # acabou o tempo, ou sem rede
            pass
    return achadas


class Tv:
    def __init__(self, arquivo, porta, procurar=procurar, portas=PORTAS):
        self.arquivo, self.porta, self.procurar, self.portas = Path(arquivo), porta, procurar, portas
        self._tarefa = self._perguntou = None

    async def abrir(self):
        """Devolve PERGUNTA assim que a TV pedir autorização; chamado de novo, espera a resposta. Vários toques viram um pedido só."""
        if not self._tarefa or self._tarefa.done():
            self._perguntou = asyncio.Event()
            self._tarefa = asyncio.create_task(self._abrir())
        elif self._perguntou.is_set():
            return await asyncio.shield(self._tarefa)
        aviso = asyncio.create_task(self._perguntou.wait())
        try:
            await asyncio.wait({self._tarefa, aviso}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            aviso.cancel()
        return self._tarefa.result() if self._tarefa.done() else PERGUNTA

    async def fechar(self):
        if self._tarefa:
            self._tarefa.cancel()
            await asyncio.gather(self._tarefa, return_exceptions=True)

    def _ler(self):
        try:
            return json.loads(self.arquivo.read_text("utf8"))
        except (OSError, ValueError):
            return {}

    def _gravar(self, dados):
        parcial = self.arquivo.with_name(self.arquivo.name + ".parcial")
        parcial.unlink(missing_ok=True)
        with open(os.open(parcial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf8") as f:
            json.dump(dados, f)
        parcial.replace(self.arquivo)

    async def _abrir(self):
        try:
            guardado = self._ler()
            async with aiohttp.ClientSession() as sessao:
                ws = await self._ligar(sessao, [guardado["ip"]] if guardado.get("ip") else [])
                ws = ws or await self._ligar(sessao, await asyncio.to_thread(self.procurar))
                if not ws:
                    log.info("TV: nenhuma respondeu")
                    return SEM_TV
                async with ws:
                    return await self._conversar(ws, guardado)
        except (aiohttp.ClientError, OSError, TimeoutError, ValueError, KeyError, TypeError) as erro:
            log.warning("TV: %s %s", type(erro).__name__, erro)
            return FALHOU

    async def _ligar(self, sessao, ips):
        for ip in ips:
            for modo, porta in self.portas:
                try:
                    async with asyncio.timeout(3):
                        return await sessao.ws_connect(f"{modo}://{ip}:{porta}", ssl=False, max_msg_size=1 << 20)
                except (aiohttp.ClientError, OSError, TimeoutError):
                    continue

    async def _conversar(self, ws, guardado):
        ip, meu_ip = ws.get_extra_info("peername")[0], ws.get_extra_info("sockname")[0]
        pedido = {"forcePairing": False, "pairingType": "PROMPT", "manifest": {"manifestVersion": 1, "appVersion": "1.0", "permissions": ["LAUNCH", "LAUNCH_WEBAPP"]}}
        if guardado.get("chave"):
            pedido["client-key"] = guardado["chave"]
        await ws.send_json({"type": "register", "id": "entrar", "payload": pedido})
        r = await ws.receive_json(timeout=RESPOSTA)
        if r["type"] == "response" and r["payload"].get("pairingType") == "PROMPT":
            self._perguntou.set()
            try:
                r = await ws.receive_json(timeout=ACEITE)
            except TimeoutError:
                log.info("TV: ninguém respondeu ao pedido na tela dela")
                return RECUSOU
        if r["type"] != "registered":
            log.warning("TV: não autorizou: %s", r.get("error"))
            return RECUSOU if self._perguntou.is_set() else FALHOU
        chave = r["payload"].get("client-key") or guardado.get("chave")
        if {"ip": ip, "chave": chave} != guardado:
            self._gravar({"ip": ip, "chave": chave})
        await ws.send_json({"type": "request", "id": "abrir", "uri": "ssap://system.launcher/open", "payload": {"target": f"http://{meu_ip}:{self.porta}/?tela=tv"}})
        r = await ws.receive_json(timeout=RESPOSTA)
        if r["type"] == "error" or not r["payload"].get("returnValue"):
            log.warning("TV: não abriu a página: %s", r.get("error") or r["payload"].get("errorText"))
            return FALHOU
        log.info("TV: página aberta")
        return ABERTA
