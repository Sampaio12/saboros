# SaborOS — Sistema de Gestão para Restaurantes

Sistema completo de gestão para restaurantes, bares e lanchonetes: cardápio, mesas e comandas, balcão e delivery, cozinha, caixa, estoque, financeiro e relatórios — **tudo incluído, sem módulo pago e sem mensalidade por recurso**.

Desenvolvido pela **NEXUS DIGITAL SYSTEMS** em Python puro (biblioteca padrão + SQLite): não precisa instalar nada além do Python 3, não depende de internet e roda em qualquer computador, inclusive os mais simples.

## Por que ele existe — as melhorias

O SaborOS foi desenhado a partir das reclamações mais comuns de quem usa sistemas tradicionais de gestão de restaurantes:

| Reclamação comum | Como o SaborOS resolve |
|---|---|
| "Trava e fica lento na hora do pico" | É local e leve: SQLite + Python padrão, sem nuvem no caminho do pedido. A interface de terminal do caixa não depende de mouse nem de navegador. |
| "A sincronização entre o app do garçom e o caixa perde pedido" | Sincronização com o **ServeJá** por fila com confirmação e **idempotência por UUID**: cada operação é confirmada pelo servidor e reenviar a fila **nunca duplica item**. |
| "Tudo é cobrado à parte: fiscal, delivery, relatórios..." | Tudo vem junto no mesmo sistema: comandas, cozinha, caixa, estoque com ficha técnica, financeiro e relatórios. Sem módulo extra. |
| "Sem internet, o restaurante para" | **Modo offline total por design**: o sistema é local. Internet só é necessária se você quiser acessar de fora. |
| "Interface complicada, treinamento demorado" | CLI de terminal direta para o caixa + API JSON simples para integrações e para a interface web do garçom. |
| "Relatórios fracos" | Vendas por período, produtos mais vendidos, ticket médio, vendas por mesa e por garçom, fluxo do dia por forma de pagamento. |
| "Cliente pede pelo WhatsApp e fica no caderno" | A API HTTP JSON permite integrar pedidos de WhatsApp (por exemplo, com o assistente de atendimento da NEXUS) direto nas comandas. |

## Funcionalidades

- **Cardápio**: categorias, produtos, preços e disponibilidade (produto indisponível não entra na comanda).
- **Mesas e comandas**: abrir/fechar comanda por mesa, lançar e remover itens, observações por item (ponto da carne, sem cebola...), mapa de mesas (livre, ocupada, conta pedida).
- **Balcão e delivery**: comanda sem mesa, com cliente, endereço e taxa de entrega.
- **Cozinha**: fila de produção com status por item — recebido → preparando → pronto → entregue.
- **Caixa**: abertura e fechamento, dinheiro/Pix/cartões, sangria e suprimento, relatório de fechamento com dinheiro esperado em gaveta.
- **Estoque**: insumos, ficha técnica por produto com **baixa automática na venda** e **alerta de estoque mínimo**.
- **Financeiro**: fluxo do dia por forma de pagamento e contas do dia a partir das comandas fechadas.
- **Relatórios**: vendas por período, mais vendidos, ticket médio, por mesa e por garçom.
- **Backup automático** do banco a cada fechamento de caixa (pasta `backups/`).
- **App do garçom**: integração nativa com o **ServeJá** (offline-first) pela rota `/sync`.

## Como rodar

```bash
# Interface de terminal (caixa)
python3 cli.py

# API HTTP para o ServeJá e integrações (porta 8765)
python3 api.py

# Testes
python3 -m unittest discover -s tests -v
```

Na primeira execução, o banco `saboros.db` é criado automaticamente. Cadastre cardápio, mesas e estoque pelo núcleo (`saboros/core.py`) ou estenda a CLI — o código é comentado em português e feito para ser lido.

## Estrutura

```
saboros/
├── saboros/
│   ├── __init__.py
│   └── core.py        # dados (SQLite) + regras de negócio + sincronização
├── api.py             # servidor HTTP JSON (http.server)
├── cli.py             # interface de terminal do caixa
└── tests/
    └── test_saboros.py
```

## Integração com o ServeJá

O ServeJá (app do garçom) envia operações em lote para `POST /sync`. Cada operação tem um UUID único; o SaborOS guarda o resultado de cada UUID e, se a mesma operação chegar de novo (reenvio após queda de Wi-Fi, por exemplo), devolve a confirmação **sem aplicar duas vezes**. Pedido lançado é pedido garantido.

---

**NEXUS DIGITAL SYSTEMS** — automação, sistemas e integrações sob medida.
Contato: WhatsApp **+55 61 99552-3093** — Marcelo Sampaio Rego
