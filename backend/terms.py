import re


PI = re.compile(
    r"(?P<prefix>给|为|在)派(?="
    r"(?:里(?:面)?|中)?(?:再|也|先)?(?:装|安装|开发|增加|添加|做|写|启用|加载)"
    r"[^，。！？；\n]{0,12}(?:插件|扩展)|"
    r"(?:里(?:面)?|中|的)(?:输入框|对话框|快捷键|扩展|插件))"
)
GITHUB = re.compile(r"(?P<prefix>推送到|提交到|克隆自|上传到)给特哈布(?=$|[，。！？；\s]|上|的)")

FKEY_NUMBERS = {
    spoken: digit
    for digit, spoken in enumerate('一 二 三 四 五 六 七 八 九 十 十一 十二'.split(), 1)
}
FKEY = re.compile(
    rf'(?<![A-Za-z_\d])[Ff][ \t]*(?P<number>{"|".join(FKEY_NUMBERS)})'
    r'(?![A-Za-z_\d零〇一二两三四五六七八九十百千万亿兆点号次个])'
)


def correct_terms(text, hotwords):
    text = FKEY.sub(lambda match: f'F{FKEY_NUMBERS[match["number"]]}', text)
    if 'Pi' in hotwords:
        text = PI.sub(r'\g<prefix> Pi ', text)
    if 'GitHub' in hotwords:
        text = GITHUB.sub(r'\g<prefix> GitHub', text)
    return text
