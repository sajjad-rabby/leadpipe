"""Generate the sample lead list used by the demo.

Kept in the repo so the sample data is reproducible rather than a mystery
file. Run it from the repo root:

    python examples/generate_sample_data.py

The data is synthetic, but the *shape* of a real lead list is preserved:

* the same businesses arrive more than once, through different sources
* some records are incomplete because a form was half-filled
* some leads are stale, because nobody followed up
* a couple of leads opted out and must never be written to a CRM

The result is a pipeline where roughly a quarter of the raw rows are real
opportunities, which is close to what a genuine prospect list looks like
before it is cleaned up.
"""

import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
random.seed(20260109)

HEADER = [
    "name", "business_name", "email", "phone", "website", "city", "country",
    "source", "stage", "tags", "notes", "employee_count",
    "last_activity_days", "opted_out",
]

BUSINESSES = [
    ("Northgate Dental", "northgatedental.co.uk", "Manchester", "UK"),
    ("Bramble & Co Accountants", "brambleco.co.uk", "Leeds", "UK"),
    ("The Copper Kettle", "copperkettle.co.uk", "Bristol", "UK"),
    ("Harbour Point Clinic", "harbourpoint.clinic", "Brighton", "UK"),
    ("Redfern Legal", "redfernlegal.co.uk", "Sheffield", "UK"),
    ("Willowbrook Interiors", "willowbrookinteriors.co.uk", "Bath", "UK"),
    ("Ironwood Logistics", "ironwoodlogistics.co.uk", "Hull", "UK"),
    ("Cedar House B&B", "cedarhouse.co.uk", "Edinburgh", "UK"),
    ("Silverbrook Recruitment", "silverbrookrecruit.co.uk", "Birmingham", "UK"),
    ("Marchfield Fitness", "marchfieldfitness.co.uk", "Cardiff", "UK"),
    ("Pinewood Joinery", "pinewoodjoinery.co.uk", "Norwich", "UK"),
    ("Cardinal Print Studio", "cardinalprint.co.uk", "Newcastle", "UK"),
    ("Elm Grove Nursery", "elmgrovenursery.co.uk", "Oxford", "UK"),
    ("Quayside Coffee", "quaysidecoffee.co.uk", "Liverpool", "UK"),
    ("Beacon Hill Physio", "beaconhillphysio.co.uk", "Glasgow", "UK"),
    ("Thornbury Veterinary", "thornburyvet.co.uk", "Plymouth", "UK"),
    ("Oakfield Electrical", "oakfieldelectrical.co.uk", "Plymouth", "UK"),
    ("Westbourne Architects", "westbournearch.co.uk", "London", "UK"),
    ("Clearwater Plumbing", "clearwaterplumbing.co.uk", "London", "UK"),
    ("Foxglove Florists", "foxgloveflorists.co.uk", "York", "UK"),
]

PEOPLE = [
    "Priya Raman", "Tom Whitfield", "Sofia Marchetti", "Daniel Okafor",
    "Hana Suzuki", "Marta Kowalczyk", "James Faulkner", "Aisha Bello",
    "Lucas Moreau", "Nina Petrova", "Owen Blackwood", "Fatima Zahra",
    "Erik Lindqvist", "Chloe Dubois", "Ravi Menon", "Grace Okonkwo",
    "Marta Nowak", "Yusuf Demir",
]

SOURCES = [
    "website_form", "website_form", "referral", "google_maps", "linkedin",
    "event", "paid_ad", "cold_outreach",
]

STAGES = ["new", "new", "contacted", "contacted", "engaged", "qualified"]


def _phone(index: int) -> str:
    area = ["20 7946", "161 496", "131 496", "117 496", "29 2018"][index % 5]
    return f"+44 {area} {1000 + index:04d}"


def _rows():
    """Build a raw lead list with realistic record quality.

    Not every row is a complete record. In a real list some businesses
    arrive with everything, some with a phone number only, some from a
    half-filled form, and some as a scraped row with a name and a city and
    nothing else. That spread is what makes a qualification threshold
    mean something.
    """
    rows = []
    for index, (business, domain, city, country) in enumerate(BUSINESSES):
        person = PEOPLE[index % len(PEOPLE)]
        source = SOURCES[index % len(SOURCES)]
        stage = STAGES[index % len(STAGES)]
        email = f"{person.split()[0].lower()}@{domain}"
        phone = _phone(index)
        website = f"https://{domain}"
        employees = random.choice([3, 5, 8, 12, 18, 25, 40])
        activity = random.choice([0, 1, 2, 4, 6, 9, 12, 16, 22, 31, 48, 75])
        notes = f"Inbound enquiry via {source.replace('_', ' ')}."
        tags = random.choice(
            ["", "saas", "saas;enterprise", "multi-site", "budget-holder"]
        )

        profile = index % 5

        if profile == 0:
            # Complete: everything present, recent. A qualified lead.
            rows.append([
                person, business, email, phone, website, city, country,
                source, stage, tags, notes, employees, activity, "no",
            ])
        elif profile == 1:
            # Email only, no phone, no website. Reachable but thin.
            rows.append([
                person, business, email, "", "", city, country,
                source, "new", tags, "Submitted the contact form.", employees,
                activity, "no",
            ])
        elif profile == 2:
            # Complete but stale. The record is good; the interest is not.
            rows.append([
                person, business, email, phone, website, city, country,
                source, stage, tags, notes, employees,
                random.choice([95, 120, 150, 180]), "no",
            ])
        elif profile == 3:
            # Phone first, no email. Reachable, but slower to work.
            rows.append([
                person, business, "", phone, website, city, country,
                source, "new", tags, "Found on Google Maps.", employees,
                activity + 9, "no",
            ])
        else:
            # A scraped row: a business name and a city, nothing else.
            rows.append([
                "", business, "", "", "", city, country, "cold_outreach", "new",
                "", "Business name only.", "", "", "no",
            ])

        # The same business arrives again through a different channel. These
        # are the rows a real pipeline gets inflated by. The duplicate only
        # repeats the fields it genuinely shares, so the merge has something
        # to fill in.
        if index % 3 == 0:
            rows.append([
                person, business, email.upper(), phone, website, city, country,
                "google_maps", "new", tags, "Found on Google Maps.", employees,
                activity + 3, "no",
            ])

        # A half-filled form at a free-mail address. Weak evidence, but it
        # is a different inbox, so it is a different record.
        if index % 6 == 0:
            rows.append([
                person, business, f"{person.split()[0].lower()}@gmail.com", "",
                "", city, country, "website_form", "new", "",
                "Submitted the form with only an email.", "", "", "no",
            ])

    # Two leads that must never be contacted or written to a CRM.
    rows.append([
        "Mark Ellery", "Ellery Insurance", "mark@elleryinsurance.co.uk",
        "+44 20 7000 0001", "https://elleryinsurance.co.uk", "London", "UK",
        "event", "contacted", "", "Asked not to be contacted again.", 30, 4,
        "yes",
    ])
    rows.append([
        "Sara Nowak", "Nowak Design", "sara@nowakdesign.co.uk",
        "+44 20 7000 0002", "https://nowakdesign.co.uk", "London", "UK",
        "paid_ad", "new", "", "Unsubscribed from the newsletter.", 6, 2, "yes",
    ])

    return rows


def write_csv(path: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(",".join(HEADER) + "\n")
        for row in _rows():
            cells = []
            for cell in row:
                text = str(cell)
                if any(ch in text for ch in ',"\n'):
                    text = '"' + text.replace('"', '""') + '"'
                cells.append(text)
            handle.write(",".join(cells) + "\n")


def main() -> int:
    write_csv(os.path.join(HERE, "sample_leads.csv"))
    print("sample lead list regenerated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
