#!/usr/bin/env python3
"""Migração SQLite -> PostgreSQL, dry-run por padrão.

Preserva IDs inteiros por UUIDv5 estável e registra o vínculo reversível em
_migracao_id_map. A origem é aberta em modo somente leitura. A importação é
atômica: qualquer divergência causa rollback de todas as escritas.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

NAMESPACE = uuid.UUID("d3b61b5c-95e2-4d75-a4c5-8d4f8c4f3d91")
TABLE_MAP = {
    "categorias": "categorias",
    "produtos": "produtos",
    "mesas": "mesas",
    "comandas": "comandas",
    "comanda_itens": "itens_comanda",
    "caixa_sessoes": "sessoes_caixa",
    "pagamentos": "pagamentos",
    "caixa_movimentos": "movimentos_caixa",
    "insumos": "insumos",
    "ficha_tecnica": "fichas_tecnicas",
    "operacoes_aplicadas": "operacoes_offline",
    "sync_refs": "sync_refs",
}
ID_TABLES = {
    "categorias", "produtos", "mesas", "comandas", "comanda_itens",
    "caixa_sessoes", "pagamentos", "caixa_movimentos", "insumos",
}


def stable_id(table: str, old_id: object, tenant_id: uuid.UUID) -> uuid.UUID:
    # IDs inteiros de bancos SQLite diferentes podem se repetir entre tenants.
    return uuid.uuid5(NAMESPACE, f"{tenant_id}:{table}:{old_id}")


def money_cents(value: object) -> int:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"valor monetário inválido: {value!r}") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"valor monetário inválido: {value!r}")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def decimal_value(value: object) -> Decimal:
    result = Decimal(str(value))
    if not result.is_finite() or result < 0:
        raise ValueError(f"quantidade inválida: {value!r}")
    return result


def persist_id_map(pg, tenant_id: uuid.UUID, table: str, old_id: int, new_id: uuid.UUID) -> None:
    pg.execute(
        """INSERT INTO _migracao_id_map(tabela,id_antigo,id_novo,restaurante_id)
           VALUES(%s,%s,%s,%s) ON CONFLICT(restaurante_id,tabela,id_antigo) DO NOTHING""",
        (table, int(old_id), new_id, tenant_id),
    )
    saved = pg.execute(
        "SELECT id_novo,restaurante_id FROM _migracao_id_map WHERE restaurante_id=%s AND tabela=%s AND id_antigo=%s",
        (tenant_id, table, int(old_id)),
    ).fetchone()
    if not saved or saved[0] != new_id or saved[1] != tenant_id:
        raise RuntimeError(f"mapeamento legado divergente: {table}:{old_id}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", required=True, type=Path)
    parser.add_argument("--restaurante-id", required=True, type=uuid.UUID)
    parser.add_argument("--database-url", default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="somente valida e conta; padrão")
    mode.add_argument("--commit", action="store_true", help="executa a importação transacional")
    args = parser.parse_args()

    if not args.sqlite.is_file():
        parser.error("arquivo SQLite não encontrado")

    source = sqlite3.connect(f"file:{args.sqlite.resolve()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    source.execute("PRAGMA query_only=ON")
    try:
        tables = {
            row[0] for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        counts = {
            name: source.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in sorted(tables)
        }
        unknown = {name: count for name, count in counts.items() if count and name not in TABLE_MAP}
        print(json.dumps({
            "origem": str(args.sqlite),
            "contagens_origem": counts,
            "tabelas_com_dados_sem_mapeamento": unknown,
            "modo": "commit" if args.commit else "dry-run",
        }, ensure_ascii=False, indent=2))
        if unknown:
            print("ABORTADO: há tabelas com dados sem mapeamento.", file=sys.stderr)
            return 2
        if not args.commit:
            print("Dry-run concluído: nenhuma escrita realizada.")
            return 0

        dsn = args.database_url or os.environ.get("DATABASE_URL")
        if not dsn:
            parser.error("defina DATABASE_URL ou --database-url")
        try:
            import psycopg
            from psycopg.types.json import Jsonb
        except ImportError:
            parser.error("instale psycopg[binary] conforme requirements-postgres.txt")

        tenant = args.restaurante_id
        with psycopg.connect(dsn) as pg:
            with pg.transaction():
                pg.execute("SELECT set_config('app.restaurante_id',%s,true)", (str(tenant),))
                if not pg.execute("SELECT 1 FROM restaurantes WHERE id=%s", (tenant,)).fetchone():
                    raise RuntimeError("restaurante de destino inexistente ou invisível")
                for target in set(TABLE_MAP.values()):
                    if pg.execute(
                        f"SELECT 1 FROM {target} WHERE restaurante_id=%s LIMIT 1", (tenant,)
                    ).fetchone():
                        raise RuntimeError(f"destino não vazio em {target}; importação abortada")
                if pg.execute(
                    "SELECT 1 FROM _migracao_id_map WHERE restaurante_id=%s LIMIT 1", (tenant,)
                ).fetchone():
                    raise RuntimeError("já existem IDs mapeados para este restaurante")

                ids: dict[str, dict[object, uuid.UUID]] = {name: {} for name in ID_TABLES}

                # 1. Categorias -> 2. produtos -> 3. mesas -> 4. comandas -> 5. itens.
                if "categorias" in tables:
                    for row in source.execute("SELECT * FROM categorias ORDER BY id"):
                        new = stable_id("categorias", row["id"], tenant)
                        ids["categorias"][row["id"]] = new
                        pg.execute(
                            "INSERT INTO categorias(id,restaurante_id,nome) VALUES(%s,%s,%s)",
                            (new, tenant, row["nome"]),
                        )
                        persist_id_map(pg, tenant, "categorias", row["id"], new)

                if "produtos" in tables:
                    for row in source.execute("SELECT * FROM produtos ORDER BY id"):
                        new = stable_id("produtos", row["id"], tenant)
                        ids["produtos"][row["id"]] = new
                        category_id = ids["categorias"].get(row["categoria_id"])
                        category_name = None
                        if row["categoria_id"] is not None:
                            cat = source.execute(
                                "SELECT nome FROM categorias WHERE id=?", (row["categoria_id"],)
                            ).fetchone()
                            if not cat:
                                raise RuntimeError(f"categoria ausente no produto {row['id']}")
                            category_name = cat["nome"]
                        pg.execute(
                            """INSERT INTO produtos
                               (id,restaurante_id,nome,preco_centavos,categoria,categoria_id,ativo)
                               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
                            (new, tenant, row["nome"], money_cents(row["preco"]),
                             category_name, category_id, bool(row["disponivel"])),
                        )
                        persist_id_map(pg, tenant, "produtos", row["id"], new)

                if "mesas" in tables:
                    for row in source.execute("SELECT * FROM mesas ORDER BY id"):
                        new = stable_id("mesas", row["id"], tenant)
                        ids["mesas"][row["id"]] = new
                        status = row["status"] if row["status"] in (
                            "livre", "ocupada", "conta_pedida", "indisponivel"
                        ) else "livre"
                        pg.execute(
                            "INSERT INTO mesas(id,restaurante_id,numero,status) VALUES(%s,%s,%s,%s)",
                            (new, tenant, row["numero"], status),
                        )
                        persist_id_map(pg, tenant, "mesas", row["id"], new)

                if "comandas" in tables:
                    for row in source.execute("SELECT * FROM comandas ORDER BY id"):
                        new = stable_id("comandas", row["id"], tenant)
                        ids["comandas"][row["id"]] = new
                        mesa_id = ids["mesas"].get(row["mesa_id"])
                        if row["mesa_id"] is not None and mesa_id is None:
                            raise RuntimeError(f"mesa ausente na comanda {row['id']}")
                        closed = row["status"] == "fechada"
                        closed_at = (row["fechada_em"] or row["aberta_em"]) if closed else None
                        pg.execute(
                            """INSERT INTO comandas
                               (id,restaurante_id,mesa_id,garcom_nome_snapshot,tipo,cliente,endereco,
                                taxa_entrega_centavos,conta_pedida,status,aberta_em,fechada_em,total_centavos)
                               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (new, tenant, mesa_id, row["garcom"], row["tipo"], row["cliente"],
                             row["endereco"], money_cents(row["taxa_entrega"]),
                             bool(row["conta_pedida"]), "fechada" if closed else "aberta",
                             row["aberta_em"], closed_at, money_cents(row["total"])),
                        )
                        persist_id_map(pg, tenant, "comandas", row["id"], new)

                if "comanda_itens" in tables:
                    for row in source.execute("SELECT * FROM comanda_itens ORDER BY id"):
                        new = stable_id("comanda_itens", row["id"], tenant)
                        ids["comanda_itens"][row["id"]] = new
                        comanda_id = ids["comandas"].get(row["comanda_id"])
                        product_id = ids["produtos"].get(row["produto_id"])
                        if comanda_id is None:
                            raise RuntimeError(f"comanda ausente no item {row['id']}")
                        status = row["status_cozinha"] if row["status_cozinha"] in (
                            "recebido", "preparando", "pronto", "entregue"
                        ) else "recebido"
                        pg.execute(
                            """INSERT INTO itens_comanda
                               (id,restaurante_id,comanda_id,produto_id,nome_produto_snapshot,
                                qtd,preco_unitario_centavos,observacao,status_cozinha)
                               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (new, tenant, comanda_id, product_id, row["nome"], row["qtd"],
                             money_cents(row["preco_unit"]), row["observacao"], status),
                        )
                        persist_id_map(pg, tenant, "comanda_itens", row["id"], new)

                if "caixa_sessoes" in tables:
                    for row in source.execute("SELECT * FROM caixa_sessoes ORDER BY id"):
                        new = stable_id("caixa_sessoes", row["id"], tenant)
                        ids["caixa_sessoes"][row["id"]] = new
                        pg.execute(
                            """INSERT INTO sessoes_caixa
                               (id,restaurante_id,aberta_em,fechada_em,valor_abertura_centavos)
                               VALUES(%s,%s,%s,%s,%s)""",
                            (new, tenant, row["aberta_em"], row["fechada_em"],
                             money_cents(row["valor_abertura"])),
                        )
                        persist_id_map(pg, tenant, "caixa_sessoes", row["id"], new)

                if "pagamentos" in tables:
                    for row in source.execute("SELECT * FROM pagamentos ORDER BY id"):
                        new = stable_id("pagamentos", row["id"], tenant)
                        ids["pagamentos"][row["id"]] = new
                        comanda_id = ids["comandas"].get(row["comanda_id"])
                        session_id = ids["caixa_sessoes"].get(row["sessao_id"])
                        if comanda_id is None:
                            raise RuntimeError(f"comanda ausente no pagamento {row['id']}")
                        if row["sessao_id"] is not None and session_id is None:
                            raise RuntimeError(f"sessão de caixa ausente no pagamento {row['id']}")
                        if row["forma"] not in ("dinheiro", "pix", "cartao_credito", "cartao_debito"):
                            raise RuntimeError(f"forma de pagamento desconhecida no pagamento {row['id']}")
                        pg.execute(
                            """INSERT INTO pagamentos
                               (id,restaurante_id,comanda_id,sessao_id,forma,valor_centavos)
                               VALUES(%s,%s,%s,%s,%s,%s)""",
                            (new, tenant, comanda_id, session_id, row["forma"],
                             money_cents(row["valor"])),
                        )
                        persist_id_map(pg, tenant, "pagamentos", row["id"], new)

                if "caixa_movimentos" in tables:
                    for row in source.execute("SELECT * FROM caixa_movimentos ORDER BY id"):
                        new = stable_id("caixa_movimentos", row["id"], tenant)
                        ids["caixa_movimentos"][row["id"]] = new
                        session_id = ids["caixa_sessoes"].get(row["sessao_id"])
                        if session_id is None:
                            raise RuntimeError(f"sessão de caixa ausente no movimento {row['id']}")
                        if row["tipo"] not in ("sangria", "suprimento"):
                            raise RuntimeError(f"tipo de movimento inválido: {row['tipo']}")
                        pg.execute(
                            """INSERT INTO movimentos_caixa
                               (id,restaurante_id,sessao_id,tipo,valor_centavos,motivo)
                               VALUES(%s,%s,%s,%s,%s,%s)""",
                            (new, tenant, session_id, row["tipo"], money_cents(row["valor"]),
                             row["motivo"] or ""),
                        )
                        persist_id_map(pg, tenant, "caixa_movimentos", row["id"], new)

                if "insumos" in tables:
                    for row in source.execute("SELECT * FROM insumos ORDER BY id"):
                        new = stable_id("insumos", row["id"], tenant)
                        ids["insumos"][row["id"]] = new
                        pg.execute(
                            """INSERT INTO insumos
                               (id,restaurante_id,nome,unidade,quantidade,minimo)
                               VALUES(%s,%s,%s,%s,%s,%s)""",
                            (new, tenant, row["nome"], row["unidade"],
                             decimal_value(row["quantidade"]), decimal_value(row["minimo"])),
                        )
                        persist_id_map(pg, tenant, "insumos", row["id"], new)

                if "ficha_tecnica" in tables:
                    for row in source.execute("SELECT * FROM ficha_tecnica ORDER BY produto_id,insumo_id"):
                        product_id = ids["produtos"].get(row["produto_id"])
                        ingredient_id = ids["insumos"].get(row["insumo_id"])
                        if product_id is None or ingredient_id is None:
                            raise RuntimeError("referência ausente em ficha_tecnica")
                        pg.execute(
                            """INSERT INTO fichas_tecnicas
                               (restaurante_id,produto_id,insumo_id,quantidade)
                               VALUES(%s,%s,%s,%s)""",
                            (tenant, product_id, ingredient_id, decimal_value(row["quantidade"])),
                        )

                if "operacoes_aplicadas" in tables:
                    for row in source.execute("SELECT * FROM operacoes_aplicadas ORDER BY uuid"):
                        try:
                            operation_id = uuid.UUID(row["uuid"])
                        except (ValueError, TypeError, AttributeError):
                            operation_id = stable_id("operacoes_aplicadas", row["uuid"], tenant)
                        try:
                            result = json.loads(row["resultado"])
                        except (TypeError, ValueError):
                            result = {"legacy_result": row["resultado"]}
                        pg.execute(
                            """INSERT INTO operacoes_offline
                               (id,restaurante_id,payload,status,processado_em,resultado)
                               VALUES(%s,%s,%s,'processada',%s,%s)""",
                            (operation_id, tenant, Jsonb({"legacy_uuid": row["uuid"]}),
                             row["aplicada_em"], Jsonb(result)),
                        )

                if "sync_refs" in tables:
                    for row in source.execute("SELECT * FROM sync_refs ORDER BY ref"):
                        comanda_id = ids["comandas"].get(row["comanda_id"])
                        if comanda_id is None:
                            raise RuntimeError(f"comanda ausente em sync_refs: {row['ref']}")
                        pg.execute(
                            "INSERT INTO sync_refs(restaurante_id,ref,comanda_id) VALUES(%s,%s,%s)",
                            (tenant, row["ref"], comanda_id),
                        )

                # Validação estrita de contagem por tabela antes do COMMIT.
                for old_table, new_table in TABLE_MAP.items():
                    if old_table not in tables:
                        continue
                    actual = pg.execute(
                        f"SELECT count(*) FROM {new_table} WHERE restaurante_id=%s",
                        (tenant,),
                    ).fetchone()[0]
                    if actual != counts[old_table]:
                        raise RuntimeError(
                            f"contagem divergente {old_table}: origem={counts[old_table]} destino={actual}"
                        )
                # A ficha técnica tem chave composta, mas também exige contagem.
                if "ficha_tecnica" in tables:
                    actual = pg.execute(
                        "SELECT count(*) FROM fichas_tecnicas WHERE restaurante_id=%s",
                        (tenant,),
                    ).fetchone()[0]
                    if actual != counts["ficha_tecnica"]:
                        raise RuntimeError("contagem divergente ficha_tecnica")

        print("Importação transacional concluída; SQLite original preservado.")
        return 0
    finally:
        source.close()


if __name__ == "__main__":
    raise SystemExit(main())
