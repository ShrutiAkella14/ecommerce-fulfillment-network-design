-- 32_ref_price_index.sql
-- IPCA number index (EXT), monthly, Brazil. Source: IBGE SIDRA table 1737, variable 2266 (Dec 1993 = 100).
-- Retrieved 2026-11-25 from the URL in source_url; re-verified live against IBGE after loading.
-- D5: money is expressed in BASE-YEAR reais = average index Aug 2017 - Jul 2018 (ref.v_price_basis, CN-68).
-- ref.v_deflator gives, for each month, the factor that converts that month's reais into base-year reais.

DROP TABLE IF EXISTS ref.price_index CASCADE;
CREATE TABLE ref.price_index (
    month       date          PRIMARY KEY CHECK (extract(day FROM month) = 1),
    ipca_index  numeric(12,2) NOT NULL CHECK (ipca_index > 0),
    source      text          NOT NULL DEFAULT 'IBGE SIDRA table 1737, variable 2266 (IPCA number index, Dec 1993 = 100)',
    source_url  text          NOT NULL DEFAULT 'https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/2266/p/201701-201912',
    retrieved   date          NOT NULL DEFAULT date '2026-11-25'
);
INSERT INTO ref.price_index (month, ipca_index) VALUES
    ('2017-01-01', 4793.85), ('2017-02-01', 4809.67), ('2017-03-01', 4821.69), ('2017-04-01', 4828.44),
    ('2017-05-01', 4843.41), ('2017-06-01', 4832.27), ('2017-07-01', 4843.87), ('2017-08-01', 4853.07),
    ('2017-09-01', 4860.83), ('2017-10-01', 4881.25), ('2017-11-01', 4894.92), ('2017-12-01', 4916.46),
    ('2018-01-01', 4930.72), ('2018-02-01', 4946.50), ('2018-03-01', 4950.95), ('2018-04-01', 4961.84),
    ('2018-05-01', 4981.69), ('2018-06-01', 5044.46), ('2018-07-01', 5061.11), ('2018-08-01', 5056.56),
    ('2018-09-01', 5080.83), ('2018-10-01', 5103.69), ('2018-11-01', 5092.97), ('2018-12-01', 5100.61),
    ('2019-01-01', 5116.93), ('2019-02-01', 5138.93), ('2019-03-01', 5177.47), ('2019-04-01', 5206.98),
    ('2019-05-01', 5213.75), ('2019-06-01', 5214.27), ('2019-07-01', 5224.18), ('2019-08-01', 5229.93),
    ('2019-09-01', 5227.84), ('2019-10-01', 5233.07), ('2019-11-01', 5259.76), ('2019-12-01', 5320.25);

CREATE OR REPLACE VIEW ref.v_price_basis AS
SELECT 'base_year_2017-08_to_2018-07'::text AS basis,
       avg(ipca_index)                     AS basis_index,
       count(*)                            AS n_months
FROM ref.price_index
WHERE month BETWEEN date '2017-08-01' AND date '2018-07-01';

CREATE OR REPLACE VIEW ref.v_deflator AS
SELECT p.month, p.ipca_index, b.basis_index / p.ipca_index AS to_base_year
FROM ref.price_index p
CROSS JOIN ref.v_price_basis b;

COMMENT ON TABLE ref.price_index IS 'IPCA number index by month (EXT, IBGE SIDRA 1737/2266)';
COMMENT ON VIEW ref.v_price_basis IS 'D5: base-year price basis = average IPCA Aug 2017 - Jul 2018 (must cover 12 months)';
COMMENT ON VIEW ref.v_deflator IS 'Factor converting reais of a given month into base-year reais';
