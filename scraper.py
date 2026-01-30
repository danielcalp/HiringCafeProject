import json
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from collections import defaultdict
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import pycountry
import re
import asyncio
from dateparser.search import search_dates
import geonamescache
from unidecode import unidecode


class JobScraper:
    JOB_SELECTORS = {
        "article_result": 'div.section__content article[class*="article--result"]',
        "list_result": 'div.section__content ul[class*="list--jobs"] li[class*="list__item"]'
    }

    FALLBACK_SELECTORS = {'article_result': 'div.section__content [class*="article--result"]',
                          'article_result': 'div.section__content article[class*="article--card"]'}

    def __init__(self):
        self.gc = geonamescache.GeonamesCache()
        self.page_semaphore = asyncio.Semaphore(7)
        self.pause_event = asyncio.Event()
        self.pause_event.set()  # começa liberado
        self._rate_limiter_task = None

    # ======================
    # HTTP / Selenium
    # ======================
    def get_request(self, url):
        headers = {
            'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'accept-language': 'pt-BR,pt;q=0.8',
            'cache-control': 'max-age=0',
            'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        }
        response = requests.get(url, headers=headers)
        return response.text

    async def start_rate_limiter(self):
        if self._rate_limiter_task:
            return  # já iniciado

        async def limiter():
            try:
                while True:
                    await asyncio.sleep(180)  # 3 min desde o START
                    print("⏸️ [GLOBAL] 5-minute break")
                    self.pause_event.clear()

                    await asyncio.sleep(300)  # 5 min pausa
                    print("▶️ [GLOBAL] Resuming")
                    self.pause_event.set()
            except asyncio.CancelledError:
                self.pause_event.set()

        self._rate_limiter_task = asyncio.create_task(limiter())

    async def _enrich_job(self, job):
        html = await asyncio.to_thread(self.get_html, job["url"])
        soup = BeautifulSoup(html, "html.parser")

        sections = soup.find_all("div", class_="section__content")
        description = sections[0].parent if len(sections) > 1 else sections[0]

        job["description"] = str(description)

        if not job.get("date"):
            date = search_dates(
                description.get_text("\n", strip=True),
                settings={"DATE_ORDER": "DMY"}
            )
            if date:
                job["date"] = str(date[0][1]).split(" ")[0]

        return job

    def get_selenium(self, url):
        chrome_options = Options()
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )

        driver = webdriver.Chrome(options=chrome_options)
        driver.get(url)

        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div.section__content"))
        )

        html = driver.page_source
        driver.quit()
        return html

    def get_html(self, url):
        # print(url)
        html = self.get_request(url)
        soup = BeautifulSoup(html, "html.parser")
        if len(soup.find_all("div", class_="section__content")) < 0:
            return False
        if "JavaScript is disabled" in html:
            return False
            print("JavaScript is necessary")
            html = self.get_selenium(url)

        return html

    # ======================
    # Parsing helpers
    # ======================
    def normalize(self, s):
        return unidecode(s.lower())

    def extract_location(self, texto):
        texto_norm = self.normalize(texto)

        paises = [
            c for c in pycountry.countries
            if self.normalize(c.name) in texto_norm
        ]

        if not paises:
            return None

        countries_gc = self.gc.get_countries()

        country = max(
            paises,
            key=lambda c: (
                countries_gc.get(c.alpha_2, {}).get("population", 0),
                texto_norm.rfind(self.normalize(c.name))
            )
        )

        country_name = country.name
        country_code = country.alpha_2

        estado = None
        admin1_code = None

        if country_code == "US":
            for st in self.gc.get_us_states().values():
                if self.normalize(st["name"]) in texto_norm:
                    estado = st["name"]
                    admin1_code = st.get("iso2")
                    break

        cidade = None
        for city in self.gc.get_cities().values():
            if city["countrycode"] != country_code or city["name"] == "York":
                continue
            if admin1_code and city.get("admin1code") != admin1_code:
                continue

            nome = self.normalize(city["name"])
            if re.search(rf"\b{re.escape(nome)}\b", texto_norm):
                cidade = city["name"]
                break

        return {
            "country": country_name,
            "state": estado,
            "city": cidade
        }

    def parse_location_and_date(self, text):
        # print(text)
        location = {"country": "", "state": "", "city": "", "date": ""}

        date = search_dates(text, settings={"DATE_ORDER": "DMY"})
        localization = self.extract_location(text)

        if date:
            location["date"] = str(date[0][1]).split(" ")[0]

        if localization:
            location.update({k: v or "" for k, v in localization.items()})

        return location

    def extract_location_and_date(self, subtitle_tag):

        if not subtitle_tag:
            return None
        # print(subtitle_tag)
        texts = [
            t.get_text(strip=True)
            for t in subtitle_tag.find_all(recursive=True)
            if t.get_text(strip=True)
        ]
        if not texts:
            return None
        # print(subtitle_tag)
        return self.parse_location_and_date(" ".join(texts))

    # ======================
    # Scraping principal
    # ======================
    def get_seletor(self, soup):
        results = {
            name: soup.select(selector)
            for name, selector in self.JOB_SELECTORS.items()
        }

        # select the selector with the most results.
        best_name, best_nodes = max(
            results.items(),
            key=lambda item: len(item[1])
        )

        # ✅ found something → continue as normal
        if best_nodes:
            return best_nodes, best_name
        # trying fallback selectors
        results = {
            name: soup.select(selector)
            for name, selector in self.FALLBACK_SELECTORS.items()
        }

        # select the selector with the most results.
        best_name, best_nodes = max(
            results.items(),
            key=lambda item: len(item[1])
        )
        if best_nodes:
            return best_nodes, best_name
        # ❌ nothing found
        return [], None

    async def get_html_async(self, url):
        return await asyncio.to_thread(self.get_html, url)

    async def get_jobs_page(self, url):
        print(url)
        html = await self.get_html_async(url)
        soup = BeautifulSoup(html, "html.parser")

        job_nodes, selector = self.get_seletor(soup)
        jobs = []

        for node in job_nodes:
            job = {}

            if "list_result" in selector:
                text_block = node.find("div", class_="list__item__text")
                subtitle_cls = "list__item__text__subtitle"
                title_tag = text_block.find("a") if text_block else None
            else:
                text_block = node.find("div", class_="article__header")
                subtitle_cls = "article__header__text__subtitle"
                title_tag = text_block.find("h3") if text_block else None

            if not text_block or not title_tag:
                continue
            try:
                job["title"] = title_tag.get_text(strip=True)
                job["url"] = (
                    title_tag.find("a")["href"]
                    if title_tag.find("a")
                    else title_tag["href"]
                )
            except Exception:
                return []

            subtitle_div = text_block.find(
                True,
                class_=re.compile(subtitle_cls)
            )

            parsed = self.extract_location_and_date(subtitle_div)
            if parsed:
                job.update(parsed)

            jobs.append(job)
        # print(len(jobs))
        # 🚀 Here it becomes asynchronous (each job in parallel)
        tasks = [self._enrich_job(job) for job in jobs]
        jobs = await asyncio.gather(*tasks)
        # print(f"Ended: {url}")
        return jobs

    async def get_pages_url(self, url):
        html = await self.get_html_async(url)
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")

        links = soup.select('div[class*="pagination"] a')

        numeric_links = []
        for a in links:
            text = a.get_text(strip=True)
            href = a.get("href")

            if text.isdigit() and href and href not in numeric_links:
                numeric_links.append(href)

        if not numeric_links:
            return []

        valores = defaultdict(list)

        for url in numeric_links:
            query = parse_qs(urlparse(url).query)
            for k, v in query.items():
                if v and v[0].isdigit():
                    valores[k].append(int(v[0]))

        # parameter that actually varies
        param_variavel = next(
            k for k, v in valores.items() if len(set(v)) > 1
        )

        # print(param_variavel, valores[param_variavel])
        nums = sorted(valores[param_variavel])
        step = nums[1] - nums[0]

        # print("step:", step)
        inicio = 0
        quantidade = 3000

        offsets = [inicio + i * step for i in range(quantidade // step)]

        base = numeric_links[0]
        parsed = urlparse(base)
        query_base = parse_qs(parsed.query)

        novas_urls = []

        for offset in offsets:
            query = query_base.copy()
            query[param_variavel] = [str(offset)]
            novas_urls.append(
                urlunparse(parsed._replace(query=urlencode(query, doseq=True)))
            )

        return novas_urls

    async def _run_page(self, url):
        async with self.page_semaphore:
            await self.pause_event.wait()  # ⏸️ it freezes here if paused.
            return await self.get_jobs_page(url)

    async def run(self, url_principal):
        # 🔹 ensures that the global rate limiter is active.
        await self.start_rate_limiter()

        page_urls = await self.get_pages_url(url_principal)

        if not page_urls:
            page_urls = [url_principal]

        queue = asyncio.Queue()
        stop_event = asyncio.Event()
        jobs = []

        for url in page_urls:
            await queue.put(url)

        async def worker():
            while True:
                if stop_event.is_set():
                    break

                try:
                    url = await queue.get()
                except asyncio.CancelledError:
                    break

                try:
                    # ⏸️ respects global pause
                    await self.pause_event.wait()

                    page_jobs = await self._run_page(url)

                    # ⛔ Empty page → ends collection of this URL
                    if not page_jobs:
                        stop_event.set()

                        # empty the queue to free up queue.join()
                        while not queue.empty():
                            queue.get_nowait()
                            queue.task_done()
                        return

                    jobs.extend(page_jobs)

                except Exception as e:
                    print(f"❌ Error in {url}: {e}")

                finally:
                    queue.task_done()

        # 🚦 parallel workers (pages)
        workers = [
            asyncio.create_task(worker())
            for _ in range(3)
        ]

        await queue.join()

        for w in workers:
            w.cancel()

        return jobs
