from __future__ import annotations

from pathlib import Path

from .protocol import MAX_PACKAGE_CHARS, MAX_PATCH_CHARS, PatchError

EXCHANGE_SUFFIXES = ('.json', '.txt')


def _suffix(path: Path):
    if path.suffix.lower() not in EXCHANGE_SUFFIXES:
        raise PatchError('BAD_FILE', '請選擇 .json 或 .txt 檔案')


def write_exchange_file(target, text):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PACKAGE_CHARS * 2:
        raise PatchError('BAD_FILE', '沒有可儲存的內容，或內容過大')
    path = Path(target)
    _suffix(path)
    if path.exists():
        raise PatchError('BAD_FILE', '檔案已存在，請另選新檔名；不覆寫既有檔案')
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(text)
    return {'path': str(path), 'characters': len(text), 'cancelled': False}


def read_exchange_file(source):
    path = Path(source)
    _suffix(path)
    if not path.is_file():
        raise PatchError('BAD_FILE', '找不到檔案')
    size = path.stat().st_size
    if size > MAX_PATCH_CHARS * 4:
        raise PatchError('TOO_LARGE', '檔案過大，不是有效的 patch')
    try:
        text = path.read_bytes().decode('utf-8-sig')
    except UnicodeDecodeError:
        raise PatchError('BAD_FILE', '檔案不是 UTF-8 文字') from None
    if len(text) > MAX_PATCH_CHARS:
        raise PatchError('TOO_LARGE', f'內容超過 {MAX_PATCH_CHARS} 字元上限')
    return {'text': text, 'filename': path.name, 'cancelled': False}
