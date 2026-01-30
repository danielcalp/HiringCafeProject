# Job Scraper

Asynchronous job scraper built to collect job listings from multiple career websites with controlled concurrency, pagination handling, and safe execution at scale.

The scraper focuses on efficiently processing multiple sites and pages in parallel while ensuring stability through rate limiting and checkpoint saving.

---

## 🚀 What This Script Does

- Scrapes **multiple career websites asynchronously**
- Processes **multiple sites in parallel** using `asyncio`
- Scrapes **multiple pagination pages per site** concurrently
- Stops scraping a site automatically when an empty page is detected
- Collects and enriches each job with:
  - Title
  - URL
  - Description
  - Location (country / state / city when available)
  - Date (when available)
- Saves progress incrementally to avoid data loss

---

## ⚙️ Asynchronous Architecture

- **Site-level concurrency**
  - Multiple sites are scraped in parallel with a configurable limit

- **Page-level concurrency**
  - Each site uses multiple asynchronous workers to process pagination pages

- **Job-level concurrency**
  - Job detail pages are fetched asynchronously in parallel

- **Safe execution**
  - Failures in one site or page do **not** stop the entire scraper
  - Each site is isolated during execution

---

## 🧠 Pagination Logic

- Pagination URLs are automatically discovered
- Pages are processed until:
  - No jobs are found, or
  - No new pagination URLs are available
- When an empty page is detected, scraping for that site stops immediately

---

## 💾 Data Persistence

- Scraped jobs are saved incrementally in batches
- Existing data is loaded and appended safely
- Previously processed sites are skipped automatically
- Final collected data is available in: json_urls/collected_jobs.rar