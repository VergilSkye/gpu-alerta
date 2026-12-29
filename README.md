# gpu-alerta

Avisa no Telegram quando a RTX 5060 Ti 16GB fica abaixo de R$ 3.900 em qualquer loja
que não esteja bloqueada. Os dados vêm do comparador Hardware Barato e da API pública do RadarGPU.
Mercado Livre, Shopee e vendedores parceiros da Kabum e do Magalu aparecem marcados.

## Configuração (GitHub Actions)

1. Crie um repositório e envie esta pasta.
2. Em **Settings → Secrets and variables → Actions**, crie `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`
   (os mesmos valores do projeto b3).
3. Em **Actions → alerta-gpu → Run workflow**, rode uma vez para testar.

Roda a cada 3 horas, das 8h às 23h. Cada oferta é avisada uma vez, e de novo só se o preço baixar.

## Ajustes

| Variável | Padrão |
|---|---|
| `PRECO_ALVO` | `3900` |
| `PRODUTO_URL` | página da RTX 5060 Ti 16GB no Hardware Barato |
| `RADAR_CHIP` | `rtx-5060-ti` (modelo no RadarGPU; vazio desliga essa fonte) |
| `LOJAS_BLOQUEADAS` | vazio (ex.: `shopee,mercado-livre`) |

Teste local sem enviar nada: `DRY_RUN=1 python alerta.py`

## Rodando localmente (Linux, systemd)

O GitHub Actions leva 403 do Cloudflare, então o alerta roda neste PC:

```
systemctl --user list-timers gpu-alerta.timer   # próximo horário
systemctl --user start gpu-alerta.service       # rodar agora
journalctl --user -u gpu-alerta.service         # logs
```

As credenciais ficam em `~/.config/telegram/bot.env` e o estado em `~/.local/state/gpu-alerta/estado.json`.
