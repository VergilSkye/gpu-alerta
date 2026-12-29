"""Alerta de preço de placa de vídeo via Telegram.

Lê as ofertas do Hardware Barato (página) e do RadarGPU (API pública) e avisa
no Telegram quando alguma fica abaixo do preço-alvo.
Só usa a biblioteca padrão.

Variáveis de ambiente:
  TELEGRAM_TOKEN, TELEGRAM_CHAT_ID  obrigatórias (exceto com DRY_RUN=1)
  PRECO_ALVO     padrão 3900
  PRODUTO_URL    padrão: página da RTX 5060 Ti 16GB no Hardware Barato
  RADAR_CHIP     modelo no RadarGPU, padrão rtx-5060-ti (vazio desliga a fonte)
  LOJAS_BLOQUEADAS  lojas a ignorar, separadas por vírgula (padrão: nenhuma)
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
RADAR_CHIP = os.environ.get("RADAR_CHIP", "rtx-5060-ti")
RADAR_API = "https://api.radardehardware.com.br"
PRECO_ALVO = float(os.environ.get("PRECO_ALVO", "3900"))
# Todas as lojas entram, menos as listadas aqui (nenhuma por padrão).
LOJAS_BLOQUEADAS = {
    s.strip() for s in os.environ.get("LOJAS_BLOQUEADAS", "").split(",") if s.strip()
}
# Lojas em que qualquer pessoa vende: o aviso sai marcado.
MARKETPLACES = {"mercado-livre", "shopee"}
MAX_POR_AVISO = 10
ESTADO = os.environ.get("ESTADO", "estado.json")
DRY_RUN = os.environ.get("DRY_RUN") == "1"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)
# A API do RadarGPU é aberta a clientes automáticos, mas recusa o UA padrão do urllib.
UA_API = "alerta-preco/1.0"

OFERTA_RE = re.compile(
    r'"url":"(?P<url>https?://[^"]+)","name":"(?P<nome>[^"]+)",'
    r'"formattedPrice":"[^"]*","formattedInstallmentPrice":"[^"]*",'
    r'"price":(?P<preco>\d+),"installmentPrice":\d+,'
    r'"storeName":"(?P<loja>[^"]+)","image":"(?P<img>[^"]*)"'
)


def baixar(url: str, ua: str = UA) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "pt-BR"})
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


def extrair_radar(resposta: str) -> list[dict]:
    ofertas = []
    for o in json.loads(resposta)["items"]:
        # "ok" = em estoque, coletada há até 48h e sem preço fora do padrão.
        if o["price_flag"] != "ok":
            continue
        cupom = o["price"].get("coupon")
        ofertas.append(
            {
                "url": f"{RADAR_API}/go/{o['id']}",
                "nome": o["product"]["full_name"],
                "preco": cupom["price"] if cupom else o["price"]["cash"],
                "loja": o["store"]["slug"],
                "marketplace": False,  # a API não informa o vendedor
                "cupom": cupom["code"] if cupom else None,
            }
        )
    return ofertas


def ofertas_hardware_barato() -> list[dict]:
    return extrair_ofertas(baixar(PRODUTO_URL))


def ofertas_radar() -> list[dict]:
    params = urllib.parse.urlencode({"chip": RADAR_CHIP, "sort": "price", "per_page": 100})
    return extrair_radar(baixar(f"{RADAR_API}/v1/search?{params}", UA_API))


def coletar() -> tuple[list[dict], bool]:
    """Junta as fontes. Uma fonte com erro não impede as outras de avisar."""
    fontes = {"Hardware Barato": ofertas_hardware_barato}
    if RADAR_CHIP:
        fontes["RadarGPU"] = ofertas_radar
    todas, falhou = [], False
    for fonte, buscar in fontes.items():
        try:
            ofertas = buscar()
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"{fonte}: erro ({e!r}).", file=sys.stderr)
            falhou = True
            continue
        if not ofertas:
            print(f"{fonte}: nenhuma oferta, o formato pode ter mudado.", file=sys.stderr)
            falhou = True
        print(f"{fonte}: {len(ofertas)} ofertas.")
        todas += [{**o, "fonte": fonte} for o in ofertas]
    return sorted(todas, key=lambda o: o["preco"]), falhou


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
    ofertas, falhou = coletar()
    # Código 2 se alguma fonte falhou, para o systemd registrar; os avisos saem mesmo assim.
    codigo = 2 if falhou else 0
    if not ofertas:
        return codigo

    aceitas = [o for o in ofertas if o["loja"] not in LOJAS_BLOQUEADAS]
    print(f"{len(ofertas)} ofertas, {len(aceitas)} em lojas não bloqueadas.")
    for o in aceitas[:5]:
        print(f"  {brl(o['preco'])}  {o['loja']}  [{o['fonte']}]  {o['nome'][:60]}")

    estado = carregar_estado()
    # Avisa só ofertas novas ou que baixaram desde o último aviso.
    novas = [
        o
        for o in aceitas
        if o["preco"] <= PRECO_ALVO and o["preco"] < estado.get(o["url"], float("inf"))
    ][:MAX_POR_AVISO]  # o que passar do limite fica para a próxima execução
    if not novas:
        print(f"Nada abaixo de {brl(PRECO_ALVO)}.")
        return codigo

    linhas = [f"<b>Placa de vídeo abaixo de {brl(PRECO_ALVO)}</b>\n"]
    for o in novas:
        extra = " (vendedor parceiro)" if o["marketplace"] else ""
        if o["loja"] in MARKETPLACES:
            extra = " (marketplace, confira o vendedor)"
        if o.get("cupom"):
            extra += f' com cupom <code>{html.escape(o["cupom"])}</code>'
        linhas.append(
            f'<b>{brl(o["preco"])}</b> · {html.escape(o["loja"])}{extra}\n'
            f'<a href="{html.escape(o["url"])}">{html.escape(o["nome"][:80])}</a> · {o["fonte"]}'
        )
    linhas.append(f'\n<a href="{html.escape(PRODUTO_URL)}">Histórico de preços</a>')
    texto = "\n".join(linhas)

    if DRY_RUN:
        print("\n[DRY_RUN] Mensagem que seria enviada:\n" + texto)
        return codigo

    enviar_telegram(texto)
    for o in novas:
        estado[o["url"]] = o["preco"]
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)
    print(f"Alerta enviado ({len(novas)} ofertas).")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
