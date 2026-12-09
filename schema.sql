-- Public Library Book Lending & Membership System
-- SQLite schema

DROP TABLE IF EXISTS Loans;
DROP TABLE IF EXISTS Members;
DROP TABLE IF EXISTS Books;

CREATE TABLE Books (
    book_id          INTEGER PRIMARY KEY,
    title            TEXT    NOT NULL,
    author           TEXT    NOT NULL,
    genre            TEXT    NOT NULL,
    publish_year     INTEGER,
    total_copies     INTEGER NOT NULL CHECK (total_copies >= 0),
    available_copies INTEGER NOT NULL CHECK (available_copies >= 0)
);

CREATE TABLE Members (
    member_id       INTEGER PRIMARY KEY,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE,
    membership_type TEXT NOT NULL CHECK (membership_type IN ('Adult', 'Student', 'Senior', 'Child')),
    join_date       DATE NOT NULL
);

CREATE TABLE Loans (
    loan_id     INTEGER PRIMARY KEY,
    book_id     INTEGER NOT NULL REFERENCES Books(book_id),
    member_id   INTEGER NOT NULL REFERENCES Members(member_id),
    borrow_date DATE NOT NULL,
    due_date    DATE NOT NULL,
    return_date DATE            -- NULL means the book is still checked out
);

CREATE INDEX idx_loans_book   ON Loans(book_id);
CREATE INDEX idx_loans_member ON Loans(member_id);
CREATE INDEX idx_loans_due    ON Loans(due_date);
