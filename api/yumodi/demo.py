"""Fills a separate demo database for the presentation: five demo accounts, demo sellers and shops with sample
prices, a catalogue of food and kitchen products with variants and stock, orders in every status (with simulated
payments and deliveries), recipes by a demo cook, feedback, price history and months of activity, so every screen,
dashboard and report has data.

Everything it makes is marked Demo (sellers, products, orders, prices, recipes, reviews, feedback) and every person is
called "Demo …". It never touches the real database (api/yumodi.db): it only runs when DATABASE_URL names a SQLite
file with "demo" in its name that is not api/yumodi.db. From the api folder:

    set DATABASE_URL=sqlite:///demo-market.db
    ..\\ai\\.venv\\Scripts\\python -m yumodi.demo            fill it (does nothing if already filled)
    ..\\ai\\.venv\\Scripts\\python -m yumodi.demo --reset    delete that demo file and fill it again
"""
import os
import random
import sys
from datetime import timedelta

from pathlib import Path

from sqlalchemy import select

from . import ai
from .config import BASE
from .db import (Event, Feedback, Listing, Market, Order, Post, PriceChange, PriceSeen, Product, RefPrice, Review, Seller,
                 SessionLocal, StockMove, User, Variant, create_tables, now)
from .manage import import_wfp
from .prices import import_reference
from .market import SELLABLE, next_number, unit_of

ACCOUNTS = {"buyer": ("+250780000001", "Demo Buyer", "user"), "cook": ("+250780000002", "Demo Cook", "cook"),
            "seller": ("+250780000003", "Demo Seller", "seller"), "admin": ("+250780000004", "Demo Admin", "admin"),
            "kitchen": ("+250780000005", "Demo Kitchen Seller", "seller")}
# Sample prices in RWF per selling unit, for the demo only. Not survey data: shown with a "Demo" mark everywhere.
SAMPLE = {"tomato": 800, "onion": 900, "potato": 500, "carrot": 700, "cabbage": 400, "beans": 1200, "rice": 1600,
          "maize_flour": 900, "cassava": 400, "sweet_potato": 450, "plantain": 3000, "banana": 1500, "avocado": 200,
          "egg": 150, "milk": 700, "oil": 3000, "greens": 300, "spinach": 300, "cassava_leaves": 500, "garlic": 3000,
          "ginger": 2500, "bell_pepper": 1500, "eggplant": 800, "pineapple": 1000, "mango": 300, "beef": 5500,
          "chicken": 7000, "fish": 4000, "dried_fish": 6000, "peanut": 2500, "sugar": 1600, "leek": 300}
STALLS = [("Kimironko", "Demo Kimironko Fresh Stall", "Row B, stall 14", True), ("Kimironko", "Demo Umutoni Vegetables", "Row D, stall 3", False),
          ("Nyabugogo", "Demo Nyabugogo Grains", "Hall 2, stall 40", True), ("Nyabugogo", "Demo Gakiriro Fruits", "Hall 1, stall 9", False),
          ("Nyarugenge", "Demo City Market Greens", "Ground floor, stall 22", True), ("Nyarugenge", "Demo Mama Meat & Fish", "Upper floor, stall 5", True)]
POSTS = [("Isombe with peanut sauce (demo)", ["1 kg cassava leaves", "2 onions", "200 g peanut paste", "1 eggplant"],
          ["Pound the cassava leaves.", "Boil them for 1 hour.", "Add onion, eggplant and peanut paste; simmer 20 minutes."], ["cassava_leaves", "onion", "peanut", "eggplant"], 90),
         ("Ibirayi n'inyama (demo)", ["1 kg potatoes", "500 g beef", "3 tomatoes", "1 onion"],
          ["Brown the beef with onion.", "Add tomatoes and potatoes with water.", "Cook 40 minutes."], ["potato", "beef", "tomato", "onion"], 60),
         ("Quick bean stew (demo)", ["500 g cooked beans", "2 tomatoes", "1 onion", "oil"],
          ["Fry the onion.", "Add tomatoes, then beans.", "Simmer 15 minutes."], ["beans", "tomato", "onion", "oil"], 25),
         ("Fried plantain and avocado (demo)", ["4 plantains", "2 avocados", "oil", "salt"],
          ["Slice and fry the plantain.", "Serve with sliced avocado."], ["plantain", "avocado", "oil"], 20)]
COMMENTS = ["Very good, my family liked it.", "Easy to follow.", "I added more onion.", "Too salty for me.", "Perfect for a weekday."]
COMPLAINTS = [("problem", "The camera did not open on my phone."), ("order", "My order came late."), ("price", "Tomato price is higher at the stall."),
              ("seller", "The seller did not answer on WhatsApp."), ("idea", "Please add more Rwandan breakfast recipes."),
              ("recipe", "One step is missing in a recipe."), ("other", "Can I pay with Airtel Money?"), ("order", "One item was missing.")]



# ---- The product catalogue: kitchen shops and packed food, for the shopping demo -----------------------------------
# The shops are made-up businesses ("Demo …"), not registered companies. Prices are sample seller prices in RWF, chosen
# to look reasonable, never checked at a market. Stock is invented too.
SHOPS = [  # (market, business, stall, city, district, sector, about, delivers, fee, owner key)
    ("Nyarugenge", "Demo Kigali Kitchen Supplies", "Shop 12, near the city market", "Kigali", "Nyarugenge", "Nyarugenge",
     "Pots, pans, knives and small appliances for home and restaurant kitchens. (Demo business.)", True, 1500, "kitchen"),
    ("Kimironko", "Demo Remera Home & Kitchen", "KG 11 Ave, Remera", "Kigali", "Gasabo", "Remera",
     "Plates, cups, storage boxes and cleaning things for the home. (Demo business.)", True, 1000, None),
    ("Huye", "Demo Huye Food and Kitchen Store", "Main road, Ngoma", "Huye", "Huye", "Ngoma",
     "Grains, flour, oil and kitchen basics for families and students in Huye. (Demo business.)", True, 800, None),
    ("Musanze", "Demo Musanze Fresh Produce", "Musanze market, stall 7", "Musanze", "Musanze", "Muhoza",
     "Irish potatoes, vegetables, milk and eggs from farms around Musanze. (Demo business.)", True, 1200, None),
]
TOWNS = {"Huye": ("Huye", "Huye district, Southern Province. Added for the demo; hours not checked."),
         "Musanze": ("Musanze", "Musanze district, Northern Province. Added for the demo; hours not checked.")}
# Where the six food stalls are, and what they say about themselves.
STALL_PLACES = ["Gasabo|Kigali|Fresh vegetables and fruit every morning. (Demo stall.)",
                "Gasabo|Kigali|Leafy greens and vegetables from Rwamagana farms. (Demo stall.)",
                "Nyarugenge|Kigali|Rice, beans, flour and grains by the kilo or the bag. (Demo stall.)",
                "Nyarugenge|Kigali|Bananas, pineapples, mangoes and passion fruit. (Demo stall.)",
                "Nyarugenge|Kigali|Greens, herbs and vegetables in the city market. (Demo stall.)",
                "Nyarugenge|Kigali|Beef, goat, chicken and fish, cut to order. (Demo stall.)"]
# (shop: an index into the stalls (0-5) or SHOPS (6-9), category, name, sub, unit, food, about, specs, variants, min qty)
K, R, H, M = 6, 7, 8, 9
PRODUCTS = [
    # pots and pans
    (K, "pots", "Aluminium cooking pot", "Pots", "piece", "", "Strong pot with a lid, for ugali, beans and stews.",
     {"Material": "Aluminium", "Lid": "Yes"}, [("3 litres", 12000, 14), ("5 litres", 17000, 9), ("8 litres", 24000, 4)], 1),
    (K, "pots", "Stainless steel saucepan", "Saucepans", "piece", "", "Saucepan with a long handle for sauces and milk.",
     {"Material": "Stainless steel", "Handle": "Heat-proof"}, [("1.5 litres", 9500, 11), ("2.5 litres", 13500, 6)], 1),
    (K, "pots", "Non-stick frying pan", "Pans", "piece", "", "For eggs, fried plantain and vegetables, with little oil.",
     {"Coating": "Non-stick", "Use on": "Gas and electric"}, [("24 cm", 15000, 8), ("28 cm", 19000, 3)], 1),
    (K, "pots", "Pressure cooker", "Pots", "piece", "", "Cooks beans in a third of the time. Safety valve and locking lid.",
     {"Material": "Aluminium", "Valve": "Safety valve"}, [("5 litres", 45000, 5), ("7 litres", 55000, 2)], 1),
    (H, "pots", "Clay cooking pot (inkono)", "Traditional", "piece", "", "Hand-made clay pot that keeps food warm.",
     {"Material": "Clay", "Made in": "Rwanda"}, [("Small", 3000, 20), ("Large", 6000, 8)], 1),
    (H, "pots", "Sufuria set", "Pots", "set", "", "Three flat-bottom sufurias that stack inside each other.",
     {"Pieces": "3", "Material": "Aluminium"}, [("Set of 3", 14000, 7)], 1),
    # knives and cutting tools
    (K, "knives", "Kitchen knife set", "Knife sets", "set", "", "Chef's knife, bread knife, utility and paring knives in a block.",
     {"Pieces": "5 knives and a block", "Blade": "Stainless steel"}, [("5 pieces", 18000, 6), ("8 pieces", 26000, 2)], 1),
    (K, "knives", "Chef's knife", "Knives", "piece", "", "A sharp all-purpose knife for meat and vegetables.",
     {"Blade": "20 cm stainless steel"}, [("20 cm", 7500, 15)], 1),
    (K, "knives", "Wooden chopping board", "Boards", "piece", "", "Thick hardwood board that is kind to knives.",
     {"Material": "Hardwood"}, [("Small 30 x 20 cm", 3500, 18), ("Large 45 x 30 cm", 6000, 7)], 1),
    (R, "knives", "Plastic chopping board", "Boards", "piece", "", "Easy to wash. Use one colour for meat and one for vegetables.",
     {"Material": "Food-safe plastic"}, [("Green", 2500, 12), ("Red", 2500, 9), ("Blue", 2500, 0)], 1),
    (K, "knives", "Vegetable peeler and grater set", "Tools", "set", "", "A peeler and a four-sided grater.",
     {"Pieces": "2"}, [("Set", 4000, 10)], 1),
    (K, "knives", "Knife sharpener", "Tools", "piece", "", "Two-stage sharpener for kitchen knives.", {}, [("Standard", 3000, 9)], 1),
    # utensils
    (K, "utensils", "Wooden cooking spoons", "Spoons", "set", "", "Smooth wooden spoons that do not scratch pots.",
     {"Material": "Wood"}, [("Set of 3", 2500, 25), ("Set of 5", 3800, 10)], 1),
    (K, "utensils", "Stainless steel ladle", "Ladles", "piece", "", "Deep ladle for soups and sauces.", {}, [("Standard", 2000, 16)], 1),
    (R, "utensils", "Measuring cups and spoons", "Measuring", "set", "", "Cups from 1/4 to 1 cup and four spoons, for baking.",
     {"Pieces": "8"}, [("Plastic", 4500, 8), ("Stainless steel", 7500, 4)], 1),
    (K, "utensils", "Silicone spatula", "Spatulas", "piece", "", "Heat-proof spatula for non-stick pans.", {}, [("Red", 2500, 10), ("Black", 2500, 6)], 1),
    (R, "utensils", "Colander", "Strainers", "piece", "", "For rice, pasta and washing vegetables.", {}, [("24 cm", 4000, 9)], 1),
    (H, "utensils", "Wooden mortar and pestle", "Traditional", "piece", "", "For pounding cassava leaves, peanuts and spices.",
     {"Material": "Wood"}, [("Medium", 5000, 6), ("Large", 8000, 3)], 1),
    (K, "utensils", "Kitchen tongs", "Tools", "piece", "", "For brochettes and turning meat on the grill.", {}, [("30 cm", 2500, 12)], 1),
    (R, "utensils", "Whisk", "Tools", "piece", "", "Balloon whisk for eggs and batter.", {}, [("Standard", 2000, 7)], 1),
    # plates, cups and serving
    (R, "tableware", "Ceramic dinner plates", "Plates", "set", "", "White ceramic plates, 26 cm.",
     {"Material": "Ceramic", "Size": "26 cm"}, [("Set of 6", 15000, 7), ("Set of 12", 28000, 2)], 1),
    (R, "tableware", "Melamine plates", "Plates", "set", "", "Light plates that do not break, good for children.",
     {"Material": "Melamine"}, [("Set of 6, blue", 8000, 10), ("Set of 6, green", 8000, 4)], 1),
    (R, "tableware", "Tea cups and saucers", "Cups", "set", "", "Six cups with saucers for tea and coffee.", {"Pieces": "12"}, [("Set of 6", 9000, 8)], 1),
    (R, "tableware", "Drinking glasses", "Glasses", "set", "", "Clear glasses for water and juice.", {"Volume": "300 ml"}, [("Set of 6", 7000, 11)], 1),
    (R, "tableware", "Cutlery set", "Cutlery", "set", "", "Forks, knives, spoons and teaspoons for six people.",
     {"Pieces": "24", "Material": "Stainless steel"}, [("24 pieces", 16000, 5)], 1),
    (R, "tableware", "Vacuum flask", "Flasks", "piece", "", "Keeps tea hot for hours.", {}, [("1 litre", 9000, 9), ("2 litres", 13000, 3)], 1),
    (R, "tableware", "Serving bowls", "Bowls", "set", "", "Three bowls in different sizes for rice, sauce and salad.", {}, [("Set of 3", 9500, 6)], 1),
    (R, "tableware", "Dish rack", "Drying", "piece", "", "Two-level rack for plates, cups and cutlery.", {"Material": "Coated steel"},
     [("Small", 9000, 5), ("Large", 12000, 2)], 1),
    # food storage
    (R, "storage", "Food storage containers", "Boxes", "set", "", "Airtight boxes for leftovers and dry food.",
     {"Material": "BPA-free plastic", "Lids": "Airtight"}, [("Set of 3", 6000, 15), ("Set of 5", 9000, 8), ("Set of 10", 16000, 3)], 1),
    (R, "storage", "Glass jars with lids", "Jars", "piece", "", "For sugar, spices, honey and beans.", {"Material": "Glass"},
     [("0.5 litre", 1800, 30), ("1 litre", 2500, 20)], 2),
    (H, "storage", "Rice and flour bin", "Bins", "piece", "", "Keeps 20 kg of rice or flour dry and away from insects.", {},
     [("20 kg", 12000, 4)], 1),
    (H, "storage", "Water jerrycan", "Water", "piece", "", "Food-grade jerrycan with a tight cap.", {}, [("10 litres", 2500, 18), ("20 litres", 4000, 12)], 1),
    (R, "storage", "Lunch box", "Boxes", "piece", "", "Two compartments, for school or work.", {}, [("Pink", 3500, 6), ("Blue", 3500, 8)], 1),
    # appliances
    (K, "appliances", "Blender", "Blenders", "piece", "", "For juice, soups and sauces. One-year shop guarantee (demo).",
     {"Power": "400 W", "Jar": "Plastic"}, [("1.5 litres, 400 W", 35000, 5), ("2 litres, 600 W", 48000, 2)], 1),
    (K, "appliances", "Electric kettle", "Kettles", "piece", "", "Boils water in about four minutes; switches off by itself.",
     {"Volume": "1.7 litres", "Power": "1500 W"}, [("Plastic", 18000, 9), ("Stainless steel", 24000, 4)], 1),
    (R, "appliances", "Rice cooker", "Cookers", "piece", "", "Cooks rice and keeps it warm.", {"Power": "700 W"},
     [("1.8 litres", 38000, 4), ("2.8 litres", 52000, 1)], 1),
    (K, "appliances", "Two-burner gas cooker", "Cookers", "piece", "", "Table-top gas cooker. Gas bottle not included.",
     {"Burners": "2", "Gas": "LPG"}, [("Standard", 45000, 3)], 1),
    (H, "appliances", "Improved charcoal stove (imbabura)", "Stoves", "piece", "", "Uses less charcoal than an open stove.",
     {"Fuel": "Charcoal"}, [("Medium", 8000, 10), ("Large", 12000, 5)], 1),
    (K, "appliances", "Electric hot plate", "Cookers", "piece", "", "One plate, for small kitchens.", {"Power": "1000 W"}, [("Single", 25000, 0)], 1),
    (R, "appliances", "Microwave oven", "Ovens", "piece", "", "For warming food and drinks.", {"Volume": "20 litres", "Power": "700 W"},
     [("20 litres", 95000, 2)], 1),
    # cleaning and hygiene
    (R, "cleaning", "Dishwashing liquid", "Soap", "bottle", "", "Lemon dish soap that cuts grease.", {},
     [("500 ml", 1500, 40), ("1 litre", 2500, 25)], 1),
    (R, "cleaning", "Kitchen sponges", "Sponges", "pack", "", "Soft on one side, scrubbing on the other.", {}, [("Pack of 5", 1200, 30)], 1),
    (R, "cleaning", "Steel wool", "Scrubbers", "pack", "", "For burnt pots.", {}, [("Pack of 6", 1000, 22)], 1),
    (R, "cleaning", "Kitchen towels", "Towels", "set", "", "Cotton towels for drying dishes and hands.", {}, [("Set of 3", 4500, 10)], 1),
    (R, "cleaning", "Bleach", "Disinfectant", "bottle", "", "For cleaning surfaces. Keep away from children.", {}, [("1 litre", 2000, 14)], 1),
    (R, "cleaning", "Pedal rubbish bin", "Bins", "piece", "", "Bin with a foot pedal and lid.", {}, [("15 litres", 7000, 5), ("30 litres", 11000, 2)], 1),
    (K, "cleaning", "Cooking apron", "Aprons", "piece", "", "Cotton apron with a pocket.", {}, [("Black", 4000, 8), ("Green", 4000, 5)], 1),
    # grains and flour
    (0, "grains", "Local long-grain rice", "Rice", "bag", "rice", "Clean Rwandan rice, packed by the stall.", {"Origin": "Rwanda"},
     [("1 kg", 1800, 60), ("5 kg", 8500, 25), ("25 kg", 40000, 6)], 1),
    (2, "grains", "Basmati rice", "Rice", "bag", "rice", "Long, fragrant grains.", {"Origin": "Imported"}, [("5 kg", 14000, 12)], 1),
    (2, "grains", "Red beans", "Beans", "bag", "beans", "Dry beans, sorted and cleaned.", {}, [("1 kg", 1200, 80), ("5 kg", 5800, 20)], 1),
    (2, "grains", "Maize flour (kawunga)", "Flour", "bag", "maize_flour", "Fine maize flour for ugali.", {},
     [("1 kg", 900, 50), ("5 kg", 4300, 18)], 1),
    (H, "grains", "Cassava flour", "Flour", "bag", "cassava", "For ubugali.", {}, [("1 kg", 1000, 40), ("5 kg", 4800, 10)], 1),
    (H, "grains", "Sorghum flour", "Flour", "bag", "", "For porridge (igikoma).", {}, [("1 kg", 1300, 25)], 1),
    (H, "grains", "Sugar", "Sugar", "bag", "sugar", "White sugar.", {}, [("1 kg", 1600, 45), ("5 kg", 7800, 9)], 1),
    # vegetables and fruit
    (M, "produce", "Irish potatoes (ibirayi)", "Potatoes", "bag", "potato", "Fresh from Musanze farms.", {"Origin": "Musanze"},
     [("5 kg", 2500, 40), ("25 kg", 11000, 12), ("50 kg", 21000, 5)], 1),
    (0, "produce", "Tomatoes", "Vegetables", "kg", "tomato", "Firm red tomatoes.", {}, [("1 kg", 900, 35), ("Crate, about 20 kg", 15000, 3)], 1),
    (0, "produce", "Red onions", "Vegetables", "kg", "onion", "Dry red onions.", {}, [("1 kg", 1000, 40), ("Net, 10 kg", 9000, 6)], 1),
    (M, "produce", "Carrots", "Vegetables", "kg", "carrot", "Sweet carrots.", {}, [("1 kg", 700, 30), ("5 kg", 3200, 8)], 1),
    (M, "produce", "Cabbage", "Vegetables", "piece", "cabbage", "Big green cabbages.", {}, [("1 head", 400, 25)], 1),
    (3, "produce", "Cooking bananas (ibitoki)", "Bananas", "bunch", "plantain", "Green cooking bananas.", {},
     [("Small bunch", 3500, 10), ("Large bunch", 7000, 4)], 1),
    (3, "produce", "Sweet bananas", "Fruit", "dozen", "banana", "Ripe dessert bananas.", {}, [("12 bananas", 1500, 20)], 1),
    (3, "produce", "Avocados", "Fruit", "piece", "avocado", "Ready to eat in one or two days.", {}, [("1 avocado", 300, 50), ("5 avocados", 1300, 12)], 1),
    (3, "produce", "Pineapple", "Fruit", "piece", "pineapple", "Sweet pineapples.", {}, [("1 pineapple", 1000, 18)], 1),
    (3, "produce", "Passion fruit", "Fruit", "kg", "", "For juice.", {}, [("1 kg", 1800, 14)], 1),
    (1, "produce", "Amaranth greens (dodo)", "Greens", "bunch", "greens", "Fresh greens.", {}, [("1 bunch", 300, 30)], 1),
    # meat, fish and poultry
    (5, "meat", "Beef", "Beef", "kg", "beef", "Cut to order.", {}, [("1 kg, with bone", 5500, 20), ("1 kg, steak", 7000, 8)], 1),
    (5, "meat", "Goat meat", "Goat", "kg", "", "For brochettes and stews.", {}, [("1 kg", 6500, 10)], 1),
    (5, "meat", "Whole chicken", "Poultry", "piece", "chicken", "Cleaned whole chicken.", {}, [("Broiler", 7000, 9), ("Local (inkoko)", 9000, 4)], 1),
    (5, "meat", "Fresh tilapia", "Fish", "kg", "fish", "From Lake Kivu.", {"Origin": "Lake Kivu"}, [("1 kg", 5000, 12)], 1),
    (5, "meat", "Dried sambaza", "Fish", "pack", "dried_fish", "Small dried fish.", {}, [("500 g", 3000, 15)], 1),
    # dairy and eggs
    (M, "dairy", "Eggs", "Eggs", "tray", "egg", "Farm eggs.", {}, [("Half tray, 15 eggs", 2300, 20), ("Tray, 30 eggs", 4500, 10)], 1),
    (M, "dairy", "Fresh milk", "Milk", "litre", "milk", "Pasteurised milk.", {}, [("1 litre", 900, 40), ("5 litres", 4300, 6)], 1),
    (M, "dairy", "Yoghurt (ikivuguto)", "Yoghurt", "bottle", "", "Thick fermented milk.", {}, [("500 ml", 1200, 20), ("1 litre", 2200, 9)], 1),
    (M, "dairy", "Gouda cheese", "Cheese", "pack", "", "Made in Rwanda.", {}, [("500 g", 7000, 4)], 1),
    # oils and spices
    (H, "oils", "Sunflower cooking oil", "Oil", "bottle", "oil", "Refined sunflower oil.", {},
     [("1 litre", 3200, 30), ("3 litres", 9000, 12), ("5 litres", 14500, 6), ("20 litres", 55000, 1)], 1),
    (2, "oils", "Salt", "Salt", "pack", "salt", "Iodised salt.", {}, [("1 kg", 500, 60)], 1),
    (H, "oils", "Pilau masala", "Spices", "pack", "", "Spice mix for pilau.", {}, [("50 g", 800, 25), ("100 g", 1400, 12)], 1),
    (H, "oils", "Curry powder", "Spices", "pack", "", "Medium hot.", {}, [("100 g", 1200, 15)], 1),
    (2, "oils", "Peanut paste", "Spreads", "pack", "peanut", "Ground roasted peanuts, for sauces.", {}, [("500 g", 2500, 14)], 1),
    (H, "oils", "Honey", "Honey", "bottle", "", "Rwandan honey.", {"Origin": "Rwanda"}, [("500 g", 4500, 8)], 1),
]
RIDERS = [("Demo Moto Express (simulated)", "Demo rider Eric"), ("Demo Kigali Couriers (simulated)", "Demo rider Aline"),
          ("The seller's own rider (demo)", "Demo rider Jean")]
DISTRICT_OF = {"Kigali": ["Gasabo", "Kicukiro", "Nyarugenge"], "Huye": ["Huye"], "Musanze": ["Musanze"]}


def catalogue(s, rnd, t0) -> int:
    """Adds the shops, their products, product orders with deliveries and simulated payments, and the price history.
    Runs once per demo database (also on one filled before the catalogue existed)."""
    by_phone = {u.phone: u for u in s.scalars(select(User))}
    if ACCOUNTS["kitchen"][0] not in by_phone:
        p, n, r = ACCOUNTS["kitchen"]
        by_phone[p] = User(phone=p, name=n, role=r, credits=10, prefs={"lang": "en"}, created=t0 - timedelta(days=90))
        s.add(by_phone[p])
    mk = {m.name: m for m in s.scalars(select(Market))}
    for town, (area, about) in TOWNS.items():
        if town not in mk:
            mk[town] = Market(name=town, area=area, about=about, hours="Demo hours: Mon-Sat 7:00-18:00",
                              maps="https://www.google.com/maps/search/?api=1&query=" + f"{town} market Rwanda".replace(" ", "+"))
            s.add(mk[town])
    s.flush()
    stalls = {x.business: x for x in s.scalars(select(Seller))}
    for (business, *_), place in zip(STALLS, STALL_PLACES):
        x = stalls.get(business)
        if x:
            x.district, x.city, x.about = place.split("|")
            x.sector, x.pickup = s.get(Market, x.market_id).name, True
    shops = [stalls.get(b) for _, b, *_ in STALLS]
    for n, (market, business, stall, city, district, sector, about, delivers, fee, key) in enumerate(SHOPS):
        if business in stalls:
            shops.append(stalls[business])
            continue
        u = by_phone[ACCOUNTS[key][0]] if key else User(phone=f"+2507800002{8 + n:02d}", name=f"Demo Seller {8 + n}", role="seller",
                                                         created=t0 - timedelta(days=90))
        s.add(u)
        s.flush()
        x = Seller(user_id=u.id, business=business, market_id=mk[market].id, stall=stall, whatsapp=u.phone, hours="Mon-Sat 8:00-19:00, Sun 10:00-16:00",
                   delivers=delivers, fee=fee, areas=", ".join(DISTRICT_OF[city]), status="verified", whatsapp_public=n % 2 == 0, demo=True,
                   about=about, city=city, district=district, sector=sector, pickup=True, created=t0 - timedelta(days=85))
        s.add(x)
        s.flush()
        shops.append(x)
    made: list[tuple[Product, list[Variant], Seller]] = []
    for shop, cat, name, sub, unit, food, about, specs, variants, least in PRODUCTS:
        x = shops[shop]
        if not x:
            continue
        p = Product(user_id=x.user_id, seller_id=x.id, name=name, about=about, category=cat, sub=sub, unit=unit, min_qty=least,
                    specs=specs, food=food if food in SELLABLE else "", demo=True, created=t0 - timedelta(days=rnd.randint(20, 80)),
                    updated=t0 - timedelta(days=rnd.randint(0, 6)))
        s.add(p)
        s.flush()
        vs = [Variant(user_id=x.user_id, product_id=p.id, label=label, rwf=rwf, stock=stock, updated=p.updated) for label, rwf, stock in variants]
        s.add_all(vs)
        s.flush()
        for v in vs:
            s.add(StockMove(user_id=x.user_id, variant_id=v.id, change=v.stock, why="seller", at=p.created))
        made.append((p, vs, x))

    # Product orders in every delivery state, with simulated payments, failed and refunded ones.
    buyers = [u for ph, u in sorted(by_phone.items()) if u.name.startswith("Demo Buyer")]
    plan = (["new"] * 2 + ["confirmed", "preparing", "assigned", "picked", "out", "ready"] + ["delivered"] * 9 + ["cancelled", "declined"])
    for n, status in enumerate(plan):
        who = buyers[0] if n % 3 == 0 else rnd.choice(buyers)
        pick = [m for m in made if status not in ("assigned", "picked", "out") or m[2].delivers]
        p0, _, x = rnd.choice(pick)
        mine = [m for m in made if m[2].id == x.id]
        lines = []
        for p, vs, _ in rnd.sample(mine, min(len(mine), rnd.randint(1, 3))):
            v = rnd.choice([v for v in vs if v.stock] or vs)
            q = max(p.min_qty, rnd.randint(1, 2))
            lines.append({"food": p.food, "product": p.id, "variant": v.id, "name": f"{p.name} ({v.label})", "qty": q, "unit": p.unit,
                          "rwf": v.rwf, "total": v.rwf * q})
        method = "pickup" if status == "ready" else "delivery" if status in ("assigned", "picked", "out") or x.delivers and rnd.random() < 0.7 else "pickup"
        flow = {"new": [], "confirmed": ["confirmed"], "preparing": ["confirmed", "preparing"], "assigned": ["confirmed", "preparing", "assigned"],
                "picked": ["confirmed", "preparing", "assigned", "picked"], "out": ["confirmed", "preparing", "assigned", "picked", "out"],
                "ready": ["confirmed", "preparing", "ready"], "cancelled": ["cancelled"], "declined": ["declined"],
                "delivered": ["confirmed", "preparing", *(["assigned", "picked", "out"] if method == "delivery" else ["ready"]), "delivered"]}[status]
        at = t0 - timedelta(days=rnd.uniform(0, 2) if status not in ("delivered", "cancelled", "declined") else rnd.uniform(1, 40))
        steps = [["new", (at).isoformat() + "Z", "buyer", ""]]
        for i, st in enumerate(flow, start=1):
            steps.append([st, (at + timedelta(minutes=35 * i)).isoformat() + "Z", "buyer" if st == "delivered" and i % 2 else "seller",
                          "Sorry, this is out of stock today (demo)" if st in ("cancelled", "declined") else ""])
        pay = rnd.choice(["mtn", "airtel"] if n % 2 == 0 else ["mtn", "cash_delivery" if method == "delivery" else "cash_pickup"])
        pay_status, source, ref = "unpaid", "", ""
        if pay in ("mtn", "airtel") and status not in ("new", "declined"):
            pay_status, source, ref = "paid", "simulated", f"SIM-D{n:05d}"
            steps.insert(2 if len(steps) > 2 else 1, ["paid", (at + timedelta(minutes=10)).isoformat() + "Z", "simulation",
                                                     f"Simulated {'MTN Mobile Money' if pay == 'mtn' else 'Airtel Money'} payment, ref {ref}. No money moved."])
        elif status == "delivered":
            pay_status = "paid"  # cash, recorded by the seller
        if n == 3 and pay in ("mtn", "airtel"):
            pay_status = "failed"
        if status == "cancelled" and pay_status == "paid":
            pay_status = "refunded"
        fee = x.fee if method == "delivery" else 0
        sub = sum(ln["total"] for ln in lines)
        district = rnd.choice(DISTRICT_OF.get(x.city, ["Gasabo"]))
        o = Order(ref=f"YO-P{n + 1:05d}", user_id=who.id, seller_id=x.id, seller_name=x.business, lines=lines, subtotal=sub, fee=fee, total=sub + fee,
                  method=method, address=f"Demo address, {district}" if method == "delivery" else "", district=district if method == "delivery" else "",
                  contact=f"{who.name}, {who.phone}", lang=(who.prefs or {}).get("lang", "en"), status=status, steps=steps, pay_mode=pay,
                  pay_status=pay_status, pay_source=source, pay_ref=ref, stars=rnd.choice([0, 4, 5]) if status == "delivered" else 0,
                  stock_taken=bool(flow) and status not in ("cancelled", "declined"), test=True, demo=True, at=at)
        if "assigned" in flow:
            partner, rider = RIDERS[n % len(RIDERS)]
            o.delivery = {"partner": partner, "rider": rider, "ref": f"DL-D{n:05d}", "eta": (at + timedelta(minutes=35 * 6)).isoformat() + "Z",
                          "simulated": True}
        if "confirmed" in flow:
            o.invoice_no = f"YUM-INV-{next_number(s, 'invoice'):06d}"
        if pay_status in ("paid", "refunded"):
            o.receipt_no = f"YUM-RCT-{next_number(s, 'receipt'):06d}"
        s.add(o)
        s.add(Event(user_id=who.id, kind="order", ref=o.ref, status="new", at=at))

    # Price history: sample prices marked Demo (weekly, two Kigali markets), and the WFP months shipped with Yumodi.
    for food, base in list(SAMPLE.items())[:12]:
        for market in ("Kimironko", "Nyabugogo"):
            for w in range(8, -1, -1):
                day = (t0 - timedelta(weeks=w)).date()
                s.add(PriceSeen(food=food, item=ai.FOODS[food]["en"][0].capitalize(), market=market, rwf=round(base * rnd.uniform(0.85, 1.15) / 50) * 50,
                                unit=unit_of(food), observed=str(day), kind="demo", source="Demo sample price (not surveyed)", verified="unverified",
                                notes="Made up for the presentation."))
    run = import_wfp(s)
    import_reference(s)  # the published prices shipped with Yumodi, labelled "Published report"
    return len(made), run.added


def demo_file(url: str) -> Path | None:
    """The demo database's file, or None when the address is not a safe demo database: a SQLite file whose name
    contains "demo" and which is not api/yumodi.db, compared as real paths (so ..\\api\\yumodi.db is caught too)."""
    if not url.startswith("sqlite:///"):
        return None
    path = Path(url.removeprefix("sqlite:///")).resolve()
    real = (BASE / "yumodi.db").resolve()
    return path if "demo" in path.name.lower() and path != real and path.stem.lower() != "yumodi" else None


def safe_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not demo_file(url):
        sys.exit("Refusing to run: set DATABASE_URL to a separate SQLite file with 'demo' in its name, for example\n"
                 "  set DATABASE_URL=sqlite:///demo-market.db")
    return url


def reset(url: str) -> None:
    """Deletes the demo database file and its -wal/-shm files, and nothing else. Stop the demo server first."""
    path = demo_file(url)
    assert path, "safe_url() checks this first"
    for f in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            f.unlink(missing_ok=True)
        except PermissionError:
            sys.exit(f"Cannot delete {f.name}: it is open. Close the demo server window first, then try again.")
    print(f"Deleted the demo database {path.name}.")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    url = safe_url()
    if "--reset" in argv:
        reset(url)
    create_tables()
    rnd, t0 = random.Random(2026), now()
    with SessionLocal() as s:
        if s.scalar(select(User).where(User.phone == ACCOUNTS["buyer"][0])):
            if s.scalar(select(Product.id).limit(1)):
                print("This demo database is already filled. To start again: python -m yumodi.demo --reset")
                return 0
            products, months = catalogue(s, random.Random(2027), t0)  # a demo database made before the catalogue
            s.commit()
            print(f"Added the product catalogue to this demo database: {products} products, {months} WFP price months.")
            return 0
        made = {k: User(phone=p, name=n, role=r, credits=10, prefs={"lang": "en"}, created=t0 - timedelta(days=120))
                for k, (p, n, r) in ACCOUNTS.items() if k != "kitchen"}
        buyers = [User(phone=f"+2507800001{i:02d}", name=f"Demo Buyer {i}", credits=10, prefs={"lang": rnd.choice(["en", "rw", "fr"])},
                       created=t0 - timedelta(days=rnd.randint(5, 110))) for i in range(2, 16)]
        owners = [User(phone=f"+2507800002{i:02d}", name=f"Demo Seller {i}", role="seller", created=t0 - timedelta(days=100)) for i in range(2, 8)]
        s.add_all([*made.values(), *buyers, *owners])
        s.flush()
        mk = {m.name: m for m in s.scalars(select(Market))}
        for m in mk.values():
            m.hours = m.hours or "Demo hours: Mon-Sun 6:00-19:00"

        # Sellers: the demo seller account owns the first stall; one more waits for an admin check. The sample stalls
        # show their (made-up) WhatsApp numbers, so the WhatsApp step of the demo works; real sellers choose this.
        sellers = []
        for n, (market, business, stall, delivers) in enumerate(STALLS):
            u = made["seller"] if n == 0 else owners[n - 1]
            sellers.append(Seller(user_id=u.id, business=business, market_id=mk[market].id, stall=stall, whatsapp=u.phone,
                                  hours="Mon-Sat 7:00-19:00", delivers=delivers, fee=1000 if delivers else 0,
                                  areas="Remera, Kimironko, Kacyiru" if delivers else "", status="verified", demo=True, whatsapp_public=True,
                                  created=t0 - timedelta(days=95)))
        sellers.append(Seller(user_id=owners[-1].id, business="Demo New Stall (waiting)", market_id=mk["Kimironko"].id,
                              stall="Row A, stall 1", whatsapp=owners[-1].phone, status="pending", demo=True))
        s.add_all(sellers)
        s.flush()

        # Prices: each verified seller sells most foods; 60 days of price history around the sample price.
        for x in sellers[:6]:
            for f in rnd.sample(list(SAMPLE), 24):
                base, unit = SAMPLE[f], unit_of(f)
                price = base
                for d in range(60, -1, -rnd.choice([7, 10, 14])):
                    price = max(50, round(base * rnd.uniform(0.85, 1.2) / 50) * 50)
                    s.add(PriceChange(user_id=x.user_id, seller_id=x.id, food=f, rwf=price, unit=unit, at=t0 - timedelta(days=d, hours=rnd.randint(0, 10))))
                s.add(Listing(user_id=x.user_id, seller_id=x.id, food=f, rwf=price, unit=unit, available=rnd.random() > 0.08,
                              updated=t0 - timedelta(days=rnd.choice([0, 0, 1, 2, 5]))))
        # One price far above the reference, so the outlier check has something to show.
        s.flush()
        odd = s.scalar(select(Listing).where(Listing.seller_id == sellers[1].id, Listing.food == "ginger"))
        if odd:
            odd.rwf, odd.unit = 6000, "kg"
        else:
            s.add(Listing(user_id=sellers[1].user_id, seller_id=sellers[1].id, food="ginger", rwf=6000, unit="kg"))
        for m in mk.values():
            for f, base in SAMPLE.items():
                s.add(RefPrice(market_id=m.id, food=f, rwf=round(base * rnd.uniform(0.9, 1.1) / 50) * 50, unit=unit_of(f), demo=True,
                               updated=t0 - timedelta(days=rnd.choice([1, 2, 4]))))
        s.flush()

        # Orders in every status over three months, numbered like real ones.
        listings = {}
        for li in s.scalars(select(Listing)):
            listings.setdefault(li.seller_id, []).append(li)
        before = {"new": [], "confirmed": ["confirmed"], "preparing": ["confirmed", "preparing"], "out": ["confirmed", "preparing", "out"],
                  "ready": ["confirmed", "preparing", "ready"], "cancelled": ["cancelled"], "declined": ["declined"]}
        plan = ["new"] * 3 + ["confirmed"] * 2 + ["preparing"] * 2 + ["out", "ready"] * 2 + ["delivered"] * 30 + ["cancelled"] * 3 + ["declined"] * 2
        for n, status in enumerate(plan):
            who = made["buyer"] if n % 4 == 0 else rnd.choice(buyers)
            x = rnd.choice([y for y in sellers[:6] if y.delivers] if status == "out" else sellers[:6])
            method = "delivery" if status == "out" or x.delivers and status != "ready" and rnd.random() < 0.6 else "pickup"
            flows_ = ["new", *(before[status] if status != "delivered" else
                               ["confirmed", "preparing", "out" if method == "delivery" else "ready", "delivered"])]
            at = t0 - timedelta(days=rnd.uniform(0, 3) if status in ("new", "confirmed", "preparing", "out", "ready") else rnd.uniform(1, 90))
            lines = [{"food": li.food, "qty": q, "unit": li.unit, "rwf": li.rwf, "total": li.rwf * q}
                     for li, q in ((li, rnd.randint(1, 3)) for li in rnd.sample(listings[x.id], rnd.randint(2, 5)))]
            sub = sum(ln["total"] for ln in lines)
            fee = x.fee if method == "delivery" else 0
            pay = rnd.choice(["mtn", "airtel", "cash_delivery"] if method == "delivery" else ["mtn", "cash_pickup", "bank"])
            steps = [[st, (at + timedelta(hours=i * 2)).isoformat() + "Z", "buyer" if st in ("new",) or (st == "delivered" and i % 2) else "seller",
                      "Out of stock today" if st in ("cancelled", "declined") else ""] for i, st in enumerate(flows_)]
            paid = status == "delivered" and rnd.random() < 0.85
            o = Order(ref=f"YO-D{n + 1:05d}", user_id=who.id, seller_id=x.id, seller_name=x.business, lines=lines, subtotal=sub, fee=fee,
                      total=sub + fee, method=method, address="Demo address, KG 11 Ave" if method == "delivery" else "",
                      recipe=rnd.choice(["", "Isombe", "Ibirayi n'inyama", "Bean stew"]), lang=(who.prefs or {}).get("lang", "en"),
                      status=status, steps=steps, pay_mode=pay, pay_status="paid" if paid else "pending" if pay in ("mtn", "airtel") and status != "new" else "unpaid",
                      pay_ref="DEMO" + str(rnd.randint(100000, 999999)) if paid and pay in ("mtn", "airtel", "bank") else "",
                      stars=rnd.choice([0, 4, 5, 5, 3]) if status == "delivered" else 0, test=True, demo=True, at=at)
            if "confirmed" in flows_:
                o.invoice_no = f"YUM-INV-{next_number(s, 'invoice'):06d}"
            if paid:
                o.receipt_no = f"YUM-RCT-{next_number(s, 'receipt'):06d}"
            s.add(o)
            s.add(Event(user_id=who.id, kind="order", ref=o.ref, status="new", at=at))

        # A demo cook's recipes, and reviews from demo buyers.
        for title, ingredients, steps, foods, minutes in POSTS:
            p = Post(user_id=made["cook"].id, title=title, about="A demo recipe written for the presentation.", foods=foods,
                     ingredients=ingredients, steps=steps, minutes=minutes, serves=4, status="published",
                     views=rnd.randint(20, 300), demo=True, at=t0 - timedelta(days=rnd.randint(20, 80)))
            s.add(p)
            s.flush()
            for b in rnd.sample(buyers, 4):
                s.add(Review(user_id=b.id, post_id=p.id, stars=rnd.choice([3, 4, 4, 5, 5]), text=rnd.choice(COMMENTS), demo=True,
                             reply=rnd.choice(["", "Thank you!"]), at=t0 - timedelta(days=rnd.randint(1, 19))))

        for n, (cat, msg) in enumerate(COMPLAINTS):
            s.add(Feedback(user_id=rnd.choice(buyers).id, role="user", category=cat, message=msg + " (demo)",
                           status=["new", "new", "review", "resolved"][n % 4], priority="high" if cat in ("order", "seller") else "normal",
                           demo=True, at=t0 - timedelta(days=rnd.randint(0, 40))))

        # Months of activity for the charts: logins, chats and unlocks spread over 120 days.
        rids = list(ai.RECIPES)
        for b in [made["buyer"], *buyers]:
            for _ in range(rnd.randint(10, 40)):
                at = t0 - timedelta(days=rnd.uniform(0, 120))
                kind = rnd.choice(["login", "login", "chat", "chat", "unlock"])
                s.add(Event(user_id=b.id, kind=kind, at=at, ref=rnd.choice(["have", "price", "budget", "quick"]) if kind == "chat" else rnd.choice(rids) if kind == "unlock" else None,
                            tag=rnd.choice(["en", "rw", "fr"]) if kind == "chat" else None, credits=5 if kind == "unlock" else 0))
        s.flush()
        products, months = catalogue(s, random.Random(2027), t0)
        s.commit()
    print(f"Catalogue: {products} products in {len(SHOPS) + len(STALLS)} demo stalls and shops; {months} WFP price months (historical).")
    print("Demo database filled. Demo logins (the code is shown on screen in test mode):")
    for k, (p, n, _) in ACCOUNTS.items():
        print(f"  {k:7} 0{p[4:]}  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
