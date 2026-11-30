"""The food dictionary: one place that says what each food is called in English,
Kinyarwanda and French, which surveyed price it uses, what one piece weighs, and who must avoid it.

Columns: id | English words | Kinyarwanda words | French words | WFP price name | grams per piece | flags
Flags: meat, fish, egg, milk, gluten, nuts, pork, alcohol, basic (salt/water: never counted as missing)
"""

TABLE = """
tomato | tomato, tomatoes | inyanya, urunyanya | tomate, tomates | | 100 |
onion | onion, onions, scallion, scallions, spring onion | igitunguru, ibitunguru | oignon, oignons | | 110 |
garlic | garlic | tungurusumu, tungurusumo | ail | | 5 |
ginger | ginger | tangawizi | gingembre | | 15 |
bell_pepper | bell pepper, bell peppers, green pepper, red pepper, green peppers | puwavuro | poivron, poivrons | | 120 |
chili | chili, chilies, chile, chiles, chillies, pili pili, hot pepper, cayenne | urusenda | piment, piments | | 10 |
carrot | carrot, carrots | karoti | carotte, carottes | | 70 |
cabbage | cabbage, cabbages | ishu, amashu | chou, choux | Cabbage | 900 |
eggplant | eggplant, eggplants, aubergine, aubergines | intoryi, urutoryi | aubergine, aubergines | | 300 |
spinach | spinach | epinari | épinards, epinards | | 30 |
greens | kale, collard, collards, collard greens, sukuma wiki, amaranth | imboga, dodo, imbogeri | légumes verts, legumes verts | | 60 |
cassava_leaves | cassava leaves, cassava leaf | isombe | feuilles de manioc | Cassava leaves | 300 |
cassava | cassava, manioc | umwumbati, imyumbati | manioc | Cassava | 400 |
cassava_flour | cassava flour | ifu y'imyumbati, ubugari | farine de manioc | Cassava flour | |
potato | potato, potatoes, irish potatoes | ikirayi, ibirayi | pomme de terre, pommes de terre | Potatoes (Irish) | 150 |
sweet_potato | sweet potato, sweet potatoes | ikijumba, ibijumba | patate douce, patates douces | | 180 |
plantain | plantain, plantains, matoke, matooke, green banana, green bananas, cooking banana | igitoki, ibitoki | banane plantain, bananes plantains | Bananas | 180 |
banana | banana, bananas, ripe bananas | umuneke, imineke | banane, bananes | | 120 |
beans | beans, bean, kidney beans, black-eyed peas, pulses | ibishyimbo, igishyimbo | haricots, haricot | Beans (dry) | |
peas | peas, green peas, pigeon peas | amashaza | petits pois, pois | | |
maize | maize, corn, sweetcorn | ikigori, ibigori | maïs, mais | Maize | 150 |
maize_flour | cornmeal, maize flour, corn flour, posho flour | ifu y'ibigori, kawunga | farine de maïs, farine de mais | Maize flour | |
rice | rice | umuceri | riz | Rice (local) | |
wheat_flour | flour, all-purpose flour, wheat flour | ifu y'ingano, ifarini | farine, farine de blé | | | gluten
bread | bread, baguette, chapati, chapatis | umugati, imigati, capati | pain, pains | | 60 | gluten
pasta | spaghetti, pasta, noodles | amakaroni, makaroni | pâtes, pates, spaghettis | | | gluten
pumpkin | pumpkin, squash | igihaza, ibihaza | citrouille, courge, potiron | | 1500 |
mushroom | mushroom, mushrooms | ibihumyo, igihumyo | champignon, champignons | | 15 |
cucumber | cucumber, cucumbers | kokombure | concombre, concombres | | 250 |
leek | leek, leeks | puwaro | poireau, poireaux | | 120 |
okra | okra | gombo | gombo | | 12 |
zucchini | zucchini, courgette | kurujeti | courgette, courgettes | | 200 |
beetroot | beet, beets, beetroot | betirave | betterave, betteraves | | 120 |
avocado | avocado, avocados | avoka | avocat, avocats | | 200 |
lemon | lemon, lime, lemons, limes, lemon juice | indimu | citron, citrons | | 70 |
orange | orange, oranges | icunga, amacunga | orange, oranges | | 150 |
mango | mango, mangoes | umwembe, imyembe | mangue, mangues | | 250 |
pineapple | pineapple | inanasi | ananas | | 1000 |
papaya | papaya | ipapayi | papaye | | 500 |
apple | apple, apples | pome | pomme, pommes | | 150 |
coriander | coriander, cilantro, parsley | koriyanderi, perisili | coriandre, persil | | 15 |
peanut | peanut, peanuts, groundnut, groundnuts, peanut butter, groundnut paste | ubunyobwa, ikinyiga | arachide, arachides, cacahuète, pâte d'arachide | | | nuts
coconut | coconut, coconut milk | kokonati | coco, noix de coco, lait de coco | | 400 |
beef | beef, steak, meat | inyama, inyama z'inka | boeuf, bœuf, viande | Meat (beef) | | meat
goat | goat, goat meat, mutton, lamb | ihene, inyama z'ihene | chèvre, chevre | | | meat
chicken | chicken | inkoko, inyama z'inkoko | poulet | | 1200 | meat
pork | pork, bacon, ham | ingurube, akabenz, inyama z'ingurube | porc | | | meat pork
fish | fish, tilapia | ifi, amafi, isamake | poisson, poissons | | 300 | fish
dried_fish | dried fish, smoked fish, crayfish, shrimp, prawns, sardines, sambaza, dagaa | isambaza, indagara | poisson fumé, poisson séché | Fish (dry) | 50 | fish
egg | egg, eggs | igi, amagi | oeuf, oeufs, œuf, œufs | | 55 | egg
milk | milk, cream, yogurt, yoghurt | amata, ikivuguto | lait, crème, yaourt | | | milk
butter | butter, ghee, margarine | amavuta y'inka | beurre | | | milk
cheese | cheese | foromaje | fromage | | | milk
oil | oil, vegetable oil, cooking oil, olive oil | amavuta, amavuta yo guteka | huile | Oil | |
sugar | sugar, honey | isukari, ubuki | sucre, miel | Sugar | |
salt | salt | umunyu | sel | Salt | | basic
water | water | amazi | eau | | | basic
black_pepper | black pepper, ground pepper, white pepper, pepper | urusenda rw'umukara | poivre | | | basic
spices | cumin, paprika, curry, curry powder, turmeric, thyme, bay leaf, bay leaves, cinnamon, cardamom, cloves, spices, nutmeg, oregano, rosemary, seasoning, garam masala, allspice, vanilla, mustard, celery | ibirungo | épices, epices | | |
broth | broth, stock, bouillon | sosi | bouillon | | |
tomato_paste | tomato paste, tomato sauce, tomatoes paste | sosi y'inyanya | concentré de tomate, purée de tomate | | 70 |
vinegar | vinegar | vinegere | vinaigre | | |
soy_sauce | soy sauce | soya sosi | sauce soja | | | gluten
yeast | yeast, baking powder, baking soda | umusemburo | levure | | |
beer | beer, wine | inzoga, byeri | bière, vin | | | alcohol
sorghum | sorghum, sorghum flour | amasaka | sorgho | Sorghum | |
"""

# Names used by the photo model -> food id. Foods Yumodi has no use for are left out.
PHOTO_LABELS = {
    "Tomato": "tomato", "Onion": "onion", "Garlic": "garlic", "Ginger": "ginger", "Pepper": "bell_pepper",
    "Carrots": "carrot", "Cabbage": "cabbage", "Aubergine": "eggplant", "Potato": "potato", "Leek": "leek",
    "Mushroom": "mushroom", "Cucumber": "cucumber", "Zucchini": "zucchini", "Red-Beet": "beetroot",
    "Avocado": "avocado", "Banana": "banana", "Lemon": "lemon", "Lime": "lemon", "Orange": "orange",
    "Mango": "mango", "Pineapple": "pineapple", "Papaya": "papaya", "Apple": "apple", "Satsumas": "orange",
}


def _words(cell: str) -> list[str]:
    return [w.strip() for w in cell.split(",") if w.strip()]


def foods() -> list[dict]:
    out = []
    for line in TABLE.strip().splitlines():
        c = [p.strip() for p in line.split("|")] + [""] * 7
        out.append({"id": c[0], "en": _words(c[1]), "rw": _words(c[2]), "fr": _words(c[3]), "price": c[4] or None,
                    "grams": float(c[5]) if c[5] else None, "flags": c[6].split()})
    return out
