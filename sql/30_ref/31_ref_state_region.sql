-- 31_ref_state_region.sql
-- Brazilian states (UF) -> IBGE macro-region (EXT). Source: IBGE, Divisao Regional do Brasil (5 Grandes Regioes).
-- Names use U&'' escapes so this file stays ASCII; PostgreSQL stores proper UTF-8 (e.g. Sao Paulo with a tilde).

DROP TABLE IF EXISTS ref.state_region CASCADE;
CREATE TABLE ref.state_region (
    state        char(2)  PRIMARY KEY,
    ibge_code    smallint NOT NULL UNIQUE,
    state_name   text     NOT NULL,
    region_code  text     NOT NULL CHECK (region_code IN ('N', 'NE', 'CO', 'SE', 'S')),
    region_name  text     NOT NULL,
    source       text     NOT NULL DEFAULT 'IBGE - Divisao Regional do Brasil (Grandes Regioes)'
);
INSERT INTO ref.state_region (state, ibge_code, state_name, region_code, region_name) VALUES
    ('RO', 11, U&'Rond\00F4nia',             'N',  'Norte'),
    ('AC', 12, 'Acre',                        'N',  'Norte'),
    ('AM', 13, 'Amazonas',                    'N',  'Norte'),
    ('RR', 14, 'Roraima',                     'N',  'Norte'),
    ('PA', 15, U&'Par\00E1',                  'N',  'Norte'),
    ('AP', 16, U&'Amap\00E1',                 'N',  'Norte'),
    ('TO', 17, 'Tocantins',                   'N',  'Norte'),
    ('MA', 21, U&'Maranh\00E3o',              'NE', 'Nordeste'),
    ('PI', 22, U&'Piau\00ED',                 'NE', 'Nordeste'),
    ('CE', 23, U&'Cear\00E1',                 'NE', 'Nordeste'),
    ('RN', 24, 'Rio Grande do Norte',         'NE', 'Nordeste'),
    ('PB', 25, U&'Para\00EDba',               'NE', 'Nordeste'),
    ('PE', 26, 'Pernambuco',                  'NE', 'Nordeste'),
    ('AL', 27, 'Alagoas',                     'NE', 'Nordeste'),
    ('SE', 28, 'Sergipe',                     'NE', 'Nordeste'),
    ('BA', 29, 'Bahia',                       'NE', 'Nordeste'),
    ('MG', 31, 'Minas Gerais',                'SE', 'Sudeste'),
    ('ES', 32, U&'Esp\00EDrito Santo',        'SE', 'Sudeste'),
    ('RJ', 33, 'Rio de Janeiro',              'SE', 'Sudeste'),
    ('SP', 35, U&'S\00E3o Paulo',             'SE', 'Sudeste'),
    ('PR', 41, U&'Paran\00E1',                'S',  'Sul'),
    ('SC', 42, 'Santa Catarina',              'S',  'Sul'),
    ('RS', 43, 'Rio Grande do Sul',           'S',  'Sul'),
    ('MS', 50, 'Mato Grosso do Sul',          'CO', 'Centro-Oeste'),
    ('MT', 51, 'Mato Grosso',                 'CO', 'Centro-Oeste'),
    ('GO', 52, U&'Goi\00E1s',                 'CO', 'Centro-Oeste'),
    ('DF', 53, 'Distrito Federal',            'CO', 'Centro-Oeste');

COMMENT ON TABLE ref.state_region IS 'UF -> IBGE code, name and macro-region (EXT, IBGE regional division)';
