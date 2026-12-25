# Data of the migrations

## `ciqual-2025.csv`

3,323 foods of the **Ciqual table 2025** of Anses, the French agency for food safety: <https://ciqual.anses.fr>, <https://doi.org/10.57745/RDMHWY>.

It holds the foods whose energy, carbohydrates, protein and fat are known, out of 3,484. The values are for 100 g.

| In the official table | Here |
|---|---|
| `-` | empty: unknown. Only fibre can be |
| `traces` | 0 |
| `< 0,5` | 0.25, half of the limit |
| `Oeuf`, `Boeuf` | `Œuf`, `Bœuf` |

`search_text` holds both names as `searchable` in `src/domain/model/food.py` writes them.

The 2020 edition is under the [Licence Ouverte](https://www.data.gouv.fr/datasets/table-de-composition-nutritionnelle-des-aliments-ciqual/), which asks to name the source. The licence of the 2025 edition is still to be confirmed.

A migration that was released never changes, and neither does this file. A new edition comes with its own file and its own migration, which finds the foods by their `ciqual_code`.
