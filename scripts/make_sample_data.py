"""
Creates the FICTIONAL sample data in data/ (all names, companies, emails and
numbers are made up). Run it again any time to reset the sample files:

    python scripts/make_sample_data.py
"""

import random
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

random.seed(42)  # same "random" data every time
DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)

# --- Routes -------------------------------------------------------------------
routes = pd.DataFrame([
    {"Route code": "NORTH", "Name": "North loop", "State": "WA", "Departure time": "04:00",
     "Max weight lb": 20000, "Max stops": 12, "Default truck": "TRK-11"},
    {"Route code": "SOUTH", "Name": "South corridor", "State": "OR", "Departure time": "05:00",
     "Max weight lb": 26000, "Max stops": 14, "Default truck": "TRK-12"},
    {"Route code": "EAST", "Name": "East valley", "State": "ID", "Departure time": "03:30",
     "Max weight lb": 40000, "Max stops": 10, "Default truck": "TRK-20"},
])
cities = {"NORTH": ["Lakeview", "Pine Hill", "Cedar Falls"],
          "SOUTH": ["Riverbend", "Fairmont", "Oakdale"],
          "EAST": ["Stonebridge", "Elk Ridge", "Sunvale"]}
state_of = dict(zip(routes["Route code"], routes["State"]))

# --- Customers ----------------------------------------------------------------
first = ["Oakridge", "Harbor & Pine", "Bluestone", "Copper Kettle", "Willow", "Red Barn",
         "Silver Spoon", "Golden Fork", "Maple Leaf", "Northstar", "Juniper", "Blue Heron",
         "Ironwood", "Sunrise", "Hilltop", "Brightwater", "Cobblestone", "Lantern",
         "Old Mill", "Sage & Salt"]
kinds = [("Grocers", "Grocery"), ("Café", "Café & Bakery"), ("Bistro", "Restaurant"),
         ("Diner", "Restaurant"), ("Market", "Grocery"), ("Pizzeria", "Restaurant"),
         ("Bakery", "Café & Bakery"), ("Hotel Kitchen", "Hotel & Catering")]
customers = []
for i, name in enumerate(first, start=1):
    suffix, segment = kinds[(i * 3) % len(kinds)]
    route = random.choice(list(cities))
    customers.append({
        "ID": i,
        "Account #": f"C-{1000 + i}",
        "Company": f"{name} {suffix}",
        "Segment": segment,
        "Tier": random.choices(["Bronze", "Silver", "Gold"], [6, 3, 1])[0],
        "City": random.choice(cities[route]),
        "State": state_of[route],
        "Route": route,
        "Credit limit $": random.choice([5000, 10000, 15000, 25000, 50000]),
        "Terms (days)": random.choice([0, 7, 14, 30]),
        "Orders by": random.choice(["Phone", "Website", "Email", "EDI"]),
        "Status": random.choices(["Active", "On hold"], [9, 1])[0],
    })
customers = pd.DataFrame(customers)

# --- Contacts -----------------------------------------------------------------
first_names = ["Alex", "Sam", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Jamie", "Drew", "Avery"]
last_names = ["Rivers", "Stone", "Fields", "Brooks", "Hale", "Marsh", "Woods", "Lane", "Frost", "Wells"]
contacts = []
for _, c in customers.iterrows():
    for _ in range(random.choice([1, 2, 2])):  # one or two contacts per customer
        fn, ln = random.choice(first_names), random.choice(last_names)
        contacts.append({"ID": len(contacts) + 1, "Customer ID": c["ID"], "First name": fn,
                         "Last name": ln, "Title": random.choice(["Owner", "Chef", "Buyer", "Manager"]),
                         "Email": f"{fn.lower()}.{ln.lower()}@example.com",
                         "Phone": f"(555) 01{random.randint(10, 99)}-{random.randint(1000, 9999)}"})
contacts = pd.DataFrame(contacts)

# --- Suppliers & products -----------------------------------------------------
suppliers = pd.DataFrame([
    {"ID": 1, "Name": "Green Valley Farms", "Category": "Produce", "Email": "orders@greenvalley.example", "Rating": 4.6},
    {"ID": 2, "Name": "Coastal Catch Co.", "Category": "Seafood", "Email": "sales@coastalcatch.example", "Rating": 4.2},
    {"ID": 3, "Name": "Prairie Dairy", "Category": "Dairy", "Email": "hello@prairiedairy.example", "Rating": 4.8},
    {"ID": 4, "Name": "Mountain Mill", "Category": "Bakery", "Email": "info@mountainmill.example", "Rating": 4.0},
    {"ID": 5, "Name": "Riverside Meats", "Category": "Meat", "Email": "orders@riversidemeats.example", "Rating": 4.4},
])
items = {"Produce": ["Romaine Lettuce", "Roma Tomatoes", "Yellow Onions", "Russet Potatoes"],
         "Seafood": ["Atlantic Salmon Fillet", "Shrimp 21/25", "Cod Loins"],
         "Dairy": ["Whole Milk 1 gal", "Cheddar Block 5 lb", "Butter Unsalted", "Large Eggs 15 dz"],
         "Bakery": ["Burger Buns", "Sourdough Loaf", "All-Purpose Flour 50 lb"],
         "Meat": ["Ground Beef 80/20", "Chicken Breast", "Pork Ribs", "Bacon Sliced"]}
products = []
for _, s in suppliers.iterrows():
    for name in items[s["Category"]]:
        cost = round(random.uniform(4, 90), 2)
        products.append({"ID": len(products) + 1, "SKU": f"{s['Category'][:3].upper()}-{100 + len(products)}",
                         "Name": name, "Category": s["Category"], "Supplier ID": s["ID"],
                         "Cost $": cost, "Price $": round(cost * random.uniform(1.2, 1.5), 2),
                         "Stock on hand": random.randint(0, 300), "Reorder point": random.randint(20, 80)})
products = pd.DataFrame(products)

# --- Orders, order lines & invoices -------------------------------------------
orders, lines, invoices = [], [], []
start = datetime(2026, 9, 1, 8, 0)
for n in range(1, 241):
    c = customers.sample(1, random_state=n).iloc[0]
    created = start + timedelta(hours=n * 10 + random.randint(0, 9), minutes=random.randint(0, 59))
    total = 0.0
    for _ in range(random.randint(1, 4)):
        p = products.sample(1, random_state=n * 7 + len(lines)).iloc[0]
        qty = random.randint(1, 20)
        lines.append({"Order #": f"SO-{5000 + n}", "SKU": p["SKU"], "Qty": qty, "Unit price $": p["Price $"]})
        total += qty * p["Price $"]
    status = random.choices(["Delivered", "Scheduled", "Cancelled"], [8, 2, 1])[0]
    orders.append({"Order ID": n, "Order #": f"SO-{5000 + n}", "Customer ID": c["ID"],
                   "Created at": created.isoformat(timespec="minutes"),
                   "Delivery date": (created.date() + timedelta(days=2)).isoformat(),
                   "Route code": c["Route"], "Status": status,
                   "Priority": random.choices(["Standard", "Rush"], [5, 1])[0],
                   "Total $": round(total, 2)})
    if status == "Delivered":
        inv_date = created.date() + timedelta(days=2)
        due = inv_date + timedelta(days=int(c["Terms (days)"]))
        paid = random.random() < 0.75 or due > date(2026, 12, 1)
        invoices.append({"Invoice #": f"INV-{20000 + len(invoices) + 1}", "Order ID": n,
                         "Customer ID": c["ID"], "Invoice date": inv_date.isoformat(),
                         "Due date": due.isoformat(), "Total $": round(total, 2),
                         "Paid $": round(total, 2) if paid else 0.0,
                         "Status": "Paid" if paid else ("Overdue" if due < date(2026, 12, 18) else "Open")})

tables = {
    "customers": customers, "contacts": contacts, "suppliers": suppliers,
    "products": products, "orders": pd.DataFrame(orders), "order-lines": pd.DataFrame(lines),
    "invoices": pd.DataFrame(invoices), "routes": routes,
}
for name, df in tables.items():
    path = DATA / f"sample-{name}.xlsx"
    df.to_excel(path, index=False)
    print(f"{path.name}: {len(df)} rows")
