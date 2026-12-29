# CLAUDE.md — gpu-alerta

Alerta de preço de placa de vídeo via Telegram, rodando no GitHub Actions.
Projeto criado no Windows; a publicação vai ser feita no Linux, onde há `gh`.

## Contexto

- O dono quer trocar a RX 6600 por uma **RTX 5060 Ti 16GB**, para Unity e modelagem 3D no Linux.
- Preço-alvo: **R$ 3.900**. Em dez/2026 o menor preço em loja confiável era cerca de R$ 5.560,
  e o mínimo de 2026 foi cerca de R$ 3.600 (meados do ano).
- O Telegram já funciona no repo `VergilSkye/b3`: GitHub Actions com os secrets
  `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`, `parse_mode` HTML. Este projeto usa o mesmo padrão.

## Arquivos

- `alerta.py`: Python só com a biblioteca padrão. Baixa a página do produto no Hardware Barato,
  extrai as ofertas do payload do Next.js (regex em `OFERTA_RE`, preço em centavos), junta as da API do
  RadarGPU, descarta as lojas de `LOJAS_BLOQUEADAS` e envia no Telegram as que estão em `PRECO_ALVO` ou abaixo.
  Grava `estado.json` (url → preço avisado) para só avisar de novo se o preço baixar.
- `.github/workflows/alerta.yml`: roda a cada 3h, das 8h às 23h BRT, mais `workflow_dispatch`.
  Faz commit do `estado.json`, então precisa de `permissions: contents: write`.
- `README.md`: instruções para o usuário.

## Decisões

- **Fonte:** Hardware Barato. Pichau e Terabyte respondem 403 para acesso direto, e a Kabum não traz
  uma listagem fácil de filtrar.
- **Segunda fonte:** RadarGPU, pela API pública `api.radardehardware.com.br/v1/search` (JSON, sem chave).
  Traz o preço com cupom, que é o usado na comparação com o alvo. Só entram ofertas com `price_flag` `ok`.
  Cobre kabum, webcontinental e bemol. Os links `/go/<id>` são de afiliado.
  A API recusa (403) o user-agent padrão do urllib; o script usa `UA_API`.
- **Falha de fonte:** uma fonte com erro não impede a outra de avisar, mas o código de saída é 2.
- **Lojas:** todas entram, menos as de `LOJAS_BLOQUEADAS` (vazia por decisão do dono em 29/12/2026).
  Mercado Livre e Shopee entram com a marcação "(marketplace, confira o vendedor)".
- **Vendedor parceiro:** recebe a marcação "(vendedor parceiro)". Na Kabum, é detectado pela imagem
  com `mirakl`; no Magalu, pelo `seller_id` diferente de `magazineluiza`.
- **Sem dependências:** os runners `ubuntu-latest` já trazem `python3`.

## Próximos passos (no Linux)

1. `git init`, commit e `gh repo create gpu-alerta --private --source . --push`.
   Confirme com o dono se o repositório será público ou privado.
2. Cadastre os secrets: `gh secret set TELEGRAM_TOKEN` e `gh secret set TELEGRAM_CHAT_ID`.
   O dono informa os valores, que são os mesmos do b3. Nunca grave os valores em arquivo nem em commit.
3. Teste o envio: rode `gh workflow run alerta-gpu` com `PRECO_ALVO` temporariamente em `6300`
   no workflow, confirme que a mensagem chegou e depois volte para `3900`.
   Apague o `estado.json` gerado no teste, para não bloquear avisos futuros.
4. Acompanhe com `gh run watch`. **Risco conhecido:** o Hardware Barato usa Cloudflare e pode
   bloquear IPs do GitHub. Se o run der 403 ou `Nenhuma oferta encontrada`, a alternativa é rodar
   localmente com cron/systemd timer no Linux ou com o Agendador de Tarefas no Windows.
   Nesse caso, defina `ESTADO` para um caminho persistente.

## Teste local

```
DRY_RUN=1 python3 alerta.py                    # só imprime
DRY_RUN=1 PRECO_ALVO=6300 python3 alerta.py    # força uma mensagem de exemplo
```

Saída esperada hoje: cerca de 137 ofertas (111 do Hardware Barato e 26 do RadarGPU) e nada abaixo de R$ 3.900.
O código de saída é 2 se alguma das fontes falhar ou não trouxer ofertas (possível mudança de formato).

## Situação atual (19/12/2026)

- Repo público: https://github.com/VergilSkye/gpu-alerta. Os secrets foram cadastrados, mas o run no Actions
  deu **403** (Cloudflare). O `schedule` do workflow foi desligado e ficou só o `workflow_dispatch`.
- **Roda localmente** com o timer de usuário do systemd `gpu-alerta.timer` (8, 11, 14, 17, 20 e 23h),
  com `Persistent=true` e linger ativo. Unit: `~/.config/systemd/user/gpu-alerta.{service,timer}`.
- Credenciais em `~/.config/telegram/bot.env` (chmod 600, fora do repo). Estado em
  `~/.local/state/gpu-alerta/estado.json`. Bot: @B3VergilBot.
- Logs: `journalctl --user -u gpu-alerta.service`.
