import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from torgi_scraper import _parse_lot  # noqa: E402


def main() -> None:
    base = "https://torgi.gov.ru/new/api/public/lotcards/search"
    params = {
        # exact filters captured from browser network
        "dynSubjRF": "79",
        "lotStatus": "PUBLISHED,APPLICATIONS_SUBMISSION",
        "catCode": "7",
        "matchPhrase": "false",
        "byFirstVersion": "true",
        "withFacets": "true",
        "size": 30,
        "sort": "firstVersionPublicationDate,desc",
        "page": 0,
    }

    raw_items = []
    with httpx.Client(verify=False, timeout=40) as client:
        for page in range(0, 5):
            params["page"] = page
            resp = client.get(base, params=params, headers={"Accept": "application/json"})
            resp.raise_for_status()
            payload = resp.json()
            content = payload.get("content") or []
            print(f"PAGE {page}: {len(content)}")
            if not content:
                break
            raw_items.extend(content)

    parsed = []
    for raw in raw_items:
        item = _parse_lot(raw)
        if item:
            parsed.append(item)

    print(f"RAW_TOTAL={len(raw_items)}")
    print(f"PARSED_NON_RESIDENTIAL={len(parsed)}")
    print("SAMPLES:")
    for idx, item in enumerate(parsed[:15], 1):
        addr = (item.get("address") or "-")[:80]
        print(
            f"{idx}. type={item.get('transaction_type')} "
            f"price={item.get('start_price')} area={item.get('area')} "
            f"addr={addr} url={item.get('url')}"
        )


if __name__ == "__main__":
    main()
