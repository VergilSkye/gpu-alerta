"""Alerta de preço de placa de vídeo via Telegram.

Lê as ofertas agregadas pelo Hardware Barato, filtra lojas confiáveis e avisa
no Telegram quando alguma fica abaixo do preço-alvo. Só usa a biblioteca padrão.

Variáveis de ambiente:
  TELEGRAM_TOKEN, TELEGRAM_CHAT_ID  obrigatórias (exceto com DRY_RUN=1)
  PRECO_ALVO     padrão 3900
  PRODUTO_URL    padrão: página da RTX 5060 Ti 16GB no Hardware Barato
  LOJAS          lojas aceitas, separadas por vírgula (padrão abaixo)
  ESTADO         arquivo que guarda o que já foi avisado (padrão estado.json)
  DRY_RUN=1      só imprime, não envia nem grava estado
"""

import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

PRODUTO_URL = os.environ.get(
    "PRODUTO_URL",
    "https://www.hardwarebarato.com/produtos/placas-de-video/rtx-5060-ti-16gb",
)
PRECO_ALVO = float(os.environ.get("PRECO_ALVO", "3900"))
# Mercado Livre e Shopee ficam de fora: são marketplaces com vendedores variados.
LOJAS = {
    s.strip()
    for s in os.environ.get(
        "LOJAS", "kabum,pichau,terabyte,amazon,magazine-luiza"
    ).split(",")
    if s.strip()
}
ESTADO = os.environ.get("ESTADO", "estado.json")
DRY_RUN = os.environ.get("DRY_RUN") == "1"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)

OFERTA_RE = re.compile(
    r'"url":"(?P<url>https?://[^"]+)","name":"(?P<nome>[^"]+)",'
    r'"formattedPrice":"[^"]*","formattedInstallmentPrice":"[^"]*",'
    r'"price":(?P<preco>\d+),"installmentPrice":\d+,'
    r'"storeName":"(?P<loja>[^"]+)","image":"(?P<img>[^"]*)"'
)


def baixar(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


def extrair_ofertas(pagina: str) -> list[dict]:
    texto = pagina.replace('\\"', '"')
    ofertas: dict[str, dict] = {}
    for m in OFERTA_RE.finditer(texto):
        url = m["url"]
        preco = int(m["preco"]) / 100
        if url not in ofertas or preco < ofertas[url]["preco"]:
            ofertas[url] = {
                "url": url,
                "nome": m["nome"],
                "preco": preco,
                "loja": m["loja"],
                # Vendedor parceiro: Kabum via Mirakl; Magalu com seller_id de terceiro.
                "marketplace": "mirakl" in m["img"]
                or ("seller_id=" in url and "seller_id=magazineluiza" not in url),
            }
    return sorted(ofertas.values(), key=lambda o: o["preco"])


def brl(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def enviar_telegram(texto: str) -> None:
    token = os.environ["TELEGRAM_TOKEN"]
    chat = os.environ["TELEGRAM_CHAT_ID"]
    dados = json.dumps(
        {"chat_id": chat, "text": texto, "parse_mode": "HTML", "disable_web_page_preview": True}
    ).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=dados,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        if r.status != 200:
            raise RuntimeError(f"Telegram {r.status}: {r.read()[:300]!r}")


def carregar_estado() -> dict:
    try:
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def main() -> int:
    ofertas = extrair_ofertas(baixar(PRODUTO_URL))
    if not ofertas:
        print("Nenhuma oferta encontrada: o layout da página pode ter mudado.", file=sys.stderr)
        return 2

    confiaveis = [o for o in ofertas if o["loja"] in LOJAS]
    print(f"{len(ofertas)} ofertas, {len(confiaveis)} em lojas confiáveis.")
    for o in confiaveis[:5]:
        print(f"  {brl(o['preco'])}  {o['loja']}  {o['nome'][:60]}")

    estado = carregar_estado()
    # Avisa só ofertas novas ou que baixaram desde o último aviso.
    novas = [
        o
        for o in confiaveis
        if o["preco"] <= PRECO_ALVO and o["preco"] < estado.get(o["url"], float("inf"))
    ]
    if not novas:
        print(f"Nada abaixo de {brl(PRECO_ALVO)}.")
        return 0

    linhas = [f"<b>Placa de vídeo abaixo de {brl(PRECO_ALVO)}</b>\n"]
    for o in novas[:10]:
        extra = " (vendedor parceiro)" if o["marketplace"] else ""
        linhas.append(
            f'<b>{brl(o["preco"])}</b> · {html.escape(o["loja"])}{extra}\n'
            f'<a href="{html.escape(o["url"])}">{html.escape(o["nome"][:80])}</a>'
        )
    linhas.append(f'\n<a href="{html.escape(PRODUTO_URL)}">Histórico de preços</a>')
    texto = "\n".join(linhas)

    if DRY_RUN:
        print("\n[DRY_RUN] Mensagem que seria enviada:\n" + texto)
        return 0

    enviar_telegram(texto)
    for o in novas:
        estado[o["url"]] = o["preco"]
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)
    print(f"Alerta enviado ({len(novas)} ofertas).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
