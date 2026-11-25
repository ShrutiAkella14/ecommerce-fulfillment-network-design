-- 33_ref_linehaul_tariff.sql
-- D6: ANTT minimum road-freight table, general cargo (EXT). Resolucao ANTT 5.820, 30 May 2018, Anexo II, original wording.
-- Unit: R$ per km per loaded axle, by distance band. In force from 30 May 2018 -> deflated with the June 2018 index.
-- Rules (from the resolution): trip cost = rate(band) x km x axles; loading/unloading time is INCLUDED (no separate
-- loading charge); with no return cargo, use the band of DOUBLE the distance (cost = rate(band of 2d) x 2d x axles);
-- tolls, carrier profit and income taxes/ICMS/COFINS are EXCLUDED. Axles and empty-return share are set in parameters.yaml.

DROP TABLE IF EXISTS ref.linehaul_tariff CASCADE;
CREATE TABLE ref.linehaul_tariff (
    cargo_type        text         NOT NULL CHECK (cargo_type = 'carga_geral'),
    km_from           integer      NOT NULL CHECK (km_from >= 1),
    km_to             integer      NOT NULL,
    rate_per_km_axle  numeric(6,2) NOT NULL CHECK (rate_per_km_axle > 0),
    price_month       date         NOT NULL DEFAULT date '2018-06-01',
    resolution        text         NOT NULL DEFAULT 'ANTT Resolucao 5.820, 30 May 2018, Anexo II (original wording)',
    source_url        text         NOT NULL DEFAULT 'https://anttlegis.antt.gov.br/action/ActionDatalegis.php?acao=abrirTextoAto&link=S&tipo=RES&numeroAto=00005820&seqAto=000&valorAno=2018&orgao=DG%2FANTT%2FMTPA&cod_modulo=161&cod_menu=7796',
    copy_url          text         NOT NULL DEFAULT 'https://cargapesada.com.br/wp-content/uploads/2018/06/tabela-de-fretes.pdf',
    PRIMARY KEY (cargo_type, km_from),
    CHECK (km_to > km_from)
);
INSERT INTO ref.linehaul_tariff (cargo_type, km_from, km_to, rate_per_km_axle) VALUES
    ('carga_geral',    1,  100, 2.10), ('carga_geral',  101,  200, 1.28), ('carga_geral',  201,  300, 1.11),
    ('carga_geral',  301,  400, 1.04), ('carga_geral',  401,  500, 1.00), ('carga_geral',  501,  600, 0.98),
    ('carga_geral',  601,  700, 0.96), ('carga_geral',  701,  800, 0.95), ('carga_geral',  801,  900, 0.94),
    ('carga_geral',  901, 1000, 0.93), ('carga_geral', 1001, 1100, 0.92), ('carga_geral', 1101, 1200, 0.92),
    ('carga_geral', 1201, 1300, 0.91), ('carga_geral', 1301, 1400, 0.91), ('carga_geral', 1401, 1500, 0.91),
    ('carga_geral', 1501, 1600, 0.90), ('carga_geral', 1601, 1700, 0.90), ('carga_geral', 1701, 1800, 0.90),
    ('carga_geral', 1801, 1900, 0.90), ('carga_geral', 1901, 2000, 0.89), ('carga_geral', 2001, 2100, 0.89),
    ('carga_geral', 2101, 2200, 0.89), ('carga_geral', 2201, 2300, 0.89), ('carga_geral', 2301, 2400, 0.89),
    ('carga_geral', 2401, 2500, 0.89), ('carga_geral', 2501, 2600, 0.89), ('carga_geral', 2601, 2700, 0.89),
    ('carga_geral', 2701, 2800, 0.89), ('carga_geral', 2801, 2900, 0.88), ('carga_geral', 2901, 3000, 0.88);

CREATE OR REPLACE VIEW ref.v_linehaul_tariff_base_year AS
SELECT t.cargo_type, t.km_from, t.km_to, t.rate_per_km_axle, t.price_month,
       t.rate_per_km_axle * d.to_base_year AS rate_base_year
FROM ref.linehaul_tariff t
JOIN ref.v_deflator d ON d.month = t.price_month;

COMMENT ON TABLE ref.linehaul_tariff IS 'D6: ANTT Res. 5.820/2018 general-cargo minimum freight, R$ per km per axle by distance band (EXT)';
COMMENT ON VIEW ref.v_linehaul_tariff_base_year IS 'Linehaul tariff converted to base-year reais (June 2018 deflator)';
