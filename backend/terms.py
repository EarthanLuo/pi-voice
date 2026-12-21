import re
from typing import NamedTuple


class Rule(NamedTuple):
    source: str
    target: str
    when: tuple[str, ...] = ()


class Change(NamedTuple):
    start: int
    end: int
    replacement: str
    kind: str

    def priority(self):
        return (self.start, self.kind in ('term', 'function'), self.start - self.end, self.kind == 'direct')


PI = re.compile(
    r"(?:给|为|在)(?P<term>派)(?="
    r"(?:里(?:面)?|中)?(?:再|也|先)?(?:装|安装|开发|增加|添加|做|写|启用|加载)"
    r"[^，。！？；\n]{0,12}(?:插件|扩展)|"
    r"(?:里(?:面)?|中|的)(?:输入框|对话框|快捷键|扩展|插件))"
)
GITHUB = re.compile(r"(?:推送到|提交到|克隆自|上传到)(?P<term>给特哈布)(?=$|[，。！？；\s]|上|的)")
FKEY_NUMBERS = {
    spoken: digit
    for digit, spoken in enumerate('一 二 三 四 五 六 七 八 九 十 十一 十二'.split(), 1)
}
FKEY = re.compile(
    rf'(?<![A-Za-z_\d])[Ff][ \t]*(?P<number>{"|".join(FKEY_NUMBERS)})'
    r'(?![A-Za-z_\d零〇一二两三四五六七八九十百千万亿兆点号次个])'
)
SENTENCE_BREAK = re.compile(r'[。！？；\n!?;]|\.(?=\s|$|[\u4e00-\u9fff])')


def _candidates(text, hotwords, rules, normalize_function_keys):
    if normalize_function_keys:
        for match in FKEY.finditer(text):
            yield Change(*match.span(), f'F{FKEY_NUMBERS[match["number"]]}', 'function')
    for word, pattern, replacement in [('Pi', PI, ' Pi '), ('GitHub', GITHUB, ' GitHub')]:
        if word in hotwords:
            for match in pattern.finditer(text):
                yield Change(*match.span('term'), replacement, 'term')

    boundaries = [0, *(match.end() for match in SENTENCE_BREAK.finditer(text)), len(text)]
    sentences = [(start, text[start:end]) for start, end in zip(boundaries, boundaries[1:])]
    for rule in rules:
        for offset, sentence in sentences if rule.when else [(0, text)]:
            if rule.when and not any(keyword in sentence for keyword in rule.when):
                continue
            position = sentence.find(rule.source)
            while position != -1:
                start = offset + position
                yield Change(start, start + len(rule.source), rule.target, 'context' if rule.when else 'direct')
                position = sentence.find(rule.source, position + 1)


def apply_terms(text, hotwords=(), rules=(), normalize_function_keys=True):
    matches = _candidates(text, hotwords, rules, normalize_function_keys)
    parts = []
    changes = []
    cursor = 0
    for match in sorted(matches, key=Change.priority):
        if match.start < cursor:
            continue
        parts.extend((text[cursor:match.start], match.replacement))
        changes.append({
            'from': text[match.start:match.end].strip(),
            'to': match.replacement.strip(),
            'kind': match.kind,
        })
        cursor = match.end
    parts.append(text[cursor:])
    return ''.join(parts), changes


def correct_terms(text, hotwords, rules=(), normalize_function_keys=True):
    return apply_terms(text, hotwords, rules, normalize_function_keys)[0]
