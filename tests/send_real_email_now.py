import sys
from pathlib import Path
sys.path.insert(0, 'src')

from settings import get_settings
from excel_generator import create_excel_report
from map_generator import create_map_report
from ai_analyzer import analyze_listings_with_ai
from email_sender import send_email_with_reports

s = get_settings()

listings = [
    {
        'address': 'Санкт-Петербург, Невский проспект, 28',
        'area': 150.0,
        'price_per_sqm': 200000.0,
        'price': 30000000.0,
        'url': 'https://example.com/spb-nevsky-28',
        'description': 'Первый этаж, отдельный вход, витрина, высокий пешеходный трафик.',
        'title': 'Стрит-ретейл 150 м²',
        'image_url': '',
        'city': 'Санкт-Петербург',
        'category_id': 7,
        'category_name': 'Коммерческая недвижимость',
        'category_color': 'red',
    },
    {
        'address': 'Москва, ул. Арбат, 10',
        'area': 85.0,
        'price_per_sqm': 500000.0,
        'price': 42500000.0,
        'url': 'https://example.com/msk-arbat-10',
        'description': 'Стрит-ретейл, отдельный вход, центр, рядом метро.',
        'title': 'Торговое помещение 85 м²',
        'image_url': '',
        'city': 'Москва',
        'category_id': 7,
        'category_name': 'Коммерческая недвижимость',
        'category_color': 'red',
    },
]

all_ads_data = [
    {'url': 'https://example.com/spb-nevsky-28', 'coords': {'lat': '59.9355', 'lng': '30.3200'}, 'image_url': ''},
    {'url': 'https://example.com/msk-arbat-10', 'coords': {'lat': '55.7512', 'lng': '37.5802'}, 'image_url': ''},
]

excel_path = create_excel_report(listings, city='Москва и Санкт-Петербург')

# AI запускается ДО карты — передаём оценки в попапы
ai_result = analyze_listings_with_ai('Москва и Санкт-Петербург', listings)
ai_raw = ai_result.raw_response or {}
ai_top_picks = ai_raw.get('top_picks') or []
ai_rejected  = ai_raw.get('rejected')  or []

map_path = create_map_report(
    listings, all_ads_data, city='Санкт-Петербург',
    ai_top_picks=ai_top_picks,
    ai_rejected=ai_rejected,
)

subject = 'ТЕСТ ТЗ: недвижимость + AI + карта + Excel'
recipient = s.recipient_email

sent = send_email_with_reports(
    subject=subject,
    recipient_email=recipient,
    excel_path=excel_path,
    map_path=map_path,
    city='Москва и Санкт-Петербург',
    ai_summary=ai_result.summary,
    ai_report_path=None,
)

print('RECIPIENT=', recipient)
print('EXCEL=', excel_path)
print('MAP=', map_path)
print('AI_REPORT=', ai_result.report_path)
print('AI_ERROR=', ai_result.error)
print('SENT=', sent)
