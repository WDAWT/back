"""One line for each default image. Its name is its `id` in the catalogue of the API."""

from containers import INK, WHITE, Drawing

BLACK = "#1b1c24"
# The brown glass or plastic of a bottle of oil.
AMBER = "#d2881f"
# Those that stand for any supplement, by its unit.
PLAIN = "#8fa39b"

DRAWINGS: dict[str, Drawing] = {
    # Proteins
    "whey": Drawing("bag", "Whey", "#7d2434", 28, tone=0.036),
    "clear-whey": Drawing("bag", "Clear", "#5aa9cb", 225, small="whey", ink="#1d6687"),
    "mass-gainer": Drawing("bag", "Gainer", BLACK, 50, label="#e2662a"),
    "casein": Drawing("bag", "Caséine", "#2b3a78", 272),
    "plant-protein": Drawing("bag", "Vegan", "#4c7a34", 130),
    # Training
    "creatine": Drawing("jar", "Créatine", BLACK, 261, ink=INK, cap="#262832", tone=0.032),
    "pre-workout": Drawing("jar", "PRE", BLACK, 300, small="workout", label="#7434d8"),
    "bcaa": Drawing("jar", "BCAA", BLACK, 14, label="#d1304c"),
    "eaa": Drawing("jar", "EAA", BLACK, 235, label="#1c86c0"),
    "beta-alanine": Drawing("jar", "Bêta", WHITE, 45, small="alanine", label="#e4702a"),
    "citrulline": Drawing("jar", "Citru", WHITE, 140, small="malate", label="#3d9450"),
    "glutamine": Drawing("jar", "Gluta", WHITE, 255, label="#56688a"),
    "glycine": Drawing("jar", "Glycine", WHITE, 200, label="#23858f"),
    "taurine": Drawing("jar", "Taurine", WHITE, 95, label="#f0c62c", ink=INK),
    "arginine": Drawing("flask", "Arg", "#8a3a9c", 320, cap=WHITE, pill="capsule"),
    "carnitine": Drawing("flask", "Carni", "#c23f2c", 32, cap=WHITE, pill="softgel"),
    "caffeine": Drawing("tube", "Caf", "#5a3a26", 60, pill="tablet", pill_color="#f1eeea"),
    "dextrose": Drawing("bag", "Dextro", WHITE, 68, label="#e0832a"),
    "maltodextrin": Drawing("bag", "Malto", WHITE, 185, label="#24897c"),
    "cyclodextrin": Drawing("bag", "Cyclo", WHITE, 290, label="#6650c4"),
    "isotonic-drink": Drawing("bottle", "Iso", "#3bb0cb", 205, ink="#15697d", cap="#15697d"),
    "electrolytes": Drawing("sticks", "Élec", "#2f7fd1", 250),
    # Plants, digestion and the rest
    "ashwagandha": Drawing(
        *("flask", "Ashwa", "#9c5f2c", 72), cap="#d2b987", pill="capsule", pill_color="#c79a5e"
    ),
    "turmeric": Drawing(
        *("flask", "Curcu", "#dd9a17", 88), ink="#8a4f0c", cap="#7a4a1c", pill="capsule"
    ),
    "theanine": Drawing("flask", "Théa", "#7c9a3b", 120, ink="#4f6a1c", cap=WHITE, pill="capsule"),
    "spirulina": Drawing(
        "flask", "Spiru", "#1f5c3a", 136, cap="#d2b987", pill="tablet", tone=0.052
    ),
    "coenzyme-q10": Drawing("flask", "Q10", "#8e2a2a", 22, cap=WHITE, pill="softgel"),
    "melatonin": Drawing("dropper", "Méla", "#343a7c", 280),
    "collagen": Drawing("sticks", "Coll", "#ad4e8c", 330, ink="#8c3a70"),
    "probiotics": Drawing(
        *("flask", "Pro", WHITE, 258), label="#2a66c8", cap="#1d4c98", pill="capsule", tone=0.05
    ),
    "prebiotics": Drawing(
        *("flask", "Pré", WHITE, 158), label="#22915a", cap="#176a41", pill="capsule"
    ),
    "digestive-enzymes": Drawing(
        *("flask", "Enzy", WHITE, 5), label="#d94f74", cap="#a93456", pill="capsule"
    ),
    "lactase": Drawing(
        *("tube", "Lact", "#e4eaf3", 245), ink="#2a5fae", cap="#2a5fae", pill="tablet"
    ),
    "omega-3": Drawing(
        *("flask", "Ω3", AMBER, 212),
        label="#115e6c",
        cap=WHITE,
        pill="softgel",
        pill_color="#e8a33a",
    ),
    "omega-6": Drawing(
        *("flask", "Ω6", AMBER, 345),
        label="#8e2f5c",
        cap=WHITE,
        pill="softgel",
        pill_color="#e8a33a",
    ),
    "omega-9": Drawing(
        *("flask", "Ω9", AMBER, 118),
        label="#566f22",
        cap=WHITE,
        pill="softgel",
        pill_color="#e8a33a",
    ),
    "omega-3-6-9": Drawing(
        *("flask", "Ω369", AMBER, 268),
        label="#26376f",
        cap=WHITE,
        pill="softgel",
        pill_color="#e8a33a",
    ),
    # Vitamins
    "multivitamin": Drawing(
        *("flask", "Multi", WHITE, 168), label="#0f8468", cap="#0a5f4a", pill="tablet"
    ),
    "vitamin-a": Drawing("flask", "A", AMBER, 48, label="#d8552a", cap=WHITE, pill="softgel"),
    "vitamin-b-complex": Drawing(
        *("flask", "B", WHITE, 92),
        small="1-12",
        label="#f0c02a",
        ink=INK,
        cap="#d9a512",
        pill="capsule",
    ),
    "vitamin-b1": Drawing("tube", "B1", "#c98a14", 82, pill="tablet"),
    "vitamin-b2": Drawing("tube", "B2", "#a89417", 102, pill="tablet"),
    "vitamin-b3": Drawing("tube", "B3", "#c4552a", 40, pill="tablet"),
    "vitamin-b5": Drawing("tube", "B5", "#b53a5f", 5, pill="tablet"),
    "vitamin-b6": Drawing("tube", "B6", "#7b4bb3", 303, pill="tablet"),
    "vitamin-b8": Drawing("tube", "B8", "#2f7ba6", 235, pill="tablet"),
    "vitamin-b9": Drawing("tube", "B9", "#3a8b48", 146, pill="tablet"),
    "vitamin-b12": Drawing("dropper", "B12", "#a3243b", 14),
    "vitamin-c": Drawing(
        "tube", "C", "#e8761a", 64, pill="tablet", pill_color="#f3a04a", tone=0.07
    ),
    "vitamin-d": Drawing("dropper", "D3", "#8a4a12", 85, tone=0.062),
    "vitamin-d3-k2": Drawing("dropper", "D3+K2", "#8a4a12", 150, ink="#2f6a3c", cap="#2f6a3c"),
    "vitamin-e": Drawing("flask", "E", AMBER, 128, label="#64892a", cap=WHITE, pill="softgel"),
    "vitamin-k": Drawing("dropper", "K2", "#2f6a3c", 145),
    # Minerals
    "magnesium": Drawing(
        *("flask", "Mg", WHITE, 289), label="#4e45df", cap="#3a33b2", pill="capsule", tone=0.056
    ),
    "zinc": Drawing("tube", "Zn", "#2f6b54", 160, pill="tablet", pill_color="#f3f4f3", tone=0.026),
    "zma": Drawing("flask", "ZMA", BLACK, 170, label="#1f8a74", cap=BLACK, pill="capsule"),
    "iron": Drawing("flask", "Fe", WHITE, 35, label="#9b3b1f", cap="#74290f", pill="tablet"),
    "calcium": Drawing(
        *("flask", "Ca", WHITE, 245),
        label="#5b7da0",
        pill="tablet",
        pill_color="#f1f3f5",
        tone=0.03,
    ),
    "potassium": Drawing("tube", "K", "#7a3fa0", 315, pill="tablet"),
    "selenium": Drawing("flask", "Se", WHITE, 70, label="#b9741b", cap="#8c5510", pill="capsule"),
    "iodine": Drawing("dropper", "Iode", "#54307a", 305),
    "copper": Drawing("tube", "Cu", "#b0623a", 48, pill="tablet"),
    "manganese": Drawing("tube", "Mn", "#a5467b", 345, pill="tablet"),
    "chromium": Drawing("tube", "Cr", "#5c6b7a", 240, pill="tablet", tone=0.022),
    # Any supplement, by its unit
    "capsules": Drawing("flask", "", WHITE, 165, label=PLAIN, pill="capsule", tone=0.014),
    "tablets": Drawing("tube", "", PLAIN, 165, pill="tablet", pill_color="#f3f4f3", tone=0.014),
    "powder": Drawing("jar", "", WHITE, 165, label=PLAIN, tone=0.014),
    "liquid": Drawing("dropper", "", "#6d7f78", 165, tone=0.014),
    "sachets": Drawing("sticks", "", PLAIN, 165, tone=0.014),
}
