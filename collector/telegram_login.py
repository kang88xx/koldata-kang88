#!/usr/bin/env python3
"""텔레그램 계정에 한 번 로그인해 '로그인 상태'(세션 파일)를 PC에 저장한다. 그룹방 수집용.

실행 (별도 터미널 창에서 직접):
    ~/.kol-telegram/venv/bin/python collector/telegram_login.py

하는 일은 로그인뿐이다. 메시지를 보내거나 방에 들어가거나 설정을 바꾸지 않는다.
api_id, api_hash 와 세션 파일은 비밀번호와 같으므로 프로젝트 폴더가 아닌
~/.kol-telegram/ 에만 저장하고, 본인만 읽을 수 있게 해 둔다.
"""
import getpass
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home() / '.kol-telegram'
CONFIG = HOME / 'config.json'
SESSION = HOME / 'kol'  # 실제 파일 이름은 kol.session


def ask(prompt, pattern, hint, hidden=False):
    """형식이 맞을 때까지 다시 묻는다."""
    while True:
        value = (getpass.getpass(prompt) if hidden else input(prompt)).strip()
        if re.fullmatch(pattern, value):
            return value
        print(f'  형식이 맞지 않습니다. {hint}')


def load_config():
    if CONFIG.exists():
        try:
            saved = json.loads(CONFIG.read_text(encoding='utf-8'))
            if saved.get('api_id') and saved.get('api_hash'):
                answer = input('전에 저장한 api_id 와 api_hash 가 있습니다. 그대로 쓸까요? (Y/n): ')
                if answer.strip().lower() not in ('n', 'no', 'ㅜ'):
                    return saved
        except (ValueError, OSError):
            pass
    print('my.telegram.org 의 "App configuration" 에 있는 값을 넣어 주세요.')
    api_id = ask('App api_id (숫자): ', r'\d{4,12}', '숫자만 넣어 주세요.')
    api_hash = ask('App api_hash (입력해도 화면에 보이지 않습니다): ', r'[0-9a-fA-F]{32}',
                   '영문과 숫자 32자입니다. 복사한 값을 그대로 붙여 넣어 주세요.', hidden=True)
    config = {'api_id': int(api_id), 'api_hash': api_hash.lower()}
    CONFIG.write_text(json.dumps(config), encoding='utf-8')
    os.chmod(CONFIG, 0o600)
    return config


def main():
    os.umask(0o077)  # 여기서 만드는 파일은 본인만 읽고 쓸 수 있게
    HOME.mkdir(mode=0o700, exist_ok=True)
    try:
        from telethon.sync import TelegramClient
    except ImportError:
        sys.exit('Telethon 이 설치돼 있지 않습니다. 이 명령으로 실행해 주세요:\n'
                 '  ~/.kol-telegram/venv/bin/python collector/telegram_login.py')

    config = load_config()
    client = TelegramClient(str(SESSION), config['api_id'], config['api_hash'])
    client.start(
        phone=lambda: ask('전화번호 (예: +821012345678): ', r'\+\d{8,15}',
                          '+82 로 시작하고 맨 앞의 0은 뺍니다.'),
        code_callback=lambda: input('텔레그램 앱으로 온 인증 코드: ').strip(),
        password=lambda: getpass.getpass('2단계 인증 비밀번호 (화면에 보이지 않습니다): '),
    )
    me = client.get_me()
    name = ' '.join(part for part in (me.first_name, me.last_name) if part)
    client.disconnect()
    os.chmod(f'{SESSION}.session', 0o600)
    print(f'\n로그인 완료: {name}')
    print(f'세션 파일: {SESSION}.session (이 파일은 다른 사람에게 주거나 공유 폴더에 두지 마세요)')
    print('텔레그램 앱의 설정 > 기기 에서 이 접속을 확인하거나 끊을 수 있습니다.')


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit('\n중단했습니다.')
