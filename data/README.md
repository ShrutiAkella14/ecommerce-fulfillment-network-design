# Data

## Source

Brazilian E-Commerce Public Dataset by Olist (Kaggle): https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce

Licence: CC BY-NC-SA 4.0 (attribution, non-commercial, share-alike). The raw files are not redistributed in this repository.

## Raw files

Location: `data/raw/` (gitignored). Two ways to get the 9 CSVs:

- **Script:** `python scripts/download_data.py` downloads the archive with the Kaggle API (needs a Kaggle API token,
  see https://github.com/Kaggle/kaggle-api), extracts the 9 files below into `data/raw/` and verifies them.
  It never overwrites existing files unless `--force` is given.
- **By hand:** download the archive from the Kaggle page above, put the 9 CSVs in `data/raw/`, then run
  `python scripts/download_data.py --check` to verify them.

Either way the script exits with 0 only when all 9 files match the table below.

Data-quality check R03 recomputes each size and SHA-256 before loading and compares them with config/raw_files.yaml (same values as below); any mismatch stops the load.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| olist_customers_dataset.csv | 9033957 | 983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2 |
| olist_geolocation_dataset.csv | 61273883 | b514f6fc991b9566aeba02aa5d67e2c3630f034b60a0e05aa0d082a3b66d88d6 |
| olist_order_items_dataset.csv | 15438671 | 0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279 |
| olist_order_payments_dataset.csv | 5777138 | 4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0 |
| olist_order_reviews_dataset.csv | 14451670 | 012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7 |
| olist_orders_dataset.csv | 17654914 | 8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf |
| olist_products_dataset.csv | 2379446 | 3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc |
| olist_sellers_dataset.csv | 174703 | 1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e |
| product_category_name_translation.csv | 2613 | a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278 |
