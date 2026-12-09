# SaborOS — Sistema de Gestão para Restaurantes

O SaborOS reúne a operação do restaurante em um só lugar: mesas, comandas, cozinha, caixa, estoque, financeiro, relatórios e integração com o ServeJá. A experiência web do painel foi desenhada para dar ao gestor uma leitura rápida da operação, enquanto o aplicativo de salão mantém o atendimento ágil.

Desenvolvido pela **NEXUS DIGITAL SYSTEMS** em Python. O backend atual usa SQLite em WAL, com acesso HTTP serializado e backups consistentes via API online do SQLite. PostgreSQL ainda não foi integrado. Não trate esta versão como pronta para exposição pública ou produção multiusuário.

## Experiência do produto

- **Painel web:** acesse /painel para ver vendas do dia, ticket médio, ocupação das mesas, fila da cozinha, alertas de estoque e pagamentos.
- **ServeJá:** app responsivo para celular e tablet, com mapa de mesas, busca de cardápio, comanda, observações, pedido de conta e fila offline.
- **Operação:** API JSON para cardápio, mesas, cozinha, comandas, sincronização e relatórios.
- **Resiliência:** sincronização idempotente por UUID; fila offline só remove operações após confirmação.

## Funcionalidades

- **Cardápio:** categorias, produtos, preços e disponibilidade.
- **Mesas e comandas:** abrir/fechar, lançar e remover itens, observações e mapa de ocupação.
- **Balcão e delivery:** comandas sem mesa, com cliente, endereço e taxa.
- **Cozinha:** fila por item com status recebido, preparando, pronto e entregue.
- **Caixa:** abertura/fechamento, dinheiro, Pix, cartões, sangria e suprimento.
- **Estoque:** insumos, ficha técnica, baixa automática na venda e alertas de mínimo.
- **Financeiro e relatórios:** fluxo por forma de pagamento, vendas, ticket médio, produtos, mesas e garçons.
- **Backup:** snapshot consistente via API online do SQLite, com permissões restritas no arquivo de destino; backup/restore operacional ainda precisa de ensaio documentado.

## Como executar

~~~bash
python3 api.py
# Site: http://127.0.0.1:8765/
# Painel: http://127.0.0.1:8765/painel
# Landing do ServeJá (com repositório irmão): http://127.0.0.1:8765/produto/serveja
# App do salão: http://127.0.0.1:8765/serveja
python3 -m unittest discover -s tests -v
~~~

Por segurança, a API está vinculada a 127.0.0.1 enquanto autenticação e TLS não estiverem implementados. Portanto, o painel e o ServeJá nesta etapa são acessíveis localmente no mesmo computador. Não altere o bind para 0.0.0.0 para disponibilizar em celulares/tablets antes de concluir autenticação, autorização por função, TLS e testes de segurança.

## Banco de dados

O runtime continua usando SQLite nesta etapa. PostgreSQL foi escolhido como banco de destino, mas backend, migrações, importador, reconciliação e testes ainda precisam ser implementados. Consulte docs/DATABASE_MIGRATION_POSTGRESQL.md. O arquivo SQLite original deve ser preservado durante qualquer ensaio de migração.

## Estrutura

~~~
saboros/
├── saboros/core.py
├── api.py
├── dashboard.html
├── cli.py
├── docs/
└── tests/
~~~

---

**NEXUS DIGITAL SYSTEMS** — automação, sistemas e integrações sob medida.

## Identidade visual

As páginas usam ilustrações SVG originais em `site/assets/`. A API local publica apenas arquivos SVG com nomes permitidos em `/assets/{nome}.svg`; nenhum caminho arbitrário do sistema de arquivos é exposto. As imagens são decorativas e não representam dados reais de vendas ou pratos disponíveis.

O SaborOS continua em modo de demonstração local. Autenticação, RBAC, isolamento multiempresa e PostgreSQL ainda são requisitos obrigatórios antes de uso comercial.
