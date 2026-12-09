"""Telegram messages from a bot (progress reports of a run). The bot token is a secret: it is kept in .env next
to config.toml (TELEGRAM_BOT_TOKEN), never in config.toml, and never shown in an error message."""
import re
from pathlib import Path

import requests

TOKEN_KEY = 'TELEGRAM_BOT_TOKEN'
TOKEN = re.compile(r'^\d{5,}:[A-Za-z0-9_-]{30,}$')
MAX_TEXT = 4000  # Telegram allows 4096 characters per message.


class TelegramError(Exception):
    pass


def env_path(config_path):
    return Path(config_path).resolve().with_name('.env')


def read_token(config_path):
    from dotenv import dotenv_values
    path = env_path(config_path)
    return (dotenv_values(path).get(TOKEN_KEY) or '').strip() if path.is_file() else ''


def save_token(config_path, token):
    """Write the token to .env (other lines are kept); '' removes it."""
    from dotenv import set_key, unset_key
    token = str(token or '').strip()
    if token and not TOKEN.match(token):
        raise TelegramError('A bot token looks like 123456789:ABC... (from @BotFather)')
    path = env_path(config_path)
    if token:
        path.touch(exist_ok=True)
        set_key(str(path), TOKEN_KEY, token, quote_mode='never')
    elif path.is_file() and read_token(config_path):
        unset_key(str(path), TOKEN_KEY)


def _call(token, method, proxy='', timeout=20, **data):
    from app.parallel import requests_proxies, shown_proxy
    if not token:
        raise TelegramError('No bot token saved')
    try:
        response = requests.post(f'https://api.telegram.org/bot{token}/{method}', data=data,
                                 proxies=requests_proxies(proxy), timeout=timeout)
        answer = response.json()
    except (requests.RequestException, ValueError) as exc:
        # requests puts the address, and so the token, in its messages.
        raise TelegramError(f'Telegram could not be reached: {type(exc).__name__}'
                            + (' (through ' + shown_proxy(proxy) + ')' if proxy else '')) from None  # No password.
    if not answer.get('ok'):
        raise TelegramError(f"Telegram: {answer.get('description') or 'HTTP ' + str(response.status_code)}")
    return answer.get('result')


def send(token, chat_id, text, proxy='', html=False):
    """html: text uses Telegram's HTML (<b>, <code>, <pre>); it must then be short enough to send whole."""
    if not str(chat_id or '').strip():
        raise TelegramError('No group ID saved')
    if html and len(text) > MAX_TEXT:
        raise TelegramError(f'Message too long ({len(text)} characters)')
    text = text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 1] + '…'
    extra = {'parse_mode': 'HTML'} if html else {}
    _call(token, 'sendMessage', proxy, chat_id=str(chat_id).strip(), text=text, disable_web_page_preview='true', **extra)


def find_chats(token, proxy=''):
    """The groups and chats the bot has heard from lately (add it to the group and send a message there first):
    [{'id', 'title', 'type'}], newest first."""
    chats = {}
    for update in reversed(_call(token, 'getUpdates', proxy) or []):
        for key in ('message', 'channel_post', 'my_chat_member', 'edited_message'):
            chat = (update.get(key) or {}).get('chat')
            if chat and chat.get('id') not in chats:
                title = chat.get('title') or ' '.join(filter(None, (chat.get('first_name'), chat.get('last_name'))))
                chats[chat['id']] = {'id': str(chat['id']), 'title': title or str(chat['id']), 'type': chat.get('type', '')}
    return list(chats.values())
