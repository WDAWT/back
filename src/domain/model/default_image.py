"""The images that the site offers for the supplements, for those who have no photo.

To add one, see `tools/default-images/README.md`.
"""

from dataclasses import dataclass

from src.domain.exceptions import InvalidInputError


@dataclass(frozen=True)
class DefaultImage:
    # Saved with the supplements whose owner chose it, so it never changes.
    id: str
    name: str
    name_en: str
    # What else finds it, besides its two names. Accents, capitals, plurals and small typing
    # mistakes do not matter, nor does the order of the words.
    keywords: tuple[str, ...] = ()


# For any supplement of a given unit: no name finds these ones.
PLAIN_IMAGES = (
    DefaultImage("capsules", "Gélules", "Capsules"),
    DefaultImage("tablets", "Comprimés", "Tablets"),
    DefaultImage("powder", "Poudre", "Powder"),
    DefaultImage("liquid", "Liquide", "Liquid"),
    DefaultImage("sachets", "Sachets", "Sachets"),
)

# When two images suit a name equally, the first one here wins.
NAMED_IMAGES = (
    # Proteins
    DefaultImage("whey", "Whey", "Whey", ("protéine", "protein", "isolate", "isolat")),
    DefaultImage(
        "clear-whey",
        "Clear Whey",
        "Clear whey",
        ("clear protéine", "clear protein", "clear isolate"),
    ),
    DefaultImage(
        "mass-gainer",
        "Mass Gainer",
        "Mass gainer",
        ("gainer", "whey masse", "whey mass", "protéine masse", "prise masse"),
    ),
    DefaultImage("casein", "Caséine", "Casein"),
    DefaultImage(
        "plant-protein",
        "Protéine végétale",
        "Plant protein",
        (
            *("vegan protein", "protéine vegan", "whey vegan", "protéine pois", "pea protein"),
            *("protéine soja", "soy protein", "protéine riz", "rice protein", "protéine chanvre"),
        ),
    ),
    # Training
    DefaultImage("creatine", "Créatine", "Creatine", ("creapure",)),
    DefaultImage(
        "pre-workout",
        "Pre-workout",
        "Pre-workout",
        ("pré workout", "pré entraînement", "avant entraînement"),
    ),
    DefaultImage("bcaa", "BCAA", "BCAA", ("acide aminé ramifié", "branched amino acid")),
    DefaultImage(
        "eaa", "EAA", "EAA", ("acide aminé essentiel", "essential amino acid", "acide aminé")
    ),
    DefaultImage("beta-alanine", "Bêta-alanine", "Beta-alanine", ("alanine",)),
    DefaultImage("citrulline", "Citrulline malate", "Citrulline malate", ("citrulline",)),
    DefaultImage("glutamine", "Glutamine", "Glutamine"),
    DefaultImage("glycine", "Glycine", "Glycine"),
    DefaultImage("taurine", "Taurine", "Taurine"),
    DefaultImage("arginine", "Arginine", "Arginine", ("AAKG",)),
    DefaultImage("carnitine", "L-carnitine", "L-carnitine", ("carnitine",)),
    DefaultImage("caffeine", "Caféine", "Caffeine", ("guarana",)),
    DefaultImage("dextrose", "Dextrose", "Dextrose", ("glucose",)),
    DefaultImage("maltodextrin", "Maltodextrine", "Maltodextrin", ("malto",)),
    DefaultImage(
        "cyclodextrin",
        "Cyclodextrine",
        "Cyclodextrin",
        ("cluster dextrin", "cyclic dextrin", "dextrine cyclique"),
    ),
    DefaultImage(
        "isotonic-drink",
        "Boisson isotonique",
        "Isotonic drink",
        ("isotonique", "isotonic", "boisson effort", "sports drink"),
    ),
    DefaultImage(
        "electrolytes", "Électrolytes", "Electrolytes", ("sodium", "sel minéral", "hydratation")
    ),
    # Plants, digestion and the rest
    DefaultImage("ashwagandha", "Ashwagandha", "Ashwagandha", ("KSM 66",)),
    DefaultImage("turmeric", "Curcuma", "Turmeric", ("curcumine", "curcumin")),
    DefaultImage("theanine", "L-théanine", "L-theanine", ("théanine",)),
    DefaultImage("spirulina", "Spiruline", "Spirulina"),
    DefaultImage(
        "coenzyme-q10", "Coenzyme Q10", "Coenzyme Q10", ("Q10", "CoQ10", "ubiquinol", "ubiquinone")
    ),
    DefaultImage("melatonin", "Mélatonine", "Melatonin"),
    DefaultImage(
        "collagen",
        "Collagène",
        "Collagen",
        ("protéine collagène", "collagen protein", "peptide collagène"),
    ),
    DefaultImage(
        "probiotics",
        "Probiotiques",
        "Probiotics",
        ("ferment lactique", "lactobacillus", "bifidobacterium"),
    ),
    DefaultImage("prebiotics", "Prébiotiques", "Prebiotics", ("inuline", "inulin")),
    DefaultImage("digestive-enzymes", "Enzymes digestives", "Digestive enzymes", ("enzyme",)),
    DefaultImage("lactase", "Lactase", "Lactase"),
    DefaultImage(
        "omega-3",
        "Oméga-3",
        "Omega-3",
        ("oméga", "huile poisson", "fish oil", "EPA DHA", "krill", "foie morue", "cod liver"),
    ),
    DefaultImage("omega-6", "Oméga-6", "Omega-6", ("onagre", "bourrache", "evening primrose")),
    DefaultImage("omega-9", "Oméga-9", "Omega-9"),
    DefaultImage("omega-3-6-9", "Oméga 3-6-9", "Omega 3-6-9"),
    # Vitamins
    DefaultImage(
        "multivitamin",
        "Multivitamines",
        "Multivitamin",
        ("multi vitamine", "vitamine", "multi minéraux", "multiminéraux", "multimineral"),
    ),
    DefaultImage("vitamin-a", "Vitamine A", "Vitamin A", ("rétinol", "bêta carotène")),
    DefaultImage(
        "vitamin-b-complex",
        "Vitamines B (complexe)",
        "Vitamin B complex",
        ("vitamine B", "complexe B", "B complex", "vitamine groupe B", "groupe B"),
    ),
    DefaultImage("vitamin-b1", "Vitamine B1", "Vitamin B1", ("B1", "thiamine")),
    DefaultImage("vitamin-b2", "Vitamine B2", "Vitamin B2", ("B2", "riboflavine", "riboflavin")),
    DefaultImage(
        "vitamin-b3", "Vitamine B3", "Vitamin B3", ("B3", "niacine", "niacin", "nicotinamide")
    ),
    DefaultImage(
        "vitamin-b5",
        "Vitamine B5",
        "Vitamin B5",
        ("B5", "acide pantothénique", "pantothenic acid"),
    ),
    DefaultImage("vitamin-b6", "Vitamine B6", "Vitamin B6", ("B6", "pyridoxine")),
    DefaultImage(
        # The same one is B8 in France and B7 elsewhere.
        "vitamin-b8",
        "Vitamine B8 (biotine)",
        "Vitamin B7 (biotin)",
        ("vitamine B8", "vitamine B7", "B8", "B7", "biotine", "biotin"),
    ),
    DefaultImage(
        "vitamin-b9",
        "Vitamine B9 (folates)",
        "Vitamin B9 (folate)",
        ("vitamine B9", "B9", "acide folique", "folic acid", "folate", "méthylfolate"),
    ),
    DefaultImage(
        "vitamin-b12",
        "Vitamine B12",
        "Vitamin B12",
        ("B12", "cobalamine", "cobalamin", "méthylcobalamine", "methylcobalamin"),
    ),
    DefaultImage(
        "vitamin-c",
        "Vitamine C",
        "Vitamin C",
        ("acide ascorbique", "ascorbic acid", "acérola"),
    ),
    DefaultImage("vitamin-d", "Vitamine D3", "Vitamin D3", ("vitamine D", "D3", "cholécalciférol")),
    DefaultImage(
        "vitamin-d3-k2",
        "Vitamines D3 + K2",
        "Vitamins D3 + K2",
        ("D3 K2", "K2 D3", "vitamine K2 D3", "vitamine D K2", "vitamine D K"),
    ),
    DefaultImage("vitamin-e", "Vitamine E", "Vitamin E", ("tocophérol",)),
    DefaultImage(
        "vitamin-k", "Vitamine K2", "Vitamin K2", ("vitamine K", "K2", "MK7", "ménaquinone")
    ),
    # Minerals
    DefaultImage("magnesium", "Magnésium", "Magnesium"),
    DefaultImage("zinc", "Zinc", "Zinc"),
    DefaultImage("zma", "ZMA", "ZMA"),
    DefaultImage("iron", "Fer", "Iron"),
    DefaultImage("calcium", "Calcium", "Calcium"),
    DefaultImage("potassium", "Potassium", "Potassium"),
    DefaultImage("selenium", "Sélénium", "Selenium"),
    DefaultImage("iodine", "Iode", "Iodine", ("kelp",)),
    DefaultImage("copper", "Cuivre", "Copper"),
    DefaultImage("manganese", "Manganèse", "Manganese"),
    DefaultImage("chromium", "Chrome", "Chromium"),
)

DEFAULT_IMAGES = {image.id: image for image in (*NAMED_IMAGES, *PLAIN_IMAGES)}


def check_default_image(image_id: str | None) -> None:
    if image_id is not None and image_id not in DEFAULT_IMAGES:
        raise InvalidInputError("This default image does not exist.")
