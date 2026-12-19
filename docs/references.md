# References

Every source this project draws on, grouped by what it is used for. External values are also listed, with their
value and test range, in [assumptions_ledger.md](assumptions_ledger.md) and in `config/parameters.yaml`.
`tests/unit/test_docs_references.py` checks that every web link in the documentation is listed here.

## Course text

- Chopra, S. (2019). *Supply Chain Management: Strategy, Planning, and Operation* (7th ed.). Pearson. Chapters 3,
  4, 5, 7, 8 and 14; see [academic_foundation.md](academic_foundation.md).

## Data

- Olist. *Brazilian E-Commerce Public Dataset by Olist*. Kaggle.
  https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
- Creative Commons Attribution-NonCommercial-ShareAlike 4.0 licence, which covers the data and everything derived
  from it ([DATA_LICENSE.md](../DATA_LICENSE.md)). https://creativecommons.org/licenses/by-nc-sa/4.0/

## Methods

- Hyndman, R. J., & Koehler, A. B. (2006). Another look at measures of forecast accuracy. *International Journal of
  Forecasting*, 22(4), 679–688. https://doi.org/10.1016/j.ijforecast.2006.03.001 (MASE, in
  [forecasting.md](forecasting.md))
- Ballou, R. H., Rahardja, H., & Sakai, N. (2002). Selected country circuity factors for road travel distance
  estimation. *Transportation Research Part A*, 36(9), 843–848. https://doi.org/10.1016/S0965-8564(01)00044-1
  (Brazil circuity 1.23, `linehaul.circuity`)
- Duan, N. (1983). Smearing estimate: a nonparametric retransformation method. *Journal of the American Statistical
  Association*, 78(383), 605–610. https://doi.org/10.1080/01621459.1983.10478017 (the retransformation named in the
  original design; replaced by the price-level factor, CN-55)
- Huangfu, Q., & Hall, J. A. J. (2018). Parallelizing the dual revised simplex method. *Mathematical Programming
  Computation*, 10(1), 119–142. https://doi.org/10.1007/s12532-017-0130-5 (the paper to cite for the HiGHS solver)

## Official Brazilian sources

| Used for | Source |
|---|---|
| State to macro-region mapping | IBGE, Divisão Regional do Brasil (Grandes Regiões) |
| Price index (IPCA) for base-year reais | IBGE, SIDRA table 1737, variable 2266. https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/2266/p/201701-201912 |
| Linehaul truck tariff | ANTT, Resolução nº 5.820, 30 May 2018, minimum road-freight prices, general cargo. https://anttlegis.antt.gov.br/action/ActionDatalegis.php?acao=abrirTextoAto&link=S&tipo=RES&numeroAto=00005820&seqAto=000&valorAno=2018&orgao=DG%2FANTT%2FMTPA&cod_modulo=161&cod_menu=7796 |
| Truck speed | ESALQ-LOG/USP, technical report 2 for ANTT (minimum freight policy). https://www.gov.br/antt/pt-br/assuntos/cargas/arquivos/arquivos-politica-nacional-de-pisos-minimos-de-frete/arquivos-etapas-de-implementacao-da-pnpm-trc/relatorio-tecnico-2-fealq-esalq-log-usp.pdf |
| Driving hours per day | Lei nº 13.103/2015, art. 235-C. https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2015/lei/l13103.htm |
| Minimum wage 2018 | Decreto nº 9.255/2017 |
| Employer charges on wages | Cavalcante, L. R. (2020). *Encargos trabalhistas no Brasil*. Senado Federal, Texto para Discussão nº 288. https://www12.senado.leg.br/publicacoes/estudos-legislativos/tipos-de-estudos/textos-para-discussao/td288/view |

## Market and industry sources

| Used for | Source |
|---|---|
| Warehouse asking rent (Colliers, Q3 2017) | Mundo Logística. https://mundologistica.com.br/noticias/mercado-nacional-de-condominios-logisticos-retoma-crescimento |
| Warehouse asking rent (CBRE, Q3 2018) | SETCESP. https://setcesp.org.br/noticias/aquisicoes-de-espacos-em-condominios-logisticos-ja-superam-as-de-todo-o-ano-passado/ |
| Warehouse asking rent (JLL, Q4 2018) | Mundo Logística. https://mundologistica.com.br/noticias/mercado-de-condominios-logisticos-se-recupera-em-2018-e-otimismo-segue-neste-ano-segundo-jll |
| Occupancy add-on: condominium fee | Listing on DF Imóveis (rent R$ 30/m², condominium R$ 6/m²). https://www.dfimoveis.com.br/imovel/galpao-0-quartos-aluguel-polo-jk-santa-maria-df-polo-de-desenv-juscelino-kubitschek-trecho-6-conjunto-5-1264956 |
| Occupancy as a share of storage cost | ILOS, via Mundo Logística. https://mundologistica.com.br/artigos/qual-o-valor-da-tranquilidade-operacional-para-o-gestor-de-logistica |
| Trailer volume | DSV Brasil, box semi-trailer dimensions. https://www.dsv.com/pt-br/nossas-solucoes/modais-de-transportes/transporte-rodoviario/tamanhos-de-carretas/carreta-box |
| Cubic-weight divisor (6,000) | Correios/IATA rule, explained by Showmetech. https://www.showmetech.com.br/como-calcular-frete-dos-correios/ |
| Empty-return share (low end) | Mundo Logística. https://mundologistica.com.br/noticias/custo-caminhao-vazio-ociosidade-gera-perdas-bilionarias-transporte |
| Circuity table used to read Ballou et al. | MIT CTL.SC1x course notes, transportation operations. https://courses.edx.org/asset-v1:MITx+CTL.SC1x_1+2T2015+type@asset+block/w10l1_TranspOps_FINAL_ANNOTATED.pdf |
| Hub size and throughput benchmarks | Mercado Livre cross-docks: https://mundologistica.com.br/noticias/mercado-livre-anuncia-cinco-novos-cds-e-dobra-capacidade-operacional ; Cajamar sorting centre: https://www.baguete.com.br/noticias/mercado-livre-abre-centro-de-triagem-em-sp |
| Logistics assistant wage ratio | Salário.com.br, auxiliar de logística. https://www.salario.com.br/profissao/auxiliar-de-logistica-414110 |

## Context for the 2018 price steps

Used in [freight_model.md](freight_model.md) as timing context only; the data cannot show the cause.

- Tecnoblog (Feb 2018), Correios contract freight increase from 6 March 2018.
  https://tecnoblog.net/noticias/correios-aumento-frete-2018/
- Senado Federal, summary of Medida Provisória 832/2018 (minimum road-freight prices).
  https://www12.senado.leg.br/publicacoes/estudos-legislativos/tipos-de-estudos/sumarios-de-proposicoes/mpv832
- Diário do Transporte (25 Aug 2018), road freight after the minimum-price table.
  https://diariodotransporte.com.br/2018/08/25/levantamento-da-cni-aponta-transporte-rodoviario-12-mais-caro-apos-tabela-do-frete/

## Software

- PostgreSQL. https://www.postgresql.org
- PuLP. https://github.com/coin-or/pulp
- HiGHS. https://highs.dev
- COIN-OR CBC (cross-check solver). https://github.com/coin-or/Cbc
- Kaggle API, used by `scripts/download_data.py` to fetch the raw files. https://github.com/Kaggle/kaggle-api
- pandas, NumPy, SciPy, statsmodels, matplotlib, SQLAlchemy, psycopg, PyYAML and pytest; exact versions in
  `requirements.txt` and `requirements-lock.txt`.
- Microsoft Power BI Desktop.
