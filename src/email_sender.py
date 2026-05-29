import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from pathlib import Path


from settings import get_settings


settings = get_settings()


def send_email_with_reports(
    subject,
    recipient_email,
    excel_path,
    map_path,
    city=None,
    ai_summary: str | None = None,
    ai_report_path: str | None = None,
    extra_html_blocks: list[str] | None = None,
    extra_attachment_paths: list[str] | None = None,
):
    """
    Отправляет email с отчетами (Excel и карта) в виде вложений.
    
    Args:
        subject: тема письма
        recipient_email: email получателя
        excel_path: путь к Excel-файлу
        map_path: путь к HTML-карте
        city: название города (для текста письма)
    """
    # --- Создание сообщения ---
    msg = MIMEMultipart()
    msg['From'] = settings.email_sender
    msg['To'] = recipient_email
    msg['Subject'] = subject

    city_text = f"<b>{city}</b>" if city else "вашем городе"
    
    # Формируем текст письма
    ai_block = ""
    if ai_summary:
        ai_block = f"""
            <div style="border:1px solid #dbeafe;background:#f8fbff;border-radius:10px;padding:12px 14px;margin:10px 0;">
                <div style="font-size:14px;font-weight:700;color:#1e3a8a;margin-bottom:6px;">
                    AI-анализ по объявлениям (ads-api)
                </div>
                <div style="font-size:13px;line-height:1.55;color:#1f2937;">
                    {ai_summary}
                </div>
            </div>
        """

    extras_html = "\n".join(extra_html_blocks or [])
    html_body = f"""
    <html>
        <body>
            <p>Новые объявления о продаже коммерческой недвижимости в {city_text}.</p>
            <p>Во вложениях: <b>XLS с исходными данными</b> и <b>HTML-карта</b>. AI-аналитика приведена ниже в тексте письма.</p>
            {ai_block}
            {extras_html}
            <p>Для просмотра карты, пожалуйста, скачайте приложенный файл <b>{Path(map_path).name if map_path else "карта"}</b> и откройте его в вашем веб-браузере.</p>
            <br>
            <p>С уважением,<br>Ваш скрипт-помощник</p>
        </body>
    </html>
    """
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))

    # --- Прикрепление Excel файла ---
    if excel_path:
        with open(excel_path, 'rb') as f:
            part = MIMEApplication(f.read(), Name=Path(excel_path).name)
        part['Content-Disposition'] = f'attachment; filename="{Path(excel_path).name}"'
        msg.attach(part)

    # --- Прикрепление HTML карты ---
    if map_path:
        with open(map_path, 'rb') as f:
            part = MIMEApplication(f.read(), Name=Path(map_path).name)
        part['Content-Disposition'] = f'attachment; filename="{Path(map_path).name}"'
        msg.attach(part)

    # --- Прикрепление AI HTML отчета ---
    if ai_report_path:
        with open(ai_report_path, 'rb') as f:
            part = MIMEApplication(f.read(), Name=Path(ai_report_path).name)
        part['Content-Disposition'] = f'attachment; filename="{Path(ai_report_path).name}"'
        msg.attach(part)

    # --- Дополнительные вложения (например, отчеты torgi) ---
    for path in (extra_attachment_paths or []):
        if not path:
            continue
        fp = Path(path)
        if not fp.exists():
            continue
        with open(fp, 'rb') as f:
            part = MIMEApplication(f.read(), Name=fp.name)
        part['Content-Disposition'] = f'attachment; filename="{fp.name}"'
        msg.attach(part)

    # --- Отправка письма ---
    server = None
    try:
        print(f"Подключение к SMTP-серверу {settings.smtp_server}:{settings.smtp_port}...")
        server = smtplib.SMTP(settings.smtp_server, settings.smtp_port)
        server.starttls()
        print("Вход в аккаунт...")
        server.login(settings.email_sender, settings.email_password)
        print("Отправка письма...")
        server.send_message(msg)
        print(f"Письмо с отчетами успешно отправлено на {recipient_email}")
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"Ошибка аутентификации: {e}. Проверьте логин и пароль, а также убедитесь, что для почты разрешен доступ для 'менее безопасных приложений' или создан пароль приложения.")
        return False
    except Exception as e:
        print(f"Ошибка при отправке письма: {e}")
        return False
    finally:
        if server:
            print("Закрытие соединения с сервером...")
            server.quit()

def send_no_new_listings_email(subject, recipient_email):
    """
    Отправляет email-уведомление об отсутствии новых объявлений.
    """
    # Создаем сообщение
    msg = MIMEMultipart()
    msg['From'] = settings.email_sender
    msg['To'] = recipient_email
    msg['Subject'] = subject

    # Текст письма
    body = "На данный момент нет новых объявлений, соответствующих вашим критериям."
    msg.attach(MIMEText(body, 'plain'))

    # Отправка письма
    server = None
    try:
        # Для Mail.ru рекомендуется использовать порт 587 с STARTTLS
        print(f"Подключение к SMTP-серверу {settings.smtp_server}:{settings.smtp_port}...")
        server = smtplib.SMTP(settings.smtp_server, settings.smtp_port)
        server.starttls()
        print("Вход в аккаунт...")
        server.login(settings.email_sender, settings.email_password)
        print("Отправка письма...")
        server.send_message(msg)
        print(f"Письмо с уведомлением успешно отправлено на {recipient_email}")
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"Ошибка аутентификации: {e}. Проверьте логин и пароль, а также убедитесь, что для почты разрешен доступ для 'менее безопасных приложений' или создан пароль приложения.")
        return False
    except Exception as e:
        print(f"Ошибка при отправке письма с уведомлением: {e}")
        return False
    finally:
        if server:
            print("Закрытие соединения с сервером...")
            server.quit()

# Для тестирования модуля
if __name__ == '__main__':
    # Этот блок остается пустым или содержит только безопасные примеры,
    # которые не будут исполняться при импорте.
    pass 