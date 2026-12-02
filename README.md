# Book Finder

A personal book dashboard on GitHub Pages: https://suomiflash.github.io/books/

* **New from your authors**: new books (this year and last) by every author on your lists, checked every morning.
* **Recommended for you**: hand-picked books by taste group (`recs.csv`).
* **More by authors you like**: their most-read books you don't have yet.
* **Shopping list**: your ThriftBooks list with used prices (`shopping.csv`).
* **My books**: what you've read, are reading or own (`books.csv`).

Tap a book for its description, sample pages (Google Books preview, when the publisher allows one),
and links to Amazon used offers, the Amazon page (new & Kindle), ThriftBooks and Open Library.

## Adding or changing books
* Easiest: the **+ Add or update a book** link at the bottom of the page (or the button in a book's
  details). It opens a short GitHub form; submitting it updates `books.csv` and the page in about 2 minutes.
* Or edit `books.csv` on GitHub (pencil icon). Status: read, reading, owned, want, dnf.
* Shopping list: download the Sheet as CSV and upload it as `shopping.csv`.

Data: Open Library (covers, descriptions, ISBNs). No API keys. Prices come only from your sheet.
