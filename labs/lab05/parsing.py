"""Виділення первинних записів без перетворення чисел і дат."""

from bs4 import BeautifulSoup, Tag


def field_text(card: Tag, selector: str) -> str:
    field = card.select_one(selector)
    return field.get_text(" ", strip=True) if field is not None else ""


def parse_page(html: str, source_file: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one("main#measurements")
    if container is None:
        raise ValueError(f"{source_file}: відсутній контейнер main#measurements")
    cards = container.select("article.measurement")
    if not cards:
        raise ValueError(
            f"{source_file}: у контейнері немає карток article.measurement"
        )

    records = []
    for index, card in enumerate(cards, start=1):
        time = card.select_one("time")
        records.append(
            {
                "source_file": source_file,
                "card_index": index,
                "record_id": card.get("data-id", ""),
                "observed_at": time.get("datetime", "") if time is not None else "",
                "group": field_text(card, ".group"),
                "x": field_text(card, ".x"),
                "y": field_text(card, ".y"),
            }
        )
    return records
