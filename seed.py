"""Build library.db from schema.sql and fill it with realistic sample data.

Usage:
    python seed.py              # writes library.db next to this file
    python seed.py --today 2026-12-01
"""

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
DB_PATH = HERE / "library.db"

BOOKS = [
    # (title, author, genre, publish_year)
    ("Pride and Prejudice", "Jane Austen", "Classic", 1813),
    ("Emma", "Jane Austen", "Classic", 1815),
    ("Jane Eyre", "Charlotte Bronte", "Classic", 1847),
    ("Wuthering Heights", "Emily Bronte", "Classic", 1847),
    ("Great Expectations", "Charles Dickens", "Classic", 1861),
    ("Moby-Dick", "Herman Melville", "Classic", 1851),
    ("The Great Gatsby", "F. Scott Fitzgerald", "Classic", 1925),
    ("To Kill a Mockingbird", "Harper Lee", "Fiction", 1960),
    ("Beloved", "Toni Morrison", "Fiction", 1987),
    ("The Kite Runner", "Khaled Hosseini", "Fiction", 2003),
    ("Life of Pi", "Yann Martel", "Fiction", 2001),
    ("The Road", "Cormac McCarthy", "Fiction", 2006),
    ("Where the Crawdads Sing", "Delia Owens", "Fiction", 2018),
    ("Lessons in Chemistry", "Bonnie Garmus", "Fiction", 2022),
    ("Tomorrow, and Tomorrow, and Tomorrow", "Gabrielle Zevin", "Fiction", 2022),
    ("1984", "George Orwell", "Science Fiction", 1949),
    ("Brave New World", "Aldous Huxley", "Science Fiction", 1932),
    ("Dune", "Frank Herbert", "Science Fiction", 1965),
    ("The Left Hand of Darkness", "Ursula K. Le Guin", "Science Fiction", 1969),
    ("Project Hail Mary", "Andy Weir", "Science Fiction", 2021),
    ("The Martian", "Andy Weir", "Science Fiction", 2011),
    ("Klara and the Sun", "Kazuo Ishiguro", "Science Fiction", 2021),
    ("The Hobbit", "J.R.R. Tolkien", "Fantasy", 1937),
    ("A Wizard of Earthsea", "Ursula K. Le Guin", "Fantasy", 1968),
    ("The Name of the Wind", "Patrick Rothfuss", "Fantasy", 2007),
    ("Circe", "Madeline Miller", "Fantasy", 2018),
    ("The Night Circus", "Erin Morgenstern", "Fantasy", 2011),
    ("Fourth Wing", "Rebecca Yarros", "Fantasy", 2023),
    ("The Murder of Roger Ackroyd", "Agatha Christie", "Mystery", 1926),
    ("And Then There Were None", "Agatha Christie", "Mystery", 1939),
    ("The Big Sleep", "Raymond Chandler", "Mystery", 1939),
    ("Gone Girl", "Gillian Flynn", "Mystery", 2012),
    ("The Girl with the Dragon Tattoo", "Stieg Larsson", "Mystery", 2005),
    ("The Thursday Murder Club", "Richard Osman", "Mystery", 2020),
    ("The Silent Patient", "Alex Michaelides", "Thriller", 2019),
    ("The Da Vinci Code", "Dan Brown", "Thriller", 2003),
    ("The Woman in the Window", "A.J. Finn", "Thriller", 2018),
    ("Rebecca", "Daphne du Maurier", "Thriller", 1938),
    ("Sapiens", "Yuval Noah Harari", "History", 2011),
    ("Guns, Germs, and Steel", "Jared Diamond", "History", 1997),
    ("The Warmth of Other Suns", "Isabel Wilkerson", "History", 2010),
    ("Team of Rivals", "Doris Kearns Goodwin", "History", 2005),
    ("A Brief History of Time", "Stephen Hawking", "Science", 1988),
    ("The Selfish Gene", "Richard Dawkins", "Science", 1976),
    ("The Gene", "Siddhartha Mukherjee", "Science", 2016),
    ("Cosmos", "Carl Sagan", "Science", 1980),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "Psychology", 2011),
    ("Atomic Habits", "James Clear", "Self-Help", 2018),
    ("The 7 Habits of Highly Effective People", "Stephen R. Covey", "Self-Help", 1989),
    ("Educated", "Tara Westover", "Biography", 2018),
    ("Becoming", "Michelle Obama", "Biography", 2018),
    ("Steve Jobs", "Walter Isaacson", "Biography", 2011),
    ("The Diary of a Young Girl", "Anne Frank", "Biography", 1947),
    ("Charlotte's Web", "E.B. White", "Children", 1952),
    ("Matilda", "Roald Dahl", "Children", 1988),
    ("The Very Hungry Caterpillar", "Eric Carle", "Children", 1969),
    ("Wonder", "R.J. Palacio", "Children", 2012),
    ("Harry Potter and the Sorcerer's Stone", "J.K. Rowling", "Young Adult", 1997),
    ("The Hunger Games", "Suzanne Collins", "Young Adult", 2008),
    ("The Fault in Our Stars", "John Green", "Young Adult", 2012),
    ("The Hate U Give", "Angie Thomas", "Young Adult", 2017),
    ("Clean Code", "Robert C. Martin", "Technology", 2008),
    ("Designing Data-Intensive Applications", "Martin Kleppmann", "Technology", 2017),
    ("Database System Concepts", "Abraham Silberschatz", "Technology", 2019),
    ("Hands-On Machine Learning", "Aurelien Geron", "Technology", 2019),
    ("The Joy of Cooking", "Irma S. Rombauer", "Cooking", 1931),
    ("Salt, Fat, Acid, Heat", "Samin Nosrat", "Cooking", 2017),
    ("Milk and Honey", "Rupi Kaur", "Poetry", 2014),
    ("Leaves of Grass", "Walt Whitman", "Poetry", 1855),
    ("The Body Keeps the Score", "Bessel van der Kolk", "Psychology", 2014),
]

# Some genres get borrowed more than others, which makes "most popular" queries interesting.
GENRE_WEIGHT = {
    "Fiction": 3.0, "Fantasy": 2.6, "Mystery": 2.4, "Thriller": 2.4, "Young Adult": 2.2,
    "Science Fiction": 2.0, "Self-Help": 1.8, "Children": 1.8, "Biography": 1.5,
    "Classic": 1.3, "History": 1.1, "Science": 1.0, "Psychology": 1.2, "Technology": 0.9,
    "Cooking": 0.8, "Poetry": 0.6,
}

# Which genres each member type leans toward.
TYPE_GENRE_BOOST = {
    "Child": {"Children": 6.0, "Young Adult": 2.0, "Fantasy": 1.5},
    "Student": {"Young Adult": 2.5, "Technology": 3.0, "Science": 2.0, "Science Fiction": 1.6},
    "Senior": {"History": 2.5, "Biography": 2.2, "Mystery": 1.8, "Classic": 1.8, "Cooking": 1.6},
    "Adult": {"Thriller": 1.4, "Self-Help": 1.4, "Fiction": 1.3},
}

FIRST = ["Aisha", "Ben", "Carmen", "David", "Elena", "Farah", "George", "Hana", "Ivan", "Jade",
         "Kevin", "Lina", "Marco", "Nora", "Omar", "Priya", "Quinn", "Rosa", "Sam", "Tara",
         "Uma", "Victor", "Wei", "Ximena", "Yusuf", "Zoe", "Arjun", "Bianca", "Chen", "Dmitri",
         "Esther", "Felix", "Grace", "Hiro", "Isla", "Jamal", "Keiko", "Luis", "Maya", "Noah"]
LAST = ["Smith", "Garcia", "Patel", "Kim", "Nguyen", "Johnson", "Lopez", "Chen", "Brown", "Ali",
        "Williams", "Rossi", "Okafor", "Singh", "Martin", "Cohen", "Murphy", "Tanaka", "Silva",
        "Khan", "Davis", "Moore", "Lee", "Rivera", "Shah", "Walker", "Hall", "Young", "King", "Wright"]
MEMBER_TYPES = [("Adult", 0.5), ("Student", 0.22), ("Senior", 0.16), ("Child", 0.12)]

LOAN_DAYS = 21


def build(today: date, n_members: int = 180, n_loans: int = 1400, seed: int = 42) -> Path:
    rng = random.Random(seed)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.executescript((HERE / "schema.sql").read_text())

    # Books
    books = []
    for i, (title, author, genre, year) in enumerate(BOOKS, start=1):
        copies = rng.randint(1, 6) if GENRE_WEIGHT[genre] >= 2 else rng.randint(1, 3)
        books.append([i, title, author, genre, year, copies, copies])

    # Members
    start = today - timedelta(days=365 * 4)
    members, seen = [], set()
    for mid in range(1, n_members + 1):
        fn, ln = rng.choice(FIRST), rng.choice(LAST)
        email = f"{fn.lower()}.{ln.lower()}{mid}@example.com"
        mtype = rng.choices([t for t, _ in MEMBER_TYPES], [w for _, w in MEMBER_TYPES])[0]
        joined = start + timedelta(days=rng.randint(0, (today - start).days - 30))
        members.append((mid, fn, ln, email, mtype, joined.isoformat()))
        seen.add(email)

    # Loans: walk forward through time so active copies never exceed total_copies.
    active = {b[0]: [] for b in books}  # book_id -> list of open loan indexes
    loans = []
    span_start = today - timedelta(days=730)
    borrow_days = sorted(rng.randint(0, (today - span_start).days) for _ in range(n_loans))
    for offset in borrow_days:
        borrow = span_start + timedelta(days=offset)
        eligible = [m for m in members if date.fromisoformat(m[5]) <= borrow]
        if not eligible:
            continue
        m = rng.choice(eligible)
        boost = TYPE_GENRE_BOOST[m[4]]
        weights = [GENRE_WEIGHT[b[3]] * boost.get(b[3], 1.0) for b in books]
        book = rng.choices(books, weights)[0]

        # Close out any loans on this book that were returned before today's borrow.
        active[book[0]] = [i for i in active[book[0]]
                           if loans[i][5] is None or date.fromisoformat(loans[i][5]) > borrow]
        if len(active[book[0]]) >= book[5]:
            continue  # no copy free that day

        due = borrow + timedelta(days=LOAN_DAYS)
        r = rng.random()
        if r < 0.70:
            ret = borrow + timedelta(days=rng.randint(3, LOAN_DAYS))       # on time
        elif r < 0.92:
            ret = borrow + timedelta(days=rng.randint(LOAN_DAYS + 1, 60))  # late
        else:
            ret = None                                                      # never returned (yet)
        if ret is not None and ret > today:
            ret = None  # still out as of today
        loans.append([len(loans) + 1, book[0], m[0], borrow.isoformat(), due.isoformat(),
                      ret.isoformat() if ret else None])
        active[book[0]].append(len(loans) - 1)

    # Keep available_copies consistent with open loans.
    open_counts = {}
    for l in loans:
        if l[5] is None:
            open_counts[l[1]] = open_counts.get(l[1], 0) + 1
    for b in books:
        b[6] = max(b[5] - open_counts.get(b[0], 0), 0)

    con.executemany("INSERT INTO Books VALUES (?,?,?,?,?,?,?)", books)
    con.executemany("INSERT INTO Members VALUES (?,?,?,?,?,?)", members)
    con.executemany("INSERT INTO Loans VALUES (?,?,?,?,?,?)", loans)
    con.commit()
    con.close()
    return DB_PATH


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--today", default=date.today().isoformat(), help="Reference date (YYYY-MM-DD)")
    args = p.parse_args()
    path = build(date.fromisoformat(args.today))
    con = sqlite3.connect(path)
    for t in ("Books", "Members", "Loans"):
        print(f"{t}: {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]} rows")
    print("Open loans:", con.execute("SELECT COUNT(*) FROM Loans WHERE return_date IS NULL").fetchone()[0])
    print(f"Wrote {path}")
