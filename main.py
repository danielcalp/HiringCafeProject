import json
import asyncio
import os
from scraper import JobScraper


# ================= CONFIG =================
BATCH_SIZE = 10
MAX_CONCURRENCY = 2
URLS_FILE = "json_urls\\used_urls.json"
OUTPUT_FILE = "json_urls\\collected_jobs.json"
# ==========================================


# ---------- UTIL ----------
def load_collected_sites():
    """
    Returns a set of websites that have already been collected.
    """
    if not os.path.exists(OUTPUT_FILE):
        return set()

    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            jobs = json.load(f)
    except json.JSONDecodeError:
        return set()

    return {
        job.get("source_site")
        for job in jobs
        if job.get("source_site")
    }


def load_existing_jobs():
    """
    Loads previously saved jobs (for secure appending)
    """
    if not os.path.exists(OUTPUT_FILE):
        return []

    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return []


def save_jobs(jobs):
    """
    Save jobs to disk
    """
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(jobs, f, indent=4, ensure_ascii=False)


# ---------- ASYNC ----------
async def main():
    scraper = JobScraper()

    await scraper.start_rate_limiter()

    with open(URLS_FILE, "r", encoding="utf-8") as f:
        urls = json.load(f)

    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)

    collected_sites = load_collected_sites()
    all_jobs = load_existing_jobs()

    print(f"📦 Sites already collected: {len(collected_sites)}")
    print(f"📂 Jobs loaded: {len(all_jobs)}")

    async def run_site(url):
        async with semaphore:
            try:
                print(f"🔎 Starting: {url}")
                jobs = await scraper.run(url)

                # marca origem
                for job in jobs:
                    job["source_site"] = url

                return jobs

            except Exception as e:
                print(f"❌ Website error {url}: {e}")
                return []

    # 🔁 PROCESSAMENTO EM BATCHES
    for i in range(0, len(urls), BATCH_SIZE):
        batch_number = i // BATCH_SIZE + 1
        batch = urls[i:i + BATCH_SIZE]

        # ⏭️ ignora URLs já coletadas
        batch = [url for url in batch if url not in collected_sites]

        if not batch:
            print(f"⏭️ Batch {batch_number} already collected, skiping...")
            continue

        print(f"\n🚀 Processing batch {batch_number} ({len(batch)} websites)")

        results = await asyncio.gather(
            *(run_site(url) for url in batch),
            return_exceptions=False
        )

        new_jobs = [job for site in results for job in site]

        all_jobs.extend(new_jobs)
        collected_sites.update(batch)

        save_jobs(all_jobs)

        print(f"💾 Batch {batch_number} saved")
        print(f"📊 Total accumulated: {len(all_jobs)} jobs")

    print("\n✅ Collection completed successfully!")


# ---------- ENTRY ----------
if __name__ == "__main__":
    asyncio.run(main())
