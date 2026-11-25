-- 34_ref_warehouse_rent.sql
-- D7: logistics-warehouse asking rents (EXT), high-standard logistics condominiums, R$ per m2 per month.
-- Every observation found is stored with its source. The model uses exactly three rows, marked in model_role:
--   base = Colliers Brazil Q3 2017 (R$ 20.00); low = cheapest state (CE 15.00); high = most expensive state (DF 24.00).
-- Asking rents, not achieved rents. Converted to base-year reais with the average index of each row's quarter.

DROP TABLE IF EXISTS ref.warehouse_rent CASCADE;
CREATE TABLE ref.warehouse_rent (
    obs_id             smallint     PRIMARY KEY,
    publisher          text         NOT NULL,
    period_label       text         NOT NULL,
    quarter_start      date         NOT NULL CHECK (extract(day FROM quarter_start) = 1 AND extract(month FROM quarter_start) IN (1, 4, 7, 10)),
    geography          text         NOT NULL,
    segment            text         NOT NULL DEFAULT 'high-standard logistics condominium, asking rent',
    rent_brl_m2_month  numeric(6,2) NOT NULL CHECK (rent_brl_m2_month > 0),
    model_role         text         CHECK (model_role IN ('base', 'low', 'high')),
    note               text,
    source_url         text         NOT NULL
);
CREATE UNIQUE INDEX warehouse_rent_one_row_per_role ON ref.warehouse_rent (model_role) WHERE model_role IS NOT NULL;

INSERT INTO ref.warehouse_rent (obs_id, publisher, period_label, quarter_start, geography, rent_brl_m2_month, model_role, note, source_url) VALUES
    ( 1, 'Colliers', 'Q3 2017', '2017-07-01', 'BR', 20.00, 'base', 'national average asking rent',               'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 2, 'Colliers', 'Q3 2017', '2017-07-01', 'DF', 24.00, 'high', 'most expensive state in the release (tied with BA)', 'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 3, 'Colliers', 'Q3 2017', '2017-07-01', 'BA', 24.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 4, 'Colliers', 'Q3 2017', '2017-07-01', 'RJ', 22.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 5, 'Colliers', 'Q3 2017', '2017-07-01', 'SP', 19.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 6, 'Colliers', 'Q3 2017', '2017-07-01', 'PB', 17.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 7, 'Colliers', 'Q3 2017', '2017-07-01', 'PE', 17.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 8, 'Colliers', 'Q3 2017', '2017-07-01', 'ES', 16.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    ( 9, 'Colliers', 'Q3 2017', '2017-07-01', 'RS', 16.00, NULL,   NULL,                                         'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    (10, 'Colliers', 'Q3 2017', '2017-07-01', 'CE', 15.00, 'low',  'cheapest state in the release',              'https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento'),
    (11, 'CBRE',     'Q3 2018', '2018-07-01', 'SP', 18.77, NULL,   'Sao Paulo state; isolated warehouses R$ 10-18', 'https://setcesp.org.br/noticias/aquisicoes-de-espacos-em-condominios-logisticos-ja-superam-as-de-todo-o-ano-passado/'),
    (12, 'JLL',      'Q4 2018', '2018-10-01', 'BR', 18.22, NULL,   'national overview; geography not stated explicitly in the article', 'https://mundologistica.com.br/noticias/mercado-de-condominios-logisticos-se-recupera-em-2018-e-otimismo-segue-neste-ano-segundo-jll');

CREATE OR REPLACE VIEW ref.v_warehouse_rent_base_year AS
SELECT w.obs_id, w.publisher, w.period_label, w.geography, w.model_role, w.rent_brl_m2_month,
       w.rent_brl_m2_month * b.basis_index / q.avg_index AS rent_base_year,
       q.n_months
FROM ref.warehouse_rent w
CROSS JOIN ref.v_price_basis b
CROSS JOIN LATERAL (
    SELECT avg(p.ipca_index) AS avg_index, count(*) AS n_months
    FROM ref.price_index p
    WHERE p.month >= w.quarter_start AND p.month < w.quarter_start + interval '3 months'
) q;

COMMENT ON TABLE ref.warehouse_rent IS 'D7: logistics asking rents with sources; model_role marks base / low / high (EXT)';
COMMENT ON VIEW ref.v_warehouse_rent_base_year IS 'Rents converted to base-year reais with the average index of their quarter';
