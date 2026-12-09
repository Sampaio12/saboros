#!/usr/bin/env python3
"""Dry-run por padrão. Importa apenas o subconjunto explicitamente mapeado.

O SQLite legado usa IDs inteiros, não UUIDs. IDs de entidades são convertidos
em UUIDv5 estáveis para preservar relações. A origem é sempre read-only.
O script ABORTA se houver linhas em tabelas ainda não mapeadas.
"""
from __future__ import annotations
import argparse,json,os,sqlite3,sys,uuid
from decimal import Decimal,InvalidOperation
from pathlib import Path
NAMESPACE=uuid.UUID("d3b61b5c-95e2-4d75-a4c5-8d4f8c4f3d91")
MAPPED={"categorias","produtos","mesas","comandas","comanda_itens","operacoes_aplicadas","sync_refs"}
def stable_id(table,key): return str(uuid.uuid5(NAMESPACE,f"{table}:{key}"))
def cents(value):
 try: amount=Decimal(str(value))
 except (InvalidOperation,ValueError) as exc: raise ValueError(f"valor inválido: {value!r}") from exc
 if not amount.is_finite() or amount<0: raise ValueError(f"valor inválido: {value!r}")
 return int((amount*100).quantize(Decimal("1")))
def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--sqlite",required=True,type=Path); p.add_argument("--restaurante-id",required=True,type=uuid.UUID)
 p.add_argument("--database-url",default=None); p.add_argument("--commit",action="store_true")
 a=p.parse_args()
 if not a.sqlite.is_file(): p.error("arquivo SQLite não encontrado")
 src=sqlite3.connect(f"file:{a.sqlite.resolve()}?mode=ro",uri=True); src.row_factory=sqlite3.Row; src.execute("PRAGMA query_only=ON")
 tables={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
 counts={t:src.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in sorted(tables)}
 unmapped={t:n for t,n in counts.items() if n and t not in MAPPED}
 print(json.dumps({"counts":counts,"unmapped_with_rows":unmapped,"mode":"commit" if a.commit else "dry-run"},indent=2))
 if unmapped: print("ABORTADO: existem dados sem mapeamento.",file=sys.stderr); return 2
 if not a.commit: print("Dry-run: nenhuma escrita realizada."); return 0
 dsn=a.database_url or os.environ.get("DATABASE_URL")
 if not dsn: p.error("defina DATABASE_URL ou --database-url")
 try:
  import psycopg
  from psycopg.types.json import Jsonb
 except ImportError: p.error("instale psycopg[binary]")
 rid=str(a.restaurante_id)
 with psycopg.connect(dsn) as pg:
  with pg.transaction():
   pg.execute("SELECT set_config('app.restaurante_id',%s,true)",(rid,))
   if not pg.execute("SELECT 1 FROM restaurantes WHERE id=%s",(rid,)).fetchone(): raise RuntimeError("restaurante inexistente/invisível")
   if pg.execute("SELECT 1 FROM produtos WHERE restaurante_id=%s LIMIT 1",(rid,)).fetchone() or pg.execute("SELECT 1 FROM comandas WHERE restaurante_id=%s LIMIT 1",(rid,)).fetchone(): raise RuntimeError("tenant destino não está vazio; abortando para evitar mistura")
   cats={}
   if "categorias" in tables: cats={r["id"]:r["nome"] for r in src.execute("SELECT * FROM categorias")}
   products={}
   if "produtos" in tables:
    for r in src.execute("SELECT * FROM produtos ORDER BY id"):
     pid=stable_id("produtos",r["id"]); products[r["id"]]=pid
     pg.execute("INSERT INTO produtos(id,restaurante_id,nome,preco_centavos,categoria,ativo) VALUES(%s,%s,%s,%s,%s,%s)",(pid,rid,r["nome"],cents(r["preco"]),cats.get(r["categoria_id"]),bool(r["disponivel"])))
   tables_map={}
   if "mesas" in tables:
    for r in src.execute("SELECT * FROM mesas ORDER BY id"):
     mid=stable_id("mesas",r["id"]); tables_map[r["id"]]=mid
     status=r["status"] if r["status"] in ("livre","ocupada","conta_pedida","indisponivel") else "livre"
     pg.execute("INSERT INTO mesas(id,restaurante_id,numero,status) VALUES(%s,%s,%s,%s)",(mid,rid,r["numero"],status))
   checks={}
   if "comandas" in tables:
    for r in src.execute("SELECT * FROM comandas ORDER BY id"):
     cid=stable_id("comandas",r["id"]); checks[r["id"]]=cid; closed=r["status"]=="fechada"
     pg.execute("INSERT INTO comandas(id,restaurante_id,mesa_id,garcom_nome_snapshot,status,aberta_em,fechada_em,total_centavos) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",(cid,rid,tables_map.get(r["mesa_id"]),r["garcom"],"fechada" if closed else "aberta",r["aberta_em"],r["fechada_em"] if closed else None,cents(r["total"])))
   if "comanda_itens" in tables:
    for r in src.execute("SELECT * FROM comanda_itens ORDER BY id"):
     if r["comanda_id"] not in checks: raise RuntimeError(f"comanda ausente no item {r['id']}")
     pg.execute("INSERT INTO itens_comanda(id,restaurante_id,comanda_id,produto_id,nome_produto_snapshot,qtd,preco_unitario_centavos,observacao,status_cozinha) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",(stable_id("comanda_itens",r["id"]),rid,checks[r["comanda_id"]],products.get(r["produto_id"]),r["nome"],r["qtd"],cents(r["preco_unit"]),r["observacao"],r["status_cozinha"]))
   if "operacoes_aplicadas" in tables:
    for r in src.execute("SELECT * FROM operacoes_aplicadas ORDER BY uuid"):
     try: opid=str(uuid.UUID(r["uuid"]))
     except ValueError: opid=stable_id("operacoes_aplicadas",r["uuid"])
     try: result=json.loads(r["resultado"])
     except (TypeError,ValueError): result={"legacy_result":r["resultado"]}
     pg.execute("INSERT INTO operacoes_offline(id,restaurante_id,payload,status,processado_em,resultado) VALUES(%s,%s,%s,'processada',%s,%s)",(opid,rid,Jsonb({"legacy_uuid":r["uuid"]}),r["aplicada_em"],Jsonb(result)))
   if "sync_refs" in tables:
    for r in src.execute("SELECT * FROM sync_refs ORDER BY ref"):
     if r["comanda_id"] not in checks: raise RuntimeError(f"comanda ausente em sync_ref {r['ref']}")
     pg.execute("INSERT INTO sync_refs(restaurante_id,ref,comanda_id) VALUES(%s,%s,%s)",(rid,r["ref"],checks[r["comanda_id"]]))
   targets={"produtos":"produtos","mesas":"mesas","comandas":"comandas","comanda_itens":"itens_comanda","operacoes_aplicadas":"operacoes_offline","sync_refs":"sync_refs"}
   for old,new in targets.items():
    if old in tables:
     n=pg.execute(f"SELECT count(*) FROM {new} WHERE restaurante_id=%s",(rid,)).fetchone()[0]
     if n!=counts[old]: raise RuntimeError(f"contagem divergente {old}: {counts[old]} != {n}")
 print("Importação confirmada; SQLite original preservado."); return 0
if __name__=="__main__": raise SystemExit(main())
