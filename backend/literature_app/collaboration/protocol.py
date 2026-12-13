from __future__ import annotations

import hashlib
import json
import re

FORMAT = 'pubtool-ai-exchange'
VERSION = 1
READABLE_VERSIONS = (1,)
MAX_PATCH_CHARS = 1_048_576
MAX_PACKAGE_CHARS = 2_097_152
MAX_OPS = 500
MAX_PACKAGE_ARTICLES = 100
MAX_REQUIRES = 20
NOTE_LIMIT = 20000
REASON_LIMIT = 2000
RATIONALE_LIMIT = 2000
STATUSES = ('KEEP', 'MAYBE', 'EXCLUDE')
ENABLED_OPS = ('SCREEN', 'NOTE')
NOT_YET_ENABLED = ('HIGH', 'CANVAS_NODE_ADD', 'CANVAS_NODE_UPDATE', 'CANVAS_NODE_REMOVE',
                   'CANVAS_EDGE_ADD', 'CANVAS_EDGE_REMOVE', 'TAG_ADD', 'TAG_REMOVE')
RESERVED_PREFIX = 'EVIDENCE_'

PACKAGE_ID = re.compile(r'[0-9a-f]{32}')
OP_ID = re.compile(r'[A-Za-z0-9_-]{1,40}')
PMID = re.compile(r'[0-9]{1,9}')
SHA256 = re.compile(r'[0-9a-f]{64}')
FENCE = re.compile(r'```[ \t]*(?:json|JSON)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```', re.DOTALL)
CONTROL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f‪-‮⁦-⁩﻿]')

COMMON_OPTIONAL = {'rationale', 'confidence', 'requires', 'doi'}
OP_SPECS = {
    'SCREEN': ({'op_id', 'op', 'pmid', 'status'}, COMMON_OPTIONAL | {'exclusion_reason'}),
    'NOTE': ({'op_id', 'op', 'pmid', 'mode', 'text'}, COMMON_OPTIONAL | {'expect_notes_sha256'}),
}
ENVELOPE_KEYS = {'format', 'kind', 'version', 'package_id', 'model', 'ops', 'ext'}
ENVELOPE_REQUIRED = {'format', 'kind', 'version', 'package_id', 'ops'}


class PatchError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.rpc_code = code


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def clean_text(value, label, maximum, *, multiline=True, required=False):
    if not isinstance(value, str):
        raise PatchError('BAD_FIELD', f'{label} 需為文字')
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise PatchError('BAD_TEXT', f'{label} 含無效的 Unicode 字元') from None
    if CONTROL.search(value):
        raise PatchError('BAD_TEXT', f'{label} 含控制字元或雙向文字控制碼')
    if not multiline and ('\n' in value or '\t' in value):
        raise PatchError('BAD_TEXT', f'{label} 不可換行')
    if len(value) > maximum:
        raise PatchError('TOO_LONG', f'{label} 超過 {maximum} 字')
    if required and not value.strip():
        raise PatchError('BAD_FIELD', f'{label} 不可為空')
    return value


def short_text(value, label, maximum):
    value = clean_text(value, label, maximum, multiline=False)
    if '<' in value or '>' in value:
        raise PatchError('BAD_TEXT', f'{label} 不可包含 < 或 >')
    return value


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PatchError('INVALID_JSON', f'JSON 含重複欄位：{key}')
        result[key] = value
    return result


def _no_constants(name):
    raise PatchError('INVALID_JSON', 'JSON 不可含 NaN 或 Infinity')


def extract_json(text, limit):
    if not isinstance(text, str):
        raise PatchError('INVALID_JSON', '內容需為文字')
    if len(text) > limit:
        raise PatchError('TOO_LARGE', f'內容超過 {limit} 字元上限')
    fenced = FENCE.findall(text)
    if len(fenced) > 1:
        raise PatchError('INVALID_JSON', '內容含多個程式碼區塊，請只貼上一個 JSON')
    body = fenced[0] if fenced else text.strip()
    try:
        value = json.loads(body, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except PatchError:
        raise
    except (ValueError, RecursionError):
        raise PatchError('INVALID_JSON', '無法解析為 JSON；請只貼上模型回覆中的 JSON 物件') from None
    if not isinstance(value, dict):
        raise PatchError('INVALID_JSON', '最上層需為 JSON 物件')
    return value


def _op_error(op_id, op, code, message):
    return {'op_id': op_id, 'op': op, 'error': {'code': code, 'message': message}}


def _common(raw, spec_name):
    required, optional = OP_SPECS[spec_name]
    keys = set(raw)
    if keys - required - optional:
        raise PatchError('UNKNOWN_FIELD', '含不支援的欄位：' + '、'.join(sorted(map(str, keys - required - optional))))
    if required - keys:
        raise PatchError('MISSING_FIELD', '缺少欄位：' + '、'.join(sorted(required - keys)))
    pmid = raw['pmid']
    if not isinstance(pmid, str) or not PMID.fullmatch(pmid):
        raise PatchError('BAD_PMID', 'PMID 需為 1–9 位數字字串')
    result = {'op_id': raw['op_id'], 'op': spec_name, 'pmid': pmid, 'doi': None, 'rationale': '',
              'confidence': None, 'requires': []}
    if 'doi' in raw:
        result['doi'] = short_text(raw['doi'], 'DOI', 200)
    if 'rationale' in raw:
        result['rationale'] = clean_text(raw['rationale'], '理由', RATIONALE_LIMIT)
    if 'confidence' in raw:
        confidence = raw['confidence']
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise PatchError('BAD_FIELD', 'confidence 需為 0 到 1 的數字')
        result['confidence'] = float(confidence)
    if 'requires' in raw:
        requires = raw['requires']
        if (not isinstance(requires, list) or len(requires) > MAX_REQUIRES
                or any(not isinstance(item, str) or not OP_ID.fullmatch(item) for item in requires)
                or len(set(requires)) != len(requires) or raw['op_id'] in requires):
            raise PatchError('BAD_DEPENDENCY', 'requires 需為不重複、不含自己的 op_id 清單')
        result['requires'] = list(requires)
    return result


def _screen(raw):
    result = _common(raw, 'SCREEN')
    if raw['status'] not in STATUSES:
        raise PatchError('BAD_STATUS', '模型只能提出 KEEP、MAYBE 或 EXCLUDE')
    reason = clean_text(raw.get('exclusion_reason', ''), '排除理由', REASON_LIMIT)
    if raw['status'] == 'EXCLUDE' and not reason.strip():
        raise PatchError('REASON_REQUIRED', 'EXCLUDE 需填寫排除理由')
    if raw['status'] != 'EXCLUDE' and reason:
        raise PatchError('BAD_FIELD', '只有 EXCLUDE 可附排除理由')
    return {**result, 'status': raw['status'], 'exclusion_reason': reason}


def _note(raw):
    result = _common(raw, 'NOTE')
    if raw['mode'] not in ('append', 'replace'):
        raise PatchError('BAD_FIELD', 'mode 需為 append 或 replace')
    text = clean_text(raw['text'], '筆記', NOTE_LIMIT, required=raw['mode'] == 'append')
    expect = raw.get('expect_notes_sha256')
    if raw['mode'] == 'replace':
        if not isinstance(expect, str) or not SHA256.fullmatch(expect):
            raise PatchError('EXPECT_REQUIRED', 'replace 需附目前筆記的 expect_notes_sha256')
    elif expect is not None:
        raise PatchError('BAD_FIELD', 'append 不使用 expect_notes_sha256')
    return {**result, 'mode': raw['mode'], 'text': text, 'expect_notes_sha256': expect}


PARSERS = {'SCREEN': _screen, 'NOTE': _note}


def _parse_op(raw):
    if not isinstance(raw, dict):
        raise PatchError('BAD_OP', '操作需為物件')
    op_id = raw.get('op_id')
    if not isinstance(op_id, str) or not OP_ID.fullmatch(op_id):
        raise PatchError('BAD_OP_ID', 'op_id 需為 1–40 字的英數、底線或連字號')
    name = raw.get('op')
    if not isinstance(name, str):
        return op_id, _op_error(op_id, None, 'UNKNOWN_OP', '缺少 op 名稱')
    if name in PARSERS:
        try:
            return op_id, PARSERS[name](raw)
        except PatchError as error:
            return op_id, _op_error(op_id, name, error.code, str(error))
    if name in NOT_YET_ENABLED:
        return op_id, _op_error(op_id, name, 'UNSUPPORTED_UNTIL_ENABLED', '此版本尚未啟用這種操作')
    if name.startswith(RESERVED_PREFIX):
        return op_id, _op_error(op_id, name, 'RESERVED_NOT_IMPLEMENTED', '證據矩陣操作為保留名稱，尚未實作')
    return op_id, _op_error(op_id, name[:60], 'UNKNOWN_OP', '不認得的操作')


def parse_patch(text):
    value = extract_json(text, MAX_PATCH_CHARS)
    unknown = set(value) - ENVELOPE_KEYS
    if unknown:
        raise PatchError('UNKNOWN_FIELD', '最上層含不支援的欄位：' + '、'.join(sorted(map(str, unknown))))
    missing = ENVELOPE_REQUIRED - set(value)
    if missing:
        raise PatchError('MISSING_FIELD', '缺少欄位：' + '、'.join(sorted(missing)))
    if value['format'] != FORMAT or value['kind'] != 'patch':
        raise PatchError('BAD_FORMAT', f'這不是 {FORMAT} 的 patch')
    if type(value['version']) is not int or value['version'] not in READABLE_VERSIONS:
        raise PatchError('BAD_VERSION', '不支援的協定版本')
    package_id = value['package_id']
    if not isinstance(package_id, str) or not PACKAGE_ID.fullmatch(package_id):
        raise PatchError('BAD_PACKAGE_ID', 'package_id 無效')
    model = ''
    if 'model' in value:
        meta = value['model']
        if not isinstance(meta, dict) or set(meta) - {'name'}:
            raise PatchError('BAD_FIELD', 'model 只能含 name')
        model = short_text(meta.get('name', ''), '模型名稱', 100)
    if 'ext' in value and (not isinstance(value['ext'], dict) or len(canonical(value['ext'])) > 20000):
        raise PatchError('BAD_FIELD', 'ext 需為不超過 20000 字的物件')
    raw_ops = value['ops']
    if not isinstance(raw_ops, list) or not 1 <= len(raw_ops) <= MAX_OPS:
        raise PatchError('BAD_OPS', f'ops 需為 1–{MAX_OPS} 個操作')
    ops, seen = [], set()
    for raw in raw_ops:
        op_id, parsed = _parse_op(raw)
        if op_id in seen:
            raise PatchError('DUPLICATE_OP_ID', f'op_id 重複：{op_id}')
        seen.add(op_id)
        ops.append(parsed)
    identity = [{key: item for key, item in raw.items() if key not in ('rationale', 'confidence')} for raw in raw_ops]
    patch_id = sha256_text(canonical([package_id, identity]))[:32]
    return {'package_id': package_id, 'patch_id': patch_id, 'model': model, 'ops': ops}
