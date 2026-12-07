"""Interface de terminal do SaborOS — rápida, sem mouse, feita para o caixa.

Uso:  python3 cli.py [banco.db]
"""
from __future__ import annotations

import sys

from saboros import SaborOS


def mostrar_cardapio(s: SaborOS) -> None:
    print("\n--- CARDÁPIO ---")
    for p in s.cardapio():
        disp = "" if p["disponivel"] else " (indisponível)"
        print(f"  [{p['id']}] {p['nome']} — R$ {p['preco']:.2f}{disp}")


def mostrar_mesas(s: SaborOS) -> None:
    print("\n--- MESAS ---")
    for m in s.mesas():
        print(f"  Mesa {m['numero']}: {m['status']}")


def nova_comanda(s: SaborOS) -> None:
    tipo = input("Tipo (mesa/balcao/delivery) [mesa]: ").strip() or "mesa"
    mesa = None
    garcom = input("Garçom (opcional): ").strip() or None
    cliente = endereco = None
    taxa = 0.0
    if tipo == "mesa":
        mesa = int(input("Número da mesa: "))
    if tipo == "delivery":
        cliente = input("Cliente: ").strip()
        endereco = input("Endereço: ").strip()
        taxa = float(input("Taxa de entrega: ").replace(",", ".") or 0)
    cid = s.abrir_comanda(mesa=mesa, tipo=tipo, garcom=garcom,
                          cliente=cliente, endereco=endereco, taxa_entrega=taxa)
    print(f"Comanda #{cid} aberta.")


def lancar_item(s: SaborOS) -> None:
    cid = int(input("Comanda: "))
    mostrar_cardapio(s)
    pid = int(input("Produto (id): "))
    qtd = int(input("Quantidade [1]: ") or 1)
    obs = input("Observação (ex.: sem cebola): ").strip()
    s.adicionar_item(cid, pid, qtd, obs)
    print(f"Total parcial: R$ {s.total_comanda(cid):.2f}")


def cozinha(s: SaborOS) -> None:
    print("\n--- FILA DA COZINHA ---")
    for i in s.fila_cozinha():
        mesa = f"mesa {i['mesa']}" if i["mesa"] else i["tipo"]
        print(f"  [item {i['id']}] {i['qtd']}x {i['nome']} ({mesa}) — {i['status_cozinha']}"
              + (f" | obs: {i['observacao']}" if i["observacao"] else ""))
    escolha = input("Atualizar item? (id do item ou Enter para voltar): ").strip()
    if escolha:
        status = input("Novo status (preparando/pronto/entregue): ").strip()
        s.atualizar_status_cozinha(int(escolha), status)
        print("Status atualizado.")


def fechar_conta(s: SaborOS) -> None:
    cid = int(input("Comanda: "))
    total = s.total_comanda(cid)
    print(f"Total: R$ {total:.2f}")
    forma = input("Forma (dinheiro/pix/cartao_credito/cartao_debito): ").strip()
    valor = float(input("Valor pago: ").replace(",", "."))
    resultado = s.fechar_comanda(cid, [{"forma": forma, "valor": valor}])
    print(f"Fechada. Troco: R$ {resultado['troco']:.2f}")


def caixa(s: SaborOS) -> None:
    acao = input("Caixa: (a)brir, (f)echar, (s)angria, s(u)primento: ").strip().lower()
    try:
        if acao == "a":
            valor = float(input("Valor de abertura: ").replace(",", ".") or 0)
            print(f"Caixa aberto (sessão {s.abrir_caixa(valor)}).")
        elif acao == "f":
            rel = s.fechar_caixa()
            print(f"Fechamento: vendas R$ {rel['total_vendas']:.2f} | "
                  f"dinheiro esperado R$ {rel['dinheiro_esperado']:.2f} | "
                  f"sangrias R$ {rel['sangrias']:.2f} | suprimentos R$ {rel['suprimentos']:.2f}")
            print(f"Por forma: {rel['pagamentos_por_forma']}")
        elif acao in ("s", "u"):
            valor = float(input("Valor: ").replace(",", "."))
            motivo = input("Motivo: ").strip()
            s.movimento_caixa("sangria" if acao == "s" else "suprimento", valor, motivo)
            print("Movimento registrado.")
    except ValueError as exc:
        print(f"Erro: {exc}")


def relatorios(s: SaborOS) -> None:
    inicio = input("De (AAAA-MM-DD): ").strip()
    fim = input("Até (AAAA-MM-DD): ").strip()
    rel = s.relatorio_vendas(inicio, fim)
    print(f"\nVendas: {rel['comandas_fechadas']} comandas | total R$ {rel['total_vendas']:.2f} "
          f"| ticket médio R$ {rel['ticket_medio']:.2f}")
    print("Mais vendidos:")
    for p in s.produtos_mais_vendidos(inicio, fim, 5):
        print(f"  {p['nome']}: {p['quantidade']} un. (R$ {p['receita']:.2f})")
    print("Por garçom:")
    for g in s.vendas_por_garcom(inicio, fim):
        print(f"  {g['garcom']}: R$ {g['total']:.2f} ({g['comandas']} comandas)")
    alertas = s.alertas_estoque()
    if alertas:
        print("ALERTA DE ESTOQUE MÍNIMO:")
        for a in alertas:
            print(f"  {a['nome']}: {a['quantidade']} {a['unidade']} (mínimo {a['minimo']})")


MENU = """
=== SaborOS — gestão de restaurante ===
 1) Cardápio        5) Cozinha
 2) Mesas           6) Fechar conta
 3) Nova comanda    7) Caixa
 4) Lançar item     8) Relatórios
 0) Sair
"""


def main() -> None:
    s = SaborOS(sys.argv[1] if len(sys.argv) > 1 else "saboros.db")
    acoes = {"1": mostrar_cardapio, "2": mostrar_mesas, "3": nova_comanda,
             "4": lancar_item, "5": cozinha, "6": fechar_conta,
             "7": caixa, "8": relatorios}
    while True:
        print(MENU)
        try:
            escolha = input("> ").strip()
        except EOFError:
            break
        if escolha == "0":
            break
        acao = acoes.get(escolha)
        if acao:
            try:
                acao(s)
            except ValueError as exc:
                print(f"Erro: {exc}")
        else:
            print("Opção inválida.")
    s.fechar_conexao()


if __name__ == "__main__":
    main()
