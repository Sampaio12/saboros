# Recebimentos por restaurante — arquitetura segura

O cadastro de recebimento deve usar contas conectadas de um provedor de pagamentos.
O proprietário inicia o onboarding hospedado pelo provedor; dados bancários, chave
Pix e verificações cadastrais são inseridos diretamente no ambiente do provedor.

O SaborOS deve persistir apenas:
- ID interno do restaurante, associado à identidade autenticada no servidor;
- nome do provedor e referência opaca da conta conectada;
- estado de habilitação devolvido pelo provedor;
- metadados mascarados (por exemplo, últimos quatro dígitos).

Nunca persistir senha bancária, chave Pix completa, número integral de conta ou
dados de cartão. Nunca confiar em um restaurante_id recebido livremente do navegador:
o tenant deve vir da sessão/token autenticado e ser aplicado em todas as consultas.

## O que este incremento implementa

- Modelo validado para referência de recebedor e estado da conta.
- Allowlist de URLs HTTPS de onboarding do Stripe e Mercado Pago.
- Verificação HMAC-SHA256 de webhook, com janela anti-replay de cinco minutos.
- Testes unitários dos casos válidos e inválidos.

## O que ainda não está conectado

Este módulo é uma camada de validação, não um conector PSP pronto. Ainda é necessário
implementar autenticação/tenant, persistência PostgreSQL, criação de onboarding por
API oficial, armazenamento seguro de segredos, deduplicação persistente de eventos,
webhooks reais e reconciliação de liquidações. Nenhum pagamento ou repasse real ocorre.
