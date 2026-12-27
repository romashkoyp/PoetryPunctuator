'''Fetch modern-orthography Yesenin 1910-1915 poems from Russian Wikisource.'''

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import time
import urllib.parse
import urllib.request

from bs4 import BeautifulSoup

API_URL = 'https://ru.wikisource.org/w/api.php'
INDEX_PAGE = 'Автор:Сергей Александрович Есенин/Стихотворения 1910—1915'
USER_AGENT = 'PoetryPunctBench/0.1 (local research; python urllib)'
PRE_1918_CHARS = set('ѣіѳѵѢІѲѴ')
EXCLUDED_TITLE_SUBSTRS = (
    '/ДО',
    '/ранняя редакция',
    '/другая редакция',
    '/вариант',
    '/первая редакция',
    '/вторая редакция',
)
DEFAULT_OUTPUT = Path(__file__).resolve().parent / 'data' / 'yesenin_1910_1915.json'


def _api_get(params: dict[str, str | int]) -> dict:
    url = API_URL + '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode('utf-8'))


def _fetch_poem_links() -> list[str]:
    data = _api_get({
        'action': 'parse',
        'page': INDEX_PAGE,
        'prop': 'links',
        'format': 'json',
    })
    raw_links = data.get('parse', {}).get('links', [])
    titles: list[str] = []
    seen: set[str] = set()
    for link in raw_links:
        if link.get('ns') != 0 or 'exists' not in link:
            continue
        title = link.get('*', '')
        if not title or title in seen:
            continue
        if '(Есенин)' not in title:
            continue
        if any(bad in title for bad in EXCLUDED_TITLE_SUBSTRS):
            continue
        seen.add(title)
        titles.append(title)
    return titles


def _extract_poem_text(html: str) -> str | None:
    soup = BeautifulSoup(html, 'html.parser')
    poem_divs = soup.find_all('div', class_='poem')
    if not poem_divs:
        return None

    # Use the largest poem block if multiple exist (avoids epigraphs)
    main_div = max(poem_divs, key=lambda d: len(d.get_text()))

    for sup in main_div.find_all('sup'):
        sup.decompose()
    for tag in main_div.find_all(['style', 'script']):
        tag.decompose()

    # Convert <br> tags to explicit newlines WITHOUT doubling HTML source newlines
    for br in main_div.find_all('br'):
        br.replace_with('\n')

    # Strip literal HTML formatting newlines adjacent to replaced <br> tokens carefully:
    # In MediaWiki poem extension, each line ends with `<br />\n`, so joining strips single
    # source newlines while keeping double `<br />` stanza breaks as `\n\n`.
    from bs4 import NavigableString

    for node in list(main_div.descendants):
        if isinstance(node, NavigableString):
            txt = str(node)
            if '\n' in txt and txt != '\n':
                # Only remove HTML source newline right after <br> (where node starts with \n)
                cleaned = re.sub(r'^\r?\n', '', txt)
                cleaned = re.sub(r'\r?\n$', '', cleaned)
                if cleaned != txt:
                    node.replace_with(cleaned)

    paragraphs: list[str] = []
    p_tags = main_div.find_all('p')
    if p_tags:
        for p in p_tags:
            paragraphs.append(p.get_text())
        raw_text = '\n\n'.join(paragraphs)
    else:
        raw_text = main_div.get_text()

    raw_text = raw_text.replace('\xa0', ' ').replace('\r\n', '\n').replace('\r', '\n')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in raw_text.split('\n')]

    # Collapse runs of blank lines to single blank line and strip edges
    cleaned_lines: list[str] = []
    prev_blank = True
    for line in lines:
        if not line:
            if not prev_blank:
                cleaned_lines.append('')
                prev_blank = True
        else:
            cleaned_lines.append(line)
            prev_blank = False

    while cleaned_lines and not cleaned_lines[-1]:
        cleaned_lines.pop()

    text = '\n'.join(cleaned_lines)
    # Remove stray footnote brackets like [1]
    text = re.sub(r'\[\d+\]', '', text)
    return text.strip() or None


def _count_punct(text: str) -> dict[str, int]:
    counts: Counter[str] = Counter()
    normalized = text.replace('…', '...').replace('–', '—')
    # Count ellipsis first then remove them
    ellipsis_count = normalized.count('...')
    if ellipsis_count:
        counts['...'] = ellipsis_count
        normalized = normalized.replace('...', ' ')
    qv_count = len(re.findall(r'\?!|!\?', normalized))
    if qv_count:
        counts['?!'] = qv_count
        normalized = re.sub(r'\?!|!\?', ' ', normalized)
    for ch in normalized:
        if ch in '.,!?:;—':
            counts[ch] += 1
    return dict(counts)


def _extract_from_wikitext(wt: str) -> str | None:
    m = re.search(r'<poem[^>]*>(.*?)</poem>', wt, re.S | re.I)
    if not m:
        return None
    text = m.group(1)
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.S | re.I)
    text = re.sub(r'<ref[^/>]*/>', '', text, flags=re.I)
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'<[^>]+>', '', text)
    # Remove simple template wrappers like {{razr|...}} or {{...}}
    text = re.sub(r'\{\{[^{}|]+\|([^{}|]+)\}\}', r'\1', text)
    text = re.sub(r'\{\{[^}]+\}\}', '', text)
    # Replace wikilinks [[target|label]] -> label, [[target]] -> target
    text = re.sub(r'\[\[[^\]|]+\|([^\]]+)\]\]', r'\1', text)
    text = re.sub(r'\[\[([^\]]+)\]\]', r'\1', text)
    # Remove wikitext bold/italic markers
    text = re.sub(r"'{2,}", '', text)
    text = text.replace('&nbsp;', ' ').replace('\xa0', ' ').replace('&mdash;', '—').replace('&ndash;', '–')
    text = text.replace('\r\n', '\n').replace('\r', '\n')

    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.split('\n')]
    cleaned_lines: list[str] = []
    prev_blank = True
    for line in lines:
        if not line:
            if not prev_blank:
                cleaned_lines.append('')
                prev_blank = True
        else:
            cleaned_lines.append(line)
            prev_blank = False
    while cleaned_lines and not cleaned_lines[-1]:
        cleaned_lines.pop()

    out = '\n'.join(cleaned_lines)
    out = re.sub(r'\[\d+\]', '', out).strip()
    return out or None


def fetch_yesenin(limit: int = 50, force: bool = False, delay: float = 0.5, output: Path = DEFAULT_OUTPUT) -> list[dict]:
    if output.exists() and not force:
        data = json.loads(output.read_text(encoding='utf-8'))
        print(f'Using cached dataset: {output} ({len(data)} poems)')
        return data

    print(f'Fetching index page: {INDEX_PAGE}')
    titles = _fetch_poem_links()
    print(f'Found {len(titles)} candidate modern-orthography links.')

    poems: list[dict] = []
    # Batch 40 titles per request to avoid HTTP 429 rate limits
    batch_size = 40
    for start in range(0, len(titles), batch_size):
        if len(poems) >= limit:
            break
        batch = titles[start : start + batch_size]
        data = _api_get({
            'action': 'query',
            'titles': '|'.join(batch),
            'prop': 'revisions',
            'rvprop': 'content',
            'rvslots': 'main',
            'format': 'json',
        })
        pages_map: dict[str, str] = {}
        for page in data.get('query', {}).get('pages', {}).values():
            revs = page.get('revisions')
            if revs:
                slot = revs[0].get('slots', {}).get('main', {})
                pages_map[page.get('title', '')] = slot.get('*') or revs[0].get('*') or ''

        for title in batch:
            if len(poems) >= limit:
                break
            wt = pages_map.get(title, '')
            if not wt:
                continue
            text = _extract_from_wikitext(wt)
            if not text:
                print(f'  [SKIP] {title}: no <poem> block')
                continue
            if any(ch in PRE_1918_CHARS for ch in text):
                print(f'  [SKIP] {title}: pre-1918 orthography detected')
                continue
            if any(bad in text for bad in ('[[', ']]', '{{', '}}')):
                print(f'  [SKIP] {title}: unresolved wiki markup')
                continue

            non_empty_lines = [line for line in text.split('\n') if line.strip()]
            if len(non_empty_lines) < 8 or len(non_empty_lines) > 120:
                print(f'  [SKIP] {title}: {len(non_empty_lines)} lines (outside 8..120)')
                continue

            punct_counts = _count_punct(text)
            if sum(punct_counts.values()) < 4:
                print(f'  [SKIP] {title}: too few punctuation marks')
                continue

            stanza_count = len([s for s in text.split('\n\n') if s.strip()])
            word_count = len(re.findall(r"[^\W_]+(?:[-'’][^\W_]+)*", text, re.UNICODE))
            poems.append({
                'id': f'yesenin_{len(poems) + 1:03d}',
                'title': title,
                'line_count': len(non_empty_lines),
                'stanza_count': stanza_count,
                'word_count': word_count,
                'punct_counts': punct_counts,
                'text': text,
            })
            print(f'  [{len(poems)}/{limit}] {title} ({len(non_empty_lines)} lines, {stanza_count} stanzas, {word_count} words)')
        time.sleep(delay)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(poems, ensure_ascii=False, indent=2), encoding='utf-8')

    total_lines = sum(p['line_count'] for p in poems)
    total_words = sum(p['word_count'] for p in poems)
    agg_punct: Counter[str] = Counter()
    for p in poems:
        agg_punct.update(p['punct_counts'])

    print(f'\nSaved {len(poems)} poems to {output}')
    print(f'Total lines: {total_lines}, total words: {total_words}')
    print(f'Punctuation distribution: {dict(agg_punct.most_common())}')
    return poems


def main() -> None:
    parser = argparse.ArgumentParser(description='Fetch Yesenin 1910-1915 poems from Russian Wikisource.')
    parser.add_argument('--limit', type=int, default=50, help='Maximum number of poems to fetch')
    parser.add_argument('--force', action='store_true', help='Re-fetch even if cache exists')
    parser.add_argument('--delay', type=float, default=0.5, help='Polite delay between requests (seconds)')
    args = parser.parse_args()
    fetch_yesenin(limit=args.limit, force=args.force, delay=args.delay)


if __name__ == '__main__':
    main()
