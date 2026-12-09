BEGIN;

CREATE TABLE IF NOT EXISTS _migracao_id_map (
  tabela TEXT NOT NULL,
  id_antigo BIGINT NOT NULL,
  id_novo UUID NOT NULL,
  restaurante_id UUID NOT NULL REFERENCES restaurantes(id) ON DELETE RESTRICT,
  criado_em TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (restaurante_id, tabela, id_antigo),
  UNIQUE (restaurante_id, tabela, id_novo)
);

CREATE INDEX IF NOT EXISTS idx_migracao_id_map_restaurante
  ON _migracao_id_map (restaurante_id, tabela, id_antigo);

ALTER TABLE _migracao_id_map ENABLE ROW LEVEL SECURITY;
ALTER TABLE _migracao_id_map FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON _migracao_id_map;
CREATE POLICY tenant_isolation ON _migracao_id_map
  USING (restaurante_id = app_restaurante_uuid())
  WITH CHECK (restaurante_id = app_restaurante_uuid());

GRANT SELECT, INSERT ON _migracao_id_map TO app_role;

-- O mapa é evidência de migração e não deve ser alterado após a gravação.
CREATE OR REPLACE FUNCTION impedir_mutacao_mapa_migracao()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'mapa de migração é imutável' USING ERRCODE = '42501';
END
$$;
DROP TRIGGER IF EXISTS migracao_id_map_immutable ON _migracao_id_map;
CREATE TRIGGER migracao_id_map_immutable
  BEFORE UPDATE OR DELETE ON _migracao_id_map
  FOR EACH ROW EXECUTE FUNCTION impedir_mutacao_mapa_migracao();

COMMIT;
