# Homologação demonstrativa — Bistrô Aurora

Este cenário usa uma empresa inteiramente fictícia para exercitar abertura de caixa,
cardápio, comanda, itens, pagamento Pix simulado, relatório e idempotência.

## Executar

```bash
python3 -m unittest tests.test_sandbox_restaurante -v
```

## Limites importantes

- O destino `sandbox:pix:bistro-aurora-demo` é um identificador fictício.
- Nenhuma chave Pix real, conta bancária, cartão ou credencial é coletada.
- O recibo tem status `SIMULADO_NAO_TRANSFERIDO`; não é comprovante bancário.
- A operação grava uma venda fictícia no banco local para validar relatórios.
- Não habilite este adaptador em produção.

## Recebimento real (etapa posterior)

O restaurante deverá conectar seu próprio recebedor por onboarding hospedado de um
provedor de pagamentos/contas conectadas. O SaborOS deverá guardar somente o ID da
conta conectada, estado de verificação e metadados mascarados. A chave Pix e os dados
bancários completos devem ser coletados diretamente pelo provedor, não em texto puro
no banco do SaborOS. Webhooks assinados e idempotência confirmarão liquidação e repasse.
