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

## `piece-weights.csv`

What one piece weighs, for 118 foods of the catalogue that are usually counted: eggs, fruit, vegetables, croissants…

The weights come from the table `WEIGHT` of the **USDA National Nutrient Database for Standard Reference**, release 28, now part of FoodData Central: <https://fdc.nal.usda.gov>. It is in the public domain (CC0), and the USDA asks to be named as the source.

| Column | Content |
|---|---|
| `ciqual_code`, `name` | the food of the catalogue. The name is there to read the file, and a test checks it |
| `piece_weight` | in grams, for one piece, with 1 decimal |
| `usda_number`, `usda_measure` | the line of the USDA it comes from, with its number `NDB_No` and its measure |

- The measure is the medium size when there are several, and the large size for the eggs of a hen, close to the average of 50 g without the shell. The sizes come from the United States: a cucumber or a pita can weigh less here.
- The weight is what is eaten: an avocado without its skin and stone, an apple with its skin. When the table only has the whole fruit, such as a pear or a peach, the peeled one gets the same weight, a few grams too many.
- A weight for several pieces, or for half of one, is brought back to one.
- A food without a close equivalent has no weight, such as a slice of bread, or an oyster, which is much bigger there. Whoever eats it types its weight.

## A new edition

A migration that was released never changes, and neither do these files. A new edition comes with its own file and its own migration, which finds the foods by their `ciqual_code`.
