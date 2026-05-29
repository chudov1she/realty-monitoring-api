import pandas as pd
from pathlib import Path
import datetime
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, Alignment, PatternFill

# Путь для сохранения отчетов
REPORTS_DIR = Path(__file__).parent.parent / "reports"
_HEADER_FILL = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_ROW_FILL = PatternFill(start_color="DDEBF7", end_color="DDEBF7", fill_type="solid")
_LINK_FONT = Font(color="0563C1", underline="single")

def _clean_reports_directory():
    """
    Очищает папку reports, удаляя все файлы для экономии места на сервере.
    """
    if REPORTS_DIR.exists():
        try:
            # Удаляем все файлы в папке
            for file_path in REPORTS_DIR.iterdir():
                if file_path.is_file():
                    file_path.unlink()
                    print(f"Удален файл: {file_path.name}")
                elif file_path.is_dir():
                    import shutil
                    shutil.rmtree(file_path)
                    print(f"Удалена папка: {file_path.name}")
            print(f"Папка reports очищена успешно")
        except Exception as e:
            print(f"Ошибка при очистке папки reports: {e}")
    else:
        print("Папка reports не существует, создание не требуется")

def _is_valid_url(url):
    """Проверяет, является ли строка валидным URL."""
    try:
        from urllib.parse import urlparse
        result = urlparse(url)
        return all([result.scheme, result.netloc])
    except (ValueError, AttributeError):
        return False

def _format_price(price: float) -> str:
    """Форматирует цену в удобный для чтения формат (тыс. или млн. руб)."""
    if not isinstance(price, (int, float)) or price == 0:
        return "0 руб."
    
    price = float(price)
    
    if price >= 1_000_000:
        price_in_millions = round(price / 1_000_000)
        return f"{price_in_millions} млн. руб."
    elif price >= 1_000:
        price_in_thousands = round(price / 1_000)
        return f"{price_in_thousands} тыс. руб."
    else:
        return f"{int(price)} руб."

def create_excel_report(listings: list[dict], city: str = "") -> Path | None:
    """
    Создает Excel-отчет без изображений.
    city: название города (для имени файла)
    """
    if not listings:
        print("Нет данных для создания Excel-отчета.")
        return None

    REPORTS_DIR.mkdir(exist_ok=True)
    
    rows: list[dict] = []
    for item in listings:
        city_name = str(item.get("city") or "").strip()
        addr = str(item.get("address") or "").strip()
        full_address = f"{city_name}, {addr}" if city_name and addr else (addr or city_name)
        rows.append(
            {
                "Адрес": full_address,
                "Категория": item.get("category_name") or "",
                "Площадь, кв.м.": item.get("area") or "",
                "Цена за кв.м.": _format_price(item.get("price_per_sqm", 0)),
                "Итоговая цена": _format_price(item.get("price", 0)),
                "Описание": str(item.get("description") or "")[:500],
                "Ссылка на объявление": item.get("url") or "",
            }
        )

    report_df = pd.DataFrame(rows)
    
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    city_part = f"_{city.lower().replace(' ', '_')}" if city else ""
    file_path = REPORTS_DIR / f"realty_report{city_part}_{timestamp}.xlsx"
    
    # 1. Сохраняем текстовые данные
    report_df.to_excel(file_path, index=False, engine='openpyxl')

    # 2. Открываем файл с помощью openpyxl для настройки стилей
    wb = load_workbook(file_path)
    ws = wb.active

    header = [cell.value for cell in ws[1]]
    try:
        url_col_letter = get_column_letter(header.index('Ссылка на объявление') + 1)
    except ValueError:
        print("Критическая ошибка: не найдена колонка 'Ссылка на объявление'.")
        return file_path

    # Стиль заголовков и ширины колонок в стиле torgi XLS.
    col_widths = {
        "Адрес": 46,
        "Категория": 24,
        "Площадь, кв.м.": 14,
        "Цена за кв.м.": 22,
        "Итоговая цена": 20,
        "Описание": 55,
        "Ссылка на объявление": 20,
    }
    for i, col_name in enumerate(header):
        ws.column_dimensions[get_column_letter(i + 1)].width = col_widths.get(col_name, 18)
        cell = ws.cell(row=1, column=i + 1)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30

    # Итерация по строкам для настройки ссылок и окраски.
    for row_num in range(2, ws.max_row + 1):
        # Единая подсветка строк (как в новом torgi XLS).
        for col_idx in range(1, len(header) + 1):
            ws.cell(row=row_num, column=col_idx).fill = _ROW_FILL
            ws.cell(row=row_num, column=col_idx).alignment = Alignment(
                vertical="top", wrap_text=True
            )
        ws.row_dimensions[row_num].height = 38

        # --- Гиперссылка на объявление ---
        url_cell = ws[f'{url_col_letter}{row_num}']
        if url_cell.value and _is_valid_url(url_cell.value):
            url_cell.hyperlink = url_cell.value
            url_cell.value = "Перейти"
            url_cell.font = _LINK_FONT
    # 3. Сохраняем итоговый файл
    wb.save(file_path)

    print(f"Excel-отчет успешно создан: {file_path}")
    return file_path

if __name__ == '__main__':
    print("Создание тестового Excel-отчета...")
    
    # Создаем тестовые данные
    test_listings = []
    for i in range(1, 11):  # 10 записей для теста
        test_listings.append({
            'address': f'Тестовый проспект, {i}', 
            'area': 75.5 + i, 
            'price_per_sqm': 158940.4 + i * 1000, 
            'price': 12000000.0 + i * 100000, 
            'description': f'Отличное помещение в центре города #{i}.', 
            'url': f'https://example.com/{i}',
            'title': f'Помещение {75.5 + i}м', 
            'category_name': 'Коммерческая недвижимость', 
            'category_color': 'red'
        })
    
    report_path = create_excel_report(test_listings, city="Тестовый город")
    if report_path:
        print(f"Тестовый отчет создан: {report_path}")
    else:
        print("Ошибка при создании тестового отчета") 